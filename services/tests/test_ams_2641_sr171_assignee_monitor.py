"""#2641 follow-up (AMS 07/12, TADS-68348 run_1da386e0c8df401d) — SR-17.1 1.7.0.

* Assignee = the ticket Monitor (AMS: «SR-17.1 Assignee = monitor»). SR-17.1 had no W1 ``ams_use_case_fields`` row, so
  W1-01's early fields run wrote a PL and moved the ticket to «1. Confirm»; W1-02 only falls back to the Monitor on an
  Open ticket (#2587), so the Assignee stayed empty. Team rule (07/12): a use case that needs no PL up front sets
  ``monitor_only = true`` (W1-01 then writes Monitor = Assignee only, no «1. Confirm»). TADS · SR-17.1 gets that row;
  the SR-17.1 hand-off carries no assignee of its own (one path).
* The new area must be grounded: W1-01 handed ``new_region = "Ninh Bình"`` (the ticket's «Tỉnh thành» line) while the
  ticket's «Khu vực mới:» was empty. A handed-in value is used only when it is a DSMS Area / Region name or code;
  otherwise the ticket's own value is used; neither ⇒ ``missing_info``, and the reply names the dropped value.

* 1.7.1 — status as the other reply-only use cases (SR-04.2, INC-02.2, INC-21.1, SR-13.1): a conclusive answer (the KV
  has / has not the shop's province) hands ``reply_to_testing`` ⇒ W1-04 walks the ticket to 3. Testing; an answer that
  cannot conclude (missing info, shop / area not on DSMS, province unknown, no Monitor) keeps the status for the requester.

Fixture values are synthetic. Offline, no DB. Red when reverted: each test.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.tests import test_ams_2587_w1_02_keep_assignee as w102
from services.tests import test_s1_w1_02_pic_evidence as engine
from services.tests.test_ams_2641_sr171_area import AREAS, HOA_BINH_SHOP, REGIONS
from services.tests.test_dsms_aegis_w6_guards import _workflow

WF = "wf_ams_sr_17_1"
definitions = w102.definitions  # module fixture: the compiled W1 pack


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _workflow(WF)["definition"]["steps"]}


def _check(typed: str, ticket: str, *, shop_found: bool = True, areas=AREAS, regions=REGIONS) -> dict:
    """``s01d_region_check`` as SR-17.1 runs it: s00b hands the chosen candidate plus both sources."""
    row = {"shop_code": "99001", "new_region": typed or ticket, "region_typed": typed, "region_ticket": ticket,
           "find_total": 1 if shop_found else 0, "find_code": "99001" if shop_found else None, "shop_name": "LC mẫu",
           "shop_province": HOA_BINH_SHOP["province"], "shop_province_inside": HOA_BINH_SHOP["inside"],
           "shop_reg_province": "", "regions": regions, "areas": areas, "has_monitor": 1, "missing_text": "",
           "reporter_user": "AnhHH30@fpt.com"}  # #2812: an e-mail reporter is greeted by its username
    out = asyncio.run(derive_column.execute(_steps()["s01d_region_check"]["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")[0]


def test_w1_marks_sr_17_1_monitor_only_and_the_handoff_carries_no_assignee():
    from services.runtime.workforce_seed import load_pack

    table = next(t for t in load_pack("ams-w1-ticket-coordination")["tables"] if t["name"] == "ams_use_case_fields")
    rows = [r for r in table["rows"] if r["use_case"] == "SR-17.1"]
    assert rows == [{"project": "TADS", "use_case": "SR-17.1", "pl": "", "epic": "", "assignee": "",
                     "monitor_only": True, "monitor_ams_required": False, "ack_comment": "",
                     "required_in_use_case": False, "labels": [], "final_assign_manual": False}]  # #2841 ack_comment
    assert table["version"] == "1.57.0" and "#2641" in table["description"]  # #2977 resync: fields 1.53.0 (#2746/#2798/#2841)
    hand = _steps()["s02b_handoff"]["params"]["handoff_inputs"]
    assert not {"assignee", "assignee_from_monitor", "confirmed"} & set(hand)  # one path: the W1 monitor_only row
    assert hand["monitor"] == "${s00a_jira_get_issue.monitor_name?}" and hand["reply_only"] is True


CONCLUSIVE = {"area_contains_province", "area_mismatch", "region_contains_province", "region_mismatch"}


def test_a_conclusive_answer_goes_to_testing_and_an_open_question_keeps_the_status():
    assert _steps()["s02b_handoff"]["params"]["handoff_inputs"]["reply_to_testing"] == (
        "${s01d_region_check.rows_derived.0.to_testing}")
    cases = {
        "area_contains_province": _check("Miền Bắc 1 - KV20", ""),
        "area_mismatch": _check("", "Hồ Chí Minh 2 - KV 9"),
        "region_contains_province": _check("", "Miền Bắc 1"),
        "missing_info": _check("Ninh Bình", ""),
        "shop_not_found": _check("Miền Bắc 1 - KV20", "", shop_found=False),
        "region_not_found": _check("", "Miền Tây - KV35"),
    }
    for verdict, got in cases.items():
        assert got["verdict"] == verdict, (verdict, got["verdict"])
        assert bool(got["to_testing"]) == (verdict in CONCLUSIVE), verdict


def test_tads_68348_a_province_handed_in_as_the_new_area_is_dropped_and_asked_back():
    got = _check("Ninh Bình", "", shop_found=False)  # the real ticket: «Khu vực mới:» empty, shop not on DSMS
    assert (got["region_pick"], got["region_dropped"], got["verdict"]) == ("", 1, "missing_info")
    assert got["reply"] == ("Anh/chị bổ sung giúp em khu vực mới của shop 99001. "
                            "Khu vực mới ghi đúng tên khu vực trên DSMS, ví dụ Hà Nội - KV10.")  # #2812: plain request
    assert got["reply_text"].startswith("Dear anh/chị [~AnhHH30],\n")
    assert "Ninh Bình" not in got["reply_cause"]  # the cause no longer says «sang “Ninh Bình”»


def test_the_area_lists_are_read_even_when_the_shop_is_not_on_dsms():
    """E2E TADS-68410 (1.7.2): shop 82899 is not on DSMS, so s01c (guarded on the shop being found) never read the
    Area / Region lists; with no list the handed-in «Ninh Bình» was kept and the reply was «Không tìm thấy shop … sang
    “Ninh Bình”» instead of asking for the new area. 1.7.3: s01c runs on master_lookup alone (ready = data + Monitor)."""
    steps = _steps()
    s01c = steps["s01c_get_dsms_master_data"]
    assert "guard" not in s01c  # a skipped shop read (shop not on DSMS) does not skip the list read
    assert s01c["for_each"]["over"] == "${s00b_lookup.rows_derived.0.master_lookup}"  # [] unless data + Monitor


def test_a_handed_in_dsms_name_is_used_even_without_a_label_on_the_ticket():
    area = _check("Miền Bắc 1 - KV20", "")  # Jira table ticket: the extracted cell (#2641 W1-01 provided.new_region)
    assert (area["region_pick"], area["verdict"]) == ("Miền Bắc 1 - KV20", "area_contains_province")
    region = _check("Hà Nội", "")
    assert (region["region_pick"], region["region_dropped"]) == ("Hà Nội", 0)


def test_an_unknown_handed_in_value_falls_back_to_the_ticket_value():
    got = _check("Ninh Bình", "Miền Bắc 1 - KV20")
    assert (got["region_pick"], got["verdict"]) == ("Miền Bắc 1 - KV20", "area_contains_province")
    wrong = _check("Ninh Bình", "Miền Tây - KV35")  # the requester's own wrong name still gets «DSMS không có …»
    assert (wrong["region_pick"], wrong["verdict"]) == ("Miền Tây - KV35", "region_not_found")


def test_without_the_master_lists_the_handed_in_value_is_kept():
    got = _check("Ninh Bình", "", areas=[], regions=[])  # no Monitor / not read ⇒ nothing to ground against
    assert (got["region_pick"], got["region_dropped"]) == ("Ninh Bình", 0)


@pytest.mark.parametrize("to_testing", [False, True], ids=["asks_back", "conclusive"])
@pytest.mark.parametrize("status", ["0. OPEN"])
def test_w1_02_writes_the_monitor_as_assignee_without_a_transition(definitions, tmp_path, monkeypatch, status, to_testing):
    """With the monitor_only row the ticket stays Open after W1-01; SR-17.1's hand-off (no assignee) then gets the
    Monitor from W1-02's fallback (#2587). One conclusion card, one update with Assignee = Monitor, no W1-02 transition."""
    issue = {**w102._base_issue(), "status": status, "assignee": None}
    issue.pop("assignee_name", None)
    monitor = issue["monitor_name"]
    inputs = {"monitor": monitor, "reply_only": True, "reply_to_testing": to_testing,
              "reply_result": "Ticket chưa nêu khu vực mới nên chưa kiểm được khu vực của shop.",
              "reply_cause": "Ticket yêu cầu thay đổi khu vực của shop 99001; hệ thống chỉ đọc DSMS để kiểm tra, "
                             "không thay đổi khu vực.", "issue_type": "Support Request"}
    writes, case, rc = w102._run_sequence(definitions, tmp_path, monkeypatch, w102.CASE_UC, get_issue_seq=[issue],
                                          inputs=inputs, approval_step=APPROVAL_STEP)
    assert rc == 0, case
    assert [t for t, _ in writes] == ["jira_update_issue"]  # W1-02 itself never transitions; W1-04 replies and moves
    assert engine._sent(writes, "jira_update_issue")["fields"]["assignee"] == {"name": monitor}
    reply = _reply_handoff(tmp_path)
    assert reply["keep_status"] is (not to_testing)  # conclusive ⇒ W1-04 walks the ticket to 3. Testing


APPROVAL_STEP = "s05c_conclusion_approval"


def _reply_handoff(tmp_path) -> dict:
    import json

    path = next(tmp_path.glob("*_out/results.jsonl"))
    run = json.loads(path.read_text("utf-8").splitlines()[0])["run"]
    step = next(s for s in run["steps"] if s["step_id"] == "s08k_reply_handoff" and s["status"] == "succeeded")
    return step["outputs"]["inputs"]
