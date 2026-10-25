"""``/devices/site-grants`` + ``devices/site_grants`` — per-person site READ grants
(spec ``cowork-sheet-row-enrich`` H9).

What each test is red for:

| Test | Red when… |
|---|---|
| `test_an_origin_is_normalised_to_one_spelling` | normalisation drifts (case, default port, IDNA, trailing /) |
| `test_anything_but_a_bare_web_origin_is_refused` | a path / query / user-info / non-web scheme gets trimmed into a grant |
| `test_granting_a_site_is_recorded_listed_and_audited` | the store, the list or the audit row goes |
| `test_the_same_site_twice_is_one_grant_and_no_resign` | grant stops being idempotent |
| `test_a_grant_resigns_every_machine_and_keeps_the_folders` | the re-sign goes, or it drops picked folders |
| `test_revoke_is_soft_idempotent_and_allows_a_fresh_grant` | revoke becomes a hard delete / not idempotent |
| `test_someone_elses_grant_is_invisible_and_a_404` | the ownership scope goes |
| `test_read_grants_never_widen_the_general_allowlist` | grant origins get merged into `allowlist.origins` (valid for every effect) |
| `test_read_grant_origins_are_the_owners_live_ones_minus_the_catalog` | revoked / other people's / catalog origins leak into the read list |
| `test_too_many_live_grants_is_a_conflict` | the bound is removed |
| `test_build_pack_emits_read_origins_only_when_there_is_one` | an empty `read_origins` is emitted (packs of people with no grant change bytes) / it repeats `origins` / a non-browsing machine gets it |
| `test_a_site_grant_reaches_the_pack_as_a_read_origin_and_a_revoke_clears_it` | the site-grant publisher stops passing `read_origins`, or passes `None` on revoke |
| `test_other_publishers_carry_the_read_origins_forward` | a capability change / folder grant drops them (`read_origins=None` not carried) |
| `test_a_machine_linked_after_the_grant_gets_it_at_enrolment` | the enrolment publisher forgets `read_origins` |
"""
from __future__ import annotations

import json

import pytest

from services.runtime.devices import enrolment, policy_pack as policy, site_grants

from ._de_support import (
    OTHER, OWNER, TENANT, device_client, device_env, ensure_pairing_schema, link_machine,
    register_device_permissions,
)

register_device_permissions()

SITE = "https://www.example.test"


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


def _pack(pg_store, device_id: str) -> dict:
    with pg_store._conn() as conn:
        return policy.active_pack(pg_store, conn, tenant_id=TENANT, device_id=device_id,
                                  user_sub=OWNER) or {}


def _audit(pg_store, event_type: str) -> list[dict]:
    with pg_store._conn() as conn:
        rows = pg_store._fetchall(
            conn, "SELECT actor, payload_json FROM audit_events WHERE event_type = ? "
            "ORDER BY id", (event_type,))
    out = []
    for row in rows:
        payload = dict(row)["payload_json"]
        out.append({"actor": dict(row)["actor"],
                    "payload": json.loads(payload) if isinstance(payload, str) else payload})
    return out


def _grant(api, headers, origin: str = SITE, who: str = OWNER):
    return api.post("/devices/site-grants", headers=headers[who], json={"origin": origin})


# ── normalisation (pure) ────────────────────────────────────────────────────

@pytest.mark.parametrize(("raw", "clean"), [
    ("https://www.example.test", "https://www.example.test"),
    ("  HTTPS://WWW.Example.TEST/  ", "https://www.example.test"),
    ("https://www.example.test:443", "https://www.example.test"),
    ("http://intranet.test:80/", "http://intranet.test"),
    ("http://intranet.test:8080", "http://intranet.test:8080"),
    ("https://bücher.example.test", "https://xn--bcher-kva.example.test"),
    ("https://[::1]:8443", "https://[::1]:8443"),
])
def test_an_origin_is_normalised_to_one_spelling(raw, clean):
    assert site_grants.normalise_origin(raw) == clean


@pytest.mark.parametrize("raw", [
    "", "   ", "www.example.test", "ftp://example.test", "javascript:alert(1)",
    "file:///etc/passwd", "https://example.test/post/1", "https://example.test?x=1",
    "https://example.test#top", "https://user:pw@example.test", "https://",
    "https://example.test:99999", "https://exa mple.test", None, 42,
])
def test_anything_but_a_bare_web_origin_is_refused(raw):
    with pytest.raises(site_grants.SiteGrantError) as excinfo:
        site_grants.normalise_origin(raw)
    assert excinfo.value.reason == "invalid"


# ── the HTTP surface ────────────────────────────────────────────────────────

def test_granting_a_site_is_recorded_listed_and_audited(client, pg_store):
    api, headers = client

    answer = _grant(api, headers, "HTTPS://WWW.Example.test/")

    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert set(body) == {"grant", "created", "policy_versions", "applies_on_reconnect"}
    assert body["created"] is True and body["applies_on_reconnect"] is True
    grant = body["grant"]
    assert set(grant) == {"grant_id", "origin", "scope", "granted_at", "revoked_at"}
    assert site_grants.GRANT_ID_RE.match(grant["grant_id"])
    assert grant["origin"] == SITE and grant["scope"] == "read"
    assert grant["revoked_at"] is None

    listed = api.get("/devices/site-grants", headers=headers[OWNER])
    assert listed.status_code == 200
    assert [g["grant_id"] for g in listed.json()["items"]] == [grant["grant_id"]]

    [event] = _audit(pg_store, "device.site_grant.granted")
    assert event["actor"] == f"user:{OWNER}"
    assert event["payload"] == {"grant_id": grant["grant_id"], "origin": SITE,
                                "scope": "read", "policy_versions": {}}


def test_a_bad_origin_or_body_is_refused_before_anything_is_written(client, pg_store):
    api, headers = client
    assert _grant(api, headers, "https://example.test/a/b").status_code == 400
    extra = api.post("/devices/site-grants", headers=headers[OWNER],
                     json={"origin": SITE, "user_sub": OTHER})
    assert extra.status_code == 422  # a client cannot name whose grant it is
    assert api.get("/devices/site-grants", headers=headers[OWNER]).json()["items"] == []
    assert api.get("/devices/site-grants").status_code == 401


def test_the_same_site_twice_is_one_grant_and_no_resign(client, pg_store):
    api, headers = client
    device_id = link_machine(api, headers[OWNER], username=OWNER,
                             requested_caps=["replay_web"])["device_id"]
    first = _grant(api, headers).json()
    version = _pack(pg_store, device_id)["policy_version"]

    again = _grant(api, headers, "https://www.example.test:443/")

    assert again.status_code == 200, again.text
    assert again.json()["created"] is False
    assert again.json()["grant"]["grant_id"] == first["grant"]["grant_id"]
    assert again.json()["policy_versions"] == {}
    assert _pack(pg_store, device_id)["policy_version"] == version  # no churn
    assert len(_audit(pg_store, "device.site_grant.granted")) == 1


def test_a_grant_resigns_every_machine_and_keeps_the_folders(client, pg_store):
    api, headers = client
    device_id = link_machine(api, headers[OWNER], username=OWNER,
                             requested_caps=["replay_web", "file.read"])["device_id"]
    assert api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
                   json={"grants": [{"root": "/Users/an/Tải về"}]}).status_code == 200
    before = _pack(pg_store, device_id)["policy_version"]

    body = _grant(api, headers).json()

    pack = _pack(pg_store, device_id)
    assert body["policy_versions"] == {device_id: pack["policy_version"]}
    assert pack["policy_version"] == before + 1
    assert [g["root"] for g in pack["grants"]] == ["/Users/an/Tải về"]
    assert policy.verify_pack(pack) is True

    revoked = api.delete(f"/devices/site-grants/{body['grant']['grant_id']}",
                         headers=headers[OWNER]).json()
    pack = _pack(pg_store, device_id)
    assert revoked["policy_versions"] == {device_id: before + 2}
    assert [g["root"] for g in pack["grants"]] == ["/Users/an/Tải về"]


def test_revoke_is_soft_idempotent_and_allows_a_fresh_grant(client, pg_store):
    api, headers = client
    grant_id = _grant(api, headers).json()["grant"]["grant_id"]

    first = api.delete(f"/devices/site-grants/{grant_id}", headers=headers[OWNER])
    second = api.delete(f"/devices/site-grants/{grant_id}", headers=headers[OWNER])

    assert first.status_code == 200 and first.json()["changed"] is True
    assert first.json()["grant"]["revoked_at"] is not None
    assert second.status_code == 200 and second.json()["changed"] is False
    assert api.get("/devices/site-grants", headers=headers[OWNER]).json()["items"] == []
    with pg_store._conn() as conn:  # soft: the row stays for audit
        row = dict(pg_store._fetchone(
            conn, "SELECT revoked_at FROM device_site_grants WHERE grant_id = ?",
            (grant_id,)))
    assert row["revoked_at"] is not None
    [event] = _audit(pg_store, "device.site_grant.revoked")
    assert event["payload"] == {"grant_id": grant_id, "origin": SITE, "policy_versions": {}}

    fresh = _grant(api, headers)
    assert fresh.status_code == 201
    assert fresh.json()["grant"]["grant_id"] != grant_id


def test_someone_elses_grant_is_invisible_and_a_404(client, pg_store):
    api, headers = client
    grant_id = _grant(api, headers).json()["grant"]["grant_id"]

    assert api.get("/devices/site-grants", headers=headers[OTHER]).json()["items"] == []
    stolen = api.delete(f"/devices/site-grants/{grant_id}", headers=headers[OTHER])
    assert stolen.status_code == 404
    assert api.delete("/devices/site-grants/dsg_not-an-id",
                      headers=headers[OWNER]).status_code == 404
    still = api.get("/devices/site-grants", headers=headers[OWNER]).json()["items"]
    assert [g["grant_id"] for g in still] == [grant_id]


def test_read_grants_never_widen_the_general_allowlist(client, pg_store):
    """The grant is valid for READ jobs only. ``allowlist.origins`` is honoured for
    every effect, so a grant origin landing there would let a write job act on a site
    the person only agreed to read."""
    api, headers = client
    device_id = link_machine(api, headers[OWNER], username=OWNER,
                             requested_caps=["replay_web"])["device_id"]

    _grant(api, headers)

    pack = _pack(pg_store, device_id)
    assert SITE not in pack["allowlist"]["origins"]
    with pg_store._conn() as conn:
        assert enrolment.read_grant_origins(pg_store, conn, tenant_id=TENANT,
                                            user_sub=OWNER) == [SITE]


def test_read_grant_origins_are_the_owners_live_ones_minus_the_catalog(client, pg_store):
    api, headers = client
    catalog = "https://portal.catalog.test"
    with pg_store._conn() as conn:
        pg_store._exec(
            conn, "INSERT INTO portal_catalog (source_system, display_name, login_url, "
            "tenant_id) VALUES (?,?,?,?) ON CONFLICT DO NOTHING",
            ("site-grant-catalog", "Catalog", f"{catalog}/login", TENANT))
    _grant(api, headers, catalog)                       # already allowed for every job
    _grant(api, headers, "https://b.example.test")
    gone = _grant(api, headers, "https://gone.example.test").json()["grant"]["grant_id"]
    api.delete(f"/devices/site-grants/{gone}", headers=headers[OWNER])
    _grant(api, headers, "https://a.example.test")
    _grant(api, headers, "https://other.example.test", who=OTHER)

    with pg_store._conn() as conn:
        mine = enrolment.read_grant_origins(pg_store, conn, tenant_id=TENANT,
                                            user_sub=OWNER)
        raw = site_grants.read_origins_for(pg_store, conn, tenant_id=TENANT,
                                           user_sub=OWNER)
    assert mine == ["https://a.example.test", "https://b.example.test"]
    assert raw == ["https://a.example.test", "https://b.example.test", catalog]


def test_too_many_live_grants_is_a_conflict(client, pg_store, monkeypatch):
    api, headers = client
    monkeypatch.setattr(site_grants, "MAX_ACTIVE_GRANTS", 2)
    assert _grant(api, headers, "https://a.example.test").status_code == 201
    assert _grant(api, headers, "https://b.example.test").status_code == 201

    refused = _grant(api, headers, "https://c.example.test")

    assert refused.status_code == 409
    # The same site again is still the idempotent answer, not a conflict.
    assert _grant(api, headers, "https://a.example.test").status_code == 200


# ── the pack carries the grants: ``allowlist.read_origins`` (C2, stage-1F1 §3.1) ──

def test_build_pack_emits_read_origins_only_when_there_is_one():
    base = {"tenant_id": TENANT, "policy_version": 1, "capabilities": ["replay_web"],
            "origins": ["https://portal.catalog.test"]}
    assert "read_origins" not in policy.build_pack(**base)["allowlist"]
    assert "read_origins" not in policy.build_pack(**base, read_origins=[])["allowlist"]
    # an origin already allowed for every job needs no read-only marking
    assert "read_origins" not in policy.build_pack(
        **base, read_origins=["https://portal.catalog.test"])["allowlist"]
    pack = policy.build_pack(**base, read_origins=[
        "https://b.example.test", SITE, "https://portal.catalog.test", SITE])
    assert pack["allowlist"]["read_origins"] == ["https://b.example.test", SITE]
    assert pack["allowlist"]["origins"] == ["https://portal.catalog.test"]
    # a machine that may not browse gets no web origin of either kind
    blind = policy.build_pack(**{**base, "capabilities": ["file.read"]}, read_origins=[SITE])
    assert blind["allowlist"] == {"origins": [], "apps": []}


def test_a_pack_with_read_origins_is_a_shape_the_contract_admits(monkeypatch):
    """Boundary (rules §8.5): the host parses into the type generated from
    ``policy-pack.schema.json`` BEFORE the signature check — a field the contract does
    not know would deny every job on the machine. Red when ``make contracts-gen`` was
    not run after the schema gained ``read_origins``."""
    from contracts.generated.python.schemas import PolicyPack

    device_env(monkeypatch)  # the Edge signing key
    signed = policy.sign_pack(policy.build_pack(
        tenant_id=TENANT, policy_version=1, capabilities=["replay_web"],
        read_origins=[SITE]))
    assert [o.root for o in PolicyPack.model_validate(signed).allowlist.read_origins] == [SITE]
    old = policy.sign_pack(policy.build_pack(
        tenant_id=TENANT, policy_version=1, capabilities=["replay_web"]))
    assert not PolicyPack.model_validate(old).allowlist.read_origins


def test_a_site_grant_reaches_the_pack_as_a_read_origin_and_a_revoke_clears_it(
        client, pg_store):
    api, headers = client
    device_id = link_machine(api, headers[OWNER], username=OWNER,
                             requested_caps=["replay_web"])["device_id"]
    assert "read_origins" not in _pack(pg_store, device_id)["allowlist"]

    grant_id = _grant(api, headers).json()["grant"]["grant_id"]

    pack = _pack(pg_store, device_id)
    assert pack["allowlist"]["read_origins"] == [SITE]
    assert SITE not in pack["allowlist"]["origins"]
    assert policy.verify_pack(pack) is True

    api.delete(f"/devices/site-grants/{grant_id}", headers=headers[OWNER])

    pack = _pack(pg_store, device_id)
    assert "read_origins" not in pack["allowlist"]
    assert policy.verify_pack(pack) is True


def test_other_publishers_carry_the_read_origins_forward(client, pg_store):
    """A capability change (``PATCH /devices/{id}``) and a folder grant
    (``PUT /devices/{id}/grants``) know nothing about site grants; they must not
    silently revoke one (``publish(read_origins=None)`` carries the previous value)."""
    api, headers = client
    device_id = link_machine(api, headers[OWNER], username=OWNER,
                             requested_caps=["replay_web", "file.read"])["device_id"]
    _grant(api, headers)

    patched = api.patch(f"/devices/{device_id}", headers=headers[OWNER],
                        json={"capabilities": ["replay_web", "file.read", "file.write"]})
    assert patched.status_code == 200, patched.text
    assert _pack(pg_store, device_id)["allowlist"]["read_origins"] == [SITE]

    assert api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
                   json={"grants": [{"root": "/Users/an/Tải về"}]}).status_code == 200
    pack = _pack(pg_store, device_id)
    assert pack["allowlist"]["read_origins"] == [SITE]
    assert [g["root"] for g in pack["grants"]] == ["/Users/an/Tải về"]
    assert policy.verify_pack(pack) is True


def test_a_machine_linked_after_the_grant_gets_it_at_enrolment(client, pg_store):
    api, headers = client
    _grant(api, headers)

    device_id = link_machine(api, headers[OWNER], username=OWNER,
                             requested_caps=["replay_web"])["device_id"]

    pack = _pack(pg_store, device_id)
    assert pack["policy_version"] == 1
    assert pack["allowlist"]["read_origins"] == [SITE]
