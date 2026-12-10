"""``repeat`` on an approval card's ``editable_inputs`` entry (#2610, R-17, AD-31 to AD-33).

An entry that declares ``repeat`` keeps its own field (shop 1, unchanged) and opens one more
field per element of a list on the run's blackboard, from position ``start``: ``<name>_<k>``
with ``k`` the shop number. No database: the store, the definition and the blackboard are
faked like ``test_approval_show_when``."""
from __future__ import annotations

import asyncio
import json

import pytest

from services.api import _approval_options as api
from services.runtime import approval_amendments as amend
from services.runtime.approval_repeat import fold_repeats, repeat_problems

OVER = "${shops.rows_derived.0.list}"
SHOPS = [{"code": f"A{n}", "sug": [f"d{n}"]} for n in range(1, 5)]  # A1 is shop 1
BOARD = {"shops": {"rows_derived": [{"list": SHOPS}]}}


def _repeat(**over) -> dict:
    return {"over": OVER, "key": "code", "start": 1, "max": 50, "into": "shop_edits", **over}


def _definition(*, district=None, extra_inputs=(), repeat=None, plain=False) -> dict:
    district = district or {"name": "district", "required": True, "repeat": repeat or _repeat(),
                            "suggested": "${shops.rows_derived.0.list.{i}.sug}"}
    ward = {"name": "ward", "repeat": repeat or _repeat()}
    entries = ["plain"] if plain else [district, ward, "plain"]
    return {
        "inputs": [{"name": n, "type": "string", "required": False, "label": n.title(),
                    **({"pattern": "^[0-9]+$", "x-agentos-pattern-reason": "digits only"}
                       if n == "district" else {})} for n in ("district", "ward", "plain")]
                  + [{"name": "shop_edits", "type": "object", "required": False}, *extra_inputs],
        "steps": [{"id": "reader", "type": "activity", "params": {"d": "${shop_edits.2.district?}"}},
                  {"id": "approve", "type": "approval", "depends_on": ["reader"],
                   "editable_inputs": entries}],
    }


class _Store:
    def __init__(self):
        self.recorded: list = []

    def get_run(self, run_id):
        return {"run_id": run_id, "tenant_id": "t", "inputs": {}}

    def list_steps(self, run_id):
        return []


def _patch(monkeypatch, definition, board=None, current=None):
    from services.runtime.ai import chat_run_followup

    calls: list = []

    def blackboard(definition_arg, run_arg, steps_arg):
        # the real signature: (definition, run, steps). A swapped call reads the wrong run.
        assert "steps" in definition_arg and "run_id" in run_arg, "blackboard(definition, run, steps)"
        calls.append(1)
        return (board if board is not None else BOARD), None

    monkeypatch.setattr(api, "_definition", lambda store, run: definition)

    def effective_inputs(store_arg, run_arg):
        assert "run_id" in run_arg and "steps" not in run_arg, "effective_inputs(store, run)"
        return dict(current or {})

    monkeypatch.setattr(amend, "effective_inputs", effective_inputs)
    monkeypatch.setattr(chat_run_followup, "blackboard", blackboard)
    return calls


APPR = {"run_id": "r", "step_id": "approve", "approval_id": "ap"}


def _fields(monkeypatch, definition, board=None, current=None):
    calls = _patch(monkeypatch, definition, board, current)
    return api.editable_fields(_Store(), APPR), calls


def _names(fields):
    return [f["name"] for f in fields]


def test_a_card_without_repeat_is_unchanged_and_reads_no_blackboard(monkeypatch):
    fields, calls = _fields(monkeypatch, _definition(plain=True))
    assert _names(fields) == ["plain"] and calls == []
    assert all("group" not in f for f in fields)


def test_the_own_field_stays_and_one_field_per_element_is_opened_from_start(monkeypatch):
    fields, _ = _fields(monkeypatch, _definition())
    # shop 1 keeps district and ward as they are; shops 2 to 4 follow, grouped by shop
    assert _names(fields) == ["district", "ward", "plain", "district_2", "ward_2",
                              "district_3", "ward_3", "district_4", "ward_4"]


def test_an_opened_field_names_its_shop_and_is_never_required(monkeypatch):
    fields, _ = _fields(monkeypatch, _definition())
    by = {f["name"]: f for f in fields}
    assert by["district"]["required"] is True and by["district"]["label"] == "District"  # shop 1 as before
    assert by["district_3"]["required"] is False
    assert by["district_3"]["group"] == "Shop A3" and "A3" in by["district_3"]["label"]
    assert by["ward_2"]["group"] == "Shop A2"


def test_max_caps_the_opened_fields_and_start_moves_them(monkeypatch):
    fields, _ = _fields(monkeypatch, _definition(repeat=_repeat(max=2)))
    assert [n for n in _names(fields) if n.endswith(("_2", "_3", "_4"))] == [
        "district_2", "ward_2", "district_3", "ward_3"]
    fields, _ = _fields(monkeypatch, _definition(repeat=_repeat(start=2)))
    assert [n for n in _names(fields) if "_" in n] == ["district_3", "ward_3", "district_4", "ward_4"]


@pytest.mark.parametrize("board", [
    {"shops": {"rows_derived": [{"list": [SHOPS[0]]}]}},  # one shop: nothing to open
    {"shops": {"rows_derived": [{"list": []}]}},
    {},  # the step that makes the list has not run
    {"shops": {"rows_derived": [{"list": "not a list"}]}},
])
def test_a_short_or_missing_list_opens_nothing(monkeypatch, board):
    fields, _ = _fields(monkeypatch, _definition(), board)
    assert _names(fields) == ["district", "ward", "plain"]


def test_shop_1_is_grouped_when_the_card_has_another_shop(monkeypatch):
    """#3034 (AD-44): every shop gets its title, shop 1 included; a field that does not repeat
    stays ungrouped and shop 1's name, label and value do not change."""
    two = {"shops": {"rows_derived": [{"list": SHOPS[:2]}]}}
    fields, _ = _fields(monkeypatch, _definition(), two)
    groups = [(f["name"], f.get("group")) for f in fields]
    assert groups == [("district", "Shop A1"), ("ward", "Shop A1"), ("plain", None),
                      ("district_2", "Shop A2"), ("ward_2", "Shop A2")]


@pytest.mark.parametrize("board", [
    {"shops": {"rows_derived": [{"list": [SHOPS[0]]}]}},  # one shop
    {"shops": {"rows_derived": [{"list": []}]}},
    {},
])
def test_a_one_shop_card_has_no_group(monkeypatch, board):
    fields, _ = _fields(monkeypatch, _definition(), board)
    assert all("group" not in f for f in fields)


def test_a_suggestion_is_read_at_the_position_of_its_shop(monkeypatch):
    fields, _ = _fields(monkeypatch, _definition())
    by = {f["name"]: f for f in fields}
    assert by["district_2"].get("suggested") == ["d2"] and by["district_4"].get("suggested") == ["d4"]


def test_a_value_already_amended_prefills_its_field(monkeypatch):
    fields, _ = _fields(monkeypatch, _definition(), current={"district_2": "77"})
    assert {f["name"]: f["value"] for f in fields}["district_2"] == "77"


def _take(monkeypatch, amendments, definition=None, board=None):
    _patch(monkeypatch, definition or _definition(), board)
    recorded: list = []
    monkeypatch.setattr(amend, "record", lambda store, **kw: recorded.append(kw["changes"]))
    done = asyncio.run(api.take_amendments(_Store(), APPR, amendments, actor="u", token=None))
    return done, recorded


def test_an_opened_field_is_taken_and_recorded_under_its_own_name(monkeypatch):
    done, recorded = _take(monkeypatch, {"district_2": "77", "ward_3": "9"})
    assert sorted(done) == ["district_2", "ward_3"] and recorded


def test_a_field_of_a_shop_that_is_not_on_the_card_is_refused(monkeypatch):
    with pytest.raises(Exception) as err:
        _take(monkeypatch, {"district_9": "1"})
    assert "district_9" in str(getattr(err.value, "extensions", err.value))


def test_an_opened_field_is_checked_by_the_contract_of_its_base_input(monkeypatch):
    with pytest.raises(Exception) as err:
        _take(monkeypatch, {"district_3": "abc"})  # district takes digits only
    assert "district_3" in str(getattr(err.value, "extensions", err.value))


def test_the_amendment_cap_is_unchanged_for_a_card_without_repeat(monkeypatch):
    values = {"plain": "x", **{f"k{i}": "1" for i in range(amend.MAX_AMENDMENTS)}}  # 33 names
    with pytest.raises(Exception) as err:
        _take(monkeypatch, values, definition=_definition(plain=True))
    assert str(amend.MAX_AMENDMENTS) in str(getattr(err.value, "extensions", err.value))


def test_a_repeat_card_allows_more_amendments_than_the_plain_cap(monkeypatch):
    board = {"shops": {"rows_derived": [{"list": [{"code": f"S{n}"} for n in range(1, 41)]}]}}
    definition = _definition(repeat=_repeat(max=50))
    values = {f"district_{k}": str(k) for k in range(2, 41)}  # 39 > MAX_AMENDMENTS (32)
    done, _ = _take(monkeypatch, values, definition, board)
    assert len(done) == 39 > amend.MAX_AMENDMENTS


def test_fold_puts_the_opened_fields_into_a_tree_the_steps_can_read():
    step = _definition()["steps"][1]
    amended = {"district_2": "77", "ward_2": "5", "district_3": "88", "plain": "p", "district": "1"}
    assert fold_repeats(amended, step) == {"shop_edits": {"2": {"district": "77", "ward": "5"},
                                                          "3": {"district": "88"}}}


def test_fold_is_empty_without_into_or_without_repeat():
    no_into = _definition(repeat=_repeat(into=None))["steps"][1]
    assert fold_repeats({"district_2": "1"}, no_into) == {}
    assert fold_repeats({"district_2": "1"}, _definition(plain=True)["steps"][1]) == {}


def test_an_amended_opened_field_runs_again_the_step_that_reads_the_tree():
    definition = _definition()
    folded = fold_repeats({"district_2": "77"}, definition["steps"][1])
    ids = [s["id"] for s in amend.dependent_steps(definition["steps"], "approve",
                                                  {"district_2": "77", **folded})]
    assert ids == ["reader"]


def test_the_lint_refuses_a_bad_declaration():
    ok = _definition()
    assert repeat_problems(ok) == []
    assert repeat_problems(_definition(repeat=_repeat(over="not a ref")))
    assert repeat_problems(_definition(repeat=_repeat(start=0)))
    assert repeat_problems(_definition(repeat=_repeat(max=0)))
    assert repeat_problems(_definition(repeat=_repeat(max=201)))
    assert repeat_problems(_definition(extra_inputs=[{"name": "district_2", "type": "string"}]))


def _with_suggestion(ref: str) -> dict:
    definition = _definition()
    for step in definition["steps"]:
        for entry in step.get("editable_inputs") or []:
            if isinstance(entry, dict) and "repeat" in entry:
                entry["suggested"] = ref
    return definition


def test_the_lint_refuses_a_suggestion_that_is_the_first_element_s_for_every_field():
    """#2648 (TADS-68012): a repeat entry suggesting one fixed ref prefills element 1's value in
    every opened field, and an approval sends it as that element's value."""
    assert any("same for every element" in p for p in repeat_problems(_with_suggestion("${shops.rows_derived.0.sug}")))
    for ref in ("${shops.rows_derived.{i}.sug}", "${list_{k}}", "${sug{s}}"):
        assert repeat_problems(_with_suggestion(ref)) == [], ref


def test_the_card_json_is_serialisable(monkeypatch):
    fields, _ = _fields(monkeypatch, _definition())
    json.dumps(fields)
