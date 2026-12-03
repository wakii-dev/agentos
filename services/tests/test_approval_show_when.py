"""``show_when`` on an ``editable_inputs`` entry (#2610, R-15): fields follow the board."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.api import _approval_options as api

DEFINITION = {
    "inputs": [{"name": n, "type": "string", "required": False}
               for n in ("shop_name", "shop_name_2", "shop_name_3", "plain")],
    "steps": [{"id": "approve", "type": "approval", "editable_inputs": [
        {"name": "shop_name"},
        {"name": "shop_name_2", "show_when": "s01c_lookup.rows_derived.0.ksnh_rows >= 2"},
        {"name": "shop_name_3", "show_when": "s01c_lookup.rows_derived.0.ksnh_rows >= 3"},
        "plain"]}],
}


def _fields(monkeypatch, rows, definition=DEFINITION, steps_called=None):
    from services.runtime import approval_amendments
    from services.runtime.ai import chat_run_followup

    board = {"s01c_lookup": {"rows_derived": [{"ksnh_rows": rows}]}} if rows is not None else {}
    monkeypatch.setattr(api, "_context", lambda *a: ({"run_id": "r"}, definition))
    monkeypatch.setattr(approval_amendments, "effective_inputs", lambda *a: {})
    calls = steps_called if steps_called is not None else []

    def bb(definition_arg, run_arg, steps_arg):
        assert "steps" in definition_arg and "run_id" in run_arg, "blackboard(definition, run, steps)"
        calls.append(1)
        return board, None

    monkeypatch.setattr(chat_run_followup, "blackboard", bb)
    store = SimpleNamespace(list_steps=lambda run_id: [])
    return [f["name"] for f in api.editable_fields(store, {"run_id": "r", "step_id": "approve"})]


@pytest.mark.parametrize("rows,shown", [
    (1, ["shop_name", "plain"]),
    (2, ["shop_name", "shop_name_2", "plain"]),
    (3, ["shop_name", "shop_name_2", "shop_name_3", "plain"]),
    (None, ["shop_name", "plain"]),  # the step never ran: a missing value reads cleanly false
])
def test_fields_follow_the_number_of_table_rows(monkeypatch, rows, shown):
    assert _fields(monkeypatch, rows) == shown


def test_a_card_without_show_when_reads_no_blackboard(monkeypatch):
    plain = {"inputs": DEFINITION["inputs"],
             "steps": [{"id": "approve", "type": "approval",
                        "editable_inputs": ["shop_name", "plain"]}]}
    calls: list = []
    assert _fields(monkeypatch, 1, plain, calls) == ["shop_name", "plain"]
    assert calls == []


def test_an_unparseable_show_when_keeps_the_field_shown(monkeypatch):
    bad = {"inputs": DEFINITION["inputs"],
           "steps": [{"id": "approve", "type": "approval", "editable_inputs": [
               {"name": "shop_name"}, {"name": "shop_name_2", "show_when": "((( >="}]}]}
    assert _fields(monkeypatch, 1, bad) == ["shop_name", "shop_name_2"]


def _take(monkeypatch, rows, amendments):
    import asyncio

    from services.runtime import approval_amendments
    from services.runtime.ai import chat_run_followup

    board = {"s01c_lookup": {"rows_derived": [{"ksnh_rows": rows}]}}
    monkeypatch.setattr(api, "_context", lambda *a: ({"run_id": "r"}, DEFINITION))
    monkeypatch.setattr(approval_amendments, "effective_inputs", lambda *a: {})
    monkeypatch.setattr(chat_run_followup, "blackboard", lambda *a: (board, None))
    recorded: list = []
    monkeypatch.setattr(approval_amendments, "record",
                        lambda store, **kw: recorded.append(kw["changes"]))
    store = SimpleNamespace(list_steps=lambda run_id: [])
    appr = {"run_id": "r", "step_id": "approve"}
    done = asyncio.run(api.take_amendments(store, appr, amendments, actor="u", token=None))
    return done, recorded


def test_an_amendment_to_a_hidden_field_is_refused(monkeypatch):
    with pytest.raises(Exception) as err:
        _take(monkeypatch, 1, {"shop_name_2": "B"})
    assert "shop_name_2" in str(getattr(err.value, "extensions", err.value))


def test_an_amendment_to_a_shown_field_is_recorded(monkeypatch):
    done, recorded = _take(monkeypatch, 2, {"shop_name_2": "B"})
    assert done == ["shop_name_2"] and recorded
