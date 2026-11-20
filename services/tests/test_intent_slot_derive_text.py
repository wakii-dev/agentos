"""#2074 — inputs read from the TEXT of a ticket before the run, and asked in chat when absent.

Red when reverted:
  * a ``from_tool`` step's ``pattern`` reads its value(s) IN the texts taken (several ``take``
    pointers, in order): one value fills the input; none / two different ones leave it asked
    with the reason; a pattern without a ``value`` group, a non-pointer take is refused;
  * an array input with ``items.pattern`` takes EVERY value the pattern finds (the second
    pass now fills a list input), each element checked by its pattern;
  * ``x-agentos-chat-required``: the chat plan counts the optional input missing and the form
    marks it required; the run door / a hand-off still sees it optional;
  * the shop / SKU of a ticket written as the FADS template (Jira table, bold label,
    ``[shop]`` summary prefix) are read before the run; a ticket without them is asked.
Synthetic tickets only (no real shop / SKU / person).
"""
from __future__ import annotations

from datetime import date

import pytest

from services.runtime.intent import slot_derive
from services.runtime.intent.slot_derive_spec import DeriveSpecError, parse, step_values
from services.runtime.intent.slots import fill_deterministic, spec_from_input
from services.runtime.tools.mcp_client_hub import McpCallError

READ = {"server": "jira-requester-read", "tool": "jira_get_issue",
        "args": {"issue_key": "{slot.issue_key}"}, "take": ["/summary", "/description"]}
SHOP_RX = (r"(?i)(?:(?:m[ãa]\s*shop|shop|c[ửu]a\s*h[àa]ng)[\s|*:#.\-]*|^\s*\[)"
           r"(?P<value>[0-9]{5})(?![0-9])")
SKU_RX = r"(?<![0-9])(?P<value>[0-9]{8})(?![0-9])"
DECLARED = {"shop_code": {"from_tool": [{**READ, "pattern": SHOP_RX}]},
            "skus": {"from_tool": [{**READ, "pattern": SKU_RX}]}}
INPUTS = [
    {"name": "issue_key", "label": "Mã ticket Jira", "pattern": "^[A-Z][A-Z0-9_]+-[A-Z0-9]+$"},
    {"name": "shop_code", "label": "Mã shop", "required": False, "pattern": "^[0-9]{5}$",
     "x-agentos-chat-required": True, "x-agentos-derive": DECLARED["shop_code"]},
    {"name": "skus", "label": "Các mã sản phẩm (SKU)", "type": "array", "required": False,
     "items": {"type": "string", "pattern": "^[0-9]{8}$"}, "x-agentos-chat-required": True,
     "x-agentos-derive": DECLARED["skus"]},
]
SPECS = tuple(spec_from_input(i) for i in INPUTS)
TICKETS = {
    "FADS-1": {"summary": "Boom giá không hiển thị thông tin",
               "description": "||Shop|99901|\r\n||SKU|99000101 & 99000102|\r\n"
                              "||Mô tả lỗi|Shop có tồn từ 10:36 20/10|"},
    "FADS-2": {"summary": "[99902] Không in được boom cấu hình",
               "description": "||*Shop*|99902|\n||*SKU*|99000103|"},
    "FADS-3": {"summary": "Không in được boom", "description": "||Mô tả lỗi|trắng thông tin|"},
    "FADS-4": {"summary": "Shop 99901 và shop 99902 không in boom SKU 99000101",
               "description": ""},
}


@pytest.fixture
def calls(monkeypatch):
    seen: list = []

    async def fake(conn, step, args, **kw):
        seen.append((step.tool, dict(args)))
        if args["issue_key"] not in TICKETS:
            raise McpCallError("Không tìm thấy ticket.", reason="http")
        return TICKETS[args["issue_key"]]

    monkeypatch.setattr(slot_derive, "call_read_tool", fake)
    monkeypatch.setattr(slot_derive, "tenant_today", lambda tenant_id: date(2026, 11, 14))
    return seen


def _two_passes(text, given=None):
    derived = slot_derive.prepare(
        None, SPECS, label="workflow:wf", tenant_id="t1", text=text, given=given,
        principal_token="tok", principal_sub="u1", declarations=DECLARED,
        hosts_of=lambda tenant, name: frozenset())
    filled = derived.settle(fill_deterministic(SPECS, text, today=date(2026, 11, 14),
                                               given=derived.given))
    from_slots = slot_derive.prepare_from_slots(SPECS, filled, reads=derived.reads)
    return from_slots, from_slots.settle(filled)


def test_a_pattern_reads_the_values_in_every_text_taken():
    step = parse({"from_tool": [{**READ, "pattern": SKU_RX}]}).slot_steps[0]
    assert step_values(step, TICKETS["FADS-1"]) == ["99000101", "99000102"]
    assert step_values(step, {"summary": "SKU 99000103", "description": "99000103"}) == [
        "99000103"]  # one value, however often it is written
    plain = parse({"from_tool": [{**READ, "take": "/summary"}]}).slot_steps[0]
    assert step_values(plain, TICKETS["FADS-3"]) == ["Không in được boom"]  # no pattern: as is


@pytest.mark.parametrize("raw", [
    {"from_tool": [{**READ, "pattern": "[0-9]{5}"}]},       # no (?P<value>…)
    {"from_tool": [{**READ, "pattern": "(?P<value>[0-9"}]},  # does not compile
    {"from_tool": [{**READ, "take": ["/summary", "description"]}]},  # not a pointer
    {"from_tool": [{**READ, "take": []}]},
])
def test_a_malformed_text_declaration_is_refused(raw):
    with pytest.raises(DeriveSpecError):
        parse(raw)


@pytest.mark.parametrize(("key", "shop", "skus"), [
    ("FADS-1", "99901", ["99000101", "99000102"]),  # Jira table cell
    ("FADS-2", "99902", ["99000103"]),              # bold label + [shop] prefix (same code)
])
def test_the_shop_and_skus_are_read_from_the_ticket_before_the_run(calls, key, shop, skus):
    from_slots, filled = _two_passes(f"{key} shop báo không in được boom")
    assert (filled.params["shop_code"], filled.params["skus"]) == (shop, skus)
    assert from_slots.derived_from == {"shop_code": "issue_key", "skus": "issue_key"}
    assert len(calls) == 1  # one ticket read for both inputs


def test_a_ticket_without_them_leaves_both_asked_with_the_reason(calls):
    from_slots, filled = _two_passes("FADS-3 shop báo không in được boom")
    assert "shop_code" not in filled.params and "skus" not in filled.params
    assert set(from_slots.reasons) == {"shop_code", "skus"}
    assert "«FADS-3»" in from_slots.reasons["shop_code"]


def test_two_different_shops_in_the_ticket_are_asked_never_guessed(calls):
    from_slots, filled = _two_passes("FADS-4 không in được boom")
    assert "shop_code" not in filled.params and "shop_code" in from_slots.reasons
    assert filled.params["skus"] == ["99000101"]


def test_values_typed_in_the_sentence_win_over_the_ticket(calls):
    _, filled = _two_passes("FADS-1 shop 99909 không in boom SKU 99000109")
    assert (filled.params["shop_code"], filled.params["skus"]) == ("99909", ["99000109"])


def test_a_word_is_never_read_as_a_sku():
    filled = fill_deterministic(SPECS, "FADS-1 không in được boom hotsale",
                                today=date(2026, 11, 14))
    assert "skus" not in filled.params


def _plan(text):
    from services.runtime.intent.plan import TargetSchema, compile_plan

    from_slots, filled = _two_passes(text)
    required = tuple(s.name for s in SPECS if s.required) + ("shop_code", "skus")
    schema = TargetSchema(required=required, optional=(), source="workflow", fields=SPECS)
    return compile_plan(label="workflow:wf", turn_id="t1", label_source="pinned",
                        confidence=1.0, schema=schema, inputs=filled.params,
                        context_refs=from_slots.context_refs(filled.context_refs()))


def test_chat_required_inputs_are_asked_in_chat_and_optional_to_run(calls, monkeypatch):
    from services.runtime.ai.chat_card_form import missing_form
    from services.runtime.intent import plan as plan_mod
    from services.runtime.triggers.targets import check_declared_inputs

    monkeypatch.setattr("services.runtime.report_delivery.template_store.is_stored_input",
                        lambda item: False)
    specs = plan_mod._workflow_slot_specs(None, INPUTS, workflow_id="wf", tenant_id="t1")
    assert {s.name: s.required for s in specs} == {"issue_key": True, "shop_code": True,
                                                   "skus": True}
    plan = _plan("FADS-3 shop báo không in được boom")
    assert plan.missing == ("shop_code", "skus")
    card = missing_form({"inputs": INPUTS}, plan, title="INC", text="", today=date(2026, 11, 14))
    fields = {f["name"]: f for f in card["fields"]}
    assert fields["shop_code"]["required"] is True and fields["skus"]["required"] is True
    assert "«FADS-3»" in fields["shop_code"]["note"]
    check_declared_inputs({"inputs": INPUTS}, {"issue_key": "FADS-3"})  # a hand-off runs
    assert _plan("FADS-1 shop báo không in được boom").missing == ()
