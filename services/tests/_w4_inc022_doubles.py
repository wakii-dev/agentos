"""Offline doubles for the INC-02.2 golden (spec ams-inc-02-2-aegis R-14, AD-17): the App channel reads the
requester's pictures (OCR + a read on the image) and the fake engine has no stand-in for either, so the
test supplies both, keyed by the golden's picture FILE NAME (synthetic). Same mechanism as INC-03.1
(``_w2_inc031_doubles``): the OCR double returns the screen TEXT, the vision double answers what the
entry says and that raw answer goes through the REAL deterministic checks of the extract op
(``image_extraction``: field contract + ``validate_extraction_result`` with ``cross_text`` = the OCR text of
the same picture) — a value not printed in the OCR text is demoted to empty, never trusted.
Used by test_s3_w4_golden and test_ams_2389_inc022_monitor."""
from __future__ import annotations

import contextlib

import pytest

from services.tests._w2_inc031_doubles import image_extraction

INC022 = "wf_ams_inc_02_2"
INC021 = "wf_ams_inc_02_1"
#: an image whose OCR SERVICE fails (vision tier down) — synthetic name
OCR_DOWN = "app-ocr-dich-vu-loi.png"
#: picture → {"ocr": the screen text the OCR returns (None = no text: a blurred picture), and the
#: fields the vision read answers}. Values are printed verbatim in the OCR text where they must survive.
IMAGES: dict[str, dict] = {
    # the App detail screen of SKU 99022001 shows RAM 6 GB (PIM: 8 GB) ⇒ image_mismatch
    "app-mau-a-sai-ram.png": {
        "ocr": ("12:30 Chi tiết sản phẩm Điện thoại mẫu A 256GB Thông số kỹ thuật RAM 6 GB Dung lượng lưu trữ "
                "256 GB Dung lượng pin 4000 mAh Mua ngay"),
        "screen_type": "app_product_detail", "product_name": "Điện thoại mẫu A 256GB",
        "spec_1_label": "RAM", "spec_1_value": "6 GB",
        "spec_2_label": "Dung lượng lưu trữ", "spec_2_value": "256 GB",
        "spec_3_label": "Dung lượng pin", "spec_3_value": "4000 mAh"},
    # the same screen, every value as on the PIM portal ⇒ spec_match on the App channel
    "app-mau-a-dung.png": {
        "ocr": ("Chi tiết sản phẩm Điện thoại mẫu A 256GB Thông số kỹ thuật RAM 8 GB Dung lượng pin 4000 mAh "
                "Mua ngay"),
        "screen_type": "app_product_detail", "product_name": "Điện thoại mẫu A 256GB",
        "spec_1_label": "RAM", "spec_1_value": "8 GB",
        "spec_2_label": "Dung lượng pin", "spec_2_value": "4000 mAh"},
    # a picture of something else (a chat screenshot) ⇒ no App detail screen ⇒ need_media
    "anh-chat-khac.png": {"ocr": "Tin nhắn Khách hỏi giá máy (mẫu)", "screen_type": "other"},
    # a blurred picture: the OCR reads no text ⇒ need_media (ảnh mờ)
    "app-mo-khong-doc-duoc.png": {"ocr": None},
    # mixed App screen (1.2.9): RAM 6 GB (image_mismatch), ROM 256 GB (ok), Pin value blurred/missing (unchecked)
    "app-mau-a-lech-va-mo.png": {
        "ocr": "Chi tiết sản phẩm Điện thoại mẫu A 256GB Thông số kỹ thuật RAM 6 GB Dung lượng lưu trữ 256 GB Dung lượng pin",
        "screen_type": "app_product_detail", "product_name": "Điện thoại mẫu A 256GB",
        "spec_1_label": "RAM", "spec_1_value": "6 GB",
        "spec_2_label": "Dung lượng lưu trữ", "spec_2_value": "256 GB",
        "spec_3_label": "Dung lượng pin", "spec_3_value": "4000 mAh"},
    # partial-blur App screen (1.2.9): RAM 8 GB (ok), ROM 256 GB (ok), Pin value blurred/missing (unchecked) ⇒ spec_unchecked
    "app-mau-a-khop-va-mo.png": {
        "ocr": "Chi tiết sản phẩm Điện thoại mẫu A 256GB Thông số kỹ thuật RAM 8 GB Dung lượng lưu trữ 256 GB Dung lượng pin",
        "screen_type": "app_product_detail", "product_name": "Điện thoại mẫu A 256GB",
        "spec_1_label": "RAM", "spec_1_value": "8 GB",
        "spec_2_label": "Dung lượng lưu trữ", "spec_2_value": "256 GB",
        "spec_3_label": "Dung lượng pin", "spec_3_value": "4000 mAh"},
}


def _ocr_text(name: str) -> str | None:
    return (IMAGES.get(name) or {}).get("ocr")


def _read_document(data, params, ctx) -> dict:
    """Stands in for ``_ref_document.read_document`` (MinIO + vision tier) offline, raising the SAME coded
    refusals the real op raises (``IMAGE_NO_TEXT`` / ``OCR_SERVICE_FAILED``)."""
    import pandas as pd

    from services.runtime.operations._ref_document import IMAGE_NO_TEXT, OCR_SERVICE_FAILED
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d) for d in (data if isinstance(data, list) else [data])]
    assert len(refs) <= int(params.get("max_files") or 10)
    names = [str(r).rsplit("/", 1)[-1] for r in refs]
    if OCR_DOWN in names:
        raise OperationError(f"read_ref (document): [{OCR_SERVICE_FAILED}:model_failed] OCR không chạy được "
                             "(model_failed)", kind="read_ref")
    texts = [_ocr_text(n) for n in names]
    if not all(texts):
        raise OperationError(f"read_ref (document): [{IMAGE_NO_TEXT}] không đọc được chữ nào từ tệp đính kèm",
                             kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def _model(vars_: dict, step: dict, spec: dict) -> dict:
    """The read on the image of ``s01h_image_fields`` (skill document_image_extract): the step's OWN wiring
    names the picture and ``cross_text`` must be the OCR text of that same picture."""
    from services.runtime.executor import _resolve_value

    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    assert str(step["id"]).startswith("s01h_image_fields"), step["id"]
    wired = _resolve_value(step["inputs"], vars_, fail_loud=True)
    name = str(wired["image"]["ref"]).rsplit("/", 1)[-1]
    assert " ".join(str(wired["cross_text"]).split()) == " ".join((_ocr_text(name) or "").split()), name
    return {"extraction": image_extraction(IMAGES, name, op["params"]["fields"], wired["cross_text"])}


#: INC-02.1 (#3204): the requester's CLAIM text and the checkout screenshots. ``CLAIMS``: a marker found in
#: the claim text the workflow hands to the extractor (s00h) → the fields the model answers (``claim_N_*``);
#: a text with no marker has no claim (the default). ``IMAGES_021`` is keyed by picture file name like
#: ``IMAGES``: ``ocr`` = the screen text, the rest = the vision read of s00m (cod_value / need_value
#: strings as printed, ``dep_label_seen`` yes|no, ``screen_type`` checkout|other).
CLAIMS: dict[str, dict] = {
    "Thanh toán khi nhận hàng 5.680.000đ": {
        "claim_1_label": "Thanh toán khi nhận hàng",
        "claim_1_shown": "5.680.000đ",
        "claim_1_symptom": "shows",
        "claim_1_ctx": "observed",
        "claim_1_where": "screen",
        "claim_1_quote": "Thanh toán khi nhận hàng 5.680.000đ"
    },
    "nhãn Số tiền cần đặt cọc": {
        "claim_1_label": "Số tiền cần đặt cọc",
        "claim_1_shown": "",
        "claim_1_symptom": "shows",
        "claim_1_ctx": "observed",
        "claim_1_where": "screen",
        "claim_1_quote": "nhãn Số tiền cần đặt cọc"
    }
}
IMAGES_021: dict[str, dict] = {
    "checkout-cod-5680.png": {
        "ocr": "Thanh toán Thanh toán khi nhận hàng 5.680.000đ Cần thanh toán 5.680.000đ",
        "screen_type": "checkout",
        "cod_value": "5.680.000đ",
        "need_value": "5.680.000đ",
        "dep_label_seen": "no"
    },
    "checkout-cod-777.png": {
        "ocr": "Thanh toán Thanh toán khi nhận hàng 777.000đ Cần thanh toán 5.680.000đ",
        "screen_type": "checkout",
        "cod_value": "777.000đ",
        "need_value": "5.680.000đ",
        "dep_label_seen": "no"
    },
    "checkout-dep-label.png": {
        "ocr": "Thanh toán Số tiền cần đặt cọc 0đ Cần thanh toán 5.680.000đ",
        "screen_type": "checkout",
        "cod_value": "",
        "need_value": "5.680.000đ",
        "dep_label_seen": "yes"
    },
    "checkout-ok.png": {
        "ocr": "Thanh toán Cần thanh toán 5.680.000đ",
        "screen_type": "checkout",
        "cod_value": "",
        "need_value": "5.680.000đ",
        "dep_label_seen": "no"
    },
    "chat-khac.png": {
        "ocr": "Tin nhắn khách hỏi giá (mẫu)",
        "screen_type": "other"
    }
}


def _norm(text) -> str:
    return " ".join(str(text or "").split())


def _claim_model(vars_: dict, step: dict, spec: dict) -> dict:
    """The model read of ``s00h_claim_extract`` (skill document_field_extract): only the MODEL is doubled;
    what it answers (value + a verbatim quote) goes through the platform's own check
    (``validate_extraction_result``) with the step's own fields."""
    from services.api.config import settings
    from services.runtime.ai.eval.extraction_validation import validate_extraction_result
    from services.runtime.ai.extraction_contract import ENUM_TYPE, validate_field_config
    from services.runtime.executor import _resolve_value

    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    fields = validate_field_config(op["params"]["fields"], limits=settings)
    doc = str(_resolve_value(step["inputs"], vars_, fail_loud=True)["document"])
    got: dict = {}
    for marker, answer in CLAIMS.items():
        if marker in doc:
            got = answer
            break
    data = {f["name"]: (got.get(f["name"]) or None) for f in fields}
    evidence = {f["name"]: {"source_span": None if f["type"] == ENUM_TYPE or data[f["name"]] is None
                            else {"quote": data[f["name"]]}} for f in fields}
    return {"extraction": validate_extraction_result(doc, {"data": data, "evidence": evidence}, fields)}


def _checkout_model(vars_: dict, step: dict, spec: dict) -> dict:
    """The vision read of ``s00m_image_fields``: the picture is named by the item's own ``file``, the
    ``cross_text`` must be the OCR text of that same picture, the answer goes through the REAL checks."""
    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    img = vars_["img"]
    name = str(img["file"])
    assert _norm((IMAGES_021.get(name) or {}).get("ocr")) == _norm(img["text"]), name
    return {"extraction": image_extraction(IMAGES_021, name, op["params"]["fields"], img["text"])}


def _model_021(vars_: dict, step: dict, spec: dict) -> dict:
    sid = str(step["id"])
    if sid.startswith("s00h_claim_extract"):
        return _claim_model(vars_, step, spec)
    assert sid.startswith("s00m_image_fields"), sid
    return _checkout_model(vars_, step, spec)


def _read_document_021(data, params, ctx) -> dict:
    """``read_document`` offline for the checkout pictures of INC-02.1 (same coded refusals as the real op)."""
    import pandas as pd

    from services.runtime.operations._ref_document import IMAGE_NO_TEXT
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d) for d in (data if isinstance(data, list) else [data])]
    texts = [(IMAGES_021.get(str(r).rsplit("/", 1)[-1]) or {}).get("ocr") for r in refs]
    if not all(texts):
        raise OperationError(f"read_ref (document): [{IMAGE_NO_TEXT}] không đọc được chữ nào từ tệp đính kèm",
                             kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def doubles(monkeypatch, workflow: str) -> dict:
    """The offline doubles a W4 golden needs (INC-02.2 reads pictures; INC-02.1 reads the claim + pictures)."""
    from services.runtime.operations import _ref_document

    if workflow == INC021:
        monkeypatch.setattr(_ref_document, "read_document", _read_document_021)
        return {"model": _model_021}
    if workflow != INC022:
        return {}
    monkeypatch.setattr(_ref_document, "read_document", _read_document)
    return {"model": _model}


@contextlib.contextmanager
def inc021_doubles():
    """The INC-02.1 doubles for a test that has no ``monitor``/``monkeypatch`` fixture to hand: the OCR patch
    lasts only for the ``with`` block."""
    with pytest.MonkeyPatch.context() as mp:
        yield doubles(mp, INC021)
