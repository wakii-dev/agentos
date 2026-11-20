"""Confirm card "Sửa" (spec ams-inc-15-1-aegis): the card carries its inputs as a form.

Pure (no PG): ``chat_card_form.edit_form`` + ``chat_cards.confirm_from_plan(edit_form=…)`` +
the published ``chat-card`` schema. The re-plan path itself (form → gateway → NEW confirm
card with a new ``plan_hash``) is the existing ``ChatBody.form`` turn, covered by
``test_kb_chat_intent_routes.py``.
"""
from __future__ import annotations

from datetime import date

import pytest

from services.runtime.ai import chat_cards as cards
from services.runtime.ai import chat_card_schema as schema
from services.runtime.ai.chat_card_form import EDIT_SUBMIT_LABEL, edit_form
from services.tests.test_chat_cards_schema import ACCESS_DEFINITION, _jsonschema_validate, _Plan

TODAY = date(2026, 10, 16)


def _plan(**params):
    plan = _Plan(target="workflow:wf_access", plan_hash="sha256:ab12", turn_id="kbt_1",
                 params=params)
    plan.missing, plan.context_refs = (), {}
    return plan


def test_edit_form_holds_every_input_prefilled_from_the_parked_plan():
    plan = _plan(username="nguyenvana", access_request="xem TADS", priority="urgent")
    form = edit_form(ACCESS_DEFINITION, plan, title="Xin quyền", today=TODAY)
    by_name = {f["name"]: f for f in form["fields"] + form["advanced"]}
    assert by_name["username"]["value"] == "nguyenvana"
    assert by_name["access_request"]["value"] == "xem TADS"
    assert by_name["priority"]["value"] == "urgent"
    assert "jira_project" in by_name  # an optional input NOT in the plan is editable too
    assert "w1_ticket" not in by_name  # handoff_only never a field
    assert form["form_id"] == "workflow:wf_access" and form["turn_id"] == "kbt_1"
    assert form["submit_label"] == EDIT_SUBMIT_LABEL


def test_edit_form_is_none_without_definition_inputs():
    assert edit_form({}, _plan(), title="x", today=TODAY) is None
    assert edit_form(None, _plan(), title="x", today=TODAY) is None


def test_confirm_card_carries_edit_form_and_validates_against_the_published_schema():
    plan = _plan(username="nguyenvana", access_request="xem TADS")
    form = edit_form(ACCESS_DEFINITION, plan, title="Xin quyền", today=TODAY)
    card = cards.confirm_from_plan(plan, definition=ACCESS_DEFINITION, title="Xác nhận",
                                   edit_form=form)
    assert card["edit_form"] == form
    _jsonschema_validate(card)


def test_confirm_card_without_edit_form_is_unchanged():
    card = cards.confirm_from_plan(_plan(username="a"), definition=ACCESS_DEFINITION)
    assert "edit_form" not in card
    _jsonschema_validate(card)


def test_a_malformed_edit_form_is_refused_loudly():
    plan = _plan(username="a")
    with pytest.raises(schema.CardSchemaError):
        cards.confirm_from_plan(plan, definition=ACCESS_DEFINITION,
                                edit_form={"card": "form", "form_id": "x"})


def test_park_side_helper_gives_a_workflow_run_its_form_and_nothing_else_one():
    """``surface_cowork._edit_form_of``: only a plain ``run_workflow`` plan is editable."""
    from services.runtime.ai import surface_cowork

    plan = _plan(username="nguyenvana")
    form = surface_cowork._edit_form_of(plan, ACCESS_DEFINITION, "Xin quyền", "t1")
    assert form is not None and form["card"] == "form"
    plan.kind = "run_sheet"
    assert surface_cowork._edit_form_of(plan, ACCESS_DEFINITION, "Xin quyền", "t1") is None
