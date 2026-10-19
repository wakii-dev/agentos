"""T-27 — versioning primitives: hash identity, semver, bump inference, gate signature.

Pure functions, so these are pure tests (no DB): they pin the rules the publish
path depends on. Each assertion is RED if the rule is removed — the semver
ordering test in particular reproduces the "1.10.0 < 1.9.0" string-sort bug class.
"""
from __future__ import annotations

import pytest

from services.runtime.skills.versioning import (
    bump_semver, canonical_json, definition_hash, gate_signature, infer_bump,
    is_semver, latest_semver, max_bump, parse_semver,
)

BASE_SPEC = {
    "skill_id": "skill_demo",
    "name": "Gộp sao kê",
    "skill_type": "transform",
    "inputs": [{"name": "files", "type": "file[]", "source": "user"}],
    "outputs": [{"name": "clean", "type": "table", "schema": {"txn_id": "string"}}],
    "operations": [{"id": "op_merge", "kind": "merge", "input_ref": "files",
                    "params": {"mode": "concat", "expected_parts": 2,
                               "on_missing_part": "fail"}}],
    "version": 1,
}


def _spec(**overrides) -> dict:
    import copy
    spec = copy.deepcopy(BASE_SPEC)
    spec.update(copy.deepcopy(overrides))
    return spec


class TestHash:
    def test_key_order_does_not_change_the_hash(self):
        a = {"b": 1, "a": {"y": 2, "x": 3}}
        b = {"a": {"x": 3, "y": 2}, "b": 1}
        assert definition_hash(a) == definition_hash(b)

    def test_vietnamese_text_is_not_escaped_away(self):
        """Non-ASCII stays non-ASCII: a label must hash by its characters, not by
        whichever escaping the serialiser felt like using."""
        assert "sao kê" in canonical_json({"name": "sao kê"})

    def test_a_real_change_changes_the_hash(self):
        assert definition_hash(_spec()) != definition_hash(_spec(name="Khác"))


class TestGateSignature:
    def test_signs_only_the_operation_chain(self):
        """A cosmetic edit keeps a green trial valid; the chain is what ran."""
        assert gate_signature(_spec()) == gate_signature(_spec(name="Tên khác"))

    def test_a_param_change_invalidates_the_gate(self):
        edited = _spec()
        edited["operations"][0]["params"]["expected_parts"] = 6
        assert gate_signature(edited) != gate_signature(_spec())

    def test_chainless_spec_can_never_satisfy_the_gate(self):
        assert gate_signature({"name": "x"}) is None
        assert gate_signature(_spec(operations=[])) is None
        assert gate_signature("not a spec") is None


class TestSemver:
    @pytest.mark.parametrize("version,parsed", [
        ("1.0.0", (1, 0, 0)), ("0.1.2", (0, 1, 2)), ("10.20.30", (10, 20, 30)),
    ])
    def test_parse(self, version, parsed):
        assert parse_semver(version) == parsed

    @pytest.mark.parametrize("bad", ["1.0", "v1.0.0", "1.0.0-rc1", "", "x"])
    def test_reject_non_semver(self, bad):
        assert not is_semver(bad)
        with pytest.raises(ValueError):
            parse_semver(bad)

    @pytest.mark.parametrize("current,bump,expected", [
        ("1.2.3", "patch", "1.2.4"),
        ("1.2.3", "minor", "1.3.0"),
        ("1.2.3", "major", "2.0.0"),
    ])
    def test_bump(self, current, bump, expected):
        assert bump_semver(current, bump) == expected

    def test_latest_is_numeric_not_lexicographic(self):
        """``1.10.0`` is newer than ``1.9.0``; a string sort says otherwise and would
        publish a LOWER version as "the next one"."""
        assert latest_semver(["1.9.0", "1.10.0", "1.2.0"]) == "1.10.0"

    def test_latest_ignores_malformed_rows(self):
        assert latest_semver(["nonsense", "2.0.1"]) == "2.0.1"
        assert latest_semver(["nonsense"]) is None

    def test_max_bump_takes_the_stronger(self):
        assert max_bump("patch", "major") == "major"
        assert max_bump("minor", "patch") == "minor"
        with pytest.raises(ValueError):
            max_bump("minor", "huge")


class TestInferBump:
    def test_parameter_only_change_is_a_patch(self):
        edited = _spec()
        edited["operations"][0]["params"]["expected_parts"] = 6
        assert infer_bump(BASE_SPEC, edited) == "patch"

    def test_added_operation_is_a_minor(self):
        edited = _spec()
        edited["operations"].append(
            {"id": "op_clean", "kind": "clean", "input_ref": "op_merge.output",
             "params": {}})
        assert infer_bump(BASE_SPEC, edited) == "minor"

    def test_changed_output_contract_is_a_major(self):
        edited = _spec(outputs=[{"name": "other", "type": "table", "schema": {}}])
        assert infer_bump(BASE_SPEC, edited) == "major"

    def test_changed_input_contract_is_a_major(self):
        edited = _spec(inputs=[{"name": "files", "type": "table", "source": "user"}])
        assert infer_bump(BASE_SPEC, edited) == "major"

    def test_reordered_inputs_alone_is_a_patch(self):
        """The I/O signature is order-insensitive: a consumer binds by NAME, so
        shuffling the declaration list is not a breaking change."""
        two = _spec(inputs=[{"name": "a", "type": "table", "source": "user"},
                            {"name": "b", "type": "table", "source": "user"}])
        flipped = _spec(inputs=[{"name": "b", "type": "table", "source": "user"},
                                {"name": "a", "type": "table", "source": "user"}])
        assert infer_bump(two, flipped) == "patch"

    def test_non_dict_input_degrades_to_patch_not_a_crash(self):
        assert infer_bump(None, BASE_SPEC) == "patch"
