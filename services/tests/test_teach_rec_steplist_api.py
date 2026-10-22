"""``GET/PUT /recordings/{recording_id}/steps`` on Postgres (spec
teach-recorded-workflow-e2e R-3 / R-4 / D-4) — one editor, two hosts (Studio + the teach
card), for a provisional teach recording (``skill_id`` NULL) and a skill's alike.

| Test | Red when… |
|---|---|
| GET returns steps + submit point + noise hints | the hints / submit point leave the read |
| saving mints a NEW version, the old row untouched | a save edits in place |
| the teach step follows the new version | ``teach_step_recordings`` keeps the old id |
| deleting the submit step ⇒ 422 recording_invalid | the save re-guesses the commit point |
| a skill's recording versions by skill + offers an upgrade | the provisional scope is used for a skill |
| a step's effect is part of the R-13 fingerprint | standing approvals survive a read→write change |
"""
from __future__ import annotations

import json

import pytest

from ._de_support import OTHER, OWNER, TENANT, device_client, device_env, seed_recording, seed_run

URL = "https://portal.example.test/report"
STEPS = [
    {"seq": 1, "action": "navigate", "url": URL},
    {"seq": 2, "action": "input", "value": "01/09/2026",
     "selectors": [{"strategy": "css", "value": "#from"}]},
    {"seq": 3, "action": "hover", "selectors": [{"strategy": "css", "value": "#m"}]},
    {"seq": 4, "action": "hover", "selectors": [{"strategy": "css", "value": "#m"}]},
    {"seq": 5, "action": "click", "submits": True, "url": URL,
     "selectors": [{"strategy": "text", "value": "Gửi"}]},
    {"seq": 6, "action": "download"},
    {"seq": 7, "action": "click", "url": URL, "selectors": [{"strategy": "text", "value": "X"}]},
]


class _Sessions:
    def get_scoped(self, session_id, tenant_id):
        owners = {"ts_mine": OWNER, "ts_other": OTHER}
        return {"owner": owners[session_id]} if session_id in owners else None


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    monkeypatch.setattr("services.api.routes_device_recordings.get_teams_session_store",
                        lambda: _Sessions())
    # The edit door reads the ONE owner rule (``_device_recording_access``, review PE R-4).
    monkeypatch.setattr("services.api.teams_session_store.get_teams_session_store",
                        lambda: _Sessions())
    with pg_store._conn() as c:
        # effect NULL: a recording that submits is unclassified ⇒ write (TD-0674).
        seed_recording(pg_store, c, recording_id="rec_sl_mine", steps=STEPS, session="ts_mine",
                       effect=None)
        seed_recording(pg_store, c, recording_id="rec_sl_other", steps=STEPS,
                       session="ts_other", effect=None)
        pg_store._exec(
            c, "INSERT INTO teach_step_recordings (tenant_id, teach_session_id, step_key, "
               "recording_id, recorded_here, bound_by, bound_at) VALUES (?,?,?,?,?,?,NOW())",
            (TENANT, "ts_mine", "fetch_0", "rec_sl_mine", True, OWNER))
        c.commit()
    yield from device_client(pg_store)


def _row(pg_store, rid: str) -> dict:
    with pg_store._conn() as c:
        row = dict(pg_store._fetchone(c, "SELECT * FROM skill_recordings WHERE id = ?", (rid,)))
    if isinstance(row["recorded_steps"], str):
        row["recorded_steps"] = json.loads(row["recorded_steps"])
    return row


def test_get_returns_the_steps_the_submit_point_and_the_noise_hints(client):
    api, headers = client
    got = api.get("/recordings/rec_sl_mine/steps", headers=headers[OWNER])
    assert got.status_code == 200, got.text
    body = got.json()
    assert [s["seq"] for s in body["steps"]] == [1, 2, 3, 4, 5, 6, 7]
    assert body["submit_seq"] == 5 and body["effect"] is None
    assert body["suggestions"] == [{"seq": 3, "reason": "repeated_passive"},
                                   {"seq": 7, "reason": "after_last_download"}]
    assert api.get("/recordings/rec_sl_other/steps",
                   headers=headers[OWNER]).status_code == 404


def test_saving_mints_a_new_version_and_the_teach_step_follows_it(client, pg_store):
    api, headers = client
    kept = [s for s in STEPS if s["seq"] not in (3, 7)]  # drop two hinted steps
    saved = api.put("/recordings/rec_sl_mine/steps", headers=headers[OWNER],
                    json={"steps": kept})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    new_id = body["recording_id"]
    assert new_id != "rec_sl_mine" and body["version"] == 2 and body["status"] == "draft"
    assert body["submit_seq"] == 4  # renumbered: 1,2,4→3,5→4,6→5
    new = _row(pg_store, new_id)
    assert [s["seq"] for s in new["recorded_steps"]] == [1, 2, 3, 4, 5]
    assert new["parent_recording_id"] == "rec_sl_mine" and new["skill_id"] is None
    assert (new["team_session_id"], new["source_key"]) == ("ts_mine", "rec_sl_mine")
    assert len(_row(pg_store, "rec_sl_mine")["recorded_steps"]) == 7  # untouched
    with pg_store._conn() as c:
        bound = dict(pg_store._fetchone(
            c, "SELECT recording_id FROM teach_step_recordings WHERE teach_session_id = ? "
               "AND step_key = ?", ("ts_mine", "fetch_0")))
    assert bound["recording_id"] == new_id


def test_deleting_the_submit_step_is_refused_and_nothing_is_written(client, pg_store):
    api, headers = client
    kept = [s for s in STEPS if s["seq"] != 5]
    got = api.put("/recordings/rec_sl_mine/steps", headers=headers[OWNER],
                  json={"steps": kept})
    assert got.status_code == 422, got.text
    [detail] = got.json()["detail"]
    assert detail["type"] == "recording_invalid" and "Bước 5" in detail["msg"]
    with pg_store._conn() as c:
        count = dict(pg_store._fetchone(
            c, "SELECT COUNT(*) AS n FROM skill_recordings WHERE parent_recording_id = ?",
            ("rec_sl_mine",)))["n"]
    assert count == 0


def test_a_skills_recording_versions_by_skill_and_offers_an_upgrade(client, pg_store):
    api, headers = client
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO skills (id, tenant_id, skill_type, name) "
                          "VALUES (?,?,'fetch',?) ON CONFLICT (id) DO NOTHING",
                       ("sk_sl", TENANT, "Kỹ năng thử"))
        pg_store._exec(
            c, "INSERT INTO skill_recordings (id, skill_id, tenant_id, version, current_version,"
               " recorded_steps, recorded_by, status) VALUES (?,?,?,3,3,?,?,'active')",
            ("rec_sl_skill", "sk_sl", TENANT, pg_store._json(STEPS), OWNER))
        c.commit()
    saved = api.put("/recordings/rec_sl_skill/steps", headers=headers[OWNER],
                    json={"steps": [s for s in STEPS if s["seq"] != 3]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 4
    assert _row(pg_store, "rec_sl_skill")["status"] == "active"  # pinned runs keep it
    assert saved.json()["upgrade_proposals"], "the skill must be offered the new version"


def test_a_steps_read_write_effect_is_part_of_the_r13_fingerprint(pg_store):
    from services.runtime.devices import write_approvals

    run_id = seed_run(pg_store)
    with pg_store._conn() as c:
        seed_recording(pg_store, c, recording_id="rec_fp", steps=STEPS, session="ts_mine")

        def fingerprint() -> str:
            return write_approvals.workflow_fingerprint(
                pg_store, c, tenant_id=TENANT, run_id=run_id, step_id="s1",
                recording_id="rec_fp")

        before = fingerprint()
        marked = [dict(s) for s in STEPS]
        marked[4]["effect"] = "write"
        pg_store._exec(c, "UPDATE skill_recordings SET recorded_steps = ? WHERE id = ?",
                       (pg_store._json(marked), "rec_fp"))
        assert fingerprint() != before


@pytest.mark.parametrize(("marks", "expected"), [
    ({5: "write"}, "write"),
    ("all_read", "read"),
    # TD-0932 (S2-H): no step carries its own mark ⇒ the stored class is kept — deleting
    # or reordering steps is not a reclassification (was: NULL, i.e. tightened to write).
    ({}, "read"),
])
def test_a_save_stores_the_steps_class_as_the_recording_effect(client, pg_store, marks,
                                                                expected):
    """MCP merge (R-4 + TD-0674): ``save_step_list`` writes ``skill_recordings.effect``
    = ``derive_effect(steps)`` — the column ``edge_dispatch`` pauses on and the R-13
    fingerprint hashes — so a step-list save that changes read/write changes both."""
    api, headers = client
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE skill_recordings SET effect = 'read' WHERE id = ?",
                       ("rec_sl_mine",))
        c.commit()
    kept = [dict(s) for s in STEPS]
    for step in kept:
        mark = "read" if marks == "all_read" else marks.get(step["seq"])
        if mark:
            step["effect"] = mark
    saved = api.put("/recordings/rec_sl_mine/steps", headers=headers[OWNER],
                    json={"steps": kept})
    assert saved.status_code == 200, saved.text
    assert saved.json()["effect"] == expected
    assert _row(pg_store, saved.json()["recording_id"])["effect"] == expected


def test_the_stored_effect_wins_over_the_steps_own_marks(client, pg_store):
    """A recording the recorder / Teach form classified ``read`` (column) has no commit
    point to protect: GET reports ``read`` and deleting the marked step is allowed."""
    api, headers = client
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE skill_recordings SET effect = 'read' WHERE id = ?",
                       ("rec_sl_mine",))
        c.commit()
    got = api.get("/recordings/rec_sl_mine/steps", headers=headers[OWNER]).json()
    assert got["effect"] == "read" and got["submit_seq"] is None
    saved = api.put("/recordings/rec_sl_mine/steps", headers=headers[OWNER],
                    json={"steps": [s for s in STEPS if s["seq"] != 5]})
    assert saved.status_code == 200, saved.text


def test_the_step_list_routes_match_their_published_contract(client):
    """S1-I (S1-B request 1): boundary shape (rules §8.5) — every body of
    ``GET/PUT /recordings/{id}/steps`` validates against the OpenAPI schemas (closed
    objects), and a refusal is a ``CodedError``."""
    import pathlib

    import jsonschema
    import yaml

    spec = yaml.safe_load((pathlib.Path(__file__).resolve().parents[2]
                           / "contracts/openapi/agentos-core.yaml").read_text())
    defs = json.loads(json.dumps(spec["components"]["schemas"])
                      .replace("#/components/schemas/", "#/$defs/"))

    def check(body, name):
        jsonschema.validate(body, {**defs[name], "$defs": defs})

    api, headers = client
    got = api.get("/recordings/rec_sl_mine/steps", headers=headers[OWNER])
    check(got.json(), "RecordingStepsView")
    kept = [s for s in STEPS if s["seq"] not in (3, 7)]
    check({"steps": kept}, "RecordingStepListPut")
    saved = api.put("/recordings/rec_sl_mine/steps", headers=headers[OWNER],
                    json={"steps": kept})
    check(saved.json(), "RecordingStepListSaved")
    refused = api.put(f"/recordings/{saved.json()['recording_id']}/steps",
                      headers=headers[OWNER], json={"steps": kept[:2]})
    assert refused.status_code == 422
    check(refused.json(), "CodedError")
