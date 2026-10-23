"""Review patch PI — device / recording / summary doors (PE R-4, CW-4, UI-9, UI-3).

Red when removed:
* PE R-4 — ``load_caller_recording`` back on its own owner rule: an orphaned provisional
  recording (its teach session gone) is 404 to the person who recorded it on the edit door,
  while the use doors (``_device_recording_access.require_recording``) let them in;
* CW-4 (server half) — an account check bound at/after the commit point of a test replay
  is queued (and silently never runs) instead of refused by name;
* UI-9 — a run summary stores / answers the MinIO ``object_key`` instead of the artifact
  id the client downloads by; a summary stored before is not resolved by its exact key;
* UI-3 — the param-set read does not carry the body recording's typed ``iterate_params``.
"""
from __future__ import annotations

from services.tests._de_support import OTHER, OWNER
from services.tests._teach_rec_device_support import (  # noqa: F401 — fixtures
    DOWNLOAD_STEPS, client, seed_recording, signer, typed_schema,
)
from services.tests.test_teach_rec_map_param_sets import api  # noqa: F401 — fixture


def test_an_orphaned_provisional_recording_stays_its_recorders_on_every_door(client, pg_store):
    api, headers = client
    seed_recording(pg_store, recording_id="rec_pi_orphan", steps=DOWNLOAD_STEPS,
                   config=typed_schema(), session="ts_pi_gone")      # no such session
    mine = api.get("/recordings/rec_pi_orphan/steps", headers=headers[OWNER])
    assert mine.status_code == 200, mine.text
    assert api.get("/recordings/rec_pi_orphan/steps", headers=headers[OTHER]).status_code \
        in (403, 404)


def test_an_account_check_past_the_commit_point_is_refused_before_any_job(client, pg_store):
    """Review CW-4 (server half): a test stops before the commit point, so an account
    check bound at or after it would never run — refused with the step named, no job."""
    from services.tests._de_support import seed_device
    from services.tests._teach_rec_device_support import WRITE_STEPS, rows, teach_session

    api, headers = client
    seed_device(pg_store, user_sub=OWNER)
    late = {"schema_version": 2, "params": [
        {"key": "amount", "label": "Số tiền", "type": "text", "required": True,
         "mode": "runtime", "bind": {"step_seq": 2, "field": "value"}},
        {"key": "account", "label": "Tài khoản", "type": "text", "required": True,
         "mode": "runtime", "check": {"step_seq": 4, "op": "equals"}}]}
    seed_recording(pg_store, recording_id="rec_pi_late", steps=WRITE_STEPS, config=late,
                   target_url="https://portal.example.test/form", effect=None)
    refused = api.post("/devices/test-replays", headers=headers[OWNER], json={
        "teach_session_id": teach_session(), "step_key": "s", "recording_id": "rec_pi_late",
        "sample": {"amount": "12", "account": "ke.toan"}})
    assert refused.status_code == 422, refused.text
    item = refused.json()["detail"][0]
    assert (item["type"], item["key"], item["reason"]) == ("recording_invalid", "account",
                                                           "check")
    assert rows(pg_store, "SELECT count(*) AS n FROM edge_test_replays "
                "WHERE recording_id = 'rec_pi_late'")[0]["n"] == 0


def test_a_summary_names_its_files_by_artifact_id_never_by_storage_key(pg_store):
    """Review UI-9: ``RunSummary.artifacts`` = ``{artifact_id, name}`` — the id the client
    opens through ``/artifacts/{id}/download-url``; the MinIO key never reaches it. A
    summary stored before (``object_key``) is resolved by that exact key."""
    from services.runtime import run_summary
    from services.tests.test_teach_rec_summary import _seed

    run_id = _seed(pg_store, run_id="run_pi_files")
    a1 = pg_store.add_artifact(run_id, "ket-qua.xlsx", "runs/run_pi_files/a.xlsx")
    pg_store.add_artifact(run_id, "ket-qua.xlsx", "runs/run_pi_files/b.xlsx")  # same name
    summary = run_summary.finalize(run_id, store=pg_store, narrate=False)
    assert [set(a) for a in summary["artifacts"]] == [{"artifact_id", "name"}] * 2
    assert summary["artifacts"][0]["artifact_id"] == int(a1)
    with pg_store._conn() as c:   # stored by id too — the key is not kept for a client
        stored = pg_store._fetchone(c, "SELECT object_keys FROM run_summaries WHERE run_id=%s",
                                    (run_id,))["object_keys"]
    assert all("object_key" not in a for a in stored)
    with pg_store._conn() as c:   # a row written before the change
        pg_store._exec(c, "UPDATE run_summaries SET object_keys=%s WHERE run_id=%s",
                       (pg_store._json([{"name": "ket-qua.xlsx",
                                         "object_key": "runs/run_pi_files/a.xlsx"},
                                        {"name": "x", "object_key": "runs/gone.xlsx"}]), run_id))
    assert run_summary.load(run_id, store=pg_store)["artifacts"] == [
        {"artifact_id": int(a1), "name": "ket-qua.xlsx"}]


def test_a_param_set_carries_the_typed_columns_of_its_recording(api):  # noqa: F811
    """Review UI-3: the post-activation editor gets the body recording's ``iterate``
    parameters with the list (typed columns: enum / integer), not types guessed from
    values."""
    from services.tests.test_teach_rec_map_param_sets import ROWS, _put, _seed_workflow, _url

    client, headers, store = api
    _seed_workflow(store)
    assert _put(api, ROWS).status_code == 200
    got = client.get(_url(), headers=headers()).json()
    assert [(p["key"], p["type"]) for p in got["iterate_params"]] == [
        ("ma_kho", "enum"), ("so_ngay", "integer")]
