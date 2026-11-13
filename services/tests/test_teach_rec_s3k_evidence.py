"""Lane-found (T-11, ``teach_recorded``): machine-step trial evidence after a re-record and
after the first trial (spec teach-recorded-workflow-e2e R-6 / R-10 / D-9).

Two defects the kind lane hit, each pinned here (red when its fix is removed):

1. ``trial_device_evidence`` took the newest PASS of the *step* — also one of a recording
   the step no longer uses (re-recorded after a site change), so a trial could "pass" on
   evidence that proves nothing about the recording that will run.
2. Adopting a teach recording into its skill (``_provisional_recording_binding._bind_card``,
   run by propose / trial / activate) renumbered ``skill_recordings.version`` — the very
   number a test replay is pinned to — so every replay recorded before the first trial
   turned "stale" and the trial ran the step simulated.
"""
from __future__ import annotations

import pandas as pd
import pytest

from services.api._provisional_recording_binding import _bind_card
from services.runtime.activities import device_download
from services.runtime.ai.trial_device_evidence import device_evidence
from services.runtime.devices.replay_test import param_schema_hash
from services.tests._de_support import TENANT
from services.tests._teach_rec_device_support import seed_recording

SESSION = "ts_s3k_evidence"
STEPS = [{"seq": 1, "action": "navigate", "url": "https://p.example.test"}]


def _skill(recording_id: str, step_key: str = "s_dl") -> dict:
    spec = {"skill_id": step_key, "name": "Tải bảng kê", "skill_type": "fetch",
            "mission": "tải file", "inputs": [], "outputs": [{"name": "bang_ke", "type": "table"}],
            "operations": [{"id": "bang_ke", "kind": "fetch", "params": {
                "source": "recording", "access_method": "device_recording",
                "recording_id": recording_id}}],
            "acceptance_criteria": [], "version": 1,
            "code_gen": {"escape_hatch": False, "custom_python": None}}
    return {"id": step_key, "name": spec["name"], "skill_spec": spec,
            "config_draft": {"step_key": step_key}}


def _pass(pg_store, *, test_id: str, recording_id: str, version: int) -> None:
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO edge_test_replays (test_replay_id, tenant_id, teach_session_id, "
            "step_key, recording_id, recording_version, verdict, object_key, param_schema_hash, "
            "created_by) VALUES (?,?,?,?,?,?,'pass',?,?,?)",
            (test_id, TENANT, SESSION, "s_dl", recording_id, version,
             f"edge/fptshop/{test_id}/s_dl/output.bin", param_schema_hash([]), "finance.lead"))


@pytest.fixture()
def table(monkeypatch):
    monkeypatch.setattr(device_download, "load_device_table",
                        lambda store, key, **kw: pd.DataFrame({"Mã": ["A"]}))


def test_a_pass_of_the_previous_recording_is_no_evidence_for_the_new_one(pg_store, table):
    seed_recording(pg_store, recording_id="rec_old", steps=STEPS, config=[], session=SESSION)
    seed_recording(pg_store, recording_id="rec_new", steps=STEPS, config=[], session=SESSION)
    _pass(pg_store, test_id="etr_000000000001", recording_id="rec_old", version=1)

    data, evidence = device_evidence(_skill("rec_new"), store=pg_store, tenant_id=TENANT,
                                     teach_session_id=SESSION)
    assert (data, evidence) == ({}, {"status": "missing"})

    _pass(pg_store, test_id="etr_000000000002", recording_id="rec_new", version=1)
    data, evidence = device_evidence(_skill("rec_new"), store=pg_store, tenant_id=TENANT,
                                     teach_session_id=SESSION)
    assert evidence == {"status": "pass", "test_replay_id": "etr_000000000002"}


def test_adoption_renumbering_does_not_make_the_evidence_stale(pg_store, table):
    """The skill id is derived from the step's name, so a skill taught before already holds
    version 1: adoption renumbers the new recording (unique per skill) — not an edit."""
    seed_recording(pg_store, recording_id="rec_prev", steps=STEPS, config=[], version=1,
                   session="ts_previous_session")
    with pg_store._conn() as c:
        _bind_card(pg_store, c, _skill("rec_pending_s_dl"), recording_id="rec_prev",
                   tenant_id=TENANT)
    seed_recording(pg_store, recording_id="rec_now", steps=STEPS, config=[], version=1,
                   session=SESSION)
    _pass(pg_store, test_id="etr_000000000003", recording_id="rec_now", version=1)
    card = _skill("rec_pending_s_dl")
    with pg_store._conn() as c:
        _bind_card(pg_store, c, card, recording_id="rec_now", tenant_id=TENANT)
        row = pg_store._fetchone(c, "SELECT version FROM skill_recordings WHERE id='rec_now'")
    assert dict(row)["version"] == 2           # renumbered by adoption …
    _, evidence = device_evidence(card, store=pg_store, tenant_id=TENANT,
                                  teach_session_id=SESSION)
    assert evidence == {"status": "pass", "test_replay_id": "etr_000000000003"}  # … still fresh
