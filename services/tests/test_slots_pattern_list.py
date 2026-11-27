"""Chat slot kind "pattern list" (spec ams-inc-08-1-aegis AD-51): an ``array`` input whose
``items`` declare a ``pattern`` takes every distinct matching value of the turn, in order —
never ambiguous by count; a value it takes is no single-value slot's reading; the element
contract is checked on the chat form and at the hand-off door (fail loud)."""
from __future__ import annotations

from datetime import date

import pytest

from services.runtime.ai.chat_card_form import value_problems
from services.runtime.intent import slots
from services.runtime.intent.slots import fill_deterministic, spec_from_input, spec_from_property
from services.runtime.triggers.targets import SpawnRefused, check_declared_inputs

TODAY = date(2026, 11, 12)
CODE = "^[0-9]{20,25}$"
A, B = "90000000000000000000001", "90000000000000000000002"
TURN = f"FADS-1 đơn {A} và {B}, nhắc lại {A}"
TICKET = {"name": "issue_key", "pattern": "^[A-Z][A-Z0-9_]+-[0-9]+$"}
ONE = {"name": "order_code", "pattern": CODE, "required": False}
MANY = {"name": "order_codes", "type": "array", "required": False,
        "items": {"type": "string", "pattern": CODE}}


def _fill(inputs, text=TURN, **kw):
    return fill_deterministic([spec_from_input(i) for i in inputs], text, today=TODAY, **kw)


def test_kind_needs_an_item_pattern():
    assert spec_from_input(MANY).kind == slots.KIND_PATTERN_LIST
    assert spec_from_input({"name": "xs", "type": "array"}).kind == slots.KIND_NONE
    prop = spec_from_property("xs", {"type": "array", "items": {"pattern": CODE}}, required=True)
    assert prop.kind == slots.KIND_PATTERN_LIST and prop.item_pattern == CODE


def test_two_codes_fill_the_list_in_order_without_repeats():
    res = _fill([TICKET, MANY])
    assert res.params == {"issue_key": "FADS-1", "order_codes": [A, B]}
    assert res.ambiguous == () and res.sources["order_codes"] == slots.SOURCE_TEXT


def test_the_list_takes_its_values_from_a_single_slot_of_the_same_shape():
    """order_code (one value) + order_codes (list), same pattern: the list takes every code,
    the single slot is left empty, never ambiguous — for one code and for two."""
    for text, want in ((TURN, [A, B]), (f"FADS-1 đơn {A}", [A])):
        res = _fill([TICKET, ONE, MANY], text)
        assert res.params == {"issue_key": "FADS-1", "order_codes": want}
        assert res.ambiguous == ()


def test_without_a_list_slot_two_codes_stay_ambiguous():
    res = _fill([TICKET, ONE])
    assert res.params == {"issue_key": "FADS-1"} and res.ambiguous == ("order_code",)


def test_a_caller_list_still_claims_the_codes_of_the_turn():
    res = _fill([TICKET, ONE, MANY], given={"order_codes": f"{B}; {B}\n{A}"})
    assert res.params["order_codes"] == [B, A] and "order_code" not in res.params
    assert res.ambiguous == () and res.sources["order_codes"] == slots.SOURCE_CALLER


def test_a_blank_caller_list_is_no_value_and_is_not_reread():
    res = _fill([MANY], given={"order_codes": "  "})
    assert "order_codes" not in res.params


def test_a_value_two_list_slots_read_leaves_both_asked():
    other = {**MANY, "name": "ref_codes", "items": {"pattern": "^[0-9]{23}$"}}
    res = _fill([MANY, other])
    assert res.params == {} and set(res.ambiguous) == {"order_codes", "ref_codes"}


def test_no_match_leaves_the_list_unfilled():
    assert _fill([MANY], "kiểm tra giúp em ticket FADS-1").params == {}


def test_form_checks_each_element():
    definition = {"inputs": [MANY]}
    assert value_problems(definition, {"order_codes": f"{A}, {B}"}) == {}
    assert value_problems(definition, {"order_codes": [A]}) == {}
    bad = value_problems(definition, {"order_codes": f"{A}, 12"})
    assert "«12»" in bad["order_codes"]


HANDOFF = {"inputs": [{**MANY, "name": "order_codes"}]}


def test_handoff_door_accepts_matching_elements():
    check_declared_inputs(HANDOFF, {"order_codes": [A, B]})
    check_declared_inputs(HANDOFF, {"order_codes": []})


@pytest.mark.parametrize("value", [[A, "12"], [A, 3]])
def test_handoff_door_refuses_an_element_off_the_pattern(value):
    with pytest.raises(SpawnRefused, match="phần tử sai mẫu") as err:
        check_declared_inputs(HANDOFF, {"order_codes": value})
    assert err.value.code == "HandoffInputInvalid"


def test_the_confirm_card_shows_a_list_input_as_its_items():
    """R-15 (T-28): the codes the chat read into a list input are shown "A, B" on the confirm
    card — never Python's ``['A', 'B']``; a scalar value is shown as before."""
    from types import SimpleNamespace

    from services.runtime.ai import chat_cards

    plan = SimpleNamespace(turn_id="t1", plan_hash="sha256:1", effects="read",
                           delegation_level=1, kind="run_workflow", target="workflow:wf_x",
                           params={"order_codes": ["ICT-MOCK-0801", "ICT-MOCK-0806"],
                                   "issue_key": "FADS-1"})
    card = chat_cards.confirm_from_plan(plan, definition={"inputs": [
        {"name": "order_codes", "type": "array", "label": "Các mã đơn hàng"},
        {"name": "issue_key", "type": "string", "label": "Mã ticket Jira"}]})
    rows = {r["label"]: r["value"] for r in card["rows"]}
    assert rows == {"Các mã đơn hàng": "ICT-MOCK-0801, ICT-MOCK-0806", "Mã ticket Jira": "FADS-1"}
    assert chat_cards.row_value_text(["A", None, "", "B"]) == "A, B"
    assert chat_cards.row_value_text(3) == "3"


# ── #2407: an OBJECT input reads as its value, never as a Python repr ────────

_TICKET_DEF = {"inputs": [{"name": "ticket", "label": "Ticket Jira",
                           "x-agentos-derive": {"into": "key"}}]}


def test_object_input_shows_its_into_value_in_the_followup_rows():
    from services.runtime.ai.chat_run_followup import request_rows

    rows = request_rows(_TICKET_DEF, {"ticket": {"key": "FADS-52423"}})
    assert rows == [("Ticket Jira", "FADS-52423")]
    other = request_rows({"inputs": [{"name": "o", "label": "O"}]}, {"o": {"a": 1, "b": "x"}})
    assert other == [("O", "a: 1, b: x")]


def test_object_input_shows_its_into_value_on_the_confirm_card():
    from types import SimpleNamespace

    from services.runtime.ai import chat_cards

    plan = SimpleNamespace(turn_id="t1", plan_hash="sha256:1", effects="read",
                           delegation_level=1, kind="run_workflow", target="workflow:wf_x",
                           params={"ticket": {"key": "FADS-52423"}})
    card = chat_cards.confirm_from_plan(plan, definition=_TICKET_DEF)
    assert {r["label"]: r["value"] for r in card["rows"]} == {"Ticket Jira": "FADS-52423"}
    assert "{" not in card["rows"][0]["value"]
