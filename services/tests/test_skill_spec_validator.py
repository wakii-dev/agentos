"""Tests for the skill-spec validator (skill-fidelity spec, R-02).

The golden case is the "An Khoa: merge 6 CQT files -> clean -> normalize" spec
from docs/specs/agent-fidelity-capture-execute-verify.html §4.1 — it must pass  naming-ignore: docs/** keeps v2 filenames (exclude_paths)
both the structural and the semantic layer. Each negative test corrupts exactly
one thing and asserts the matching error code fires.
"""

import copy
import json
from pathlib import Path

import pytest

from services.runtime.specs.validator import validate_skill_spec

_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"


@pytest.fixture
def an_khoa() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def _codes(result) -> set[str]:
    return {e.code for e in result.errors}


class TestGolden:
    def test_an_khoa_is_valid(self, an_khoa):
        result = validate_skill_spec(an_khoa)
        assert result.ok, [str(e) for e in result.errors]
        assert result.errors == []


class TestStructural:
    def test_unknown_operation_kind_rejected(self, an_khoa):
        an_khoa["operations"][0]["kind"] = "frobnicate"
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "schema" in _codes(result)

    def test_merge_join_requires_join_key(self, an_khoa):
        an_khoa["operations"][0]["params"] = {"mode": "join"}
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "schema" in _codes(result)

    def test_transform_rule_unknown_field_rejected(self, an_khoa):
        # cast rule missing required to_type
        an_khoa["operations"][2]["params"]["rules"][1] = {"type": "cast", "field": "amount"}
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "schema" in _codes(result)

    def test_missing_required_top_level(self, an_khoa):
        del an_khoa["version"]
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "schema" in _codes(result)

    def test_extra_top_level_property_rejected(self, an_khoa):
        an_khoa["surprise"] = True
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "schema" in _codes(result)

    def test_bad_skill_id_pattern(self, an_khoa):
        an_khoa["skill_id"] = "An Khoa!"
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "schema" in _codes(result)

    def test_non_dict_rejected(self):
        result = validate_skill_spec(["not", "a", "spec"])  # type: ignore[arg-type]
        assert not result.ok


class TestSemanticRefs:
    def test_unresolvable_input_ref(self, an_khoa):
        an_khoa["operations"][1]["input_ref"] = "op_does_not_exist.output"
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "bad_ref" in _codes(result)

    def test_duplicate_operation_id(self, an_khoa):
        an_khoa["operations"][1]["id"] = "op_merge"
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "dup_op" in _codes(result)

    def test_input_name_is_valid_ref(self, an_khoa):
        # op_merge already refs the input "cqt_files" — confirm that resolves
        result = validate_skill_spec(an_khoa)
        assert result.ok


class TestSemanticExpr:
    def test_injection_in_constraint_blocked(self, an_khoa):
        an_khoa["inputs"][0]["constraint"] = "expr: __import__('os').system('x')"
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "expr" in _codes(result)

    def test_dunder_attr_in_predicate_blocked(self, an_khoa):
        an_khoa["operations"][1]["params"]["rules"][0]["predicate"] = "expr: txn_id.__class__"
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "expr" in _codes(result)

    def test_syntax_error_in_acceptance_expr(self, an_khoa):
        an_khoa["acceptance_criteria"][1]["expect"] = "expr: 1 +"
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "expr" in _codes(result)

    def test_excel_concat_as_predicate_is_rejected_at_save_time(self, an_khoa):
        an_khoa["operations"][1]["params"]["rules"][0]["predicate"] = "expr: a & b"
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "expr" in _codes(result)

    def test_excel_concat_comparison_is_valid_predicate(self, an_khoa):
        an_khoa["operations"][1]["params"]["rules"][0]["predicate"] = (
            "expr: (a & b) == expected"
        )
        assert validate_skill_spec(an_khoa).ok

    def test_value_expr_strict_scope_unchanged_and_predicate_gate_applies(self):
        # A rule *value* keeps the pre-TD-0159 non-strict vocabulary (a str method
        # attribute is accepted), while a rule *predicate* still gets the concat gate.
        # Bypasses schema shaping to isolate the expr-classification contract.
        from services.runtime.specs.validator import validate_expression_fields

        spec = {
            "operations": [
                {
                    "id": "op1",
                    "params": {
                        "rules": [
                            {"type": "set", "field": "k", "value": "expr: col['x'].upper()"},
                            {"type": "drop_rows", "predicate": "expr: a & b"},
                        ]
                    },
                }
            ]
        }
        errors = {e.path for e in validate_expression_fields(spec)}
        assert "operations/0/params/rules/0/value" not in errors  # value: non-strict preserved
        assert "operations/0/params/rules/1/predicate" in errors  # predicate: concat rejected

    def test_non_expr_acceptance_text_is_ignored(self, an_khoa):
        # AC-1 expect is free text ("... matches outputs[0].schema"), not expr: —
        # must not be treated as an expression.
        result = validate_skill_spec(an_khoa)
        assert result.ok


class TestSkillType:
    def test_registered_skill_type_passes(self, an_khoa):
        # fixture skill_type is "transform" — a registered skill type
        assert validate_skill_spec(an_khoa).ok

    def test_legacy_orchestrate_skill_type_passes(self, an_khoa):
        # "orchestrate" is not in the registry but is an accepted legacy skill_type
        an_khoa["skill_type"] = "orchestrate"
        assert validate_skill_spec(an_khoa).ok

    def test_unknown_skill_type_rejected(self, an_khoa):
        an_khoa["skill_type"] = "totally_made_up"
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "bad_skill_type" in _codes(result)


class TestToolBinding:
    def test_explicit_known_tool_passes(self, an_khoa):
        # transform is L3 → redact_text (L0) is within its delegation budget
        an_khoa["allowed_tools"] = ["redact_text"]
        assert validate_skill_spec(an_khoa).ok

    def test_unknown_tool_rejected(self, an_khoa):
        an_khoa["allowed_tools"] = ["nonexistent_tool"]
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "unknown_tool" in _codes(result)

    def test_over_delegated_tool_rejected(self, an_khoa):
        # form_upload is L0; http_fetch needs L1 and has no override → reject
        an_khoa["skill_type"] = "form_upload"
        an_khoa["allowed_tools"] = ["http_fetch"]
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        assert "tool_delegation" in _codes(result)

    def test_fetch_http_override_passes(self, an_khoa):
        # fetch is L0 but the (fetch, http_fetch) override permits it
        an_khoa["skill_type"] = "fetch"
        an_khoa["allowed_tools"] = ["http_fetch"]
        assert validate_skill_spec(an_khoa).ok

    def test_inherited_default_tools_validated(self, an_khoa):
        # omit allowed_tools on a fetch skill → inherits ["http_fetch"], allowed
        an_khoa["skill_type"] = "fetch"
        an_khoa.pop("allowed_tools", None)
        assert validate_skill_spec(an_khoa).ok

    def test_empty_allowed_tools_is_deny_all_and_valid(self, an_khoa):
        an_khoa["allowed_tools"] = []
        assert validate_skill_spec(an_khoa).ok


class TestBRCoverage:
    def test_claimed_br_without_acceptance_fails(self, an_khoa):
        an_khoa["provenance"]["source_br"] = ["BR-03", "BR-99"]
        result = validate_skill_spec(an_khoa)
        assert not result.ok
        codes = _codes(result)
        assert "br_uncovered" in codes
        # only BR-99 is uncovered; BR-03 has AC-3
        msgs = " ".join(e.message for e in result.errors if e.code == "br_uncovered")
        assert "BR-99" in msgs and "BR-03" not in msgs

    def test_no_claimed_br_is_fine(self, an_khoa):
        an_khoa["provenance"]["source_br"] = []
        result = validate_skill_spec(an_khoa)
        assert result.ok
