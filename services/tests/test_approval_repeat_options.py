"""The option pickers of the fields ``repeat`` opens (#2610, T-37, AD-32 point 5).

A picker of ``ward_3`` lists wards of the district typed in ``district_3`` (its own shop), never of
shop 2 or shop 1. Lists load on demand, one field at a time: opening a card with many shops calls no
tool. No database: the store, the definition and the blackboard are faked."""
from __future__ import annotations

import asyncio

import pytest

from services.api import _approval_options as api
from services.runtime import approval_amendments as amend
from services.runtime.tools.mcp_options import Choice

SOURCE = {"server": "dsms-master-data", "tool": "getDsmsMasterData", "items": "/items",
          "value": "code", "label": "name",
          "arguments": {"TenantName": "${tenant}", "ParentCode": "${district{s}}"}}
SHOPS = [{"code": f"A{n}"} for n in range(1, 41)]
BOARD = {"shops": {"rows_derived": [{"list": SHOPS}]}, "tenant": "flc"}
APPR = {"run_id": "r", "step_id": "approve", "approval_id": "ap"}
REPEAT = {"over": "${shops.rows_derived.0.list}", "key": "code", "start": 1, "max": 50}


def _definition() -> dict:
    return {
        "inputs": [{"name": n, "type": "string", "required": False, "label": n.title()}
                   for n in ("district", "ward", "tenant")],
        "steps": [{"id": "approve", "type": "approval", "editable_inputs": [
            "district",
            {"name": "ward", "repeat": REPEAT, "x-agentos-options-from": SOURCE},
            {"name": "district", "repeat": REPEAT},
        ]}],
    }


class _Store:
    def get_run(self, run_id):
        return {"run_id": run_id, "tenant_id": "t", "inputs": {}}

    def list_steps(self, run_id):
        return []


@pytest.fixture
def calls(monkeypatch):
    from services.runtime.ai import chat_run_followup

    seen: list[dict] = []
    monkeypatch.setattr(api, "_definition", lambda store, run: _definition())
    monkeypatch.setattr(amend, "effective_inputs", lambda store, run: {})
    monkeypatch.setattr(chat_run_followup, "blackboard", lambda d, r, s: (dict(BOARD), None))

    async def tool_choices(store, raw, **kw):
        seen.append(dict(kw["bound"] or {}))
        return [Choice("W1", "Ward 1"), Choice("W2", "Ward 2")]

    monkeypatch.setattr(api, "_tool_choices", tool_choices)
    from services.runtime.workers import membership

    monkeypatch.setattr(membership, "worker_of_run", lambda store, run_id: "w")
    return seen


def _choices(name, edits=""):
    return asyncio.run(api.choices(_Store(), APPR, name, query="", token="t", sub="u", edits=edits))


def test_the_parent_of_a_picker_is_the_district_of_its_own_shop(calls):
    out = _choices("ward_3", edits='{"district_3": "D3", "district_2": "D2"}')
    assert calls == [{"TenantName": "flc", "ParentCode": "D3"}]
    assert [i["value"] for i in out["items"]] == ["W1", "W2"] and out["reason"] is None


def test_each_shop_has_its_own_parent(calls):
    _choices("ward_2", edits='{"district_2": "D2", "district_3": "D3"}')
    assert calls == [{"TenantName": "flc", "ParentCode": "D2"}]


def test_a_picker_waits_for_the_district_of_its_own_shop(calls):
    out = _choices("ward_3", edits='{"district_2": "D2"}')  # shop 2 is typed, shop 3 is not
    assert calls == [] and out["items"] == []
    assert "district" in out["reason"].lower() and "A3" in out["reason"]


def test_shop_1_reads_its_own_unsuffixed_district(calls):
    out = _choices("ward", edits='{"district": "D1", "district_2": "D2"}')
    assert calls == [{"TenantName": "flc", "ParentCode": "D1"}]
    assert out["reason"] is None


def test_shop_1_waits_for_its_own_district_not_for_shop_2s(calls):
    out = _choices("ward", edits='{"district_2": "D2"}')
    assert calls == [] and out["items"] == []


def test_the_entry_of_shop_1_keeps_repeat_and_its_name_and_is_grouped_as_shop_1():
    """#3034 (AD-44): on a card with more than one shop, shop 1's field is titled too."""
    from services.runtime.approval_repeat import expand_definition
    definition = expand_definition(_definition(), "approve", BOARD)
    entries = definition["steps"][0]["editable_inputs"]
    own = next(e for e in entries if isinstance(e, dict) and e["name"] == "ward")
    assert "repeat" in own and own["group"] == "Shop A1"
    assert own["x-agentos-options-from"]["arguments"]["ParentCode"] == "${district}"


def test_a_field_of_a_shop_that_is_not_on_the_card_is_refused(calls):
    with pytest.raises(Exception) as err:
        _choices("ward_41")
    assert "ward_41" in str(getattr(err.value, "extensions", err.value))
    assert calls == []


def test_opening_a_card_with_forty_shops_calls_no_tool(calls, monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("a list was loaded while the card was only opened")

    monkeypatch.setattr(api, "_tool_choices", boom)
    fields = api.editable_fields(_Store(), APPR)
    wards = [f for f in fields if f["name"].startswith("ward_")]
    assert len(wards) == 39 and all(f["has_options"] for f in wards)
