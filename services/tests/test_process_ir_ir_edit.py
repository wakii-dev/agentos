"""teach-compose-v2 T-19 — typed IR edits with provenance (R-21, R-31, D-25, D-35).

Pure: ``ir_edit.make`` / ``apply`` / ``commit`` on hand-built IRs. Pins the lock rule (a model-
sourced edit can never change a locked skill; unlock needs a person), the stale-digest guard,
the stable letter, the step re-ordering after a wiring change, the lock digest written in the
same state, and that every edit validates against ``TeachSkillLoopIrEdit``.
"""
from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from services.runtime.ai.process_ir import ir_edit, lesson_state, wiring
from services.runtime.ai.process_ir.assemble import upgrade_ir
from services.runtime.ai.process_ir.clarify import assert_only_target_changed
from services.runtime.ai.process_ir.enums import IrEditOp, IrEditSource
from services.runtime.ai.process_ir.exam import ir_digest
from services.runtime.ai.process_ir.validate import SCHEMA_DIR

AT = "2026-10-23T09:00:00Z"
DIGEST = "a" * 64


def _ev(quote: str) -> list[dict[str, Any]]:
    return [{"turn": 0, "quote": quote}]


def _ir() -> dict[str, Any]:
    return upgrade_ir({
        "ir_version": "2.0",
        "sources": [{"id": "src_a", "acquire": "upload", "name": "A", "evidence": _ev("tải A")},
                    {"id": "src_b", "acquire": "upload", "name": "B", "evidence": _ev("tải B")}],
        "steps": [
            {"id": "stp_x", "kind": "clean", "inputs": ["src_a"], "name": "X",
             "evidence": _ev("lọc"), "rule": {"steps": [{"keep_rows": {
                 "cmp": "gt", "left": {"col": "Tiền"}, "right": {"lit": 100}}}]}},
            {"id": "stp_y", "kind": "clean", "inputs": ["src_b"], "name": "Y",
             "evidence": _ev("lọc B")}],
        "outputs": [{"id": "out_r", "name": "R", "format": "xlsx", "input": "stp_x",
                     "evidence": _ev("xuất")}],
        "notifications": [], "approvals": [], "params": [], "questions": []})


def _locked(ir: dict[str, Any], eid: str) -> dict[str, Any]:
    edit = ir_edit.review_edit(ir, eid, IrEditOp.LOCK,
                               ir_edit.locked_review(DIGEST, "u1", AT), seq=1,
                               source=IrEditSource.TEACHER_TURN, actor="u1", at=AT)
    return ir_edit.apply(ir, edit, authorized=True)


def _replace_rule(ir: dict[str, Any], eid: str, lit: Any, *, source: str, seq: int = 2
                  ) -> dict[str, Any]:
    after = copy.deepcopy(ir)
    sec, i = ir_edit.position(after, eid)
    after[sec][i]["rule"]["steps"][0]["keep_rows"]["right"] = {"lit": lit}
    return ir_edit.make(IrEditOp.REPLACE_ELEMENT, eid, ir, after, seq=seq, source=source,
                        actor="u1", at=AT, turn=1)


def _edit_validator() -> Draft202012Validator:
    docs = {n: json.loads((SCHEMA_DIR / n).read_text(encoding="utf-8")) for n in (
        "teach-skill-loop.schema.json", "process-ir.schema.json", "rule-ir.schema.json",
        "recording-param-schema.schema.json")}
    loop = docs["teach-skill-loop.schema.json"]
    registry = Registry().with_resources(
        (d["$id"], Resource.from_contents(d)) for d in docs.values())
    return Draft202012Validator({"$schema": loop["$schema"], "$id": loop["$id"],
                                 "$ref": "#/$defs/TeachSkillLoopIrEdit", "$defs": loop["$defs"]},
                                registry=registry)


def test_a_replace_edit_applies_and_validates_against_the_contract():
    ir = _ir()
    edit = _replace_rule(ir, "stp_x", 250, source="teacher_turn")
    _edit_validator().validate(edit)
    out = ir_edit.apply(ir, edit)
    assert ir_edit.element(out, "stp_x")["rule"]["steps"][0]["keep_rows"]["right"] == {"lit": 250}
    assert ir_digest(out) == edit["after_digest"] != edit["before_digest"]


def test_a_stale_edit_is_refused():
    ir = _ir()
    edit = _replace_rule(ir, "stp_x", 250, source="teacher_turn")
    moved = ir_edit.apply(ir, _replace_rule(ir, "stp_x", 300, source="teacher_turn"))
    with pytest.raises(ir_edit.IrEditStale):
        ir_edit.apply(moved, edit)


@pytest.mark.parametrize("source", ["teacher_turn", "tim_proposal", "wiring_llm_confirmed",
                                    "wiring_grammar", "upstream_change"])
def test_no_source_may_change_a_locked_skill(source):
    ir = _locked(_ir(), "stp_x")
    with pytest.raises(lesson_state.LockedElementTouched) as err:
        ir_edit.apply(ir, _replace_rule(ir, "stp_x", 999, source=source))
    assert err.value.element_ids == ("stp_x",)


def test_an_unlock_needs_a_person_and_touches_review_only():
    ir = _locked(_ir(), "stp_x")
    unlock = ir_edit.review_edit(ir, "stp_x", IrEditOp.UNLOCK, ir_edit.open_review("unlocked"),
                                 seq=2, source=IrEditSource.TEACHER_TURN, actor="u1", at=AT)
    _edit_validator().validate(unlock)
    with pytest.raises(lesson_state.LockedElementTouched):  # e.g. derived from model output
        ir_edit.apply(ir, unlock)
    out = ir_edit.apply(ir, unlock, authorized=True)
    assert ir_edit.element(out, "stp_x")["review"] == {"state": "proposed",
                                                      "stale_reason": "unlocked"}
    sneaky = copy.deepcopy(unlock)
    sneaky["patch"].append({"op": "replace", "path": "/steps/0/name", "value": "Z"})
    with pytest.raises(ir_edit.IrEditInvalid):
        ir_edit.apply(ir, sneaky, authorized=True)


def test_an_invalidate_is_a_platform_edit():
    ir = _locked(_ir(), "stp_x")
    edit = ir_edit.review_edit(ir, "stp_x", IrEditOp.INVALIDATE,
                               ir_edit.open_review("upstream_changed"), seq=2,
                               source=IrEditSource.UPSTREAM_CHANGE, actor="system", at=AT)
    assert ir_edit.element(ir_edit.apply(ir, edit), "stp_x")["review"]["stale_reason"] \
        == "upstream_changed"
    edit["source"] = "teacher_turn"
    with pytest.raises(ir_edit.IrEditInvalid):
        ir_edit.apply(ir, edit)


def test_the_letter_of_a_skill_is_stable():
    ir = _ir()
    after = copy.deepcopy(ir)
    after["steps"][0]["letter"] = "Z"
    edit = ir_edit.make(IrEditOp.REPLACE_ELEMENT, "stp_x", ir, after, seq=1,
                        source="teacher_turn", actor="u1", at=AT)
    with pytest.raises(ir_edit.IrEditInvalid):
        ir_edit.apply(ir, edit)


def test_a_new_letter_never_reuses_a_removed_one():
    ir = _ir()
    assert [e["letter"] for e in ir["sources"] + ir["steps"] + ir["outputs"]] == [
        "A", "B", "C", "D", "E"]
    gone = copy.deepcopy(ir)
    gone["outputs"] = []
    loop = lesson_state.initial_loop(ir, draft_version=0)
    assert ir_edit.next_letter(gone, loop) == "F"           # E stays retired
    assert ir_edit.next_letter(gone, {"letter_high_water": None}) == "E"


def test_removing_a_referenced_skill_is_refused():
    ir = _ir()
    after = copy.deepcopy(ir)
    after["steps"] = [s for s in after["steps"] if s["id"] != "stp_x"]
    edit = ir_edit.make(IrEditOp.REMOVE_ELEMENT, "stp_x", ir, after, seq=1,
                        source="teacher_turn", actor="u1", at=AT)
    with pytest.raises(ir_edit.IrEditInvalid, match="dangling"):
        ir_edit.apply(ir, edit)


def test_commit_writes_the_lock_digest_in_the_same_state():
    ir = _ir()
    state = {"ir": ir, "patches": [], "turns": ["tải A"],
             "loop": lesson_state.initial_loop(ir, draft_version=0)}
    edit = ir_edit.review_edit(ir, "stp_x", IrEditOp.LOCK,
                               ir_edit.locked_review(DIGEST, "u1", AT), seq=1,
                               source="teacher_turn", actor="u1", at=AT)
    out = ir_edit.commit(state, [edit], authorized=True)
    el = ir_edit.element(out["ir"], "stp_x")
    assert out["loop"]["skills"]["stp_x"]["element_digest"] == lesson_state.element_digest(el)
    assert out["patches"] == [edit] and state["patches"] == []
    lesson_state.load({"process_ir": out})  # contract + lock digests hold


def test_a_wiring_confirmation_on_a_locked_skill_unlocks_then_rewires_in_order():
    ir = upgrade_ir({
        "ir_version": "2.0",
        "sources": [{"id": "src_a", "acquire": "upload", "name": "A", "evidence": _ev("tải A")}],
        "steps": [{"id": "stp_y", "kind": "clean", "inputs": ["src_a"], "name": "Y",
                   "evidence": _ev("lọc Y")},
                  {"id": "stp_x", "kind": "clean", "inputs": ["src_a"], "name": "X",
                   "evidence": _ev("lọc X")}],
        "outputs": [{"id": "out_r", "name": "R", "format": "xlsx", "input": "stp_y",
                     "evidence": _ev("xuất")}],
        "notifications": [], "approvals": [], "params": [], "questions": []})
    ir = _locked(ir, "stp_y")
    loop = lesson_state.initial_loop(ir, draft_version=0)
    plan = wiring.plan(ir, {"stp_y": ["stp_x"]}, source=wiring.WiringSource.LLM)
    edits, _ = wiring.confirm_edits(ir, plan.state(), plan.proposal["proposal_digest"],
                                    actor="u1", next_seq=1, at=AT)
    assert [e["op"] for e in edits] == ["unlock", "set_inputs"]
    with pytest.raises(lesson_state.LockedElementTouched):  # no person behind the batch
        ir_edit.commit({"ir": ir, "patches": [], "loop": loop}, edits)
    out = ir_edit.commit({"ir": ir, "patches": [], "loop": loop}, edits, authorized=True)
    assert [s["id"] for s in out["ir"]["steps"]] == ["stp_x", "stp_y"]  # read-before order
    assert ir_edit.element(out["ir"], "stp_y")["inputs"] == ["stp_x"]
    assert ir_edit.element(out["ir"], "stp_y")["review"]["stale_reason"] == "wiring_changed"
    lesson_state.load({"process_ir": out})


def test_only_target_invariant_keeps_locked_skills_byte_identical():
    ir = _locked(_ir(), "stp_x")
    after = copy.deepcopy(ir)
    after["steps"][0]["name"] = "đổi"
    assert_only_target_changed(ir, after, {"stp_x"})       # v2 invariant: target may change
    with pytest.raises(AssertionError, match="locked"):
        assert_only_target_changed(ir, after, {"stp_x"}, keep_locked=True)


def test_ir_edit_imports_no_llm_gateway():
    tree = ast.parse(Path(ir_edit.__file__).read_text(encoding="utf-8"))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
             for a in n.names} | {n.module or "" for n in ast.walk(tree)
                                  if isinstance(n, ast.ImportFrom)}
    assert not {"LLMService", "llm_service", "complete_with_tool", "teams_chat_store"} & names


def test_a_dead_end_question_is_closed_once_a_wiring_edit_reads_that_step():
    """rf2 K3: ``unused_step_output`` sits on a step nothing reads; a confirmed wiring that
    makes something read it closes the question in the same commit (else the step would stay
    pending forever — the k9b K1 failure class). Red when ``commit`` keeps it."""
    ir = _ir()
    ir["questions"] = [{"id": "q_stp_y_unused_step_output", "element_id": "stp_y",
                        "reason": "schema_invalid", "text": "?"}]
    after = copy.deepcopy(ir)
    after["outputs"][0]["input"] = "stp_y"
    edit = ir_edit.make(IrEditOp.SET_INPUTS, "out_r", ir, after, seq=1,
                        source=IrEditSource.WIRING_GRAMMAR, actor="u1", at=AT)
    state = ir_edit.commit({"ir": ir, "patches": []}, [edit], authorized=True)
    assert state["ir"]["outputs"][0]["input"] == "stp_y"
    assert state["ir"]["questions"] == []
