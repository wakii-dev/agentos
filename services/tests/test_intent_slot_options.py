"""R-4 (spec leave-request-aegis) — S4 loads read-tool choices once per turn.

Red when reverted:
  * a loaded slot is filled from a LABEL in the turn and the plan carries the VALUE;
  * a caller answer naming a label becomes its value; one outside the list is dropped
    with a Vietnamese reason (the slot stays missing);
  * a source that fails (tool error / policy) leaves the slot missing with a reason,
    drops any caller value for it, and is never read from the text (no guessed code);
  * one source is called once per turn even when two slots share it;
  * the form offers the loaded labels; the confirm card shows the label of the code;
  * a choice's hint (spec run-form-options-datepicker R-2) rides in ``value_hints``
    beside ``values`` (same length, ``None`` = no hint) up to the form field — and no
    ``value_hints`` exists when no choice has a hint.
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
from services.runtime.tools.mcp_options import OPTIONS_FROM_KEY, Choice

SOURCE = {"server": "hr-svc", "tool": "listTypes", "items": "/types",
          "value": "code", "label": "name"}
PAIRS = [Choice("ODY", "Phép năm"), Choice("SCK", "Nghỉ ốm")]
HINTED = [Choice("ODY", "Phép năm", "tối đa 12 ngày"), Choice("SCK", "Nghỉ ốm")]
SPECS = (spec_from_input({"name": "kind", "label": "Loại", OPTIONS_FROM_KEY: SOURCE}),
         spec_from_input({"name": "note", "type": "string", "required": False}))


def _fake_load(monkeypatch, choices):
    seen: list = []

    async def fake(conn, **kw):
        seen.append(kw)
        return list(choices)

    monkeypatch.setattr(mcp_options, "load_options", fake)
    return seen

@pytest.fixture
def calls(monkeypatch):
    return _fake_load(monkeypatch, PAIRS)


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
    assert reason.startswith("Em chưa lấy được danh sách «Loại».")
    assert str(exc) not in reason
    filled = fill_deterministic(specs, "nghỉ ODY phép năm", today=date(2026, 10, 26),
                                given=given)
    assert "kind" not in filled.params  # nor read from the text
    plan = SimpleNamespace(missing=("kind",), context_refs=refs)
    assert slot_options.question(plan).endswith(reason)


@pytest.mark.parametrize("reason", ["sso_required", "sso_relogin"])
def test_sign_in_copy_from_the_hub_is_kept(reason):
    message = "Hệ thống X cần anh chị đăng nhập lại bằng tài khoản công ty."
    assert slot_options.load_failure_reason(McpCallError(message, reason=reason), "Loại") == message


@pytest.mark.parametrize(("reason", "suffix"), [
    ("timeout", "Hệ thống chưa trả được dữ liệu, anh chị thử lại sau giúp em."),
    ("http", "Hệ thống chưa trả được dữ liệu, anh chị thử lại sau giúp em."),
    ("auth", "Anh chị nhờ quản trị viên kiểm tra quyền truy cập giúp em."),
    ("not_permitted", "Anh chị nhờ quản trị viên kiểm tra quyền truy cập giúp em."),
    *[(reason, "Anh chị nhờ quản trị viên kiểm tra nguồn danh sách giúp em.")
      for reason in ("source_invalid", "table_unavailable", "policy", "schema", "ssrf", "unknown")],
])
def test_failure_copy_uses_the_reason_without_internal_details(reason, suffix):
    exc = McpCallError("Máy chủ công cụ 'lc-leave' đang tắt.", reason=reason)
    assert slot_options.load_failure_reason(exc, "Loại") == f"Em chưa lấy được danh sách «Loại». {suffix}"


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

# ── hints beside the labels (run-form-options-datepicker R-2) ────────────────

DEFINITION = {"inputs": [{"name": "kind", "label": "Loại", OPTIONS_FROM_KEY: SOURCE},
                         {"name": "note", "type": "string", "required": False}]}

def _plan(refs, given=None):
    return SimpleNamespace(params=given or {}, context_refs=refs, missing=("kind",),
                           plan_hash="h", target="workflow:wf", turn_id="t")

def test_hints_ride_beside_the_labels_up_to_the_form_field(monkeypatch):
    from services.runtime.ai.chat_card_form import missing_form

    _fake_load(monkeypatch, HINTED)
    specs, _, refs = _prepare()
    assert refs[slot_options.CHOICE_HINTS_KEY] == {"kind": {"Phép năm": "tối đa 12 ngày"}}
    assert specs[0].labels == ("Phép năm", "Nghỉ ốm")  # the label is never the hint
    shown = slot_options.with_choices(DEFINITION, _plan(refs))
    assert shown["inputs"][0]["values"] == ["Phép năm", "Nghỉ ốm"]
    assert shown["inputs"][0]["value_hints"] == ["tối đa 12 ngày", None]
    assert "value_hints" not in shown["inputs"][1]
    card = missing_form(DEFINITION, _plan(refs), title="t", text="", today=date(2026, 10, 29))
    field = card["fields"][0]
    assert field["values"] == ["Phép năm", "Nghỉ ốm"]
    assert field["value_hints"] == ["tối đa 12 ngày", None]

def test_no_hint_means_no_value_hints(calls):
    _, _, refs = _prepare()
    assert slot_options.CHOICE_HINTS_KEY not in refs
    shown = slot_options.with_choices(DEFINITION, _plan(refs))
    assert "value_hints" not in shown["inputs"][0]

def test_a_hinted_label_still_maps_to_its_value(monkeypatch):
    _fake_load(monkeypatch, HINTED)
    _, given, _ = _prepare({"kind": "phép năm"})
    assert given == {"kind": "ODY"}

@pytest.mark.parametrize("hints,expected", [
    ([3, None], ["3", None]),
    (["chỉ một"], None),  # not as long as values ⇒ ignored
    ("tối đa", None),
])
def test_the_form_field_copies_value_hints_only_beside_values(hints, expected):
    from services.runtime.ai.chat_card_form import _build_field

    spec = {"name": "kind", "values": ["A", "B"], "value_hints": hints}
    field = _build_field(spec, params={}, text="", today=date(2026, 10, 29))
    assert field.get("value_hints") == expected
    assert field["values"] == ["A", "B"]
