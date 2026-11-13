"""Per-field evidence gate (spec teach-compose-v2 T-32 — R-32, D-34).

``process_ir/field_grounding.py`` decides, for every leaf a model can write, whether a teacher
turn of THIS skill or a real sample cell supports it. These tests pin each leaf class, the
"invented value ⇒ reverted / nulled + one question" rule, the trap rule (a number said for
another skill or in a general turn is no evidence), cell evidence, the whole-IR audit and
the exam gate (``IR_UNGROUNDED``), and that the location helpers are REUSED (not rewritten).
Pure — no DB, no model.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest
from prometheus_client import REGISTRY

from services.runtime.ai.process_ir import field_grounding as fg
from services.runtime.ai.process_ir.enums import LessonErrorCode, PendingReason
from services.runtime.ai.process_ir.validate import SCHEMA_DIR

FG_FILE = Path(fg.__file__)
AT = "2026-10-23T08:00:00Z"
TURNS = [
    "Đối soát sao kê với đơn hàng theo mã đơn.",                  # 0 plan (evidence of stp_c)
    "Bước C chỉ giữ dòng có Số tiền trên 1.000đ thôi.",           # 1 routed to stp_c
    "Ở bước D lệch quá 5.000đ thì báo.",                          # 2 routed to stp_d (trap)
    "Hôm nay em mệt quá, sếp bảo 7 việc.",                         # 3 general (trap)
    "Gửi kết quả qua FPT Chat cho ke.toan@example.test nhé.",     # 4 routed to ntf_x
    "Dữ liệu mẫu:\n```\nMã,Số tiền\nX9,4242\n```",                 # 5 routed to stp_c, data only
]
TURN_INDEX = [
    {"turn": 1, "message_id": "tcm_1", "at": AT, "route": "explicit", "skill_ids": ["stp_c"]},
    {"turn": 2, "message_id": "tcm_2", "at": AT, "route": "explicit", "skill_ids": ["stp_d"]},
    {"turn": 3, "message_id": "tcm_3", "at": AT, "route": "general", "skill_ids": []},
    {"turn": 4, "message_id": "tcm_4", "at": AT, "route": "cursor", "skill_ids": ["ntf_x"]},
    {"turn": 5, "message_id": "tcm_5", "at": AT, "route": "cursor", "skill_ids": ["stp_c"]},
]
SAMPLES = [{"file": "don.csv", "columns": ["Mã đơn", "Số tiền", "Kênh"],
            "rows": [["D1", 1200, "Online"], ["D2", "350", "Cửa hàng"]]}]


def _keep(lit) -> dict:
    return {"steps": [{"keep_rows": {"cmp": "gt", "left": {"col": "Số tiền"},
                                     "right": {"lit": lit}}}]}


def _ir(lit=1000, tolerance=None) -> dict:
    rec = {"keys": ["Mã đơn"], "compare_fields": ["Số tiền"]}
    if tolerance is not None:
        rec["tolerance"] = tolerance
    return {
        "ir_version": "2.1",
        "sources": [{"id": "src_don", "letter": "A", "acquire": "upload", "sample_file": "don.csv",
                     "columns": ["Mã đơn", "Số tiền", "Kênh"],
                     "evidence": [{"turn": 0, "quote": "đơn hàng", "start": 22, "end": 30}]}],
        "steps": [
            {"id": "stp_c", "letter": "C", "name": "Lọc", "kind": "clean", "inputs": ["src_don"],
             "rule": _keep(lit),
             "evidence": [{"turn": 0, "quote": "Đối soát", "start": 0, "end": 8}]},
            {"id": "stp_d", "letter": "D", "kind": "reconcile", "inputs": ["stp_c", "src_don"],
             "reconcile": rec,
             "evidence": [{"turn": 0, "quote": "theo mã đơn", "start": 29, "end": 40}]}],
        "outputs": [], "notifications": [], "approvals": [], "params": [], "questions": []}


def _edit(after: dict, target: str, before: dict | None = None, **kw) -> fg.GroundedEdit:
    return fg.ground_edit(before if before is not None else _ir(), after, turns=TURNS,
                          turn_index=TURN_INDEX, samples=SAMPLES, target=target, **kw)


def _lit(ir: dict, step: int = 0):
    return ir["steps"][step]["rule"]["steps"][0]["keep_rows"]["right"]["lit"]


def _counter(source: str, leaf: str = "value") -> float:
    return REGISTRY.get_sample_value("agentos_teach_ungrounded_field_total",
                                     {"source": source, "leaf": leaf}) or 0.0


# ── value leaves ───────────────────────────────────────────────────────────────


def test_invented_tolerance_is_dropped_and_asked() -> None:
    """R-32 headline: the model inserts "dung sai 3.000" the teacher never said for D."""
    after = _ir(tolerance=3000)
    before_count = _counter("teacher_turn")
    got = _edit(after, "stp_d")
    assert got.ir["steps"][1]["reconcile"]["tolerance"] is None   # added ⇒ null
    assert [q["reason"] for q in got.questions] == [PendingReason.IR_FIELD_UNGROUNDED.value]
    q = got.questions[0]
    assert q["element_id"] == "stp_d" and q["id"] == "q_stp_d_ir_field_ungrounded"
    assert not any(g["path"].endswith("/tolerance") for g in got.grounding)
    assert _counter("teacher_turn") == before_count + 1


def test_question_names_the_value() -> None:
    got = _edit(_ir(tolerance=3000), "stp_d")
    assert "«3.000»" in got.questions[0]["text"]


def test_teacher_words_in_this_skills_turn_ground_the_value() -> None:
    """The teacher said 5.000 in turn 2, routed to D ⇒ grounded by that turn."""
    turn_index = [*TURN_INDEX]
    got = fg.ground_edit(_ir(), _ir(tolerance=5000), turns=TURNS, turn_index=turn_index,
                         samples=SAMPLES, target="stp_d")
    assert got.ir["steps"][1]["reconcile"]["tolerance"] == 5000
    assert got.questions == []
    assert {"path": "/steps/1/reconcile/tolerance", "leaf": "value", "by": "turn",
            "turn": 2} in got.grounding


def test_number_of_another_skills_turn_is_no_evidence() -> None:
    """5.000 is said in turn 2 (routed to D) — it never grounds C (D-37 trap)."""
    got = _edit(_ir(lit=5000), "stp_c")
    assert _lit(got.ir) == 1000                       # edited leaf ⇒ previous value back
    assert got.questions and got.questions[0]["element_id"] == "stp_c"


def test_number_of_a_general_turn_is_no_evidence() -> None:
    after = _ir()
    after["steps"][0]["rule"] = {"steps": [{"derive": {"as": "Hạn", "expr": {"date_add": {
        "x": {"run_date": True}, "days": 7}}}}]}
    got = _edit(after, "stp_c")
    days = got.ir["steps"][0]["rule"]["steps"][0]["derive"]["expr"]["date_add"]["days"]
    assert days is None and got.questions


def test_even_an_evidence_turn_routed_elsewhere_is_no_evidence() -> None:
    """D cites turn 0; if turn 0 is indexed to another skill, it no longer grounds D."""
    ti = [*TURN_INDEX, {"turn": 0, "message_id": None, "at": AT, "route": "explicit",
                        "skill_ids": ["stp_c"]}]
    el = _ir()["steps"][1]
    assert 0 not in fg.allowed_turns(el, ti) and 0 in fg.allowed_turns(el, TURN_INDEX)


def test_amount_grammar_and_whole_tokens() -> None:
    """Amounts through ``read_amounts`` (units, grouping); a bare number only as a whole
    token — ``5`` is not in ``15`` nor the head of ``5.000``."""
    ev = fg.value_evidence
    assert ev("lit", 1000, [1], turns=TURNS, samples=[]) == {"by": "turn", "turn": 1}
    t = ["lệch 1,5 triệu", "có 15 dòng", "mức 5.000 đồng", "chỉ 5 dòng"]
    assert ev("lit", 1_500_000, [0], turns=t, samples=[]) is not None
    assert ev("lit", 5, [1, 2], turns=t, samples=[]) is None
    assert ev("lit", 5, [3], turns=t, samples=[]) == {"by": "turn", "turn": 3}
    assert ev("lit", "Online", [1], turns=["giữ kênh online"], samples=[]) is None  # turn 1 n/a
    assert ev("lit", "Online", [0], turns=["giữ kênh online"], samples=[]) is not None
    assert ev("lit", "On", [0], turns=["giữ kênh online"], samples=[]) is None


def test_pasted_data_block_is_no_evidence() -> None:
    """Turn 5 belongs to C but 4242 sits only in its pasted data block (D-15)."""
    got = _edit(_ir(lit=4242), "stp_c")
    assert _lit(got.ir) == 1000 and got.questions


def test_real_sample_cell_grounds_a_value() -> None:
    got = _edit(_ir(lit=1200), "stp_c")
    assert _lit(got.ir) == 1200 and got.questions == []
    assert {"path": "/steps/0/rule/steps/0/keep_rows/right/lit", "leaf": "value", "by": "cell",
            "file": "don.csv", "row": 0, "column": "Số tiền"} in got.grounding
    assert fg.value_evidence("lit", "350", [], turns=TURNS, samples=SAMPLES)["row"] == 1
    assert fg.value_evidence("lit", 999, [], turns=TURNS, samples=SAMPLES) is None


def test_cell_must_be_real(monkeypatch) -> None:
    """The cell is checked with ``assemble._cell_ok`` — a refused cell grounds nothing."""
    monkeypatch.setattr(fg, "_cell_ok", lambda ev, samples: False)
    assert fg.value_evidence("lit", 1200, [], turns=TURNS, samples=SAMPLES) is None


def test_list_literal_items_are_separate_leaves() -> None:
    after = _ir()
    after["steps"][0]["rule"] = {"steps": [{"keep_rows": {"cmp": "in", "left": {"col": "Kênh"},
                                                          "right": {"lit": ["Online", "Zalo"]}}}]}
    got = _edit(after, "stp_c")
    assert got.ir["steps"][0]["rule"]["steps"][0]["keep_rows"]["right"]["lit"] == ["Online", None]
    assert [q["element_id"] for q in got.questions] == ["stp_c"]


def test_channel_and_recipient_ground_on_the_send_turn() -> None:
    before = _ir()
    after = copy.deepcopy(before)
    after["notifications"] = [{"id": "ntf_x", "channel": "fptchat",
                               "recipients": ["ke.toan@example.test", "giam.doc@example.test"],
                               "evidence": [{"turn": 4, "quote": "Gửi kết quả"}]}]
    got = _edit(after, "ntf_x", before=before)
    assert got.ir["notifications"][0]["recipients"] == ["ke.toan@example.test", None]
    by = {g["path"]: g["by"] for g in got.grounding}
    assert by["/notifications/0/channel"] == "turn"


def test_param_default_relative_is_structure_fixed_default_is_value() -> None:
    before = _ir()
    after = copy.deepcopy(before)
    after["params"] = [{"id": "prm_ky", "param": {
        "key": "date_from", "label": "Từ ngày", "type": "date", "required": True,
        "mode": "relative", "default": {"relative": "M-1:SOM"}},
        "evidence": [{"turn": 0, "quote": "Đối soát"}]},
        {"id": "prm_ma", "param": {"key": "ma", "label": "Mã", "type": "text", "required": True,
                                   "mode": "fixed", "default": "CN-77"},
         "evidence": [{"turn": 0, "quote": "Đối soát"}]}]
    got_rel = _edit(after, "prm_ky", before=before)
    assert got_rel.questions == []
    got_fix = _edit(after, "prm_ma", before=before)
    assert got_fix.ir["params"][1]["param"]["default"] is None and got_fix.questions


# ── ref / structure leaves, edit mechanics ─────────────────────────────────────


def test_ref_and_structure_leaves_ground_on_vocabularies() -> None:
    after = _ir()
    after["steps"][0]["rule"] = {"steps": [
        {"derive": {"as": "Tiền sạch", "expr": {"col": "Số tiền"}}},
        {"keep_rows": {"cmp": "ge", "left": {"col": "Tiền sạch"}, "right": {"lit": 1000}}},
        {"dedupe": {"keys": ["Mã đơn"], "keep": "first"}}]}
    got = _edit(after, "stp_c")
    by = {g["path"]: (g["leaf"], g["by"]) for g in got.grounding}
    base = "/steps/0/rule/steps"
    assert by[f"{base}/0/derive/as"] == ("ref", "schema")
    assert by[f"{base}/0/derive/expr/col"] == ("ref", "enum")
    assert by[f"{base}/1/keep_rows/left/col"] == ("ref", "enum")     # declared name
    assert by[f"{base}/1/keep_rows/cmp"] == ("structure", "schema")
    assert by[f"{base}/2/dedupe/keep"] == ("structure", "schema")
    assert got.questions == []


def test_unknown_column_is_left_to_validation() -> None:
    """A ref outside the header vocabulary is not reverted here: validate_ir asks
    (column_missing) — one owner per question."""
    after = _ir()
    after["steps"][0]["rule"] = {"steps": [{"select_columns": ["Không có"]}]}
    got = _edit(after, "stp_c")
    assert got.ir["steps"][0]["rule"]["steps"][0]["select_columns"] == ["Không có"]
    assert got.questions == [] and got.grounding == []


def test_no_op_edit_changes_nothing() -> None:
    got = _edit(_ir(), "stp_c")
    assert got == (_ir(), [], [])


def test_only_changed_leaves_are_gated() -> None:
    """Changing C's literal leaves every other leaf of C without a grounding entry."""
    got = _edit(_ir(lit=1200), "stp_c")
    assert [g["path"] for g in got.grounding] == ["/steps/0/rule/steps/0/keep_rows/right/lit"]


def test_value_carried_from_before_is_kept() -> None:
    """A value the element already held (moved by a new step in front) is not invented."""
    before = _ir(lit=4242)                       # held before (audit is its gate)
    after = copy.deepcopy(before)
    after["steps"][0]["rule"]["steps"].insert(0, {"dedupe": {"keys": [], "keep": "first"}})
    got = _edit(after, "stp_c", before=before)
    assert got.ir["steps"][0]["rule"]["steps"][1]["keep_rows"]["right"]["lit"] == 4242
    assert got.questions == []


def test_new_node_at_an_old_position_is_nulled_not_reverted() -> None:
    """A new step inserted at index 0 is an ADD — its invented value is nulled; the old
    step's value is never copied into it."""
    before = _ir()
    after = copy.deepcopy(before)
    after["steps"][0]["rule"]["steps"].insert(0, {"keep_rows": {
        "cmp": "lt", "left": {"col": "Số tiền"}, "right": {"lit": 31337}}})
    got = _edit(after, "stp_c", before=before)
    steps = got.ir["steps"][0]["rule"]["steps"]
    assert steps[0]["keep_rows"]["right"]["lit"] is None
    assert steps[1]["keep_rows"]["right"]["lit"] == 1000


def test_new_element_values_are_nulled() -> None:
    before = _ir()
    after = copy.deepcopy(before)
    after["outputs"] = [{"id": "out_bc", "name": "Báo cáo bịa", "format": "xlsx",
                         "input": "stp_d", "evidence": [{"turn": 0, "quote": "Đối soát"}]}]
    got = _edit(after, "out_bc", before=before)
    assert got.ir["outputs"][0]["name"] is None and got.questions
    assert {"path": "/outputs/0/input", "leaf": "ref", "by": "enum"} in got.grounding
    assert {"path": "/outputs/0/format", "leaf": "structure", "by": "schema"} in got.grounding


def test_grounding_items_match_the_contract() -> None:
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource

    docs = [json.loads(p.read_text("utf-8")) for p in SCHEMA_DIR.glob("*.schema.json")]
    loop = next(d for d in docs if d.get("$id", "").endswith("teach-skill-loop.schema.json"))
    registry = Registry().with_resources((d["$id"], Resource.from_contents(d)) for d in docs
                                         if "$id" in d)
    v = Draft202012Validator({"$ref": loop["$id"] + "#/$defs/TeachSkillLoopGrounding"},
                             registry=registry)
    after = _ir(lit=1200, tolerance=5000)
    after["steps"][0]["rule"]["steps"].append({"dedupe": {"keys": ["Mã đơn"], "keep": "last"}})
    items = _edit(after, "stp_c").grounding + _edit(after, "stp_d").grounding
    assert items
    for item in items:
        v.validate(item)


# ── audit + exam gate ──────────────────────────────────────────────────────────


def test_audit_finds_every_ungrounded_value_leaf_and_demotes() -> None:
    ir = _ir(lit=31337, tolerance=5000)
    ti = [e for e in TURN_INDEX if e["turn"] != 2]          # D owns no turn ⇒ 5000 ungrounded
    leaves = fg.audit(ir, turns=TURNS, turn_index=ti, samples=SAMPLES)
    assert {(lf.element_id, lf.path) for lf in leaves} == {
        ("stp_c", "/steps/0/rule/steps/0/keep_rows/right/lit"),
        ("stp_d", "/steps/1/reconcile/tolerance")}
    out, questions = fg.demote(ir, leaves)
    assert _lit(out) is None and out["steps"][1]["reconcile"]["tolerance"] is None
    assert sorted(q["element_id"] for q in questions) == ["stp_c", "stp_d"]
    assert _lit(ir) == 31337                                 # input not mutated


def test_audit_metric_by_stage() -> None:
    before = _counter("plan_exit")
    fg.audit(_ir(lit=31337), turns=TURNS, turn_index=TURN_INDEX, samples=SAMPLES,
             stage="plan_exit")
    assert _counter("plan_exit") == before + 1
    quiet = _counter("exam")
    fg.audit(_ir(lit=31337), turns=TURNS, turn_index=TURN_INDEX, samples=SAMPLES)
    assert _counter("exam") == quiet


def test_exam_refuses_ungrounded_ir() -> None:
    with pytest.raises(fg.IrUngroundedError) as err:
        fg.exam_grounding(_ir(lit=31337), turns=TURNS, turn_index=TURN_INDEX, samples=SAMPLES)
    assert err.value.code == LessonErrorCode.IR_UNGROUNDED.value == "IR_UNGROUNDED"
    assert [lf.value for lf in err.value.leaves] == [31337]
    ok = fg.exam_grounding(_ir(tolerance=5000), turns=TURNS, turn_index=TURN_INDEX,
                           samples=SAMPLES)
    assert ok == {"value_leaves": 2, "ungrounded": 0}


# ── classification is total + reuse / purity ───────────────────────────────────

#: Schema properties that only ever hold objects / arrays of objects (walked through), or
#: members the gate never reads (evidence, review, question, root).
_CONTAINERS = {"approvals", "notifications", "outputs", "params", "questions", "sources", "steps",
               "join", "map_over", "param", "reconcile", "rule", "aggregate", "and", "arg",
               "args", "date_add", "dedupe", "derive", "drop_rows", "else", "expr", "if",
               "keep_rows", "left", "measures", "normalize", "not", "or", "rename", "right",
               "then", "x", "bind", "check", "expectations", "row_range"}
_NOT_WALKED = {"element_id", "reason", "text", "end", "file", "quote", "row", "start", "turn",
               "ir_version", "locked_at", "locked_by", "stale_reason", "state", "test_digest"}


_IR_SCHEMAS = ("process-ir", "rule-ir", "recording-param-schema")


def _refs(node, *, prune: bool) -> set[str]:
    """``$defs`` names ``node`` references; ``prune`` = not through a platform-composed
    member (``fg.PLATFORM_COMPOSED_KEYS`` — the gate never walks into one)."""
    out: set[str] = set()
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "$ref" and isinstance(v, str) and "#/$defs/" in v:
                out.add(v.rsplit("/", 1)[1])
            elif k == "properties" and isinstance(v, dict):
                for pk, pv in v.items():
                    if not (prune and pk in fg.PLATFORM_COMPOSED_KEYS):
                        out |= _refs(pv, prune=prune)
            elif k != "$defs":
                out |= _refs(v, prune=prune)
    elif isinstance(node, list):
        for v in node:
            out |= _refs(v, prune=prune)
    return out


def _closure(start: set[str], defs: dict, *, prune: bool) -> set[str]:
    seen: set[str] = set()
    todo = list(start)
    while todo:
        name = todo.pop()
        if name not in seen and name in defs:
            seen.add(name)
            todo += _refs(defs[name], prune=prune)
    return seen


def _composed_only_defs(schemas: list[dict]) -> set[str]:
    """Shapes reachable ONLY through a platform-composed member (the write-into template's
    set/key/note/stamp): the gate never reads them, so they need no classification. A shape
    a model can also reach (an element ref, a column name) stays in the check."""
    defs = {k: v for s in schemas for k, v in (s.get("$defs") or {}).items()}
    composed = {r for d in defs.values() for k in fg.PLATFORM_COMPOSED_KEYS
                for r in _refs((d.get("properties") or {}).get(k), prune=False)}
    under = _closure(composed, defs, prune=False)
    roots = set().union(*(_refs(s, prune=True) for s in schemas)) | (set(defs) - under)
    return under - _closure(roots, defs, prune=True)


def test_every_schema_property_is_classified() -> None:
    names: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            names.update((node.get("properties") or {}).keys())
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    schemas = [json.loads((SCHEMA_DIR / f"{f}.schema.json").read_text("utf-8"))
               for f in _IR_SCHEMAS]
    skipped = _composed_only_defs(schemas)
    assert "ProcessIrOutputTemplate" in skipped and "ProcessIrElementRef" not in skipped
    for schema in schemas:
        walk({k: v for k, v in schema.items() if k != "$defs"})
        walk({k: v for k, v in (schema.get("$defs") or {}).items() if k not in skipped})
    known = (fg.VALUE_KEYS | fg.REF_KEYS | fg.DECLARED_KEYS | fg.STRUCTURE_KEYS | fg.LABEL_KEYS
             | fg.SKIP_KEYS | {"name"} | _CONTAINERS | _NOT_WALKED)
    assert names - known == set()


def test_platform_composed_members_are_never_gated() -> None:
    """#1607: ``prompts.PLATFORM_COMPOSED_FIELDS`` are composed by ``page_read_plan``, never
    by a model — the gate must not demote their headers as "ungrounded values" (red when
    ``SKIP_KEYS`` loses ``PLATFORM_COMPOSED_KEYS``)."""
    assert fg.PLATFORM_COMPOSED_KEYS == {"template", "page_reader", "from_input",
                                         "on_item_error"}
    out = {"id": "out_x", "name": "Báo cáo", "format": "xlsx", "input": "stp_c",
           "template": {"source": "src_a", "sheet": "S1",
                        "set": [{"header": "Ghi chú", "from": "note"}]}}
    src = {"id": "src_a", "name": "Nguồn", "page_reader": "einvoice-detail",
           "map_over": {"from_input": "src_b", "column": "Link", "on_item_error": "collect"}}
    assert not any("/template" in lf.path for lf in fg.element_leaves(out, "outputs"))
    paths = {lf.path for lf in fg.element_leaves(src, "sources")}
    assert paths == {"/map_over/column"}


def test_unknown_leaf_is_fail_closed_value() -> None:
    assert fg.classify("brand_new_field", 3, "steps").value == "value"
    assert fg.classify("name", "X", "steps") is None
    assert fg.classify("name", "X", "outputs").value == "value"
    assert fg.classify("lit", True, "steps").value == "structure"


def test_reuses_the_location_helpers_and_stays_deterministic() -> None:
    src = FG_FILE.read_text("utf-8")
    for used in ("locate(", "read_amounts(", "_cell_ok(", "ops_between(", "turn_parts("):
        assert used in src, used
    assert not re.search(r"llm_service|complete_with_tool|teams_chat_store|psycopg", src)
    assert len(src.splitlines()) <= 500
