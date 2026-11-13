"""O-1a — a threshold the user says in words becomes a REAL check step, deterministically.

Spec: ``docs/specs/v3-stage3-unblock.html`` §Requirements O-1 / §Design O-1a / §Tasks T-1
(B approved 2026-10-18, question 1 = C). Gap report: ``docs/_handoff/v3-fix-teach-done.md``
§6 (G-5) — the user said "chỉ báo chênh lệch trên 1.000 đồng", the composer still emitted
``detect {"predicate": "expr: True"}``, the activate gate blocked NEEDS_REFINEMENT (rightly),
and the ONLY way out was the model rewriting the op by hand: 1 activation in 3 runs.

Four groups, each with a RED-WHEN-REMOVED test (rules §13.3.4) so none of them can regress:

1. **ngưỡng**  — the structured number reaches ``reconcile.tolerance``.
2. **rename**  — two files spelling the money column differently are bridged by the
   ``transform`` ``rename`` step the op registry already has, so the reconcile has something
   to compare (no new op, no new ``reconcile`` param).
3. **predicate** — the check step gets a predicate grounded in a column that really exists
   (``col['_match']``), so the activate gate stops refusing — and still refuses, unchanged,
   when the rule carries no structured threshold.
4. **produced_columns** — ``reconcile``'s outputs (``_match`` + the suffixed compare pairs)
   are modelled, so a step reading the reconciliation verdict is not FALSE-flagged
   COLUMN_NOT_IN_SAMPLE by a consumer that uses the primitive on its own.

Pure/deterministic throughout: no LLM, no I/O. The last test RUNS the real ops to prove the
number the user said actually changes which rows are reported (boundary trace, rules §8.5).
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.ai._job_analyzer_schema_parts import (
    BUSINESS_RULE_ITEM_SCHEMA,
    CHECK_COLUMN_ROLES,
    CHECK_OPS,
)
from services.runtime.ai._synth_params import (
    amount_diff_check,
    columns_after_op,
    detect_checks_from_rules,
    detect_predicate_from_rule,
    reconcile_rename_map,
    reconcile_tolerance,
    rule_check,
    synthesize_op_params,
)
from services.runtime.ai.intake_column_check import produced_columns
from services.runtime.ai.sample_source_binding import UploadedSample

# The real teach session of the failing E2E run (``ts_0de105de5edf``): two CSVs whose money
# column is spelled differently, which is why ``compare_fields`` came back empty.
BANK_COLUMNS = ("ref", "ngay", "dien_giai", "so_tien")
LEDGER_COLUMNS = ("ref", "ngay_ghi", "tai_khoan", "so_tien_ghi")
HEADERS = [list(BANK_COLUMNS), list(LEDGER_COLUMNS)]

AMOUNT_DIFF_RULE = {
    "id": "br_1", "condition": "chỉ báo chênh lệch trên 1.000 đồng",
    "action": "báo cáo", "priority": 1,
    "check": {"column_role": "amount_diff", "op": "gt", "value": 1000, "unit": "VNĐ"},
}
PROSE_ONLY_RULE = {
    "id": "br_1", "condition": "chỉ báo chênh lệch trên 1.000 đồng",
    "action": "báo cáo", "priority": 1,
}


def _analysis(rules: list[dict]) -> dict:
    """The teach-session analysis shape: two input files + one produced deliverable."""
    return {
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [
            {"name": "Sao kê ngân hàng", "type": "file", "role": "input",
             "description": "Tệp sao kê ngân hàng."},
            {"name": "Sổ kế toán nội bộ", "type": "file", "role": "input",
             "description": "Sổ kế toán nội bộ."},
            {"name": "Báo cáo chênh lệch", "type": "file", "role": "output",
             "description": "Báo cáo chênh lệch."},
        ],
        "business_rules": rules, "decision_points": [], "human_gates": [],
        "summary": "Đối soát sao kê ngân hàng với sổ kế toán nội bộ.",
        "detailed_operations": [
            {"kind": "reconcile", "description": "Đối soát hai nguồn", "source_br": ["br_1"]},
            {"kind": "detect", "description": "Kiểm tra chênh lệch", "source_br": ["br_1"]},
        ],
    }


def _samples() -> list[UploadedSample]:
    return [
        UploadedSample("upload_1", "sao-ke.csv", BANK_COLUMNS),
        UploadedSample("upload_2", "so-ke-toan.csv", LEDGER_COLUMNS),
    ]


def _compose(rules: list[dict]) -> dict:
    from services.runtime.ai.team_compose import compose_team_from_analysis

    result = compose_team_from_analysis(
        _analysis(rules), tenant_id="t1", name="đối soát", samples=_samples())
    assert result["ok"], result.get("issues")
    return result


def _ops(result: dict) -> list[tuple[str, dict]]:
    """``[(skill_id, op)]`` in chain order."""
    return [(spec["skill_id"], op) for spec in result["data"]["skill_specs"]
            for op in spec.get("operations") or []]


def _op_of_kind(result: dict, kind: str) -> dict:
    return next(op for _sid, op in _ops(result) if op.get("kind") == kind)


def _contract_codes(result: dict, known_columns: list[str]) -> list[str]:
    """The activate gate's codes for the composed team — the SAME pair the route calls."""
    from services.runtime.ai.contract_validator import contract_validate
    from services.runtime.ai.spec_workflow import build_workflow_definition

    definition = build_workflow_definition(
        result["data"]["current_graph"], result["data"]["skill_specs"],
        workflow_id="wf_t1", name="Đối soát", domain="finance")
    return sorted({issue["code"] for issue in
                   contract_validate(definition, known_columns=known_columns)})


KNOWN_COLUMNS = sorted(set(BANK_COLUMNS) | set(LEDGER_COLUMNS))


# ── 1. Tool schema: ONE business-rule item schema for both analysis writers ──────────

def test_both_analysis_writers_share_one_business_rule_item_schema():
    """``submit_analysis`` and the chat/refine ``submit_refined_analysis`` must express a
    rule the SAME way — the refiner's items were a bare ``object``, so a rule ADDED through
    chat (exactly the O-1 flow) had nowhere to put the number. Red when either tool falls
    back to its own item shape (the ``DATA_SOURCE_ITEM_SCHEMA`` lesson, G-4)."""
    from services.runtime.ai.analysis_refiner import _REFINE_TOOL
    from services.runtime.ai.job_analyzer import ANALYSIS_TOOL_SCHEMA

    analyze_item = ANALYSIS_TOOL_SCHEMA["input_schema"]["properties"]["business_rules"]["items"]
    refine_item = _REFINE_TOOL["input_schema"]["properties"]["analysis"]["properties"][
        "business_rules"]["items"]
    assert analyze_item is BUSINESS_RULE_ITEM_SCHEMA
    assert refine_item is BUSINESS_RULE_ITEM_SCHEMA
    check = BUSINESS_RULE_ITEM_SCHEMA["properties"]["check"]
    assert check["properties"]["column_role"]["enum"] == list(CHECK_COLUMN_ROLES)
    assert check["properties"]["op"]["enum"] == list(CHECK_OPS)
    # OPTIONAL: every analysis written before today omits it and must stay valid.
    assert "check" not in BUSINESS_RULE_ITEM_SCHEMA["required"]


def test_structured_check_is_validated_against_the_schema_enums():
    """``rule_check`` is the one reader; anything off-enum / non-numeric is ``None`` (the
    caller then keeps the scaffold) rather than a half-understood threshold."""
    assert rule_check(AMOUNT_DIFF_RULE) == {
        "column_role": "amount_diff", "op": "gt", "value": 1000.0}
    assert rule_check(PROSE_ONLY_RULE) is None
    assert rule_check({"check": {"column_role": "amount_diff", "op": ">", "value": 1}}) is None
    assert rule_check({"check": {"column_role": "colour", "op": "gt", "value": 1}}) is None
    assert rule_check({"check": {"column_role": "amount", "op": "gt", "value": "1000"}}) is None
    assert rule_check({"check": {"column_role": "amount", "op": "gt", "value": True}}) is None
    assert rule_check(None) is None and rule_check({"check": "gt 1000"}) is None


# ── 2. Group "ngưỡng" — the number reaches reconcile.tolerance ───────────────────────

def test_threshold_reaches_reconcile_tolerance():
    """RED WHEN REMOVED (group: ngưỡng). ``reconcile`` already means "a difference beyond
    ``tolerance`` is a mismatch" — the number the user said simply has to flow into it. Drop
    the structured read and ``tolerance`` falls back to 0, i.e. every rounding cent is
    reported and the user's rule is silently ignored."""
    params = synthesize_op_params(
        "reconcile", source_headers=HEADERS, business_rules=[AMOUNT_DIFF_RULE])
    assert params["tolerance"] == 1000
    assert synthesize_op_params(
        "reconcile", source_headers=HEADERS, business_rules=[PROSE_ONLY_RULE])["tolerance"] == 0


def test_gte_threshold_is_exact_not_off_by_a_boundary():
    """``abs(diff) > tolerance`` is strictly-greater, so ``gte 1000`` cannot be 1000 (a
    difference OF exactly 1000 must be reported). The largest float below it is exact."""
    assert reconcile_tolerance([
        {"check": {"column_role": "amount_diff", "op": "gt", "value": 1000}}]) == 1000
    gte = reconcile_tolerance([
        {"check": {"column_role": "amount_diff", "op": "gte", "value": 1000}}])
    assert gte < 1000 and 1000 - gte < 1e-9
    # 2.5 stays a float; a whole number is rendered whole (no 1000.0 in the step's form).
    assert reconcile_tolerance([
        {"check": {"column_role": "amount_diff", "op": "gt", "value": 2.5}}]) == 2.5


@pytest.mark.parametrize("op", ["lt", "lte", "eq", "ne"])
def test_a_non_tolerance_comparison_claims_no_tolerance(op):
    """Only "difference ABOVE x" has a tolerance reading. Anything else keeps 0 AND produces
    no predicate, so the activate gate keeps refusing instead of applying a wrong number."""
    rules = [{"check": {"column_role": "amount_diff", "op": op, "value": 1000}}]
    assert reconcile_tolerance(rules) == 0
    assert detect_checks_from_rules(rules, ["ref", "_match"]) == []


def test_two_rules_naming_different_differences_refuse_to_guess():
    """One reconcile has ONE tolerance, so two conflicting thresholds are ambiguous: refuse
    (scaffold + gate) rather than silently applying one of them."""
    conflicting = [
        {"check": {"column_role": "amount_diff", "op": "gt", "value": 1000}},
        {"check": {"column_role": "amount_diff", "op": "gt", "value": 5000}},
    ]
    assert amount_diff_check(conflicting) is None
    assert reconcile_tolerance(conflicting) == 0
    assert detect_checks_from_rules(conflicting, ["ref", "_match"]) == []
    # The same threshold stated twice is NOT a conflict.
    agreeing = [conflicting[0], dict(conflicting[0])]
    assert amount_diff_check(agreeing) == {
        "column_role": "amount_diff", "op": "gt", "value": 1000.0}


# ── 3. Group "rename" — bridge two spellings with the step the op registry already has ──

def test_differently_spelled_amount_columns_are_bridged_by_a_rename_step():
    """RED WHEN REMOVED (group: rename). ``so_tien`` vs ``so_tien_ghi``: nothing is comparable
    BY NAME, so the reconcile had ``compare_fields=[]`` and the tolerance applied to nothing.
    The bridge is a VISIBLE ``transform`` ``rename`` on the right source — reusing an existing
    op instead of giving ``reconcile`` a second way to say "compare these two"."""
    assert reconcile_rename_map(HEADERS, [AMOUNT_DIFF_RULE]) == {"so_tien_ghi": "so_tien"}

    result = _compose([AMOUNT_DIFF_RULE])
    chain = _ops(result)
    rename_ops = [(sid, op) for sid, op in chain
                  if op.get("kind") == "transform"
                  and any(r.get("type") == "rename" for r in op["params"].get("rules") or [])]
    assert len(rename_ops) == 1, [sid for sid, _ in chain]
    rename_id, rename_op = rename_ops[0]
    assert rename_op["params"]["rules"] == [{"type": "rename", "map": {"so_tien_ghi": "so_tien"}}]

    reconcile_op = _op_of_kind(result, "reconcile")
    assert reconcile_op["params"]["compare_fields"] == ["so_tien"]
    assert reconcile_op["params"]["tolerance"] == 1000
    # …and it reads the rename's OUTPUT, not the raw source (wiring, not just params).
    rename_out = next(spec["outputs"][0]["name"] for spec in result["data"]["skill_specs"]
                      if spec["skill_id"] == rename_id)
    assert reconcile_op["params"]["right_ref"] == rename_out
    reconcile_id = next(sid for sid, op in chain if op is reconcile_op)
    edges = {(e["source"], e["target"]) for e in result["data"]["current_graph"]["edges"]}
    assert (rename_id, reconcile_id) in edges, sorted(edges)


def test_no_threshold_means_no_bridge_and_the_honest_degrade_stands():
    """The bridge exists ONLY to make a stated threshold applicable (a tolerance with nothing
    to compare does nothing). Without one, the earlier deliberate answer stands — the
    reconcile reports present/missing and the user pairs the columns in the step's form — so
    no analysis written before today changes shape."""
    assert reconcile_rename_map(HEADERS, [PROSE_ONLY_RULE]) == {}
    assert reconcile_rename_map(HEADERS, None) == {}

    result = _compose([PROSE_ONLY_RULE])
    assert all(r.get("type") != "rename"
               for _sid, op in _ops(result) if op.get("kind") == "transform"
               for r in op["params"].get("rules") or [])
    assert _op_of_kind(result, "reconcile")["params"]["compare_fields"] == []


def test_a_bridge_is_never_emitted_when_it_would_be_ambiguous_or_fail_closed():
    """``{}`` whenever anything is unclear, and the emitted map NEVER targets a name the
    right side already has — the rename op is fail-closed on a duplicate target, so such a
    pair must not be produced in the first place."""
    rules = [AMOUNT_DIFF_RULE]
    # Already comparable by name ⇒ nothing to bridge (this is also why a shared target can
    # never reach the pairing step; the collision guard there is defence in depth).
    assert reconcile_rename_map([["ref", "so_tien"], ["ref", "so_tien"]], rules) == {}
    assert reconcile_rename_map([["ref", "so_tien", "so_du"],
                                 ["ref", "so_tien", "so_du_ghi"]], rules) == {}
    # No amount-looking column on one side / only one side sampled / nothing sampled.
    assert reconcile_rename_map([["ref", "ngay"], ["ref", "so_tien_ghi"]], rules) == {}
    assert reconcile_rename_map([list(BANK_COLUMNS)], rules) == {}
    assert reconcile_rename_map(None, rules) == {}
    # Ranked pairing when both sides carry several amount columns.
    assert reconcile_rename_map(
        [["ref", "so_tien", "so_du"], ["ref", "so_tien_ghi", "so_du_ghi"]], rules) == {
            "so_tien_ghi": "so_tien", "so_du_ghi": "so_du"}
    # Invariant across every shape above: a target is never a column the right side has.
    for left, right in (
        (["ref", "so_tien"], ["ref", "so_tien_ghi", "thanh_tien"]),
        (["ref", "so_tien", "phi"], ["ref", "phi", "so_tien_ghi"]),
        (["ref", "so_tien", "so_du"], ["ref", "so_tien_ghi"]),
    ):
        mapping = reconcile_rename_map([left, right], rules)
        assert set(mapping) <= set(right)
        assert not (set(mapping.values()) & set(right)), (left, right, mapping)


# ── 4. Group "predicate" — the check step names a column that really exists ──────────

def test_check_step_gets_a_grounded_predicate_and_activate_stops_refusing():
    """RED WHEN REMOVED (group: predicate). The whole point of O-1: with the threshold
    structured, the check step carries a REAL condition and the activate gate has nothing
    left to refuse. Drop the grounding and the op is back to ``expr: True`` ⇒
    ``NEEDS_REFINEMENT step:op_1_detect`` (the measured 1-in-3 activation)."""
    result = _compose([AMOUNT_DIFF_RULE])
    checks = _op_of_kind(result, "detect")["params"]["checks"]
    assert checks == [{"id": "chk_1", "predicate": "expr: col['_match'] != 'match'",
                       "severity": "warn"}]
    assert _contract_codes(result, KNOWN_COLUMNS) == []


def test_without_a_structured_check_the_gate_still_blocks_unchanged():
    """The fail-loud gate is never weakened — it is given a deterministic way to be
    satisfied. A prose-only rule keeps the scaffold and the SAME refusal as before."""
    result = _compose([PROSE_ONLY_RULE])
    assert _op_of_kind(result, "detect")["params"]["checks"] == [
        {"id": "chk_1", "predicate": "expr: True", "severity": "warn"}]
    assert _contract_codes(result, KNOWN_COLUMNS) == ["NEEDS_REFINEMENT"]


def test_the_generated_predicate_is_accepted_by_the_expression_engine():
    """A bare ``_match`` is REJECTED by the engine ("private/dunder name not allowed"), which
    is why the generated reference is always the ``col['…']`` form — the same form that works
    for a spaced/Vietnamese header and that the column gate reads back out."""
    from services.runtime.operations._predicate import strip_expr_prefix
    from services.runtime.specs.expr_engine import ExprError, check_bool_expr

    predicate = detect_predicate_from_rule(
        AMOUNT_DIFF_RULE, ["ref", "so_tien_left", "so_tien_right", "_match"])
    check_bool_expr(strip_expr_prefix(predicate))
    with pytest.raises(ExprError):
        check_bool_expr("_match != 'match'")

    from services.runtime.ai.intake_column_check import _identifiers_in_expr

    assert "_match" in _identifiers_in_expr(strip_expr_prefix(predicate))


def test_a_role_other_than_amount_diff_names_a_real_column():
    """``amount`` / ``count`` compare ONE column of the frame at hand, picked out of the real
    header (ranked, never invented) — spaced/Vietnamese headers included."""
    assert detect_predicate_from_rule(
        {"check": {"column_role": "amount", "op": "gte", "value": 5000000}},
        ["ref", "Số tiền", "ghi_chu"]) == "expr: col['Số tiền'] >= 5000000"
    assert detect_predicate_from_rule(
        {"check": {"column_role": "count", "op": "lt", "value": 2}},
        ["ref", "so_luong"]) == "expr: col['so_luong'] < 2"
    # The role's column is simply not there ⇒ no predicate (never a guess).
    assert detect_predicate_from_rule(
        {"check": {"column_role": "amount", "op": "gt", "value": 1}}, ["ref", "ngay"]) is None
    # ``date`` has no numeric reading, and an amount_diff needs the reconcile verdict column.
    assert detect_predicate_from_rule(
        {"check": {"column_role": "date", "op": "gt", "value": 3}}, ["ngay"]) is None
    assert detect_predicate_from_rule(AMOUNT_DIFF_RULE, ["ref", "so_tien"]) is None


def test_several_rules_become_several_checks_deduped_by_predicate():
    # A REAL reconcile output: a column both sides carry comes back as the suffixed pair
    # (``so_tien_left``/``so_tien_right``), a one-sided column keeps its bare name. Written
    # this way because an ``amount_diff`` reading now REQUIRES that the reconcile really
    # compared an amount (R-6) — a bare ``so_tien`` beside ``_match`` is a shape no reconcile
    # can emit.
    columns = ["ref", "so_tien_left", "so_tien_right", "so_luong", "_match"]
    rules = [
        AMOUNT_DIFF_RULE,
        {"check": {"column_role": "count", "op": "gt", "value": 5000}},
        {"check": {"column_role": "count", "op": "gt", "value": 5000}},  # same ⇒ one check
        # TD-0557: ``amount`` matches BOTH so_tien_left and so_tien_right — refused, no check.
        {"check": {"column_role": "amount", "op": "gt", "value": 5000}},
        PROSE_ONLY_RULE,
    ]
    assert [c["id"] for c in detect_checks_from_rules(rules, columns)] == ["chk_1", "chk_2"]
    assert [c["predicate"] for c in detect_checks_from_rules(rules, columns)] == [
        "expr: col['_match'] != 'match'", "expr: col['so_luong'] > 5000"]


def test_columns_after_op_states_the_reconcile_output_exactly():
    """The check step is grounded in the columns that really exist at ITS input, so an op
    whose reshape is not modelled yields ``None`` — an honest "cannot say" that falls back to
    the scaffold instead of naming a column that may be gone."""
    aligned = [list(BANK_COLUMNS), ["ref", "ngay_ghi", "tai_khoan", "so_tien"]]
    reconcile_op = {"kind": "reconcile", "params": {"key": ["ref"],
                                                    "compare_fields": ["so_tien"]}}
    after = columns_after_op(reconcile_op, aligned)
    assert after == ["ref", "ngay", "dien_giai", "so_tien_left", "ngay_ghi", "tai_khoan",
                     "so_tien_right", "_match"]
    assert columns_after_op({"kind": "transform", "params": {"rules": [
        {"type": "rename", "map": {"so_tien_ghi": "so_tien"}}]}}, [list(LEDGER_COLUMNS)]) == [
        "ref", "ngay_ghi", "tai_khoan", "so_tien"]
    assert columns_after_op({"kind": "detect", "params": {}}, aligned) is None
    assert columns_after_op({"kind": "aggregate", "params": {}}, aligned) is None
    assert columns_after_op(reconcile_op, []) is None


# ── 5. Group "produced_columns" — reconcile's outputs are modelled ───────────────────

def test_produced_columns_models_the_reconcile_outputs():
    """RED WHEN REMOVED (group: produced_columns). ``reconcile`` emits ``_match`` plus the
    ``_left``/``_right`` pair for every compare field, and a step downstream reads exactly
    those. Left unmodelled, the primitive credits NOTHING for a reconcile, so any consumer
    using it on its own (``intake_column_resolve``'s produced set, which keeps a produced
    name from being re-bound to a source column) treats the verdict column as a phantom.
    EXACT, not permissive: the names come from the op's own params."""
    produced = produced_columns({"kind": "reconcile", "params": {
        "key": ["ref"], "compare_fields": ["so_tien"], "tolerance": 1000}})
    assert produced == {"_match", "so_tien_left", "so_tien_right"}
    # A key is joined ON, so it keeps its bare name — no suffixed pair for it.
    assert produced_columns({"kind": "reconcile", "params": {
        "key": ["ref"], "compare_fields": ["ref"]}}) == {"_match"}
    # Intake-verb spelling (``op`` instead of ``kind``) and ``on`` as the key alias.
    assert produced_columns({"op": "reconcile", "params": {
        "on": ["ref"], "compare_fields": ["so_tien"]}}) == {
        "_match", "so_tien_left", "so_tien_right"}
    assert produced_columns({"kind": "reconcile", "params": {}}) == {"_match"}


def test_the_grounded_chain_is_not_flagged_as_a_phantom_column():
    """Boundary (reconcile → check step): the predicate references a column the reconcile
    PRODUCES, so the column-fidelity gate must stay silent while a genuine phantom still
    fails loud."""
    from services.runtime.ai.intake_column_check import unresolved_columns

    chain = [
        {"kind": "transform", "params": {"rules": [
            {"type": "rename", "map": {"so_tien_ghi": "so_tien"}}]}},
        {"kind": "reconcile", "params": {"key": ["ref"], "compare_fields": ["so_tien"],
                                         "tolerance": 1000}},
        {"kind": "transform", "params": {"rules": [
            {"type": "keep_rows", "predicate": "expr: col['_match'] != 'match'"}]}},
    ]
    assert unresolved_columns(chain, KNOWN_COLUMNS) == []
    phantom = chain + [{"kind": "transform", "params": {"rules": [
        {"type": "keep_rows", "predicate": "expr: col['khong_co_cot_nay'] != 0"}]}}]
    assert unresolved_columns(phantom, KNOWN_COLUMNS) == ["khong_co_cot_nay"]


# ── 6. Boundary trace — the number the user said changes which rows are reported ─────

def test_the_threshold_the_user_said_changes_the_reported_rows():
    """Trace one value (1000) across the whole seam with the REAL ops: the composed rename →
    reconcile → check step must report the 1.500 difference and NOT the 0,5 one. With the
    default tolerance of 0 (no structured check) both are reported — which is exactly the
    behaviour the user asked to change."""
    from services.runtime.operations import detect as detect_op
    from services.runtime.operations import reconcile as reconcile_op
    from services.runtime.operations import transform as transform_op
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    result = _compose([AMOUNT_DIFF_RULE])
    rename_params = next(op["params"] for _sid, op in _ops(result)
                         if op.get("kind") == "transform"
                         and any(r.get("type") == "rename"
                                 for r in op["params"].get("rules") or []))
    recon_params = {k: v for k, v in _op_of_kind(result, "reconcile")["params"].items()
                    if k not in ("left_ref", "right_ref")}
    detect_params = _op_of_kind(result, "detect")["params"]

    left = pd.DataFrame({"ref": ["A1", "A2", "A3"], "ngay": ["1", "2", "3"],
                         "dien_giai": ["x", "y", "z"], "so_tien": [1000, 5000, 7000]})
    right = pd.DataFrame({"ref": ["A1", "A2", "A3"], "ngay_ghi": ["1", "2", "3"],
                          "tai_khoan": ["t", "t", "t"],
                          "so_tien_ghi": [1000, 6500, 7000.5]})
    ctx = OpContext(expr=ExprEngine())

    async def reported(recon: dict) -> list[str]:
        aligned = await transform_op.execute(rename_params, right, ctx)
        merged = await reconcile_op.execute(recon, {"left": left, "right": aligned}, ctx)
        findings = await detect_op.execute(detect_params, merged, ctx)
        return [merged.loc[int(i), "ref"] for i in findings["row_index"]]

    # 1.500 > 1.000 ⇒ reported; 0,5 is within what the user called a match ⇒ not.
    assert asyncio.run(reported(recon_params)) == ["A2"]
    assert asyncio.run(reported({**recon_params, "tolerance": 0})) == ["A2", "A3"]
