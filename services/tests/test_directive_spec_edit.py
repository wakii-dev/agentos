"""Tests for editing a generated skill_spec via chat directive (G5).

Covers:
- spec-path edits: params, list-item predicate, acceptance expect, input constraint
- list addressing by numeric index AND by id (op id / criterion id)
- fail-closed REJECT when an edit makes the spec invalid (validator errors returned,
  original spec preserved)
- directive text + spec context are redacted BEFORE the (mocked) LLM call, and
  the model's echoed identity tokens are restored on the way out
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.ai.directive_spec_edit import (
    SpecPathError,
    _resolve_list_index,
    _set_spec_path,
    _tokenize_spec_path,
    apply_spec_operations,
    compute_spec_preview,
)
from services.runtime.ai.directive_parser import parse_directive
from services.runtime.specs.validator import validate_skill_spec

_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"


@pytest.fixture
def spec() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


# ── Path tokenizer ───────────────────────────────────────────────────────────

class TestTokenizer:
    def test_simple_dotted(self):
        assert _tokenize_spec_path("a.b.c") == ["a", "b", "c"]

    def test_numeric_index(self):
        assert _tokenize_spec_path("inputs[0].constraint") == ["inputs", 0, "constraint"]

    def test_id_selector(self):
        assert _tokenize_spec_path("operations[op_merge].params.dedupe_key") == [
            "operations", "op_merge", "params", "dedupe_key",
        ]

    def test_nested_index(self):
        assert _tokenize_spec_path("operations[1].params.rules[0].predicate") == [
            "operations", 1, "params", "rules", 0, "predicate",
        ]

    def test_empty_path_rejected(self):
        with pytest.raises(SpecPathError):
            _tokenize_spec_path("")

    def test_empty_selector_rejected(self):
        with pytest.raises(SpecPathError):
            _tokenize_spec_path("operations[].id")


# ── List resolution by index + id ────────────────────────────────────────────

class TestResolveListIndex:
    def test_by_index(self, spec):
        assert _resolve_list_index(spec["operations"], 1, "operations") == 1

    def test_negative_index(self, spec):
        assert _resolve_list_index(spec["operations"], -1, "operations") == 2

    def test_by_op_id(self, spec):
        assert _resolve_list_index(spec["operations"], "op_normalize", "operations") == 2

    def test_by_criterion_id(self, spec):
        assert _resolve_list_index(spec["acceptance_criteria"], "AC-3", "acceptance_criteria") == 1

    def test_unknown_id_raises(self, spec):
        with pytest.raises(SpecPathError):
            _resolve_list_index(spec["operations"], "op_missing", "operations")

    def test_index_out_of_range_raises(self, spec):
        with pytest.raises(SpecPathError):
            _resolve_list_index(spec["operations"], 99, "operations")


# ── Direct path set ──────────────────────────────────────────────────────────

class TestSetSpecPath:
    def test_set_params_by_op_id(self, spec):
        prev = _set_spec_path(spec, _tokenize_spec_path("operations[op_merge].params.dedupe_key"), ["txn_id", "amount"])
        assert prev == ["txn_id"]
        assert spec["operations"][0]["params"]["dedupe_key"] == ["txn_id", "amount"]

    def test_set_rule_predicate_by_index(self, spec):
        path = "operations[1].params.rules[0].predicate"
        _set_spec_path(spec, _tokenize_spec_path(path), "expr: txn_id == null")
        assert spec["operations"][1]["params"]["rules"][0]["predicate"] == "expr: txn_id == null"

    def test_set_acceptance_expect_by_id(self, spec):
        path = "acceptance_criteria[AC-4].expect"
        _set_spec_path(spec, _tokenize_spec_path(path), "expr: max_count(cqt_clean.txn_id) <= 1")
        ac = next(a for a in spec["acceptance_criteria"] if a["id"] == "AC-4")
        assert ac["expect"] == "expr: max_count(cqt_clean.txn_id) <= 1"

    def test_set_input_constraint_by_index(self, spec):
        _set_spec_path(spec, _tokenize_spec_path("inputs[0].constraint"), "expr: len(cqt_files) == 4")
        assert spec["inputs"][0]["constraint"] == "expr: len(cqt_files) == 4"

    def test_typo_key_raises(self, spec):
        with pytest.raises(SpecPathError):
            _set_spec_path(spec, _tokenize_spec_path("operations[op_merge].nope.x"), 1)


# ── apply_spec_operations: fail-closed validation ────────────────────────────

class TestApplySpecOperations:
    def test_valid_edit_applies(self, spec):
        ops = [{"type": "update_config", "path": "operations[op_merge].params.dedupe_key", "value": ["txn_id", "amount"]}]
        new_spec, changes, errors = apply_spec_operations(spec, ops)
        assert errors == []
        assert new_spec["operations"][0]["params"]["dedupe_key"] == ["txn_id", "amount"]
        assert changes[0]["type"] == "spec_update"
        assert changes[0]["before"] == ["txn_id"]
        # Original spec untouched (deep-copy semantics).
        assert spec["operations"][0]["params"]["dedupe_key"] == ["txn_id"]

    def test_valid_edit_acceptance_by_id(self, spec):
        ops = [{"type": "update_config", "path": "acceptance_criteria[AC-3].expect", "value": "expr: nulls(cqt_clean.txn_id) == 0"}]
        new_spec, _changes, errors = apply_spec_operations(spec, ops)
        assert errors == []

    def test_invalid_expr_is_rejected_failclosed(self, spec):
        # Break a predicate expression — validator's expr layer must reject it.
        ops = [{"type": "update_config", "path": "operations[1].params.rules[0].predicate", "value": "expr: txn_id ==== null"}]
        original = copy.deepcopy(spec)
        returned, changes, errors = apply_spec_operations(spec, ops)
        assert errors, "expected validator errors for broken expr"
        assert changes == []
        # Returned spec is the ORIGINAL, unchanged — no broken spec persisted.
        assert returned == original

    def test_invalid_breaks_schema_is_rejected(self, spec):
        # Blank out a required field (mission) → structural schema error.
        ops = [{"type": "update_config", "path": "mission", "value": 12345}]
        returned, changes, errors = apply_spec_operations(spec, ops)
        assert errors
        assert returned == spec  # unchanged

    def test_bad_path_returns_error_not_crash(self, spec):
        ops = [{"type": "update_config", "path": "operations[op_ghost].params.x", "value": 1}]
        returned, changes, errors = apply_spec_operations(spec, ops)
        assert errors and "bad_path" in errors[0]
        assert returned == spec

    def test_br_coverage_still_enforced(self, spec):
        # Remove the only acceptance criterion covering BR-03 by retargeting its
        # source_br → validator's br_uncovered must fire (fail-closed).
        ops = [{"type": "update_config", "path": "acceptance_criteria[AC-3].source_br", "value": ["BR-99"]}]
        _returned, _changes, errors = apply_spec_operations(spec, ops)
        assert any("br" in e.lower() or "BR-03" in e for e in errors)


class TestComputeSpecPreview:
    def test_preview_non_destructive_on_reject(self, spec):
        original = copy.deepcopy(spec)
        ops = [{"type": "update_config", "path": "operations[1].params.rules[0].predicate", "value": "expr: a ==== b"}]
        out = compute_spec_preview(spec, ops)
        assert out["validation_errors"]
        assert out["preview_spec"] == original
        assert spec == original

    def test_preview_valid(self, spec):
        ops = [{"type": "update_config", "path": "operations[op_merge].params.expected_parts", "value": 4}]
        out = compute_spec_preview(spec, ops)
        assert out["validation_errors"] == []
        assert out["preview_spec"]["operations"][0]["params"]["expected_parts"] == 4


# ── parse_directive: spec scope (mock) ───────────────────────────────────────

class TestParseDirectiveSpecMock:
    def test_mock_spec_edit_valid(self, spec):
        result = parse_directive(
            "set operations[op_merge].params.expected_parts to 4",
            {}, scope="spec", current_spec=spec, mock=True,
        )
        assert result["ok"] is True
        data = result["data"]
        assert data["validation_errors"] == []
        assert data["operations"][0]["path"] == "operations[op_merge].params.expected_parts"
        assert data["preview_spec"]["operations"][0]["params"]["expected_parts"] == 4

    def test_mock_spec_edit_invalid_rejected(self, spec):
        original = copy.deepcopy(spec)
        result = parse_directive(
            'set operations[1].params.rules[0].predicate to "expr: a ==== b"',
            {}, scope="spec", current_spec=spec, mock=True,
        )
        assert result["ok"] is True
        assert result["data"]["validation_errors"]
        # Fail-closed: preview keeps the original spec.
        assert result["data"]["preview_spec"] == original

    def test_mock_spec_missing_spec_errors(self):
        result = parse_directive("set a to 1", {}, scope="spec", mock=True)
        assert result["ok"] is False
        assert result["error"] == "INVALID_DIRECTIVE"

    def test_mock_spec_unparseable_asks_clarification(self, spec):
        result = parse_directive("make it better please", {}, scope="spec", current_spec=spec, mock=True)
        assert result["ok"] is True
        assert result["data"]["clarification_needed"]
        assert result["data"]["operations"] == []


# ── G2 redaction in the LLM path ─────────────────────────────────────────────

class _StubResp:
    def __init__(self, tool_input):
        self.tool_input = tool_input


class _CapturingLLM:
    """Captures the prompts the parser would send to the model."""

    def __init__(self, tool_input):
        self._tool_input = tool_input
        self.captured: dict = {}

    def complete_with_tool(self, *, system_prompt, user_prompt, **kw):
        self.captured["system"] = system_prompt
        self.captured["user"] = user_prompt
        return _StubResp(self._tool_input)


class TestRedactionBeforeLLM:
    def test_directive_identity_redacted_before_call(self, spec):
        # A directive carrying a real-looking taxpayer id (10 digits) + a VN name.
        directive = "Nguyễn Văn Bình điều chỉnh số HĐ cho MST 0312345678"
        llm = _CapturingLLM({"operations": [], "interpretation": "ok", "clarification_needed": None})
        parse_directive(
            directive, {}, scope="spec", current_spec=spec,
            llm=llm, mock=False, tenant_id="t1", session_id="s1",
        )
        sent = llm.captured["user"]
        # Raw identity must NOT appear in the prompt.
        assert "0312345678" not in sent
        assert "Nguyễn Văn Bình" not in sent
        # A redaction sentinel must be present instead.
        assert "«" in sent

    def test_echoed_token_restored_in_interpretation(self, spec):
        directive = "đổi mô tả cho MST 0312345678"
        # Model echoes the redacted token back in its interpretation.
        llm = _CapturingLLM({
            "operations": [],
            "interpretation": "Đã cập nhật cho «TAXID_1»",
            "clarification_needed": None,
        })
        result = parse_directive(
            directive, {}, scope="spec", current_spec=spec,
            llm=llm, mock=False, tenant_id="t1", session_id="s1",
        )
        # The user-facing interpretation must have the real value restored.
        assert "«TAXID_1»" not in result["data"]["interpretation"]
        assert "0312345678" in result["data"]["interpretation"]

    def test_echoed_token_restored_in_operation_value(self, spec):
        # The model writes an operation whose value echoes a redacted token; the
        # restored value must reach the spec edit, never the sentinel.
        directive = "đổi mission cho MST 0312345678"
        llm = _CapturingLLM({
            "operations": [{"type": "update_config", "path": "mission", "value": "Xử lý «TAXID_1»"}],
            "interpretation": "ok",
            "clarification_needed": None,
        })
        result = parse_directive(
            directive, {}, scope="spec", current_spec=spec,
            llm=llm, mock=False, tenant_id="t1", session_id="s1",
        )
        op_value = result["data"]["operations"][0]["value"]
        assert "«TAXID_1»" not in op_value
        assert "0312345678" in op_value

    def test_context_token_not_cross_contaminated_by_directive(self, spec):
        """Regression: directive + context must share ONE token namespace.

        The skill name "An Khoa" lives in the spec context and the directive
        carries a different real name. If the two were redacted with separate
        maps both would mint «NAME_1» with disjoint meanings, so a context token
        echoed back by the model would be wrongly restored to the directive's
        identity. The single shared map must restore each token to its own value.
        """
        directive = "Nguyễn Văn Bình đổi mission của skill"
        # Model echoes BOTH the context name token (skill name) and a directive
        # token; each must be restored to the correct distinct identity.
        llm = _CapturingLLM({
            "operations": [
                {"type": "update_config", "path": "name", "value": "«NAME_1»"},
                {"type": "update_config", "path": "mission", "value": "«NAME_2»"},
            ],
            "interpretation": "ok",
            "clarification_needed": None,
        })
        result = parse_directive(
            directive, {}, scope="spec", current_spec=spec,
            llm=llm, mock=False, tenant_id="t1", session_id="s1",
        )
        restored = {op["path"]: op["value"] for op in result["data"]["operations"]}
        # The two real identities must both appear, each mapped to its own token —
        # never collapsed onto a single value.
        values = set(restored.values())
        assert "An Khoa" in values
        assert "Nguyễn Văn Bình" in values
        # And no sentinel survives.
        assert all("«" not in v for v in restored.values())

    def test_graph_scope_still_redacts(self):
        graph = {
            "nodes": [{"id": "a", "type": "fetch", "data": {"config": {}}}],
            "edges": [], "parallel_groups": [],
        }
        llm = _CapturingLLM({"operations": [], "interpretation": "ok", "clarification_needed": None})
        parse_directive(
            "MST 0312345678 đổi lịch", graph, scope="team",
            llm=llm, mock=False, tenant_id="t1", session_id="s1",
        )
        assert "0312345678" not in llm.captured["user"]
