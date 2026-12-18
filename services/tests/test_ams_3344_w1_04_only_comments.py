"""#3344 (spec ams-sr-20-1-software-key R-9, AD-11) — SR-20.1: only WF-W1-04 comments on the ticket.

W1-02 writes fields only; every ticket comment of SR-20.1 is handed to W1-04 through the existing
``reply_only`` + ``reply_text`` lane (the cmt 0–3 lane). Pins: (1) an agreed mail whose chain row has
``agree_team_comment`` hands W1-02 reply_only + that text, a W7 row (empty) keeps its old hand-off;
(2) SR-20.1 ``not_on_rsa`` is a reply_only verdict with the B sentence; (3) W1-02 replaces the
``{assignee}`` placeholder of the reply it forwards, and its comment steps are skipped on that lane;
(4) SR-06.1/07.1/08.1 (final_assign_manual) have no W1-02 comment step that can run. Red when reverted.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.tests._golden_fake_engine import _interpret, compiled_definition, load_pack_file
from services.tests.test_ams_3045_sr201_mail import _r04

PACKS = Path(__file__).resolve().parents[2] / "services/runtime/workforce_seed/packs"
W1, W2, W7 = "ams-w1-ticket-coordination.json", "ams-w2-order-payment-investigation.json", "ams-w7-data-export.json"

def _steps(pack: str, wf: str) -> dict:
    return {s["id"]: s for s in compiled_definition(load_pack_file(pack), wf)["steps"]}

def _raw(pack: str, wf: str) -> dict:
    p = json.loads((PACKS / pack).read_text("utf-8"))
    return {s["id"]: s for s in next(w for w in p["workflows"] if w["id"] == wf)["definition"]["steps"]}

def _run(step: dict, row: dict) -> dict:
    out = _interpret(step["config"]["skill_spec"], {"rows": [row]}, "run_t", step["id"])
    frame = next(iter(out.values()))
    return (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame

def test_an_agreed_sr_20_1_mail_hands_w1_02_a_reply_only_text():
    out = _r04()
    assert out["agree_reply_only"] is True and out["agree_team_comment"].startswith("Dear anh/chị {assignee},")
    w7 = _r04(request_id="handoff:wf_ams_sr_06_1.fptshop:ib_mail_send:FADS-1")
    assert w7["agree_reply_only"] is False  # W7 rows: empty chain comment, hand-off unchanged
    h = _raw(W7, "wf_ams_sr_data_export_mail_result")["r05_w102"]["params"]
    raw = json.dumps(h, ensure_ascii=False)
    assert "agree_reply_only" in raw and "rows_derived.0.agree_team_comment" in raw

def _s02d(verdict: str) -> dict:
    step = _steps(W2, "wf_ams_sr_20_1")["s02d_ticket_text"]
    row = dict(step["inputs"]["rows"][0]) if "inputs" in step else {}
    row.update({"verdict": verdict, "order_code": "58000000000000000020101", "reporter_name": "nv.mau",
                "sku_text": "", "pass_skus": "", "fail_skus": "", "not_on_order": "", "qty_diff": "",
                "not_done": "", "need_text": "", "missing_text": "", "other_orders": [], "join_status": "",
                "conclusion_pl": "", "conclusion_epic": "", "ticket_unread": 0})
    return _run(step, row)

def test_not_on_rsa_is_a_reply_only_verdict_with_the_owner_sentence():
    out = _s02d("not_on_rsa")
    assert out["reply_only"] is True
    assert out["reply_text"] == ("Dear anh/chị [~nv.mau], em chưa tìm thấy đơn hàng 58000000000000000020101 "
                                 "trên hệ thống bán hàng ICT, nhờ anh chị kiểm tra lại mã đơn giúp em.")
    assert _s02d("all_passed")["reply_only"] is False

def test_w1_02_tags_the_assignee_in_the_forwarded_reply_and_skips_its_own_comment():
    st = _steps(W1, "wf_ams_w1_02")
    base = {"assignee": "van.mau", "assignee_placeholder": "{assignee}", "old_body": "x", "team_comment": "",
            "uc_note": "", "nc_text": "", "no_conclusion": "", "existing_comments": []}
    out = _run(st["s04e_comment_text"], {**base, "reply_text": "Dear anh/chị {assignee}, nhờ xuất key."})
    assert out["reply_body"] == "Dear anh/chị [~van.mau], nhờ xuất key."
    assert _run(st["s04e_comment_text"], {**base, "reply_text": "Không chỗ giữ."})["reply_body"] == "Không chỗ giữ."
    raw = _raw(W1, "wf_ams_w1_02")
    for sid in ("s08_reply_handoff", "s08k_reply_handoff"):
        assert "s04e_comment_text.rows_derived.0.reply_body" in json.dumps(raw[sid]["params"], ensure_ascii=False)
    for sid in ("s06b_jira_add_comment", "s06hb_jira_add_comment", "s06kb_jira_add_comment", "s06kmb_jira_add_comment"):
        assert "not (reply_only and s00_run_inputs.rows_derived.0.reply_ready)" in _raw(W1, "wf_ams_w1_02")[sid]["guard"], sid

def test_data_export_use_cases_have_no_w1_02_comment_that_can_run():
    st = _steps(W1, "wf_ams_w1_02")
    rows = next(t for t in load_pack_file(W1)["tables"] if t["name"] == "ams_use_case_fields")["rows"]
    manual = {r["use_case"] for r in rows if r.get("final_assign_manual") is True}
    assert {"SR-06.1", "SR-07.1", "SR-08.1"} <= manual and "SR-20.1" not in manual
    g = _raw(W1, "wf_ams_w1_02")["s06kmb_jira_add_comment"]["guard"]  # needs manual AND not manual ⇒ never runs
    assert "and s00_run_inputs.rows_derived.0.final_assign_manual)" in g and g.endswith("and not s00_run_inputs.rows_derived.0.final_assign_manual")
    for sid in ("s06kb_jira_add_comment", "s05kt_jira_add_comment"):
        assert "not s00_run_inputs.rows_derived.0.final_assign_manual" in _raw(W1, "wf_ams_w1_02")[sid]["guard"], sid
