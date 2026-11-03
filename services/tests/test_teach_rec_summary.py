"""T-5 (spec teach-recorded-workflow-e2e R-14 / R-18 / D-12): the deterministic
end-of-run summary — numbers, persistence, run event, chat card, hook, route.

Real migrated PostgreSQL (``pg_store``); the step outputs are seeded in their
PERSISTED wire forms (inline records, frame-envelope, TableRef) through the real
``Store.step_started/step_finished``. Each test is red when its rule is removed:

* counts come from the reconcile ``_match`` column, mapped to generic names, and an
  unknown status is counted, never dropped;
* per-rule impact only where both sides are measurable (``source_br`` carriers);
* ``finalize`` writes once and publishes once (``run_result`` event + card);
* a failed run has no summary; unverified narrative text is never stored;
* the worker hook summarises only result-bearing statuses;
* ``GET /runs/{id}/summary`` = contract ``RunSummary``, ``404`` for others / not yet.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import pytest

TENANT = "fptshop"
OWNER = "finance.lead"
OTHER = "builder.finance"   # same tenant, not the initiator, not an oversight role
WF = "wf_sum_t5"
SESSION = "ts_sum_t5"

RECONCILED = [{"k": "1", "_match": "match"}, {"k": "2", "_match": "match"},
              {"k": "3", "_match": "mismatch"}, {"k": "4", "_match": "missing_right"},
              {"k": "5", "_match": "missing_left"}, {"k": "6", "_match": "missing_left"}]
DEFINITION = {"steps": [
    {"id": "merge_0", "type": "ai_generated", "title": "Gộp"},
    {"id": "clean_0", "type": "ai_generated", "title": "Bỏ dòng huỷ",
     "depends_on": ["merge_0"],
     "config": {"skill_spec": {"provenance": {"source_br": ["E2"]},
                               "operations": [{"source_br": ["E4"]}]}}},
    {"id": "reconcile_0", "type": "ai_generated", "title": "Đối chiếu",
     "depends_on": ["clean_0"]},
]}
OUTPUTS = {
    "merge_0": {"frame": [{"k": str(i)} for i in range(10)]},
    "clean_0": {"frame": [{"k": str(i)} for i in range(7)]},
    "reconcile_0": {"result": RECONCILED},
}


def _seed(store, *, run_id: str = "run_sum_1", status: str = "succeeded",
          initiator: str = OWNER, session: str | None = None) -> str:
    now = store._now()
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
                       "created_by, definition_json, activated_by_session, created_at, "
                       "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO NOTHING",
                    (WF, "Quy trình mẫu", "finance", "published", TENANT, OWNER, OWNER,
                     store._json(DEFINITION), session, now, now))
        store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, "
                       "inputs_json, started_at) VALUES (?,?,?,?,?,?,?)",
                    (run_id, TENANT, WF, status, initiator, store._json({}), now))
    for step_id, outputs in OUTPUTS.items():
        sid = store.step_started(run_id, step_id, "ai_generated")
        store.step_finished(sid, "succeeded", outputs=outputs)
    return run_id


def _events(store, run_id: str, event_type: str) -> list[dict]:
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(
            c, "SELECT payload_json FROM audit_events WHERE run_id=%s AND event_type=%s",
            (run_id, event_type))]


# ── numbers ──────────────────────────────────────────────────────────────────

def _rows(outputs: dict) -> list[dict]:
    return [{"step_id": k, "status": "succeeded", "outputs_json": v} for k, v in outputs.items()]


def test_counts_map_the_reconcile_vocabulary_and_rules_measure_rows():
    from services.runtime.run_summary import compute_numbers

    numbers = compute_numbers(_rows(OUTPUTS), DEFINITION)
    assert numbers["counts"] == {"matched": 2, "mismatched": 1, "only_left": 1,
                                 "only_right": 2}
    assert numbers["rules"] == [
        {"rule_id": "E2", "label": "Bỏ dòng huỷ", "rows_before": 10, "rows_after": 7},
        {"rule_id": "E4", "label": "Bỏ dòng huỷ", "rows_before": 10, "rows_after": 7}]


def test_unknown_status_is_counted_not_dropped():
    from services.runtime.run_summary import compute_numbers

    out = {"r": {"result": [{"_match": "match"}, {"_match": "weird"}]}}
    assert compute_numbers(_rows(out), None)["counts"] == {"matched": 1, "unclassified": 1}


def test_envelope_and_spilled_frames_are_read():
    from services.runtime.perf import table_transport as tt
    from services.runtime.run_summary import compute_numbers

    env = {"__kind__": tt.FRAME_ENVELOPE_KIND, "columns": ["k", "_match"], "records": []}
    assert compute_numbers(_rows({"r": {"result": env}}), None)["counts"] == {}
    ref = {"__kind__": tt.TABLE_REF_KIND, "rows": 3, "columns": ["k", "_match"],
           "uri": "runs/x/out.parquet"}
    import pandas as pd
    frame = pd.DataFrame({"_match": ["match", "missing_left", "missing_left"]})
    with patch.object(tt, "resolve_ref", return_value=frame) as resolve:
        counts = compute_numbers(_rows({"r": {"result": ref}}), None)["counts"]
    assert counts == {"matched": 1, "only_right": 2}
    assert resolve.call_args.kwargs == {"columns": ["_match"]}  # column-projected read


def test_report_row_count_when_there_is_no_reconcile():
    from services.runtime.run_summary import compute_numbers

    out = {"report_0": {"report": {"format": "xlsx", "row_count": 12, "frame": None}}}
    assert compute_numbers(_rows(out), None) == {"counts": {"result_rows": 12}}


# ── finalize / publish ───────────────────────────────────────────────────────

def test_finalize_writes_once_and_publishes_once(pg_store):
    from services.runtime.run_summary import finalize

    run_id = _seed(pg_store)
    from services.runtime.run_summary import RUN_SUMMARY_TOTAL

    before = RUN_SUMMARY_TOTAL.labels("none")._value.get()
    from services.api.sse_bus import sse_bus, topic_run_events

    frames: list[tuple] = []
    with patch.object(sse_bus, "publish_sync",
                      side_effect=lambda topic, kind, data, **kw: frames.append(
                          (topic, kind, data))):
        first = finalize(run_id, store=pg_store)
        second = finalize(run_id, store=pg_store)
    assert first == second
    assert first["numbers"]["counts"]["matched"] == 2
    assert first["narrative"] is None and first["narrative_status"] == "none"
    events = _events(pg_store, run_id, "run_result")
    assert len(events) == 1
    payload = events[0]["payload_json"]
    payload = json.loads(payload) if isinstance(payload, str) else payload
    assert payload == {"narrative_status": "none"}
    # The run-stream frame is the contract ``RunResultEvent`` {run_id, narrative_status}.
    assert [(t, k, d) for t, k, d in frames if t == topic_run_events(run_id)] == [
        (topic_run_events(run_id), "run_result",
         {"narrative_status": "none", "run_id": run_id})]
    assert RUN_SUMMARY_TOTAL.labels("none")._value.get() == before + 1


def test_a_failed_run_has_no_summary(pg_store):
    from services.runtime.run_summary import finalize, load

    run_id = _seed(pg_store, status="failed")
    assert finalize(run_id, store=pg_store) is None
    assert load(run_id, store=pg_store) is None


def test_attach_narrative_keeps_only_verified_text(pg_store):
    from services.runtime.run_summary import attach_narrative, finalize

    run_id = _seed(pg_store)
    finalize(run_id, store=pg_store)
    held = attach_narrative(run_id, "Khớp 3 dòng", "held", store=pg_store)
    assert held["narrative"] is None and held["narrative_status"] == "held"
    ok = attach_narrative(run_id, "Khớp 2 dòng", "verified", store=pg_store)
    assert ok["narrative"] == "Khớp 2 dòng"
    with pytest.raises(ValueError):
        attach_narrative(run_id, "x", "maybe", store=pg_store)
    assert len(_events(pg_store, run_id, "run_result")) == 3


def test_card_is_pushed_into_the_owner_teach_chat(pg_store):
    from services.api.teams_chat_store import TeamsChatStore
    from services.runtime.ai.chat_card_schema import validate_card
    from services.runtime.run_summary import finalize

    run_id = _seed(pg_store, session=SESSION)
    chat = TeamsChatStore(pg_store.dsn)
    with patch("services.api.teams_chat_store.get_teams_chat_store", return_value=chat):
        finalize(run_id, store=pg_store)
    (message,) = chat.list_messages(SESSION, TENANT)
    assert message["role"] == "assistant" and message["phase"] == "run_result"
    assert "Khớp: 2" in message["content"] and f"/runs/{run_id}" in message["content"]
    card = message["tool_calls"][0]["card"]
    assert validate_card(card)["numbers"]["counts"]["only_right"] == 2


def test_summary_text_is_deterministic_and_has_no_unverified_text():
    from services.runtime.run_summary import summary_text

    summary = {"numbers": {"counts": {"matched": 5}}, "narrative": "chưa kiểm",
               "narrative_status": "held"}
    text = summary_text(summary, workflow_name="Q", run_id="run_1", link="/runs/run_1")
    assert text == "Kết quả lượt chạy «Q» (run_1):\n• Khớp: 5\nXem chi tiết: /runs/run_1"


# ── worker hook ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("status,summarised", [("succeeded", True), ("degraded", True),
                                                ("failed", False), ("running", False)])
def test_worker_hook_summarises_only_result_statuses(status, summarised):
    from services.runtime import worker

    calls: list[str] = []

    async def base(run_id, status, outputs=None, error=None):
        return {"run_id": run_id, "status": status}

    async def go():
        wrapped = worker._with_run_summary(base)
        out = await wrapped("run_h", status)
        await asyncio.gather(*list(worker._SUMMARY_FUTURES))
        return out

    with patch.object(worker, "_finalize_run_summary", calls.append):
        out = asyncio.run(go())
    assert out == {"run_id": "run_h", "status": status}
    assert calls == (["run_h"] if summarised else [])


# ── route ────────────────────────────────────────────────────────────────────

@pytest.fixture
def client(pg_store):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from services.api import routes_run_summary
    from services.api.auth import make_dev_token

    app = FastAPI()
    app.include_router(routes_run_summary.router)

    def get(run_id: str, user: str = OWNER):
        return TestClient(app).get(f"/runs/{run_id}/summary", headers={
            "Authorization": f"Bearer {make_dev_token(user)}"})

    with patch("services.api.app._store", pg_store):
        yield get


def test_route_returns_the_contract_shape_and_backfills(pg_store, client):
    import jsonschema
    import yaml

    run_id = _seed(pg_store)                 # no hook ran: the GET summarises it
    resp = client(run_id)
    assert resp.status_code == 200, resp.text
    spec = yaml.safe_load((Path(__file__).resolve().parents[2]
                           / "contracts/openapi/agentos-core.yaml").read_text())
    defs = json.loads(json.dumps(spec["components"]["schemas"])
                      .replace("#/components/schemas/", "#/$defs/"))
    jsonschema.validate(resp.json(), {**defs["RunSummary"], "$defs": defs})


def test_route_hides_other_people_runs_and_unfinished_runs(pg_store, client):
    run_id = _seed(pg_store)
    assert client(run_id, OTHER).status_code == 404
    assert client("run_missing").status_code == 404
    running = _seed(pg_store, run_id="run_sum_2", status="running")
    assert client(running).status_code == 404


def test_route_adds_the_declared_result_tables(pg_store, client):
    """Spec ams-inc-08-1-aegis T-15 (API side of the "Kết quả" card): a definition that
    declares ``result_steps`` gets ``results`` — one entry per declared step, read back from
    the persisted (JSONB) step outputs — and the response still matches ``RunSummary``."""
    import jsonschema
    import yaml

    run_id = _seed(pg_store, run_id="run_sum_res")
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE workflows SET definition_json=? WHERE id=?",
                       (pg_store._json({**DEFINITION, "result_steps": ["reconcile_0", "clean_0"]}),
                        WF))
    resp = client(run_id)
    assert resp.status_code == 200, resp.text
    spec = yaml.safe_load((Path(__file__).resolve().parents[2]
                           / "contracts/openapi/agentos-core.yaml").read_text())
    defs = json.loads(json.dumps(spec["components"]["schemas"])
                      .replace("#/components/schemas/", "#/$defs/"))
    body = resp.json()
    jsonschema.validate(body, {**defs["RunSummary"], "$defs": defs})
    reconcile, clean = body["results"]
    assert (reconcile["step_id"], reconcile["title"], reconcile["status"]) == (
        "reconcile_0", "Đối chiếu", "succeeded")
    assert set(reconcile["columns"]) == {"k", "_match"} and reconcile["row_count"] == 6
    by_key = {dict(zip(reconcile["columns"], r))["k"]: dict(zip(reconcile["columns"], r))
              for r in reconcile["rows"]}
    assert by_key["3"]["_match"] == "mismatch" and reconcile["truncated"] is False
    assert (clean["step_id"], clean["row_count"], len(clean["rows"])) == ("clean_0", 7, 7)
