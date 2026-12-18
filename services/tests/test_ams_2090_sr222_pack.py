"""#2090 — spec ams-sr-22-2-lc-promotion R-2..R-9: SR-22.2 «Check thông tin khuyến mãi» Long Châu
(``wf_ams_sr_22_2``), the LC port of ``wf_ams_sr_23_2``.

Pinned (red when the property is broken):
  * the workflow ships in the W2 pack for ``long_chau`` only, read only (no write tool), and asks
    for ``published`` like every W2 workflow: W1's hand-off needs a published target, and the
    seed's ``set_published`` hooks keep it ``tested`` until lc-promotion-read is bound (spec R-10);
  * every aegis read (lc-rsa-order-read, lc-promotion-read) carries the ticket Monitor's SSO
    (``for_each.actor_from``), never the runner's — as SR-22.3;
  * a CTKM code is validated ``^[A-Za-z0-9_-]{1,40}$`` before it reaches the Promotion service
    (the service builds a Dynamic LINQ filter from it);
  * conclusions = the SR-23.2 rule table (one source), and ``ams_w2_conclusions`` holds the
    five Bước-5 rows of SR-22.2 / TADS with PL1.1 (assignee left to WF-W1-02's
    ``ams_assignee_by_pl``);
  * ``ams_ticket_required_fields`` holds the same four sheet fields as SR-23.2;
  * LC times are formatted, never zone-converted (SR-22.3 AD-16): no ``dt_in_zone`` anywhere.
"""

from __future__ import annotations

import json
from pathlib import Path

from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
PACK_ID = "ams-w2-order-payment-investigation"
FRAGMENT = ROOT / "services/runtime/workforce_seed/packs/authoring/fragments/wf_ams_sr_22_2.json"
WF, ICT = "wf_ams_sr_22_2", "wf_ams_sr_23_2"
AEGIS_READS = {
    "s01a_get_order_history": "mcp_lc_rsa_order_read_get_order_history",
    "s02a_find_promotion_by_code": "mcp_lc_promotion_read_find_promotion_by_code",
    "s02c_get_promotion_condition": "mcp_lc_promotion_read_get_promotion_condition_by_id",
}


def _pack() -> dict:
    return load_pack(PACK_ID)


def _wf(pack: dict, wid: str = WF) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wid)


def _steps(pack: dict, wid: str = WF) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack, wid)["definition"]["steps"]}


def _table(pack: dict, name: str) -> list[dict]:
    return next(t for t in pack["tables"] if t["name"] == name)["rows"]


def test_the_workflow_ships_for_long_chau_only_and_asks_to_publish():
    pack = _pack()
    wf = _wf(pack)
    assert pack["deployment"]["workflow_tenants"][WF] == ["long_chau"]
    # 1.1.0: Monitor do người chạy chọn (khuôn #2218); #2259: 1.0.3 — the W1-02 hand-off carries item_key + item_version + single_card
    assert wf["status"] == "published" and wf["version"] == "1.7.0"  # 1.6.0 + 1.7.0: #3379 góp ý chị Ngân TADS-69096 / TADS-69131 (ảnh kết quả + ghi chú Bước 8); 1.4.0: TADS-68545 ảnh theo góp ý AMS; 1.3.1: câu hỏi «Dear [~Reporter], chưa đủ cơ sở…» (#2798); 1.3.0: mã đơn Requester trả lời trong comment sau câu hỏi Monitor + câu «Dear [~Reporter]» đơn không tồn tại (#2779); 1.2.0: Tiêu đề ≠ Description mã đơn ⇒ hỏi lại (#2758); 1.1.9: mã CTKM trần KM-dddd-ddd (#2630); 1.1.7: Bước 8 câu mở đầu + không ảnh (#2484); 1.1.6: Bước 8 theo mã kết luận; 1.1.5: Bước 8 trả Monitor (#2441); 1.1.4: team + comment gọn (#2433); #2333: 1.1.1 (ams_required_fields)  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)
    assert wf["golden"] == "services/tests/fixtures/workflow_golden/wf_ams_sr_22_2.jsonl"
    assert f"workflow:{WF}" in pack["intent_labels"]
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == "lc-promotion-read")
    assert server["allow_tools"] == ["findPromotionByCode", "getPromotionConditionById"]
    assert (server["delegation_level"], server["transport"]) == ("L0", "aegis")


def test_every_aegis_read_carries_the_monitor_sso_and_nothing_writes():
    steps = _steps(_pack())
    for sid, skill in AEGIS_READS.items():
        s = steps[sid]
        assert s["skill_ref"]["skill_id"] == skill
        fe = s["for_each"]
        assert fe["actor_from"].endswith(".monitor_email}") and fe["on_item_error"] == "continue"
    skills = {s["skill_ref"]["skill_id"] for s in steps.values()}
    assert (
        skills & {"mcp_jira_jira_add_comment", "mcp_jira_files_write_jira_add_attachment"} == set()
    )
    assert steps["s03e_handoff"]["params"]["target_workflow"] == "wf_ams_w1_02"


def test_a_ticket_without_monitor_degrades_instead_of_reading_as_someone_else():
    s = _steps(_pack())["s01b_order_facts"]
    assert s["guard"] == "s00b_ticket_facts.rows_derived.0.can_conclude == 1"
    reasons = " ".join(c["reason"] for c in s["degrade_when_skipped"]["cases"])
    assert "Monitor" in reasons and "không bao giờ bằng người khác" in reasons


def test_a_promotion_code_is_validated_before_the_call():
    d = {x["as"]: x["expr"] for x in _steps(_pack())["s01b_order_facts"]["params"]["derivations"]}
    assert "regex_match(cell_text(c), '^[A-Za-z0-9_-]{1,40}$')" in d["promo_all"]
    assert d["max_promo_codes"] == "5"


def test_the_conclusions_are_the_sr232_rule_table():
    pack = _pack()
    ours = _steps(pack)["s03a_detect"]["params"]["rules"]
    ict = _steps(pack, ICT)["s03a_detect"]["params"]["rules"]
    assert [(r["id"], r["conditions"]) for r in ours] == [(r["id"], r["conditions"]) for r in ict]
    assert all("ICT" not in r["reason"] for r in ours)
    rows = [r for r in _table(pack, "ams_w2_conclusions") if r["use_case"] == "SR-22.2"]
    assert sorted(r["conclusion"] for r in rows) == sorted(
        [
            "mismatch_found",
            "not_compared",
            "conditions_not_met",
            "promotion_not_read",
            "conditions_met",
        ]
    )
    assert {(r["project"], r["pl"], r["assignee"]) for r in rows} == {("TADS", "PL1.1", "")}


def test_the_sheet_fields_are_the_sr232_ones():
    rows = _table(load_pack("ams-w1-ticket-coordination"), "ams_required_fields")  # #2333: W1 owns it
    ours = [(r["field"], r["pattern"]) for r in rows if r["use_case"] == "SR-22.2"]
    ict = [(r["field"], r["pattern"]) for r in rows if r["use_case"] == "SR-23.2"]
    # #2488 (FB-0054): SR-22.2 bỏ «mã user thao tác» (có ca hỏi user nào đã sửa CTKM); phần còn lại vẫn là của SR-23.2
    # #2524: SR-23.2 asks for the order code too (hand-over order_code); SR-22.2 is a separate use case, not changed here
    assert ours == [x for x in ict if x[0] not in ("user", "order_code")] and [f for f, _ in ours] == ["promo_code", "time", "goal"]


def test_lc_times_are_never_zone_converted():
    text = json.dumps(_wf(_pack()), ensure_ascii=False)
    assert "dt_in_zone" not in text and "run_zone" not in text
    assert "07:00)?$" in FRAGMENT.read_text(encoding="utf-8")  # VN local, optional offset stripped


def test_the_fragment_is_what_the_pack_ships():
    fragment = json.loads(FRAGMENT.read_text(encoding="utf-8"))
    assert fragment["workflow"]["definition"]["steps"] == _wf(_pack())["definition"]["steps"]
    assert fragment["tenants"] == ["long_chau"]


def test_step_5_hands_the_rsa_offline_team_so_w1_02_assigns_trungtm7():
    """#2433 (vận hành FB-0052, TADS-67498): PL1.1 giờ có 3 người phụ trách trong ams_assignee_by_pl ⇒ W1-02
    không chọn được Assignee. Sheet: «Bước 5: PL1.1, Assignee RSA TrungTM7» ⇒ mọi dòng SR-22.2 mang team
    rsa_offline và bàn giao truyền assignee_team. Đỏ khi hoàn lại: team rỗng / thiếu assignee_team."""
    pack = _pack()
    rows = [r for r in _table(pack, "ams_w2_conclusions") if r["use_case"] == "SR-22.2"]
    assert rows and {(r["pl"], r["team"]) for r in rows} == {("PL1.1", "rsa_offline")}
    hand = _steps(pack)["s03e_handoff"]["params"]
    assert hand["handoff_inputs"]["assignee_team"] == "${s03d_ticket_text.rows_derived.0.handoff_team?}"
    assert "assignee_team" in hand["business_keys"]


def test_the_comment_is_the_short_operations_template():
    """#2433: comment theo mẫu vận hành — đơn (SO, trạng thái, giờ tạo / hoàn tất, user), CTKM (mã, hiệu lực,
    trạng thái), chi tiết xem ảnh; không còn đoạn «Ticket …», «Khuyến mãi — theo cấu hình…», «Kết luận: Bước 5…»."""
    note = next(d["expr"] for d in _steps(_pack())["s03d_ticket_text"]["params"]["derivations"]
                if d["as"] == "ticket_note")
    for gone in ("ticket_sentence", "people_sentence", "finish_sentence", "promo_sentence", "conclusion_sentence"):
        assert gone not in note, gone
    for kept in ("order_line", "promo_block", "detail_sentence", "result_sentence", "route_sentence"):
        assert kept in note, kept


def test_step_8_goes_back_to_the_monitor_without_confirm_and_a_short_ask():
    """#2441 (vận hành FB-0053, TADS-67527): nhánh Bước 8 (thiếu thông tin / mã đơn sai / RSA không trả đơn)
    gán Assignee = Monitor, không chuyển «1. Confirm» (confirmed=false) và comment chỉ nêu thông tin cần bổ
    sung + dòng chi tiết ở ảnh. Đỏ khi hoàn lại: assignee rỗng / thiếu confirmed / comment dài."""
    steps = _steps(_pack())
    hand = steps["s03e_handoff"]["params"]
    assert hand["handoff_inputs"]["confirmed"] == "${s03d_ticket_text.rows_derived.0.handoff_confirmed?}"
    assert "confirmed" in hand["business_keys"]
    golden = Path(__file__).resolve().parent / "fixtures/workflow_golden/wf_ams_sr_22_2.jsonl"
    cases = {c["id"]: c["expect"]["decisions"] for c in map(json.loads, golden.read_text("utf-8").splitlines())
             if "expect" in c}
    key = "outputs.s03d_ticket_text.rows_derived.0."
    for cid in ("a_missing_info", "b_order_not_found", "c_info_incomplete"):
        assert cases[cid][key + "handoff_confirmed"] is False, cid
        assert cases[cid][key + "handoff_assignee"], cid
    note = cases["c_info_incomplete"][key + "ticket_note"]
    # #2484 (FB-0054): câu mở đầu do vận hành chốt, Bước 8 không gắn ảnh
    # #2798 (TADS-68422); lời 17/12 của chị Ngân, mục đánh số: #3379 (TADS-69131 ý 2)
    assert note.startswith("Dear anh/chị, chưa đủ cơ sở để kiểm tra nhờ anh/chị check lại và "
                           "chỉnh sửa/bổ sung lên Description các thông tin như sau:\n1) ")
    assert "Đơn " not in note and "Kết quả" not in note and "ảnh" not in note
    for cid in ("a_missing_info", "b_order_not_found", "c_info_incomplete"):
        assert cases[cid].get(key + "evidence_files", []) == [], cid
    assert cases["d_conditions_met"][key + "handoff_confirmed"] is None
