"""#2774 — góp ý vận hành chị Ngân trên TADS-68366 (INC-19.1, 07/12).

1. W1-02 1.61.0: the Jira comment no longer carries «Kết luận không cần chuyển đội dự án: …» (every use case); the note
   stays on the approval card. A run that did not conclude still explains itself.
2. INC-19.1 2.12.0: the summary image is named from the orders' data, not the run id ⇒ a re-run after the requester
   adds a proof (same order data) gives the same name ⇒ W1-02 ``s02d_evidence_check`` finds it on the ticket and does
   not attach a duplicate. The name still matches W1's ``evidence_file_pattern`` (AgentOS's own image, never a proof).
3. INC-19.1 2.12.0: a hand-over to a team lists only the handed orders (an order already refunded is not repeated).

Offline, no DB.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from services.tests.test_ams_2219_inc191_aegis import _derive, _steps, _wf

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1_PATTERN = r"(?i)^[a-z0-9-]+-(check|evidence)-run_[0-9a-f]{16}[.]png$"
NOTE = "Kết luận không cần chuyển đội dự án"
A, B = "80006221161795768722919", "80202858161794997035707"


def _w1_02_steps() -> dict:
    pack = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derive_w1(step: dict, row: dict) -> dict:
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


# ── 1. W1-02 comment ──────────────────────────────────────────────────────────────


def test_the_jira_comment_has_no_conclusion_note():
    step = _w1_02_steps()["s04e_comment_text"]
    note = "\n\nKết luận không cần chuyển đội dự án: giữ nguyên Assignee hiện tại (AMS Monitor) và trạng thái ticket."
    row = {"old_body": "Kiểm 2 đơn:\n- Đơn A ⇒ …", "team_comment": "", "uc_note": note, "nc_text": "",
           "no_conclusion": False, "existing_comments": []}
    assert _derive_w1(step, row)["comment_body"] == "Kiểm 2 đơn:\n- Đơn A ⇒ …"


def test_a_run_without_conclusion_still_explains_itself():
    step = _w1_02_steps()["s04e_comment_text"]
    note = "\n\nLượt kiểm tra của use case không ra kết luận: AMS (Monitor) xử lý tay, giữ nguyên trạng thái ticket."
    row = {"old_body": "Tóm tắt.", "team_comment": "", "uc_note": note, "nc_text": "", "no_conclusion": True,
           "existing_comments": []}
    assert _derive_w1(step, row)["comment_body"] == "Tóm tắt." + note
    assert _w1_02_steps()["s04e_comment_text"]["inputs"]["rows"][0]["no_conclusion"] == (
        "${s00_run_inputs.rows_derived.0.no_conclusion_run?}")


def test_the_mid_wait_override_is_the_body_alone():
    ds = {d["as"]: d["expr"] for d in _w1_02_steps()["s05cz_actor"]["params"]["derivations"]}
    assert "post_uc_note" not in ds["override_comment"]
    assert ds["override_comment"].startswith("cell_text(col['base_body']) if (col['drop_assignee']")


def test_the_card_still_shows_the_note():
    steps = _w1_02_steps()
    for sid in ("s05_approval", "s05h_chat_approval", "s05c_conclusion_approval"):
        assert "uc_unassigned_note" in steps[sid]["payload"]["summary"], sid


# ── 2. INC-19.1 summary image name ───────────────────────────────────────────────


def _facts(**over) -> list[dict]:
    base = {"order_found": 1, "read_failed": 0, "cancelled": 1, "paid": 1, "has_refund": 0, "bcq_read": 1,
            "bcq_paid": 1, "bcq_refunded": 0, "refund_status": None, "proof": 0}
    return [{**base, "order_code": A, **over}, {**base, "order_code": B, "has_refund": 1, "refund_status": "1"}]


def _name(facts: list[dict]) -> str:
    step = _steps()["s02b_refund_facts"]
    ds = [d for d in step["params"]["derivations"] if d["as"] in ("evidence_key", "evidence_filename")]
    return _derive_w1({"params": {**step["params"], "derivations": ds}}, {"facts": facts})["evidence_filename"]


def test_fix_the_image_name_is_stable_and_matches_the_w1_pattern():
    name = _name(_facts())
    assert re.match(W1_PATTERN, name) and name.startswith("tom-tat-evidence-run_")
    assert _name(_facts()) == name
    assert _name(_facts(proof=1)) == name  # the requester's proof does not change the image
    assert _name(_facts(has_refund=1, refund_status="0")) != name  # the order data changed ⇒ a new image
    assert _name(_facts()[::-1]) != name
    assert re.match(W1_PATTERN, _name([]))


def test_fix_the_image_and_the_hand_over_use_the_same_name():
    steps = _steps()
    ref = "${s02b_refund_facts.rows_derived.0.evidence_filename}"
    assert steps["s02d_refund_evidence"]["inputs"]["filename"] == ref
    assert steps["s03c_ticket_text"]["inputs"]["rows"][0]["evidence_filename"] == ref
    assert "${run_id}" not in json.dumps(steps["s02d_refund_evidence"]["inputs"])


# ── 3. INC-19.1 hand-over comment ────────────────────────────────────────────────


def _ticket(mapped: list[dict]) -> dict:
    text = _steps()["s03c_ticket_text"]["inputs"]["rows"][0]
    facts = [{"order_code": c, "order_found": 1, "read_failed": 0, "cancelled": 1, "status_name": "Cancelled",
              "order_date": "18/11/2026", "has_refund": 1 if c == A else 0, "refund_status": "1" if c == A else None,
              "refund_code": "RF1" if c == A else ""} for c in (A, B)]
    return _derive("s03c_ticket_text", {**text, "facts": facts, "issue_key": "TADS-68366", "n_orders": 2, "n_dropped": 0,
                                        "pl_in": None, "reporter_name": "70480", "team_pic": [], "evidence_ref": "ref-1",
                                        "proof_text": "anh.png lúc 2026-12-07 10:00", "first_check_date": "2026-12-05",
                                        "mapped": mapped})


def test_fix_a_hand_over_lists_only_the_handed_orders():
    got = _ticket([{"order_code": A, "check_id": "refund_line", "pl": "", "reason": ""},
                   {"order_code": B, "check_id": "proof_received", "pl": "PL1.1", "team": "payment",
                    "labels": ["PayNT"], "epic": "TADS-2778", "reason": ""}])
    assert got["has_pl"] == 1 and got["handoff_pl"] == "PL1.1"
    # 2.13.0 (chị Ngân 09/12): một câu, nêu đơn khi ticket có nhiều đơn; bỏ «Kiểm N đơn, chuyển xử lý …»
    assert got["order_lines"] == [f"Đã có chứng từ thanh toán đính kèm ticket (đơn {B})."]
    assert got["ticket_sentence"] is None
    assert A not in got["ticket_note"] and B in got["ticket_note"]


def test_a_reply_to_the_requester_still_lists_every_order():
    got = _ticket([{"order_code": A, "check_id": "refund_line", "pl": "", "reason": ""},
                   {"order_code": B, "check_id": "no_payment", "pl": "", "reason": ""}])
    assert got["has_pl"] == 0 and got["ticket_sentence"] is None  # 2.13.0: bỏ «Kiểm N đơn:»
    assert got["order_lines"] == [f"Đơn {A} AR đã có phiếu chi RF1 (đã duyệt), nhờ [~70480] kiểm tra lại.",
                                  f"Chi tiết đơn hàng {B} trên RSA chưa ghi nhận line thu, nhờ [~70480] cung cấp thêm "
                                  "chứng từ đã thanh toán."]


def test_versions():
    assert _wf()["version"] == "2.14.1"  # #3343: INC-19.1 2.14.1
    pack = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    overlay = json.loads((PACKS / "authoring/ams-w2-order-payment-investigation.json").read_text("utf-8"))
    frag = json.loads((PACKS / "authoring/fragments/wf_ams_inc_19_1.json").read_text("utf-8"))
    assert pack["pack_version"] == overlay["pack"]["pack_version"] == "0.7.97"  # 0.7.53: SR-23.2 promo log (#2912)
    # #3165: fragment gắn khối ams_agent_comments ⇒ pack có thêm các bước ib_* do finisher chèn;
    # phần còn lại phải vẫn khớp nguyên văn fragment.
    built = next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_19_1")
    assert [b["block"] for b in frag["include_blocks"]] == ["ams_agent_comments"]
    def _strip_block(step: dict) -> dict:
        dep = [d for d in step.get("depends_on", []) if not d.startswith("ib_comment")]
        return dict(step, depends_on=dep) if dep != step.get("depends_on") else step
    without_blocks = dict(built, definition=dict(
        built["definition"],
        steps=[_strip_block(s) for s in built["definition"]["steps"]
               if not s["id"].startswith("ib_agent_comments") and s["id"] != "ib_comment_history"]))
    assert without_blocks == frag["workflow"]
    w1 = json.loads((PACKS / "authoring/ams-w1-ticket-coordination.json").read_text("utf-8"))
    assert w1["workflows"]["wf_ams_w1_02"]["version"] == "2.7.0"  # #2934: W1-02 1.65.0
    assert NOTE not in json.dumps({d["as"]: d["expr"] for d in _w1_02_steps()["s04e_comment_text"]["params"]["derivations"]},
                                  ensure_ascii=False)


# ── 5. INC-06.1 2.8.0 — «khớp» lúc chạy vẫn chuyển dự án (TADS-68356) ──────────────


def _inc061_steps() -> dict:
    pack = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_06_1")
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _inc061_text(states: list[str]) -> dict:
    steps = _inc061_steps()
    text = steps["s03c_ticket_text"]["inputs"]["rows"][0]
    pack = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    table = {r["conclusion"]: r for r in next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")["rows"]
             if r["use_case"] == "INC-06.1"}
    codes = [f"9900100000000000000060{i}" for i in range(len(states))]
    mapped = [{"order_code": c, "check_id": s, "reason": "", **{k: table.get(s, {}).get(k) for k in
              ("pl", "team", "labels", "epic", "assignee", "requester_reply_result", "requester_reply_cause")}}
              for c, s in zip(codes, states)]
    facts = [{"order_code": c, "state": s, "provider_name": "Long Châu Delivery", "rsa_name": "Đang giao hàng",
              "rsa_code": "inDelivery", "car_phase": "progress", "car_status": "delivering"} for c, s in zip(codes, states)]
    return _derive_w1(steps["s03c_ticket_text"], {**text, "facts": facts, "mapped": mapped, "issue_key": "TADS-68356",
                                                   "monitor": "106123", "n_orders": len(states), "n_dropped": 0,
                                                   "pl_in": None, "evidence_ref": "ref-1",
                                                   # #2795: s02i / s02j skipped ⇒ the optional refs resolve to None
                                                   "rebook_lines": None, "hist_lines": None, "hist_ref": None})


def test_fix_every_order_matching_still_goes_to_the_project():
    got = _inc061_text(["carrier_match"])
    assert (got["has_pl"], got["handoff_pl"], got["handoff_team"]) == (1, "PL1.1", "shipment")
    assert got["to_reply"] == 0 and got["reply_result"] is None and got["handoff_assignee"] is None
    assert got["ticket_note"].startswith("Dear {assignee}, nhờ team hỗ trợ kiểm tra giúp em nhé.")  # #2807 (TADS-68434): câu chào thay câu kết luận
    assert got["team_comment"] == got["ticket_note"] and got["handoff_epic"] == "TADS-47652"
    assert "không cần xử lý" not in got["ticket_note"] and got["mismatch_lines"] == []


def test_a_mismatch_with_a_match_hands_both_over():
    got = _inc061_text(["carrier_mismatch", "carrier_match"])
    assert got["n_mismatch"] == 1 and got["ticket_note"].startswith("Dear {assignee}, nhờ team hỗ trợ kiểm tra giúp em nhé.")  # #2807
    assert "⇒ chuyển" not in got["ticket_note"]  # #2791 (chị Ngân 08/12): câu kết luận không nêu «chuyển PL1.1»
    assert "Các đơn khớp không cần xử lý." not in got["ticket_note"]
    assert "Đơn hiện đã khớp: nhờ team kiểm tra thêm nguyên nhân lệch" in got["ticket_note"]
    assert len(got["mismatch_lines"]) == 1


def test_an_unreadable_carrier_goes_to_the_project_and_only_an_unread_order_to_the_monitor():
    # #2807 (TADS-68433): đầu vào đã kiểm mà chưa đọc được trạng thái ở NVC ⇒ vẫn chuyển dự án
    got = _inc061_text(["carrier_match", "carrier_unreadable"])
    assert (got["has_pl"], got["to_monitor"], got["handoff_pl"], got["handoff_team"]) == (1, 0, "PL1.1", "shipment")
    got = _inc061_text(["carrier_match", "read_failed"])  # Monitor không đọc được đơn ⇒ vẫn trả Monitor trước (#2774)
    assert (got["has_pl"], got["to_monitor"], got["handoff_assignee"]) == (0, 1, "106123")


def test_inc061_versions_and_table():
    pack = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    frag = json.loads((PACKS / "authoring/fragments/wf_ams_inc_06_1.json").read_text("utf-8"))
    assert next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_06_1")["version"] == frag["workflow"]["version"] == "2.12.0"
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    assert table["version"] == "1.67.0"
    rule = next(r for r in _inc061_steps()["s03a_detect"]["params"]["rules"] if r["id"] == "carrier_match")
    assert "Bước 5: PL1.1, team Shipment" in rule["reason"] and "Bước 8" not in rule["reason"]
