"""IR-7 (T-11) — the light-tier slot proposal is checked, grounded, and optional.

Red when reverted:
  * a value that breaks the slot schema (pattern / enum / type) is refused;
  * a value the user did not write is refused (R-9: no silent fill), a redaction
    sentinel is refused;
  * the model is asked ONLY for empty string/enum/number slots — never for an ambiguous
    slot, never for a date — and only when the tenant switch is on;
  * a model fault asks the user (metered), it never raises into the turn;
  * the call goes through the ONE LLM door (``ai.gateway.call_tool``) with feature
    ``intent.slot_fill`` routed to the light tier;
  * the accepted values pass the output guard (R-4, #1607) with the turn's surface —
    a block or a guard fault drops them and the slots are asked (fail-closed).
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from services.runtime.ai.llm_feature_tier import FEATURE_TIER
from services.runtime.intent import slot_model, slots
from services.runtime.intent.slots import SlotSpec

TODAY = date(2026, 10, 25)
CODE = SlotSpec("ma", pattern=r"^INC\d{7}$")
BANK = SlotSpec("bank", type="enum", choices=("MBBank", "VNPay"))
QTY = SlotSpec("so_luong", type="integer")
NAME = SlotSpec("cua_hang")


def test_values_are_schema_checked_and_grounded():
    text = "phiếu INC0012345 cửa hàng Quận 7 số lượng 12"
    ok, refused = slot_model.validate(
        [CODE, BANK, QTY, NAME],
        {"ma": "INC0012345", "bank": "Vietcombank", "so_luong": 12, "cua_hang": "Quận 7"},
        text)
    assert ok == {"ma": "INC0012345", "so_luong": 12, "cua_hang": "Quận 7"}
    assert refused == ["bank"]
    ok, refused = slot_model.validate([NAME, QTY], {"cua_hang": "Quận 1", "so_luong": 13},
                                      text)
    assert ok == {} and refused == ["cua_hang", "so_luong"]
    ok, refused = slot_model.validate([NAME], {"cua_hang": "«NAME_1»"}, "gửi «NAME_1»")
    assert ok == {} and refused == ["cua_hang"]


def test_the_tool_schema_only_names_open_slots_and_allows_null():
    schema = slot_model.tool_schema([CODE, BANK])["input_schema"]
    assert set(schema["properties"]) == {"ma", "bank"}
    assert schema["additionalProperties"] is False
    assert None in schema["properties"]["bank"]["enum"]
    assert schema["properties"]["ma"]["pattern"] == r"^INC\d{7}$"


def test_the_feature_routes_to_the_light_tier():
    assert FEATURE_TIER[slot_model.FEATURE] == "light"


def _fake_call_tool(monkeypatch, data, seen):
    import services.runtime.ai.gateway as ai_gateway

    def _call_tool(llm, **kw):
        seen.append(kw)
        return SimpleNamespace(data=data)

    monkeypatch.setattr(ai_gateway, "call_tool", _call_tool)


def _fake_output_guard(monkeypatch, action="allow", seen=None):
    from services.runtime.ai import guard

    def _check_output(question, answer, **kw):
        if seen is not None:
            seen.append({"question": question, "answer": answer, **kw})
        if action == "raise":
            raise RuntimeError("guard endpoint down")
        return SimpleNamespace(action=action)

    monkeypatch.setattr(guard, "check_output", _check_output)


def test_only_empty_text_slots_reach_the_model_and_only_when_switched_on(monkeypatch):
    seen: list = []
    _fake_call_tool(monkeypatch, {"cua_hang": "Quận 7"}, seen)
    _fake_output_guard(monkeypatch)
    specs = [SlotSpec("ngay", type="date"), CODE, NAME]
    text = "cửa hàng Quận 7, phiếu INC0000001 và INC0000002"
    off = slots.fill(specs, text, tenant_id="fptshop", today=TODAY)
    assert seen == [] and off.params == {}
    on = slots.fill(specs, text, tenant_id="fptshop", today=TODAY, model_fill=True,
                    llm=object())
    assert list(seen[0]["tool"]["input_schema"]["properties"]) == ["cua_hang"]
    assert seen[0]["feature"] == "intent.slot_fill" and seen[0]["restore"] is False
    assert on.params == {"cua_hang": "Quận 7"} and on.sources == {"cua_hang": "model"}
    assert on.ambiguous == ("ma",)


def test_a_model_fault_asks_instead_of_raising(monkeypatch):
    import services.runtime.ai.gateway as ai_gateway

    def _boom(*_a, **_k):
        raise RuntimeError("tier down")

    monkeypatch.setattr(ai_gateway, "call_tool", _boom)
    res = slots.fill([NAME], "cửa hàng Quận 7", tenant_id="fptshop", today=TODAY,
                     model_fill=True, llm=object())
    assert res.params == {} and res.refused == ("cua_hang",)


def test_model_values_pass_the_output_guard_with_the_turn_surface(monkeypatch):
    """R-4 (#1607): the values are judged as OUTPUT, on the caller's surface + turn."""
    _fake_call_tool(monkeypatch, {"cua_hang": "Quận 7"}, [])
    judged: list = []
    _fake_output_guard(monkeypatch, "allow", judged)
    res = slots.fill([NAME], "cửa hàng Quận 7", tenant_id="fptshop", today=TODAY,
                     model_fill=True, llm=object(), conn="CONN", surface="teams_chat",
                     turn_id="t-1")
    assert res.params == {"cua_hang": "Quận 7"}
    assert judged == [{"question": "cửa hàng Quận 7", "answer": "cua_hang: Quận 7",
                       "conn": "CONN", "surface": "teams_chat", "tenant_id": "fptshop",
                       "turn_id": "t-1"}]


def test_a_blocked_or_faulted_output_guard_asks_instead_of_filling(monkeypatch):
    """Fail-closed: anything but ``allow`` (block, escalate, a guard fault) drops every
    model value — the slot is asked, never filled with unguarded model output."""
    _fake_call_tool(monkeypatch, {"cua_hang": "Quận 7"}, [])
    for action in ("block", "escalate", "raise"):
        _fake_output_guard(monkeypatch, action)
        res = slots.fill([NAME], "cửa hàng Quận 7", tenant_id="fptshop", today=TODAY,
                         model_fill=True, llm=object())
        assert res.params == {} and res.refused == ("cua_hang",), action
