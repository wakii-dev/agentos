"""Offline doubles for the INC-11.1 golden (#2700 / #2842, wf 2.4.0): the OCR (``read_ref`` document mode) and the
vision read (op ``extract``) have no offline stand-in in the fake engine. The pictures are synthetic file
names; the OCR text of each is a PII-scrubbed real screen (fixtures/ams_2700/ocr_scrubbed.json) or a
synthetic one, and the vision answer is that entry's ``error_code`` / ``error_message`` / ``order_code``.
Used by test_s3_w2_golden / test_s3_w2_inc11 through ``_w2_inc032_doubles.doubles``."""
from __future__ import annotations

import json
from pathlib import Path

from services.tests._w2_inc031_doubles import image_extraction

INC11 = "wf_ams_inc_11_1"
_SCRUBBED = json.loads((Path(__file__).parent / "fixtures" / "ams_2700" / "ocr_scrubbed.json").read_text("utf-8"))
#: the golden ticket's order code (trigger input order_code)
SO = "VAC-MOCK-1101"

INC11_IMAGES: dict[str, dict] = {
    # an RSA order list that names no error and not the ticket's order ⇒ clear (blocked)
    "danh-sach-don-khong-loi.png": {"text": _SCRUBBED["m1_clear_list"]},
    "danh-sach-don-khac.png": {"text": _SCRUBBED["m4_list_screen"]},
    # a popup with the Pay_Core code ⇒ err (passes)
    "popup-loi-pay-core.png": {"text": _SCRUBBED["m2_popup_error"]},
    # the model refuses to read ⇒ unsure ⇒ clear (asks again, no RSA; #2927: an unsure image never passes)
    "ai-tu-choi.png": {"text": _SCRUBBED["m3_refusal"]},
    # the default picture of the golden cases that test what comes AFTER the gate: an error popup (an error image is required to reach
    # RSA — an unreadable picture would stop at the gate since #2927)
    "loi-hoan-tat.png": {"text": _SCRUBBED["m2_popup_error"]},
    "ANH-LOI.JPG": {"text": _SCRUBBED["m2_popup_error"]},
    # the screen prints the ticket's order code and no error ⇒ so_noerr (blocked: an error image is required, #2842)
    "man-hinh-co-ma-don.png": {"text": "Danh sách đơn hàng\n| Mã phiếu | Mã đơn |\n| 1234567 | VAC-MOCK-1101 |\n"
                                       "Tổng 1 đơn < 1 > 10 / trang\nKhách hàng Khach Mau (đã ẩn)\n"
                                       "Trạng thái Hoàn tất Đã thu 500.000đ"},
    # the vision read finds an error message the lexicon does not know, and the OCR text of the same picture
    # carries it (cross-checked) ⇒ err (passes); the vision can only ADD an error, never clear a picture
    "vision-thay-loi.png": {"text": _SCRUBBED["m1_clear_list"] + "\nGiao dịch bị hủy bởi ngân hàng",
                            "error_message": "Giao dịch bị hủy bởi ngân hàng"},
}


def _seen(text: str) -> str:
    """The OCR text as s02c hands it to the vision read: comment markers dropped, whitespace joined."""
    return " ".join(str(text).replace("<!-- attachment: 1 -->", "").replace("<!-- page: 1 -->", "").split())


def _name(ref) -> str:
    return str(ref).rsplit("/", 1)[-1]


def read_document(data, params, ctx) -> dict:
    """Stands in for ``_ref_document.read_document`` offline (raises the coded refusal for an unlisted file)."""
    import pandas as pd

    from services.runtime.operations._ref_document import IMAGE_NO_TEXT
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d) for d in (data if isinstance(data, list) else [data])]
    assert len(refs) <= int(params.get("max_files") or 10)
    texts = [(INC11_IMAGES.get(_name(r)) or {}).get("text") for r in refs]
    if not all(texts):
        raise OperationError(f"read_ref (document): [{IMAGE_NO_TEXT}] không đọc được chữ nào từ tệp đính kèm",
                             kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def model(vars_: dict, step: dict, spec: dict) -> dict:
    """The vision read of ``s02d_image_fields`` (one picture per item), through the real extraction checks."""
    from services.runtime.executor import _resolve_value

    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    assert str(step["id"]).startswith("s02d_image_fields"), step["id"]
    wired = _resolve_value(step["inputs"], vars_, fail_loud=True)
    name = _name(wired["image"]["ref"])
    assert " ".join(str(wired["cross_text"]).split()) == _seen((INC11_IMAGES.get(name) or {}).get("text") or ""), (
        name, wired["cross_text"])
    images = {name: {"screen": "other", **{k: v for k, v in (INC11_IMAGES.get(name) or {}).items() if k != "text"}}}
    return {"extraction": image_extraction(images, name, op["params"]["fields"], wired["cross_text"])}


def doubles(monkeypatch) -> dict:
    from services.runtime.operations import _ref_document

    monkeypatch.setattr(_ref_document, "read_document", read_document)
    return {"model": model}
