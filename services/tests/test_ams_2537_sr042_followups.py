"""#2537 (spec ams-sr-04-2) — trace TADS-67775 / TADS-67776 (2026-11-27).

* W1-02: a monitor_only pass writes no Epic (PL / Epic only at the conclusion).
* lc-family-read: Helpdesk answers 404 for «no family» (Team LC) ⇒ the contract reads it as the
  absent answer (``x-agentos-absent-on``) ⇒ SR-04.2 no_family / no_customer (B4 / B3), not a
  system fault; any other status stays an error.
* W1-01: a confirmation by a username outside ams_confirmers is told back once.
Offline: packs + derive_column + the aegis result parser; no DB."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests.test_ams_2465_sr042 import W5, WF, _derive, _steps, _table

ROOT = Path(__file__).resolve().parents[2]
W1 = "ams-w1-ticket-coordination.json"


# ── (1) W1-02 ────────────────────────────────────────────────────────────
def test_the_epic_is_not_written_on_a_monitor_only_pass():
    s02e = _steps(W1, "wf_ams_w1_02")["s02e_transform"]
    epic_ok = next(d for d in s02e["params"]["derivations"] if d["as"] == "epic_ok")["expr"]
    assert epic_ok.endswith(" and not map_value('monitor_only_on', col, False)")
    names = [d["as"] for d in s02e["params"]["derivations"]]
    assert names.index("monitor_only_on") < names.index("epic_ok")


# ── (2) 404 ⇒ absent ─────────────────────────────────────────────────────
def _tool(name: str) -> dict:
    doc = json.loads((ROOT / "tools/mcp_mock/fixtures/lc-family-read.json").read_text("utf-8"))
    return next(t for t in doc["tools"] if t["name"] == name)


@pytest.mark.parametrize("name", ["getFamilyByCustomer", "findFamilyCustomer"])
def test_404_and_for_now_500_are_the_absent_answer(name):
    """TEMPORARY (#2539): be-helpdesk answers 500 for every error, «no family» included."""
    from services.runtime.tools import mcp_aegis_result as ar

    schema = _tool(name)["output_schema"]
    assert schema[ar.ABSENT_KEY] == [404, 500]
    assert "getFamilyById" != name and ar.ABSENT_KEY not in _tool("getFamilyById")["output_schema"]


def test_an_absent_family_reads_as_no_family_and_comments_b4():
    got = _derive(W5, WF, "s01c_family_state", {
        "ticket_unread": 0, "phone_ok": 1, "has_monitor": 1, "customer_id": "C1",
        "find_status": "succeeded", "family_id": None, "family_name": None, "status": None,
        "member_count": None, "family_read_status": "succeeded"})
    assert got["state"] == "no_family"


# ── (3) W1-01 unlisted confirmer ─────────────────────────────────────────
CONF = [{"use_case": "SR-04.2", "username": "36588", "label": "x", "active": True}]


def _facts(comments, confirmer="", quote="") -> dict:
    return _derive(W1, "wf_ams_w1_01", "s08c_confirm_facts", {
        "reporter": "Reporter Mẫu", "reporter_name": "71176", "comments": comments,
        "confirmer": confirmer, "quote": quote, "evidence_image": "", "images": None,
        "use_case": "SR-04.2", "confirmers": CONF})


def _c(author, user, body):
    return {"author": author, "author_name": user, "created": None, "body": body}


ASK = ("Dear anh/chị [~71176], nhờ Trưởng bộ phận CSKH xác nhận bằng cách comment trực tiếp "
       "trên ticket.")


def test_an_unlisted_confirmer_is_named_once_in_the_ask():
    comments = [_c("Monitor", "39668", ASK), _c("Người Khác", "110803", "confirm"),
                _c("Người Khác", "110803", "cf")]
    got = _facts(comments, "Người Khác", "confirm")
    assert got["unlisted_users"] == ["110803"]
    assert got["unlisted_note"] == ("xác nhận của [~110803] chưa được ghi nhận vì không thuộc "
                                    "danh sách người được duyệt")
    body = _derive(W1, "wf_ams_w1_01", "s03b_ask_reasons", {
        "rules": [{"ask": "nhờ Trưởng bộ phận CSKH xác nhận bằng cách comment trực tiếp trên "
                          "ticket"}], "present": [0], "reasons": ["r"], "missing_hit": 1,
        "styles": _table("ams_ask_styles")["rows"], "use_case": "SR-04.2",
        "mention": "[~71176] ", "key": "T", "route_note": "", "reporter_name": "71176",
        "unlisted_note": got["unlisted_note"]})["ask_body"]
    assert body == ("Dear anh/chị [~71176], xác nhận của [~110803] chưa được ghi nhận vì không "
                    "thuộc danh sách người được duyệt; nhờ Trưởng bộ phận CSKH xác nhận bằng "
                    "cách comment trực tiếp trên ticket.")


def test_no_note_when_a_listed_person_confirmed_or_no_list_or_only_the_bot_asked():
    listed = [_c("Người Khác", "110803", "cf"), _c("Trưởng CSKH", "36588", "cf")]
    assert _facts(listed)["unlisted_users"] == []
    assert _facts([_c("Monitor", "39668", ASK)])["unlisted_users"] == []
    assert _facts([_c("Reporter Mẫu", "71176", "cf")])["unlisted_users"] == []
    nolist = _derive(W1, "wf_ams_w1_01", "s08c_confirm_facts", {
        "reporter": "R", "reporter_name": "71176", "comments": [_c("X", "110803", "cf")],
        "confirmer": "", "quote": "", "evidence_image": "", "images": None,
        "use_case": "SR-10.1", "confirmers": CONF})
    assert nolist["unlisted_note"] == ""


def test_a_bare_cf_of_a_listed_person_counts():
    """#2497 escaped «\bcf\b» wrongly in listed_hits: a bare «cf» never matched."""
    got = _facts([_c("Trưởng CSKH", "36588", "cf")])
    assert (got["use_listed"], got["ok_allowed"]) == (1, 1)


def test_the_real_helpdesk_500_text_becomes_an_empty_family_answer():
    """TADS-67775: «call failed, status: 500, response: {...Internal server error}»."""
    from services.runtime.tools.mcp_aegis_result import absent_output, upstream_status

    result = {"isError": True, "content": [{"type": "text", "text": (
        'call failed, status: 500, response: {"statusCode":500,'
        '"message":"Internal server error"}')}]}
    status = upstream_status(result)
    assert status == 500
    got = absent_output(_tool("getFamilyByCustomer")["output_schema"], status)
    assert got is not None and not got.get("familyId")
    assert absent_output(_tool("getFamilyByCustomer")["output_schema"], 502) is None
