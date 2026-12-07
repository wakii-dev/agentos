"""#2672 (TADS-68327): a list filtered by another card field reads that field as the card SHOWS it.

SR-05.1 prefills Tỉnh Thành / Quận Huyện with the run's single suggestion (approval-card-prefill).
A prefilled value is on the card but not saved on the run, so the Quận Huyện list (filtered by Tỉnh)
saw an empty parent, loaded nothing, and the prefilled district code «277» never got its name. Red
when ``choices`` stops reading the prefilled values. No database: store, definition and board faked.
"""
from __future__ import annotations

import asyncio

import pytest

from services.api import _approval_options as api
from services.runtime import approval_amendments as amend
from services.runtime.tools.mcp_options import Choice

SOURCE = {"server": "dsms-master-data", "tool": "findDsmsMasterDataByDistrict", "items": "/items",
          "value": "code", "label": "name", "arguments": {"TenantName": "${tenant}", "district": "${district}"}}
BOARD = {"pick": {"district": ["277"], "ward": ["00139"]}, "tenant": "flc"}
APPR = {"run_id": "r", "step_id": "approve", "approval_id": "ap"}


def _definition() -> dict:
    return {
        "inputs": [{"name": n, "type": "string", "required": False, "label": n.title()}
                   for n in ("district", "ward", "tenant")],
        "steps": [{"id": "approve", "type": "approval", "editable_inputs": [
            {"name": "district", "suggested": "${pick.district}", "prefill": True},
            {"name": "ward", "suggested": "${pick.ward}", "prefill": True, "x-agentos-options-from": SOURCE},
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
    from services.runtime.workers import membership

    seen: list[dict] = []
    monkeypatch.setattr(api, "_definition", lambda store, run: _definition())
    monkeypatch.setattr(amend, "effective_inputs", lambda store, run: {})
    monkeypatch.setattr(chat_run_followup, "blackboard", lambda d, r, s: (dict(BOARD), None))
    monkeypatch.setattr(membership, "worker_of_run", lambda store, run_id: "w")

    async def tool_choices(store, raw, **kw):
        seen.append(dict(kw["bound"] or {}))
        return [Choice("00139", "Phường Bồ Đề"), Choice("00140", "Phường Khác")]

    monkeypatch.setattr(api, "_tool_choices", tool_choices)
    return seen


def _choices(name, edits=""):
    return asyncio.run(api.choices(_Store(), APPR, name, query="", token="t", sub="u", edits=edits))


def test_the_child_list_reads_the_prefilled_parent_and_names_the_prefilled_code(calls):
    out = _choices("ward")
    assert calls == [{"TenantName": "flc", "district": "277"}]  # the prefilled district, not "missing"
    assert out["reason"] is None
    assert out["items"][0] == {"value": "00139", "label": "Phường Bồ Đề", "hint": None, "suggested": True}


def test_the_approvers_own_edit_beats_the_prefilled_parent(calls):
    _choices("ward", edits='{"district": "999"}')
    assert calls == [{"TenantName": "flc", "district": "999"}]


def test_only_prefilled_fields_count_as_shown_values():
    prefilled = {"name": "district", "value": "277", "prefilled": True}
    typed = {"name": "ward", "value": "00139"}
    blank = {"name": "area", "value": "", "prefilled": True}
    api_fields = [prefilled, typed, blank]
    original = api.editable_fields
    try:
        api.editable_fields = lambda store, appr: api_fields
        assert api.prefilled_values(None, APPR) == {"district": "277"}
    finally:
        api.editable_fields = original
