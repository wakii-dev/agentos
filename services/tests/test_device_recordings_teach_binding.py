"""R-4 (BE) — a recording made on the machine binds to the Dạy việc STEP it was made
for, by an explicit key (spec tax-reconciliation-onboarding G-3).

The failure this closes: Cowork filed a machine recording with the extension's
capture id as ``team_session_id``, and proposal binding matched on that column —
so a machine recording never met its step. Now ``POST /devices/recordings`` takes
``teach_session_id`` + ``step_key``, the pair lands in ``teach_step_recordings``,
and ``reconcile_provisional_recordings`` binds by it before any heuristic.

Red when reverted:

* drop the ``step_recordings.bind`` call in the route → the list is empty;
* drop ``bind_teach_step_recordings`` from ``reconcile_provisional_recordings`` →
  one recording for two steps raises ``RecordingBindingAmbiguous`` and the device
  cards stay unbound (``test_proposal_binding_*``);
* narrow ``_recording_op`` back to ``kind == "fetch"`` → a recorded form submit
  (``action``/``tool_call``, mcp-enablement R-8) keeps ``rec_pending_*`` and activates
  unbound (``test_proposal_binding_binds_a_recorded_form_submit``).
"""
from __future__ import annotations

import pytest

from services.api._provisional_recording_binding import reconcile_provisional_recordings

from ._de_support import (
    OWNER, TENANT, device_client, device_env, ensure_pairing_schema,
    register_device_permissions,
)

register_device_permissions()

SESSION = "ts_teach_e2e_dev_1"


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    # The session check goes through the ONE team_sessions owner (the session
    # store), which resolves AGENTOS_DB_URL — point it at this test's clone.
    from services.api import teams_session_store
    monkeypatch.setenv("AGENTOS_DB_URL", pg_store.dsn)
    teams_session_store.reset_store()
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


def _seed_session(pg_store, session_id: str = SESSION, tenant_id: str = TENANT) -> str:
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO team_sessions (id, tenant_id, data) VALUES (?,?,?) "
               "ON CONFLICT (id) DO NOTHING", (session_id, tenant_id, pg_store._json({})))
    return session_id


def _steps() -> list[dict]:
    return [
        {"seq": 1, "action": "navigate", "url": "https://portal.example.test/login"},
        {"seq": 2, "action": "__login_phase_end"},
        {"seq": 3, "action": "click", "selectors": [{"strategy": "text", "value": "Tải về"}]},
    ]


def _save(api, headers, **body):
    return api.post("/devices/recordings", headers=headers[OWNER],
                    json={"steps": _steps(), "name": "e2e-dev cổng", **body})


# ── POST with a step ─────────────────────────────────────────────────────────

def test_a_recording_made_for_a_step_is_bound_to_that_step(client, pg_store):
    api, headers = client
    _seed_session(pg_store)

    saved = _save(api, headers, teach_session_id=SESSION, step_key="tai_mst_1",
                  target_url="https://portal.example.test/login")
    assert saved.status_code == 201, saved.text
    body = saved.json()
    assert body["teach_session_id"] == SESSION and body["step_key"] == "tai_mst_1"
    # Provisional under the TEACH session, the step as its source.
    assert body["team_session_id"] == SESSION and body["source_key"] == "tai_mst_1"

    listed = api.get(f"/devices/recordings/sessions/{SESSION}", headers=headers[OWNER])
    assert listed.status_code == 200, listed.text
    [row] = listed.json()["steps"]
    assert row["step_key"] == "tai_mst_1"
    assert row["recording_id"] == body["recording_id"]
    assert row["recorded_here"] is True
    assert row["step_count"] == 3  # what the step shows: "Đã ghi: 3 bước"


def test_re_recording_a_step_replaces_its_binding_and_versions_up(client, pg_store):
    api, headers = client
    _seed_session(pg_store)
    first = _save(api, headers, teach_session_id=SESSION, step_key="tai_bi").json()
    second = _save(api, headers, teach_session_id=SESSION, step_key="tai_bi").json()
    assert second["version"] == first["version"] + 1
    [row] = api.get(f"/devices/recordings/sessions/{SESSION}",
                    headers=headers[OWNER]).json()["steps"]
    assert row["recording_id"] == second["recording_id"]


@pytest.mark.parametrize("session, tenant", [("ts_nobody_has_this", None),
                                             ("ts_other_tenant", "long_chau")])
def test_a_session_outside_the_callers_tenant_is_a_404(client, pg_store, session, tenant):
    """The G-3 failure, closed: a session id nobody owns (e.g. a capture id) is
    refused, not silently filed under."""
    api, headers = client
    if tenant:
        _seed_session(pg_store, session, tenant)
    saved = _save(api, headers, teach_session_id=session, step_key="s1")
    assert saved.status_code == 404, saved.text
    with pg_store._conn() as c:
        assert pg_store._fetchone(
            c, "SELECT 1 FROM skill_recordings WHERE team_session_id = ?", (session,)) is None


def test_a_co_workers_session_in_the_same_tenant_is_a_404(client, pg_store):
    """Senior review pass 1 (P1): the session gate was tenant-only, so any tenant
    member with ``recording.manage`` could file recordings under — or re-bind the
    steps of — a co-worker's Dạy việc draft. Same owner rule as
    ``_teams_session.require_session``; 404 (not 403) so ids are no oracle.
    RED when the owner check in ``routes_device_recordings._require_session`` is
    removed."""
    api, headers = client
    session = "ts_owned_by_someone_else"
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO team_sessions (id, tenant_id, data) VALUES (?,?,?)",
            (session, TENANT, pg_store._json({"owner": "finance.approver"})))
    saved = _save(api, headers, teach_session_id=session, step_key="s1")
    assert saved.status_code == 404, saved.text
    listed = api.get(f"/devices/recordings/sessions/{session}", headers=headers[OWNER])
    assert listed.status_code == 404, listed.text
    own = _seed_session(pg_store, "ts_mine_for_attach")
    rec = _save(api, headers, teach_session_id=own, step_key="s1").json()["recording_id"]
    attached = api.post(f"/devices/recordings/{rec}/attach", headers=headers[OWNER],
                        json={"teach_session_id": session, "step_key": "s1"})
    assert attached.status_code == 404, attached.text
    with pg_store._conn() as c:
        assert pg_store._fetchone(
            c, "SELECT 1 FROM teach_step_recordings WHERE teach_session_id = ?",
            (session,)) is None


@pytest.mark.parametrize("body", [
    {"teach_session_id": SESSION},
    {"step_key": "s1", "source_key": "x", "team_session_id": "y"},
    {"teach_session_id": SESSION, "step_key": "s1", "team_session_id": "cap_123"},
])
def test_half_a_step_key_or_two_session_ids_is_a_400(client, pg_store, body):
    api, headers = client
    _seed_session(pg_store)
    assert _save(api, headers, **body).status_code == 400


def test_the_legacy_provisional_pair_still_saves(client, pg_store):
    """Cowork's current save (`source_key` + `team_session_id`) keeps working until
    the app sends the step key (stage 2, vùng D)."""
    api, headers = client
    saved = _save(api, headers, source_key="portal.example.test", team_session_id="cap_42")
    assert saved.status_code == 201, saved.text
    assert saved.json()["teach_session_id"] is None


# ── Attach: one recording, several steps ─────────────────────────────────────

def test_one_recording_can_back_several_steps(client, pg_store):
    api, headers = client
    _seed_session(pg_store)
    rec = _save(api, headers, teach_session_id=SESSION, step_key="tai_mst_1").json()

    for key in ("tai_mst_2", "tai_mst_3"):
        attached = api.post(f"/devices/recordings/{rec['recording_id']}/attach",
                            headers=headers[OWNER],
                            json={"teach_session_id": SESSION, "step_key": key})
        assert attached.status_code == 200, attached.text
        assert attached.json() == {"teach_session_id": SESSION, "step_key": key,
                                   "recording_id": rec["recording_id"], "recorded_here": False}

    steps = api.get(f"/devices/recordings/sessions/{SESSION}", headers=headers[OWNER]).json()["steps"]
    assert {s["step_key"]: s["recording_id"] for s in steps} == {
        k: rec["recording_id"] for k in ("tai_mst_1", "tai_mst_2", "tai_mst_3")}
    assert [s["recorded_here"] for s in steps] == [True, False, False]


def test_attaching_a_recording_of_another_tenant_is_a_404(client, pg_store):
    api, headers = client
    _seed_session(pg_store)
    from ._de_support import seed_recording

    with pg_store._conn() as c:
        seed_recording(pg_store, c, recording_id="rec_lc_e2e_dev", tenant_id="long_chau")
    attached = api.post("/devices/recordings/rec_lc_e2e_dev/attach", headers=headers[OWNER],
                        json={"teach_session_id": SESSION, "step_key": "s1"})
    assert attached.status_code == 404


def test_the_session_list_is_permission_gated(client, pg_store):
    api, _headers = client
    assert api.get(f"/devices/recordings/sessions/{SESSION}").status_code in (401, 403)


# ── Proposal binding (what trial / activate run) ─────────────────────────────

def _card(skill_id: str, *, method: str, step_key: str | None = None) -> dict:
    card = {"id": skill_id, "name": skill_id, "config_draft": {}, "skill_spec": {
        "skill_id": skill_id, "operations": [{"id": "op_fetch", "kind": "fetch", "params": {
            "source": "recording", "access_method": method,
            "recording_id": f"rec_pending_{skill_id}"}}]}}
    if step_key:
        card["config_draft"]["step_key"] = step_key
    return card


def test_proposal_binding_uses_the_step_key_for_device_steps(client, pg_store):
    api, headers = client
    _seed_session(pg_store)
    rec = _save(api, headers, teach_session_id=SESSION, step_key="tai_mst_1").json()
    for key in ("tai_mst_2", "tai_mst_3"):
        api.post(f"/devices/recordings/{rec['recording_id']}/attach", headers=headers[OWNER],
                 json={"teach_session_id": SESSION, "step_key": key})
    proposal = {"skills": [
        _card(f"sk_e2e_dev_mst_{i}", method="device_recording", step_key=f"tai_mst_{i}")
        for i in (1, 2, 3)] + [_card("sk_e2e_dev_unrecorded", method="device_recording")]}

    bound = reconcile_provisional_recordings(
        pg_store, proposal, team_session_id=SESSION, tenant_id=TENANT)

    assert bound == 3
    for card in proposal["skills"][:3]:
        assert card["config_draft"]["recording_id"] == rec["recording_id"]
        assert card["config_draft"]["access_method"] == "device_recording"
        op = card["skill_spec"]["operations"][0]
        assert op["params"]["recording_id"] == rec["recording_id"]
    # A step nobody recorded stays honestly pending — never given someone else's.
    unrecorded = proposal["skills"][3]
    assert unrecorded["skill_spec"]["operations"][0]["params"]["recording_id"].startswith(
        "rec_pending_")
    # The recording adopted the FIRST bound skill as its owner (it is no longer provisional).
    with pg_store._conn() as c:
        row = dict(pg_store._fetchone(
            c, "SELECT skill_id FROM skill_recordings WHERE id = ?", (rec["recording_id"],)))
    assert row["skill_id"] == "sk_e2e_dev_mst_1"


def test_proposal_binding_binds_a_recorded_form_submit(client, pg_store):
    """R-8: the recorded submit is an ``action`` op ``tool_call`` (not a fetch). A
    recording made for its step must land on the card, or activation publishes the
    ``rec_pending_*`` sentinel (mcp_onboarding lane T-4, 2026-10-21)."""
    api, headers = client
    _seed_session(pg_store)
    rec = _save(api, headers, teach_session_id=SESSION, step_key="act_ppx").json()
    card = {"id": "act_ppx", "name": "act_ppx", "config_draft": {}, "skill_spec": {
        "skill_id": "act_ppx", "operations": [{"id": "op_submit_0", "kind": "tool_call",
                                               "params": {
            "source": "recording", "access_method": "device_recording",
            "recording_id": "rec_pending_act_ppx"}}]}}
    proposal = {"skills": [card]}

    bound = reconcile_provisional_recordings(
        pg_store, proposal, team_session_id=SESSION, tenant_id=TENANT)

    assert bound == 1
    assert card["config_draft"]["recording_id"] == rec["recording_id"]
    assert card["config_draft"]["access_method"] == "device_recording"
    assert card["skill_spec"]["operations"][0]["params"]["recording_id"] == rec["recording_id"]


def test_proposal_binding_by_step_does_not_trip_the_count_heuristic(client, pg_store):
    """Two browser-recording steps sharing ONE recording: the legacy heuristic
    demands one recording per skill and would raise; the step key binds both."""
    api, headers = client
    _seed_session(pg_store)
    rec = _save(api, headers, teach_session_id=SESSION, step_key="a").json()
    api.post(f"/devices/recordings/{rec['recording_id']}/attach", headers=headers[OWNER],
             json={"teach_session_id": SESSION, "step_key": "b"})
    proposal = {"skills": [_card("sk_e2e_dev_a", method="browser_recording", step_key="a"),
                           _card("sk_e2e_dev_b", method="browser_recording", step_key="b")]}

    assert reconcile_provisional_recordings(
        pg_store, proposal, team_session_id=SESSION, tenant_id=TENANT) == 2
    assert {c["config_draft"]["recording_id"] for c in proposal["skills"]} == {rec["recording_id"]}


def test_a_capture_id_session_never_binds_but_the_teach_session_does(client, pg_store):
    """G-3 as a test: the recording saved under a capture id has no step; the one
    saved under the teach session + step binds to its card."""
    api, headers = client
    _seed_session(pg_store)
    _save(api, headers, source_key="portal.example.test", team_session_id="cap_e2e_dev")
    proposal = {"skills": [_card("sk_e2e_dev_g3", method="device_recording", step_key="g3")]}
    assert reconcile_provisional_recordings(
        pg_store, proposal, team_session_id=SESSION, tenant_id=TENANT) == 0

    rec = _save(api, headers, teach_session_id=SESSION, step_key="g3").json()
    assert reconcile_provisional_recordings(
        pg_store, proposal, team_session_id=SESSION, tenant_id=TENANT) == 1
    assert proposal["skills"][0]["config_draft"]["recording_id"] == rec["recording_id"]



def test_binding_a_step_mints_no_roster_row_so_a_taken_persona_name_cannot_500(
        client, pg_store):
    """RED when ``_bind_card`` inserts a ``workers`` row named after the card's persona:
    persona names come from a small pool, the roster's display name is unique
    (``uq_workers_display_name_ci``), and activation 500'd on the collision."""
    api, headers = client
    _seed_session(pg_store)
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO workers (worker_id, tenant_id, display_name, status) "
               "VALUES (?,?,?,'active') ON CONFLICT (worker_id) DO NOTHING",
            ("wk_e2e_dev_taken", TENANT, "An Hoàng E2E"))
    rec = _save(api, headers, teach_session_id=SESSION, step_key="tai_mst_1").json()
    card = _card("sk_e2e_dev_persona", method="device_recording", step_key="tai_mst_1")
    card["name"] = "an hoàng e2e"          # same persona, different case

    assert reconcile_provisional_recordings(
        pg_store, {"skills": [card]}, team_session_id=SESSION, tenant_id=TENANT) == 1
    assert card["skill_spec"]["operations"][0]["params"]["recording_id"] == rec["recording_id"]
    with pg_store._conn() as c:
        assert pg_store._fetchone(
            c, "SELECT 1 FROM workers WHERE worker_id = ?", ("sk_e2e_dev_persona",)) is None
