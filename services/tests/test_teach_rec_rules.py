"""R-9 (spec ``teach-recorded-workflow-e2e``, Q6): a rule taught in words is ONE op that is
checked deterministically and dry-run on the sample before the person confirms it; an
ambiguous rule is asked back at most 3 times, then recorded as "chưa biểu diễn được".

Generic fixture (``generic_warehouse``, synthetic): the rule "bỏ hàng ngừng kinh doanh" on
one warehouse export. The pure check runs the REAL operation registry on the real fixture
file; the tool runs on a real migrated PostgreSQL session (``pg_store``).

Red when removed:
* the column check → a rule on a column the file lacks reaches the registry (``op_failed``
  instead of ``column_missing`` with the name);
* the empty / no-effect checks → a rule that deletes everything (or nothing) is "ready";
* the clarify counter → after 3 ask-backs the rule still answers ``ask``, no gap is stored;
* the tool registration → ``check_rule`` is not offered to / dispatched by the chat loop.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.ai.teach_rule_check import check_rule
from services.runtime.csv_io import read_excel_robust

FIXTURE = Path(__file__).parent / "fixtures" / "teach_recorded" / "generic_warehouse"
DROP_DISCONTINUED = {"kind": "transform", "params": {"rules": [{
    "type": "drop_rows",
    "conditions": [{"column": "Trạng thái", "op": "contains", "value": "Ngừng kinh doanh"}]}]}}


def _frame() -> pd.DataFrame:
    return read_excel_robust(FIXTURE / "stock_wh_north.xlsx")


def _discontinued(frame: pd.DataFrame) -> int:
    return int(frame["Trạng thái"].astype(str).str.contains("Ngừng kinh doanh").sum())


# ── the deterministic check (pure) ──────────────────────────────────────────

def test_a_valid_rule_is_dry_run_with_counts_and_three_affected_rows():
    frame = _frame()
    check = check_rule(DROP_DISCONTINUED, frame)
    assert check.ok, check
    assert check.rows_before == len(frame)
    assert check.rows_after == len(frame) - _discontinued(frame)
    assert 0 < len(check.affected) <= 3
    assert all(r["Trạng thái"] == "Ngừng kinh doanh" for r in check.affected)


@pytest.mark.parametrize(("op", "reason"), [
    ({"kind": "transform", "params": {"rules": [{"type": "drop_rows", "conditions": [
        {"column": "Tình trạng", "op": "contains", "value": "x"}]}]}}, "column_missing"),
    ({"kind": "transform", "params": {"rules": [{"type": "drop_rows",
                                                 "predicate": "expr: True"}]}}, "result_empty"),
    ({"kind": "transform", "params": {"rules": [{"type": "drop_rows", "conditions": [
        {"column": "Trạng thái", "op": "==", "value": "không có"}]}]}}, "no_effect"),
    ({"kind": "transform", "params": {"rules": "bỏ dòng lạ"}}, "op_invalid"),
    ({"kind": "reconcile", "params": {"key": ["Mã hàng"]}}, "kind_unsupported"),
])
def test_a_rule_that_cannot_be_trusted_is_named_not_repaired(op, reason):
    check = check_rule(op, _frame())
    assert not check.ok and check.reason == reason
    if reason == "column_missing":
        assert check.missing_columns == ["Tình trạng"]


def test_a_derived_column_and_an_aggregate_are_rules_too():
    frame = _frame()
    derived = check_rule({"kind": "derive_column", "params": {"derivations": [
        {"as": "Khoá", "expr": "col['Mã kho'] + '-' + col['Mã hàng']"}]}}, frame)
    assert derived.ok and derived.rows_after == len(frame) and "Khoá" in derived.affected[0]
    agg = check_rule({"kind": "aggregate", "params": {
        "group_by": ["Mã kho", "Mã hàng"],
        "aggregations": [{"field": "Số lượng tồn", "func": "sum", "as": "Tồn"}]}}, frame)
    assert agg.ok and agg.rows_after <= len(frame)


# ── the chat tool (real session) ─────────────────────────────────────────────

SKILL = "ton_kho_prep_0_transform"


@pytest.fixture()
def session(pg_store):
    from services.api.teams_session_store import get_teams_session_store

    frame = _frame().astype(str)
    store = get_teams_session_store()
    sid = store.create_session("fptshop", owner="finance.lead", name="Tồn kho")
    spec = {"skill_id": SKILL, "name": "An Lọc", "skill_type": "transform", "mission": "lọc",
            "inputs": [{"name": "ton_kho", "type": "table", "source": "skill"}],
            "outputs": [{"name": f"{SKILL}_out", "type": "table"}],
            "operations": [{"id": "op_t", "kind": "transform", "input_ref": "ton_kho",
                            "params": {"rules": [{"type": "dedupe"}]}}],
            "acceptance_criteria": [], "version": 1,
            "code_gen": {"escape_hatch": False, "custom_python": None}}
    store.update(sid, skill_specs=[spec], sample_columns={"upload_1": {"files": [{
        "filename": "stock_wh_north.xlsx", "columns": list(frame.columns),
        "row_sample": json.loads(frame.to_json(orient="records", force_ascii=False))}]}})
    return store, sid


def test_the_tool_answers_ready_with_the_dry_run_and_changes_nothing(session):
    from services.runtime.ai.teach_rule_tool import exec_check_rule

    store, sid = session
    before = store.draft_version(sid)
    out = exec_check_rule({"skill_id": SKILL, "sentence": "bỏ hàng ngừng kinh doanh",
                           "operation": DROP_DISCONTINUED}, session_id=sid, tenant_id="fptshop")
    assert out["status"] == "ready", out
    assert out["rows_after"] < out["rows_before"] and out["affected_rows"]
    assert out["operation"]["description"] == "bỏ hàng ngừng kinh doanh"
    assert store.draft_version(sid) == before          # a check is not an edit


def test_three_ask_backs_then_the_rule_is_recorded_as_a_gap(session):
    from services.runtime.ai.teach_rule_tool import GAPS_KEY, exec_check_rule

    store, sid = session
    call = {"skill_id": SKILL, "sentence": "bỏ dòng lạ", "question": "Dòng lạ là dòng nào?"}
    answers = [exec_check_rule(call, session_id=sid, tenant_id="fptshop") for _ in range(5)]
    assert [a["status"] for a in answers] == ["ask", "ask", "ask", "gap", "gap"]
    gaps = store.get(sid)[GAPS_KEY]
    assert len(gaps) == 1 and gaps[0]["status"] == "chưa biểu diễn được"
    assert gaps[0]["sentence"] == "bỏ dòng lạ" and gaps[0]["skill_id"] == SKILL
    # a failed check counts as an ask-back too, keyed by the person's sentence
    bad = {"skill_id": SKILL, "sentence": "bỏ theo tình trạng",
           "operation": {"kind": "transform", "params": {"rules": [{"type": "drop_rows",
                         "conditions": [{"column": "Tình trạng", "op": "==", "value": "x"}]}]}}}
    first = exec_check_rule(bad, session_id=sid, tenant_id="fptshop")
    assert first["status"] == "ask" and first["reason"] == "column_missing"


def test_another_tenant_cannot_use_the_session(session):
    from services.runtime.ai.teach_rule_tool import exec_check_rule

    _store, sid = session
    out = exec_check_rule({"skill_id": SKILL, "sentence": "x", "operation": DROP_DISCONTINUED},
                          session_id=sid, tenant_id="longchau")
    assert out["error"] == "SESSION_NOT_FOUND"


def test_check_rule_is_offered_and_dispatched_by_the_teach_chat():
    import ast
    import inspect

    from services.runtime.ai import chat_worker, chat_worker_tools
    from services.runtime.ai.teach_rule_tool import RULE_TOOL_EXECUTORS, RULE_TOOLS

    assert {t["name"] for t in RULE_TOOLS} == set(RULE_TOOL_EXECUTORS) == {"check_rule"}
    assert "check_rule" in chat_worker_tools.PII_BEARING_TOOLS   # sample rows are redacted
    src = inspect.getsource(chat_worker)
    assert "RULE_TOOLS" in {n.id for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Name)}
    dispatch = inspect.getsource(chat_worker_tools.execute_tool)
    assert "RULE_TOOL_EXECUTORS.get(name)" in dispatch
