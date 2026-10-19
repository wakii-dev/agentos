"""`POST /devices/recordings` — the O-2 ingest for steps recorded on the machine.

Spec `docs/specs/v3-device-execution.html` O-2, answering the Cowork handoff's
IR-1(a) (`docs/_handoff/v3-cowork-teach-device-done.md` §7): before this route the
only ways to create a `skill_recordings` row were a **server-side** browser
recorder (`POST /{skill_id}/recordings/start`) — the opposite of BYOT — or a `PUT`
that can only edit a row which already exists. So a recording made in the
person's own tab had nowhere to land.

What each test pins, and what goes red without the guard:

| Test | Red when… |
|---|---|
| `test_a_recording_made_on_the_machine_lands_as_a_draft` | the insert or the draft status moves |
| `test_no_browser_is_started_for_a_device_recording` | someone routes this through `BrowserRecorder` |
| `test_the_caller_cannot_choose_the_tenant_or_the_author` | `tenant_id`/`recorded_by` stop coming from the token |
| `test_steps_that_the_replay_engine_cannot_read_are_refused` | the schema validation is dropped or made lenient |
| `test_the_login_phase_boundary_is_derived_not_trusted` | `session_phase_end` starts being read from the body |
| `test_a_recording_for_a_skill_in_another_tenant_is_a_404` | the tenant filter leaves `_assert_skill_exists` |
| `test_naming_both_owners_or_neither_is_a_400` | the owner rule is left to the DB CHECK (a 500) |
| `test_versions_do_not_collide_for_provisional_recordings` | the `MAX+1` scope stops matching the unique index |
| `test_the_route_is_permission_gated` | the dependency drops to merely authenticated |
| `test_a_saved_recording_is_audited` | the audit row stops being written in the same transaction |

Data prefix: every recording here is named `e2e-dev-*` so a parallel run on the
same cluster can tell these rows from its own (orchestrator rule).
"""
from __future__ import annotations

import pytest

from ._de_support import (
    ADMIN, ADMIN_TENANT, OTHER, OWNER, TENANT, device_client, device_env,
    ensure_pairing_schema, register_device_permissions,
)

register_device_permissions()


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


def _steps(*, with_login_marker: bool = False) -> list[dict]:
    """A minimal recording the published step schema accepts.

    Actions come from `RECORDED_STEP_SCHEMA`'s enum (`navigate`/`input`/`click`/
    `__login_phase_end`), and selectors use the `{strategy, value}` pair that
    schema requires — not a bare CSS string, which is how a hand-written fixture
    drifts from what the recorder really emits.

    `__login_phase_end` is an **action**, i.e. its own step, not a note on
    another one: `login_boundary_seq` reads the marker's `seq + 1` as the
    boundary.
    """
    steps: list[dict] = [
        {"seq": 1, "action": "navigate",
         "url": "https://portal.example.test/login"},
        {"seq": 2, "action": "input", "value": "nguoi.dung", "sensitive": True,
         "selectors": [{"strategy": "css", "value": "#user"}]},
    ]
    if with_login_marker:
        steps.append({"seq": 3, "action": "__login_phase_end"})
    steps.append({"seq": len(steps) + 1, "action": "click",
                  "selectors": [{"strategy": "text", "value": "Tải báo cáo"}]})
    return steps


def _seed_skill(pg_store, *, skill_id: str, tenant_id: str = TENANT) -> str:
    """One `skills` row, because a recording must belong to a real skill.

    Same four columns the other suites insert (`test_recording_discard.py`,
    `test_d4_workflow_scoped_bindings.py`); the rest of the table has defaults.
    `skill_type` is an FK to `skill_types`, so it has to be one of the seeded
    skill types — `fetch`, as in `test_recording_discard.py`.
    """
    with pg_store._conn() as c:
        pg_store._exec(
            c,
            "INSERT INTO skills (id, tenant_id, skill_type, name) "
            "VALUES (?,?,'fetch',?) ON CONFLICT (id) DO NOTHING",
            (skill_id, tenant_id, "e2e-dev kỹ năng thử"))
        c.commit()
    return skill_id


def _recording(pg_store, recording_id: str) -> dict:
    with pg_store._conn() as c:
        return dict(pg_store._fetchone(
            c, "SELECT * FROM skill_recordings WHERE id = ?", (recording_id,)))


# ── The happy path, and what the server decided ─────────────────────────────

def test_a_recording_made_on_the_machine_lands_as_a_draft(client, pg_store):
    api, headers = client
    skill = _seed_skill(pg_store, skill_id="sk_e2e_dev_1")

    saved = api.post("/devices/recordings", headers=headers[OWNER], json={
        "skill_id": skill, "name": "e2e-dev ghi trên máy",
        "steps": _steps(), "target_url": "https://portal.example.test/login"})

    assert saved.status_code == 201, saved.text
    body = saved.json()
    assert body["status"] == "draft"
    assert body["step_count"] == 3
    assert body["version"] == 1
    assert body["recording_id"].startswith("rec_")

    row = _recording(pg_store, body["recording_id"])
    assert row["skill_id"] == skill
    assert row["tenant_id"] == TENANT
    assert row["status"] == "draft"
    assert len(row["recorded_steps"]) == 3


def test_no_browser_is_started_for_a_device_recording(client, pg_store, monkeypatch):
    """The point of O-2: the steps were captured on the machine, so the server
    must not open a browser. A `BrowserRecorder` built here would mean the
    sign-in and the cookies were expected on the server after all."""
    skill = _seed_skill(pg_store, skill_id="sk_e2e_dev_nobrowser")
    api, headers = client
    started: list[str] = []

    import services.runtime.recording_engine as engine

    monkeypatch.setattr(
        engine.BrowserRecorder, "__init__",
        lambda self, *a, **k: started.append("built"), raising=False)

    saved = api.post("/devices/recordings", headers=headers[OWNER],
                     json={"skill_id": skill, "steps": _steps()})

    assert saved.status_code == 201, saved.text
    assert started == []


def test_the_caller_cannot_choose_the_tenant_or_the_author(client, pg_store):
    """`tenant_id` and `recorded_by` are server-decided, so there is no input for
    them: `extra="forbid"` rejects the attempt rather than ignoring it."""
    api, headers = client
    skill = _seed_skill(pg_store, skill_id="sk_e2e_dev_2")

    refused = api.post("/devices/recordings", headers=headers[OWNER], json={
        "skill_id": skill, "steps": _steps(),
        "tenant_id": ADMIN_TENANT, "recorded_by": "someone.else"})

    assert refused.status_code == 422, refused.text

    # And the honest request records the caller, not a value from the body.
    saved = api.post("/devices/recordings", headers=headers[OWNER],
                     json={"skill_id": skill, "steps": _steps()})
    row = _recording(pg_store, saved.json()["recording_id"])
    assert row["recorded_by"] == OWNER
    assert row["created_by"] == OWNER
    assert row["tenant_id"] == TENANT


# ── Validation: refuse, never repair ────────────────────────────────────────

def test_steps_that_the_replay_engine_cannot_read_are_refused(client, pg_store):
    """An action outside the schema's enum is a 422 while the person is still at
    the machine that produced it — not a stored recording that fails at replay
    time on a tax portal. The message names the offending step."""
    api, headers = client
    skill = _seed_skill(pg_store, skill_id="sk_e2e_dev_3")

    refused = api.post("/devices/recordings", headers=headers[OWNER], json={
        "skill_id": skill,
        "steps": [{"seq": 1, "action": "navigate", "url": "https://x.test"},
                  {"seq": 2, "action": "teleport"}]})

    assert refused.status_code == 422, refused.text
    assert "$[1].action" in refused.json()["detail"]
    with pg_store._conn() as c:
        assert pg_store._fetchone(
            c, "SELECT COUNT(*) AS n FROM skill_recordings WHERE skill_id = ?",
            (skill,))["n"] == 0


def test_a_step_without_an_action_is_refused(client, pg_store):
    """`action` is required by the schema; a step without one cannot be replayed
    and must not be repaired into something that can."""
    api, headers = client
    skill = _seed_skill(pg_store, skill_id="sk_e2e_dev_noaction")

    refused = api.post("/devices/recordings", headers=headers[OWNER], json={
        "skill_id": skill, "steps": [{"seq": 1, "url": "https://x.test"}]})

    assert refused.status_code == 422, refused.text


def test_an_empty_recording_is_refused(client, pg_store):
    api, headers = client
    skill = _seed_skill(pg_store, skill_id="sk_e2e_dev_empty")

    refused = api.post("/devices/recordings", headers=headers[OWNER],
                       json={"skill_id": skill, "steps": []})

    assert refused.status_code == 422, refused.text


def test_the_login_phase_boundary_is_derived_not_trusted(client, pg_store):
    """`session_phase_end` comes from the `__login_phase_end` marker through the
    one helper that owns the conversion, so replay skips exactly the sign-in the
    person did by hand. It is not a body field — offering one would let a client
    ask for somebody's credentials to be replayed."""
    api, headers = client
    skill = _seed_skill(pg_store, skill_id="sk_e2e_dev_4")

    with_marker = api.post("/devices/recordings", headers=headers[OWNER], json={
        "skill_id": skill, "steps": _steps(with_login_marker=True)})
    without = api.post("/devices/recordings", headers=headers[OWNER], json={
        "skill_id": skill, "steps": _steps()})

    assert with_marker.status_code == 201, with_marker.text
    assert with_marker.json()["session_phase_end"] > 0
    assert without.json()["session_phase_end"] == 0
    # No input for it.
    assert api.post("/devices/recordings", headers=headers[OWNER], json={
        "skill_id": skill, "steps": _steps(), "session_phase_end": 99},
    ).status_code == 422


# ── Isolation and the owner rule ────────────────────────────────────────────

def test_a_recording_for_a_skill_in_another_tenant_is_a_404(client, pg_store):
    """Without the tenant filter this either breaks on the foreign key (a 500)
    or — worse — files the recording across the isolation boundary."""
    api, headers = client
    foreign = _seed_skill(pg_store, skill_id="sk_e2e_dev_foreign",
                          tenant_id=ADMIN_TENANT)

    refused = api.post("/devices/recordings", headers=headers[OWNER],
                       json={"skill_id": foreign, "steps": _steps()})

    assert refused.status_code == 404, refused.text


def test_an_unknown_skill_is_a_404_not_a_500(client):
    api, headers = client

    refused = api.post("/devices/recordings", headers=headers[OWNER],
                       json={"skill_id": "sk_does_not_exist", "steps": _steps()})

    assert refused.status_code == 404, refused.text


def test_naming_both_owners_or_neither_is_a_400(client, pg_store):
    """`chk_skill_recordings_owner` would catch both of these as a 500. The
    route states the rule instead, so the machine's log says what is missing."""
    api, headers = client
    skill = _seed_skill(pg_store, skill_id="sk_e2e_dev_5")

    both = api.post("/devices/recordings", headers=headers[OWNER], json={
        "skill_id": skill, "source_key": "e2e-dev-key",
        "team_session_id": "sess_e2e_dev", "steps": _steps()})
    neither = api.post("/devices/recordings", headers=headers[OWNER],
                       json={"steps": _steps()})
    half = api.post("/devices/recordings", headers=headers[OWNER],
                    json={"source_key": "e2e-dev-key", "steps": _steps()})

    assert both.status_code == 400, both.text
    assert neither.status_code == 400, neither.text
    assert half.status_code == 400, half.text


def test_a_provisional_recording_needs_no_skill(client, pg_store):
    """The teach wizard's case: steps taught before the skill exists."""
    api, headers = client

    saved = api.post("/devices/recordings", headers=headers[OWNER], json={
        "source_key": "e2e-dev-provisional",
        "team_session_id": "sess_e2e_dev_1", "steps": _steps()})

    assert saved.status_code == 201, saved.text
    body = saved.json()
    assert body["skill_id"] is None
    assert body["source_key"] == "e2e-dev-provisional"
    assert body["version"] == 1


def test_versions_do_not_collide_for_provisional_recordings(client, pg_store):
    """`MAX+1` must be scoped by the same keys as
    `idx_skill_recordings_draft_source_version`, or two saves mint the same
    version and the unique index loses one of them."""
    api, headers = client
    payload = {"source_key": "e2e-dev-twice",
               "team_session_id": "sess_e2e_dev_2", "steps": _steps()}

    first = api.post("/devices/recordings", headers=headers[OWNER], json=payload)
    second = api.post("/devices/recordings", headers=headers[OWNER], json=payload)

    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert [first.json()["version"], second.json()["version"]] == [1, 2]


def test_versions_increment_per_skill(client, pg_store):
    api, headers = client
    skill = _seed_skill(pg_store, skill_id="sk_e2e_dev_6")
    body = {"skill_id": skill, "steps": _steps()}

    versions = [api.post("/devices/recordings", headers=headers[OWNER],
                         json=body).json()["version"] for _ in range(3)]

    assert versions == [1, 2, 3]


# ── The door, and the record it leaves ──────────────────────────────────────

def test_the_route_is_permission_gated(client, pg_store):
    """Gated like a recording, not like a device: `recording.manage` is what
    every other `skill_recordings` writer resolves."""
    api, _headers = client

    anonymous = api.post("/devices/recordings", json={"steps": _steps()})

    assert anonymous.status_code in (401, 403), anonymous.text


def test_a_saved_recording_is_audited(client, pg_store):
    """Written inside the same transaction as the insert — an audit row that
    commits separately can describe a recording that rolled back."""
    api, headers = client
    skill = _seed_skill(pg_store, skill_id="sk_e2e_dev_7")

    saved = api.post("/devices/recordings", headers=headers[OWNER],
                     json={"skill_id": skill, "steps": _steps()})

    rid = saved.json()["recording_id"]
    with pg_store._conn() as c:
        row = pg_store._fetchone(
            c, "SELECT actor, event_type, payload_json FROM audit_events "
               "WHERE event_type = ? AND tenant_id = ? "
               "ORDER BY created_at DESC LIMIT 1",
            ("device.recording.saved", TENANT))
    assert row is not None, "no audit row for the saved recording"
    row = dict(row)
    assert row["actor"] == f"user:{OWNER}"
    payload = row["payload_json"]
    assert payload["recording_id"] == rid
    assert payload["step_count"] == 3
