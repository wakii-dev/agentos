"""#2798 — chị Ngân 08/12, TADS-68422 (SR-22.2 thiếu điều kiện đầu vào).

1. Câu hỏi thiếu thông tin: «Dear [~Reporter], chưa đủ cơ sở để kiểm tra, nhờ anh/chị bổ sung thêm thông tin như sau: mã đơn hàng
   Long Châu (23 chữ số).» (Bước 8 của SR-22.2) và «… bổ sung thêm thông tin CTKM.» (W1-01 kiểu ``dear_basis``; nhãn CTKM ở cột
   ``ask`` của ``ams_required_fields``).
2. User bổ sung mã đơn không tồn tại mà W1-01 hỏi CTKM trước: ``ams_use_case_fields.required_in_use_case`` (SR-22.2) ⇒ W1-01 không
   hỏi danh sách bắt buộc của SR-22.2, chuyển thẳng; SR-22.2 tự kiểm theo thứ tự mã đơn → đơn tồn tại → CTKM.
3. Nhận câu hỏi mã đơn trong comment (#2779) nhận cả câu mới.

Offline, no DB. Mã đơn là mã giả.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.tests.test_ams_2121_sr23_gapfix import _derive, _steps, _table

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = "ams-w1-ticket-coordination.json"
SR = "wf_ams_sr_22_2"
CODE = "99001000000000000002798"
R = "[~chiennd22]"


def _w1() -> dict:
    return json.loads((PACKS / W1).read_text("utf-8"))


def _w1_steps() -> dict:
    w = next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_01")
    return {s["id"]: s for s in w["definition"]["steps"]}


def _w1_derive(step: str, row: dict) -> dict:
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(_w1_steps()[step]["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.to_dict("records")[0]


def _w1_table(name: str) -> dict:
    return next(t for t in _w1()["tables"] if t["name"] == name)


def _ask(uc: str, labels: list[str]) -> dict:
    return _w1_derive("s03b_ask_reasons", {
        "rules": [{"ask": "", "label": x} if x != "CTKM" else {"ask": "CTKM", "label": "mã / tên cơ cấu khuyến mãi"}
                  for x in labels], "present": [0] * len(labels), "reasons": ["r"], "missing_hit": 1,
        "styles": _w1_table("ams_ask_styles")["rows"], "use_case": uc, "reporter_name": "chiennd22",
        "mention": R + " ", "key": "TADS-1", "route_note": "", "unlisted_note": "", "order_mismatch": 0})


def test_fix_w1_01_asks_sr_22_2_in_ams_words():
    assert {"use_case": "SR-22.2", "ask_style": "dear_basis"} in _w1_table("ams_ask_styles")["rows"]
    promo = next(r for r in _w1_table("ams_required_fields")["rows"]
                 if r["use_case"] == "SR-22.2" and r["field"] == "promo_code")
    assert promo["ask"] == "CTKM"
    got = _ask("SR-22.2", ["CTKM"])
    assert got["ask_body"] == f"Dear {R}, chưa đủ cơ sở để kiểm tra, nhờ anh/chị bổ sung thêm thông tin CTKM."
    assert got["ask_reporter"] == ""
    two = _ask("SR-22.2", ["CTKM", "thời gian áp dụng"])["ask_body"]
    assert two == f"Dear {R}, chưa đủ cơ sở để kiểm tra, nhờ anh/chị bổ sung thêm thông tin như sau: CTKM; thời gian áp dụng."
    # use case khác giữ câu cũ
    assert _ask("SR-10.1", ["thiếu X"])["ask_body"].startswith(f"{R} AMS đã tiếp nhận ticket TADS-1.")


def test_fix_w1_01_leaves_the_sr_22_2_required_check_to_the_use_case():
    rows = _w1_table("ams_use_case_fields")["rows"]
    assert [r["use_case"] for r in rows if r["required_in_use_case"]] == ["SR-22.2", "SR-22.1"]
    req = _w1_table("ams_required_fields")["rows"]
    base = {"required": req, "summary": "s", "description": "d", "comments": [], "reporter": "r", "reporter_name": "r",
            "supplied": "", "excluded_indexes": [], "uc_fields": rows}
    assert _w1_derive("s03l_line_values", {**base, "use_case": "SR-22.2"})["required"] == []
    assert len(_w1_derive("s03l_line_values", {**base, "use_case": "SR-22.3"})["required"]) > 0


def _note(check_id: str, code_valid: int, missing: list) -> str:
    text = _steps(SR)["s03d_ticket_text"]["inputs"]["rows"][0]
    row = {k: None for k in text}
    row.update({"check_id": check_id, "code_valid": code_valid, "order_code": "" if not code_valid else CODE,
                "order_mismatch": 0, "missing": missing, "ticket_unread": 0, "ticket_unread_text": "",
                "reporter_name": "chiennd22", "issue_key": "TADS-68422", "issue_type": "Support Request",
                "code_from_comment": 0})
    return _derive(SR, "s03d_ticket_text", [row])[0]["monitor_note"]


def test_fix_sr_22_2_step_8_asks_in_ams_words():
    """Lời 08/12 (#2798) được chị Ngân thay bằng lời 17/12 (TADS-69131 ý 2, #3379): một câu, mục đánh số."""
    assert _note("missing_info", 0, []) == (
        f"Dear {R}, chưa đủ cơ sở để kiểm tra, nhờ anh/chị check lại và chỉnh sửa/bổ sung lên "
        "Description: Thiếu thông tin mã đơn hàng Long Châu (23 chữ số).")
    assert _note("info_incomplete", 1, ["CTKM"]) == (
        f"Dear {R}, chưa đủ cơ sở để kiểm tra, nhờ anh/chị check lại và chỉnh sửa/bổ sung lên "
        "Description: Thiếu thông tin CTKM.")
    both = _note("missing_info", 0, ["CTKM"])
    assert "Requester" not in both
    assert both.endswith("như sau:\n1) Thiếu thông tin mã đơn hàng Long Châu (23 chữ số)\n2) Thiếu thông tin CTKM")


def test_the_comment_code_is_still_found_after_the_new_ask():
    from services.tests.test_ams_2779_sr222_comment_code import _facts, _reply

    ask = {"author_name": "106123", "created": "2026-12-08T09:56:21.628+0700",
           "body": f"Dear {R}, chưa đủ cơ sở để kiểm tra, nhờ anh/chị bổ sung thêm thông tin như sau: mã đơn hàng Long Châu "
                   "(23 chữ số)."}
    got = _facts(comments=[ask, _reply(CODE, at="2026-12-08T10:08:24.318+0700")])
    assert (got["code"], got["code_from_comment"]) == (CODE, 1)


def test_versions():
    w = next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_01")
    assert w["version"] == "1.172.0"
    assert (_w1_table("ams_ask_styles")["version"], _w1_table("ams_required_fields")["version"],
            _w1_table("ams_use_case_fields")["version"]) == ("1.5.0", "1.55.0", "1.62.0")
    pack = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    assert next(x for x in pack["workflows"] if x["id"] == SR)["version"] == "1.5.0"
    assert pack["pack_version"] == "0.7.53"  # 0.7.53: SR-23.2 promo log (#2912)
