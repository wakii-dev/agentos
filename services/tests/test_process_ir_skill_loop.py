"""teach-compose-v2 T-19 — the skill loop (R-17…R-21, R-31, R-32, D-22, D-25, D-29, D-35).

A PG teams session holds a hand-built Process IR (source → clean → clean → output) with the
lesson state of the real ``lesson_state``; every door runs end to end: the real compiler +
executor for the skill tests and the real ``compose.persist`` (``mutate_draft`` +
``expect_version``) for the writes. The model is a deterministic double at the provider seam
(``invoke_openai_compat``) that also records every prompt — so the R-29/R-30 promise "a
correction prompt carries no other skill's turns" is checked on the real request.
"""
from __future__ import annotations

import copy
import json
from contextlib import nullcontext
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from services.runtime.ai import llm_openai_compat
from services.runtime.ai import llm_service as gateway
from services.runtime.ai._text_provenance import instruction_text
from services.runtime.ai.process_ir import clarify, ir_edit, lesson_state, skill_loop, skill_test
from services.notifications.channels import CHANNEL_PHRASES
from services.runtime.ai.process_ir.assemble import prepare_ir
from services.runtime.ai.process_ir.extract import redact_parts
from services.runtime.ai.process_ir.validate import SCHEMA_DIR
from services.runtime.ai.trial_runner import trial_clock

TENANT = "t_skill_loop"
TURN = ("Mỗi tháng em tải file ban_hang.xlsx. Bỏ các dòng có Trạng thái là Đã hủy. "
        "Chỉ giữ đơn có Thành tiền lớn hơn 100. Xuất file Excel Kết quả.")
COLS = ["Mã đơn", "Trạng thái", "Thành tiền"]
ROWS = [["D1", "Đã hủy", 100], ["D2", "Hoàn tất", 200], ["D3", "Hoàn tất", 50],
        ["D4", "Hoàn tất", 300]]
SAMPLE_COLUMNS = {"intake:ban_hang": {"filename": "ban_hang.xlsx", "columns": COLS,
                                      "row_sample": [dict(zip(COLS, r)) for r in ROWS]}}
SAMPLES = [{"file": "ban_hang.xlsx", "columns": COLS, "rows": ROWS}]
CLOCK = trial_clock(datetime(2026, 10, 1, 9, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")))


def _ev(quote: str, turn: int = 0) -> list[dict[str, Any]]:
    return [{"turn": turn, "quote": quote}]


def _cmp(op: str, col: str, lit: Any) -> dict[str, Any]:
    return {"cmp": op, "left": {"col": col}, "right": {"lit": lit}}


def _ir() -> dict[str, Any]:
    return {
        "ir_version": "2.0",
        "sources": [{"id": "src_sales", "acquire": "upload", "sample_file": "ban_hang.xlsx",
                     "name": "Bán hàng", "evidence": _ev("tải file ban_hang.xlsx")}],
        "steps": [
            {"id": "stp_clean", "kind": "clean", "inputs": ["src_sales"], "name": "Bỏ đơn huỷ",
             "evidence": _ev("Bỏ các dòng có Trạng thái là Đã hủy"),
             "rule": {"steps": [{"drop_rows": _cmp("eq", "Trạng thái", "Đã hủy")}]}},
            {"id": "stp_big", "kind": "clean", "inputs": ["stp_clean"], "name": "Đơn lớn",
             "evidence": _ev("Chỉ giữ đơn có Thành tiền lớn hơn 100"),
             "rule": {"steps": [{"keep_rows": _cmp("gt", "Thành tiền", 100)}]}}],
        "outputs": [{"id": "out_result", "name": "Kết quả", "format": "xlsx", "input": "stp_big",
                     "evidence": _ev("Xuất file Excel Kết quả")}],
        "notifications": [], "approvals": [], "params": [], "questions": []}


class _Double:
    """The provider seam: answers per tool, records every request (prompt included)."""

    def __init__(self, script: dict[str, list[Any]]) -> None:
        self.script = {k: list(v) for k, v in script.items()}
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kw: Any):
        tool = kw["tools"][0]["name"]
        self.calls.append({"tool": tool, **kw})
        queue = self.script[tool]
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        return "", {"input_tokens": 3, "output_tokens": 2}, {
            "raw": {}, "tool_input": copy.deepcopy(answer)}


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


def _gw() -> gateway.LLMService:
    return gateway.LLMService.__new__(gateway.LLMService)


def _start(ir: dict[str, Any], asked: tuple[str, ...] = ()) -> tuple[Any, str]:
    from services.api.teams_session_store import get_teams_session_store

    store = get_teams_session_store()
    sid = store.create_session(TENANT, owner="u1", name="lesson")
    turns = redact_parts([instruction_text(TURN)], {}, TENANT)[0]
    prepared = prepare_ir({k: v for k, v in ir.items() if k != "ir_version"}, turns=turns,
                          channels=CHANNEL_PHRASES, samples=SAMPLES)  # the T-5 path (offsets)
    assert [q["id"] for q in prepared.ir["questions"]] == list(asked)
    store.update(sid, compose_version="v2", typed_description=TURN,
                 team_proposal={"skills": []}, sample_columns=SAMPLE_COLUMNS,
                 process_ir={"ir": prepared.ir, "turns": turns, "patches": [],
                             "dry_run_clock": CLOCK})
    skill_loop.next(store.get(sid), tenant_id=TENANT, actor="u1")
    return store, sid


@pytest.fixture
def lesson(llm):
    """A session in the skills phase (``next`` ran: letters A–D, cursor on A)."""
    llm({})
    return _start(_ir())


def _view(store, sid) -> dict[str, Any]:
    return skill_loop.view(store.get(sid))


def _card(view: dict[str, Any], eid: str) -> dict[str, Any]:
    return next(c for c in view["skills"] if c["element_id"] == eid)


def _lock(store, sid, eid: str) -> dict[str, Any]:
    v = skill_loop.test(store.get(sid), eid, tenant_id=TENANT)
    s = store.get(sid)
    return skill_loop.lock(s, eid, test_digest=_card(v, eid)["test"]["test_digest"],
                           expect_version=int(s["draft_version"]), actor="u1", tenant_id=TENANT)


def _loop_validator() -> Draft202012Validator:
    docs = {n: json.loads((SCHEMA_DIR / n).read_text(encoding="utf-8")) for n in (
        "teach-skill-loop.schema.json", "process-ir.schema.json", "rule-ir.schema.json",
        "recording-param-schema.schema.json")}
    registry = Registry().with_resources(
        (d["$id"], Resource.from_contents(d)) for d in docs.values())
    return Draft202012Validator(docs["teach-skill-loop.schema.json"], registry=registry)


def _rule_answer(rule_steps: list[dict[str, Any]]) -> dict[str, Any]:
    return {"rule": {"steps": rule_steps}}


# ── start, test, lock ────────────────────────────────────────────────────────────────

def test_next_starts_the_lesson_with_stable_letters_and_the_cursor_on_the_first(lesson):
    store, sid = lesson
    v = _view(store, sid)
    _loop_validator().validate(v)
    assert v["phase"] == "skills" and v["cursor"] == "src_sales"
    assert [(c["letter"], c["element_id"], c["state"]) for c in v["skills"]] == [
        ("A", "src_sales", "proposed"), ("B", "stp_clean", "proposed"),
        ("C", "stp_big", "proposed"), ("D", "out_result", "proposed")]
    assert _card(v, "stp_clean")["explanation"]["rule_text"] == \
        "Bỏ các dòng có Trạng thái = Đã hủy."
    loop = store.get(sid)["process_ir"]["loop"]
    assert loop["letter_high_water"] == "D" and loop["resume"]["updated_by"] == "u1"


def test_a_test_shows_rows_with_reasons_and_a_lock_pins_its_digest(lesson):
    store, sid = lesson
    v = skill_loop.test(store.get(sid), "stp_clean", tenant_id=TENANT)
    _loop_validator().validate(v)
    card = _card(v, "stp_clean")
    assert card["state"] == "testing" and card["test"]["result"] == "pass"
    rows = {r["row"]: r for r in card["test"]["table"]["rows"]}
    assert rows[1]["outcome"] == "dropped" and rows[1]["reasons"]
    assert (card["test"]["rows_before"], card["test"]["rows_after"]) == (4, 3)
    _lock(store, sid, "src_sales")
    v = _lock(store, sid, "stp_clean")
    assert _card(v, "stp_clean")["state"] == "locked" and v["cursor"] == "stp_big"
    state = store.get(sid)["process_ir"]
    el = ir_edit.element(state["ir"], "stp_clean")
    assert el["review"]["test_digest"] == card["test"]["test_digest"]
    assert state["loop"]["skills"]["stp_clean"]["element_digest"] == \
        lesson_state.element_digest(el)  # written in the SAME save as the review
    assert [p["op"] for p in state["patches"]] == ["lock", "lock"]


def test_lock_on_a_stale_test_digest_is_refused(lesson):
    store, sid = lesson
    skill_loop.test(store.get(sid), "src_sales", tenant_id=TENANT)
    s = store.get(sid)
    with pytest.raises(skill_loop.SkillLoopError) as err:
        skill_loop.lock(s, "src_sales", test_digest="0" * 64,
                        expect_version=int(s["draft_version"]), actor="u1", tenant_id=TENANT)
    assert err.value.code == "SKILL_TEST_STALE"
    assert not ir_edit.is_locked(ir_edit.element(store.get(sid)["process_ir"]["ir"], "src_sales"))


def test_lock_on_an_old_draft_version_is_refused_and_nothing_changes(lesson):
    store, sid = lesson
    v = skill_loop.test(store.get(sid), "src_sales", tenant_id=TENANT)
    s = store.get(sid)
    with pytest.raises(Exception) as err:
        skill_loop.lock(s, "src_sales", test_digest=_card(v, "src_sales")["test"]["test_digest"],
                        expect_version=int(s["draft_version"]) - 1, actor="u1",
                        tenant_id=TENANT)
    assert [e.code for e in err.value.errors] == ["DRAFT_VERSION_STALE"]
    assert not ir_edit.is_locked(ir_edit.element(store.get(sid)["process_ir"]["ir"], "src_sales"))


# ── corrections ─────────────────────────────────────────────────────────────────────

def _to_c(store, sid) -> None:
    _lock(store, sid, "src_sales")
    _lock(store, sid, "stp_clean")


def test_correction_reextracts_only_the_target_from_its_own_turns(lesson, llm):
    store, sid = lesson
    _to_c(store, sid)
    s = store.get(sid)
    skill_loop.unlock(s, "stp_clean", expect_version=int(s["draft_version"]), actor="u1",
                      tenant_id=TENANT)
    double = llm({"submit_rule": [_rule_answer([{"drop_rows": {"or": [
        _cmp("eq", "Trạng thái", "Đã hủy"), _cmp("eq", "Mã đơn", "D9")]}}])]})
    skill_loop.correct(store.get(sid), "stp_clean", "Bỏ cả đơn D9 nữa nhé", tenant_id=TENANT,
                       actor="u1", llm=_gw())
    _lock(store, sid, "stp_clean")
    double = llm({"submit_rule": [_rule_answer([{"keep_rows": _cmp("gt", "Thành tiền", 250)}])]})
    v = skill_loop.correct(store.get(sid), "stp_big", "Chỉ giữ đơn lớn hơn 250 thôi",
                           tenant_id=TENANT, actor="u1", llm=_gw())
    assert [c["tool"] for c in double.calls] == ["submit_rule"]
    prompt = double.calls[0]["user_prompt"]
    assert "lớn hơn 250" in prompt and "[turn 2]" in prompt
    assert "Bỏ cả đơn D9" not in prompt and "[turn 1]" not in prompt  # B's turn: never
    state = store.get(sid)["process_ir"]
    assert ir_edit.element(state["ir"], "stp_big")["rule"]["steps"][0]["keep_rows"]["right"] \
        == {"lit": 250}
    edit = state["patches"][-1]
    assert (edit["op"], edit["source"], edit["element_id"], edit["turn"]) == (
        "replace_element", "teacher_turn", "stp_big", 2)
    assert any(g["leaf"] == "value" and g["by"] == "turn" and g["turn"] == 2
               for g in edit["grounding"])
    card = _card(v, "stp_big")
    assert card["corrections"] == 1 and card["state"] == "testing"
    assert [r["row"] for r in card["test"]["table"]["rows"] if r["outcome"] == "kept"] == [4]
    loop = state["loop"]
    assert loop["turn_index"][-1]["skill_ids"] == ["stp_big"]
    assert _card(v, "stp_clean")["state"] == "locked"  # untouched by C's correction


def test_an_unsaid_value_is_reverted_and_asked(lesson, llm):
    store, sid = lesson
    _to_c(store, sid)
    llm({"submit_rule": [_rule_answer([{"keep_rows": _cmp("gt", "Thành tiền", 777)}])]})
    v = skill_loop.correct(store.get(sid), "stp_big", "Sửa lại ngưỡng giúp em",
                           tenant_id=TENANT, actor="u1", llm=_gw())
    rule = ir_edit.element(store.get(sid)["process_ir"]["ir"], "stp_big")["rule"]
    assert rule["steps"][0]["keep_rows"]["right"] == {"lit": 100}  # 777 never said
    question = _card(v, "stp_big")["question"]
    assert question["reason"] == "ir_field_ungrounded" and "777" in question["text"]


def test_upstream_change_reopens_the_locked_downstream_skill(lesson, llm):
    store, sid = lesson
    _to_c(store, sid)
    _lock(store, sid, "stp_big")
    s = store.get(sid)
    skill_loop.unlock(s, "stp_clean", expect_version=int(s["draft_version"]), actor="u1",
                      tenant_id=TENANT)
    llm({"submit_rule": [_rule_answer([{"drop_rows": {"or": [
        _cmp("eq", "Trạng thái", "Đã hủy"), _cmp("eq", "Mã đơn", "D4")]}}])]})
    v = skill_loop.correct(store.get(sid), "stp_clean", "Bỏ cả đơn D4", tenant_id=TENANT,
                           actor="u1", llm=_gw())
    big = _card(v, "stp_big")
    assert big["state"] == "proposed" and big["stale_reason"] == "upstream_changed"
    invalidate = store.get(sid)["process_ir"]["patches"][-1]
    assert (invalidate["op"], invalidate["source"], invalidate["element_id"]) == (
        "invalidate", "upstream_change", "stp_big")
    assert _card(v, "src_sales")["state"] == "locked"  # upstream of the change: untouched


def test_a_correction_aimed_at_a_locked_skill_asks_to_unlock_without_a_model_call(lesson, llm):
    store, sid = lesson
    _to_c(store, sid)
    double = llm({"submit_rule": [_rule_answer([{"drop_rows": {"or": [
        _cmp("eq", "Trạng thái", "Đã hủy"), _cmp("eq", "Mã đơn", "D3")]}}])]})
    v = skill_loop.correct(store.get(sid), "stp_clean", "Bỏ cả đơn D3", tenant_id=TENANT,
                           actor="u1", llm=_gw())
    assert double.calls == [] and v["pending_unlock"] == {"element_id": "stp_clean", "turn": 1}
    assert _card(v, "stp_clean")["state"] == "locked"
    assert skill_loop.follow_up(v, "stp_clean").startswith("Bước B «Bỏ đơn huỷ» đã khoá")
    s = store.get(sid)
    v = skill_loop.confirm_unlock(s, tenant_id=TENANT, expect_version=int(s["draft_version"]),
                                  actor="u1", llm=_gw())
    assert [c["tool"] for c in double.calls] == ["submit_rule"]
    ops = [(p["op"], p["element_id"]) for p in store.get(sid)["process_ir"]["patches"][-2:]]
    assert ops == [("unlock", "stp_clean"), ("replace_element", "stp_clean")]
    assert v["pending_unlock"] is None and _card(v, "stp_clean")["state"] == "testing"


def test_v3_has_no_correction_cap_and_offers_a_split_after_three_misses(lesson, llm):
    store, sid = lesson
    _to_c(store, sid)
    double = llm({"submit_rule": [_rule_answer([{"keep_rows": _cmp("gt", "Thành tiền", 10000)}])]})
    for _ in range(4):  # v2 would record a gap at the 4th answer (clarify.MAX_ANSWERS)
        v = skill_loop.correct(store.get(sid), "stp_big", "Chỉ giữ đơn lớn hơn 10.000",
                               tenant_id=TENANT, actor="u1", llm=_gw())
    assert len(double.calls) == 4 and _card(v, "stp_big")["corrections"] == 4
    assert _card(v, "stp_big")["test"]["result"] == "fail"
    assert skill_loop.follow_up(v, "stp_big").startswith("Em đã sửa «Đơn lớn» 4 lần")
    assert clarify.MAX_ANSWERS == 3  # the v2 cap is unchanged


def test_remove_and_add_never_reuse_a_letter(lesson, llm):
    store, sid = lesson
    s = store.get(sid)
    with pytest.raises(skill_loop.SkillLoopError) as err:  # D reads C
        skill_loop.remove(s, "stp_big", expect_version=int(s["draft_version"]), actor="u1",
                          tenant_id=TENANT)
    assert err.value.code == "SKILL_IN_USE"
    skill_loop.remove(s, "out_result", expect_version=int(s["draft_version"]), actor="u1",
                      tenant_id=TENANT)  # the last output: its upstream stays for a new one
    llm({"submit_step": [{"items": [{"id": "stp_added_2", "kind": "clean", "name": "Bỏ đơn D2",
                                     "inputs": ["src_sales"],
                                     "evidence": [{"turn": 1, "quote": "Thêm bước bỏ đơn D2"}]}]}]})
    v = skill_loop.add(store.get(sid), "Thêm bước bỏ đơn D2", tenant_id=TENANT, actor="u1",
                       llm=_gw())
    letters = {c["element_id"]: c["letter"] for c in v["skills"]}
    assert letters == {"src_sales": "A", "stp_clean": "B", "stp_big": "C", "stp_added_2": "E"}
    assert store.get(sid)["process_ir"]["loop"]["letter_high_water"] == "E"


def _ir_with_dead_end() -> dict[str, Any]:
    """``_ir`` + a second, dead-end branch: B → stp_extra → out_extra (B also feeds C)."""
    ir = _ir()
    ir["steps"].append({"id": "stp_extra", "kind": "clean", "inputs": ["stp_clean"],
                        "name": "Đơn dương", "evidence": _ev("Chỉ giữ đơn có Thành tiền"),
                        "rule": {"steps": [{"keep_rows": _cmp("gt", "Thành tiền", 100)}]}})
    ir["outputs"].append({"id": "out_extra", "name": "Phụ", "format": "xlsx",
                          "input": "stp_extra", "evidence": _ev("Xuất file Excel")})
    return ir


def test_remove_takes_the_dead_end_chain_but_keeps_a_shared_producer(llm):
    llm({})
    store, sid = _start(_ir_with_dead_end())
    s = store.get(sid)
    v = skill_loop.remove(s, "out_extra", expect_version=int(s["draft_version"]), actor="u1",
                          tenant_id=TENANT)
    assert [c["element_id"] for c in v["skills"]] == [
        "src_sales", "stp_clean", "stp_big", "out_result"]  # stp_clean also feeds C: kept
    state = store.get(sid)["process_ir"]
    assert [(p["op"], p["element_id"]) for p in state["patches"][-2:]] == [
        ("remove_element", "out_extra"), ("remove_element", "stp_extra")]
    assert "stp_extra" not in state["loop"]["skills"]


def test_remove_refuses_when_its_dead_end_chain_holds_a_locked_skill(llm):
    llm({})
    store, sid = _start(_ir_with_dead_end())
    for eid in ("src_sales", "stp_clean", "stp_extra"):
        _lock(store, sid, eid)
    s = store.get(sid)
    with pytest.raises(skill_loop.SkillLoopError) as err:
        skill_loop.remove(s, "out_extra", expect_version=int(s["draft_version"]), actor="u1",
                          tenant_id=TENANT)
    assert err.value.code == "SKILL_LOCKED" and err.value.element_id == "stp_extra"
    assert "mở khoá" in err.value.message_vi
    assert int(store.get(sid)["draft_version"]) == int(s["draft_version"])  # nothing written


def test_a_confirmed_wiring_unlocks_rewires_and_reopens_downstream_in_one_save(llm):
    from services.runtime.ai.process_ir import wiring

    llm({})
    ir = _ir()
    ir["steps"][1]["inputs"] = ["src_sales"]          # C reads the source directly
    ir["steps"][1]["rule"] = {"steps": [{"keep_rows": _cmp("ge", "Thành tiền", 100)}]}
    ir["outputs"].append({**ir["outputs"][0], "id": "out_clean", "input": "stp_clean"})  # B is read
    store, sid = _start(ir)
    for eid in ("src_sales", "stp_clean", "stp_big", "out_result", "out_clean"):
        _lock(store, sid, eid)
    plan = wiring.propose_plan(store.get(sid), "B rồi C", tenant_id=TENANT)
    assert plan.locked == ("stp_big",) and not plan.auto_apply
    s = store.get(sid)
    loop = lesson_state.set_wiring_pending(lesson_state.load(s), plan.state())
    lesson_state.save(s, loop, tenant_id=TENANT, actor="u1",
                      expect_version=int(s["draft_version"]))
    s = store.get(sid)
    digest = plan.proposal["proposal_digest"]
    edits, _ = wiring.confirm_pending(
        s["process_ir"]["ir"], lesson_state.load(s), digest, actor="u1",
        next_seq=ir_edit.next_seq(s["process_ir"]["patches"]))
    v = skill_loop.apply_edits(s, edits, tenant_id=TENANT, expect_version=int(s["draft_version"]),
                               actor="u1", action="lesson_wiring", authorized=True,
                               loop_update=lambda lp: lesson_state.mark_wiring_confirmed(lp,
                                                                                          digest))
    state = store.get(sid)["process_ir"]
    assert [p["op"] for p in state["patches"][-3:]] == ["unlock", "set_inputs", "invalidate"]
    assert ir_edit.element(state["ir"], "stp_big")["inputs"] == ["stp_clean"]
    assert _card(v, "stp_big")["stale_reason"] == "wiring_changed"
    assert _card(v, "out_result")["stale_reason"] == "upstream_changed"   # its frame moved
    assert state["loop"]["wiring"]["confirmed_digest"] == digest
    assert v["phase"] == "skills" and v["cursor"] == "stp_big"


# ── skill tests: the hidden row may never change a verdict (e6 Q2) ───────────────────

def test_a_whole_row_dedupe_is_explained_with_the_visible_header_only():
    """e6 Q2 root (R1/R1b): "whole row" = the stream's known header, so the hidden explain
    row never changes what a duplicate is — the keyless dedupe is ``pass`` with reasons."""
    ir = _ir()
    ir["steps"][1]["rule"] = {"steps": [{"dedupe": {"keys": [], "keep": "first"}}]}
    samples = [{"file": "ban_hang.xlsx", "columns": COLS,
                "rows": [*ROWS, ["D4", "Hoàn tất", 300]]}]
    run = skill_test.run_tests(ir, samples, CLOCK)["stp_big"]
    assert (run.rows_before, run.rows_after) == (4, 3)  # the executor's real dedupe
    assert isinstance(run.plain, pd.DataFrame) and len(run.plain) == 3
    assert run.result == "pass"
    dropped = [r for r in run.table.rows if r["outcome"] == "dropped"]
    assert len(dropped) == 1 and dropped[0]["reasons"]


def test_a_whole_row_dedupe_skill_is_tested_and_locked_deterministically(llm):
    llm({})
    ir = _ir()
    ir["steps"][1]["rule"] = {"steps": [{"dedupe": {"keys": [], "keep": "first"}}]}
    store, sid = _start(ir)
    dup = [*ROWS, ["D4", "Hoàn tất", 300]]  # the sample the teacher uploaded has a repeat
    store.update(sid, sample_columns={"intake:ban_hang": {
        **SAMPLE_COLUMNS["intake:ban_hang"], "row_sample": [dict(zip(COLS, r)) for r in dup]}})
    first = _card(skill_loop.test(store.get(sid), "stp_big", tenant_id=TENANT), "stp_big")
    again = _card(skill_loop.test(store.get(sid), "stp_big", tenant_id=TENANT), "stp_big")
    assert first["test"]["result"] == "pass"
    assert first["test"]["test_digest"] == again["test"]["test_digest"]  # stable digest
    for eid in ("src_sales", "stp_clean"):
        _lock(store, sid, eid)
    v = _lock(store, sid, "stp_big")
    assert _card(v, "stp_big")["state"] == "locked"


def test_a_hidden_row_that_changes_the_executor_result_is_never_explained(monkeypatch):
    real = skill_test._run_contract_trial

    def leaky(spec, inputs, **kw):  # an op that reads the hidden column (any op, any day)
        out = real(spec, inputs, **kw)
        if any(skill_test.explain.ROW in f.columns for f in inputs.values()):
            out["outputs"] = {k: v.iloc[:-1] for k, v in out["outputs"].items()}
        return out

    monkeypatch.setattr(skill_test, "_run_contract_trial", leaky)
    # reasons that agree with the leaky run: only the transparency gate can catch it
    monkeypatch.setattr(skill_test.explain, "explain_step", lambda *a, **k: skill_test.explain
                        .Explained(["Mã đơn"], [{"row": 2, "outcome": "kept", "cells": ["D2"],
                                                 "reasons": [{"code": "x", "text": "x",
                                                              "values": {}}]}], False))
    run = skill_test.run_tests(_ir(), SAMPLES, CLOCK)["stp_clean"]
    assert run.result == "explain_mismatch" and run.rows_after == 3   # verdict: plain frames
    assert [r["reasons"] for r in run.table.rows] == [[], [], []]


def test_test_digest_moves_with_the_input_frame_and_not_with_review():
    ir = _ir()
    base = skill_test.run_tests(ir, [{"file": "ban_hang.xlsx", "columns": COLS, "rows": ROWS}],
                                CLOCK)
    ir2 = copy.deepcopy(ir)
    ir2["steps"][1]["review"] = {"state": "proposed", "stale_reason": "unlocked"}
    same = skill_test.run_tests(ir2, [{"file": "ban_hang.xlsx", "columns": COLS, "rows": ROWS}],
                                CLOCK)
    moved = skill_test.run_tests(ir, [{"file": "ban_hang.xlsx", "columns": COLS,
                                       "rows": ROWS[:3]}], CLOCK)
    assert base["stp_big"].test_digest == same["stp_big"].test_digest
    assert base["stp_big"].test_digest != moved["stp_big"].test_digest



# ── notification + output tests show what the run would do (AD-ORCH-2/3) ──────────────

def test_a_notification_test_lists_channel_and_recipients_after_policy():
    """OQ-S7-1: nothing is sent; the table is ``Kênh | Người nhận`` — the person teaching
    (the run owner) first, then the addresses the compiled notify really sends to."""
    ir = _ir()
    ir["notifications"] = [{"id": "ntf_chat", "channel": "fptchat", "after": "out_result",
                            "recipients": ["Chị Lan <lan.ke.toan@congty.vn>"],
                            "evidence": _ev("Xuất file Excel Kết quả")}]
    run = skill_test.run_tests(ir, SAMPLES, CLOCK)["ntf_chat"]
    view = run.view()
    assert view["result"] == "pass" and view["table"]["columns"] == ["Kênh", "Người nhận"]
    assert [r["cells"] for r in view["table"]["rows"]] == [
        ["FPT Chat", "(người dạy)"], ["FPT Chat", "lan.ke.toan@congty.vn"]]
    assert all(r["reasons"] for r in view["table"]["rows"])
    assert view["rows_after"] == 2


def test_an_output_test_shows_the_columns_in_the_persons_words():
    """The Output test is the report's own projection: a label it names is the column the
    report writes (here an exact name), in its order."""
    ir = _ir()
    ir["outputs"][0]["columns"] = ["Thành tiền", "Mã đơn"]
    run = skill_test.run_tests(ir, SAMPLES, CLOCK)["out_result"]
    assert run.view()["table"]["columns"] == ["Thành tiền", "Mã đơn"]
    assert [r["cells"] for r in run.view()["table"]["rows"]] == [[200, "D2"], [300, "D4"]]


# ── G4 (rf1): a step after a 3-way outer join never 500s ────────────────────────────

def _three_way_ir() -> dict[str, Any]:
    src = [("src_a", "a.csv"), ("src_b", "b.csv"), ("src_c", "c.csv")]
    return {
        "ir_version": "2.0",
        "sources": [{"id": i, "acquire": "upload", "sample_file": f, "name": f,
                     "evidence": _ev(f"tải file {f}")} for i, f in src],
        "steps": [
            {"id": "stp_join", "kind": "join", "inputs": [i for i, _ in src], "name": "Ghép",
             "evidence": _ev("Ghép 3 bảng theo Mã"),
             "join": {"left_on": ["Mã"], "right_on": ["Mã"], "how": "outer"}},
            {"id": "stp_end", "kind": "clean", "inputs": ["stp_join"], "name": "Tồn cuối",
             "evidence": _ev("bỏ dòng Mã là Z"),
             "rule": {"steps": [{"drop_rows": _cmp("eq", "Mã", "Z")}]}}],
        "outputs": [], "notifications": [], "approvals": [], "params": [], "questions": []}


def test_a_step_after_a_three_way_outer_join_is_tested_not_crashed():
    """k9 G4: the third input's ``__row`` survived the 3-way merge with NA on the rows only
    the first two had ⇒ ``astype(int)`` raised ⇒ HTTP 500. The fan-in output is a created
    table (renumbered 1…n) and any unexpected frame is a typed ``explain_mismatch``."""
    samples = [{"file": "a.csv", "columns": ["Mã", "Đầu"], "rows": [["A", 1], ["B", 2]]},
               {"file": "b.csv", "columns": ["Mã", "Nhập"], "rows": [["A", 5], ["C", 6]]},
               {"file": "c.csv", "columns": ["Mã", "Xuất"], "rows": [["A", 3]]}]
    runs = skill_test.run_tests(_three_way_ir(), samples, CLOCK)
    end = runs["stp_end"]
    assert end.result == "no_effect", end.result  # explained, nothing dropped (no Z)
    assert end.rows_before == 3 and sorted(r["row"] for r in end.table.rows) == [1, 2, 3]


# ── rf2 (k9b K1, K2) ─────────────────────────────────────────────────────────────────

def test_a_merge_folded_into_its_map_is_tested_as_the_map_never_pending():
    """k9b K1: "Gộp 3 file" over a per-item source compiles INTO the map's concat fan-in (no
    node of its own); its test answered ``pending`` with no question forever. Red when the
    skill test looks only for the step's own node."""
    ir = {"ir_version": "2.0",
          "sources": [{"id": "src_wms", "name": "Tồn kho", "acquire": "device_recording",
                       "sample_file": "ban_hang.xlsx", "evidence": _ev("tải file"),
                       "map_over": {"over_param": "kho", "values": ["Bắc", "Trung", "Nam"]}}],
          "steps": [{"id": "stp_union", "name": "Gộp 3 file", "kind": "merge_concat",
                     "inputs": ["src_wms"], "evidence": _ev("Gộp 3 file")}],
          "outputs": [{"id": "out_result", "name": "Kết quả", "format": "xlsx",
                       "input": "stp_union", "evidence": _ev("Xuất file")}],
          "notifications": [], "approvals": [], "params": [], "questions": []}
    runs = skill_test.run_tests(ir, SAMPLES, CLOCK)
    assert runs["stp_union"].result == "pass"
    assert (runs["stp_union"].rows_before, runs["stp_union"].rows_after) == (4, 4)
    assert runs["stp_union"].test_digest != runs["src_wms"].test_digest  # its own element
    assert runs["out_result"].result == "pass"


def test_number_texts_keep_their_zeros_and_are_cast_only_where_a_rule_compares_them():
    """k9b K2 (AD-ORCH-5): lesson samples are text. ``Doanh thu < Chỉ tiêu`` on two number
    texts must compare numbers ("900" < "1000"), not letters; the key keeps "0000123". Red
    when a number text is not cast before an ordered comparison."""
    cols = ["Mã", "Doanh thu", "Chỉ tiêu"]
    rows = [["0000123", "900", "1000"], ["0000124", "1500", "1000"], ["0000125", "80", "50"]]
    ir = {"ir_version": "2.0",
          "sources": [{"id": "src", "name": "Doanh thu", "acquire": "upload",
                       "sample_file": "dt.csv", "evidence": _ev("tải file")}],
          "steps": [{"id": "stp_low", "name": "Dưới chỉ tiêu", "kind": "clean", "inputs": ["src"],
                     "evidence": _ev("lọc"), "rule": {"steps": [{"keep_rows": {
                         "cmp": "lt", "left": {"col": "Doanh thu"},
                         "right": {"col": "Chỉ tiêu"}}}]}}],
          "outputs": [{"id": "out", "name": "Kết quả", "format": "xlsx", "input": "stp_low",
                       "evidence": _ev("xuất")}],
          "notifications": [], "approvals": [], "params": [], "questions": []}
    runs = skill_test.run_tests(ir, [{"file": "dt.csv", "columns": cols, "rows": rows}], CLOCK)
    assert runs["src"].plain["Mã"].tolist() == ["0000123", "0000124", "0000125"]
    low = runs["stp_low"]
    assert low.result == "pass" and low.plain["Mã"].tolist() == ["0000123"]
