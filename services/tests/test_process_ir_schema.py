"""Process IR + Rule IR contracts (spec teach-compose-v2 T-0 — R-1, R-2, R-3, D-2, D-3;
T-16 — IR 2.1, D-29: ``letter`` + ``review`` on skill elements, 2.0 read + upgraded).

The two JSON Schemas under ``contracts/schemas/`` are the boundary between the LLM
(which only FILLS IR elements) and the deterministic IR compiler (which alone builds
the DAG). These tests pin the properties the rest of the pipeline relies on:

* the schemas are closed — every object schema has ``additionalProperties: false``
  (Pass 1 F10), so a model cannot smuggle an extra field past validation;
* the IR never carries a ``nodes`` / ``edges`` field anywhere (R-3 — the LLM does not
  write a DAG);
* every element except ``Question`` requires ``evidence`` with at least one pointer
  (R-1 — an element without evidence is never compiled);
* evidence offsets ``start``/``end`` are optional — the model only emits
  ``{turn, quote}``; the assembler computes offsets (R-1, Pass 1 F5);
* the Rule IR AST accepts the spec's worked examples and rejects malformed nodes;
* the generated Python client (``make contracts-gen``) accepts the same documents,
  so producer (schema) and consumer (generated model) agree on the shape.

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

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = ROOT / "contracts" / "schemas"
PROCESS_IR_FILE = SCHEMA_DIR / "process-ir.schema.json"
RULE_IR_FILE = SCHEMA_DIR / "rule-ir.schema.json"
GENERATED_PY = ROOT / "contracts" / "generated" / "python" / "schemas.py"

#: Element defs that must carry evidence (D-2: "evidence bắt buộc trừ Question").
EVIDENCE_ELEMENTS = (
    "ProcessIrSource",
    "ProcessIrStep",
    "ProcessIrOutput",
    "ProcessIrNotification",
    "ProcessIrApproval",
    "ProcessIrParam",
)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def schemas() -> dict[str, dict[str, Any]]:
    return {
        "process": _load(PROCESS_IR_FILE),
        "rule": _load(RULE_IR_FILE),
        "param": _load(SCHEMA_DIR / "recording-param-schema.schema.json"),
    }


@pytest.fixture(scope="module")
def registry(schemas) -> Registry:
    """Resolve the cross-file ``$ref``s by ``$id`` exactly as the bundler does."""
    return Registry().with_resources(
        (doc["$id"], Resource.from_contents(doc)) for doc in schemas.values()
    )


@pytest.fixture(scope="module")
def process_validator(schemas, registry) -> Draft202012Validator:
    Draft202012Validator.check_schema(schemas["process"])
    return Draft202012Validator(schemas["process"], registry=registry)


@pytest.fixture(scope="module")
def rule_validator(schemas, registry) -> Draft202012Validator:
    Draft202012Validator.check_schema(schemas["rule"])
    return Draft202012Validator(schemas["rule"], registry=registry)


def _turn(quote: str, turn: int = 0) -> dict[str, Any]:
    """Model-shaped evidence: ``{turn, quote}`` only — no offsets."""
    return {"turn": turn, "quote": quote}


#: ho02 "Tổng giờ công − 208, nếu âm thì 0" (spec D-3 worked example).
HO02_RULE: dict[str, Any] = {
    "steps": [
        {"derive": {"as": "Giờ tăng ca", "expr": {"fn": "max", "args": [
            {"op": "sub", "args": [{"col": "Tổng giờ công"}, {"lit": 208}]},
            {"lit": 0},
        ]}}},
    ],
}

#: ho10 "giao trong 7 ngày tới" — keep_rows with an `and` of two cmp on run_date.
HO10_RULE: dict[str, Any] = {
    "steps": [
        {"keep_rows": {"and": [
            {"cmp": "ge", "left": {"col": "Ngày giao"}, "right": {"run_date": True}},
            {"cmp": "le", "left": {"col": "Ngày giao"},
             "right": {"date_add": {"x": {"run_date": True}, "days": 7}}},
        ]}},
    ],
}

#: Every row-step kind and every expr/cond node kind at least once, in order.
ALL_NODES_RULE: dict[str, Any] = {
    "steps": [
        {"drop_rows": {"test": "is_empty", "arg": {"col": "Mã"}}},
        {"keep_rows": {"or": [
            {"cmp": "in", "left": {"col": "Kênh"}, "right": {"lit": ["POS", "Web", 3]}},
            {"not": {"cmp": "contains", "left": {"col": "Ghi chú"}, "right": {"lit": "huỷ"}}},
        ]}},
        {"rename": [{"from": "Mã", "to": "Mã đơn"}]},
        {"normalize": {"column": "Mã đơn", "normalizer": "strip_apostrophe"}},
        {"derive": {"as": "Hạng", "expr": {
            "if": {"cmp": "gt", "left": {"col": "Số tiền"}, "right": {"lit": 1000000}},
            "then": {"lit": "lớn"}, "else": {"lit": "nhỏ"}}}},
        {"dedupe": {"keys": ["Mã đơn"], "keep": "first"}},
        {"aggregate": {"group_by": ["Kênh"], "measures": [
            {"col": "Số tiền", "fn": "sum", "as": "Tổng"}]}},
        {"select_columns": ["Kênh", "Tổng"]},
    ],
}


def _valid_ir() -> dict[str, Any]:
    """A complete IR touching every element kind (model-shaped evidence)."""
    return {
        "ir_version": "2.0",
        "sources": [
            {"id": "src_orders", "name": "Đơn hàng", "acquire": "upload",
             "sample_file": "orders.xlsx", "columns": ["Mã", "Kênh", "Số tiền", "Ghi chú"],
             "evidence": [_turn("file đơn hàng tải lên")]},
            {"id": "src_bank", "acquire": "device_recording",
             "map_over": {"over_param": "branch", "values": ["HN", "HCM"], "expected_parts": 2},
             "evidence": [{"file": "bank.xlsx", "row": 0, "column": "Số tiền"}]},
        ],
        "steps": [
            {"id": "stp_clean_orders", "kind": "clean", "inputs": ["src_orders"],
             "rule": copy.deepcopy(ALL_NODES_RULE), "evidence": [_turn("bỏ dòng thiếu mã")]},
            {"id": "stp_join", "kind": "join", "inputs": ["stp_clean_orders", "src_bank"],
             "join": {"left_on": ["Mã đơn"], "right_on": ["Mã"], "how": "left",
                      "key_normalize": ["strip_apostrophe"]},
             "evidence": [_turn("ghép theo mã đơn")]},
            {"id": "stp_recon", "kind": "reconcile", "inputs": ["stp_clean_orders", "src_bank"],
             "reconcile": {"keys": ["Mã đơn"], "compare_fields": ["Số tiền"], "tolerance": 1000},
             "evidence": [_turn("lệch quá 1.000đ")]},
        ],
        "outputs": [
            {"id": "out_report", "name": "Báo cáo lệch", "format": "xlsx", "input": "stp_recon",
             "evidence": [_turn("xuất file excel")]},
        ],
        "notifications": [
            {"id": "ntf_mail", "channel": "email", "recipients": ["kế toán trưởng"],
             "after": "out_report", "evidence": [_turn("gửi mail cho kế toán trưởng")]},
        ],
        "approvals": [
            {"id": "apr_lead", "intent": "approve", "before_step": "out_report",
             "evidence": [_turn("trình trưởng phòng duyệt")]},
        ],
        "params": [
            {"id": "prm_branch", "param": {"key": "branch", "label": "Chi nhánh", "type": "text",
                                            "required": True, "mode": "iterate"},
             "evidence": [_turn("từng chi nhánh")]},
        ],
        "questions": [
            {"id": "q_tolerance", "element_id": "stp_recon", "reason": "business_check_failed",
             "text": "Dung sai là bao nhiêu?"},
        ],
    }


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


# ── structure of the schemas themselves ─────────────────────────────────────


@pytest.mark.parametrize("name", ["process", "rule"])
def test_every_object_schema_is_closed(schemas, name):
    """Pass 1 F10: every object (incl. RunDate, DateAdd, and/or/not, each RowStep)."""
    open_objects = [
        path for path, node in _walk(schemas[name])
        if isinstance(node, dict) and (node.get("type") == "object" or "properties" in node)
        and node.get("additionalProperties") is not False
    ]
    assert open_objects == [], f"object schemas without additionalProperties:false: {open_objects}"


@pytest.mark.parametrize("name", ["process", "rule"])
def test_no_nodes_or_edges_field_anywhere(schemas, name):
    """R-3: the IR the LLM fills has no DAG fields — the compiler owns structure."""
    offending = [
        path for path, node in _walk(schemas[name])
        if isinstance(node, dict) and isinstance(node.get("properties"), dict)
        and {"nodes", "edges"} & set(node["properties"])
    ]
    assert offending == []


def test_every_element_requires_non_empty_evidence(schemas):
    defs = schemas["process"]["$defs"]
    assert defs["ProcessIrEvidenceList"]["minItems"] == 1
    for name in EVIDENCE_ELEMENTS:
        assert "evidence" in defs[name]["required"], name
        assert defs[name]["properties"]["evidence"] == {"$ref": "#/$defs/ProcessIrEvidenceList"}
    assert "evidence" not in defs["ProcessIrQuestion"]["properties"]


def test_defs_are_prefixed_by_their_contract(schemas):
    """bundle.mjs hoists every $defs key into one namespace: prefixes keep them unique."""
    assert all(k.startswith("ProcessIr") for k in schemas["process"]["$defs"])
    assert all(k.startswith("RuleIr") for k in schemas["rule"]["$defs"])
    assert schemas["process"]["title"] == "ProcessIr"
    assert schemas["rule"]["title"] == "RuleIr"


def test_pending_reason_enum_matches_spec_d6(schemas):
    assert schemas["process"]["$defs"]["ProcessIrPendingReason"]["enum"] == [
        "rule_not_expressible", "rule_needs_values", "schema_invalid", "evidence_missing",
        "rule_no_effect", "column_missing", "business_check_failed",
        "nothing_extracted",  # stage-3 R5: an extraction that grounded nothing asks
        "sample_unbound",  # f15 D-F15-1: no uploaded sample decidable for a source
        "ir_field_ungrounded",  # T-29 D-34: a model-written value leaf without evidence
        "executor_error",  # rf2 K4: an executor failure no other reason names
    ]


def test_param_reuses_recording_param_type(schemas):
    """D-2: Param is the recording-param type by $ref, not a redefinition."""
    prop = schemas["process"]["$defs"]["ProcessIrParam"]["properties"]["param"]
    assert prop == {"$ref": "recording-param-schema.schema.json#/$defs/RecordingParam"}


# ── Process IR: accept / reject ─────────────────────────────────────────────


def test_complete_ir_with_model_shaped_evidence_is_valid(process_validator):
    assert _errors(process_validator, _valid_ir()) == []


def test_assembled_offsets_are_accepted(process_validator):
    ir = _valid_ir()
    ir["sources"][0]["evidence"] = [{"turn": 1, "quote": "đơn", "start": 12, "end": 15}]
    assert _errors(process_validator, ir) == []


def test_empty_ir_lists_are_valid(process_validator):
    """An IR with nothing extracted yet is still well-formed (questions drive the rest)."""
    ir = {k: [] for k in ("sources", "steps", "outputs", "notifications", "approvals",
                          "params", "questions")}
    ir["ir_version"] = "2.0"
    assert _errors(process_validator, ir) == []


@pytest.mark.parametrize("version", ["1.0", "2", "2.2", "3.0", 2.0, 2.1, None])
def test_ir_version_must_be_readable(process_validator, version):
    ir = _valid_ir()
    ir["ir_version"] = version
    assert _errors(process_validator, ir)


@pytest.mark.parametrize("version", ["2.0", "2.1"])
def test_reader_accepts_2_0_and_2_1(process_validator, version):
    """D-29: a reader accepts both shapes (2.0 is upgraded, never rejected)."""
    ir = _valid_ir()
    ir["ir_version"] = version
    assert _errors(process_validator, ir) == []


def test_writers_emit_2_1():
    from services.runtime.ai.process_ir import assemble, enums, extract

    assert enums.IR_VERSION == assemble.IR_VERSION == "2.1"
    assert enums.READABLE_IR_VERSIONS == {"2.0", "2.1"}
    assert extract.ExtractionResult(turns=[], elements={}).partial_ir()["ir_version"] == "2.1"
    assert assemble.assemble_ir({}, turns=[]).ir["ir_version"] == "2.1"


# ── IR 2.1: letter + review (D-21, D-22, D-29) ─────────────────────────────

SKILL_DEFS = ("ProcessIrSource", "ProcessIrStep", "ProcessIrOutput", "ProcessIrNotification")
DIGEST = "ab" * 32
LOCKED = {"state": "locked", "test_digest": DIGEST, "locked_at": "2026-10-23T08:00:00Z",
          "locked_by": "user_1"}


def _ir_2_1() -> dict[str, Any]:
    ir = _valid_ir()
    ir["ir_version"] = "2.1"
    for i, (section, idx) in enumerate([("sources", 0), ("sources", 1), ("steps", 0),
                                        ("steps", 1), ("steps", 2), ("outputs", 0),
                                        ("notifications", 0)]):
        ir[section][idx]["letter"] = "ABCDEFG"[i]
    ir["steps"][0]["review"] = copy.deepcopy(LOCKED)
    ir["steps"][1]["review"] = {"state": "proposed", "stale_reason": "upstream_changed"}
    ir["outputs"][0]["review"] = {"state": "testing", "test_digest": DIGEST}
    return ir


def test_letter_and_review_only_on_skill_elements(schemas):
    """D-21: Param and Approval are not skills — they get neither field."""
    defs = schemas["process"]["$defs"]
    for name in SKILL_DEFS:
        props = defs[name]["properties"]
        assert props["letter"] == {"$ref": "#/$defs/ProcessIrSkillLetter"}, name
        assert props["review"] == {"$ref": "#/$defs/ProcessIrSkillReview"}, name
        assert {"letter", "review"}.isdisjoint(defs[name]["required"]), name
    for name in ("ProcessIrApproval", "ProcessIrParam", "ProcessIrQuestion"):
        assert {"letter", "review"}.isdisjoint(defs[name]["properties"]), name
    assert defs["ProcessIrSkillState"]["enum"] == ["proposed", "testing", "locked"]
    assert defs["ProcessIrSkillReview"]["required"] == ["state"]


def test_ir_2_1_with_letters_and_review_is_valid(process_validator):
    assert _errors(process_validator, _ir_2_1()) == []


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("sources", 0, "letter"), "a"),                     # upper-case only
        (("sources", 0, "letter"), "A1"),
        (("sources", 0, "letter"), ""),
        (("sources", 0, "letter"), "ABCD"),                  # ≤ 3 letters
        (("steps", 0, "review"), {"state": "approved"}),     # closed state enum
        (("steps", 0, "review"), {}),                        # state required
        (("steps", 0, "review"), {**LOCKED, "note": "x"}),   # closed object
        (("steps", 0, "review"), {**LOCKED, "test_digest": "AB" * 32}),  # lower-case hex
        (("steps", 0, "review"), {**LOCKED, "test_digest": "ab"}),
        (("steps", 0, "review"), {**LOCKED, "locked_by": ""}),
        (("steps", 1, "review"), {"state": "proposed", "stale_reason": "because"}),
        (("approvals", 0, "letter"), "H"),                   # not a skill
        (("params", 0, "review"), {"state": "locked"}),
    ],
)
def test_out_of_contract_letter_or_review_is_rejected(process_validator, path, value):
    ir = _ir_2_1()
    ir[path[0]][path[1]][path[2]] = value
    assert _errors(process_validator, ir)


# ── 2.0 → 2.1 upgrade (D-29: deterministic, letters in topological order) ───


def _ev(turn: int, start: int) -> list[dict[str, Any]]:
    return [{"turn": turn, "quote": "x", "start": start, "end": start + 1}]


def _topo_ir() -> dict[str, Any]:
    """Elements listed AGAINST dependency order; evidence offsets decide ties."""
    return {
        "ir_version": "2.0",
        "sources": [
            {"id": "src_b", "acquire": "upload", "evidence": _ev(0, 40)},
            {"id": "src_a", "acquire": "upload", "evidence": _ev(0, 5)},
        ],
        "steps": [
            {"id": "stp_recon", "kind": "reconcile", "inputs": ["stp_clean", "src_b"],
             "reconcile": {"keys": ["Mã"], "compare_fields": ["Tiền"]}, "evidence": _ev(1, 0)},
            {"id": "stp_clean", "kind": "clean", "inputs": ["src_a"], "evidence": _ev(0, 20)},
        ],
        "outputs": [{"id": "out_r", "name": "Báo cáo", "format": "xlsx", "input": "stp_recon",
                     "evidence": _ev(0, 1)}],
        "notifications": [
            {"id": "ntf_end", "channel": "email", "evidence": _ev(0, 0)},
            {"id": "ntf_after", "channel": "email", "after": "stp_clean", "evidence": _ev(0, 30)},
        ],
        "approvals": [{"id": "apr_x", "intent": "approve", "before_step": "out_r",
                       "evidence": _ev(0, 2)}],
        "params": [], "questions": [],
    }


def _letters(ir: dict[str, Any]) -> dict[str, str]:
    return {el["id"]: el["letter"] for sec in ("sources", "steps", "outputs", "notifications")
            for el in ir[sec]}


def test_skill_order_is_topological_with_evidence_tie_break():
    from services.runtime.ai.process_ir.assemble import skill_order

    # src_a (0,5) < stp_clean (0,20) < ntf_after (0,30) < src_b (0,40) < stp_recon < out_r;
    # ntf_end has no `after` ⇒ end of flow, last despite the earliest evidence.
    assert skill_order(_topo_ir()) == ["src_a", "stp_clean", "ntf_after", "src_b",
                                       "stp_recon", "out_r", "ntf_end"]


def test_upgrade_2_0_assigns_letters_in_skill_order(process_validator):
    from services.runtime.ai.process_ir.assemble import upgrade_ir

    src = _topo_ir()
    before = copy.deepcopy(src)
    up = upgrade_ir(src)
    assert src == before  # pure: the input is not mutated
    assert up["ir_version"] == "2.1"
    assert _letters(up) == {"src_a": "A", "stp_clean": "B", "ntf_after": "C", "src_b": "D",
                            "stp_recon": "E", "out_r": "F", "ntf_end": "G"}
    assert "letter" not in up["approvals"][0]  # not a skill
    assert not [el for sec in ("sources", "steps", "outputs", "notifications")
                for el in up[sec] if "review" in el]  # review is never invented
    assert _errors(process_validator, up) == []


def test_upgrade_is_idempotent_and_keeps_existing_letters():
    from services.runtime.ai.process_ir.assemble import upgrade_ir

    once = upgrade_ir(_topo_ir())
    assert upgrade_ir(once) == once
    partial = copy.deepcopy(once)
    partial["ir_version"] = "2.1"
    partial["steps"][1]["letter"] = "K"   # stp_clean keeps K
    del partial["sources"][1]["letter"]  # src_a gets the next free letter after K
    del partial["notifications"][0]["letter"]
    out = _letters(upgrade_ir(partial))
    assert out["stp_clean"] == "K" and out["src_a"] == "L" and out["ntf_end"] == "M"
    assert out["src_b"] == "D"


@pytest.mark.parametrize("version", ["1.0", "3.0", None, 2.0])
def test_upgrade_refuses_unknown_version(version):
    from services.runtime.ai.process_ir.assemble import upgrade_ir
    from services.runtime.ai.process_ir.validate import IrInvalidError

    ir = _topo_ir()
    ir["ir_version"] = version
    with pytest.raises(IrInvalidError):
        upgrade_ir(ir)


def test_upgrade_never_loops_on_a_cycle():
    from services.runtime.ai.process_ir.assemble import skill_order

    ir = _topo_ir()
    ir["steps"][1]["inputs"] = ["stp_recon"]  # stp_clean ↔ stp_recon
    order = skill_order(ir)
    assert sorted(order) == sorted(_letters_ids(ir)) and len(order) == len(set(order))


def _letters_ids(ir: dict[str, Any]) -> list[str]:
    return [el["id"] for sec in ("sources", "steps", "outputs", "notifications") for el in ir[sec]]


@pytest.mark.parametrize(("index", "letter"), [(0, "A"), (25, "Z"), (26, "AA"), (27, "AB"),
                                               (51, "AZ"), (52, "BA"), (701, "ZZ"), (702, "AAA")])
def test_skill_letters_are_spreadsheet_columns(index, letter):
    from services.runtime.ai.process_ir.assemble import letter_index, skill_letter

    assert skill_letter(index) == letter and letter_index(letter) == index


def test_ir_version_is_required(process_validator):
    ir = _valid_ir()
    del ir["ir_version"]
    assert _errors(process_validator, ir)


@pytest.mark.parametrize(
    ("section", "index"),
    [("sources", 0), ("steps", 0), ("outputs", 0), ("notifications", 0),
     ("approvals", 0), ("params", 0)],
)
@pytest.mark.parametrize("mutation", ["missing", "empty"])
def test_element_without_evidence_is_rejected(process_validator, section, index, mutation):
    ir = _valid_ir()
    if mutation == "missing":
        del ir[section][index]["evidence"]
    else:
        ir[section][index]["evidence"] = []
    assert _errors(process_validator, ir), f"{section}[{index}] evidence {mutation} accepted"


@pytest.mark.parametrize("where", ["root", "step", "rule"])
@pytest.mark.parametrize("field", ["nodes", "edges"])
def test_nodes_or_edges_are_rejected_anywhere(process_validator, where, field):
    ir = _valid_ir()
    target = {"root": ir, "step": ir["steps"][0], "rule": ir["steps"][0]["rule"]}[where]
    target[field] = []
    assert _errors(process_validator, ir)


@pytest.mark.parametrize(
    "evidence",
    [
        {"turn": 0},                                    # no quote
        {"turn": 0, "quote": ""},                       # empty quote
        {"turn": -1, "quote": "x"},                     # negative turn
        {"turn": 0, "quote": "x", "start": -2},         # negative offset
        {"turn": 0, "quote": "x", "span": [0, 1]},      # unknown key
        {"file": "a.xlsx", "row": 0},                   # cell without column
        {"turn": 0, "quote": "x", "file": "a.xlsx", "row": 0, "column": "A"},  # both shapes
    ],
)
def test_malformed_evidence_is_rejected(process_validator, evidence):
    ir = _valid_ir()
    ir["steps"][0]["evidence"] = [evidence]
    assert _errors(process_validator, ir)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("sources", 0, "id"), "orders"),                # missing src_ prefix
        (("sources", 0, "acquire"), "email"),            # closed enum
        (("steps", 0, "kind"), "transform"),             # closed enum
        (("steps", 0, "inputs"), []),                    # a step reads something
        (("approvals", 0, "intent"), "notify"),          # only approve is kept (D-9)
        (("outputs", 0, "format"), "pdf"),               # report executor writes xlsx/csv
        (("questions", 0, "reason"), "unknown"),         # D-6 enum
        (("steps", 1, "join", "how"), "cross"),
        (("steps", 2, "reconcile", "tolerance"), -1),
        (("params", 0, "param", "mode"), "sometimes"),   # RecordingParam via $ref
    ],
)
def test_out_of_contract_values_are_rejected(process_validator, path, value):
    ir = _valid_ir()
    node: Any = ir
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    assert _errors(process_validator, ir)


def test_question_requires_element_id(process_validator):
    ir = _valid_ir()
    del ir["questions"][0]["element_id"]
    assert _errors(process_validator, ir)


# ── Rule IR: accept / reject ────────────────────────────────────────────────


@pytest.mark.parametrize("rule", [HO02_RULE, HO10_RULE, ALL_NODES_RULE],
                         ids=["ho02_derive", "ho10_run_date", "all_nodes"])
def test_rule_ir_examples_are_valid(rule_validator, rule):
    assert _errors(rule_validator, rule) == []


@pytest.mark.parametrize(
    "step",
    [
        {"derive": {"as": "x", "expr": {"op": "sub", "args": [{"col": "a"}]}}},   # arith < 2 args
        {"derive": {"as": "x", "expr": {"fn": "clamp", "args": [{"lit": 1}, {"lit": 2}]}}},
        {"derive": {"as": "x", "expr": {"col": "a", "lit": 1}}},                   # two kinds
        {"derive": {"as": "x", "expr": {"run_date": False}}},
        {"derive": {"as": "x", "expr": {"run_date": True, "tz": "UTC"}}},          # closed
        {"derive": {"as": "x", "expr": {"date_add": {"x": {"run_date": True}, "days": 1.5}}}},
        {"derive": {"as": "x", "expr": {"if": {"cmp": "eq", "left": {"col": "a"},
                                               "right": {"lit": 1}}, "then": {"lit": 1}}}},
        {"derive": {"as": "x", "expr": {"expr": "a - 208"}}},                      # no free text
        {"keep_rows": {"cmp": "like", "left": {"col": "a"}, "right": {"lit": "x"}}},
        {"keep_rows": {"test": "is_empty", "arg": {"col": "a"}, "right": {"lit": 1}}},
        {"keep_rows": {"and": [{"test": "is_empty", "arg": {"col": "a"}}]}},       # and < 2
        {"keep_rows": {"predicate": "a > 1"}},
        {"keep_rows": {"test": "is_empty", "arg": {"col": "a"}},
         "drop_rows": {"test": "is_empty", "arg": {"col": "a"}}},                  # two steps
        {"select_columns": []},
        {"rename": [{"from": "a"}]},
        {"dedupe": {"keys": ["a"], "keep": "any"}},
        {"aggregate": {"group_by": ["a"], "measures": []}},
        {"aggregate": {"group_by": [], "measures": [{"col": "a", "fn": "median", "as": "m"}]}},
        {"normalize": {"column": "a"}},
        {"pivot": {"index": "a"}},                                                 # unknown kind
    ],
)
def test_malformed_rule_ir_is_rejected(rule_validator, step):
    assert _errors(rule_validator, {"steps": [step]})


def test_rule_ir_needs_at_least_one_step(rule_validator):
    assert _errors(rule_validator, {"steps": []})
    assert _errors(rule_validator, {})


def test_rule_inside_step_is_validated(process_validator):
    ir = _valid_ir()
    ir["steps"][0]["rule"] = {"steps": [{"keep_rows": {"predicate": "a > 1"}}]}
    assert _errors(process_validator, ir)


# ── generated client agrees with the schema (boundary: contract ↔ consumer) ─


@pytest.fixture(scope="module")
def generated():
    spec = importlib.util.spec_from_file_location("agentos_contracts_t0_schemas", GENERATED_PY)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_generated_python_client_round_trips_valid_ir(generated):
    ir = _valid_ir()
    model = generated.ProcessIr.model_validate(copy.deepcopy(ir))
    dumped = model.model_dump(mode="json", exclude_none=True, by_alias=True)
    assert dumped == ir


def test_generated_python_client_round_trips_ir_2_1(generated):
    ir = _ir_2_1()
    model = generated.ProcessIr.model_validate(copy.deepcopy(ir))
    assert model.model_dump(mode="json", exclude_none=True, by_alias=True) == ir
    from pydantic import ValidationError

    bad = _ir_2_1()
    bad["steps"][0]["review"]["state"] = "approved"
    with pytest.raises(ValidationError):
        generated.ProcessIr.model_validate(bad)


def test_generated_python_client_rejects_missing_evidence(generated):
    from pydantic import ValidationError

    ir = _valid_ir()
    del ir["steps"][0]["evidence"]
    with pytest.raises(ValidationError):
        generated.ProcessIr.model_validate(ir)
    ir = _valid_ir()
    ir["nodes"] = []
    with pytest.raises(ValidationError):
        generated.ProcessIr.model_validate(ir)


def test_generated_python_client_accepts_rule_examples(generated):
    for rule in (HO02_RULE, HO10_RULE, ALL_NODES_RULE):
        model = generated.RuleIr.model_validate(copy.deepcopy(rule))
        assert model.model_dump(mode="json", exclude_none=True, by_alias=True) == rule


# ── cowork-sheet-row-enrich O1b (R-15): a text column in an update_by_key template ──

@pytest.mark.parametrize("item, ok", [
    ({"header": "Tiêu đề", "from": "title", "kind": "text"}, True),
    ({"header": "Lượt thích", "from": "likes", "kind": "number"}, True),
    ({"header": "Lượt thích", "from": "likes"}, True),
    ({"header": "Tiêu đề", "from": "title", "kind": "date"}, False),
], ids=["text", "number", "no-kind", "unknown-kind"])
def test_template_set_item_kind(schemas, registry, item, ok):
    ref = {"$ref": schemas["process"]["$id"] + "#/$defs/ProcessIrTemplateSet"}
    errors = list(Draft202012Validator(ref, registry=registry).iter_errors(item))
    assert (errors == []) is ok, errors
