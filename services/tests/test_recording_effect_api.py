"""TD-0674 (B 2026-10-21) — the read/write classification of a recording, at the HTTP
boundary: ``POST /devices/recordings`` stores it, the session list returns it,
``PUT /devices/recordings/{id}/effect`` changes it, and replacing a recording's steps
(``PUT /skills/{skill_id}/recordings/{id}``) re-classifies it fail-closed.

Red when reverted:

* the ``effect`` column in the POST insert → ``test_post_stores_*``;
* ``r.effect`` in ``step_recordings.list_for_session`` → ``test_the_session_list_*``;
* the frozen check in ``recording_effect.set_effect`` → ``test_read_on_a_frozen_*``;
* the audit call in the route → ``test_set_effect_is_audited``;
* ``effect=%s`` in the in-place PUT → ``test_replacing_the_steps_resets_*``;
* the fork's ``effect`` in ``copy_on_write`` → ``test_a_fork_takes_the_bodys_*``.
"""
from __future__ import annotations

import pytest

from services.runtime.skills import store as skills

from ._de_support import (
    ADMIN, OWNER, TENANT, device_client, device_env, ensure_pairing_schema,
    register_device_permissions,
)

register_device_permissions()

SESSION = "ts_teach_e2e_dev_effect"
STEPS = [{"seq": 1, "action": "navigate", "url": "https://portal.example.test/report"},
         {"seq": 2, "action": "click", "selectors": [{"strategy": "text", "value": "Tải về"}]}]
EDITED = [*STEPS, {"seq": 3, "action": "download"}]


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    from services.api import teams_session_store
    monkeypatch.setenv("AGENTOS_DB_URL", pg_store.dsn)
    teams_session_store.reset_store()
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


def _skill(pg_store) -> str:
    return skills.create_skill(pg_store, TENANT, skill_type="fetch", name="e2e-dev effect",
                               actor_sub=OWNER)["skill_id"]


def _post(api, headers, **body) -> dict:
    response = api.post("/devices/recordings", headers=headers[OWNER],
                        json={"steps": STEPS, "name": "e2e-dev effect", **body})
    assert response.status_code == 201, response.text
    return response.json()


def _row(pg_store, recording_id: str) -> dict:
    with pg_store._conn() as c:
        return dict(pg_store._fetchone(
            c, "SELECT effect, status, recorded_steps, parent_recording_id "
            "FROM skill_recordings WHERE id = ?", (recording_id,)))


def _set_status(pg_store, recording_id: str, status: str) -> None:
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE skill_recordings SET status = ? WHERE id = ?",
                       (status, recording_id))


@pytest.mark.parametrize("effect", ["read", "write", None])
def test_post_stores_the_classification_as_given(client, pg_store, effect):
    api, headers = client
    body = {"effect": effect} if effect else {}
    saved = _post(api, headers, skill_id=_skill(pg_store), **body)
    assert _row(pg_store, saved["recording_id"])["effect"] == effect


def test_post_refuses_an_unknown_classification(client, pg_store):
    api, headers = client
    response = api.post("/devices/recordings", headers=headers[OWNER],
                        json={"steps": STEPS, "skill_id": _skill(pg_store), "effect": "maybe"})
    assert response.status_code == 422


def test_the_session_list_carries_the_classification(client, pg_store):
    api, headers = client
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO team_sessions (id, tenant_id, data) VALUES (?,?,?)",
                       (SESSION, TENANT, pg_store._json({})))
    _post(api, headers, teach_session_id=SESSION, step_key="tai_bk", effect="read")
    _post(api, headers, teach_session_id=SESSION, step_key="gui_tk")
    listed = api.get(f"/devices/recordings/sessions/{SESSION}", headers=headers[OWNER])
    assert listed.status_code == 200, listed.text
    assert {r["step_key"]: r["effect"] for r in listed.json()["steps"]} == {
        "tai_bk": "read", "gui_tk": None}


def test_set_effect_is_audited(client, pg_store):
    api, headers = client
    saved = _post(api, headers, skill_id=_skill(pg_store))
    rid = saved["recording_id"]
    response = api.put(f"/devices/recordings/{rid}/effect", headers=headers[OWNER],
                       json={"effect": "read"})
    assert response.status_code == 200, response.text
    assert response.json() == {"recording_id": rid, "effect": "read"}
    assert _row(pg_store, rid)["effect"] == "read"
    with pg_store._conn() as c:
        [audit] = [dict(r) for r in pg_store._fetchall(
            c, "SELECT tenant_id, payload_json FROM audit_events "
            "WHERE event_type = 'recording.effect_changed'", ())]
    payload = audit["payload_json"]
    payload = payload if isinstance(payload, dict) else __import__("json").loads(payload)
    assert audit["tenant_id"] == TENANT
    assert payload == {"recording_id": rid, "from": None, "to": "read"}


def test_read_on_a_frozen_recording_is_a_409_write_is_always_allowed(client, pg_store):
    """Loosening a recording a pinned run replays is refused; tightening is not."""
    api, headers = client
    rid = _post(api, headers, skill_id=_skill(pg_store))["recording_id"]
    _set_status(pg_store, rid, "active")
    refused = api.put(f"/devices/recordings/{rid}/effect", headers=headers[OWNER],
                      json={"effect": "read"})
    assert refused.status_code == 409, refused.text
    assert _row(pg_store, rid)["effect"] is None
    allowed = api.put(f"/devices/recordings/{rid}/effect", headers=headers[OWNER],
                      json={"effect": "write"})
    assert allowed.status_code == 200 and _row(pg_store, rid)["effect"] == "write"


def test_set_effect_is_tenant_scoped_and_gated(client, pg_store):
    api, headers = client
    rid = _post(api, headers, skill_id=_skill(pg_store))["recording_id"]
    other_tenant = api.put(f"/devices/recordings/{rid}/effect", headers=headers[ADMIN],
                           json={"effect": "write"})
    assert other_tenant.status_code == 404
    assert api.put(f"/devices/recordings/{rid}/effect",
                   json={"effect": "write"}).status_code == 401
    assert api.put(f"/devices/recordings/{rid}/effect", headers=headers[OWNER],
                   json={"effect": "read", "x": 1}).status_code == 422


def test_replacing_the_steps_resets_the_classification(client, pg_store):
    """A changed form is re-classified fail-closed: the body's value, else NULL."""
    api, headers = client
    skill_id = _skill(pg_store)
    rid = _post(api, headers, skill_id=skill_id, effect="read")["recording_id"]
    api.put(f"/skills/{skill_id}/recordings/{rid}", headers=headers[OWNER],
            json={"recorded_steps": EDITED}).raise_for_status()
    assert _row(pg_store, rid)["effect"] is None
    api.put(f"/skills/{skill_id}/recordings/{rid}", headers=headers[OWNER],
            json={"recorded_steps": STEPS, "effect": "read"}).raise_for_status()
    assert _row(pg_store, rid)["effect"] == "read"
    api.put(f"/skills/{skill_id}/recordings/{rid}", headers=headers[OWNER],
            json={"session_phase_end": 0}).raise_for_status()
    assert _row(pg_store, rid)["effect"] == "read"  # no new steps: classification kept


def test_a_fork_takes_the_bodys_classification_never_the_parents(client, pg_store):
    api, headers = client
    skill_id = _skill(pg_store)
    parent = _post(api, headers, skill_id=skill_id, effect="read")["recording_id"]
    _set_status(pg_store, parent, "active")
    forked = api.put(f"/skills/{skill_id}/recordings/{parent}", headers=headers[OWNER],
                     json={"recorded_steps": EDITED}).json()
    assert forked["copy_on_write"] is True
    assert _row(pg_store, forked["recording_id"])["effect"] is None
    assert _row(pg_store, parent)["effect"] == "read"  # the frozen row is untouched
    again = api.put(f"/skills/{skill_id}/recordings/{parent}", headers=headers[OWNER],
                    json={"recorded_steps": EDITED, "effect": "read"}).json()
    assert _row(pg_store, again["recording_id"])["effect"] == "read"
