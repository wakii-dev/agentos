"""#3287 T-7 (spec ams-w1-02-monitor-stale-guard R-7): an ``editable_inputs`` entry may carry its
own ``label`` — the card field shows the STEP's wording (W1-02 ``s05m``: «Monitor sẽ ghi») while
the workflow input keeps its own label everywhere else. Generic: any step, any input; no label (or
a blank / non-string one) keeps the input's label as before. No database."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.api import _approval_options as api

INPUTS = [{"name": "monitor", "type": "string", "label": "Monitor", "required": False},
          {"name": "assignee", "type": "string", "required": False}]


def _labels(monkeypatch, entries):
    from services.runtime import approval_amendments

    definition = {"inputs": INPUTS,
                  "steps": [{"id": "approve", "type": "approval", "editable_inputs": entries}]}
    monkeypatch.setattr(api, "_context", lambda *a: ({"run_id": "r"}, definition))
    monkeypatch.setattr(approval_amendments, "effective_inputs", lambda *a: {"monitor": "39668"})
    store = SimpleNamespace(list_steps=lambda run_id: [])
    fields = api.editable_fields(store, {"run_id": "r", "step_id": "approve"})
    return {f["name"]: f["label"] for f in fields}, {f["name"]: f["value"] for f in fields}


def test_the_entry_label_wins_on_the_card(monkeypatch):
    labels, values = _labels(monkeypatch, [{"name": "monitor", "label": "  Monitor sẽ ghi "},
                                           {"name": "assignee", "label": "Người phụ trách sẽ ghi"}])
    assert labels == {"monitor": "Monitor sẽ ghi", "assignee": "Người phụ trách sẽ ghi"}
    assert values["monitor"] == "39668"  # only the wording changes, never the value


@pytest.mark.parametrize("entry", ["monitor", {"name": "monitor"}, {"name": "monitor", "label": ""},
                                   {"name": "monitor", "label": "   "},
                                   {"name": "monitor", "label": 7}])
def test_without_an_entry_label_the_input_label_stays(monkeypatch, entry):
    labels, _ = _labels(monkeypatch, [entry, "assignee"])
    assert labels == {"monitor": "Monitor", "assignee": "assignee"}


def test_the_workflow_input_label_is_not_rewritten(monkeypatch):
    _labels(monkeypatch, [{"name": "monitor", "label": "Monitor sẽ ghi"}])
    assert INPUTS[0]["label"] == "Monitor"
