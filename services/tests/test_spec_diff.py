"""Tests for the stable-path structural spec diff.

Covers ``spec_diff`` / ``is_empty`` (spec: llm-worker-edit-spec-reproposal R-02).
Pure + deterministic — no I/O.
"""
from __future__ import annotations

import copy

from services.runtime.ai.spec_diff import is_empty, spec_diff

SPEC = {
    "skill_id": "an_khang_001",
    "name": "An Khang",
    "skill_type": "fetch",
    "version": 1,
    "mission": "Tải dữ liệu CQT.",
    "inputs": [{"name": "src", "type": "string"}],
    "outputs": [{"name": "cqt_raw", "type": "table"}],
    "operations": [
        {"id": "op_fetch", "kind": "fetch",
         "params": {"source": "recording", "recording_id": "rec_x"}}
    ],
}


def _changed_paths(diff):
    return {c["path"] for c in diff["changed"]}


def test_scalar_change_mission():
    new = copy.deepcopy(SPEC)
    new["mission"] = "Tải dữ liệu CQT và kiểm tra."
    diff = spec_diff(SPEC, new)

    assert "mission" in _changed_paths(diff)
    assert "mission" not in diff["added"]
    assert "mission" not in diff["removed"]


def test_added_output():
    new = copy.deepcopy(SPEC)
    new["outputs"].append({"name": "report", "type": "table"})
    diff = spec_diff(SPEC, new)

    assert "outputs[report]" in diff["added"]
    assert "outputs[report]" not in diff["removed"]


def test_removed_input():
    new = copy.deepcopy(SPEC)
    new["inputs"] = []
    diff = spec_diff(SPEC, new)

    assert "inputs[src]" in diff["removed"]
    assert "inputs[src]" not in diff["added"]


def test_changed_operation_params_same_id():
    new = copy.deepcopy(SPEC)
    new["operations"][0]["params"]["recording_id"] = "rec_y"
    diff = spec_diff(SPEC, new)

    assert "operations[op_fetch]" in _changed_paths(diff)
    # Same id → it's a change, not an add+remove.
    assert "operations[op_fetch]" not in diff["added"]
    assert "operations[op_fetch]" not in diff["removed"]


def test_reorder_keyed_list_is_empty():
    """Same keyed items, different order → no diff (stable-path, order-independent)."""
    base = copy.deepcopy(SPEC)
    base["inputs"] = [{"name": "src", "type": "string"}, {"name": "b", "type": "string"}]
    reordered = copy.deepcopy(base)
    reordered["inputs"] = list(reversed(reordered["inputs"]))

    assert is_empty(spec_diff(base, reordered))


def test_identical_specs_is_empty():
    assert is_empty(spec_diff(SPEC, copy.deepcopy(SPEC)))
