"""Pairing → credential → policy pack: the link that makes a machine usable.

Spec `v3-device-execution` O-1 (máy được liên kết) and O-6 (an toàn trên máy),
and the contract this surface must satisfy:
`contracts/openapi/agentos-core.yaml` — `POST /devices/pairings`,
`POST /devices/enroll`, `GET /devices`, `PATCH /devices/{id}`.

Why these tests and not more mocking: the Cowork host (`apps/cowork/src-tauri`)
is already written against that contract, so every assertion here is a
*boundary* assertion — the field names, the single-use token, the proof payload,
the canonical JSON the policy signature covers. A unit test that stubbed the
enrolment service would have proved nothing about whether a real machine can
link.

Each test is red when its guard is removed, which is the point:

| Test | Red when… |
|---|---|
| `test_a_pairing_token_can_be_redeemed_only_once` | the status check leaves `consume` |
| `test_an_expired_pairing_cannot_be_redeemed` | the deadline moves out of SQL |
| `test_enrolment_without_a_valid_proof_is_refused` | the proof check is skipped |
| `test_a_leaked_pairing_token_cannot_be_redeemed_by_someone_else` | the owner filter goes |
| `test_one_person_cannot_hold_more_than_the_cap_of_open_pairings` | the open-pairing cap goes |
| `test_the_credential_the_core_mints_verifies_against_the_published_key` | claims drift |
| `test_the_policy_pack_signature_covers_the_canonical_body` | the canonical form changes |
| `test_revoking_denylists_the_credential_and_retires_the_policy` | revoke stops doing either |
"""
from __future__ import annotations

import base64
import json

import pytest

from ._de_support import (
    ADMIN, OTHER, OWNER, TENANT, device_client, device_env, device_keypair,
    ensure_pairing_schema, link_machine, register_device_permissions, seed_run,
)

register_device_permissions()


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


def _headers(headers: dict, who: str) -> dict:
    return headers[who]


# ── Pairing: ten minutes, single use, bound to the person who asked ──────────

def test_a_pairing_returns_only_the_deep_link_and_never_the_raw_token(client):
    api, headers = client

    created = api.post("/devices/pairings", headers=_headers(headers, OWNER),
                       json={"display_name": "MacBook của Khôi"})

    assert created.status_code == 201, created.text
    body = created.json()
    # `DevicePairing` is additionalProperties:false — exactly three members.
    assert set(body) == {"pairing_id", "deep_link", "expires_at"}
    assert body["deep_link"].startswith("rai-cowork://pair?code=")
    # The plaintext token must not appear under its own key anywhere.
    assert "token" not in json.dumps(body)


def test_a_pairing_token_is_stored_only_as_a_hash(client, pg_store):
    api, headers = client
    created = api.post("/devices/pairings", headers=_headers(headers, OWNER),
                       json={"display_name": "Máy kế toán"})
    token = created.json()["deep_link"].split("code=", 1)[1]

    with pg_store._conn() as c:
        row = dict(pg_store._fetchone(
            c, "SELECT token_hash, status, display_name FROM edge_pairings "
               "WHERE pairing_id = ?", (created.json()["pairing_id"],)))

    # A database read cannot replay a pairing: what is stored is a digest.
    assert row["token_hash"] != token
    assert len(row["token_hash"]) == 64
    assert row["status"] == "issued"
    # The name the person chose survives to enrolment (the enrol body has none).
    assert row["display_name"] == "Máy kế toán"


def test_a_pairing_token_can_be_redeemed_only_once(client):
    api, headers = client
    linked = link_machine(api, _headers(headers, OWNER), username=OWNER)

    # Replay the very same token with the very same proof.
    key, pubkey = device_keypair()
    from services.runtime.devices.enrolment import enrol_proof_payload

    proof = base64.urlsafe_b64encode(
        key.sign(enrol_proof_payload(linked["_pairing_token"], OWNER))
    ).decode("ascii").rstrip("=")
    replayed = api.post("/devices/enroll", headers=_headers(headers, OWNER), json={
        "pairing_token": linked["_pairing_token"], "pubkey_ed25519": pubkey,
        "proof": proof})

    assert replayed.status_code == 409, replayed.text
    assert "đã được dùng" in replayed.json()["detail"]


def test_an_expired_pairing_cannot_be_redeemed(client, pg_store):
    api, headers = client
    created = api.post("/devices/pairings", headers=_headers(headers, OWNER),
                       json={"display_name": "Máy cũ"})
    token = created.json()["deep_link"].split("code=", 1)[1]
    # Age it past its deadline. The check is in SQL against NOW(), so moving the
    # row is the only way to test it — a caller's clock cannot extend it.
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_pairings SET expires_at = NOW() - "
                          "make_interval(mins => 1) WHERE pairing_id = ?",
                       (created.json()["pairing_id"],))
        c.commit()

    key, pubkey = device_keypair()
    from services.runtime.devices.enrolment import enrol_proof_payload

    proof = base64.urlsafe_b64encode(
        key.sign(enrol_proof_payload(token, OWNER))
    ).decode("ascii").rstrip("=")
    outcome = api.post("/devices/enroll", headers=_headers(headers, OWNER), json={
        "pairing_token": token, "pubkey_ed25519": pubkey, "proof": proof})

    assert outcome.status_code == 409
    assert "hết hạn" in outcome.json()["detail"]


def test_one_person_cannot_hold_more_than_the_cap_of_open_pairings(client, pg_store):
    """TD-0526: each open pairing is a live bearer token, so they are capped per
    person — and only *open* ones count, so the cap clears itself. Red when the
    count leaves `pairings.issue`."""
    from services.runtime.devices.pairings import MAX_OPEN_PAIRINGS_PER_USER

    api, headers = client
    ids = []
    for n in range(MAX_OPEN_PAIRINGS_PER_USER):
        created = api.post("/devices/pairings", headers=_headers(headers, OWNER),
                           json={"display_name": f"Máy {n}"})
        assert created.status_code == 201, created.text
        ids.append(created.json()["pairing_id"])

    refused = api.post("/devices/pairings", headers=_headers(headers, OWNER),
                       json={"display_name": "Máy thừa"})
    assert refused.status_code == 409, refused.text
    assert "chưa dùng" in refused.json()["detail"]

    # Somebody else's quota is their own.
    other = api.post("/devices/pairings", headers=_headers(headers, OTHER),
                     json={"display_name": "Máy của người khác"})
    assert other.status_code == 201, other.text

    # An expired pairing no longer counts.
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_pairings SET expires_at = NOW() - "
                          "make_interval(mins => 1) WHERE pairing_id = ?", (ids[0],))
        c.commit()
    again = api.post("/devices/pairings", headers=_headers(headers, OWNER),
                     json={"display_name": "Máy mới"})
    assert again.status_code == 201, again.text


def test_a_leaked_pairing_token_cannot_be_redeemed_by_someone_else(client):
    api, headers = client
    created = api.post("/devices/pairings", headers=_headers(headers, OWNER),
                       json={"display_name": "Máy của Khôi"})
    token = created.json()["deep_link"].split("code=", 1)[1]

    # Another signed-in person has the link (it was pasted in a chat) and a key
    # of their own. The proof is valid *for them* — and still refused.
    key, pubkey = device_keypair(seed=bytes([9]) * 32)
    from services.runtime.devices.enrolment import enrol_proof_payload

    proof = base64.urlsafe_b64encode(
        key.sign(enrol_proof_payload(token, OTHER))
    ).decode("ascii").rstrip("=")
    outcome = api.post("/devices/enroll", headers=_headers(headers, OTHER), json={
        "pairing_token": token, "pubkey_ed25519": pubkey, "proof": proof})

    # 404, not 403: whose pairing it is must not be learnable from the response.
    assert outcome.status_code == 404, outcome.text


def test_enrolment_without_a_valid_proof_is_refused(client):
    api, headers = client
    created = api.post("/devices/pairings", headers=_headers(headers, OWNER),
                       json={"display_name": "Máy không có khoá"})
    token = created.json()["deep_link"].split("code=", 1)[1]
    _key, pubkey = device_keypair()

    # A well-formed signature over the WRONG payload: possession of the private
    # key is not proven for this pairing.
    other_key, _ = device_keypair(seed=bytes([5]) * 32)
    proof = base64.urlsafe_b64encode(
        other_key.sign(b"something else")
    ).decode("ascii").rstrip("=")
    outcome = api.post("/devices/enroll", headers=_headers(headers, OWNER), json={
        "pairing_token": token, "pubkey_ed25519": pubkey, "proof": proof})

    assert outcome.status_code == 403, outcome.text


def test_a_failed_enrolment_does_not_consume_the_pairing(client, pg_store):
    """One transaction: a refused proof must leave the token usable.

    Otherwise a mistyped attempt would burn the pairing and the person would
    have to go back to the portal for a new link — a bad outcome produced by a
    partially-applied transaction.
    """
    api, headers = client
    created = api.post("/devices/pairings", headers=_headers(headers, OWNER),
                       json={"display_name": "Máy thử lại"})
    token = created.json()["deep_link"].split("code=", 1)[1]
    _key, pubkey = device_keypair()
    bad = base64.urlsafe_b64encode(bytes(64)).decode("ascii").rstrip("=")

    api.post("/devices/enroll", headers=_headers(headers, OWNER), json={
        "pairing_token": token, "pubkey_ed25519": pubkey, "proof": bad})

    with pg_store._conn() as c:
        row = dict(pg_store._fetchone(
            c, "SELECT status FROM edge_pairings WHERE pairing_id = ?",
            (created.json()["pairing_id"],)))
    assert row["status"] == "issued", "a refused enrolment must not burn the token"


# ── The enrolment response: exactly what the host needs ─────────────────────

def test_enrolment_returns_the_published_contract_shape(client):
    api, headers = client

    linked = link_machine(api, _headers(headers, OWNER), username=OWNER,
                          display_name="MacBook Pro")

    # `DeviceEnrollResponse`, additionalProperties:false. The host reads every
    # one of these (`apps/cowork/src-tauri/src/device.rs`), so a missing member
    # is a machine that cannot dial or cannot verify a policy pack.
    expected = {"device_id", "status", "approved_caps", "device_credential",
                "credential_kid", "expires_at", "gateway_url",
                "server_signing_pubkey"}
    assert set(linked) - {"_pairing_token", "_pubkey", "_pairing_id"} == expected
    assert linked["device_id"].startswith("dev_")
    assert linked["credential_kid"].startswith("dck_")
    assert linked["status"] == "active"
    # The host refuses anything that is not wss:// on the core's own host.
    assert linked["gateway_url"].startswith("wss://")
    # Never the private half.
    assert len(linked["server_signing_pubkey"]) == 43


def test_the_credential_the_core_mints_verifies_against_the_published_key(client):
    """The cross-language contract: what Python mints, Rust must accept.

    The gateway checks `iss`, `aud`, `sub`, `device_id` and `jti`
    (`services/edge-gateway/src/auth.rs::CredentialVerifier`). Verifying here
    with the *published* public key proves the claim names and the signature
    algorithm agree — the Rust side has the mirror test with the same fixture
    seed, so a drift in either direction turns one of them red.
    """
    api, headers = client
    linked = link_machine(api, _headers(headers, OWNER), username=OWNER)

    from services.runtime.devices import credentials

    claims = credentials.verify_device_credential(
        linked["device_credential"],
        public_key_b64=linked["server_signing_pubkey"])

    assert claims["iss"] == "agentos-edge"
    assert claims["aud"] == "agentos-edge-gateway"
    assert claims["sub"] == OWNER
    assert claims["device_id"] == linked["device_id"]
    assert claims["jti"] == linked["credential_kid"]
    assert claims["tenant_id"] == TENANT


def test_the_credential_kid_is_pinned_on_the_device_row(client, pg_store):
    """What makes revocation and re-enrolment immediate.

    The gateway refuses a credential whose `jti` is not the row's
    `credential_kid`, so the two must be written in the same transaction.
    """
    api, headers = client
    linked = link_machine(api, _headers(headers, OWNER), username=OWNER)

    with pg_store._conn() as c:
        row = dict(pg_store._fetchone(
            c, "SELECT credential_kid FROM edge_devices WHERE device_id = ?",
            (linked["device_id"],)))

    assert row["credential_kid"] == linked["credential_kid"]


def test_a_machine_cannot_widen_its_own_capabilities_at_enrolment(client):
    """The capability set comes from the pairing the PERSON asked for.

    ADR-0066 §3: a wider surface is a new, visible request — never something the
    machine grants itself while registering. The body has no `capabilities`
    member at all, so the attempt is refused by the schema.
    """
    api, headers = client
    created = api.post("/devices/pairings", headers=_headers(headers, OWNER),
                       json={"display_name": "Máy xin nhiều quyền",
                             "requested_caps": ["replay_web"]})
    token = created.json()["deep_link"].split("code=", 1)[1]
    key, pubkey = device_keypair()
    from services.runtime.devices.enrolment import enrol_proof_payload

    proof = base64.urlsafe_b64encode(
        key.sign(enrol_proof_payload(token, OWNER))
    ).decode("ascii").rstrip("=")

    smuggled = api.post("/devices/enroll", headers=_headers(headers, OWNER), json={
        "pairing_token": token, "pubkey_ed25519": pubkey, "proof": proof,
        "capabilities": ["file.write", "desktop_action"]})
    assert smuggled.status_code == 422, smuggled.text

    honest = api.post("/devices/enroll", headers=_headers(headers, OWNER), json={
        "pairing_token": token, "pubkey_ed25519": pubkey, "proof": proof})
    assert honest.json()["approved_caps"] == ["replay_web"]


# ── The signed policy pack ──────────────────────────────────────────────────

def test_enrolment_publishes_a_signed_policy_pack_for_the_machine(client, pg_store):
    """Linked and *able to work* must be the same event.

    The host fails closed with no pack, so a machine that enrolled without one
    would deny every job and the person would see a refusal with nothing to act
    on.
    """
    api, headers = client
    linked = link_machine(api, _headers(headers, OWNER), username=OWNER)

    from services.runtime.devices import policy_pack as policy_module

    with pg_store._conn() as c:
        pack = policy_module.active_pack(
            pg_store, c, tenant_id=TENANT, device_id=linked["device_id"],
            user_sub=OWNER)

    assert pack is not None, "a linked machine must have a policy"
    assert pack["scope"]["device_id"] == linked["device_id"]
    assert pack["policy_version"] == 1
    # Deny by default: no directory until a person picks one natively.
    assert pack["grants"] == []
    # L3+ is never auto-approved on a machine.
    assert pack["max_level"] == 2
    # No `file.write` in the default grant ⇒ a write has nothing to ask about.
    assert pack["approval"]["write_effects"] == "deny"


def test_the_policy_pack_signature_covers_the_canonical_body(client, pg_store):
    """Byte-exact across the language boundary.

    `apps/cowern…/policy.rs::signing_payload` re-creates
    `json.dumps(pack_without_signature, sort_keys=True, separators=(",",":"),
    ensure_ascii=False)`. If either side changes that form, verification fails —
    as "bad signature", the least diagnosable failure there is — so the form is
    pinned here.
    """
    api, headers = client
    linked = link_machine(api, _headers(headers, OWNER), username=OWNER)

    from services.runtime.devices import policy_pack as policy_module

    with pg_store._conn() as c:
        pack = policy_module.active_pack(
            pg_store, c, tenant_id=TENANT, device_id=linked["device_id"],
            user_sub=OWNER)

    assert pack["signature"]["alg"] == "Ed25519"
    assert pack["signature"]["kid"] == "edge-1"
    assert policy_module.verify_pack(
        pack, public_key_b64=linked["server_signing_pubkey"])

    # One changed byte invalidates it — the signature is over the body, not a
    # subset of it.
    tampered = {**pack, "max_level": 5}
    assert not policy_module.verify_pack(
        tampered, public_key_b64=linked["server_signing_pubkey"])

    # And the signature member itself is excluded from what is signed.
    body = policy_module.signing_payload(pack).decode("utf-8")
    assert '"signature"' not in body
    assert body == json.dumps(
        {k: v for k, v in pack.items() if k != "signature"},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def test_changing_the_capabilities_publishes_a_new_pack_version(client, pg_store):
    """A capability change has to reach the machine as policy, not just as a row.

    `policy_version` is monotonic because the host refuses a pack whose version
    moved backwards — a rollback to a looser policy is exactly the attack that
    rule exists for.
    """
    api, headers = client
    linked = link_machine(api, _headers(headers, OWNER), username=OWNER)

    patched = api.patch(f"/devices/{linked['device_id']}",
                        headers=_headers(headers, OWNER),
                        json={"capabilities": ["replay_web", "file.read"]})

    assert patched.status_code == 200, patched.text
    assert patched.json()["capabilities"] == ["file.read", "replay_web"]

    from services.runtime.devices import policy_pack as policy_module

    with pg_store._conn() as c:
        pack = policy_module.active_pack(
            pg_store, c, tenant_id=TENANT, device_id=linked["device_id"],
            user_sub=OWNER)
        rows = pg_store._fetchall(
            c, "SELECT version, status FROM edge_policy_packs "
               "WHERE scope_ref = ? ORDER BY version", (linked["device_id"],))

    assert pack["policy_version"] == 2
    # Exactly one active pack per scope: "which policy is in force" has one answer.
    assert [dict(r)["status"] for r in rows] == ["retired", "active"]


# ── Revocation (O-1 ≤5 s, O-6) ──────────────────────────────────────────────

def test_revoking_denylists_the_credential_and_retires_the_policy(client, pg_store):
    """One transaction, three effects — plus the jobs the machine was holding.

    Defence in depth: the gateway already refuses a non-active machine, but a
    denylisted credential and a retired pack make "revoked" mean the same thing
    to a reader that only has one of them in front of it.
    """
    api, headers = client
    seed_run(pg_store)
    linked = link_machine(api, _headers(headers, OWNER), username=OWNER)

    revoked = api.patch(f"/devices/{linked['device_id']}",
                        headers=_headers(headers, OWNER),
                        json={"status": "revoked", "reason": "mất máy"})

    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "revoked"

    from services.runtime.devices import denylist as denylist_module

    with pg_store._conn() as c:
        assert denylist_module.is_denied(
            pg_store, c, credential_kid=linked["credential_kid"])
        packs = pg_store._fetchall(
            c, "SELECT status FROM edge_policy_packs WHERE scope_ref = ?",
            (linked["device_id"],))
        audit = pg_store._fetchall(
            c, "SELECT event_type FROM audit_events "
               "WHERE event_type LIKE ? ORDER BY created_at",
            ("device.%",))

    assert [dict(r)["status"] for r in packs] == ["retired"]
    # O-6: every link and every retirement is on the record.
    assert "device.pairing.issued" in [dict(r)["event_type"] for r in audit]
    assert "device.revoked" in [dict(r)["event_type"] for r in audit]


def test_a_revoked_machine_cannot_be_patched_back_to_life(client, pg_store):
    api, headers = client
    linked = link_machine(api, _headers(headers, OWNER), username=OWNER)
    api.patch(f"/devices/{linked['device_id']}", headers=_headers(headers, OWNER),
              json={"status": "revoked"})

    renamed = api.patch(f"/devices/{linked['device_id']}",
                        headers=_headers(headers, OWNER),
                        json={"display_name": "Máy hồi sinh"})

    assert renamed.status_code == 409, renamed.text


def test_the_patch_body_cannot_set_an_arbitrary_status(client):
    api, headers = client
    linked = link_machine(api, _headers(headers, OWNER), username=OWNER)

    for status in ("active", "pending", "expired"):
        outcome = api.patch(f"/devices/{linked['device_id']}",
                            headers=_headers(headers, OWNER),
                            json={"status": status})
        assert outcome.status_code == 422, f"{status}: {outcome.text}"


def test_i_cannot_patch_another_persons_machine(client):
    api, headers = client
    linked = link_machine(api, _headers(headers, OWNER), username=OWNER)

    outcome = api.patch(f"/devices/{linked['device_id']}",
                        headers=_headers(headers, OTHER),
                        json={"display_name": "Của tôi rồi"})

    assert outcome.status_code == 404, outcome.text


# ── The page shape ──────────────────────────────────────────────────────────

def test_the_device_list_is_a_page_and_leaks_no_internal_column(client):
    api, headers = client
    link_machine(api, _headers(headers, OWNER), username=OWNER,
                 display_name="Máy một")
    link_machine(api, _headers(headers, OWNER), username=OWNER,
                 display_name="Máy hai", seed=bytes([11]) * 32)

    listed = api.get("/devices", headers=_headers(headers, OWNER))

    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert set(body) == {"items", "next_cursor", "has_more"}
    assert body["has_more"] is False
    assert body["next_cursor"] is None
    assert len(body["items"]) == 2
    # `Device` is additionalProperties:false — a client that validates would
    # reject the whole body over an extra member. The set below is the
    # contract's property list, `online` included (it is in `required`, so it
    # is not optional either): see
    # `test_the_device_shape_matches_the_published_contract`, which reads the
    # same list out of `contracts/openapi/agentos-core.yaml` instead of
    # trusting this literal.
    for item in body["items"]:
        assert set(item) == {
            "device_id", "display_name", "user_sub", "os_info", "capabilities",
            "status", "credential_kid", "pubkey_fp", "last_seen_at",
            "created_at", "revoked_at", "revoke_reason", "online"}
        assert "pubkey_ed25519" not in item
        assert "tenant_id" not in item
        # Derived server-side, never echoed from the client: a freshly linked
        # machine has no heartbeat yet, so it must read as offline rather than
        # as `None`.
        assert item["online"] is False


def test_a_page_hands_back_a_cursor_that_returns_the_rest(client):
    api, headers = client
    for index, seed in enumerate((bytes([21]) * 32, bytes([22]) * 32,
                                  bytes([23]) * 32)):
        link_machine(api, _headers(headers, OWNER), username=OWNER,
                     display_name=f"Máy {index}", seed=seed)

    first = api.get("/devices?limit=2", headers=_headers(headers, OWNER)).json()
    assert first["has_more"] is True
    assert first["next_cursor"]

    second = api.get(f"/devices?limit=2&cursor={first['next_cursor']}",
                     headers=_headers(headers, OWNER)).json()

    assert second["has_more"] is False
    # No row is repeated and none is lost.
    seen = [item["device_id"] for item in first["items"] + second["items"]]
    assert len(seen) == len(set(seen)) == 3


def test_the_tenant_view_still_needs_devices_manage(client):
    api, headers = client
    link_machine(api, _headers(headers, OWNER), username=OWNER)

    refused = api.get("/devices?scope=tenant", headers=_headers(headers, OWNER))
    allowed = api.get("/devices?scope=tenant", headers=_headers(headers, ADMIN))

    assert refused.status_code == 403, refused.text
    assert allowed.status_code == 200, allowed.text


# ── Configuration is fail-loud, not fail-quiet ──────────────────────────────

def test_without_a_signing_key_the_surface_refuses_instead_of_issuing_nothing(
    client, monkeypatch,
):
    """A deployment that cannot mint a credential must say so.

    503, not 500 and not a device row with no credential: the machine would
    enrol, fail to connect, and nobody would know why.
    """
    api, headers = client
    from services.runtime.devices import config as device_config

    monkeypatch.delenv(device_config.ENV_SIGNING_KEY, raising=False)

    created = api.post("/devices/pairings", headers=_headers(headers, OWNER),
                       json={"display_name": "Máy không ký được"})
    token = created.json()["deep_link"].split("code=", 1)[1]
    key, pubkey = device_keypair()
    from services.runtime.devices.enrolment import enrol_proof_payload

    proof = base64.urlsafe_b64encode(
        key.sign(enrol_proof_payload(token, OWNER))
    ).decode("ascii").rstrip("=")
    outcome = api.post("/devices/enroll", headers=_headers(headers, OWNER), json={
        "pairing_token": token, "pubkey_ed25519": pubkey, "proof": proof})

    assert outcome.status_code == 503, outcome.text
    assert device_config.ENV_SIGNING_KEY in outcome.json()["detail"]


# ── The contract is the other side of this boundary (rules §8.5) ─────────────

def _contract() -> dict:
    """`contracts/openapi/agentos-core.yaml`, parsed.

    Read from the repo rather than from a generated model so a *contract* edit
    that nobody regenerated still fails here.
    """
    import pathlib

    import yaml

    root = pathlib.Path(__file__).resolve().parents[2]
    return yaml.safe_load(
        (root / "contracts" / "openapi" / "agentos-core.yaml").read_text("utf-8"))


def _validator(spec: dict, schema_name: str):
    """Validator for one component schema, with `$ref` resolution against the
    whole document — the same construction
    `test_workforce_contract.py::_validator` uses, so there is one way to
    validate a body against this contract and not two.
    """
    import jsonschema

    schema = dict(spec["components"]["schemas"][schema_name])
    schema["components"] = spec["components"]
    return jsonschema.Draft202012Validator(schema)


def test_the_device_shape_matches_the_published_contract(client):
    """A real `GET /devices` body, field-for-field against `components.Device`.

    The sibling test above asserts a literal field set, which is readable but
    goes stale the moment the contract moves. This one derives the expectation
    from the contract itself, so the two can never drift apart silently: add a
    property to `Device` and forget the server, or add it to the server and
    forget the contract, and this fails either way.
    """
    api, headers = client
    link_machine(api, _headers(headers, OWNER), username=OWNER,
                 display_name="Máy hợp đồng")

    item = api.get("/devices", headers=_headers(headers, OWNER)).json()["items"][0]

    spec = _contract()
    device = spec["components"]["schemas"]["Device"]
    assert device["additionalProperties"] is False, (
        "Device must stay closed — the leak assertions above rely on it")
    assert set(item) == set(device["properties"]), (
        "server body vs contract Device.properties: "
        f"server-only={sorted(set(item) - set(device['properties']))}, "
        f"contract-only={sorted(set(device['properties']) - set(item))}")
    # Everything the contract calls required must actually be present.
    assert not set(device["required"]) - set(item)
    # And the whole body must validate, not merely carry the right keys —
    # `online` typed as boolean is the field this wave added.
    _validator(spec, "Device").validate(item)


def test_every_device_path_in_the_contract_is_actually_registered(client):
    """Each `/devices*` path+verb the contract publishes exists in the app.

    `test_workforce_contract.py` does this for `/workers` only, so the four
    paths this wave added (`…/grants`, `/devices/recordings`,
    `/devices/jobs/waiting`, `…/retry`) had no such guard: the contract could
    promise a route that was never mounted, which is exactly the "N tests pass
    but the user cannot use it" failure.
    """
    api, _ = client
    registered: dict[str, set[str]] = {}
    for route in api.app.routes:
        path = getattr(route, "path", None)
        if path and path.startswith("/devices"):
            registered.setdefault(path, set()).update(
                m.lower() for m in getattr(route, "methods", set())
                if m.lower() != "head")

    verbs = {"get", "post", "put", "patch", "delete"}
    published = {
        path: {verb for verb in item if verb in verbs}
        for path, item in _contract()["paths"].items()
        if path.startswith("/devices")
    }
    assert published, "the contract publishes no /devices path — wrong file?"
    for path, wanted in published.items():
        assert path in registered, f"{path} is in the contract but not registered"
        assert not wanted - registered[path], (
            f"{path}: contract verbs not registered: "
            f"{sorted(wanted - registered[path])}")


def test_no_device_route_carries_the_api_prefix(client):
    """rules §5.6 — the ingress rewrites `/api(/|$)(.*)` → `/$2`, so a decorator
    that carried `/api/` would register a path nothing can reach in the cluster.
    """
    api, _ = client
    for route in api.app.routes:
        path = getattr(route, "path", "") or ""
        if "device" in path:
            assert not path.startswith("/api/"), path


def test_every_device_query_parameter_in_the_contract_is_implemented(client):
    """A published query parameter that the handler ignores is silent-wrong.

    The sibling test above checks paths and verbs; nothing checked the
    *parameters*, which is how `GET /devices` came to publish `status` and
    `user_sub` while the handler read neither — FastAPI drops an unknown query
    parameter, so an IT caller filtering by `user_sub` was served their own
    machines and the body looked perfectly valid (review finding P1-3).

    Derived from the contract and from the real handler signature, so it is a
    guard for the whole surface rather than for the one case that was wrong:
    publish a parameter without wiring it, or wire one without publishing it,
    and this fails either way.
    """
    import inspect

    api, _ = client
    spec = _contract()
    for path, item in spec["paths"].items():
        if not path.startswith("/devices"):
            continue
        shared = [p for p in item.get("parameters", [])]
        for verb in ("get", "post", "put", "patch", "delete"):
            operation = item.get(verb)
            if not isinstance(operation, dict):
                continue
            declared = set()
            for parameter in shared + list(operation.get("parameters", [])):
                if "$ref" in parameter:
                    name = parameter["$ref"].rsplit("/", 1)[-1]
                    parameter = spec["components"]["parameters"][name]
                if parameter.get("in") == "query":
                    declared.add(parameter["name"])
            if not declared:
                continue
            endpoint = next(
                (r.endpoint for r in api.app.routes
                 if getattr(r, "path", None) == path
                 and verb.upper() in getattr(r, "methods", set())),
                None)
            assert endpoint is not None, f"{verb.upper()} {path} not registered"
            accepted = set(inspect.signature(endpoint).parameters)
            assert not declared - accepted, (
                f"{verb.upper()} {path}: the contract publishes query "
                f"parameters the handler never reads: "
                f"{sorted(declared - accepted)}")
