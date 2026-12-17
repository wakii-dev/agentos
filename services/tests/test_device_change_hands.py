"""One machine, one person: the machine itself retires the link it had (#3346).

| Test | Red when… |
|---|---|
| `test_linking_for_another_person_retires_the_old_link` | `replaces` is ignored |
| `test_the_old_link_of_another_tenant_goes_too` | the old row is read in the caller's tenant |
| `test_without_the_old_key_nothing_is_retired` | the proof is not checked, or not bound |
| `test_an_old_link_already_gone_is_not_in_the_way` | an unknown or revoked key is an error |
"""
from __future__ import annotations

import base64
from urllib.parse import unquote

import pytest

from services.runtime.devices.enrolment import enrol_proof_payload, replace_proof_payload

from ._de_support import (
    ADMIN, OTHER, OWNER, device_client, device_env, device_keypair, ensure_pairing_schema,
    link_machine, register_device_permissions,
)

register_device_permissions()
NEW_SEED = b"\x2a" * 32


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


def _sign(key, payload: bytes) -> str:
    return base64.urlsafe_b64encode(key.sign(payload)).decode("ascii").rstrip("=")


def _take_over(api, headers, *, person: str, **change):
    """``person`` links the machine whose old key is the support module's default one."""
    made = api.post("/devices/pairings", headers=headers[person], json={"display_name": "Máy"})
    token = unquote(made.json()["deep_link"].split("code=", 1)[1])
    old, old_public = device_keypair()
    new, new_public = device_keypair(NEW_SEED)
    signed = {"token": token, "signer": person, "new": new_public, "key": old, **change}
    return api.post("/devices/enroll", headers=headers[person], json={
        "pairing_token": token, "pubkey_ed25519": new_public,
        "proof": _sign(new, enrol_proof_payload(token, person)),
        "replaces": {"pubkey_ed25519": old_public, "proof": _sign(
            signed["key"],
            replace_proof_payload(signed["token"], signed["signer"], signed["new"]))}})


def _rows(store) -> dict:
    with store._conn() as c:
        return {r["device_id"]: dict(r) for r in store._fetchall(
            c, "SELECT device_id, user_sub, status, revoked_by FROM edge_devices", ())}


def _audits(store) -> list[dict]:
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(
            c, "SELECT * FROM audit_events WHERE event_type = 'device.revoked'", ())]


def test_linking_for_another_person_retires_the_old_link(client, pg_store):
    api, headers = client
    old = link_machine(api, headers[OWNER], username=OWNER)["device_id"]

    answer = _take_over(api, headers, person=OTHER)

    assert answer.status_code == 201, answer.text
    assert not any(key.startswith("_") for key in answer.json())
    rows = _rows(pg_store)
    assert (rows[old]["status"], rows[old]["revoked_by"]) == ("revoked", OTHER)
    new = rows[answer.json()["device_id"]]
    assert (new["status"], new["user_sub"]) == ("active", OTHER)
    assert len(_audits(pg_store)) == 1


def test_the_old_link_of_another_tenant_goes_too(client, pg_store):
    api, headers = client
    old = link_machine(api, headers[OWNER], username=OWNER)["device_id"]
    assert _take_over(api, headers, person=ADMIN).status_code == 201
    assert _rows(pg_store)[old]["status"] == "revoked"


@pytest.mark.parametrize("change", [
    {"key": device_keypair(b"\x09" * 32)[0]}, {"token": "another"}, {"signer": OWNER},
    {"new": device_keypair(b"\x09" * 32)[1]},
])
def test_without_the_old_key_nothing_is_retired(client, pg_store, change):
    api, headers = client
    old = link_machine(api, headers[OWNER], username=OWNER)["device_id"]
    assert _take_over(api, headers, person=OTHER, **change).status_code == 403
    rows = _rows(pg_store)
    assert list(rows) == [old] and rows[old]["status"] == "active"


def test_an_old_link_already_gone_is_not_in_the_way(client, pg_store):
    api, headers = client
    assert _take_over(api, headers, person=OTHER).status_code == 201  # never known here
    assert _audits(pg_store) == []
