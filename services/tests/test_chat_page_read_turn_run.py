"""Confirming a ``sheet_page_read`` plan and the end of its run (spec
cowork-sheet-row-enrich, Stage 2b H2): the Run click is a normal ``confirm``; no read
grant ⇒ nothing starts and the person is asked for the site; the run's end carries
``run_result.diff`` / ``summary`` and ``error_recovery`` for a partial / failed run.

Same harness as ``test_chat_page_read_turn.py`` (REAL Postgres + gateway + validator;
doubles for the H1 planner, the run store and Temporal-side state).
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from services.api import _chat_dispatch
from services.runtime.ai import chat_card_schema, chat_confirm
from services.runtime.intent import sheet_run_end

from .test_chat_page_read_turn import (  # noqa: F401 — fixtures
    ORIGIN, TENANT, _attach, _cards, _grant, _pending, _post, _principal, _text,
    client, guard, intent_db, objects, planner,
)

DIFF = [{"row_key": "r2", "label": "Lượt reaction", "field": "reactions", "old": 10,
         "new": 12, "approx": False, "note": "✅ Đã cập nhật"},
        {"row_key": "r3", "label": "Lượt reaction", "field": "reactions", "old": None,
         "new": None, "approx": False, "note": "❌ Trang yêu cầu đăng nhập"}]
ROWS = [{"__row_key": "r2", "__url": "https://news.example.com/p/1", "__read_status": "ok",
         "__read_reason": ""},
        {"__row_key": "r3", "__url": "https://news.example.com/p/2",
         "__read_status": "failed", "__read_reason": "login_wall"},
        {"__row_key": "r4", "__url": "https://news.example.com/p/3",
         "__read_status": "ok", "__read_reason": ""}]


class _Store:
    def __init__(self, phase="succeeded", steps=None):
        self.phase, self.steps = phase, steps or []

    def get_run(self, run_id):
        return {"run_id": run_id, "status": self.phase, "error": None}

    def list_steps(self, run_id):
        return self.steps

    def list_approvals(self, **_kw):
        return []

    def list_artifacts(self, run_id):
        return [{"id": 7, "path": "tenants/x/out.csv", "name": "links (đã cập nhật).csv"}]


@pytest.fixture
def runs(monkeypatch):
    store = _Store()
    monkeypatch.setattr("services.api.routes_runs._get_store", lambda: store)
    monkeypatch.setattr("services.api.authz_evaluator.authorize",
                        lambda principal, permission: SimpleNamespace(allow=True))
    monkeypatch.setattr("services.runtime.run_summary.load", lambda run_id, store=None: None)
    return store


def _turn(client, conn, objects, *, grant=True):
    if grant:
        _grant(conn)
    res = _post(client, _attach(conn, objects))
    plan = next(c for c in _cards(res) if c["card"] == "work_plan")
    return plan["plan_id"], plan["plan_hash"]


def _frames(raw: list[str]) -> list[dict]:
    """SSE frames (``id:`` + ``data:`` lines) → their JSON parts."""
    return [json.loads(line[6:]) for frame in raw for line in frame.splitlines()
            if line.startswith("data: ") and line[6:] != "[DONE]"]


def _confirm(client, of_turn, plan_hash, key="conv.k1"):
    return client.post("/chat", headers={"Idempotency-Key": key}, json={
        "surface": "cowork", "conversation_id": "conv_5e1a0c77",
        "message": {"kind": "confirm", "of_turn": of_turn, "plan_hash": plan_hash,
                    "decision": "approve"}})


def _completed(conn, turn="turn_s1") -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT workflow_id, response_data FROM human_tasks WHERE "
                    "task_type='chat_confirm' AND status='completed' "
                    "AND input_fields @> %s::jsonb", (json.dumps([{"turn_id": turn}]),))
        return [dict(r) for r in cur.fetchall()]


# ── confirm ──────────────────────────────────────────────────────────────────

def test_run_click_starts_the_plan_once_and_a_retry_replays_it(
        client, intent_db, planner, guard, objects, runs):
    of_turn, plan_hash = _turn(client, intent_db, objects)
    res = _confirm(client, of_turn, plan_hash)
    assert res.status_code == 200, res.text
    assert planner.start_calls == ["prp_0123456789abcdef"]
    status = [c for c in _cards(res) if c["card"] == "run_status"]
    assert status and status[0]["run_id"] == "run_1"
    assert status[0]["workflow_id"] == "wf_pr_1"
    (row,) = _completed(intent_db)
    assert row["workflow_id"] == "wf_pr_1" and row["response_data"]["run_id"] == "run_1"
    again = _confirm(client, of_turn, plan_hash)        # same Idempotency-Key
    assert again.status_code == 200, again.text
    assert planner.start_calls == ["prp_0123456789abcdef"]   # never a second run
    assert [c for c in _cards(again) if c["card"] == "run_status"][0]["workflow_id"] == "wf_pr_1"


def test_without_the_grant_nothing_starts_and_the_same_confirm_works_after_it(
        client, intent_db, planner, guard, objects, runs):
    """RED when a missing grant consumes the confirmation for good (the person could
    never run the plan after allowing the site) or surfaces as a 5xx."""
    of_turn, plan_hash = _turn(client, intent_db, objects, grant=False)
    planner.grant = False
    res = _confirm(client, of_turn, plan_hash)
    assert res.status_code == 200, res.text
    assert "error" not in [p["type"] for p in json.loads("[" + ",".join(
        line[6:] for line in res.text.splitlines()
        if line.startswith("data: ") and line[6:] != "[DONE]") + "]")]
    assert not [c for c in _cards(res) if c["card"] == "run_status"]
    assert len(_pending(intent_db)) == 1             # parked again, same turn + hash
    assert _completed(intent_db)[0]["response_data"].get("run_id") is None
    planner.grant = True                              # the person allowed the site
    res = _confirm(client, of_turn, plan_hash)        # the very same click
    assert res.status_code == 200, res.text
    assert [c for c in _cards(res) if c["card"] == "run_status"][0]["run_id"] == "run_2"
    assert planner.start_calls == ["prp_0123456789abcdef"] * 2


def test_a_refused_start_streams_the_permission_request(
        client, intent_db, planner, guard, objects, runs):
    _turn(client, intent_db, objects)
    planner.grant = False
    stored = chat_confirm.consume_confirmation(
        intent_db, tenant_id=TENANT, turn_id="turn_s1",
        plan_hash=_pending(intent_db)[0]["input_fields"][0]["plan_hash"],
        principal_sub="finance.lead")
    prepared = {"plan": chat_confirm.rebuild_plan(stored, turn_id="turn_s1"),
                "turn_id": "turn_s1", "task_id": stored["task_id"]}
    out = asyncio.run(_chat_dispatch.start_confirmed_plan(_principal(), TENANT, prepared))
    assert "run_id" not in out

    async def _drain():
        return [frame async for frame in out["stream"]]

    frames = _frames(asyncio.run(_drain()))
    cards = [f["data"] for f in frames if f["type"] == "data-chat_card"]
    assert [c["card"] for c in cards] == ["permission_request"]
    assert (cards[0]["origin"], cards[0]["level"]) == (ORIGIN, "Q1")
    assert len(_pending(intent_db)) == 1


def test_a_confirmed_sheet_plan_rebuilds_as_a_gated_write():
    from services.runtime.intent.plan import plan_hash

    params = {"attachment_id": "att_0", "proposal_hash": "sha256:p"}
    target = "sheet_read:prp_1"
    plan = chat_confirm.rebuild_plan(
        {"kind": "sheet_page_read", "target": target, "params": params,
         "plan_hash": plan_hash("sheet_page_read", target, params)}, turn_id="t")
    assert (plan.kind, plan.effects, plan.delegation_level) == ("sheet_page_read", "write", 2)
    assert chat_confirm.is_startable(plan.kind, plan.target)


# ── run end ──────────────────────────────────────────────────────────────────

def _steps(*, summary=True):
    report = {"artifact": {"format": "csv", "row_count": 3}, "diff": DIFF}
    if summary:
        report["summary"] = {"ok": 2, "partial": 0, "failed": 1, "total": 3}
    return [{"step_id": "read", "status": "succeeded", "outputs_json": {"rows": [[r] for r in ROWS]}},
            {"step_id": "report", "status": "succeeded", "outputs_json": {"out": report}}]


def test_a_partial_run_ends_with_the_diff_the_summary_and_a_way_out(runs):
    runs.phase, runs.steps = "partially_failed", _steps()
    prepared = {"run_id": "run_9", "workflow_id": "wf_pr_1", "store": runs,
                "tenant_id": TENANT, "steps_total": 2, "definition": {}}

    async def _drain():
        return [f async for f in _chat_dispatch.sheet_run_stream(prepared)]

    frames = _frames(asyncio.run(_drain()))
    cards = [f["data"] for f in frames if f["type"] == "data-chat_card"]
    assert [c["card"] for c in cards] == ["run_status", "run_result", "error_recovery"]
    result, recovery = cards[1], cards[2]
    assert result["diff"] == DIFF
    assert result["summary"] == {"ok": 2, "partial": 0, "failed": 1, "total": 3}
    assert result["artifacts"] == [{"artifact_id": 7, "name": "links (đã cập nhật).csv"}]
    assert recovery["run_id"] == "run_9" and recovery["failed_rows"] == 1
    # no dead-end ``open_login`` (capture-only replays never park on a sign-in page); the
    # failed row can be retried (R-9, stage 4) — the chip label names this run
    assert [a["kind"] for a in recovery["actions"]] == ["retry_failed", "dismiss"]
    assert recovery["actions"][0]["id"] == "sheet_read:retry:run_9"
    assert ORIGIN.split("://", 1)[-1] in recovery["reason_text"]
    text = "".join(f["delta"] for f in frames if f["type"] == "text-delta")
    assert text.startswith("Xong 2/3 dòng có số mới")


def test_the_summary_comes_from_the_rows_when_the_report_has_none():
    text, cards = sheet_run_end.end_cards(
        run_id="run_1", phase="partially_failed", steps=_steps(summary=False),
        base_card=chat_card_schema.validate_card({
            "card": "run_result", "run_id": "run_1", "numbers": {"counts": {}},
            "narrative": None, "narrative_status": "none", "artifacts": []}))
    assert cards[0]["summary"] == {"ok": 2, "partial": 0, "failed": 1, "total": 3}
    assert cards[1]["card"] == "error_recovery"


def test_a_clean_run_has_no_recovery_card_and_a_failed_run_only_recovery():
    rows_ok = [{"step_id": "r", "status": "succeeded",
                "outputs_json": {"out": {"diff": DIFF[:1],
                                         "summary": {"ok": 1, "partial": 0, "failed": 0,
                                                     "total": 1}}}}]
    base = chat_card_schema.validate_card({
        "card": "run_result", "run_id": "run_1", "numbers": {"counts": {}},
        "narrative": None, "narrative_status": "none", "artifacts": []})
    _text_ok, cards = sheet_run_end.end_cards(run_id="run_1", phase="succeeded",
                                              base_card=base, steps=rows_ok)
    assert [c["card"] for c in cards] == ["run_result"]
    _text_bad, cards = sheet_run_end.end_cards(run_id="run_1", phase="failed",
                                               base_card=base, steps=[])
    assert [c["card"] for c in cards] == ["error_recovery"]
    assert [a["kind"] for a in cards[0]["actions"]] == ["dismiss"]
    assert "failed_rows" not in cards[0]
