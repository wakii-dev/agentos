"""#2113 — what the chat form says about inputs read from another input (R-21).

(1) The source WAS read but holds no usable value for an input ⇒ the note says so; it
never says the source could not be looked up («Em không tra được «FADS-…»»).
(2) Several inputs read from the same source ⇒ ONE «Để trống …» note, not one per field.
Pure: the read tool is a stub, no database."""
from __future__ import annotations

from datetime import date

import pytest

from services.runtime.ai.chat_card_form import form_from_definition
from services.runtime.intent import slot_derive
from services.runtime.intent.slots import SlotFill, SOURCE_TEXT, spec_from_input

TODAY = date(2026, 11, 15)
READ_ISSUE = {"server": "jira-requester-read", "tool": "jira_get_issue",
              "args": {"issue_key": "{slot.issue_key}"}}
INPUTS = [
    {"name": "issue_key", "label": "Mã ticket Jira", "pattern": "^[A-Z][A-Z0-9_]+-[0-9]+$"},
    {"name": "project_key", "label": "Project Jira", "x-agentos-derive": {
        "from_slot": {"slot": "issue_key", "pattern": "^(?P<value>[A-Z][A-Z0-9_]*)-"}}},
    {"name": "issue_type", "label": "Loại ticket", "x-agentos-derive": {
        "from_tool": [{**READ_ISSUE, "take": "/issuetype"}]}},
    {"name": "shop_code", "label": "Mã shop", "pattern": "^[0-9]{5}$", "x-agentos-derive": {
        "from_tool": [{**READ_ISSUE, "take": "/summary",
                       "pattern": "shop[ :]*(?P<value>[0-9]{5})"}]}},
]
SPECS = tuple(spec_from_input(i) for i in INPUTS)
DECLARED = {i["name"]: i["x-agentos-derive"] for i in INPUTS if "x-agentos-derive" in i}


@pytest.fixture
def ticket(monkeypatch):
    """The ticket IS readable: a type, and a summary naming no shop («All shop»)."""
    async def read(conn, step, args, **kw):
        return {"key": args["issue_key"], "issuetype": "Incident",
                "summary": "All shop không in được boom"}

    monkeypatch.setattr(slot_derive, "call_read_tool", read)
    monkeypatch.setattr(slot_derive, "tenant_today", lambda tenant_id: TODAY)


def _reasons() -> dict[str, str]:
    reads = slot_derive.TurnReads(None, "workflow:wf", tenant_id="t1",
                                  principal_token="tok", declarations=DECLARED)
    filled = SlotFill({"issue_key": "FADS-33283"}, {"issue_key": SOURCE_TEXT})
    from_slots = slot_derive.prepare_from_slots(SPECS, filled, reads=reads)
    assert from_slots.values["issue_type"] == "Incident"  # the ticket was read
    return from_slots.reasons


def test_a_ticket_read_without_the_value_never_says_it_could_not_be_looked_up(ticket):
    reasons = _reasons()
    assert reasons == {"shop_code": "Em đã đọc «FADS-33283» nhưng chưa thấy «Mã shop» trong "
                                    "đó — anh chị nhập giúp em."}
    card = form_from_definition({"inputs": INPUTS}, form_id="workflow:wf", turn_id="t1",
                                plan_hash="h", title="x", today=TODAY,
                                params={"issue_key": "FADS-33283"},
                                only=["shop_code"], notes=reasons)
    note = next(f for f in card["fields"] if f["name"] == "shop_code")["note"]
    assert "không tra được" not in note and "đã đọc «FADS-33283»" in note


def test_a_source_that_is_not_a_ticket_is_still_said_unreadable(ticket):
    reads = slot_derive.TurnReads(None, "workflow:wf", tenant_id="t1",
                                  principal_token="tok", declarations=DECLARED)
    filled = SlotFill({"issue_key": "1234"}, {"issue_key": SOURCE_TEXT})
    reasons = slot_derive.prepare_from_slots(SPECS, filled, reads=reads).reasons
    assert reasons["project_key"].startswith("Em không tra được «1234»")


def test_fields_read_from_one_source_share_one_note():
    card = form_from_definition({"inputs": INPUTS}, form_id="workflow:wf", turn_id="t1",
                                plan_hash="h", title="x", today=TODAY,
                                only=["issue_key", "project_key", "issue_type", "shop_code"])
    fields = {f["name"]: f for f in card["fields"]}
    notes = [f.get("note") for f in card["fields"] if f.get("note")]
    assert notes == ["Để trống ô này và «Loại ticket», «Mã shop», em tự lấy từ "
                     "«Mã ticket Jira»."]
    assert fields["issue_key"]["required"] is True
    assert [fields[n]["required"] for n in ("project_key", "issue_type", "shop_code")] == [
        False, False, False]


def test_one_field_read_from_a_source_keeps_the_short_note():
    card = form_from_definition({"inputs": INPUTS}, form_id="workflow:wf", turn_id="t1",
                                plan_hash="h", title="x", today=TODAY,
                                only=["issue_key", "issue_type"])
    note = next(f for f in card["fields"] if f["name"] == "issue_type")["note"]
    assert note == "Để trống, em tự lấy từ «Mã ticket Jira»."


def _reasons_for(monkeypatch, summary: str, inputs: list[dict]) -> dict[str, str]:
    async def read(conn, step, args, **kw):
        return {"key": args["issue_key"], "issuetype": "Incident", "summary": summary}

    monkeypatch.setattr(slot_derive, "call_read_tool", read)
    specs = tuple(spec_from_input(i) for i in inputs)
    declared = {i["name"]: i["x-agentos-derive"] for i in inputs if "x-agentos-derive" in i}
    reads = slot_derive.TurnReads(None, "workflow:wf", tenant_id="t1",
                                  principal_token="tok", declarations=declared)
    filled = SlotFill({"issue_key": "FADS-33283"}, {"issue_key": SOURCE_TEXT})
    return slot_derive.prepare_from_slots(specs, filled, reads=reads).reasons


def test_several_values_on_the_ticket_are_said_as_such(monkeypatch):
    """Review P3-1: only "read, value absent" is READ_MISSING; several values keep their
    own words (and never «không tra được»)."""
    reasons = _reasons_for(monkeypatch, "shop 30258 và shop 30259 không in được", INPUTS)
    assert reasons["shop_code"] == ("Em chưa suy ra được «Mã shop» từ «FADS-33283» (hệ thống "
                                    "trả về nhiều giá trị).")


def test_a_value_the_input_refuses_is_said_as_such(monkeypatch):
    inputs = [INPUTS[0], {**INPUTS[1], "pattern": "^[A-Z]{2}$"}]
    reasons = _reasons_for(monkeypatch, "x", inputs)
    assert reasons["project_key"] == ("Em chưa suy ra được «Project Jira» từ «FADS-33283» "
                                      "(«FADS» không đúng định dạng).")
