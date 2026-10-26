"""R-4 (spec leave-request-aegis) — S4 loads read-tool choices once per turn.

Red when reverted:
  * a loaded slot is filled from a LABEL in the turn and the plan carries the VALUE;
  * a caller answer naming a label becomes its value; one outside the list is dropped
    with a Vietnamese reason (the slot stays missing);
  * a source that fails (tool error / policy) leaves the slot missing with a reason,
    drops any caller value for it, and is never read from the text (no guessed code);
  * one source is called once per turn even when two slots share it;
  * the form offers the loaded labels; the confirm card shows the label of the code.
Synthetic data only.
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from services.runtime.intent import slot_options
from services.runtime.intent.slots import fill_deterministic, spec_from_input
from services.runtime.tools import mcp_options
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_options import OPTIONS_FROM_KEY

SOURCE = {"server": "hr-svc", "tool": "listTypes", "items": "/types",
          "value": "code", "label": "name"}
PAIRS = [("ODY", "Phép năm"), ("SCK", "Nghỉ ốm")]
SPECS = (spec_from_input({"name": "kind", "label": "Loại", OPTIONS_FROM_KEY: SOURCE}),
         spec_from_input({"name": "note", "type": "string", "required": False}))


@pytest.fixture
def calls(monkeypatch):
    seen: list = []

    async def fake(conn, **kw):
        seen.append(kw)
        return list(PAIRS)

    monkeypatch.setattr(mcp_options, "load_options", fake)
    return seen


def _prepare(given=None, specs=SPECS):
    return slot_options.prepare(None, specs, label="workflow:wf", tenant_id="t1",
                                given=given, principal_token="tok", principal_sub="u1")


def test_a_label_in_the_turn_fills_the_value(calls):
    specs, given, refs = _prepare()
    filled = fill_deterministic(specs, "cho em nghỉ phép năm", today=date(2026, 10, 26),
                                given=given)
    assert filled.params == {"kind": "ODY"}
    assert refs == {slot_options.CHOICES_KEY: {"kind": [["ODY", "Phép năm"],
                                                        ["SCK", "Nghỉ ốm"]]}}
    assert calls[0]["principal_token"] == "tok"


def test_a_caller_label_becomes_its_value(calls):
    _, given, refs = _prepare({"kind": "nghi om", "note": "x"})
    assert given == {"kind": "SCK", "note": "x"}
    assert slot_options.REASONS_KEY not in refs


def test_an_answer_outside_the_list_is_not_accepted(calls):
    specs, given, refs = _prepare({"kind": "Phép bay"})
    assert "kind" not in given
    assert "không có trong danh sách «Loại»" in refs[slot_options.REASONS_KEY]["kind"]
    filled = fill_deterministic(specs, "phép bay", today=date(2026, 10, 26), given=given)
    assert "kind" not in filled.params


@pytest.mark.parametrize("exc", [
    McpCallError("Hệ thống không phản hồi.", reason="timeout"),
    mcp_options.OptionsSourceError("listTypes không phải công cụ đọc."),
])
def test_a_failed_source_leaves_the_slot_missing_with_a_reason(monkeypatch, exc):
    async def boom(conn, **kw):
        raise exc

    monkeypatch.setattr(mcp_options, "load_options", boom)
    specs, given, refs = _prepare({"kind": "ODY"})
    assert "kind" not in given  # an unchecked value is never forwarded
    reason = refs[slot_options.REASONS_KEY]["kind"]
    assert reason.startswith("Em chưa lấy được danh sách «Loại»") and str(exc) in reason
    filled = fill_deterministic(specs, "nghỉ ODY phép năm", today=date(2026, 10, 26),
                                given=given)
    assert "kind" not in filled.params  # nor read from the text
    plan = SimpleNamespace(missing=("kind",), context_refs=refs)
    assert slot_options.question(plan).endswith(reason)


def test_one_source_is_called_once_per_turn(calls):
    twin = spec_from_input({"name": "kind2", OPTIONS_FROM_KEY: SOURCE})
    _prepare(specs=(*SPECS, twin))
    assert len(calls) == 1


def test_a_slot_without_the_keyword_is_untouched(calls):
    plain = (spec_from_input({"name": "bank", "values": ["MB", "VCB"]}),)
    specs, given, refs = _prepare({"bank": "MB"}, specs=plain)
    assert specs == plain and given == {"bank": "MB"} and refs == {} and calls == []


def test_the_form_offers_labels_and_the_card_shows_the_label(calls):
    from services.runtime.ai import chat_cards

    _, given, refs = _prepare({"kind": "ODY"})
    plan = SimpleNamespace(params=given, context_refs=refs, missing=(), plan_hash="h",
                           delegation_level=0)
    definition = {"inputs": [{"name": "kind", "label": "Loại", OPTIONS_FROM_KEY: SOURCE}]}
    shown = slot_options.with_choices(definition, plan)
    assert shown["inputs"][0]["values"] == ["Phép năm", "Nghỉ ốm"]
    assert slot_options.shown_params(plan) == {"kind": "Phép năm"}
    card = chat_cards.confirm_from_plan(plan, definition=definition)
    assert card["rows"][0] == {"label": "Loại", "value": "Phép năm"}
