"""#2567 (chủ use case chốt mẫu 30/11/2026) — SR-23.2 and INC-02.3 comments read as plain text.

* No AMS-sheet step numbers ("Bước 5:", "Bước 8:", "(Bước 4.1)") in any sentence a requester / PL reads:
  the conclusion reasons (s03a rules), the conclusion table title, the SR-23.2 ticket note.
* SR-23.2 note follows the approved template: first line "Kiểm tra khuyến mãi trên đơn X (ticket Y).",
  "Đơn hàng (RSA ICT): …", one line per CTKM under "Khuyến mãi (cấu hình hiện tại trên Promotion):",
  "chưa tự kiểm được", a pointer to the attached image, "Kết luận: …"; W1-02 writes no extra summary
  (skip_narrative, as SR-22.1 / SR-22.2 #2488).

Offline (no DB). Red when reverted: each test.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from services.runtime.workforce_seed import load_pack

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
STEP_NO = re.compile(r"Bước\s*\d")


def _wf(pack_id: str, wf_id: str) -> dict:
    return next(w for w in load_pack(pack_id)["workflows"] if w["id"] == wf_id)


def _steps(pack_id: str, wf_id: str) -> dict:
    return {s["id"]: s for s in _wf(pack_id, wf_id)["definition"]["steps"]}


def _cases(name: str) -> list[dict]:
    rows = (GOLDEN / f"{name}.jsonl").read_text("utf-8").splitlines()[1:]
    return [json.loads(r) for r in rows if r.strip()]


def test_no_sheet_step_number_in_any_reason_or_title():
    for pack_id, wf_id in (("ams-w2-order-payment-investigation", "wf_ams_sr_23_2"),
                           ("ams-w4-channel-integration-check", "wf_ams_inc_02_3")):
        detect = _steps(pack_id, wf_id)["s03a_detect"]
        assert not STEP_NO.search(detect.get("title", "")), wf_id
        for rule in detect["params"]["rules"]:
            assert not STEP_NO.search(rule["reason"]), (wf_id, rule["id"])


def test_no_sheet_step_number_in_the_sr232_note_builder():
    ders = _steps("ams-w2-order-payment-investigation", "wf_ams_sr_23_2")["s03d_ticket_text"]["params"]["derivations"]
    for d in ders:
        assert not STEP_NO.search(d["expr"]), d["as"]


def test_sr232_note_follows_the_template_on_every_golden_case():
    for case in _cases("wf_ams_sr_23_2"):
        note = case["expect"]["decisions"]["outputs.s03d_ticket_text.rows_derived.0.ticket_note"]
        # the "Người thao tác" line names OMS steps from ams_oms_employee_steps ("Bước 9" = an OMS step
        # without a label), not the AMS sheet — every other line carries no step number
        lines = [ln for ln in note.split("\n") if not ln.startswith("Người thao tác")]
        assert not any(STEP_NO.search(ln) for ln in lines), case["id"]
        assert "không phải lúc tạo đơn" not in note and "giờ sửa cuối không phải giờ hoàn tất" not in note, case["id"]
        # #2812 (AMS 08/12): no workflow information in the note a project member reads
        assert not re.search(r"\(ticket [A-Z]+-\d", note), case["id"]  # no ticket key
        for leak in ("RSA ICT", "Promotion", "chưa tự kiểm được", "chưa đối chiếu", "ảnh đính kèm",
                     "Kết luận: ", "người phụ trách", "AMS "):
            assert leak not in note, (case["id"], leak)
        assert note.split("\n")[-1].endswith("."), case["id"]  # ends on the plain conclusion sentence


def test_sr232_tells_w1_02_to_skip_its_own_summary():
    steps = _steps("ams-w2-order-payment-investigation", "wf_ams_sr_23_2")
    ders = {d["as"]: d["expr"] for d in steps["s03d_ticket_text"]["params"]["derivations"]}
    assert ders["handoff_skip_narrative"] == "True"
    assert steps["s03e_handoff"]["params"]["handoff_inputs"]["skip_narrative"] == (
        "${s03d_ticket_text.rows_derived.0.handoff_skip_narrative?}")


def test_versions():
    assert _wf("ams-w2-order-payment-investigation", "wf_ams_sr_23_2")["version"] == "1.4.0"
    assert _wf("ams-w4-channel-integration-check", "wf_ams_inc_02_3")["version"] == "1.12.0"  # #2812; #2575 on top; #2866
