"""The ``detect`` step's columns + values go through the column gate (TD-0546).

Spec: ``docs/specs/v3-stage3-unblock.html`` (B approved 2026-10-18) — the Validation hole the
REAL O-1 E2E run exposed. Evidence, session ``ts_45bb979435d7`` on the cluster: the composer
built the chain correctly (``rename so_tien_ghi→so_tien`` → ``reconcile tolerance=1000
compare_fields=['so_tien']``), the user then said *"sửa bước kiểm tra: đánh dấu dòng
abs(so_tien - so_tien_ghi) > 1000 hoặc chỉ có ở một bên"*, and the model wrote

    expr: abs(so_tien - so_tien_ghi) > 1000 or col['_match'] == 'none'

``'none'`` is not a value ``_match`` can EVER hold (``operations/reconcile.py`` emits
``match`` / ``mismatch`` / ``missing_left`` / ``missing_right``). The contract gate said
``ok``, the T-2 chat feedback repeated ``ok`` to the model, and the flow only failed at trial
— so the user could not activate. Root cause by layer: ``intake_column_check.
referenced_columns`` did not cover kind ``detect`` AT ALL, so no check-step column or value
was ever judged.

Four groups, each RED WHEN THE FIX IS REVERTED (rules §13.3.4):

1. **refs** — ``referenced_columns`` extracts a ``detect`` check's predicate identifiers and
   structured ``conditions[].column``, through the SAME parser the filter op uses.
2. **gate** — a phantom column in a check predicate becomes a blocking COLUMN_NOT_IN_SAMPLE
   at the DETECT op's ``where``; a correct ``col['_match'] != 'match'`` after a reconcile
   stays clean (no false block).
3. **vocabulary** — a comparison against a value the column can never hold is reported with
   the real values, and the vocabulary is PINNED to the real ``reconcile`` op's output.
4. **impact** — every builtin usecase team and both synthesizer scaffolds go through the
   gate unchanged (a correct flow is never blocked).

Pure/deterministic: no LLM, no cluster. The vocabulary test RUNS the real ``reconcile`` op
(boundary trace, rules §8.5) so the duplicated constant cannot drift silently.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.ai._intake_column_refs import (
    CLOSED_VALUE_DOMAINS,
    RECONCILE_MATCH_VALUES,
    closed_domain_violations,
    detect_check_columns,
    op_predicate_exprs,
)
from services.runtime.ai.contract_validator import (
    CODE_COLUMN_NOT_IN_SAMPLE,
    contract_validate,
)
from services.runtime.ai.intake_column_check import produced_columns, referenced_columns
from services.runtime.ai.intake_column_thread import unresolved_columns

# The REAL session's two headers (``ts_45bb979435d7``): the money column is spelled
# differently in each file, which is why the composer inserted the rename step.
BANK_COLUMNS = ["ref", "ngay", "dien_giai", "so_tien"]
LEDGER_COLUMNS = ["ref", "ngay_ghi", "tai_khoan", "so_tien_ghi"]
SESSION_COLUMNS = BANK_COLUMNS + LEDGER_COLUMNS

#: The predicate the model actually wrote in that session.
SESSION_PREDICATE = "expr: abs(so_tien - so_tien_ghi) > 1000 or col['_match'] == 'none'"
#: What the deterministic composer emits for the same rule (``_synth_params``) — the shape
#: the gate must leave ALONE.
GROUNDED_PREDICATE = "expr: col['_match'] != 'match'"


def _detect_op(checks: list[dict], op_id: str = "op_detect") -> dict:
    return {"id": op_id, "kind": "detect", "input_ref": "recon", "params": {"checks": checks}}


def _step(step_id: str, ops: list[dict]) -> dict:
    """One workflow step in the shape the contract gate walks
    (``step.config.skill_spec.operations``)."""
    return {
        "id": step_id, "type": "skill",
        "config": {"skill_spec": {
            "skill_id": step_id, "operations": ops, "inputs": [], "outputs": [],
            "acceptance_criteria": [], "version": 1,
        }},
    }


def _session_definition(checks: list[dict]) -> dict:
    """The ts_45bb979435d7 chain: rename → reconcile → detect (the check step the user
    edited by words)."""
    return {
        "name": "doi-soat-ngan-hang",
        "steps": [
            _step("rename_ledger", [{
                "id": "op_rename", "kind": "transform", "input_ref": "ledger",
                "params": {"rules": [{"type": "rename", "map": {"so_tien_ghi": "so_tien"}}]},
            }]),
            _step("reconcile_two", [{
                "id": "op_recon", "kind": "reconcile",
                "left_ref": "bank", "right_ref": "rename_ledger",
                "params": {"key": ["ref"], "compare_fields": ["so_tien"], "tolerance": 1000},
            }]),
            _step("check_diff", [_detect_op(checks)]),
        ],
        "edges": [
            {"source": "rename_ledger", "target": "reconcile_two"},
            {"source": "reconcile_two", "target": "check_diff"},
        ],
    }


def _column_issues(definition: dict, known: list[str] | None = None) -> list[dict]:
    """The gate's COLUMN_NOT_IN_SAMPLE issues. ``known=None`` uses the session's two
    headers; an EMPTY list is meaningful and kept (no sampled header ⇒ the gate defers),
    so it must never fall back."""
    columns = SESSION_COLUMNS if known is None else known
    return [
        i for i in contract_validate(definition, known_columns=columns)
        if i["code"] == CODE_COLUMN_NOT_IN_SAMPLE
    ]


# ── 1. refs — a detect check's columns are extracted at all ───────────────────────────
# RED WHEN REVERTED: without the ``detect`` branch in ``referenced_columns`` every
# assertion here collapses to the empty set (which is exactly how the session slipped out).


class TestDetectCheckRefs:
    def test_predicate_identifiers_are_extracted(self):
        """Bare names AND ``col['…']`` subscripts inside a check predicate are refs."""
        refs = referenced_columns(_detect_op([
            {"id": "c1", "predicate": SESSION_PREDICATE, "severity": "error"},
        ]))
        assert refs == {"so_tien", "so_tien_ghi", "_match"}

    def test_structured_conditions_column_is_extracted(self):
        """The no-predicate guided shape (``conditions[].column``) counts too — the lane
        ``_intake_build_checks`` emits."""
        refs = referenced_columns(_detect_op([
            {"id": "C1", "reason": "giờ vượt mức", "severity": "error", "match": "all",
             "conditions": [{"column": "so_gio", "op": "gt", "value": 12},
                            {"column": "ma_nv", "op": "is_null"}]},
        ]))
        assert refs == {"so_gio", "ma_nv"}

    def test_metadata_is_not_a_column(self):
        """``id`` / ``severity`` / ``reason`` / ``emit`` are not column references."""
        refs = referenced_columns({
            "id": "op", "kind": "detect",
            "params": {"emit": "exceptions", "checks": [
                {"id": "chk_1", "reason": "lý do", "severity": "warn",
                 "predicate": "expr: True"},
            ]},
        })
        assert refs == set()

    def test_same_parser_as_the_filter_predicate(self):
        """ONE parser, not a second one (rules §13.1.3): the same expression yields the same
        refs whether it sits on a filter op or inside a detect check."""
        expr = "expr: col['Ký hiệu HĐ'] != null and so_tien > 1000"
        as_filter = referenced_columns({"op": "filter", "params": {"predicate": expr}})
        as_check = referenced_columns(_detect_op([
            {"id": "c1", "predicate": expr, "severity": "error"}]))
        assert as_check == as_filter == {"Ký hiệu HĐ", "so_tien"}

    def test_malformed_check_contributes_nothing_and_never_raises(self):
        assert detect_check_columns({"checks": ["nonsense", None, 7]}) == set()
        assert detect_check_columns({}) == set()
        assert detect_check_columns({"checks": [{"id": "c", "predicate": "expr: a &"}]}) == set()

    def test_detect_reports_findings_not_input_columns(self):
        """``detect`` emits a findings table, so it must not CREDIT its input columns as
        produced — otherwise a later phantom ref would be laundered through it."""
        assert produced_columns(_detect_op([
            {"id": "c1", "predicate": "expr: x > 1", "severity": "warn"}])) == set()


# ── 2. gate — the chain-level verdict the activate gate and the T-2 feedback read ─────


class TestDetectColumnGate:
    def test_phantom_column_in_a_check_blocks_at_the_detect_op(self):
        """A check predicate naming a column NO step supplies is a blocking
        COLUMN_NOT_IN_SAMPLE whose ``where`` points at the detect op (so the model knows
        which step to repair). RED WHEN REVERTED."""
        issues = _column_issues(_session_definition([
            {"id": "c1", "predicate": "expr: col['so_tien_sai'] > 1000", "severity": "error"},
        ]))
        assert len(issues) == 1
        assert issues[0]["where"] == "step:check_diff:op:op_detect"
        assert issues[0]["severity"] == "error"
        assert "so_tien_sai" in issues[0]["detail"]

    def test_message_names_the_column_the_nearest_match_and_what_is_available(self):
        """The friendly message must be ACTIONABLE: the static per-code line only said
        "chọn lại đúng tên cột thật", which tells neither the user nor the model WHICH name.
        The T-2 feedback forwards ``message`` only (``_chat_contract_feedback._shape``)."""
        message = _column_issues(_session_definition([
            {"id": "c1", "predicate": "expr: so_tien_sai > 1000", "severity": "error"},
        ]))[0]["message"]
        assert "so_tien_sai" in message
        assert "Có phải ý bạn là" in message and "so_tien_ghi" in message  # difflib hint
        assert "Các cột có ở bước này" in message
        assert "_match" in message  # the reconcile output IS offered as a real choice

    def test_structured_condition_column_blocks_too(self):
        issues = _column_issues(_session_definition([
            {"id": "C1", "severity": "error", "match": "all",
             "conditions": [{"column": "cot_khong_ton_tai", "op": "gt", "value": 1}]},
        ]))
        assert len(issues) == 1
        assert "cot_khong_ton_tai" in issues[0]["detail"]

    def test_grounded_predicate_after_a_reconcile_is_not_blocked(self):
        """NO FALSE BLOCK: ``_match`` is produced by the upstream reconcile, so the
        deterministic predicate the composer emits must pass clean — otherwise the fix
        would just swap one gate refusal for another (spec §Design, boundary row
        reconcile→detect)."""
        assert _column_issues(_session_definition([
            {"id": "c1", "predicate": GROUNDED_PREDICATE, "severity": "error"},
        ])) == []

    def test_suffixed_reconcile_outputs_are_not_blocked(self):
        """The ``<field>_left``/``_right`` pair the outer join produces is referenceable."""
        assert _column_issues(_session_definition([
            {"id": "c1", "severity": "error", "predicate":
             "expr: abs(col['so_tien_left'] - col['so_tien_right']) > 1000"},
        ])) == []

    def test_unknown_header_still_defers(self):
        """Without a sampled header the gate cannot judge — the documented
        defer-to-dry-run stance is unchanged."""
        definition = _session_definition([
            {"id": "c1", "predicate": "expr: col['so_tien_sai'] > 1", "severity": "error"}])
        assert [i for i in contract_validate(definition) if i["code"] == CODE_COLUMN_NOT_IN_SAMPLE] == []

    def test_readiness_lane_sees_the_same_refs(self):
        """``unresolved_columns`` (the /confirm readiness lane) threads the SAME primitives,
        so the two gates cannot disagree about a check step."""
        transforms = [
            {"op": "reconcile", "params": {"key": ["ref"], "compare_fields": ["so_tien"]}},
            {"op": "detect", "params": {"checks": [
                {"id": "c1", "predicate": "expr: _match != 'match' or phantom_col > 0"}]}},
        ]
        assert unresolved_columns(transforms, SESSION_COLUMNS) == ["phantom_col"]


# ── 3. vocabulary — a value the column can NEVER hold is silently wrong ───────────────


class TestClosedValueDomain:
    def test_session_predicate_reports_the_impossible_value(self):
        """The ts_45bb979435d7 shape: ``col['_match'] == 'none'`` parses, runs, and matches
        NOTHING — the check reports no row and the flow looks healthy. It must block, naming
        the real values. RED WHEN REVERTED."""
        issues = _column_issues(_session_definition([
            {"id": "c1", "predicate": SESSION_PREDICATE, "severity": "error"},
        ]))
        assert len(issues) == 1
        issue = issues[0]
        assert issue["where"] == "step:check_diff:op:op_detect"
        assert "'none'" in issue["detail"]
        for value in RECONCILE_MATCH_VALUES:
            assert value in issue["message"]
        assert "“_match”" in issue["message"] and "“none”" in issue["message"]

    def test_real_values_are_accepted(self):
        for value in RECONCILE_MATCH_VALUES:
            assert _column_issues(_session_definition([
                {"id": "c1", "predicate": f"expr: col['_match'] == '{value}'",
                 "severity": "error"},
            ])) == [], value

    @pytest.mark.parametrize("expr, expected", [
        ("expr: col['_match'] == 'none'", ["none"]),
        ("expr: _match != 'nope'", ["nope"]),
        ("expr: 'none' == col['_match']", ["none"]),            # reversed operands
        ("expr: _match in ('missing_left', 'none')", ["none"]),  # membership, mixed
        ("expr: _match not in ['bogus']", ["bogus"]),
        ("expr: col['_match'] != 'match'", []),
        ("expr: _match in ('missing_left', 'missing_right')", []),
        ("expr: col['_match'] != col['other']", []),   # column vs column — nothing to judge
        ("expr: _match > 'match'", []),                # ordering carries no vocabulary
        ("expr: other_col == 'none'", []),             # open-domain column is never judged
        ("expr: _match ==", []),                       # malformed — never raises
    ])
    def test_violation_detector(self, expr, expected):
        assert [lit for _c, lit, _a in closed_domain_violations(expr)] == expected

    def test_only_judged_when_a_reconcile_produced_the_column(self):
        """A column named ``_match`` that merely appears in the USER's header has an OPEN
        domain — the harness only knows the vocabulary of a column a reconcile PRODUCED, so
        a chain without one is never judged (no false positive on customer data)."""
        no_reconcile = {
            "name": "x",
            "steps": [_step("check_only", [_detect_op([
                {"id": "c1", "predicate": "expr: col['_match'] == 'none'",
                 "severity": "error"}])])],
            "edges": [],
        }
        assert _column_issues(no_reconcile, known=["ref", "_match"]) == []

    def test_predicate_sources_cover_every_shape_that_carries_one(self):
        """The reading side: a detect check, a filter predicate and a lowered transform
        rule all expose their expression, so the value check is kind-agnostic."""
        assert op_predicate_exprs(_detect_op([
            {"id": "c1", "predicate": "expr: a"}, {"id": "c2", "predicate": "expr: b"},
        ])) == ["expr: a", "expr: b"]
        assert op_predicate_exprs({"op": "filter", "params": {"predicate": "expr: c"}}) == ["expr: c"]
        assert op_predicate_exprs({"kind": "transform", "params": {"rules": [
            {"type": "keep_rows", "predicate": "expr: d"}, {"type": "dedupe"}]}}) == ["expr: d"]
        assert op_predicate_exprs({}) == [] and op_predicate_exprs(None) == []

    def test_vocabulary_matches_the_REAL_reconcile_operation(self):
        """PIN the duplicated constant to the op itself (rules §6.4): the leaf cannot import
        ``operations/reconcile`` (it would pull pandas + register the op), so the real op is
        RUN here over a frame engineered to produce all four statuses. A drift in
        ``reconcile._status`` fails loud HERE instead of silently de-tuning the gate."""
        from services.runtime.operations import reconcile as reconcile_op
        from services.runtime.operations.base import OpContext
        from services.runtime.specs.expr_engine import ExprEngine

        left = pd.DataFrame({
            "ref": ["A", "B", "D"],            # D = left only  → missing_right
            "so_tien": [100, 100, 300],        # B differs      → mismatch
        })
        right = pd.DataFrame({
            "ref": ["A", "B", "C"],            # C = right only → missing_left
            "so_tien": [100, 999, 500],        # A equal        → match
        })
        merged = asyncio.run(reconcile_op.execute(
            {"key": ["ref"], "compare_fields": ["so_tien"], "tolerance": 0},
            {"left": left, "right": right},
            OpContext(expr=ExprEngine()),
        ))
        assert set(merged["_match"]) == set(RECONCILE_MATCH_VALUES)
        assert set(CLOSED_VALUE_DOMAINS) == {"_match"}
        # The suffixed pair the gate credits downstream is really there.
        assert {"so_tien_left", "so_tien_right"} <= set(merged.columns)


# ── 5. boundary trace — what the MODEL actually receives in the same turn ─────────────
# rules §8.5: read both sides and trace ONE value across the seam. The seam here is
# gate → T-2 chat feedback: ``_teams_contract._summarize_contract_issues`` decides what
# BLOCKS (by code), and ``_chat_contract_feedback._shape`` forwards ``code`` + ``where`` +
# ``message`` ONLY. A finding that is non-blocking, or whose message is the static per-code
# line, teaches the model nothing — which is how ts_45bb979435d7 looped.

#: The session chain built by the REAL activate-path builder, so the trace runs on a
#: structurally VALID definition (no orphan/ref noise) and the blocking count is honest.
_SESSION_SPECS = [
    {"skill_id": "rename_ledger", "name": "Chuẩn hoá sổ kế toán", "skill_type": "transform",
     "mission": "Đổi tên cột tiền cho khớp hai nguồn.",
     "inputs": [{"name": "so_ke_toan", "type": "table", "source": "upload"}],
     "outputs": [{"name": "ledger_renamed", "type": "table"}],
     "operations": [{"id": "ledger_renamed", "kind": "transform", "input_ref": "so_ke_toan",
                     "params": {"rules": [
                         {"type": "rename", "map": {"so_tien_ghi": "so_tien"}}]}}],
     "acceptance_criteria": [], "version": 1},
    {"skill_id": "reconcile_two", "name": "Đối soát hai nguồn", "skill_type": "reconcile",
     "mission": "Đối soát sao kê với sổ kế toán.",
     "inputs": [{"name": "sao_ke", "type": "table", "source": "upload"},
                {"name": "ledger_renamed", "type": "table", "source": "skill"}],
     "outputs": [{"name": "recon_out", "type": "table"}],
     "operations": [{"id": "recon_out", "kind": "reconcile", "params": {
         "left_ref": "sao_ke", "right_ref": "ledger_renamed",
         "key": ["ref"], "compare_fields": ["so_tien"], "tolerance": 1000}}],
     "acceptance_criteria": [], "version": 1},
    {"skill_id": "check_diff", "name": "Kiểm tra chênh lệch", "skill_type": "detect",
     "mission": "Đánh dấu dòng lệch quá mức.",
     "inputs": [{"name": "recon_out", "type": "table", "source": "skill"}],
     "outputs": [{"name": "findings", "type": "table"}],
     "operations": [{"id": "findings", "kind": "detect", "input_ref": "recon_out",
                     "params": {"checks": []}}],
     "acceptance_criteria": [], "version": 1},
]


def _built_session_definition(predicate: str) -> dict:
    """The session chain compiled by ``build_workflow_definition`` — the SAME builder the
    live activate path uses (so the steps/refs are byte-identical to a real draft)."""
    import copy

    from services.runtime.ai.spec_workflow import build_workflow_definition

    specs = copy.deepcopy(_SESSION_SPECS)
    specs[-1]["operations"][0]["params"]["checks"] = [
        {"id": "c1", "severity": "error", "predicate": predicate}]
    graph = {
        "nodes": [{"id": s["skill_id"], "type": s["skill_type"],
                   "data": {"label": s["name"]}} for s in specs],
        "edges": [{"source": "rename_ledger", "target": "reconcile_two"},
                  {"source": "reconcile_two", "target": "check_diff"}],
    }
    return build_workflow_definition(
        graph, specs, workflow_id="wf_detect_gate", name="Đối soát", domain="finance")


class TestTurnFeedbackBoundary:
    def test_session_predicate_reaches_the_model_as_the_only_blocker(self):
        """ts_45bb979435d7 reproduced on a VALID definition: exactly one blocking issue, at
        the detect op, and the Vietnamese sentence the model reads names the impossible
        value AND every real one. RED WHEN REVERTED (the gate said ``ok`` before)."""
        from services.api._teams_contract import _summarize_contract_issues
        from services.runtime.ai._chat_contract_feedback import _shape

        definition = _built_session_definition(SESSION_PREDICATE)
        summary = _summarize_contract_issues(
            contract_validate(definition, known_columns=SESSION_COLUMNS), definition)
        assert summary["ok"] is False
        assert summary["counts"]["by_code"] == {CODE_COLUMN_NOT_IN_SAMPLE: 1}

        shaped = _shape(summary)
        assert CODE_COLUMN_NOT_IN_SAMPLE in shaped["message_vi"]
        assert len(shaped["blocking"]) == 1
        blocker = shaped["blocking"][0]
        assert blocker["where"] == "step:check_diff:op:findings"
        assert "none" in blocker["message"]
        for value in RECONCILE_MATCH_VALUES:
            assert value in blocker["message"]

    def test_grounded_predicate_activates_clean(self):
        """The other half of the gate: the predicate the deterministic composer emits for the
        same rule leaves the draft ACTIVATABLE — the fix must unblock O-1, not move the
        wall."""
        from services.api._teams_contract import _summarize_contract_issues

        definition = _built_session_definition(GROUNDED_PREDICATE)
        summary = _summarize_contract_issues(
            contract_validate(definition, known_columns=SESSION_COLUMNS), definition)
        assert summary["ok"] is True, summary["blocking"]
        assert summary["counts"]["blocking"] == 0



# ── 4. impact — no correct flow that exists today starts failing ──────────────────────


class TestNoFalseBlockOnExistingFlows:
    def test_every_builtin_usecase_team_passes_the_gate(self):
        """All shipped teams, through the REAL gate, with their REAL embedded source
        columns: their detect predicates read upstream-produced columns, so turning the
        gate on must not block a single one."""
        from services.runtime.ai import builtin_usecase_teams as builtin
        from services.runtime.ai.builtin_usecase_teams import build_team_definition

        checked_detect_ops = 0
        for team in builtin._USECASE_TEAMS:
            definition = build_team_definition(
                team["graph"], team["skill_specs"], workflow_id=team["workflow_id"],
                name=team["name"], domain=team["domain"],
                fetch_snapshots=team["fetch_snapshots"],
                extra_steps=team.get("extra_steps"))
            columns: list[str] = []
            for ops in team["fetch_snapshots"].values():
                for records in ops.values():
                    for record in records or []:
                        columns.extend(k for k in record if k not in columns)
            checked_detect_ops += sum(
                1
                for step in definition["steps"]
                for op in (((step.get("config") or {}).get("skill_spec") or {})
                           .get("operations") or [])
                if str(op.get("kind") or "") == "detect"
            )
            assert _column_issues(definition, known=columns) == [], team["workflow_id"]
        # Guard the guard: if the teams ever stop carrying detect ops this test would pass
        # vacuously (the live count is 7 across the 5 data teams).
        assert checked_detect_ops >= 7

    def test_unrefined_scaffolds_contribute_no_column_refs(self):
        """The synthesizer's placeholders (``expr: True`` / ``expr: False``) must stay
        ref-free so NEEDS_REFINEMENT remains the ONE reason an unrefined chain is refused —
        a second, confusing COLUMN_NOT_IN_SAMPLE on the same step would be a regression."""
        from services.runtime.ai._synth_params import synthesize_op_params

        assert referenced_columns(
            {"kind": "detect", "params": synthesize_op_params("detect")}) == set()
        assert referenced_columns(_detect_op([
            {"id": "needs_detail", "predicate": "expr: False", "severity": "error"}])) == set()

    def test_intake_check_stage_refs_only_its_declared_columns(self):
        """The ``checks`` → exception-stage builder: the gate sees exactly the columns the
        user's rule names (so a typo fails loud early), nothing more."""
        from services.runtime.ai._intake_build_checks import build_checks_stage

        stage = build_checks_stage(
            [{"id": "C1", "reason": "giờ vượt mức", "severity": "error", "match": "all",
              "conditions": [{"column": "so_gio", "op": "gt", "value": 12}]}],
            "clean_out", "clean_step", approver_role="quản lý")
        detect_specs = [s for s in stage.specs if s.get("skill_type") == "detect"]
        assert detect_specs, "the checks stage must still build a detect skill"
        for spec in detect_specs:
            for op in spec["operations"]:
                assert referenced_columns(op) == {"so_gio"}
