"""Offline doubles for the INC-12.2 / INC-12.4 golden (spec ams-inc-12-2-aegis Nháp 10 + 12, wf 1.3.0): the OCR
(``read_ref`` document mode) and the grounded extractor (op ``extract`` of ``s02d_image_fields``)
have no stand-in in the fake engine, so the test supplies both, keyed by the golden's image FILE
NAME (synthetic, same shape as ``_w3_inc121_doubles``). An unlisted file is unreadable (no text).

The extractor goes through the platform's own Phase-C check (``validate_extraction_result``) with
the step's own ``fields``: a value the document does not carry comes back null.

Codes are the mock transactions of ``tools/mcp_mock/fixtures/ict-pis-portal-read.json``
(``11201MOCKTXN<7 digits>ABCDEFGH``, 27 characters, no run of 9+ digits)."""
from __future__ import annotations

INC122 = "wf_ams_inc_12_2"
SHOP = "11201"


def code(tail: str) -> str:
    """The mock FRT transaction code of ``tail`` (``1220001`` …)."""
    return f"{SHOP}MOCKTXN{tail}ABCDEFGH"


def _pending(tail: str, label: str = "Đang xử lý", ocr: str | None = None) -> dict:
    return {"image_kind": "pending_status", "txn_code": code(tail), "ui_status_label": label,
            "ocr": ocr or f"Chi tiết giao dịch thu hộ\nMã giao dịch: {code(tail)}\nTrạng thái: {label}"}


def _partner(tail: str, kind: str = "partner_check", result: str = "Đối tác xác nhận đã nhận tiền, "
             "giao dịch còn chờ xử lý (mẫu)") -> dict:
    head = "Xác nhận của Kế toán (KTHO)" if kind == "ktho_confirm" else "Kiểm tra với đối tác"
    return {"image_kind": kind, "txn_code": code(tail), "is_partner": "yes", "partner_result": result,
            "ocr": f"{head}\nMã giao dịch: {code(tail)}\nPhản hồi: {result}"}


TAILS = [f"12200{n:02d}" for n in range(1, 20)]
ONLINE = "30298"                                            # INC-12.4 (spec Nháp 12 §Design.11)

def code124(tail: str) -> str:
    """The mock INC-12.4 (online shop 30298) transaction code of ``tail`` (``1240001`` …)."""
    return f"{ONLINE}MOCKTXN{tail}ABCDEFGH"

def _pending124(tail: str, label: str = "Đang xử lý") -> dict:
    c = code124(tail)
    return {"image_kind": "pending_status", "txn_code": c, "ui_status_label": label,
            "ocr": f"Chi tiết giao dịch thu hộ online\nMã giao dịch: {c}\nTrạng thái: {label}"}

TAILS124 = [f"12400{n:02d}" for n in range(1, 9)]
SHORT = code("1220001")[-7:]                                # «BCDEFGH»: the tail of EVERY mock code
SHORT8 = code("1220001")[-8:]                               # «ABCDEFGH»: the 8-char tail (#2782)

def _list(short: str, label: str = "Đang xử lý") -> dict:
    """A PIM «Quản lý tình trạng đơn hàng» list row: the search box cut, the code's 7 last chars."""
    return {"image_kind": "pending_status", "txn_code": short, "ui_status_label": label,
            "ocr": (f"Quản lý tình trạng đơn hàng\nTìm kiếm: {SHOP}MOCKTX\n"
                    f"Thu hộ | Thu hộ hóa đơn điện mẫu | {label} | {short} | 18/11/2026 (mẫu)")}

IMAGES: dict[str, dict] = {
    **{f"pending-{t}.png": _pending(t) for t in TAILS},
    **{f"doi-tac-{t}.png": _partner(t) for t in TAILS},
    "ktho-1220001.png": _partner("1220001", kind="ktho_confirm",
                                 result="KTHO xác nhận đã trừ tiền của giao dịch (mẫu)"),
    # a pending screen that says «Đã tạo» while PIM says 2 ⇒ contradiction (DD-6) ⇒ ams_choose
    "pending-da-tao-1220001.png": _pending("1220001", label="Đã tạo"),
    # a filter menu: many labels on one screen ⇒ the label is not kept (no false contradiction)
    "pending-menu-1220001.png": _pending("1220001", label="Đã tạo", ocr=(
        f"Tất cả | Đã tạo | Đang xử lý | Hoàn tất | Thất bại\nMã giao dịch: {code('1220001')}")),
    # the label the extractor invents is NOT on the image ⇒ dropped (no false contradiction)
    "pending-ao-giac-1220001.png": {**_pending("1220001"), "ui_status_label": "Đã tạo"},
    # a pending screen of ANOTHER code (not on the ticket) ⇒ does not count
    "pending-ma-khac.png": _pending("1229999"),
    "anh-khac.png": {"image_kind": "other", "ocr": "Ảnh chụp màn hình khác (mẫu)"},
    # R-3.3 (1.0.1): the PIM / mRSA LIST shows only the 7 last characters (shortTransactionCode) of
    # a code; every mock code ends in «BCDEFGH», so a ticket with two codes shares that tail
    "pim-list-short.png": _list(SHORT),
    # #2945 (FADS-53371 / 53375): the extractor returns the code with the masked time glued behind it
    "pim-list-glued-time.png": {**_list("6098224"), "txn_code": "6098224 16:***", "ocr": (
        "Quản lý tình trạng đơn hàng\nTìm kiếm: 11201MOCKTX\n"
        "Thu hộ | Thu hộ hóa đơn điện mẫu | Đang xử lý | 6098224 16:*** | 18/11/2026 (mẫu)")},
    # #2950 (FADS-53397 / 53402 / 53404): the mRSA detail screen has no «Mã giao dịch», only the 8 digits next
    # to the service name; the OCR reads «Chứa hoàn tất». The extractor cut the label to «Hoàn tất» (A) and
    # returned a junk code (B)
    "pim-detail-cut-label.png": {"image_kind": "pending_status", "txn_code": "6098224",
        "ui_status_label": "Hoàn tất", "ocr": (
        "Chi tiết giao dịch ⚡ Điện | Điện Lực Miền Nam • 6098224 ❐ Chứa hoàn tất ⓘ Nhà cung cấp chưa phản hồi "
        "kết quả. Tổng thanh toán 1.026.000đ Cửa hàng 11201 Số hợp đồng PB0200056235")},
    "pim-detail-junk-code.png": {"image_kind": "pending_status", "txn_code": "CI v202612071652",
        "ui_status_label": "Chưa hoàn tất", "ocr": (
        "Chi tiết giao dịch ⚡ Điện | Điện Lực Miền Nam • 6098224 ❐ [Chưa hoàn tất] ⓘ Nhà cung cấp chưa phản hồi "
        "kết quả. CI v202612071652 Tổng thanh toán 1.026.000đ Cửa hàng 11201")},
    "pim-list-short-no-label.png": {**_list(SHORT), "ui_status_label": None, "ocr": (
        f"Quản lý tình trạng đơn hàng\nThu hộ | Thu hộ hóa đơn điện mẫu | {SHORT} | 18/11/2026 (mẫu)")},
    "pim-list-other-tail.png": _list("BCDEFGX"),
    # 7 characters from the MIDDLE of the ticket code (not its tail) ⇒ no match
    "pim-list-mid7.png": _list("1220001"),
    # #2782 (1.3.5, FADS-53236): the PIM WEB screen shows the 8 last characters
    # (shortTransactionCode) of the transaction code — accepted like the 7-char tail
    "pim-list-short8.png": _list(SHORT8),
    # 8 characters that are NOT the tail of the ticket code ⇒ no match
    "pim-list-short8-other.png": _list("XBCDEFGH"),
    # INC-12.4: one pending screen per online code; «Đã tạo» for a PIM status 1, «Đang xử lý» on a
    # status-1 code ⇒ contradiction (R-15)
    **{f"pending-124-{t}.png": _pending124(t) for t in TAILS124},
    "pending-124-da-tao-1240002.png": _pending124("1240002", label="Đã tạo"),
}


def ocr_text(name: str) -> str | None:
    f = IMAGES.get(name)
    return None if f is None else f["ocr"]


def _read_document(data, params, ctx) -> dict:
    import pandas as pd

    from services.runtime.operations._ref_document import IMAGE_NO_TEXT
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d)
        for d in (data if isinstance(data, list) else [data])]
    assert len(refs) <= int(params.get("max_files") or 10)
    texts = [ocr_text(str(r).rsplit("/", 1)[-1]) for r in refs]
    if not all(texts):
        raise OperationError(f"read_ref (document): [{IMAGE_NO_TEXT}] không đọc được chữ nào "
                             "từ tệp đính kèm", kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def _model(vars_: dict, step: dict, spec: dict) -> dict:
    """The grounded extractor of ``s02d_image_fields`` (only the MODEL is doubled)."""
    from services.api.config import settings
    from services.runtime.ai.eval.extraction_validation import validate_extraction_result
    from services.runtime.ai.extraction_contract import ENUM_TYPE, validate_field_config

    kinds = {op["kind"] for op in spec["operations"]}
    assert "extract" in kinds and str(step["id"]).startswith("s02d_image_fields"), step["id"]
    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    fields = validate_field_config(op["params"]["fields"], limits=settings)
    img = vars_.get("img") or {}
    got = IMAGES.get(str(img.get("file")), {})
    doc = str(img.get("text") or "")
    data = {f["name"]: got.get(f["name"]) or None for f in fields}
    evidence = {f["name"]: {"source_span": None if f["type"] == ENUM_TYPE or data[f["name"]] is None
                            else {"quote": data[f["name"]]}} for f in fields}
    return {"extraction": validate_extraction_result(doc, {"data": data, "evidence": evidence},
                                                     fields)}


def doubles(monkeypatch) -> dict:
    """The offline doubles the INC-12.2 golden needs (engine ``model`` + the OCR patch)."""
    from services.runtime.operations import _ref_document

    monkeypatch.setattr(_ref_document, "read_document", _read_document)
    return {"model": _model}
