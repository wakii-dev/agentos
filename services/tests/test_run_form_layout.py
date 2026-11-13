"""Run-form layout ``definition.form`` (spec hr-bhxh-worker-consolidation R-9, T-4).

``services.runtime.specs.run_form.run_form_layout`` is the ONE rule: an object with only
``columns`` ∈ {1, 2}, anything else raises. ``GET /v2/workflows/{id}`` (via
``_v2_shapes.workflow_detail``) serves exactly what the rule returns next to ``inputs`` and
leaves ``form`` out when the definition declares none (the form unchanged).

Pure-function tests (no DB / network).
"""
from __future__ import annotations

import pytest

from services.api import _v2_shapes as shapes
from services.runtime.specs.run_form import run_form_layout

_INPUTS = [
    {"name": "from_date", "type": "date", "required": True},
    {"name": "to_date", "type": "date", "required": True},
    {"name": "bhxh_template", "type": "file", "stored": True},
    {"name": "bhxh_mapping", "type": "file", "stored": True},
]


def _workflow(definition: dict) -> dict:
    return {"id": "wf_1", "name": "HR-12a", "status": "active", "inputs": _INPUTS,
            "definition": definition}


def test_absent_form_is_none():
    assert run_form_layout({"steps": [{"id": "s1"}]}) is None


@pytest.mark.parametrize("form, expected", [
    ({"columns": 2}, {"columns": 2}),
    ({"columns": 1}, {"columns": 1}),
    ({}, {}),
])
def test_valid_form_round_trips(form, expected):
    assert run_form_layout({"form": form}) == expected


@pytest.mark.parametrize("form", [
    {"columns": 3},
    {"columns": 0},
    {"columns": "2"},
    {"columns": 2.0},  # 2.0 == 2 must not slip through
    {"columns": True},  # True == 1 must not slip through
    {"columns": None},
    {"columns": 2, "gap": 4},  # unknown key
    [2],
    "2",
    None,
])
def test_malformed_form_raises(form):
    with pytest.raises(ValueError, match="definition.form"):
        run_form_layout({"form": form})


def test_workflow_detail_passes_form_through_next_to_inputs():
    out = shapes.workflow_detail(_workflow({"steps": [], "form": {"columns": 2}}), None)
    assert out["form"] == {"columns": 2}
    assert [i["name"] for i in out["inputs"]] == [i["name"] for i in _INPUTS]  # order kept


def test_workflow_detail_without_form_has_no_form_key():
    out = shapes.workflow_detail(_workflow({"steps": []}), None)
    assert "form" not in out


def test_workflow_detail_reads_definition_json_too():
    wf = {"id": "wf_1", "inputs": [], "definition_json": {"steps": [], "form": {"columns": 1}}}
    assert shapes.workflow_detail(wf, None)["form"] == {"columns": 1}


def test_workflow_detail_refuses_malformed_form_loud():
    with pytest.raises(ValueError, match="columns"):
        shapes.workflow_detail(_workflow({"steps": [], "form": {"columns": 4}}), None)
