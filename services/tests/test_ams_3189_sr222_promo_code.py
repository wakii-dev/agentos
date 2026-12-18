"""SR-22.2 — mã CTKM Requester nêu bị nuốt, và Type không đổi về Support Request (#3189).

TADS-68943 (15/12/2026): chị Quyên gõ ``KM-1026-057888`` (dư 3 số, không có trên
Promotion Thuốc). AgentOS **bỏ qua mã đó**, đi đối chiếu 2 CTKM vốn có trên đơn rồi kết
luận *"các điều kiện đều đạt"* và đẩy Bước 5. Chị Quyên: *"nếu trên ticket cần kiểm tra 1
CTKM khác có trên đơn thì có kết luận được không á — chị thấy là nó chưa bắt được"*.

Gốc là **#2398 tái diễn**: cùng trường ``promo_code`` nhưng hai nơi dùng hai mẫu khác nhau
(cả hai vào cùng commit ``d26a3ce652``, #2630):

* cổng dữ liệu — bảng ``ams_required_fields``: ``km-\\d{4}-\\d{3}`` (không ``\\b``) ⇒ khớp
* trích giá trị — ``s00b_ticket_facts.text_codes``: ``(?i)\\bkm-\\d{4}-\\d{3}\\b`` ⇒ KHÔNG khớp

Cổng cho qua, WF trích tay trắng ⇒ hiểu nhầm "Requester không nêu CTKM nào".

Bản sửa cho cả hai nơi dùng ``km-\\d+-\\d+`` (một nguồn, không đoán định dạng hợp lệ —
mẫu AMS gửi có cả ``KM-1023-0099``), rồi để Promotion Thuốc quyết định mã có tồn tại không.

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
WF = "wf_ams_sr_22_2"
BAD = "KM-1026-057888"      # mã Requester gõ dư số — không có trên Promotion
GOOD = "KM-1026-057"        # mã thật, có áp trên đơn


def _pack(name: str = "ams-w2-order-payment-investigation.json") -> dict:
    return json.loads((PACKS / name).read_text(encoding="utf-8"))


def _wf(pack: dict | None = None, wid: str = WF) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wid)


def _steps(wid: str = WF) -> dict:
    return {s["id"]: s for s in _wf(wid=wid)["definition"]["steps"]}


def _expr(step: str, name: str, wid: str = WF) -> str:
    return next(d["expr"] for d in _steps(wid)[step]["params"]["derivations"] if d["as"] == name)


def _ev(step: str, name: str, col: dict, wid: str = WF):
    return evaluate(_expr(step, name, wid), {"col": col})


def _required_row(use_case: str) -> dict:
    table = next(t for t in _pack("ams-w1-ticket-coordination.json")["tables"]
                 if t["name"] == "ams_required_fields")
    return next(r for r in table["rows"] if r["use_case"] == use_case and r["field"] == "promo_code")


# ── gốc: hai nơi phải đọc cùng một mã ────────────────────────────────────────
def test_the_gate_and_the_extractor_agree_on_the_code_the_requester_typed():
    """#2398: có/thiếu phải suy ra từ đúng mẫu mà UC dùng để lấy giá trị."""
    import re
    gate = _required_row("SR-22.2")["pattern"]
    text = "Mã đơn: 8" + "0" * 22 + f"\n{BAD}"
    gate_hit = bool(re.search(gate, text.lower()))
    extracted = _ev("s00b_ticket_facts", "text_codes", {"text": text, "code": ""})
    assert gate_hit is True, "cổng dữ liệu vẫn phải coi là ticket có nêu CTKM"
    assert extracted == [BAD], "và UC phải trích được đúng mã đó — đỏ khi gỡ bản sửa"


@pytest.mark.parametrize("text, want", [
    (f"{BAD}", [BAD]),                                   # mã trần, dư số
    (f"CTKM: {BAD}", [BAD, BAD]),                         # có nhãn (asked_codes khử trùng)
    ("nhờ kiểm tra CTKM KM-1023-0099 trên đơn",                       # 4 số cuối
     ["KM-1023-0099", "KM-1023-0099"]),
    ("đơn này không nêu mã nào", []),
])
def test_the_code_is_read_whatever_its_length(text, want):
    assert _ev("s00b_ticket_facts", "text_codes", {"text": text, "code": ""}) == want


def test_duplicates_are_dropped_downstream():
    assert _ev("s00b_ticket_facts", "asked_codes",
               {"input_codes": [], "text_codes": [BAD, BAD, GOOD]}) == [BAD, GOOD]


# ── ca mới: mã Requester nêu không có trên Promotion ─────────────────────────
@pytest.mark.parametrize("promos, want", [
    ([{"code": BAD, "found": 0, "failed": 0}], 1),                      # không tồn tại
    ([{"code": BAD, "found": 0, "failed": 1}], 0),                      # lỗi tra — không kết luận
    ([{"code": BAD, "found": 1, "failed": 0}], 0),                      # có trên Promotion
    ([{"code": "KM-9999-999", "found": 0, "failed": 0}], 0),            # mã của đơn, không phải Requester nêu
])
def test_only_a_code_the_requester_asked_about_counts_as_unknown(promos, want):
    # #3379: mã Requester hỏi đi qua asked_live trước (mã bị thay ở bình luận bị loại ở đó)
    col = {"promos": promos, "asked_rows": [{"code": BAD, "state": "missing_final"}], "superseded": []}
    col["asked_live"] = _ev("s02d_promo_conditions", "asked_live", col)
    assert _ev("s02d_promo_conditions", "asked_unknown_count", col) == want


def test_the_unknown_flag_reaches_the_rules():
    assert _ev("s02g_check", "asked_unknown_found", {"asked_unknown": 1}) == 1
    assert _ev("s02g_check", "asked_unknown_found", {"asked_unknown": 0}) == 0


def test_an_unknown_code_is_decided_before_not_applied_on_the_order():
    ids = [r["id"] for r in _steps()["s03a_detect"]["params"]["rules"]]
    assert "promo_code_not_found" in ids
    assert ids.index("promo_code_not_found") < ids.index("mismatch_found")


def test_an_unknown_code_asks_the_reporter_instead_of_handing_over():
    assert _ev("s03d_ticket_text", "to_monitor", {"check_id": "promo_code_not_found"}) == 1
    assert _ev("s03d_ticket_text", "to_monitor", {"check_id": "conditions_met"}) == 0


def test_the_question_uses_the_words_ams_defined():
    """#3379 (chị Ngân 17/12, TADS-69096 ý 1): lời mới, vẫn nêu mã như SR-23.2."""
    note = _ev("s03d_ticket_text", "monitor_note", {
        "check_id": "promo_code_not_found", "asked_unknown_text": BAD,
        "reporter_name": "quyenlt3", "ticket_unread": 0, "ticket_unread_text": "",
        "order_code": "8" + "0" * 22, "code_valid": 1, "missing": [], "order_mismatch": 0,
        "summary_order_codes": [], "desc_order_codes": []})
    assert note == (f"Dear [~quyenlt3], check thấy CTKM {BAD} không tồn tại, nhờ anh/chị "
                    "chỉnh sửa & bổ sung Mã CTKM lên Description giúp em nhé.")


# ── comment phải nêu CTKM Requester hỏi (chị Quyên 15/12) ────────────────────
def test_the_comment_names_the_code_the_requester_asked_about():
    block = _ev("s03d_ticket_text", "promo_block", {
        "check_id": "mismatch_found", "has_promo": 1, "promo_more": 0,
        "asked_summary": f"{BAD} (không có trên đơn)",
        "promo_lines": [f"- {GOOD}: hiệu lực … — có áp trên đơn."]})
    assert "CTKM cần kiểm tra (Requester nêu)" in block
    assert BAD in block
    assert "CTKM đã đối chiếu" in block, "tiêu đề cũ «CTKM trên đơn» sai khi có mã ngoài đơn"


def test_the_summary_says_what_happened_to_each_asked_code():
    col = {"asked_rows": [{"code": BAD}, {"code": GOOD}], "superseded": [],
           "promos": [{"code": BAD, "found": 0, "failed": 0}, {"code": GOOD, "found": 1, "failed": 0}],
           "code_rows": [{"code": BAD, "on_order": "không", "result": "không tìm thấy CTKM"},
                         {"code": GOOD, "on_order": "có", "result": ""}]}
    col["asked_live"] = _ev("s02d_promo_conditions", "asked_live", col)
    got = _ev("s02d_promo_conditions", "asked_summary", col)
    assert f"{BAD} (không tồn tại trên Promotion)" in got
    assert f"{GOOD} (có trên đơn)" in got


# ── điểm 1: Type ─────────────────────────────────────────────────────────────
def test_the_ticket_type_moves_to_support_request_like_sr_22_1():
    assert _ev("s03d_ticket_text", "issue_type_to", {}) == "Support Request"
    handoff = _steps()["s03e_handoff"]["params"]["handoff_inputs"]
    assert handoff["issue_type_to"] == "${s03d_ticket_text.rows_derived.0.issue_type_to}"
    # SR-22.1 (đã nghiệm thu) làm y hệt — SR-22.2 trước đây bị sót
    assert _ev("s03d_ticket_text", "issue_type_to", {}, wid="wf_ams_sr_22_1") == "Support Request"


# ── phạm vi: không đụng UC của người khác ────────────────────────────────────
def test_sr_23_2_is_left_alone():
    """SR-23.2 dính cùng lỗi nhưng là UC của người khác — tách issue riêng."""
    assert "d{4}" in _expr("s00b_ticket_facts", "text_codes", wid="wf_ams_sr_23_2")
    assert _required_row("SR-23.2")["pattern"].endswith("km-\\d{4}-\\d{3}")
    assert "d{4}" not in _expr("s00b_ticket_facts", "text_codes")


def test_versions():
    pack = _pack()
    assert _wf(pack)["version"] == "1.7.0"  # 1.6.0 / 1.7.0: #3379
    frag = json.loads((PACKS / "authoring/fragments/wf_ams_sr_22_2.json").read_text(encoding="utf-8"))
    assert frag["workflow"]["version"] == "1.7.0"
    w1 = _pack("ams-w1-ticket-coordination.json")
    assert next(t for t in w1["tables"] if t["name"] == "ams_required_fields")["version"] == "1.61.0"
    assert next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")["version"] == "1.169.0"
