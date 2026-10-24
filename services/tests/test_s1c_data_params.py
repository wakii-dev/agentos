"""S1c I-1 — OPTIONAL library parameters: a default or nothing, never "" / ``${name}``."""
from __future__ import annotations

import pytest

from services.runtime.workforce_seed.skill_library import LibraryError, apply_params

SPEC = {"skill_id": "x", "inputs": [
    {"name": "summary", "type": "string", "required": True},
    {"name": "labels", "type": "array", "required": False},
    {"name": "priority", "type": "string", "required": False, "default": "Medium"}],
    "operations": [{"id": "op", "kind": "tool_call", "params": {"arguments": {
        "summary": "${summary}", "labels": "${labels}", "priority": "${priority}"},
        "list": ["${labels}", "keep"]}}]}


def _args(params):
    return apply_params(SPEC, params, "w")["operations"][0]["params"]


def test_an_absent_optional_is_left_out_and_a_default_is_used():
    out = _args({"summary": "s"})
    assert out["arguments"] == {"summary": "s", "priority": "Medium"}
    assert out["list"] == ["keep"]


def test_a_given_optional_is_substituted_with_its_type():
    assert _args({"summary": "s", "labels": ["Payment"]})["arguments"]["labels"] == ["Payment"]


def test_a_given_optional_of_the_wrong_type_is_refused():
    with pytest.raises(LibraryError, match="param 'labels' must be a array"):
        _args({"summary": "s", "labels": "Payment"})


def test_a_binding_value_is_not_type_checked_here():
    assert _args({"summary": "s", "labels": "${ticket.labels}"})["arguments"]["labels"] \
        == "${ticket.labels}"


def test_an_optional_used_inside_text_needs_a_default():
    spec = {**SPEC, "operations": [{"id": "op", "kind": "tool_call",
                                    "params": {"t": "labels: ${labels}"}}]}
    with pytest.raises(LibraryError, match="used inside text"):
        apply_params(spec, {"summary": "s"}, "w")


def test_adding_an_optional_input_is_a_minor_bump_a_required_one_major():
    from services.runtime.skills.versioning import infer_bump

    old = {"inputs": [{"name": "a", "type": "string", "required": True}], "outputs": []}
    opt = {**old, "inputs": old["inputs"] + [{"name": "b", "type": "array",
                                               "required": False}]}
    req = {**old, "inputs": old["inputs"] + [{"name": "b", "type": "array",
                                               "required": True}]}
    assert infer_bump(old, opt) == "minor"
    assert infer_bump(old, req) == "major"
    assert infer_bump(opt, old) == "major"  # removing an input still breaks usages
