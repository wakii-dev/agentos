"""Offline doubles for the INC-03.1 golden (spec ams-inc-03-1-aegis, wf 2.1.0): the OCR and
the grounded extractor have no stand-in in the fake engine. Used by test_s3_w2_golden."""
from __future__ import annotations

#: spec ams-inc-03-1-aegis (wf 2.0.0): the OCR (``read_ref`` document mode) and the grounded
#: extractor (op ``extract``) have no offline stand-in in the fake engine, so the test supplies
#: both, keyed by the golden's image FILE NAME (synthetic); an unlisted file is unreadable. A
#: file without ``order_code`` is an image that prints no order code (#2158: never an error).
INC031 = "wf_ams_inc_03_1"
INC031_IMAGES: dict[str, dict[str, str | None]] = {
    "ck-thanh-cong-0301.png": {"amount": "400.000 đ", "paid_at": "10:04 04/11/2026",
                               "transaction_ref": "TF-MOCK-0301-2"},
    "qr-thanh-toan-0304.png": {"amount": "198.000đ", "paid_at": "12:06 01/11/2026",
                               "transaction_ref": "QR-MOCK-0304-1"},
    "qr-lech-4999-0304.png": {"amount": "202.999 đ", "paid_at": "12:06 01/11/2026",
                              "transaction_ref": "QR-MOCK-0304-1"},
    "qr-lech-5001-0304.png": {"amount": "203.001 đ", "paid_at": "12:06 01/11/2026",
                              "transaction_ref": "QR-MOCK-0304-1"},
    "ck-don-0300.png": {"amount": "700.000 đ", "paid_at": "09:04 04/11/2026",
                        "transaction_ref": "TF-MOCK-0300-1"},
    "qr-don-0304.png": {"amount": "198.000 đ", "paid_at": "12:06 01/11/2026",
                        "transaction_ref": "QR-MOCK-0304-1"},
    "ck-sai-ma-0301.png": {"amount": "400.000 đ", "paid_at": "10:04 04/11/2026",
                           "transaction_ref": "TF-MOCK-9999-1"},
    "ck-don-0303.png": {"amount": "350.000 đ", "paid_at": "08:00 05/11/2026",
                        "transaction_ref": "TF-MOCK-0303-1"},
    "ck-hai-don.png": {"amount": "700.000 đ", "paid_at": "10:30 04/11/2026",
                       "transaction_ref": "TF-MOCK-9999-2"},   # #2252: a code on no order
    # #2252 (amount rule): the code TF-MOCK-0301-2 is the order's but 410.000 đ is 10.000 off
    # every amount of LC-MOCK-0301 (700.000 / 300.000 / 400.000) ⇒ amount_mismatch
    "ck-lech-tien-0301.png": {"amount": "410.000 đ", "paid_at": "10:04 04/11/2026",
                              "transaction_ref": "TF-MOCK-0301-2"},
    # #2252: a ticket with two orders — the first picture carries a transaction code of
    # LC-MOCK-0300 but is two days late (out of the 24 h window): matched by its CODE; the
    # second carries a code on no order: matched by amount + time to LC-MOCK-0304
    "ck-ma-gd-0300-tre.png": {"amount": "700.000 đ", "paid_at": "09:04 06/11/2026",
                              "transaction_ref": "TF-MOCK-0300-1"},
    "qr-khong-ma-rsa-0304.png": {"amount": "198.000 đ", "paid_at": "12:06 01/11/2026",
                                 "transaction_ref": "QR-MOCK-9999-1"},
    # #2158 (R-18): the order code the extractor reads on the image (synthetic 23-digit codes
    # of the non-existent shop 99001). #2252: a code that is not 23 digits is no code at all
    "ck-ma-don-dung-0331.png": {"order_code": "99001000000000000000331",
                                "amount": "400.000 đ", "paid_at": "10:04 04/11/2026",
                                "transaction_ref": "TF-MOCK-0301-2"},
    "ck-ma-don-khac-0301.png": {"order_code": "99001000000000000000999",
                                "amount": "400.000 đ", "paid_at": "10:04 04/11/2026",
                                "transaction_ref": "TF-MOCK-0301-2"},
    # #2252 (TADS-67150): the shop's own screen of the order — the web order code (8 digits)
    # and the order's total, no transaction code ⇒ usable, matched by amount
    "shop-ma-don-web-0301.png": {"order_code": "82492925", "amount": "700.000 đ",
                                 "paid_at": "10:05 04/11/2026"},
    # #2175 (TADS-67115): an order paid by a wallet — the picture shows the wallet's own
    # transaction code (getPaymentHistory eWalletsOnline[].transactionId); a picture whose
    # "code" is the wallet's NAME (transactionVendor) is a mismatch, never a match
    "momo-ma-giao-dich-0305.png": {"amount": "184.000 đ", "paid_at": "10:05 06/11/2026",
                                   "transaction_ref": "EW-MOCK-0305-1"},
    "momo-ten-vi-0305.png": {"amount": "184.000 đ", "paid_at": "10:05 06/11/2026",
                             "transaction_ref": "MoMo"},
    # #2217 → #2252 (TADS-67126 / TADS-67115): the picture's code is the wallet's own (the
    # payment gateway keeps none of it) and the OCR reads the wallet as «Ví MoMo» (the gateway
    # says «MoMo»): matched by AMOUNT alone (184.000 đ = total of LC-MOCK-0305); no wallet rule
    "momo-vi-khop-0305.png": {"wallet": "Ví MoMo", "amount": "184.000 đ",
                              "paid_at": "10:06 06/11/2026",
                              "transaction_ref": "MOMO-MOCK-0305-A"},
    "momo-lech-tien-0305.png": {"wallet": "MoMo", "amount": "190.000 đ",   # 6000 > 5000
                                "paid_at": "10:06 06/11/2026",
                                "transaction_ref": "MOMO-MOCK-0305-D"},
    # #2231 (TADS-67150): a bank transfer whose code lives only on getPaymentHistory
    # transfers[] — PC-MOCK-0306 answers isConfirm 0 (a number) and must still be read;
    # PC-MOCK-0307's history read fails (aegis 504) ⇒ the order is not looked up, never a
    # mismatch
    "ck-isconfirm-0-0306.png": {"amount": "337.000 đ", "paid_at": "09:03 07/11/2026",
                                "transaction_ref": "FT-MOCK-0306-1"},
    "ck-lich-su-loi-0307.png": {"amount": "410.000 đ", "paid_at": "11:03 07/11/2026",
                                "transaction_ref": "FT-MOCK-0307-1"},
}


def _inc031_ocr_text(name: str) -> str | None:
    f = INC031_IMAGES.get(name)
    if f is None:
        return None
    return (f"Giao dịch thành công\nSố tiền: {f['amount']}\nThời gian: {f['paid_at']}"
            + (f"\nMã giao dịch: {f['transaction_ref']}" if f.get("transaction_ref") else "")
            + (f"\nVí: {f['wallet']}" if f.get("wallet") else ""))


#: #2054 (4b): an image whose OCR SERVICE fails (vision tier model_failed) — synthetic name.
INC031_OCR_DOWN = "ocr-dich-vu-loi-0301.png"


def _inc031_read_document(data, params, ctx) -> dict:
    """Stands in for ``_ref_document.read_document`` (MinIO + vision tier) offline, raising
    the SAME coded refusals the real op raises (``IMAGE_NO_TEXT`` / ``OCR_SERVICE_FAILED``)."""
    import pandas as pd

    from services.runtime.operations._ref_document import IMAGE_NO_TEXT, OCR_SERVICE_FAILED
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d)
        for d in (data if isinstance(data, list) else [data])]
    assert len(refs) <= int(params.get("max_files") or 10)
    names = [str(r).rsplit("/", 1)[-1] for r in refs]
    if INC031_OCR_DOWN in names:
        raise OperationError(f"read_ref (document): [{OCR_SERVICE_FAILED}:model_failed] OCR "
                             "không chạy được (model_failed)", kind="read_ref")
    texts = [_inc031_ocr_text(n) for n in names]
    if not all(texts):
        raise OperationError(f"read_ref (document): [{IMAGE_NO_TEXT}] không đọc được chữ nào "
                             "từ tệp đính kèm", kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def _inc031_model(vars_: dict, step: dict, spec: dict) -> dict:
    """The grounded extractor of ``s02d_image_fields`` (one image per item): the allowlisted
    fields of that image (five — #2217 added ``wallet``, #2252 keeps it as shown data), nothing
    else; a field the image does not carry is None."""
    kinds = {op["kind"] for op in spec["operations"]}
    assert "extract" in kinds and str(step["id"]).startswith("s02d_image_fields"), (
        step["id"], sorted(kinds))
    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    names = [f["name"] for f in op["params"]["fields"]]
    got = INC031_IMAGES.get(str((vars_.get("img") or {}).get("file")), {})
    return {"extraction": {"data": {n: got.get(n) for n in names}}}


def intake_model(vars_: dict, step: dict, spec: dict) -> dict:
    """Offline stand-in of ``ams_use_case_detect`` (op ``extract``): the model reads no
    explicit use-case code, so the deterministic keyword table decides the route."""
    kinds = {op.get("kind") for op in spec.get("operations") or []}
    assert kinds == {"extract"}, (step["id"], kinds)
    return {"extraction": {"data": {"use_case": "", "target_user": ""}, "evidence": {},
                           "validation": {}}}


def doubles(monkeypatch, workflow: str) -> dict:
    """The offline doubles a workflow's golden needs (only INC-03.1 reads images)."""
    if workflow == "wf_ams_inc_15_1":  # #2275: the intake block's use-case detector
        return {"model": intake_model}
    if workflow != INC031:
        return {}
    from services.runtime.operations import _ref_document

    monkeypatch.setattr(_ref_document, "read_document", _inc031_read_document)
    return {"model": _inc031_model}
