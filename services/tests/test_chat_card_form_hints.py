"""A form field carries ``value_hints`` beside ``values`` (spec run-form-options-datepicker
R-2): the note a choices source renders per item (``mcp_options.OptionsHint``), handed to
the card by ``slot_options.with_choices``. Display only — the label the person sends back
is unchanged, and an old client that reads only ``values`` keeps working."""
from __future__ import annotations

from datetime import date

from services.runtime.ai.chat_card_form import form_from_definition
from services.runtime.ai.chat_card_schema import validate_card

TODAY = date(2026, 10, 29)


def _card(inputs: list[dict]) -> dict:
    return form_from_definition({"inputs": inputs}, form_id="workflow:wf_x", turn_id="t1",
                                plan_hash="h", title="x", today=TODAY)


def _field(card: dict, name: str) -> dict:
    return next(f for f in card["fields"] if f["name"] == name)


def test_value_hints_ride_beside_values_in_the_same_order():
    card = _card([{"name": "kind", "type": "string", "label": "Loại", "required": True,
                   "values": ["A", "B", "C"], "value_hints": ["tối đa 12 ngày", None, 3]}])
    field = _field(card, "kind")
    assert field["values"] == ["A", "B", "C"]
    assert field["value_hints"] == ["tối đa 12 ngày", None, "3"]
    validate_card(card)  # the published card schema admits the key


def test_a_string_input_that_offers_choices_is_sent_as_an_enum_picker():
    """A pack input sourced by ``x-agentos-options-from`` is declared ``string``; once its
    choices are loaded the field must be an ``enum`` — Cowork draws a picker for ``enum``
    only, so a ``text`` field with ``values`` was a free text box (review MR !95)."""
    card = _card([{"name": "kind", "type": "string", "label": "Loại", "required": True,
                   "values": ["A", "B"], "value_hints": ["tối đa 12 ngày", None]}])
    assert _field(card, "kind")["type"] == "enum"
    validate_card(card)


def test_a_typed_input_with_values_keeps_its_type_and_one_without_values_stays_text():
    card = _card([{"name": "n", "type": "integer", "label": "Số", "required": True,
                   "values": [1, 2]},
                  {"name": "free", "type": "string", "label": "Chữ", "required": True}])
    assert _field(card, "n")["type"] == "integer"
    assert _field(card, "free")["type"] == "text"


def test_without_hints_the_field_has_no_value_hints_key():
    card = _card([{"name": "kind", "type": "string", "label": "Loại", "required": True,
                   "values": ["A", "B"]}])
    assert "value_hints" not in _field(card, "kind")


def test_hints_of_the_wrong_length_are_dropped_not_fatal():
    card = _card([{"name": "kind", "type": "string", "label": "Loại", "required": True,
                   "values": ["A", "B"], "value_hints": ["chỉ một"]}])
    field = _field(card, "kind")
    assert field["values"] == ["A", "B"]
    assert "value_hints" not in field
    validate_card(card)
