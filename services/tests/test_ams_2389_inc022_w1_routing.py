"""#2389 — W1-01 recognises an INC-02.2 ticket (spec ams-inc-02-2-aegis AD-16, AD-10, R-12, T-5).

* ``ams_use_case_keywords`` 1.16.0 carries exactly the three FADS rows of AD-16 (owner OQ-10 (a): no exclusion
  rule; SR «chỉnh / cập nhật thông số» stays out; «CMS» / «thông tin» alone route nowhere).
* ``wf_ams_w1_01`` 1.62.0 lists ``wf_ams_inc_02_2`` in ``s07c_action.allowed_targets``; the dispatcher's
  hand-over keys ⊂ the target's inputs and the target requires nothing the dispatcher does not pass (#2323).
* The new rows do not take a ticket away from a neighbour (INC-02.1 / INC-02.3 / INC-04.x / SR-23.x).

Routing runs the pack's own ``s07a_project_key`` derivations (``_w1_01_route``), not a re-implementation.
``wf_ams_inc_02_2`` was published from 1.2.2 (AD-24), then paused back to ``tested`` at 1.2.7
(owner 2026-11-30, item 69, spec AD-29) until the PIM value read bug is fixed; W1-01 1.81.0
(``target_readiness``, #2559) degrades cleanly to AMS without handing off or writing to Jira.
The pin is also in test_s3_w4_pack.
Titles are synthetic, shaped like the anonymised AD-16 sample (no ticket key, no person). Offline, no DB.
"""
from __future__ import annotations

import json

from services.runtime.workforce_seed import load_pack
from services.tests import _golden_fake_engine as engine
from services.tests.test_s1_w1_pack import EXTRACTION_FIELDS, _table, _w1_01_route

UC = "INC-02.2"
WF = "wf_ams_inc_02_2"
TS = "(?i)th[ôo]ng\\ s[ốo]"
AD26 = [
    {"use_case": UC, "all_of": ["(?i)(sai|thi[ếe]u|l[ỗo]i|kh[ôo]ng\\ hi[ểe]n\\ th[ịi]|kh[ôo]ng\\ hi[ệe]n)\\ "
                                "th[ôo]ng\\ (tin|s[ốo])\\ (s[ảa]n\\ ph[ẩa]m|k[ỹy]\\ thu[ậa]t)"],
     "none_of": [], "weight": 1, "project": "FADS"},
    {"use_case": UC, "all_of": ["(?i)(sai|thi[ếe]u|l[ỗo]i|kh[ôo]ng\\ hi[ểe]n\\ th[ịi]|kh[ôo]ng\\ hi[ệe]n)",
                                "(?i)(th[ôo]ng\\ s[ốo]|th[ôo]ng\\ tin\\ s[ảa]n\\ ph[ẩa]m)"],
     "none_of": [], "weight": 1, "project": "FADS"},
    {"use_case": UC, "all_of": ["(?i)(\\bweb\\b|\\bapp\\b|\\bdetail\\b|chi\\ ti[ếe]t\\ s[ảa]n\\ ph[ẩa]m|"
                                "trang\\ s[ảa]n\\ ph[ẩa]m)",
                                "(?i)(th[ôo]ng\\ s[ốo]|th[ôo]ng\\ tin\\ (chi\\ ti[ếe]t|s[ảa]n\\ ph[ẩa]m|"
                                "k[ỹy]\\ thu[ậa]t)|(sai|thi[ếe]u|kh[ôo]ng\\ hi[ểe]n\\ th[ịi]|kh[ôo]ng\\ hi[ệe]n)"
                                "\\ th[ôo]ng\\ tin)"],
     "none_of": [], "weight": 0.5, "project": "FADS"},
]

MINE = [  # the sheet / AD-16 / AD-26 Incident shapes (with & without diacritics, plus tie-break with hình ảnh)
    "Web/App FPTShop lỗi giao diện/thao tác – Detail sản phẩm (Thiếu thông tin sản phẩm)",
    "Web không hiển thị thông số kỹ thuật của sản phẩm",
    "Sai thông số trên trang sản phẩm",
    "Trang chi tiết sản phẩm thiếu thông số",
    "Thiếu thông số kỹ thuật điện thoại mới",
    "App hiển thị sai thông số RAM",
    "Sai thông số hình ảnh sản phẩm",
    "sai thong so hinh anh san pham",
    "Sai thong so hình ảnh sản phẩm",
    "Chi tiết sản phẩm sai thông tin sản phẩm",
    "Web FPTShop lỗi chi tiết sản phẩm bị thiếu thông tin",
    "Sai thông tin sản phẩm, hình ảnh sản phẩm hiển thị khác mô tả",
]
PURE_UI_023 = [
    "Web/App FPTShop lỗi giao diện/thao tác – Lỗi UI thuần (padding, title, layout)",
    "Lỗi font chữ và cỡ chữ trên trang sản phẩm",
    "Vỡ giao diện trang chi tiết sản phẩm",
    "Căn lề bị lệch, sai màu nền nút mua hàng trên web",
    "hình ảnh sản phẩm bị lỗi trên web",
]
NOT_MINE = [  # SR «chỉnh / cập nhật thông số», generic words — AD-16 / AD-26 route none of them here
    "Nhờ cập nhật thông số sản phẩm",
    "Chỉnh sửa thông số kỹ thuật cho SKU mới",
    "thông tin sản phẩm",
    "CMS lỗi",
]
NEIGHBOURS = [  # ticket texts of other use cases: the route must be the same as before the INC-02.2 rows
    "Web/App FPTShop lỗi giao diện/thao tác – Giỏ hàng/ thanh toán (Sai số tiền màn hình thanh toán)",
    "Web/App FPTShop lỗi giao diện/thao tác – Lỗi UI thuần (padding, title, layout)",
    "hình ảnh sản phẩm bị lỗi trên web",
    "lệch padding trên trang sản phẩm",
    "Lỗi UI ở trang chi tiết",
    "kiểm tra đơn hàng giúp em, log thao tác của đơn",
    "không áp được khuyến mãi trên web",
    "hoá đơn điện tử chưa xuất",
]

def _w1() -> dict:
    return load_pack("ams-w1-ticket-coordination")

def _rules() -> list:
    return _table(_w1(), "ams_use_case_keywords")

def test_the_keyword_rows_are_exactly_the_three_ad16_rows():
    w1 = _w1()
    table = next(t for t in w1["tables"] if t["name"] == "ams_use_case_keywords")
    assert table["version"] == "1.43.0"  # #2536 INC-24.1 (routes 1.17.0, keywords 1.28.0 two TADS rows, fields 1.32.0); #2321: + the five INC-02.1 FADS rows (1.25.0)
    assert [r for r in table["rows"] if r["use_case"] == UC] == AD26
    joined = " ".join(p for r in AD26 for p in r["all_of"])
    assert "CMS" not in joined                                   # AD-16: never «CMS» alone

def test_inc022_ticket_texts_route_to_inc022_only_in_fads():
    rules = _rules()
    for text in MINE:
        assert _w1_01_route(text, rules) == UC, text
    for text in PURE_UI_023:
        assert _w1_01_route(text, rules) == "INC-02.3", text
    for text in NOT_MINE:
        assert _w1_01_route(text, rules) != UC, text
    # the rows are FADS-only: the same text in another project scores no INC-02.2 row
    assert {r["project"] for r in rules if r["use_case"] == UC} == {"FADS"}

def test_the_new_rows_do_not_take_a_neighbours_ticket():
    rules = _rules()
    without = [r for r in rules if r["use_case"] != UC]
    for text in NEIGHBOURS:
        got = _w1_01_route(text, rules)
        assert got == _w1_01_route(text, without) != UC, text
    # INC-02.3 has 7 UI rows (5 sheet + pure UI font/cỡ chữ/căn lề/vỡ giao diện/màu + #2764 sai giao diện /
    # kích thước); all exclude «thông số»
    inc023 = [r for r in rules if r["use_case"] == "INC-02.3"]
    assert len(inc023) == 14 and all(TS in (r.get("none_of") or []) for r in inc023)
    assert len([r for r in rules if r["use_case"] == "INC-02.1"]) == 5  # #2321 T-9 (AD-14)
    # #2583 (keywords 1.39.0): the spec adds INC-04.1/INC-04.2 (Omni comment lanes) — the only INC-04 rows
    assert {u: len([x for x in rules if x["use_case"] == u])
            for u in {r["use_case"] for r in rules if r["use_case"].startswith("INC-04")}} == {"INC-04.1": 2, "INC-04.2": 2}

def test_the_dispatcher_may_hand_over_to_inc022_and_its_contract_holds():
    w1 = _w1()
    w101 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")
    assert w101["version"] == "1.169.0"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (INC-24.1 route 1.17.0, keywords 1.28.0, fields 1.32.0, ams_required_fields 1.5.0, allowed target); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2389: W1-01 1.72.0 (ams_use_case_keywords 1.18.0, AD-26); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2465: W1-01 1.63.0 (SR-04.2 confirm)
    dispatch = next(s for s in w101["definition"]["steps"] if s["id"] == "s07c_action")["params"]
    assert WF in dispatch["allowed_targets"]
    assert len(dispatch["allowed_targets"]) == len(set(dispatch["allowed_targets"]))
    assert "product_ref" not in dispatch["handoff_inputs"]      # not widened for 50 other targets
    me = next(w for w in load_pack("ams-w4-channel-integration-check")["workflows"] if w["id"] == WF)
    declared = {i["name"]: i for i in me["definition"]["inputs"]}
    passed = set(dispatch["handoff_inputs"])
    assert passed <= set(declared), sorted(passed - set(declared))
    assert {n for n, i in declared.items() if i.get("required")} <= passed
    extra = [i for i in me["definition"]["inputs"] if i["name"] not in ("issue_key", "project_key",
                                                                         "issue_type", "product_ref", "sku", "pl")]
    assert extra and all(i.get("handoff_only") and not i["required"] and i.get("advanced") for i in extra)
    assert (me["version"], me["status"]) == ("1.8.1", "published")  # #3350 link/SKU/UPC từ bình luận người (1.8.0); #3254 (1.7.3 punctuation) cut claim label resolved; 1.7.1 #3251 read faults not said; 1.7.0 #3243 switch ON; 1.6.0 #3227 display switch; 1.5.4 #3190; 1.5.2 #3037; 1.4.2 #3024 Epic; 1.3.0 = spec_match no-error rule 26/11 + match_note + Re-Open reminder + dynamic PNG conclusion (#2602, AD-32..AD-36)


def _inc022_w1_case(case_id: str, key: str, *, monitor_name: str | None) -> dict:
    """Synthetic FADS INC-02.2 ticket run through real W1-01 1.81.0 with wf_ams_inc_02_2 paused."""
    return {
        "id": case_id,
        "kind": "routing",
        "tenant": "fptshop",
        "workflows": [{"id": f"{WF}.fptshop", "status": "tested"}],
        "trigger": {"type": "run", "inputs": {"ticket": {
            "key": key, "summary": "Web không hiển thị thông số kỹ thuật của sản phẩm",
            "status": "To Do", "priority": "Medium", "duedate": None,
            "updated": "2026-11-30T09:00:00.000+0700", "assignee": None, "reporter": "nv.mau02"}}},
        "as_user": "requester",
        "mock": {"fixtures": {}, "records": {"jira": [{"key": key, "outputs": {"jira_get_issue": {
            "key": key, "summary": "Web không hiển thị thông số kỹ thuật của sản phẩm",
            "issuetype": "Incident", "status": "Open", "priority": "Medium",
            "assignee": "nv.mau01", "reporter": "nv.mau02",
            "created": "2026-11-30T08:00:00.000+0700", "updated": "2026-11-30T09:00:00.000+0700",
            "duedate": "2026-12-07", "labels": [],
            "description": "Trang https://fptshop.com.vn/dien-thoai/mau-a?sku=99022001 thiếu thông số trên web.",
            "comments": [],
            "attachments": [{"id": "9901", "filename": "anh-mau.png", "mime_type": "image/png", "size": 68}],
            "links": [], "reporter_name": "nvmau02", "monitor_name": monitor_name}}}]}},
        "approvals": [],
        "expect": {"decisions": {
            "calls.jira.jira_get_issue": 1,
            "writes_before_approval": 0,
            "human_approvals": 0,
            "calls.jira-write.jira_add_comment": 0,
            "calls.jira-write.jira_update_issue": 0,
            "outputs.s07a_project_key.rows_derived.0.use_case": UC,
            "outputs.s07b_route.rows_mapped.0.workflow_id": None,
            "outputs.s07b_route.rows_mapped.0.target_cause": "not_published",
            "outputs.s07b_route.rows_mapped.0.target_unready_id": WF,
            "outputs.s03_evaluator.verdict.by_check.use_case_unavailable": 1,
            "outputs.s03_evaluator.verdict.by_check.use_case_unknown": 0,
            "steps.s07c_action.status": "skipped",
            "run.status": "degraded",
        }, "evidence": [{"conclusion": "outputs.s07a_project_key.rows_derived.0.use_case",
                         "tools": ["jira.jira_get_issue"]}]},
    }


def test_w1_01_does_not_hand_off_to_inc022_when_tested(tmp_path):
    """AD-29 (#2389) + #2559: when wf_ams_inc_02_2.fptshop is tested in the DB, W1-01 skips
    s07c_action, writes nothing to Jira, and degrades cleanly instead of failing."""
    with_mon = _inc022_w1_case("inc022_paused_with_monitor", "FADS-9971", monitor_name="70480")
    with_mon["expect"]["decisions"]["steps.s07e_fields_handoff.status"] = "skipped"
    with_mon["expect"]["decisions"]["run.error"] = (
        "Quy trình xử lý cho mã INC-02.2 chưa được phát hành "
        "— AMS chọn quy trình và chạy tay."
    )
    no_mon = _inc022_w1_case("inc022_paused_without_monitor", "FADS-9972", monitor_name=None)
    no_mon["expect"]["decisions"]["outputs.s07e_fields_handoff.target_workflow"] = "wf_ams_w1_02.fptshop"
    no_mon["expect"]["decisions"]["run.error"] = (
        "Quy trình xử lý cho mã INC-02.2 chưa được phát hành "
        "— AMS chọn quy trình và chạy tay. · Ticket chưa có Monitor — đã chuyển AMS gắn Monitor."
    )
    golden = tmp_path / "w1_inc022_paused.jsonl"
    header = {"golden_config": {
        "pack_id": "ams-w1-ticket-coordination", "workflow_id": "wf_ams_w1_01.fptshop",
        "synthetic": True, "timezone": "Asia/Ho_Chi_Minh",
        "thresholds": {"decision_strict_min": 1.0},
        "users": {"approver": "ams.approver", "requester": "finance.lead"},
        "mock_servers": {"jira": "http://mcp-mock-jira.agentos.svc.cluster.local:8000",
                         "jira-write": "http://mcp-mock-jira-write.agentos.svc.cluster.local:8000"}}}
    golden.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in (header, with_mon, no_mon)) + "\n",
        encoding="utf-8")
    def _empty_extract(_vars, _step, spec):
        kinds = {op["kind"] for op in spec["operations"]}
        if "extract" in kinds:
            return {"extraction": {"data": {f: None for f in EXTRACTION_FIELDS}}}
        return {"text": "[MÔ PHỎNG]"}

    code, scores, _ = engine.run_golden(
        golden, tmp_path / "out", engine.compile_workflows(_w1(), "fptshop"),
        tenant="fptshop", model=_empty_extract)
    assert code == 0, scores
