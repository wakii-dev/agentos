"""#3141 (spec ams-sr-16-1, B 2026-12-10/11, nối #3012) - SR-16.1 chặn shop lưu động.

Two layers, both generic (no per-ticket branch):

* W1 keywords: the SR-16.1 rows are VADS rows with ``none_of`` «lưu động» (a mobile-vaccination ticket is not routed, AMS
  handles it by hand until SR-16.2), and «update / cập nhật account tiêm chủng quốc gia» weighs 3 so the ticket no longer ties
  with SR-11.1 / SR-19.1 on «cổng TCQG».
* wf_ams_sr_16_1 2.2.0: after ``findDsmsShop`` the matched shop is read with ``getDsmsShop`` (SSO Monitor); ``shopFeatures``
  holding ``DTLD`` ⇒ ``mobile_shop``: no hand-off, the run stops for a person with the reason «thuộc SR-16.2».

Red when reverted: remove the weight-3 row ⇒ the tie test fails; remove ``none_of`` ⇒ the mobile ticket routes to SR-16.1;
remove s01d ⇒ the DTLD shop is handed over as ``matched``. SYNTHETIC codes only.
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2652_sr181_w1 import _route, _rows
from services.tests.test_ams_3012_sr161_pack import WF, _derive, _load, _steps, _wf, PACKS

UC = "SR-16.1"
PHRASES = [
    "Update account tiêm chủng quốc gia cho shop 58911, nhờ team đẩy thông tin lên cổng TCQG",
    "cập nhật  account tiêm chủng quốc gia của shop mới, đẩy lên cổng TCQG",
]
MOBILE = [
    "Update account tiêm chủng quốc gia cho shop lưu động 58911, đẩy lên cổng TCQG",
    "Cập nhật account tiêm chủng quốc gia cho điểm tiêm lưu động, cổng TCQG",
]


def _uc_rows():
    return [r for r in _rows("ams_use_case_keywords") if r["use_case"] == UC]


@pytest.mark.parametrize("text", PHRASES)
def test_update_account_tcqg_beats_the_gate_rows_of_other_use_cases(text):
    use_case, scores = _route(text)
    assert use_case == UC, scores
    assert scores[UC] - max((v for k, v in scores.items() if k != UC), default=0) >= 2, scores


@pytest.mark.parametrize("text", PHRASES)
def test_red_when_the_weighted_phrase_row_is_removed_the_margin_is_gone(text):
    rows = [r for r in _rows("ams_use_case_keywords") if not (r["use_case"] == UC and r["weight"] == 3)]
    use_case, scores = _route(text, rows)
    assert scores.get(UC, 0) - max((v for k, v in scores.items() if k != UC), default=0) < 2, scores


@pytest.mark.parametrize("text", MOBILE)
def test_a_mobile_vaccination_ticket_is_not_routed_to_sr161(text):
    use_case, scores = _route(text)
    assert use_case != UC and scores.get(UC, 0) == 0, scores


@pytest.mark.parametrize("text", MOBILE)
def test_red_when_none_of_is_removed_the_mobile_ticket_routes_to_sr161(text):
    rows = [dict(r, none_of=[]) if r["use_case"] == UC else r for r in _rows("ams_use_case_keywords")]
    assert _route(text, rows)[0] == UC


def test_every_sr161_row_is_a_vads_row_with_the_none_of_and_one_row_weighs_3():
    rows = _uc_rows()
    assert len(rows) == 4
    assert all(r["project"] == "VADS" and r["none_of"] == ["(?i)lưu\\ động"] for r in rows)
    assert sorted(r["weight"] for r in rows) == [0.25, 1, 1, 3]


def test_versions_pack_and_overlay():
    pack = _load(PACKS / "ams-w1-ticket-coordination.json")
    overlay = _load(PACKS / "authoring/ams-w1-ticket-coordination.json")
    assert next(t for t in pack["tables"] if t["name"] == "ams_use_case_keywords")["version"] == "1.51.1"
    assert next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")["version"] == "1.163.0"
    assert overlay["workflows"]["wf_ams_w1_01"]["version"] == "1.163.0"


# ---- wf_ams_sr_16_1 2.2.0 ------------------------------------------------------------------------------------------
def test_get_dsms_shop_is_read_as_the_monitor_only_for_a_matched_shop():
    s = _steps()["s01c_get_shop"]
    assert s["skill_ref"] == {"skill_id": "mcp_dsms_shop_read_get_dsms_shop", "version": "1.1.0"}
    assert s["guard"] == "s01b_shop_facts.rows_derived.0.verdict == 'matched'"
    assert s["for_each"]["actor_from"] == "${job.monitor_email}" and s["for_each"]["max_items"] == 1
    assert s["params"] == {"shop_id": "${job.shop_id}"}
    assert _wf()["definition"]["mcp_server_strategies"] == {"dsms-shop-read": "item_actor_sso"}


def test_no_account_or_opening_date_field_is_read():
    text = json.dumps(_wf()["definition"], ensure_ascii=False)
    for banned in ("accDQG", "pwDQG", "openingDate", "grandOpeningDate", "closingDate"):
        assert banned not in text, banned


def _kind(prev: str, got, failed: int = 0, count: int = 1) -> dict:
    return _derive("s01d_shop_kind", {"count": count, "failed": failed, "got": got, "prev": prev})


@pytest.mark.parametrize("features, verdict", [
    (["VAC2", "DTLD"], "mobile_shop"),
    (["dtld"], "mobile_shop"),
    (["DTLD"], "mobile_shop"),
    (["VAC2", "CSDD"], "matched"),
    ([], "matched"),
    (None, "matched"),
])
def test_a_matched_shop_with_dtld_is_a_mobile_shop(features, verdict):
    got = _kind("matched", [{"code": "58911", "shopFeatures": features}])
    assert got["verdict"] == verdict, got


@pytest.mark.parametrize("got, failed, count", [(None, 0, 0), ([], 1, 0), ([{"code": "1"}, {"code": "2"}], 0, 2)])
def test_a_matched_shop_that_cannot_be_read_back_is_read_failed_not_matched(got, failed, count):
    assert _kind("matched", got, failed, count)["verdict"] == "read_failed"


@pytest.mark.parametrize("prev", ["shop_not_found", "name_mismatch", "missing_info", "no_monitor", "read_failed"])
def test_every_other_verdict_passes_through_and_needs_no_shop_read(prev):
    assert _kind(prev, None, 0, 0)["verdict"] == prev


def test_the_detect_step_reads_the_final_verdict_and_stops_a_mobile_shop():
    steps = _steps()
    assert steps["s02a_detect"]["inputs"]["facts"] == "${s01d_shop_kind.rows_derived}"
    rule = next(r for r in steps["s02a_detect"]["params"]["rules"] if r["id"] == "mobile_shop")
    assert rule["conditions"] == [{"column": "verdict", "op": "==", "value": "mobile_shop"}]
    assert "SR-16.2" in rule["reason"]
    assert steps["s02c_evidence"]["guard"] == "s01d_shop_kind.rows_derived.0.verdict == 'matched'"
    hand = steps["s02e_handoff"]
    assert "mobile_shop" not in hand["guard"] and "matched" in hand["guard"]  # a mobile shop is never handed over
    case = next(c for c in hand["degrade_when_skipped"]["cases"] if c["review"] == "mobile_shop")
    assert case["when"] == "s02d_ticket_text.rows_derived.0.verdict == 'mobile_shop'"


def test_the_stop_reason_names_sr162_and_nothing_is_handed_over():
    got = _derive("s02d_ticket_text", {"evidence_filename": "x.png", "evidence_ref": "r", "missing_text": "",
                                       "reporter_name": "nv.mau16", "shop_code": "58915", "ticket_unread": 0,
                                       "verdict": "mobile_shop"})
    assert "SR-16.2" in got["stop_reason"]
    assert (got["pl"], got["epic"], got["assignee_team"], got["reply_only"], got["reply_text"]) == ("", "", "", False, "")
    assert got["evidence_files"] == [] and got["ticket_note"] == "" and got["team_comment"] == ""
