"""Teaching-loop contract (spec teach-compose-v2 T-16 — D-22…D-29, R-17…R-23, R-27; T-29 —
D-32…D-37, R-28…R-34: lesson state, resume, pending route/unlock, per-leaf grounding).

``contracts/schemas/teach-skill-loop.schema.json`` is the boundary between the server-side
skill loop (T-18…T-22) and its two readers: the Portal (T-23, generated TS) and the
simulated student (T-24). These tests pin:

* the root type is the LoopView and every object is closed (only the explicit value maps
  ``RowReason.values`` / ``RowKey`` take arbitrary keys, and only cell values);
* the LoopView exposes NO Process IR (D-27/D-31: the student must not read the IR; R-27);
* the worked LoopView, IrEdit (D-25) and ExamResult (R-23) examples validate, and
  out-of-contract values are rejected;
* every contract enum equals its Python twin in ``process_ir.enums`` (one vocabulary for
  code, metrics and clients — a drift goes red here);
* the generated Python client accepts the same documents (contract ↔ consumer).

Pure validation with the real ``jsonschema`` library — no DB, no model.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Iterator

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from services.runtime.ai.process_ir import enums

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = ROOT / "contracts" / "schemas"
GENERATED = ROOT / "contracts" / "generated"
LOOP_FILE = "teach-skill-loop.schema.json"
DIGEST = "0123456789abcdef" * 4
#: Defs whose ``additionalProperties`` is deliberately a value schema (maps, not records).
VALUE_MAPS = {"#/$defs/TeachSkillLoopRowKey", "#/$defs/TeachSkillLoopRowReason/properties/values",
              "#/$defs/TeachSkillLoopLessonSkillMap",
              "#/$defs/TeachSkillLoopWiringPending/properties/assign",
              "#/$defs/TeachSkillLoopWiringPending/properties/approvals"}
AT = "2026-10-23T08:00:00Z"


def _load(name: str) -> dict[str, Any]:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def loop_schema() -> dict[str, Any]:
    return _load(LOOP_FILE)


@pytest.fixture(scope="module")
def registry() -> Registry:
    docs = [_load(n) for n in (LOOP_FILE, "process-ir.schema.json", "rule-ir.schema.json",
                               "recording-param-schema.schema.json")]
    return Registry().with_resources((d["$id"], Resource.from_contents(d)) for d in docs)


def _validator(loop_schema, registry, def_name: str | None = None) -> Draft202012Validator:
    Draft202012Validator.check_schema(loop_schema)
    schema = loop_schema if def_name is None else {
        "$schema": loop_schema["$schema"], "$id": loop_schema["$id"],
        "$ref": f"#/$defs/{def_name}", "$defs": loop_schema["$defs"]}
    return Draft202012Validator(schema, registry=registry)


@pytest.fixture(scope="module")
def view_validator(loop_schema, registry):
    return _validator(loop_schema, registry)


@pytest.fixture(scope="module")
def edit_validator(loop_schema, registry):
    return _validator(loop_schema, registry, "TeachSkillLoopIrEdit")


@pytest.fixture(scope="module")
def state_validator(loop_schema, registry):
    return _validator(loop_schema, registry, "TeachSkillLoopLessonState")


def _errors(validator: Draft202012Validator, doc: Any) -> list[str]:
    return [e.message for e in validator.iter_errors(doc)]


def _walk(node: Any, path: str = "#") -> Iterator[tuple[str, Any]]:
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, f"{path}/{key}")
    elif isinstance(node, list):
        for idx, value in enumerate(node):
            yield from _walk(value, f"{path}/{idx}")


def _loop_view() -> dict[str, Any]:
    """A LoopView touching every optional member (D-29 shape)."""
    return {
        "phase": "skills",
        "cursor": "stp_loc_loi",
        "ir_digest": DIGEST,
        "draft_version": 3,
        "skills": [
            {"element_id": "src_don", "letter": "A", "name": "Đọc file đơn hàng",
             "kind": "source", "state": "locked", "corrections": 0, "element_digest": DIGEST,
             "open_questions": [],
             "explanation": {"inputs": [], "rule_text": "Đọc file don.xlsx (5 dòng).",
                             "output": ["Mã đơn", "Trạng thái", "Chênh lệch"]}},
            {"element_id": "stp_loc_loi", "letter": "B", "name": "Lọc đơn lỗi",
             "kind": "clean", "state": "testing", "corrections": 1, "element_digest": DIGEST,
             "open_questions": [],
             "explanation": {"inputs": [{"letter": "A", "name": "Đọc file đơn hàng",
                                         "columns": ["Chênh lệch"]}],
                             "rule_text": "Giữ dòng có Chênh lệch > 1.000.",
                             "output": ["Mã đơn", "Trạng thái", "Chênh lệch"]},
             "test": {"result": "pass", "test_digest": DIGEST, "rows_before": 2,
                      "rows_after": 1, "truncated": False,
                      "table": {"columns": ["Mã đơn", "Chênh lệch"], "rows": [
                          {"row": 1, "outcome": "kept", "cells": ["D1", 1500],
                           "reasons": [{"code": "cmp_true", "text": "Chênh lệch = 1.500 > 1.000",
                                        "values": {"left": 1500, "right": 1000}}]},
                          {"row": 2, "outcome": "dropped", "cells": ["D2", None],
                           "reasons": [{"code": "cmp_false", "text": "Chênh lệch trống",
                                        "values": {"left": None, "members": [2, 3]}}]}]}}},
            {"element_id": "stp_doi_soat", "letter": "C", "name": "Đối soát", "kind": "reconcile",
             "state": "proposed", "stale_reason": "upstream_changed", "corrections": 7,
             "element_digest": DIGEST,
             "open_questions": [{"id": "q_x", "element_id": "stp_doi_soat",
                                 "reason": "rule_needs_values", "text": "Dung sai bao nhiêu?"}],
             "explanation": {"inputs": [], "rule_text": "", "output": []},
             "question": {"id": "q_x", "element_id": "stp_doi_soat",
                          "reason": "rule_needs_values", "text": "Dung sai bao nhiêu?"}},
        ],
        "wiring": {"proposal_digest": DIGEST, "edges": [["A", "B"], ["B", "C"]],
                   "source": "grammar", "confirmed": False, "readback": "Em hiểu: A → B → C.",
                   "checks": [{"code": "no_cycle", "ok": True, "letters": [], "text": "OK"},
                              {"code": "reaches_output", "ok": False, "letters": ["C"],
                               "text": "C chưa tới đầu ra."}]},
        "exam": {"result": "fail", "ir_digest": DIGEST, "match_pct": 50.0,
                 "missing": [{"Mã đơn": "D3"}], "extra": [],
                 "value_differs": [{"key": {"Mã đơn": "D1"}, "col": "Chênh lệch",
                                    "actual": 1500, "expected": 1400}],
                 "suspects": ["B"], "keys": ["Mã đơn"], "truncated": False,
                 "grounding": {"value_leaves": 4, "ungrounded": 0}},
        "resume": {"updated_at": AT, "updated_by": "user_1", "draft_version": 3},
        "pending_route": {"turn": 9, "proposed": "stp_doi_soat",
                          "candidates": ["stp_doi_soat", "stp_loc_loi"]},
        "pending_unlock": None,
    }


def _ir_edit() -> dict[str, Any]:
    return {"seq": 4, "op": "replace_element", "element_id": "stp_loc_loi",
            "patch": [{"op": "replace", "path": "/steps/0/rule", "value": {"steps": []}},
                      {"op": "move", "path": "/steps/1", "from": "/steps/0"}],
            "before_digest": DIGEST, "after_digest": "f" * 64, "source": "teacher_turn",
            "turn": 2, "evidence": [{"turn": 2, "quote": "bỏ đơn đã huỷ"}],
            "grounding": [
                {"path": "/steps/0/rule/steps/0/when/right/lit", "leaf": "value", "by": "turn",
                 "turn": 2},
                {"path": "/steps/0/tolerance", "leaf": "value", "by": "cell", "file": "don.xlsx",
                 "row": 0, "column": "Chênh lệch"},
                {"path": "/steps/0/rule/steps/0/when/left/col", "leaf": "ref", "by": "enum"},
                {"path": "/steps/0/rule/steps/0/op", "leaf": "structure", "by": "schema"}],
            "actor": "user_1", "at": AT}


def _lesson_state() -> dict[str, Any]:
    """A D-32 lesson state touching every member."""
    return {
        "lesson_schema": "1", "phase": "skills", "cursor": "stp_doi_soat",
        "focus_stack": ["stp_loc_loi"],
        "turn_index": [
            {"turn": 0, "message_id": None, "at": AT, "route": "cursor", "skill_ids": []},
            {"turn": 1, "message_id": "tcm_0123456789ab", "at": AT, "route": "explicit",
             "skill_ids": ["stp_loc_loi"]},
            {"turn": 2, "message_id": "tcm_00aa11bb22cc", "at": AT, "route": "wiring",
             "skill_ids": ["stp_loc_loi", "stp_doi_soat"]}],
        "skills": {
            "src_don": {"element_digest": DIGEST, "open_questions": [], "corrections": 0,
                        "last_test": {"test_digest": DIGEST, "result": "pass", "at": AT}},
            "stp_doi_soat": {"element_digest": DIGEST, "open_questions": ["q_x"],
                             "corrections": 5, "last_test": None}},
        "letter_high_water": "C",
        "pending_route": None,
        "pending_unlock": {"element_id": "src_don", "turn": 2},
        "wiring": {"proposal_digest": DIGEST},
        "exam": {"result": "fail", "ir_digest": DIGEST, "at": AT},
        "resume": {"updated_at": AT, "updated_by": None, "draft_version": 12},
    }


# ── structure ───────────────────────────────────────────────────────────────


def test_root_is_the_loop_view_and_defs_are_prefixed(loop_schema):
    assert loop_schema["title"] == "TeachSkillLoop"  # bundle.mjs: title == filename
    assert set(loop_schema["required"]) == {"phase", "cursor", "ir_digest", "draft_version",
                                            "skills", "resume", "pending_route",
                                            "pending_unlock"}
    assert all(k.startswith("TeachSkillLoop") for k in loop_schema["$defs"])
    for name in ("SkillView", "SkillTest", "RowReason", "IrEdit", "WiringProposal",
                 "ExamResult", "LessonState", "Grounding", "Resume", "PendingRoute",
                 "PendingUnlock", "TurnIndexEntry"):
        assert f"TeachSkillLoop{name}" in loop_schema["$defs"], name


def test_every_object_schema_is_closed(loop_schema):
    open_objects = [
        path for path, node in _walk(loop_schema)
        if isinstance(node, dict) and (node.get("type") == "object" or "properties" in node)
        and node.get("additionalProperties") is not False and path not in VALUE_MAPS
    ]
    assert open_objects == []
    for path in VALUE_MAPS:  # the maps hold cell values only, never nested objects
        node: Any = loop_schema
        for key in path.split("/")[1:]:
            node = node[key]
        assert node["additionalProperties"]["$ref"].startswith("#/$defs/TeachSkillLoop")


def _reachable(loop_schema: dict[str, Any]) -> set[str]:
    """Defs (both files) reachable from the LoopView root."""
    pir = _load("process-ir.schema.json")["$defs"]
    seen: set[str] = set()
    todo = [{k: v for k, v in loop_schema.items() if k != "$defs"}]
    while todo:
        node = todo.pop()
        for _, sub in _walk(node):
            if isinstance(sub, dict) and isinstance(sub.get("$ref"), str):
                name = sub["$ref"].rsplit("/", 1)[-1]
                if name not in seen:
                    seen.add(name)
                    todo.append(loop_schema["$defs"].get(name) or pir[name])
    return seen


def test_loop_view_exposes_no_process_ir(loop_schema):
    """D-27/D-31 + R-27: what the Portal and the student read carries no IR element, no
    rule, no evidence and no edit history — only names, letters, explanations, tables."""
    reachable = _reachable(loop_schema)
    ir_elements = {"ProcessIr", "ProcessIrSource", "ProcessIrStep", "ProcessIrOutput",
                   "ProcessIrNotification", "ProcessIrApproval", "ProcessIrParam", "RuleIr",
                   "ProcessIrEvidence", "ProcessIrTurnEvidence", "TeachSkillLoopIrEdit"}
    assert reachable & ir_elements == set()
    banned = {"process_ir", "ir", "rule", "evidence", "patch", "patches"}
    names = {k for name in reachable if name in loop_schema["$defs"]
             for k in loop_schema["$defs"][name].get("properties", {})}
    assert names | set(loop_schema["properties"]) and not (names & banned)


# ── accept / reject ─────────────────────────────────────────────────────────


def test_worked_loop_view_is_valid(view_validator):
    assert _errors(view_validator, _loop_view()) == []


def test_minimal_loop_view_is_valid(view_validator):
    doc = {"phase": "plan", "cursor": None, "ir_digest": DIGEST, "draft_version": 0,
           "skills": [], "pending_route": None, "pending_unlock": None,
           "resume": {"updated_at": AT, "updated_by": None, "draft_version": 0}}
    assert _errors(view_validator, doc) == []


@pytest.mark.parametrize("field", ["resume", "pending_route", "pending_unlock"])
def test_resume_members_are_required_on_the_loop_view(view_validator, field):
    """R-28: a new device resumes from the view; absent ≠ none (null is explicit)."""
    doc = _loop_view()
    del doc[field]
    assert _errors(view_validator, doc)


@pytest.mark.parametrize("field", ["element_digest", "open_questions"])
def test_skill_view_carries_digest_and_open_questions(view_validator, field):
    """R-34 a needs the digest per observation; R-28 resume shows every open question."""
    doc = _loop_view()
    del doc["skills"][0][field]
    assert _errors(view_validator, doc)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("phase",), "activated"),                                  # D-29 phase enum
        (("cursor",), ""),
        (("ir_digest",), "xyz"),
        (("draft_version",), -1),
        (("skills", 0, "kind"), "approval"),                        # not a skill (D-21)
        (("skills", 0, "state"), "done"),
        (("skills", 0, "letter"), "a"),
        (("skills", 0, "corrections"), -1),
        (("skills", 2, "stale_reason"), "edited"),
        (("skills", 1, "test", "result"), "ok"),
        (("skills", 1, "test", "table", "rows", 0, "row"), 0),       # 1-based sample row
        (("skills", 1, "test", "table", "rows", 0, "outcome"), "kept_row"),
        (("skills", 1, "test", "table", "rows", 0, "cells"), [{"a": 1}]),
        (("skills", 1, "test", "table", "rows", 0, "reasons", 0, "code"), "Bad Code"),
        (("skills", 1, "test", "table", "rows", 0, "reasons", 0, "text"), ""),
        (("skills", 1, "test", "table", "rows", 0, "reasons", 0, "values"), {"x": {"y": 1}}),
        (("wiring", "edges"), [["A", "B", "C"]]),
        (("wiring", "edges"), [["A"]]),
        (("wiring", "source"), "model"),
        (("wiring", "checks", 0, "code"), "columns_ok"),
        (("exam", "result"), "partial"),
        (("exam", "match_pct"), 101),
        (("exam", "suspects"), ["b"]),
        (("exam", "grounding", "ungrounded"), -1),
        (("exam", "grounding"), {"value_leaves": 1}),
        (("skills", 0, "element_digest"), "abc"),
        (("skills", 2, "open_questions"), ["q_x"]),                 # objects, not ids
        (("resume", "draft_version"), -1),
        (("resume", "updated_by"), ""),
        (("resume", "updated_at"), 5),
        (("pending_route", "proposed"), ""),
        (("pending_route", "turn"), -1),
        (("pending_unlock",), {"element_id": "src_don"}),
    ],
)
def test_out_of_contract_loop_view_is_rejected(view_validator, path, value):
    doc = _loop_view()
    node: Any = doc
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    assert _errors(view_validator, doc), f"{path} = {value!r} accepted"


@pytest.mark.parametrize("where", [(), ("skills", 0), ("skills", 1, "test"),
                                   ("skills", 1, "test", "table", "rows", 0), ("wiring",),
                                   ("exam",), ("exam", "grounding"), ("resume",),
                                   ("pending_route",)])
def test_unknown_fields_are_rejected(view_validator, where):
    doc = _loop_view()
    node: Any = doc
    for key in where:
        node = node[key]
    node["process_ir"] = {}
    assert _errors(view_validator, doc)


def test_exam_key_error_carries_null_match_pct(view_validator):
    doc = _loop_view()
    doc["exam"] = {"result": "key_error", "ir_digest": DIGEST, "match_pct": None,
                   "missing": [], "extra": [], "value_differs": [], "suspects": [],
                   "grounding": {"value_leaves": 0, "ungrounded": 0},
                   "key_error": "Cột khoá không khớp giữa hai bảng."}
    assert _errors(view_validator, doc) == []


def test_ir_edit_is_valid_and_closed(edit_validator):
    assert _errors(edit_validator, _ir_edit()) == []
    lock = {**_ir_edit(), "op": "lock", "patch": [], "source": "teacher_turn", "turn": None,
            "evidence": [], "grounding": []}
    assert _errors(edit_validator, lock) == []


@pytest.mark.parametrize(
    ("field", "value"),
    [("op", "rewrite"), ("source", "model"), ("seq", 0), ("turn", -1), ("actor", ""),
     ("before_digest", "AB" * 32), ("at", 5), ("patch", [{"op": "merge", "path": "/x"}]),
     ("patch", [{"path": "/x"}]), ("evidence", [{"turn": 0}]), ("extra", 1),
     ("grounding", [{"path": "/x", "leaf": "value", "by": "turn"}]),          # turn missing
     ("grounding", [{"path": "/x", "leaf": "value", "by": "cell", "file": "a.xlsx",
                     "column": "X"}]),                                         # row missing
     ("grounding", [{"path": "/x", "leaf": "value", "by": "enum", "turn": 1}]),  # stray
     ("grounding", [{"path": "/x", "leaf": "value", "by": "model"}]),
     ("grounding", [{"path": "/x", "leaf": "literal", "by": "schema"}]),
     ("grounding", [{"path": "/x", "leaf": "value", "by": "cell", "file": "a.xlsx",
                     "row": -1, "column": "X"}])],
)
def test_out_of_contract_ir_edit_is_rejected(edit_validator, field, value):
    doc = _ir_edit()
    doc[field] = value
    assert _errors(edit_validator, doc)


@pytest.mark.parametrize("field", ["seq", "op", "element_id", "patch", "before_digest",
                                   "after_digest", "source", "turn", "evidence", "grounding",
                                   "actor", "at"])
def test_ir_edit_provenance_is_required(edit_validator, field):
    doc = _ir_edit()
    del doc[field]
    assert _errors(edit_validator, doc)


# ── lesson state (D-32, T-29) ───────────────────────────────────────────────


def test_lesson_state_is_valid(state_validator):
    assert _errors(state_validator, _lesson_state()) == []


def test_upgraded_v2_lesson_state_is_valid(state_validator):
    """What lesson_state.load builds for a v2 session without ``loop`` (D-32)."""
    doc = {"lesson_schema": "1", "phase": "plan", "cursor": None, "focus_stack": [],
           "turn_index": [], "skills": {}, "letter_high_water": None, "pending_route": None,
           "pending_unlock": None, "wiring": {}, "exam": None,
           "resume": {"updated_at": AT, "updated_by": None, "draft_version": 1}}
    assert _errors(state_validator, doc) == []


@pytest.mark.parametrize("field", ["lesson_schema", "phase", "cursor", "focus_stack",
                                   "turn_index", "skills", "letter_high_water",
                                   "pending_route", "pending_unlock", "wiring", "exam",
                                   "resume"])
def test_lesson_state_members_are_required(state_validator, field):
    doc = _lesson_state()
    del doc[field]
    assert _errors(state_validator, doc)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("lesson_schema",), "2"),
        (("phase",), "activated"),
        (("cursor",), ""),
        (("focus_stack",), [""]),
        (("turn_index", 1, "route"), "llm"),
        (("turn_index", 1, "message_id"), "msg_1"),                 # tcm_ ids only
        (("turn_index", 1, "turn"), -1),
        (("turn_index", 1, "text"), "chữ chat"),                    # never copy chat text
        (("skills", "src_don", "corrections"), -1),
        (("skills", "src_don", "open_questions"), ["x"]),
        (("skills", "src_don", "element_digest"), "abc"),
        (("skills", "src_don", "last_test", "result"), "ok"),
        (("skills", "src_don", "notes"), "x"),
        (("letter_high_water",), "a"),
        (("pending_unlock", "turn"), -1),
        (("wiring", "proposal_digest"), "x"),
        (("wiring", "extra"), DIGEST),
        (("exam", "result"), "partial"),
        (("resume", "draft_version"), -1),
        (("transcript",), []),
    ],
)
def test_out_of_contract_lesson_state_is_rejected(state_validator, path, value):
    doc = _lesson_state()
    node: Any = doc
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    assert _errors(state_validator, doc), f"{path} = {value!r} accepted"


def test_lesson_state_holds_pointers_not_chat_text(loop_schema):
    """R-29: the turn index points at messages by id; no member of the lesson state can
    carry chat text, an assistant message or a prompt."""
    defs = loop_schema["$defs"]
    entry = defs["TeachSkillLoopTurnIndexEntry"]["properties"]
    assert set(entry) == {"turn", "message_id", "at", "route", "skill_ids"}
    names = {k for name, d in defs.items() if name.startswith("TeachSkillLoopLesson")
             or name in ("TeachSkillLoopTurnIndexEntry", "TeachSkillLoopPendingRoute",
                         "TeachSkillLoopPendingUnlock", "TeachSkillLoopResume")
             for k in d.get("properties", {})}
    assert not names & {"text", "content", "message", "messages", "prompt", "transcript",
                        "assistant", "reply"}


# ── one vocabulary: contract enums == process_ir.enums ──────────────────────

_PAIRS = [
    ("TeachSkillLoopPhase", enums.LoopPhase),
    ("TeachSkillLoopSkillKind", enums.SkillKind),
    ("TeachSkillLoopTestResult", enums.SkillTestResult),
    ("TeachSkillLoopRowOutcome", enums.RowOutcome),
    ("TeachSkillLoopWiringCheckCode", enums.WiringCheckCode),
    ("TeachSkillLoopWiringSource", enums.WiringSource),
    ("TeachSkillLoopWiringOutcome", enums.WiringOutcome),
    ("TeachSkillLoopExamVerdict", enums.ExamVerdict),
    ("TeachSkillLoopIrEditOp", enums.IrEditOp),
    ("TeachSkillLoopIrEditSource", enums.IrEditSource),
    ("TeachSkillLoopRouteKind", enums.RouteKind),
    ("TeachSkillLoopLeafKind", enums.LeafKind),
    ("TeachSkillLoopGroundingBy", enums.GroundingBy),
    ("TeachSkillLoopErrorCode", enums.LessonErrorCode),
]


@pytest.mark.parametrize(("def_name", "enum"), _PAIRS, ids=[p[0] for p in _PAIRS])
def test_contract_enum_equals_python_enum(loop_schema, def_name, enum):
    assert loop_schema["$defs"][def_name]["enum"] == [m.value for m in enum]


def test_grounding_variants_cover_grounding_by_exactly_once(loop_schema):
    """The oneOf variants of TeachSkillLoopGrounding partition GroundingBy (no value twice,
    none missing) — the discriminator a T-32 producer and every reader rely on."""
    defs = loop_schema["$defs"]
    seen: list[str] = []
    for variant in defs["TeachSkillLoopGrounding"]["oneOf"]:
        seen += defs[variant["$ref"].rsplit("/", 1)[-1]]["properties"]["by"]["enum"]
    assert sorted(seen) == sorted(m.value for m in enums.GroundingBy)


def test_lesson_schema_version_is_the_python_constant(loop_schema):
    by = loop_schema["$defs"]["TeachSkillLoopLessonState"]["properties"]["lesson_schema"]
    assert by["enum"] == [enums.LESSON_SCHEMA]


@pytest.mark.parametrize(("def_name", "enum"), [
    ("ProcessIrSkillState", enums.SkillState),
    ("ProcessIrSkillStaleReason", enums.SkillStaleReason),
    ("ProcessIrStepKind", enums.StepKind),
])
def test_process_ir_skill_enums_equal_python_enums(def_name, enum):
    assert _load("process-ir.schema.json")["$defs"][def_name]["enum"] == [m.value for m in enum]


def test_skill_kinds_are_the_skill_sections():
    """D-21: a skill kind is a skill section, or a step kind for the steps section."""
    kinds = {k.value for k in enums.SkillKind}
    assert kinds == {"source", "output", "notification"} | {k.value for k in enums.StepKind}
    assert enums.SKILL_SECTIONS == ("sources", "steps", "outputs", "notifications")


def test_row_outcome_carries_the_reconcile_executor_values():
    """The reconcile outcomes are the executor's own ``_match`` strings, verbatim."""
    src = (ROOT / "services" / "runtime" / "operations" / "reconcile.py").read_text("utf-8")
    for value in ("match", "mismatch", "missing_left", "missing_right"):
        assert f'"{value}"' in src and value in {o.value for o in enums.RowOutcome}


# ── generated clients agree with the contract ───────────────────────────────


@pytest.fixture(scope="module")
def generated():
    path = GENERATED / "python" / "schemas.py"
    spec = importlib.util.spec_from_file_location("agentos_contracts_t16_schemas", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_generated_python_round_trips_loop_view(generated):
    doc = _loop_view()
    model = generated.TeachSkillLoop.model_validate(copy.deepcopy(doc))
    # exclude_unset keeps an explicit null operand / cell (a real "empty" value the teacher
    # must see) and drops only absent optionals. Numbers compare by value (1500 == 1500.0).
    assert model.model_dump(mode="json", exclude_unset=True, by_alias=True) == doc


def test_generated_python_rejects_unknown_phase_and_accepts_ir_edit(generated):
    from pydantic import ValidationError

    bad = _loop_view()
    bad["phase"] = "activated"
    with pytest.raises(ValidationError):
        generated.TeachSkillLoop.model_validate(bad)
    edit = generated.TeachSkillLoopIrEdit.model_validate(_ir_edit())
    assert edit.op.value == "replace_element" and edit.seq == 4
    assert [type(g.root).__name__ for g in edit.grounding] == [
        "TeachSkillLoopGroundingTurn", "TeachSkillLoopGroundingCell",
        "TeachSkillLoopGroundingVocabulary", "TeachSkillLoopGroundingVocabulary"]


def test_generated_python_round_trips_lesson_state(generated):
    doc = _lesson_state()
    model = generated.TeachSkillLoopLessonState.model_validate(copy.deepcopy(doc))
    assert model.model_dump(mode="json", exclude_unset=True, by_alias=True) == doc
    bad = _lesson_state()
    bad["turn_index"][0]["route"] = "llm"
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        generated.TeachSkillLoopLessonState.model_validate(bad)


def test_generated_ts_and_rust_carry_the_types():
    ts = (GENERATED / "ts" / "schemas.ts").read_text("utf-8")
    rs = (GENERATED / "rust" / "schemas.rs").read_text("utf-8")
    for name in ("TeachSkillLoop", "TeachSkillLoopSkillView", "TeachSkillLoopIrEdit",
                 "TeachSkillLoopWiringProposal", "TeachSkillLoopExamResult",
                 "TeachSkillLoopLessonState", "TeachSkillLoopTurnIndexEntry",
                 "TeachSkillLoopResume", "TeachSkillLoopGroundingCell"):
        assert f"export interface {name} " in ts, name
        assert f"pub struct {name} " in rs, name
    assert 'export type ProcessIrSkillState = "proposed" | "testing" | "locked";' in ts
