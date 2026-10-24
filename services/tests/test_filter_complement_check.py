"""De Morgan complement-overlap guard — D1 detector + D2 fail-loud gate (generic tier).

Reproduces the run_bf63bb34b08a4aa1 / wf_1d6960f34564 SHAPE with small synthetic fixtures
(no real customer data): an analysis splits one shop-filtered source into TWO ``keep_rows``
filters reading the SAME input —

  ERROR/QC     : keep_rows match:any [(cost == null), (price == 0)]    → keeps error rows
  VALID/compute: keep_rows match:any [(price != 0), (cost != null)]    → INTENDED complement

VALID is the element-wise NEGATION of ERROR but uses match:any (OR). By De Morgan the
complement of (a OR b) is (¬a AND ¬b) — so VALID must be match:all. With match:any the two
branches OVERLAP, so a row with price=0 (but a non-null cost) leaks into the compute branch
and the cost is over-counted. Proves:

  D1  the negated PAIR is detected structurally (NEG_OP involution, order-insensitive),
      reading the SAME resolved input producer.
  D2  the both-match:any overlap FAILS LOUD at the contract gate + build + activate (both
      lanes funnel through build_workflow_definition → GRAPH_INVALID), with a humanized VI
      message naming the two steps.
  no-false-block  the CORRECT complement (valid match:all), a single-condition negation, two
      UNRELATED OR filters, negations over DIFFERENT inputs, and the A=all→B=any dual all
      PASS (the conservative detector never blocks a legitimate OR filter).

Architecture invariant honoured (rules.md §3, no per-case hardcode): the
fix is in the GENERIC ``filter_complement_check`` keyed on filter STRUCTURE; the Vietnamese
column names / null·0 values here are TEST fixtures only.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai.contract_validator import (
    CODE_FILTER_COMPLEMENT_OVERLAP,
    contract_validate,
)
from services.runtime.ai.filter_complement_check import (
    NEG_OP,
    filter_complement_issues,
    find_complement_overlaps,
    humanize_overlap,
    is_negated_pair,
    match_is_any,
    negate_op,
)
from services.runtime.ai.filter_complement_check import _canon_value  # type: ignore[attr-defined]

# ── The run_bf63 condition sets (VALID is element-wise negation of ERROR, reordered) ──
COST = "Tổng giá vốn trước VAT"
PRICE = "Giá bán trước VAT"

ERROR_CONDS = [
    {"column": COST, "op": "==", "value": "null"},
    {"column": PRICE, "op": "==", "value": "0"},
]
# Reordered (price first) to prove order-insensitivity; element-wise negation of ERROR.
VALID_CONDS = [
    {"column": PRICE, "op": "!=", "value": "0"},
    {"column": COST, "op": "!=", "value": "null"},
]
# Two UNRELATED OR filters (NOT a negated pair) — different values, no negation relation.
UNRELATED_A = [
    {"column": "Trạng thái", "op": "==", "value": "Hủy"},
    {"column": "Loại", "op": "==", "value": "X"},
]
UNRELATED_B = [
    {"column": "Trạng thái", "op": "==", "value": "Treo"},
    {"column": "Loại", "op": "==", "value": "Y"},
]


# ── D1 pure helpers: NEG_OP / canon / is_negated_pair ─────────────────────────────


class TestNegOpInvolution:
    def test_neg_op_is_an_involution(self):
        for op, neg in NEG_OP.items():
            assert negate_op(op) == neg
            assert NEG_OP[neg] == op, f"{op}↔{neg} not symmetric"

    @pytest.mark.parametrize("op,neg", [
        ("==", "!="), (">", "<="), (">=", "<"),
        ("in", "not_in"), ("is_null", "not_null"), ("contains", "not_contains"),
    ])
    def test_listed_pairs(self, op, neg):
        assert negate_op(op) == neg and negate_op(neg) == op

    def test_unknown_op_has_no_negation(self):
        assert negate_op("startswith") is None
        assert negate_op("between") is None
        assert negate_op("") is None


class TestCanonValue:
    @pytest.mark.parametrize("raw,expected", [
        (0, "0"), (0.0, "0"), ("0", "0"), ("0.0", "0"), (-3, "-3"),
        (None, "null"), ("null", "null"), ("NULL", "null"), ("None", "None"), ("nan", "nan"),
        (True, "true"), (False, "false"), ("true", "true"),
        ("Hủy", "Hủy"), ("2.5", "2.5"),
    ])
    def test_canon(self, raw, expected):
        assert _canon_value(raw) == expected


class TestMatchIsAny:
    @pytest.mark.parametrize("m", ["any", "or", "OR", "Bất kỳ", "bat ky"])
    def test_or_tokens(self, m):
        assert match_is_any(m) is True

    @pytest.mark.parametrize("m", ["all", "and", "", None, "ALL"])
    def test_and_or_absent(self, m):
        assert match_is_any(m) is False


class TestIsNegatedPair:
    def test_run_bf63_is_negated_pair_order_insensitive(self):
        assert is_negated_pair(ERROR_CONDS, VALID_CONDS) is True
        assert is_negated_pair(VALID_CONDS, ERROR_CONDS) is True  # symmetric

    def test_negation_holds_regardless_of_int_vs_str_value(self):
        a = [{"column": "p", "op": "==", "value": 0}, {"column": "c", "op": "==", "value": None}]
        b = [{"column": "c", "op": "!=", "value": "null"}, {"column": "p", "op": "!=", "value": "0"}]
        assert is_negated_pair(a, b) is True

    def test_not_a_pair_when_values_differ(self):
        assert is_negated_pair(UNRELATED_A, UNRELATED_B) is False

    def test_not_a_pair_when_cardinality_differs(self):
        assert is_negated_pair(ERROR_CONDS, VALID_CONDS[:1]) is False

    def test_not_a_pair_when_op_has_no_negation(self):
        a = [{"column": "n", "op": "startswith", "value": "x"},
             {"column": "p", "op": "==", "value": "0"}]
        b = [{"column": "n", "op": "startswith", "value": "x"},
             {"column": "p", "op": "!=", "value": "0"}]
        assert is_negated_pair(a, b) is False

    def test_predicate_only_filter_is_not_structurally_comparable(self):
        assert is_negated_pair(["expr: CL != 0"], ["expr: CL == 0"]) is False
        assert is_negated_pair([], []) is False


# ── step/definition fixtures (built WorkflowDefinition shape) ─────────────────────


def _filter_step(step_id, conditions, match, *, input_name="raw", title=None,
                 depends_on=("src",), rule_type="keep_rows", extra_rules=None):
    """One built ``keep_rows`` filter step reading ``input_name`` (wired to its producer)."""
    rule = {"type": rule_type, "conditions": conditions, "match": match}
    rules = [rule] + list(extra_rules or [])
    spec = {
        "skill_id": step_id, "name": title or step_id, "skill_type": "transform",
        "mission": f"Bước lọc {step_id}.",
        "inputs": [{"name": input_name, "type": "table", "source": "skill"}],
        "outputs": [{"name": f"{step_id}_out", "type": "table"}],
        "operations": [{
            "id": f"op_{step_id}", "kind": "transform", "input_ref": input_name,
            "params": {"rules": rules},
        }],
        "version": 1,
    }
    return {
        "id": step_id, "type": "ai_generated", "title": title or step_id,
        "inputs": {input_name: f"${{{input_name}}}"},
        "depends_on": list(depends_on),
        "config": {"skill_spec": spec},
    }


def _src_step(step_id="src", output="raw", label="An Nguồn"):
    """A source/producer step emitting ``output`` (so the filters' refs resolve cleanly)."""
    spec = {
        "skill_id": step_id, "name": label, "skill_type": "transform",
        "mission": "Nạp dữ liệu nguồn.",
        "inputs": [{"name": "upload", "type": "file", "source": "user"}],
        "outputs": [{"name": output, "type": "table"}],
        "operations": [{"id": f"op_load_{step_id}", "kind": "transform", "input_ref": "upload",
                        "params": {"rules": [{"type": "dedupe"}]}}],
        "version": 1,
    }
    return {
        "id": step_id, "type": "ai_generated", "title": label,
        "inputs": {"upload": "${upload}"},
        "config": {"skill_spec": spec},
    }


def _def(*filter_steps):
    """A WorkflowDefinition: src producing 'raw' + the given filter steps (fan-out)."""
    steps = [_src_step()] + list(filter_steps)
    edges = [{"source": "src", "target": s["id"]} for s in filter_steps]
    return {
        "steps": steps,
        "inputs": [{"name": "upload", "type": "file"}],
        "edges": edges,
        "nodes": [{"id": s["id"]} for s in steps],
    }


# ── D1+D2 detector: find_complement_overlaps ──────────────────────────────────────


class TestFindComplementOverlaps:
    def test_a_both_any_negated_same_input_fires(self):
        # (a) the run_bf63 shape: both match:any, negated, same input → exactly 1 overlap.
        steps = _def(
            _filter_step("qc", ERROR_CONDS, "any", title="Lọc dòng lỗi"),
            _filter_step("valid", VALID_CONDS, "any", title="Lọc dòng hợp lệ"),
        )["steps"]
        overlaps = find_complement_overlaps(steps)
        assert len(overlaps) == 1
        titles = {overlaps[0]["a"].title, overlaps[0]["b"].title}
        assert titles == {"Lọc dòng lỗi", "Lọc dòng hợp lệ"}

    def test_b_correct_complement_valid_all_passes(self):
        # (b) VALID uses match:all → the true De Morgan complement → no overlap.
        steps = _def(
            _filter_step("qc", ERROR_CONDS, "any"),
            _filter_step("valid", VALID_CONDS, "all"),
        )["steps"]
        assert find_complement_overlaps(steps) == []

    def test_c_unrelated_or_filters_not_blocked(self):
        # (c) two OR filters reading the same input but NOT a negated pair → no false-block.
        steps = _def(
            _filter_step("f1", UNRELATED_A, "any"),
            _filter_step("f2", UNRELATED_B, "any"),
        )["steps"]
        assert find_complement_overlaps(steps) == []

    def test_c_single_lone_or_filter_no_sibling_passes(self):
        # (c') a LONE OR keep_rows filter with NO sibling over its input is never a pair
        # (a group needs ≥2 branches) → a legitimate standalone OR filter is never blocked.
        steps = _def(_filter_step("solo", ERROR_CONDS, "any", title="Lọc một mình"))["steps"]
        assert find_complement_overlaps(steps) == []

    def test_d_dual_a_all_b_any_no_false_positive(self):
        # (d) the symmetric dual: A=all (a AND b), complement is B=any (¬a OR ¬b) → correct.
        steps = _def(
            _filter_step("a", ERROR_CONDS, "all"),
            _filter_step("b", VALID_CONDS, "any"),
        )["steps"]
        assert find_complement_overlaps(steps) == []

    def test_d_all_all_disjoint_not_flagged(self):
        # both match:all negations are DISJOINT (no over-count) → not the overlap defect.
        steps = _def(
            _filter_step("a", ERROR_CONDS, "all"),
            _filter_step("b", VALID_CONDS, "all"),
        )["steps"]
        assert find_complement_overlaps(steps) == []

    def test_single_condition_negation_is_perfect_complement(self):
        # one condition + its negation partition perfectly regardless of match → never fire.
        a = [{"column": PRICE, "op": "==", "value": "0"}]
        b = [{"column": PRICE, "op": "!=", "value": "0"}]
        steps = _def(
            _filter_step("a", a, "any"),
            _filter_step("b", b, "any"),
        )["steps"]
        assert find_complement_overlaps(steps) == []

    def test_negation_over_different_inputs_not_paired(self):
        # negated + both any, but reading DIFFERENT producers → not a partition of one set.
        s_err = _filter_step("qc", ERROR_CONDS, "any", input_name="raw")
        s_val = _filter_step("valid", VALID_CONDS, "any", input_name="other",
                             depends_on=("src2",))
        steps = [_src_step(), _src_step(step_id="src2", output="other", label="An Nguồn 2"),
                 s_err, s_val]
        assert find_complement_overlaps(steps) == []

    def test_drop_rows_branch_is_not_paired(self):
        # one branch is drop_rows (logical inverse) — out of scope, not paired.
        steps = _def(
            _filter_step("qc", ERROR_CONDS, "any", rule_type="drop_rows"),
            _filter_step("valid", VALID_CONDS, "any"),
        )["steps"]
        assert find_complement_overlaps(steps) == []

    def test_predicate_only_filter_skipped(self):
        # a predicate-string keep_rows (no structured conditions) cannot be compared → skip.
        s1 = _filter_step("qc", ERROR_CONDS, "any")
        s1["config"]["skill_spec"]["operations"][0]["params"] = {
            "rules": [{"type": "keep_rows", "predicate": "expr: col['x'] == 0"}]
        }
        steps = _def(_filter_step("valid", VALID_CONDS, "any"))["steps"] + [s1]
        assert find_complement_overlaps(steps) == []

    def test_multi_rule_op_not_paired(self):
        # an op with keep_rows + an extra rule is a composite — not a simple pairable filter.
        steps = _def(
            _filter_step("qc", ERROR_CONDS, "any", extra_rules=[{"type": "dedupe"}]),
            _filter_step("valid", VALID_CONDS, "any"),
        )["steps"]
        assert find_complement_overlaps(steps) == []

    def test_intra_skill_same_input_two_filters_fire(self):
        # two negated keep_rows ops in ONE skill reading the same declared input also overlap.
        spec = {
            "skill_id": "twin", "name": "An Đôi", "skill_type": "transform",
            "mission": "x",
            "inputs": [{"name": "raw", "type": "table", "source": "skill"}],
            "outputs": [{"name": "twin_out", "type": "table"}],
            "operations": [
                {"id": "op_err", "kind": "transform", "input_ref": "raw",
                 "params": {"rules": [{"type": "keep_rows", "conditions": ERROR_CONDS, "match": "any"}]}},
                {"id": "op_val", "kind": "transform", "input_ref": "raw",
                 "params": {"rules": [{"type": "keep_rows", "conditions": VALID_CONDS, "match": "any"}]}},
            ],
            "version": 1,
        }
        step = {"id": "twin", "type": "ai_generated", "title": "An Đôi",
                "inputs": {"raw": "${raw}"}, "depends_on": ["src"],
                "config": {"skill_spec": spec}}
        steps = [_src_step(), step]
        assert len(find_complement_overlaps(steps)) == 1


# ── filter_complement_issues (contract-gate wrapper) ──────────────────────────────


class TestFilterComplementIssues:
    def _make_issue(self, code, where, detail):
        return {"code": code, "severity": "error", "where": where,
                "message": "STATIC", "detail": detail}

    def test_issue_carries_dynamic_message_and_no_param_leak(self):
        steps = _def(
            _filter_step("qc", ERROR_CONDS, "any", title="Lọc dòng lỗi"),
            _filter_step("valid", VALID_CONDS, "any", title="Lọc dòng hợp lệ"),
        )["steps"]
        issues = filter_complement_issues(
            steps, make_issue=self._make_issue, code=CODE_FILTER_COMPLEMENT_OVERLAP)
        assert len(issues) == 1
        msg = issues[0]["message"]
        assert "Lọc dòng lỗi" in msg and "Lọc dòng hợp lệ" in msg
        assert "tất cả điều kiện" in msg  # the AND fix
        # No technical leak in the user-facing message.
        for leak in ("match", "keep_rows", "${", "input_ref", "op_"):
            assert leak not in msg
        # The technical detail DOES carry the structural specifics for devs.
        assert "match=any" in issues[0]["detail"]

    def test_humanize_overlap_names_both_titles(self):
        line = humanize_overlap("Bước A", "Bước B")
        assert "Bước A" in line and "Bước B" in line and "(AND)" in line


# ── D2 contract gate: contract_validate fires / passes ────────────────────────────


class TestContractGateOverlap:
    def test_fires_on_run_bf63_shape(self):
        definition = _def(
            _filter_step("qc", ERROR_CONDS, "any", title="Lọc dòng lỗi"),
            _filter_step("valid", VALID_CONDS, "any", title="Lọc dòng hợp lệ"),
        )
        issues = contract_validate(definition)
        overlap = [i for i in issues if i["code"] == CODE_FILTER_COMPLEMENT_OVERLAP]
        assert len(overlap) == 1, issues
        assert "tất cả điều kiện" in overlap[0]["message"]

    def test_passes_on_correct_complement(self):
        definition = _def(
            _filter_step("qc", ERROR_CONDS, "any"),
            _filter_step("valid", VALID_CONDS, "all"),
        )
        issues = contract_validate(definition)
        assert not any(i["code"] == CODE_FILTER_COMPLEMENT_OVERLAP for i in issues), issues

    def test_passes_on_unrelated_or_filters(self):
        definition = _def(
            _filter_step("f1", UNRELATED_A, "any"),
            _filter_step("f2", UNRELATED_B, "any"),
        )
        issues = contract_validate(definition)
        assert not any(i["code"] == CODE_FILTER_COMPLEMENT_OVERLAP for i in issues), issues


# ── build-hard + activate end-to-end (the shared chokepoint both lanes hit) ───────


def _team_graph_specs(match_valid):
    """A buildable 3-node team: src → (qc filter, valid filter), both reading src's output.
    ``match_valid`` is the valid/compute filter's match mode (any → overlap; all → ok)."""
    src = {
        "skill_id": "src", "name": "An Nguồn", "skill_type": "transform",
        "mission": "Nạp dữ liệu nguồn.",
        "inputs": [{"name": "upload", "type": "file", "source": "user"}],
        "outputs": [{"name": "raw", "type": "table"}],
        "operations": [{"id": "op_load", "kind": "transform", "input_ref": "upload",
                        "params": {"rules": [{"type": "dedupe"}]}}],
        "version": 1,
    }

    def _filter(skill_id, conds, match, label):
        return {
            "skill_id": skill_id, "name": label, "skill_type": "transform",
            "mission": f"Bước lọc {label}.",
            "inputs": [{"name": "raw", "type": "table", "source": "skill"}],
            "outputs": [{"name": f"{skill_id}_out", "type": "table"}],
            "operations": [{"id": f"op_{skill_id}", "kind": "transform", "input_ref": "raw",
                            "params": {"rules": [{"type": "keep_rows", "conditions": conds,
                                                  "match": match}]}}],
            "version": 1,
        }

    qc = _filter("qc", ERROR_CONDS, "any", "Lọc dòng lỗi")
    valid = _filter("valid", VALID_CONDS, match_valid, "Lọc dòng hợp lệ")
    graph = {
        "nodes": [{"id": "src", "data": {"label": "An Nguồn"}},
                  {"id": "qc", "data": {"label": "Lọc dòng lỗi"}},
                  {"id": "valid", "data": {"label": "Lọc dòng hợp lệ"}}],
        "edges": [{"source": "src", "target": "qc"},
                  {"source": "src", "target": "valid"}],
    }
    return graph, [src, qc, valid]


class TestBuildHardBlocks:
    def test_build_raises_on_overlap(self):
        from services.runtime.ai.spec_workflow import build_workflow_definition
        graph, specs = _team_graph_specs("any")
        with pytest.raises(ValueError) as exc:
            build_workflow_definition(graph, specs, workflow_id="wf_t", name="T")
        assert "FILTER_COMPLEMENT_OVERLAP" in str(exc.value)
        assert "tất cả điều kiện" in str(exc.value)

    def test_build_passes_on_correct_complement(self):
        from services.runtime.ai.spec_workflow import build_workflow_definition
        graph, specs = _team_graph_specs("all")
        definition = build_workflow_definition(graph, specs, workflow_id="wf_t", name="T")
        assert definition.get("steps"), "correct-complement team must build"


# ── activate end-to-end (propose/analysis lane funnels through build_workflow_definition) ──


class _FakeConn:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _RecordingStore:
    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []

    def _conn(self):
        return _FakeConn()

    def _exec(self, conn, sql, params=()):
        self.calls.append((sql, params))
        return None

    def _json(self, val):
        return json.dumps(val if val is not None else {})

    def _now(self):
        return "2026-01-01T00:00:00+00:00"


def _activate(monkeypatch, session, graph):
    from services.runtime.ai import activate_flow

    class _SessStore:
        def get(self, sid):
            return session

    monkeypatch.setattr(
        "services.api.teams_session_store.get_teams_session_store",
        lambda: _SessStore(),
    )
    monkeypatch.setattr(activate_flow, "_create_temporal_schedule", lambda *a, **k: None)
    store = _RecordingStore()
    result = activate_flow.activate_workflow(
        "s1", graph, "daily at 9:00", [], [], "user1", tenant_id="t1", store=store,
    )
    return result, store


class TestActivateBlocks:
    def test_activate_fails_loud_on_overlap(self, monkeypatch):
        graph, specs = _team_graph_specs("any")
        session = {"analysis": {}, "skill_specs": specs}
        result, store = _activate(monkeypatch, session, graph)
        assert result["ok"] is False, result
        assert "GRAPH_INVALID" in result["error"]
        assert "tính trùng" in result["error"]  # humanized overlap message reached the user
        # Nothing was persisted (build refused before the INSERT).
        assert not any("INTO workflows" in c[0] for c in store.calls)

    def test_activate_succeeds_on_correct_complement(self, monkeypatch):
        graph, specs = _team_graph_specs("all")
        session = {"analysis": {}, "skill_specs": specs}
        result, store = _activate(monkeypatch, session, graph)
        assert result["ok"] is True, result
        assert any("INTO workflows" in c[0] for c in store.calls)


# ── intake lane: build_from_mapped surfaces a friendly line (no raw leak) ──────────


class TestIntakeLaneHumanization:
    def test_humanize_build_failure_maps_overlap_code(self):
        # The intake lane (build_from_mapped) maps the build-hard ValueError text to a
        # FRIENDLY VI line via _humanize_build_failure — verify our new code is recognized
        # (not degraded to the generic fallback, and never leaking the raw technical text).
        from services.runtime.ai.contract_validator import humanize_issue
        from services.runtime.ai.intake_builder import _humanize_build_failure

        raw = ("contract validation failed: FILTER_COMPLEMENT_OVERLAP at step:valid: "
               "Hai bước lọc “Lọc dòng lỗi” và “Lọc dòng hợp lệ” ... (AND).")
        lines = _humanize_build_failure(raw)
        expected = humanize_issue(CODE_FILTER_COMPLEMENT_OVERLAP)
        assert expected in lines
        # The generic GRAPH_INVALID fallback must NOT be used when the code is recognized.
        assert lines == [expected]
        # No raw op-param / ${ref} leak in the friendly line.
        assert "match=any" not in expected and "${" not in expected

