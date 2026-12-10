"""Offline OCR double for the SR-18.1 golden (spec ams-sr-18-1, wf 2.10.0, #3005).

The fake engine has no stand-in for the OCR (``read_ref`` document mode), and since 2.10.0 every
LC Vaccine code of a ticket must be read on an image of the reporter, so the golden supplies the text
of its images, keyed by the image FILE NAME (synthetic, same shape as ``_w3_inc121_doubles``):

* ``rsa-<4 digits>.jpg``   an RSA screen of the customer ``LP9…<4 digits>`` (the screen shows the LC Vaccine code);
* ``anh-mo.jpg``           an image the OCR reads nothing from (blurry, not an RSA screen) — the reporter is asked;
* ``anh-loi-ocr.jpg``      an OCR error (not the reporter's fault) — a degraded run, nobody is asked;
* any other file name      no text (as ``anh-mo.jpg``).
"""
from __future__ import annotations

LCV_PREFIX = "LP" + "9" + "0" * 13  # LP + 14 digits; the golden codes end in 4 more digits (LP9…0002)


def ocr_text(name: str) -> str:
    if name.startswith("rsa-") and name.endswith(".jpg") and name[4:-4].isdigit():
        return f"Hồ sơ khách Mã LC Vaccine: {LCV_PREFIX}{name[4:-4]}"
    return ""


def _read_document(data, params, ctx) -> dict:
    import pandas as pd

    from services.runtime.operations._ref_document import IMAGE_NO_TEXT
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d) for d in (data if isinstance(data, list) else [data])]
    names = [str(r).rsplit("/", 1)[-1] for r in refs]
    if "anh-loi-ocr.jpg" in names:
        raise OperationError("read_ref (document): dịch vụ OCR lỗi (mẫu)", kind="read_ref")
    texts = [ocr_text(n) for n in names]
    if not all(texts):
        raise OperationError(f"read_ref (document): [{IMAGE_NO_TEXT}] không đọc được chữ nào từ tệp đính kèm", kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def doubles(monkeypatch) -> dict:
    from services.runtime.operations import _ref_document

    monkeypatch.setattr(_ref_document, "read_document", _read_document)
    return {}
