"""``PUT /devices/{device_id}/grants`` — the folders one machine may touch.

Spec `docs/specs/v3-device-execution.html` O-6 / task **DE-5**. The surface
shipped without a single test (review finding P2-2), which matters more here
than almost anywhere else: it is the ONLY way a folder can ever become readable
on somebody's laptop, and what it writes is a **signed** statement the Cowork
host then enforces deny-by-default. Nothing downstream can catch a mistake made
here — a wrong grant is simply authorised.

What each test is red for:

| Test | Red when… |
|---|---|
| `test_a_granted_folder_lands_in_a_freshly_signed_pack` | the publish or the signature goes |
| `test_changing_the_capabilities_keeps_the_folders` | `publish` stops carrying grants forward (P1-1) |
| `test_sending_a_narrower_set_takes_a_folder_back` | replace turns into append |
| `test_the_same_folder_twice_is_the_same_grant` | the id stops being derived from root+mode |
| `test_a_relative_root_or_a_parent_segment_is_refused` | the path check is loosened |
| `test_a_revoked_machine_cannot_be_granted_anything` | revocation stops being final |
| `test_someone_elses_machine_is_a_404` | the ownership scope goes |
| `test_the_server_bound_matches_the_published_bound` | the contract and `MAX_GRANTS` drift |
"""
from __future__ import annotations

import pathlib

import pytest

from services.api.routes_device_grants import MAX_GRANTS, MAX_PATTERNS
from services.runtime.devices import policy_pack as policy

from ._de_support import (
    ADMIN, OTHER, OWNER, TENANT, device_client, device_env,
    ensure_pairing_schema, link_machine, register_device_permissions,
)

register_device_permissions()


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


def _pack(pg_store, device_id: str, *, user_sub: str = OWNER) -> dict:
    """The pack in force for one machine — what the gateway would ship."""
    with pg_store._conn() as conn:
        return policy.active_pack(pg_store, conn, tenant_id=TENANT,
                                  device_id=device_id, user_sub=user_sub) or {}


def _link(api, headers: dict, *, who: str = OWNER, seed: bytes | None = None,
          caps: list[str] | None = None) -> str:
    extra = {"seed": seed} if seed else {}
    return link_machine(api, headers[who], username=who,
                        requested_caps=caps or ["replay_web", "file.read"],
                        **extra)["device_id"]


# ── The folder reaches the machine as signed policy ─────────────────────────

def test_a_granted_folder_lands_in_a_freshly_signed_pack(client, pg_store):
    """The whole point: a person picks a folder and the machine is told, in
    writing it can verify."""
    api, headers = client
    device_id = _link(api, headers)

    answer = api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
                     json={"grants": [{"root": "/Users/khoi/Downloads",
                                       "mode": "read", "max_bytes": 1048576}],
                           "reason": "tải bảng kê"})

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert set(body) == {"device_id", "policy_version", "grants",
                         "applies_on_reconnect"}
    assert body["applies_on_reconnect"] is True
    pack = _pack(pg_store, device_id)
    assert [g["root"] for g in pack["grants"]] == ["/Users/khoi/Downloads"]
    assert pack["policy_version"] == body["policy_version"]
    # Signed by the Edge key, over the canonical body — the host verifies this
    # before applying a single grant.
    assert policy.verify_pack(pack) is True


def test_granting_a_folder_is_audited_with_the_roots(client, pg_store):
    """"Which folders did we hand to a laptop" is what an auditor comes for."""
    api, headers = client
    device_id = _link(api, headers)

    api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
            json={"grants": [{"root": "/data/in", "mode": "read_write"}]})

    with pg_store._conn() as conn:
        row = dict(pg_store._fetchone(
            conn,
            "SELECT payload_json FROM audit_events "
            "WHERE event_type = 'device.grants.updated' "
            "ORDER BY created_at DESC LIMIT 1", ()))
    payload = row["payload_json"]
    if isinstance(payload, str):
        import json

        payload = json.loads(payload)
    assert payload["grants"] == [{"root": "/data/in", "mode": "read_write"}]
    assert payload["device_id"] == device_id


# ── P1-1: another publisher must not take the folders away ──────────────────

def test_changing_the_capabilities_keeps_the_folders(client, pg_store):
    """Review finding **P1-1**, red when `publish` stops inheriting grants.

    A pack is replaced whole, and `PATCH /devices/{id}` republishes it to carry
    a capability change. Before the fix that republish shipped `grants: []`, so
    approving `file.write` silently revoked the folder the person had just
    picked — and the next `file_read` step degraded with `grant_miss` that
    nobody had decided.
    """
    api, headers = client
    device_id = _link(api, headers)
    api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
            json={"grants": [{"root": "/Users/khoi/Downloads"}]})

    patched = api.patch(f"/devices/{device_id}", headers=headers[OWNER],
                        json={"capabilities": ["replay_web", "file.read",
                                               "file.write"]})

    assert patched.status_code == 200, patched.text
    pack = _pack(pg_store, device_id)
    assert [g["root"] for g in pack["grants"]] == ["/Users/khoi/Downloads"], \
        "đổi quyền không được xoá thư mục đã cấp"
    # The capability change did land, and the pack is still signed.
    assert pack["approval"]["write_effects"] == "ask"
    assert policy.verify_pack(pack) is True


def test_renaming_a_machine_keeps_the_folders(client, pg_store):
    """A rename does not republish the pack at all — asserted, not assumed.

    Nothing in the pack carries a display name, so there is nothing to re-sign;
    this test is the guard that a future "republish on every patch" would have
    to keep the folders (and, unlike the capability case above, it stays green
    today for the different reason that no publish happens).
    """
    api, headers = client
    device_id = _link(api, headers)
    api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
            json={"grants": [{"root": "/data/in"}]})

    api.patch(f"/devices/{device_id}", headers=headers[OWNER],
              json={"display_name": "Máy ở nhà"})

    assert [g["root"] for g in _pack(pg_store, device_id)["grants"]] == \
        ["/data/in"]


# ── Replace, not append ─────────────────────────────────────────────────────

def test_sending_a_narrower_set_takes_a_folder_back(client, pg_store):
    """One verb covers granting, narrowing and taking back."""
    api, headers = client
    device_id = _link(api, headers)
    api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
            json={"grants": [{"root": "/a"}, {"root": "/b"}]})

    api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
            json={"grants": [{"root": "/b"}]})

    assert [g["root"] for g in _pack(pg_store, device_id)["grants"]] == ["/b"]


def test_an_empty_set_clears_every_folder(client, pg_store):
    """An explicit `[]` is "take them all back" — distinct from a publisher that
    simply does not mention folders (which inherits)."""
    api, headers = client
    device_id = _link(api, headers)
    api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
            json={"grants": [{"root": "/a"}]})

    api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
            json={"grants": []})

    assert _pack(pg_store, device_id)["grants"] == []


def test_the_same_folder_twice_is_the_same_grant(client, pg_store):
    """The id is derived from root+mode, so re-saving is byte-identical and a
    duplicate in one body collapses."""
    api, headers = client
    device_id = _link(api, headers)

    first = api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
                    json={"grants": [{"root": "/data/in"},
                                     {"root": "/data/in/", "mode": "read"}]})
    second = api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
                     json={"grants": [{"root": "/data/in"}]})

    assert first.json()["grants"] == second.json()["grants"]
    assert len(first.json()["grants"]) == 1, "trùng (root, mode) phải gộp"
    # A new version every publish — the host refuses one that moved backwards.
    assert second.json()["policy_version"] > first.json()["policy_version"]


# ── What the server refuses ─────────────────────────────────────────────────

@pytest.mark.parametrize("root", [
    "relative/path",
    "/data/../../etc",
    "../etc/passwd",
    "/data/\u0000x",
    "   ",
])
def test_a_relative_root_or_a_parent_segment_is_refused(client, root):
    """Fail loud, never silently rewrite.

    The host would refuse these anyway, and a grant nobody can use is worse than
    a rejected request: it reads as "granted" in the Portal and denies on the
    machine.
    """
    api, headers = client
    device_id = _link(api, headers)

    outcome = api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
                      json={"grants": [{"root": root}]})

    assert outcome.status_code == 400, outcome.text


def test_a_windows_root_is_accepted_as_absolute(client, pg_store):
    """`C:\\Users\\…` is absolute too — the machine may be either OS."""
    api, headers = client
    device_id = _link(api, headers)

    answer = api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
                     json={"grants": [{"root": "C:\\Users\\khoi\\Downloads"}]})

    assert answer.status_code == 200, answer.text
    assert _pack(pg_store, device_id)["grants"][0]["root"] == \
        "C:\\Users\\khoi\\Downloads"


def test_an_unknown_mode_is_refused_by_the_body(client):
    api, headers = client
    device_id = _link(api, headers)

    outcome = api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
                      json={"grants": [{"root": "/a", "mode": "execute"}]})

    assert outcome.status_code == 422, outcome.text


def test_more_folders_than_the_bound_are_refused(client):
    api, headers = client
    device_id = _link(api, headers)

    outcome = api.put(
        f"/devices/{device_id}/grants", headers=headers[OWNER],
        json={"grants": [{"root": f"/d{i}"} for i in range(MAX_GRANTS + 1)]})

    assert outcome.status_code == 422, outcome.text


def test_the_server_bound_matches_the_published_bound():
    """A contract that allowed more than the server does would be a `422` no
    client could predict (review finding P2-1)."""
    import yaml

    root = pathlib.Path(__file__).resolve().parents[2]
    spec = yaml.safe_load(
        (root / "contracts" / "openapi" / "agentos-core.yaml").read_text("utf-8"))
    schemas = spec["components"]["schemas"]

    assert schemas["DeviceGrantsReplace"]["properties"]["grants"]["maxItems"] \
        == MAX_GRANTS
    assert schemas["DeviceGrant"]["properties"]["patterns"]["maxItems"] \
        == MAX_PATTERNS


def test_a_revoked_machine_cannot_be_granted_anything(client, pg_store):
    """Handing a retired machine a fresh pack would un-revoke it in everything
    but name."""
    api, headers = client
    device_id = _link(api, headers)
    api.patch(f"/devices/{device_id}", headers=headers[OWNER],
              json={"status": "revoked"})

    outcome = api.put(f"/devices/{device_id}/grants", headers=headers[OWNER],
                      json={"grants": [{"root": "/data/in"}]})

    assert outcome.status_code == 409, outcome.text


# ── Who may do it ───────────────────────────────────────────────────────────

def test_someone_elses_machine_is_a_404(client, pg_store):
    """Not a 403: the existence of a colleague's laptop is not this caller's
    business."""
    api, headers = client
    theirs = _link(api, headers, who=OTHER, seed=bytes([41]) * 32)

    outcome = api.put(f"/devices/{theirs}/grants", headers=headers[OWNER],
                      json={"grants": [{"root": "/data/in"}]})

    assert outcome.status_code == 404, outcome.text
    assert _pack(pg_store, theirs, user_sub=OTHER)["grants"] == []


def test_the_route_needs_a_token_at_all(client):
    api, headers = client
    device_id = _link(api, headers)

    assert api.put(f"/devices/{device_id}/grants",
                   json={"grants": []}).status_code == 401


def test_it_may_grant_for_a_machine_it_does_not_own(client, pg_store):
    """`devices.manage` is the IT posture — and it is the ADMIN tenant's own
    machine here, because a cross-tenant read is a 404 by design."""
    api, headers = client
    from services.api.auth import make_dev_token

    admin_headers = {"Authorization": f"Bearer {make_dev_token(ADMIN)}"}
    linked = link_machine(api, admin_headers, username=ADMIN,
                          display_name="Máy IT", seed=bytes([51]) * 32)

    answer = api.put(f"/devices/{linked['device_id']}/grants",
                     headers=admin_headers,
                     json={"grants": [{"root": "/srv/share"}]})

    assert answer.status_code == 200, answer.text
    assert answer.json()["grants"][0]["root"] == "/srv/share"
