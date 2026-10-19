"""``/devices`` HTTP behaviour — default-DENY, ownership, and the IT scope.

The permission *gate* is asserted structurally (`require_permission` resolving a
registered key through the real evaluator) as well as behaviourally, because a
route that quietly fell back to `current_principal` would still answer 200 for a
signed-in caller and look fine.
"""
from __future__ import annotations

import pytest

from services.tests._de_support import (
    ADMIN, ADMIN_TENANT, OTHER, OWNER, PUBKEY_A, PUBKEY_B, TENANT,
    device_client, device_env, device_keypair, ensure_pairing_schema,
    link_machine, register_device_permissions, seed_device,
)


@pytest.fixture
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


def _link(c, headers, *, username=OWNER, **kwargs):
    """Link a machine through the published two-step exchange.

    `POST /devices/enroll` redeems a pairing token and proves key possession
    (`contracts/openapi/agentos-core.yaml`), so a test that posted a bare public
    key would be exercising a path the Cowork host does not use and the server
    does not have.
    """
    return link_machine(c, headers, username=username, **kwargs)


def _device(c, headers, device_id):
    """The device row as the contract shapes it (`GET /devices/{id}`).

    Enrolment answers with `DeviceEnrollResponse` — the credential and where to
    dial — so the ROW is read back here rather than asserted on that reply.
    """
    response = c.get(f"/devices/{device_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# ── Auth: nothing here is reachable without a token ─────────────────────────

def test_every_route_requires_auth(client):
    c, _ = client
    assert c.post("/devices/pairings",
                  json={"display_name": "x"}).status_code == 401
    assert c.post("/devices/enroll", json={"pairing_token": "t",
                                           "pubkey_ed25519": PUBKEY_A,
                                           "proof": "p" * 32}).status_code == 401
    assert c.get("/devices").status_code == 401
    assert c.get("/devices/dev_0123456789abcdef").status_code == 401
    assert c.patch("/devices/dev_0123456789abcdef",
                   json={"status": "revoked"}).status_code == 401
    assert c.post("/devices/jobs/ej_0123456789abcdef/retry").status_code == 401


def test_routes_are_permission_gated_not_merely_authenticated(client):
    """RED if a route drops back to `current_principal`: the device routes must
    resolve a NAMED permission through the RBAC matrix."""
    from unittest.mock import patch

    from services.api._device_permissions import DEVICE_PERMISSION_KEYS
    from services.api.permissions import PERMISSIONS

    register_device_permissions()
    for key in DEVICE_PERMISSION_KEYS:
        assert key in PERMISSIONS, f"{key} chưa có trong sổ quyền"

    c, headers = client
    with patch("services.api.authz_evaluator.authorize") as authorize:
        authorize.return_value = type("D", (), {"allow": False, "allowed_roles": ()})()
        assert c.get("/devices", headers=headers[OWNER]).status_code == 403
        assert c.post("/devices/pairings", json={"display_name": "x"},
                      headers=headers[OWNER]).status_code == 403


def test_devices_manage_defaults_to_it_only(client):
    """ADR-0066 §2: managing somebody else's machine is `platform.admin` only."""
    from services.api.permissions import PERMISSIONS

    register_device_permissions()
    manage = PERMISSIONS["devices.manage"]
    assert manage.default_roles == ("platform.admin",)
    assert manage.open_to_all is False
    assert manage.admin_floor is True
    # Linking your own machine is self-service, so it is open to any app role.
    assert PERMISSIONS["devices.link"].open_to_all is True


# ── Enrol ───────────────────────────────────────────────────────────────────

def test_enrol_links_the_machine_to_the_caller_and_returns_201(client):
    c, headers = client
    linked = _link(c, headers[OWNER], display_name="MacBook của Khôi")

    assert linked["device_id"].startswith("dev_")
    assert linked["status"] == "active"
    # Default grant is the two browser capabilities BYOT needs — not the
    # filesystem, and not screen capture.
    assert linked["approved_caps"] == ["record_web", "replay_web"]

    device = _device(c, headers[OWNER], linked["device_id"])
    assert device["user_sub"] == OWNER
    assert device["display_name"] == "MacBook của Khôi"
    # `tenant_id` is server bookkeeping and is NOT in the published `Device`
    # shape, which forbids unknown members.
    assert "tenant_id" not in device


def test_enrol_never_returns_key_material(client):
    """The public key is harmless, but the row's key column is still not part of
    the read shape — a list endpoint has no reason to ship key material.

    Nor does the enrolment reply: it carries the machine's own credential and the
    server's PUBLIC signing key, and nothing that could be used to impersonate
    either side.
    """
    c, headers = client
    linked = _link(c, headers[OWNER])
    assert "pubkey_ed25519" not in linked

    device = _device(c, headers[OWNER], linked["device_id"])
    assert "pubkey_ed25519" not in device
    assert device["pubkey_fp"]

    listed = c.get("/devices", headers=headers[OWNER]).json()["items"][0]
    assert "pubkey_ed25519" not in listed


def test_enrol_cannot_choose_its_owner_or_its_status(client):
    """`extra="forbid"`: a client cannot smuggle in a server-decided field."""
    c, headers = client
    base = {"pairing_token": "t", "pubkey_ed25519": PUBKEY_A, "proof": "p" * 32}
    for smuggled in ({"user_sub": OTHER}, {"status": "active"},
                     {"tenant_id": "long_chau"}, {"capabilities": ["file.write"]}):
        response = c.post("/devices/enroll", json=base | smuggled,
                          headers=headers[OWNER])
        assert response.status_code == 422, f"{smuggled}: {response.text}"


def test_enrol_rejects_a_key_that_is_not_ed25519(client):
    """A key of the wrong length or alphabet cannot prove possession, so it is
    refused at the proof step — before any row is written."""
    c, headers = client
    created = c.post("/devices/pairings", json={"display_name": "Máy"},
                     headers=headers[OWNER])
    token = created.json()["deep_link"].split("code=", 1)[1]
    key, _ = device_keypair()
    from services.runtime.devices.enrolment import enrol_proof_payload
    import base64
    proof = base64.urlsafe_b64encode(
        key.sign(enrol_proof_payload(token, OWNER))).decode().rstrip("=")

    for bad in ("A" * 60, "!" * 43):
        response = c.post("/devices/enroll", headers=headers[OWNER], json={
            "pairing_token": token, "pubkey_ed25519": bad, "proof": proof})
        assert response.status_code == 403, f"{bad}: {response.text}"


def test_enrol_rejects_a_capability_the_server_does_not_know(client):
    """A word outside the closed set is refused, never stored and ignored —
    silent widening is the escalation ADR-0066 §3 forbids.

    The capability set is chosen when the PERSON asks for a pairing, so that is
    where the closed vocabulary is enforced.
    """
    c, headers = client
    response = c.post("/devices/pairings", headers=headers[OWNER],
                      json={"display_name": "Máy",
                            "requested_caps": ["replay_web", "root"]})
    assert response.status_code == 400
    assert "root" in response.text


def test_re_enrolling_the_same_key_is_idempotent(client):
    """A Cowork restart must not add a second laptop to the list.

    A fresh pairing each time (they are single-use) but the SAME machine key, so
    the fingerprint recognises the laptop. The credential, however, is reissued
    — and the old one stops working, which is what `credential_kid` is for.
    """
    c, headers = client
    first = _link(c, headers[OWNER], display_name="MacBook của Khôi")
    second = _link(c, headers[OWNER], display_name="MacBook (đổi tên)")

    assert second["device_id"] == first["device_id"]
    assert second["credential_kid"] != first["credential_kid"]
    device = _device(c, headers[OWNER], second["device_id"])
    assert device["display_name"] == "MacBook (đổi tên)"
    assert device["credential_kid"] == second["credential_kid"]
    assert len(c.get("/devices", headers=headers[OWNER]).json()["items"]) == 1


# ── List / read scope ───────────────────────────────────────────────────────

def test_the_list_shows_only_my_machines(client, pg_store):
    c, headers = client
    mine = seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_A)
    seed_device(pg_store, user_sub=OTHER, pubkey=PUBKEY_B)

    items = c.get("/devices", headers=headers[OWNER]).json()["items"]
    assert [d["device_id"] for d in items] == [mine]


def test_reading_someone_elses_machine_is_a_404_not_a_403(client, pg_store):
    """Whether an id exists in another person's roster is itself information."""
    c, headers = client
    theirs = seed_device(pg_store, user_sub=OTHER, pubkey=PUBKEY_B)
    assert c.get(f"/devices/{theirs}", headers=headers[OWNER]).status_code == 404


def test_the_tenant_wide_view_needs_devices_manage(client, pg_store):
    c, headers = client
    seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_A)
    response = c.get("/devices?scope=tenant", headers=headers[OWNER])
    assert response.status_code == 403
    assert "devices.manage" in response.text


def test_it_sees_every_machine_in_its_tenant(client, pg_store):
    c, headers = client
    one = seed_device(pg_store, user_sub=OWNER, tenant_id=ADMIN_TENANT,
                      pubkey=PUBKEY_A)
    two = seed_device(pg_store, user_sub=OTHER, tenant_id=ADMIN_TENANT,
                      pubkey=PUBKEY_B)
    items = c.get("/devices?scope=tenant", headers=headers[ADMIN]).json()["items"]
    assert {d["device_id"] for d in items} == {one, two}


def test_an_unknown_scope_is_rejected_by_the_route_not_interpreted(client):
    c, headers = client
    assert c.get("/devices?scope=everything",
                 headers=headers[OWNER]).status_code == 422


# ── The filters the contract publishes (review finding P1-3) ────────────────

def test_filtering_by_user_sub_is_an_it_view_not_a_silent_self_view(
        client, pg_store):
    """`?user_sub=` names somebody else, so it needs `devices.manage`.

    The contract has published this parameter all along while the handler read
    neither it nor `status` — and FastAPI drops an unknown query parameter, so a
    non-IT caller filtering by `user_sub` got a 200 carrying *their own*
    machines: the answer to a question nobody asked. Red if the parameter goes
    back to being ignored.
    """
    c, headers = client
    seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_A)
    seed_device(pg_store, user_sub=OTHER, pubkey=PUBKEY_B)

    refused = c.get(f"/devices?user_sub={OTHER}", headers=headers[OWNER])

    assert refused.status_code == 403, refused.text
    assert "devices.manage" in refused.text


def test_it_can_filter_the_roster_to_one_person(client, pg_store):
    """And the filter actually narrows, rather than being accepted and dropped."""
    c, headers = client
    seed_device(pg_store, user_sub=OWNER, tenant_id=ADMIN_TENANT,
                pubkey=PUBKEY_A)
    theirs = seed_device(pg_store, user_sub=OTHER, tenant_id=ADMIN_TENANT,
                         pubkey=PUBKEY_B)

    items = c.get(f"/devices?user_sub={OTHER}",
                  headers=headers[ADMIN]).json()["items"]

    assert [d["device_id"] for d in items] == [theirs]


def test_an_unknown_status_filter_is_refused_rather_than_answered_empty(client,
                                                                        pg_store):
    """"You asked for a state that does not exist" and "this person has no
    machines" must not look the same."""
    c, headers = client
    seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_A)

    assert c.get("/devices?status=banana",
                 headers=headers[OWNER]).status_code == 400


def test_the_status_filter_overrides_the_revoked_exclusion(client, pg_store):
    """`?status=revoked` answers the question that was asked.

    The default page hides revoked machines; a client that explicitly asks for
    them must not get an empty list because of that default — intersecting the
    two would be the worst of both answers.
    """
    c, headers = client
    device_id = seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_A)
    c.patch(f"/devices/{device_id}", headers=headers[OWNER],
            json={"status": "revoked"})

    default_page = c.get("/devices", headers=headers[OWNER]).json()
    revoked_page = c.get("/devices?status=revoked",
                         headers=headers[OWNER]).json()
    active_page = c.get("/devices?status=active", headers=headers[OWNER]).json()

    assert default_page["items"] == []
    assert [d["device_id"] for d in revoked_page["items"]] == [device_id]
    assert active_page["items"] == []


def test_presence_is_derived_from_the_heartbeat_not_from_the_client(client, pg_store):
    """Presence travels as `last_seen_at`, never as a client-settable flag.

    The published `Device` schema forbids unknown members, so the derived
    `online` boolean the registry computes stays server-side until the contract
    gains it (handoff IR-D2); `last_seen_at` is what a reader uses meanwhile,
    and it is written only by the gateway's presence beat.
    """
    c, headers = client
    seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_A, online=True)
    assert c.get("/devices", headers=headers[OWNER]
                  ).json()["items"][0]["last_seen_at"] is not None

    with pg_store._conn() as conn:
        pg_store._exec(conn, "UPDATE edge_devices SET last_seen_at = NULL", ())
    assert c.get("/devices", headers=headers[OWNER]
                  ).json()["items"][0]["last_seen_at"] is None


# ── Revoke ──────────────────────────────────────────────────────────────────

def test_revoking_my_own_machine_hides_it_and_reports_what_stopped(client, pg_store):
    c, headers = client
    device_id = seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_A)

    response = c.patch(f"/devices/{device_id}",
                       json={"status": "revoked", "reason": "đổi máy"},
                       headers=headers[OWNER])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "revoked"
    assert body["revoke_reason"] == "đổi máy"
    assert body["revoked_at"] is not None
    # `revoked_by` and `cancelled_jobs` are ours, not the contract's: the reply
    # is a `Device`, which forbids unknown members.
    assert "revoked_by" not in body
    assert "cancelled_jobs" not in body
    # Revoked machines leave the default list but are still auditable.
    assert c.get("/devices", headers=headers[OWNER]).json()["items"] == []
    assert len(c.get("/devices?include_revoked=true",
                     headers=headers[OWNER]).json()["items"]) == 1


def test_i_cannot_revoke_another_persons_machine(client, pg_store):
    c, headers = client
    theirs = seed_device(pg_store, user_sub=OTHER, pubkey=PUBKEY_B)
    assert c.patch(f"/devices/{theirs}", json={"status": "revoked"},
                   headers=headers[OWNER]).status_code == 404
    # ... and it is still usable for its owner.
    assert c.get(f"/devices/{theirs}", headers=headers[OTHER]
                  ).json()["status"] == "active"


def test_it_can_revoke_a_machine_it_does_not_own(client, pg_store):
    c, headers = client
    theirs = seed_device(pg_store, user_sub=OTHER, tenant_id=ADMIN_TENANT,
                         pubkey=PUBKEY_B)
    response = c.patch(f"/devices/{theirs}",
                       json={"status": "revoked", "reason": "máy bị mất"},
                       headers=headers[ADMIN])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "revoked"
    with pg_store._conn() as conn:
        row = dict(pg_store._fetchone(
            conn, "SELECT revoked_by FROM edge_devices WHERE device_id = ?",
            (theirs,)))
    assert row["revoked_by"] == ADMIN


def test_revoking_twice_is_not_an_error(client, pg_store):
    c, headers = client
    device_id = seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_A)
    assert c.patch(f"/devices/{device_id}", json={"status": "revoked"},
                   headers=headers[OWNER]).status_code == 200
    again = c.patch(f"/devices/{device_id}", json={"status": "revoked"},
                    headers=headers[OWNER])
    assert again.status_code == 200
    assert again.json()["status"] == "revoked"


def test_revoke_writes_an_audit_row(client, pg_store):
    c, headers = client
    device_id = seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_A)
    c.patch(f"/devices/{device_id}", json={"status": "revoked", "reason": "r"},
            headers=headers[OWNER])
    with pg_store._conn() as conn:
        rows = pg_store._fetchall(
            conn,
            "SELECT event_type, actor FROM audit_events "
            "WHERE event_type = 'device.revoked'", ())
    assert [dict(r)["actor"] for r in rows] == [f"user:{OWNER}"]


def test_a_malformed_device_id_is_a_404_not_a_500(client):
    c, headers = client
    assert c.get("/devices/not-an-id", headers=headers[OWNER]).status_code == 404
    assert c.patch("/devices/..%2Fetc%2Fpasswd", json={"status": "revoked"},
                   headers=headers[OWNER]).status_code in (404, 422)
