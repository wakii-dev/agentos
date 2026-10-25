"""IR-7 (T-11) — the light-tier slot proposal is checked, grounded, and optional.

Red when reverted:
  * a value that breaks the slot schema (pattern / enum / type) is refused;
  * a value the user did not write is refused (R-9: no silent fill), a redaction
    sentinel is refused;
  * the model is asked ONLY for empty string/enum/number slots — never for an ambiguous
    slot, never for a date — and only when the tenant switch is on;
  * a model fault asks the user (metered), it never raises into the turn;
  * the call goes through the ONE LLM door (``ai.gateway.call_tool``) with feature
    ``intent.slot_fill`` routed to the light tier.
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


def test_only_empty_text_slots_reach_the_model_and_only_when_switched_on(monkeypatch):
    seen: list = []
    _fake_call_tool(monkeypatch, {"cua_hang": "Quận 7"}, seen)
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
