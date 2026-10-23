"""teach-compose-v2 T-8 — v2 orchestration: propose → IR → compile → dry run → draft (R-5, R-6,
D-6, D-7, D-20).

End to end through ``POST /teach/{id}/propose`` on a v2 session: the LLM is a deterministic
double at the provider seam (``invoke_openai_compat``), so the real gateway, extraction,
assembly/governance, compiler, dry run (real executors) and draft writer run. The scripted
answers are the elements a person's words name for three golden v2 cases (tc10, tc13, tc19);
the assertions are about structure, pending nodes, dry-run row counts and persistence — never
about the golden ``expect`` blocks (not read here).
"""
from __future__ import annotations

import copy
import json
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from services.runtime.ai import llm_openai_compat
from services.runtime.ai import llm_service as gateway
from services.runtime.ai.process_ir import compose
from services.runtime.ai.process_ir.assemble import prepare_ir
from services.runtime.ai.process_ir.enums import IR_VERSION
from services.runtime.ai.trial_graph import PendingWalk, server_subgraph
from services.runtime.ai.trial_runner import run_real_trial, trial_clock
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _env_setup,
    auth_headers,
    client,
)

_TENANT = "fptshop"
_CASES = json.loads((Path(__file__).parent / "fixtures" / "teach_compose_golden"
                     / "cases_v2.json").read_text(encoding="utf-8"))["cases"]


def _case(prefix: str) -> dict[str, Any]:
    return next(c for c in _CASES if c["id"].startswith(prefix))


def _ev(case: dict[str, Any], quote: str) -> list[dict[str, Any]]:
    assert quote in case["description"], quote
    return [{"turn": 0, "quote": quote}]


def _drop(col: str, value: Any) -> dict[str, Any]:
    return {"rule": {"steps": [{"drop_rows": {"cmp": "eq", "left": {"col": col},
                                              "right": {"lit": value}}}]}}


def _script(case: dict[str, Any], *, sources, steps, rule, outputs) -> dict[str, list[Any]]:
    """tool → answers (the last one repeats): what the person's words name, nothing more."""
    return {"submit_param": [{"items": []}], "submit_source": [{"items": sources}],
            "submit_step": [{"items": steps}], "submit_rule": [rule],
            "submit_output": [{"items": outputs}], "submit_notification": [{"items": []}],
            "submit_approval": [{"items": []}]}


def _tc10() -> tuple[dict, dict]:
    c = _case("tc10")
    return c, _script(
        c, sources=[{"id": "src_cong_no", "acquire": "device_recording",
                     "sample_file": "cong_no.xlsx", "name": "Phần mềm công nợ",
                     "evidence": _ev(c, "đăng nhập một lần và bấm Xuất")}],
        steps=[{"id": "stp_bo_so_du_0", "kind": "clean", "inputs": ["src_cong_no"],
                "name": "Bỏ công nợ số dư 0",
                "evidence": _ev(c, "Bỏ các khoản công nợ có số dư bằng 0")}],
        rule=_drop("Số dư cuối kỳ", 0),
        outputs=[{"id": "out_cong_no", "name": "Công nợ", "format": "xlsx",
                  "input": "stp_bo_so_du_0", "evidence": _ev(c, "xuất file cho em")}])


def _tc13(total_column: str) -> tuple[dict, dict]:
    c = _case("tc13")
    return c, _script(
        c, sources=[{"id": "src_so_cai", "acquire": "upload",
                     "sample_file": "so_cai_doanh_thu.xlsx", "name": "Sổ cái doanh thu",
                     "evidence": _ev(c, "sổ cái doanh thu")},
                    {"id": "src_bang_ke", "acquire": "upload", "sample_file": "bang_ke_gtgt.xlsx",
                     "name": "Bảng kê", "evidence": _ev(c, "bảng kê hoá đơn GTGT")}],
        steps=[{"id": "stp_bo_tong_cong", "kind": "clean", "inputs": ["src_so_cai"],
                "name": "Bỏ dòng Tổng cộng",
                "evidence": _ev(c, "Bên sổ cái bỏ dòng Tổng cộng ở cuối file")},
               {"id": "stp_khop", "kind": "reconcile", "inputs": ["stp_bo_tong_cong", "src_bang_ke"],
                "name": "Khớp hai bên", "reconcile": {"keys": ["Số hoá đơn"],
                                                     "compare_fields": ["Số tiền"],
                                                     "tolerance": 0},
                "evidence": _ev(c, "Khớp hai bên theo số hoá đơn, lệch tiền quá 0đ là lệch")}],
        rule=_drop(total_column, "Tổng cộng"),
        outputs=[{"id": "out_ket_qua", "name": "Kết quả", "format": "xlsx", "input": "stp_khop",
                  "evidence": _ev(c, "xuất file kết quả cho em")}])


def _tc19() -> tuple[dict, dict]:
    c = _case("tc19")
    return c, _script(
        c, sources=[{"id": "src_khach_hang", "acquire": "upload", "sample_file": "khach_hang.xlsx",
                     "name": "Danh sách khách hàng",
                     "evidence": _ev(c, "Em tự tải lên file danh sách khách hàng")}],
        steps=[{"id": "stp_quan_trong", "kind": "clean", "inputs": ["src_khach_hang"],
                "name": "Lọc khách hàng quan trọng",
                "evidence": _ev(c, "Lọc ra những khách hàng quan trọng")}],
        rule={"pending": "rule_needs_values"},
        outputs=[{"id": "out_khach_hang", "name": "Khách hàng", "format": "xlsx",
                  "input": "stp_quan_trong", "evidence": _ev(c, "xuất file cho em")}])


class _Double:
    def __init__(self, script: dict[str, list[Any]]) -> None:
        self.script = {k: list(v) for k, v in script.items()}
        self.calls: list[str] = []

    def __call__(self, **kw: Any):
        assert kw["response_format"] is None  # never sent to openai_compat (TD-0310)
        tool = kw["tools"][0]["name"]
        self.calls.append(tool)
        queue = self.script[tool]
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        return "", {"input_tokens": 9, "output_tokens": 5}, {"raw": {},
                                                           "tool_input": copy.deepcopy(answer)}


@pytest.fixture
def llm(monkeypatch):
    """The provider seam answers; the gateway (+ ``ai_invocations`` audit on this test's own
    clone DB) runs for real."""
    monkeypatch.setattr(gateway, "_resolve_tier_config", lambda *a, **k: (
        "standard", {"model": "double", "provider": gateway._LLM_PROVIDER_OPENAI_COMPAT,
                     "base_url": "http://llm.test/v1"}))
    for name in ("_check_breaker", "_record_success", "_record_failure"):
        monkeypatch.setattr(gateway, name, lambda *_: None)
    monkeypatch.setattr(gateway, "llm_slot", lambda *_: nullcontext())

    def install(script: dict[str, list[Any]]) -> _Double:
        double = _Double(script)
        monkeypatch.setattr(llm_openai_compat, "invoke_openai_compat", double)
        return double
    return install


def _store():
    from services.api.teams_session_store import get_teams_session_store

    return get_teams_session_store()


def _v2_session(case: dict[str, Any], *, rows: bool = True) -> str:
    store = _store()
    sid = store.create_session(_TENANT, owner="finance.lead", name=case["id"][:30])
    slots = {s["file"]: {"files": [{
        "filename": s["file"], "columns": s["columns"],
        **({"row_sample": [dict(zip(s["columns"], r)) for r in s["rows"]]} if rows else {})}]}
        for s in case["samples"]}
    store.update(sid, compose_version="v2", typed_description=case["description"],
                 intake_spec={"sample_columns": slots})
    return sid


def _ai_rows() -> int:
    from services.runtime.store import Store

    store = Store()
    with store._conn() as conn:
        cur = store._exec(conn, "SELECT count(*) AS n FROM ai_invocations "
                                "WHERE feature LIKE 'teach_ir.%%'")
        return int(dict(cur.fetchone())["n"])


def _propose(client, headers, sid: str) -> dict[str, Any]:
    resp = client.post(f"/teach/{sid}/propose", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _nodes(sess: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {n["id"]: n for n in sess["current_graph"]["nodes"]}


def _edges(sess: dict[str, Any]) -> set[tuple[str, str]]:
    return {(e["source"], e["target"]) for e in sess["current_graph"]["edges"]}


# ── end to end through the propose door ─────────────────────────────────────

def test_tc10_composes_dry_runs_and_persists_one_draft(client, auth_headers, llm):
    case, script = _tc10()
    double = llm(script)
    sid = _v2_session(case)
    data = _propose(client, auth_headers, sid)

    sess = _store().get(sid)
    nodes = _nodes(sess)
    step = nodes["stp_bo_so_du_0"]
    # 7 sample rows, two with Số dư cuối kỳ = 0 ⇒ 5 kept, through the real executor
    assert (step["rows_before"], step["rows_after"], step["dry_run_status"]) == (7, 5, "pass")
    assert step["dry_run"]["result"] == "pass" and len(step["dry_run"]["affected"]) == 2
    assert not [n for n in nodes.values() if n.get("kind") == "pending"]
    assert data["rule_questions"] == [] and set(data) >= {"skills", "orchestration"}
    assert {c["id"] for c in data["skills"]} == {s["skill_id"] for s in sess["skill_specs"]}
    state = sess["process_ir"]
    assert state["ir"]["ir_version"] == IR_VERSION and state["patches"] == []
    assert sess["draft_version"] == 1 and sess["compose_version"] == "v2"
    # params×3 sources×3 steps×2 rule output notify×3 approval×3 — the 2nd step call is the
    # x1 G-S1 instruction-coverage recall round (a clause no element covers, e.g. the output's)
    assert double.calls.count("submit_step") == 2
    assert len(double.calls) == 16
    assert _ai_rows() == 16  # one ai_invocations row per model call (R-12)

    # idempotent: same request + samples ⇒ the stored draft, no model call, no new version
    again = _propose(client, auth_headers, sid)
    assert again == data and len(double.calls) == 16
    assert _store().get(sid)["draft_version"] == 1


def test_re_propose_after_a_lesson_started_keeps_the_lesson_state(client, auth_headers, llm):
    """T-33 R2: a rewrite of process_ir by propose must not drop process_ir.loop."""
    from services.runtime.ai.process_ir import lesson_state

    case, script = _tc10()
    llm(script)
    sid = _v2_session(case)
    _propose(client, auth_headers, sid)
    sess = _store().get(sid)
    loop = lesson_state.record_turn(lesson_state.load(sess), turn=0, message_id="tcm_m1",
                                    route="general", skill_ids=[])
    saved = lesson_state.save(sess, loop, tenant_id=_TENANT, actor="finance.lead",
                              expect_version=int(sess["draft_version"]))
    stored = _store().get(sid)
    _store().update(sid, process_ir={**stored["process_ir"], "input_hash": "stale"})
    _case, script = _tc10()
    llm(script)  # a fresh script: the cache misses, the IR is composed again
    _propose(client, auth_headers, sid)
    after = _store().get(sid)
    assert after["process_ir"]["input_hash"] != "stale"
    assert after["process_ir"]["loop"] == saved
    assert lesson_state.load(after) == saved


def test_a_v3_lesson_with_a_locked_skill_is_never_re_proposed(client, auth_headers, llm):
    """OQ-A8-1 (AD-S8I-4): once a skill is locked, a rebuild would drop the teacher's locks
    and letters — 409 by name, no model call, nothing written; per-skill edits remain."""
    from services.runtime.ai.process_ir import ir_edit

    case, script = _tc10()
    double = llm(script)
    sid = _v2_session(case)
    _propose(client, auth_headers, sid)
    stored = _store().get(sid)
    pir = stored["process_ir"]
    pir["ir"]["sources"][0]["review"] = ir_edit.locked_review("td_x", "finance.lead",
                                                              "2026-10-23T00:00:00Z")
    _store().update(sid, compose_version="v3", process_ir={**pir, "input_hash": "stale"})
    calls, version = len(double.calls), _store().get(sid)["draft_version"]
    resp = client.post(f"/teach/{sid}/propose", headers=auth_headers)
    assert resp.status_code == 409, resp.text
    assert "LESSON_REPROPOSE_LOCKED" in resp.text
    assert len(double.calls) == calls and _store().get(sid)["draft_version"] == version


def test_tc19_unexpressible_rule_stays_pending_in_place_and_holds_activation(
        client, auth_headers, llm):
    from services.api._teams_contract import open_rule_questions

    case, script = _tc19()
    llm(script)
    sid = _v2_session(case)
    data = _propose(client, auth_headers, sid)
    sess = _store().get(sid)
    pending = _nodes(sess)["stp_quan_trong"]
    assert (pending["kind"], pending["status"], pending["reason"]) == \
        ("pending", "pending", "rule_needs_values")
    assert pending["ir_element"] == "stp_quan_trong" and pending["expected_kind"] == "transform"
    report = next(n for n in sess["current_graph"]["nodes"]
                  if (n.get("data") or {}).get("ir_element") == "out_khach_hang")
    source = next(n for n in sess["current_graph"]["nodes"]
                  if (n.get("data") or {}).get("ir_element") == "src_khach_hang")
    assert {(source["id"], "stp_quan_trong"), ("stp_quan_trong", report["id"])} <= _edges(sess)
    assert "stp_quan_trong" not in {c["id"] for c in data["skills"]}  # no card, no op
    held = open_rule_questions(sess["team_proposal"], sess["current_graph"])
    assert [q["element_id"] for q in held] == ["stp_quan_trong"]

    check = client.post(f"/teach/{sid}/validate", headers=auth_headers).json()["data"]
    assert check["ok"] and check["issues"] == []  # the checklist judges the server part only
    resp = client.post(f"/teach/{sid}/activate", headers=auth_headers, json={
        "schedule_mode": "manual", "workflow_name": "WF chờ", "worker_id": _owner()})
    assert resp.status_code == 422, resp.text
    assert [e["code"] for e in resp.json()["errors"]] == ["OPEN_RULE_QUESTION"]


def _owner() -> str:
    from services.tests._workflow_owner_support import activate_owner

    return activate_owner()


def test_tc13_rule_that_changes_no_sample_row_becomes_pending_rule_no_effect(
        client, auth_headers, llm):
    case, script = _tc13("Số hoá đơn")  # "Tổng cộng" is in Diễn giải, not in Số hoá đơn
    llm(script)
    sid = _v2_session(case)
    _propose(client, auth_headers, sid)
    sess = _store().get(sid)
    nodes = _nodes(sess)
    assert nodes["stp_bo_tong_cong"]["reason"] == "rule_no_effect"
    # "Số tiền" is absent from the VAT list: x2 D-X2-1 grounds it on the sample to the VAT
    # list's "Doanh thu chưa thuế" (bridged by a rename) — the reconcile compiles and runs,
    # flagged as reading a pending upstream (it was a column_missing question before x2).
    khop = nodes["stp_khop"]
    assert khop.get("kind") != "pending" and khop["upstream_pending"] is True
    assert khop["dry_run_status"] == "pass"
    matched = [r for r in khop["dry_run"]["affected"] if r["_match"] == "match"]
    assert matched and all(r["Số tiền_left"] == r["Số tiền_right"] for r in matched)
    assert ("stp_bo_tong_cong", "stp_khop") in _edges(sess)
    derived = sess["process_ir"]["derived_questions"]
    assert [q["element_id"] for q in derived] == ["stp_bo_tong_cong"]
    stored = {q["element_id"] for q in sess["process_ir"]["ir"]["questions"]}
    assert "stp_bo_tong_cong" not in stored  # derived each compose, never baked into the IR


def test_tc13_rule_on_the_right_column_runs_with_row_counts(client, auth_headers, llm):
    case, script = _tc13("Diễn giải")
    llm(script)
    sid = _v2_session(case)
    _propose(client, auth_headers, sid)
    step = _nodes(_store().get(sid))["stp_bo_tong_cong"]
    assert (step["rows_before"], step["rows_after"], step["dry_run_status"]) == (7, 6, "pass")
    assert step["dry_run"]["affected"][0]["Diễn giải"] == "Tổng cộng"


def test_no_sample_rows_is_unverified_never_a_pass(client, auth_headers, llm):
    case, script = _tc10()
    llm(script)
    sid = _v2_session(case, rows=False)
    _propose(client, auth_headers, sid)
    step = _nodes(_store().get(sid))["stp_bo_so_du_0"]
    assert step["dry_run_status"] == "unverified_no_rows"
    assert step["dry_run"]["result"] == "no_rows" and "rows_after" not in step


def test_missing_request_text_is_refused_by_name(client, auth_headers, llm):
    double = llm({})
    store = _store()
    sid = store.create_session(_TENANT, owner="finance.lead", name="trống")
    store.update(sid, compose_version="v2")
    resp = client.post(f"/teach/{sid}/propose", headers=auth_headers)
    assert resp.status_code == 422, resp.text
    assert [e["code"] for e in resp.json()["errors"]] == ["COMPOSE_V2_REQUEST_MISSING"]
    assert double.calls == []


def test_file_only_request_composes_from_the_uploaded_document(client, auth_headers, llm):
    """No typed description: turn 0 is the uploaded requirement document (the source text
    v1 intake reads), so its instruction lines ground the elements as typed text would."""
    from services.api.teams_storage import TeamsFileStorage

    case, script = _tc10()
    double = llm(script)
    sid = _v2_session(case)
    _store().update(sid, typed_description="", uploaded_file_name="yeu_cau.md")
    TeamsFileStorage().put(_TENANT, sid, "yeu_cau.md", case["description"].encode("utf-8"))
    _propose(client, auth_headers, sid)
    sess = _store().get(sid)
    assert _nodes(sess)["stp_bo_so_du_0"]["dry_run_status"] == "pass"
    assert len(sess["process_ir"]["turns"]) == 1 and double.calls


@pytest.mark.parametrize(("upload", "code"), [
    ("mat_tich.md", "COMPOSE_V2_REQUEST_DOC_UNAVAILABLE"),  # uploaded, unreadable
    (None, "COMPOSE_V2_REQUEST_MISSING")])                   # only a model summary
def test_request_without_the_persons_words_is_refused(client, auth_headers, llm, upload,
                                                      code):
    double = llm({})
    store = _store()
    sid = store.create_session(_TENANT, owner="finance.lead", name="không lời")
    store.update(sid, compose_version="v2", uploaded_file_name=upload,
                 analysis={"summary": "Đối soát công nợ hằng tháng"})
    resp = client.post(f"/teach/{sid}/propose", headers=auth_headers)
    assert resp.status_code == 422, resp.text
    assert [e["code"] for e in resp.json()["errors"]] == [code]
    assert double.calls == []


# ── trial: pending skipped with its reason, downstream flagged (D-6) ─────────

def test_real_trial_skips_pending_and_flags_downstream(client, auth_headers, llm):
    case, script = _tc19()
    llm(script)
    sid = _v2_session(case)
    _propose(client, auth_headers, sid)
    sess = _store().get(sid)
    source = next(s for s in sess["skill_specs"] if s.get("skill_type") == "form_upload")
    frame = pd.DataFrame([dict(zip(case["samples"][0]["columns"], r))
                          for r in case["samples"][0]["rows"]])
    fixtures = {source["skill_id"]: {"inputs": {i["name"]: frame for i in source["inputs"]}}}
    out = run_real_trial(sess["team_proposal"], sess["current_graph"], mode="A",
                         sample_fixtures=fixtures)["data"]
    rows = {r["skill_id"]: r for r in out["results"]}
    assert rows["stp_quan_trong"]["status"] == "skipped"
    assert rows["stp_quan_trong"]["pending"] is True
    assert rows["stp_quan_trong"]["reason"] == "rule_needs_values"
    report = next(r for sid_, r in rows.items() if sid_ not in (source["skill_id"], "stp_quan_trong"))
    assert report.get("upstream_pending") is True and out["overall_status"] != "pass"


def test_pending_walk_passes_the_single_upstream_frame_through():
    graph = {"nodes": [{"id": "a"}, {"id": "p", "kind": "pending", "reason": "x"}, {"id": "b"}],
             "edges": [{"source": "a", "target": "p"}, {"source": "p", "target": "b"}]}
    frame = pd.DataFrame({"x": [1]})
    produced: dict[str, Any] = {"a": {"a_out": frame}, "a_out": frame}
    blocked: set[str] = set()
    walk = PendingWalk(graph)
    assert walk.skip("a", produced, blocked) is None
    row = walk.skip("p", produced, blocked)
    assert row["pending"] is True and produced["p_out"] is frame and not blocked
    results = [{"skill_id": "b"}]
    walk.flag(results, {"b": {"skill_spec": {"inputs": [{"name": "p_out"}],
                                             "outputs": [{"name": "b_out"}]}}})
    assert results[0]["upstream_pending"] is True


def test_server_subgraph_bridges_each_pending_node():
    graph = {"nodes": [{"id": "a"}, {"id": "p1", "kind": "pending"},
                       {"id": "p2", "status": "pending"}, {"id": "b"}],
             "edges": [{"source": "a", "target": "p1"}, {"source": "p1", "target": "p2"},
                       {"source": "p2", "target": "b"}]}
    sub = server_subgraph(graph)
    assert [n["id"] for n in sub["nodes"]] == ["a", "b"]
    assert [(e["source"], e["target"]) for e in sub["edges"]] == [("a", "b")]


def test_open_rule_questions_counts_pending_nodes_and_pending_cards():
    from services.api._teams_contract import open_rule_questions

    card = {"kind": "pending", "element_id": "stp_a", "blocking": False, "question": "?"}
    graph = {"nodes": [{"id": "stp_a", "kind": "pending"},
                       {"id": "stp_b", "kind": "pending", "reason": "column_missing"}]}
    held = open_rule_questions({"rule_questions": [card]}, graph)
    assert [q["element_id"] for q in held] == ["stp_a", "stp_b"]
    assert open_rule_questions({"rule_questions": []}, None) == []


# ── run_date is bound to the dry run's frozen clock (deterministic) ──────────

_ORDERS = "Hằng ngày em tải danh sách đơn hàng. Chỉ giữ đơn đặt từ 3 ngày trước trở về trước."


def _orders_ir() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    samples = [{"file": "don.csv", "columns": ["Mã đơn", "Ngày đặt"],
                "rows": [["D1", "2026-10-01"], ["D2", "2026-10-08"], ["D3", "2026-10-10"]]}]
    rule = {"steps": [{"keep_rows": {"cmp": "le", "left": {"col": "Ngày đặt"}, "right": {
        "date_add": {"x": {"run_date": True}, "days": -3}}}}]}
    parts = {"sources": [{"id": "src_don", "acquire": "upload", "sample_file": "don.csv",
                          "columns": ["Mã đơn", "Ngày đặt"],
                          "evidence": [{"turn": 0, "quote": "tải danh sách đơn hàng"}]}],
             "steps": [{"id": "stp_qua_han", "kind": "clean", "inputs": ["src_don"],
                        "rule": rule, "evidence": [{"turn": 0, "quote": "Chỉ giữ đơn đặt từ 3 "
                                                                        "ngày trước"}]}],
             "outputs": [], "notifications": [], "approvals": [], "params": [],
             "questions": []}
    ir = prepare_ir(parts, turns=[_ORDERS], channels={}, samples=samples).ir
    return ir, samples


@pytest.mark.parametrize(("day", "kept"), [("2026-10-11", 2), ("2026-10-05", 1)])
def test_run_date_rule_dry_runs_on_the_frozen_clock(day, kept):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    ir, samples = _orders_ir()
    clock = trial_clock(datetime.fromisoformat(f"{day}T09:00:00").replace(
        tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")))
    first = compose.compose_from_ir(ir, turns=[_ORDERS], samples=samples, run_clock=clock)
    again = compose.compose_from_ir(ir, turns=[_ORDERS], samples=samples, run_clock=clock)
    node = next(n for n in first.current_graph["nodes"] if n["id"] == "stp_qua_han")
    assert (node["rows_before"], node["rows_after"]) == (3, kept)
    assert first.current_graph == again.current_graph  # same IR + clock ⇒ same draft


# ── nothing extracted: never a silent empty draft (degrade-to-resolvable) ───

def _empty_script() -> dict[str, list[Any]]:
    return {f"submit_{k}": [{"items": []}] for k in
            ("param", "source", "step", "output", "notification", "approval")} \
        | {"submit_rule": [{"steps": []}]}


def test_extraction_that_grounds_nothing_asks_for_the_steps_and_holds_activation(
        client, auth_headers, llm):
    case, _ = _tc10()
    llm(_empty_script())
    sid = _v2_session(case)
    data = _propose(client, auth_headers, sid)
    asks = [q for q in data["rule_questions"] if q["reason"] == "nothing_extracted"]
    assert [(q["kind"], q["element_id"]) for q in asks] == [("pending", "step")]
    assert asks[0]["question"].startswith("Em chưa nhận ra bước xử lý nào")
    sess = _store().get(sid)
    derived = sess["process_ir"]["derived_questions"]
    assert [(q["element_id"], q["reason"]) for q in derived] == [("step", "nothing_extracted")]
    resp = client.post(f"/teach/{sid}/activate", headers=auth_headers, json={
        "schedule_mode": "manual", "workflow_name": "WF trống", "worker_id": _owner()})
    assert resp.status_code == 422, resp.text
    assert "OPEN_RULE_QUESTION" in [e["code"] for e in resp.json()["errors"]]


def test_nothing_extracted_is_derived_once_and_not_when_the_steps_are_already_asked():
    clock = trial_clock(None)
    asked = {"ir_version": "2.0", "questions": [{
        "id": "q_step_schema", "element_id": "step", "reason": "schema_invalid",
        "text": "Bước này chưa đủ thông tin."}]}
    for section in ("sources", "steps", "outputs", "notifications", "approvals", "params"):
        asked.setdefault(section, [])
    empty = {**asked, "questions": []}
    reasons = [q["reason"] for q in compose.compose_from_ir(
        empty, turns=["x"], samples=[], run_clock=clock).derived_questions]
    assert reasons == ["nothing_extracted"]
    composed = compose.compose_from_ir(asked, turns=["x"], samples=[], run_clock=clock)
    assert composed.derived_questions == []  # the person is already asked about the steps
    held = [q["element_id"] for q in composed.team_proposal["rule_questions"]]
    assert held == ["step"]
