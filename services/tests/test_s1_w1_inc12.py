"""#2302 (spec ams-inc-12-1-aegis): the INC-12.1 / INC-12.3 tests of pack W1 — the INC-12.3 route
by the 30298 shop / SO sign (R-10, AD-2, AD-17, G8 pass 1 F-8) and the W1-04 1.11.0
``evidence_files`` (AD-18, R-16). Moved verbatim out of ``test_s1_w1_pack.py`` (G8 pass 2 F-44:
that file passed the 800-line test budget); the helpers stay there."""
from __future__ import annotations

import json
from pathlib import Path

from services.tests.test_s1_w1_pack import PACK_PATH, _pack, _step, _table, _w1_01_route


# ── #2302 / #2578 (spec ams-inc-12-1-aegis R-10, AD-2, AD-17, AD-23): INC-12.1/12.3 + INC-12.2/12.4 ──
INC12_3_TITLES = [
    "[RSA] Shop 30298 đơn SIM/eSIM du lịch đã thanh toán nhưng chưa trả kết quả",
    "Đơn 30298-MOCK-ORDER-000001 thẻ nạp Đang xử lý",
    "Topup đơn online shop 30298 chưa trả kết quả",
    "[30298] Thẻ nạp chưa trả kết quả",
    "||*Shop*|30298 - Online|\n||*Mô tả*|Topup Đang xử lý|",
    "[30298] Sim du lịch NCC trả kết quả không thành công",
    "Đơn hàng keyonline 30298-MOCK-ORDER-000002 không gửi key cho KH"]
INC12_1_TITLES = [
    "[RSA] Shop 99902 đơn thẻ nạp Đang xử lý",
    # 30298 inside a longer number is no shop code (built here: no run of 9+ digits in the source)
    "Topup không trả kết quả, SĐT " + "09" + "30298" + "123",
    "Thẻ nạp Đang xử lý, phiếu thu PT-30298-0002",  # nor inside a voucher number
    "Đơn 30298-MOCK-0001 thẻ nạp Đang xử lý",  # nor a code too short to be an SO (22–32)
    "Shop 31200 đơn sim du lịch chưa tự động hoàn tất",
    "Shop 31200 mua key phần mềm chưa gửi mã key cho KH"]
INC12_2_TITLES = [
    "Thu hộ đơn 12345-MOCK-0003 chưa trả kết quả",
    "[99906] Phiếu nộp tiền ngân hàng đang xử lý chưa trả kết quả cuối"]
INC12_4_TITLES = [
    "Nộp tiền ngân hàng đơn 30298-MOCK-ORDER-000002 Đang xử lý",
    "RSA Ecom giao dịch thu hộ shop 30298 đã có tiền nhưng chưa cập nhật trạng thái cuối"]
#: G8 pass 1 F-8: other use cases' tickets that say «Đang xử lý» / «thu hộ» next to a number with
#: 30298 — the stage-1 rows (keyword ∧ 30298, weight 2) tied or beat their own use case.
OTHER_WITH_30298 = [
    ("[RSA] Khách thanh toán thành công nhưng chưa đẩy đơn về shop. Đơn web vẫn Đang xử lý, phiếu "
     "chi PC-30298-0001", "INC-03.1"),
    ("Nhờ kiểm tra hoá đơn điện tử đơn, Đang xử lý, phiếu BN-30298-01", "SR-23.3")]


def test_inc12_3_routes_by_30298_to_the_inc_12_1_workflow():
    pack = _pack()
    rules = _table(pack, "ams_use_case_keywords")
    routes = {r["use_case"]: r["workflow_id"] for r in _table(pack, "ams_use_case_routes")}
    assert routes["INC-12.1"] == routes["INC-12.3"] == "wf_ams_inc_12_1"
    # #2579: INC-12.2 → wf_ams_inc_12_2; Nháp 12 R-18: INC-12.4 → the same workflow
    assert routes["INC-12.2"] == routes["INC-12.4"] == "wf_ams_inc_12_2"
    r121 = [r for r in rules if r["use_case"] == "INC-12.1"]
    r123 = [r for r in rules if r["use_case"] == "INC-12.3"]
    r122 = [r for r in rules if r["use_case"] == "INC-12.2"]
    r124 = [r for r in rules if r["use_case"] == "INC-12.4"]
    # #2578 (AD-23 Phương án C, approved spec v4): 14 mutually-exclusive rows
    # (4 INC-12.1 + 4 INC-12.3 + 3 FADS INC-12.2 + 3 FADS INC-12.4) sharing the 30298 sign split.
    sign = r123[0]["all_of"][-1]
    no_sign = "(?is)^(?!.*" + sign[4:] + ")"
    assert sign.startswith("(?i)")
    assert len(r121) == len(r123) == 4 and len(r122) == len(r124) == 3
    assert [(r["all_of"][:-1], r["none_of"], r["weight"], r["project"]) for r in r123] == [
        (r["all_of"][:-1], r["none_of"], r["weight"], "") for r in r121]
    assert {r["all_of"][-1] for r in r121} == {no_sign}
    assert {r["all_of"][-1] for r in r123} == {sign}
    assert {r["all_of"][-1] for r in r122} == {no_sign}
    assert {r["all_of"][-1] for r in r124} == {sign}
    assert {r["project"] for r in r122 + r124} == {"FADS"}
    for title in INC12_3_TITLES:
        assert _w1_01_route(title, rules) == "INC-12.3", title
    for title in INC12_1_TITLES:
        assert _w1_01_route(title, rules) == "INC-12.1", title
    for title in INC12_2_TITLES:
        assert _w1_01_route(title, rules) == "INC-12.2", title
    for title in INC12_4_TITLES:
        assert _w1_01_route(title, rules) == "INC-12.4", title
    # every other use case keeps its exact route on generic «Đang xử lý» + 30298 number
    for title, expected_uc in OTHER_WITH_30298:
        assert _w1_01_route(title, rules) == expected_uc, (title, expected_uc)
    # mutation proof: hijacking sentence 1 to another non-INC-12 UC breaks the exact-UC check
    hijacked = rules + [{"use_case": "SR-17.1", "all_of": [r"(?i)PC-30298-0001"], "none_of": [],
                         "weight": 5, "project": ""}]
    s1_title, s1_expected = OTHER_WITH_30298[0]
    got_hijacked = _w1_01_route(s1_title, hijacked)
    assert got_hijacked == "SR-17.1" and got_hijacked != s1_expected
    fields = {r["use_case"]: r for r in _table(pack, "ams_use_case_fields")}
    for uc in ("INC-12.1", "INC-12.3"):
        assert fields[uc] == {"project": "FADS", "use_case": uc, "pl": "", "epic": "",
                              "assignee": "monitor", "monitor_only": False,
                              "monitor_ams_required": False}, uc
    assert fields["INC-12.2"]["monitor_only"] is True and fields["INC-12.4"]["monitor_only"] is True  # #2579 + Nháp 12 R-18
    dispatch = _step(pack, "wf_ams_w1_01", "s07c_action")["params"]
    assert "wf_ams_inc_12_1" in dispatch["allowed_targets"]
    assert "wf_ams_inc_12_2" in dispatch["allowed_targets"]  # #2579
    assert {"shop_code", "order_code", "monitor"} <= set(dispatch["handoff_inputs"])
    # no «thiếu …» rule for INC-12.x in W1-01: the workflow's own gate asks (spec R-3, R-12)
    checks = json.dumps(_step(pack, "wf_ams_w1_01", "s03_evaluator")["params"], ensure_ascii=False)
    assert "INC-12" not in checks and "wf_ams_inc_12_1" not in checks


# ── #2302 (spec ams-inc-12-1-aegis AD-18, R-16): W1-04 1.11.0 evidence_files, as W1-02 1.29.0 ──
def test_w1_04_evidence_files_attach_after_approval_before_comment_as_w1_02():
    pack = _pack()
    w4 = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_04")
    d = w4["definition"]
    assert w4["version"] == "1.14.1"  # #2415: 1.12.0 (blank line before requester_action); #2302: 1.11.0
    (inp,) = [i for i in d["inputs"] if i["name"] == "evidence_files"]
    assert (inp["type"], inp["required"], inp["advanced"], inp["handoff_only"]) == (
        "array", False, True, True)
    ids = [s["id"] for s in d["steps"]]
    assert ids.index("s01_jira_get_issue") < ids.index("s01d_evidence_check") \
        < ids.index("s03_approval") < ids.index("s03a_evidence_items") \
        < ids.index("s03b_jira_add_attachment") < ids.index("s04_jira_add_comment")
    check = _step(pack, "wf_ams_w1_04", "s01d_evidence_check")
    items = _step(pack, "wf_ams_w1_04", "s03a_evidence_items")
    attach = _step(pack, "wf_ams_w1_04", "s03b_jira_add_attachment")
    assert check["guard"] == items["guard"] == "evidence_files"
    assert attach["guard"] == "evidence_files and s01b_reply_check.rows_derived.0.ready == 1"
    assert "s03_approval" in items["depends_on"]
    assert _step(pack, "wf_ams_w1_04", "s04_jira_add_comment")["depends_on"] == [
        "s03_approval", "s03b_jira_add_attachment"]
    # the same expressions as W1-02 (single evidence_ref branch left out)
    w2 = {s["id"]: s for s in next(w for w in pack["workflows"]
                                   if w["id"] == "wf_ams_w1_02")["definition"]["steps"]}
    mine = {x["as"]: x["expr"] for x in check["params"]["derivations"]}
    theirs = {x["as"]: x["expr"] for x in w2["s02d_evidence_check"]["params"]["derivations"]}
    assert set(mine) == set(theirs) - {"evidence_attached"}
    assert all(mine[k] == theirs[k] for k in mine if k != "wanted")
    assert items["params"] == w2["s04d_evidence_items"]["params"]
    assert attach["skill_ref"] == w2["s06a_jira_add_attachment"]["skill_ref"]
    assert attach["params"] == w2["s06a_jira_add_attachment"]["params"]
    assert {k: v for k, v in attach["for_each"].items() if k != "over"} == {
        k: v for k, v in w2["s06a_jira_add_attachment"]["for_each"].items() if k != "over"}
    assert d["mcp_server_strategies"] == {"jira-write": "item_actor_pat",
                                          "jira-files-write": "item_actor_pat"}
    # the attach write stays behind the enforced card, like the comment (mcp_gate)
    from services.runtime.tools.mcp_gate import enforced_approval_upstream

    assert enforced_approval_upstream(d["steps"], attach)


def test_only_inc_12_hands_evidence_files_to_w1_04():
    """R-16: every other use case hands W1-04 no evidence_files ⇒ its runs are 1.10.1's."""
    import glob

    passing = []
    for path in glob.glob(str(PACK_PATH.parent / "ams-*.json")):
        for wf in json.loads(Path(path).read_text("utf-8")).get("workflows") or []:
            for step in wf.get("definition", {}).get("steps") or []:
                params = step.get("params") or {}
                if "wf_ams_w1_04" in (params.get("allowed_targets") or []) and \
                        "evidence_files" in (params.get("handoff_inputs") or {}):
                    passing.append(wf["id"])
    # #2579: INC-12.2 (spec ams-inc-12-2-aegis R-9) hands it too;
    # #2307: INC-18.1 (spec ams-inc-18-1-aegis AD-21, B chốt OQ-12) — khớp / RSA ≠ 4 / thiếu
    #        thông tin ⇒ W1-04 kèm evidence_files (lệch quy chuẩn, giữ có chủ ý)
    assert set(passing) <= {"wf_ams_inc_12_1", "wf_ams_inc_12_2", "wf_ams_inc_02_2",
                          "wf_ams_inc_18_1"}, passing
