"""Offline doubles for the INC-03.1 golden (spec ams-inc-03-1-aegis, wf 2.1.0): the OCR and
the grounded extractor have no stand-in in the fake engine. Used by test_s3_w2_golden."""
from __future__ import annotations

#: spec ams-inc-03-1-aegis (wf 2.0.0): the OCR (``read_ref`` document mode) and the grounded
#: extractor (op ``extract``) have no offline stand-in in the fake engine, so the test supplies
#: both, keyed by the golden's image FILE NAME (synthetic); an unlisted file is unreadable (no
#: text: an image too blurred to read). A file without ``order_code`` is an image that prints
#: no order code (#2158: never an error). #2266 (R-24 / R-26): every image names its
#: ``image_kind`` — ``transfer`` (the customer's transfer / QR / wallet screen), ``order_detail``
#: (the RSA Ecom «Chi tiết đơn hàng» screen: ``order_suffix`` = the order number top-left = the
#: last 7 digits of the 23-digit code, ``amount`` = «Tổng cộng») or ``other``. The 23-digit
#: codes are the mock's aliases of the LC-MOCK orders (tools/mcp_mock/fixtures/
#: lc-rsa-order-read.json): …0330 = LC-MOCK-0300 · …0331 = 0301 · …0334 = 0304 · …0335 = 0305 ·
#: …0336 = 0306.
INC031 = "wf_ams_inc_03_1"
C0300, C0301, C0304 = ("99001000000000000000330", "99001000000000000000331",
                       "99001000000000000000334")
C0305, C0306 = "99001000000000000000335", "99001000000000000000336"
INC031_IMAGES: dict[str, dict[str, str | None]] = {
    "ck-thanh-cong-0301.png": {"image_kind": "transfer", "amount": "400.000 đ",
                               "paid_at": "10:04 04/11/2026",
                               "transaction_ref": "TF-MOCK-0301-2"},
    "qr-thanh-toan-0304.png": {"image_kind": "transfer", "amount": "198.000đ",
                               "paid_at": "12:06 01/11/2026",
                               "transaction_ref": "QR-MOCK-0304-1"},
    "ck-don-0300.png": {"image_kind": "transfer", "amount": "700.000 đ",
                        "paid_at": "09:04 04/11/2026", "transaction_ref": "TF-MOCK-0300-1"},
    "ck-don-0303.png": {"image_kind": "transfer", "amount": "350.000 đ",
                        "paid_at": "08:00 05/11/2026", "transaction_ref": "TF-MOCK-0303-1"},
    # #2266: transfers that print the order's own 23-digit code (R-25: no confirmation needed)
    "ck-ma-don-0330.png": {"image_kind": "transfer", "order_code": C0300,
                           "amount": "700.000 đ", "paid_at": "09:04 04/11/2026",
                           "transaction_ref": "TF-MOCK-0300-1"},
    "qr-ma-don-0334.png": {"image_kind": "transfer", "order_code": C0304,
                           "amount": "198.000đ", "paid_at": "12:06 01/11/2026",
                           "transaction_ref": "QR-MOCK-0304-1"},
    # R-7 kept: 4.999 đ off the order (and off its detail image) still matches; 5.001 does not
    "qr-lech-4999-0334.png": {"image_kind": "transfer", "order_code": C0304,
                              "amount": "202.999 đ", "paid_at": "12:06 01/11/2026",
                              "transaction_ref": "QR-MOCK-0304-1"},
    "qr-lech-5001-0334.png": {"image_kind": "transfer", "order_code": C0304,
                              "amount": "203.001 đ", "paid_at": "12:06 01/11/2026",
                              "transaction_ref": "QR-MOCK-0304-1"},
    # #2252 (amount rule): a transaction code on no order of RSA, 700.000 đ = the order's total
    "ck-sai-ma-0330.png": {"image_kind": "transfer", "order_code": C0300,
                           "amount": "700.000 đ", "paid_at": "09:04 04/11/2026",
                           "transaction_ref": "TF-MOCK-9999-1"},
    # #2252: the code TF-MOCK-0301-2 is the order's but 410.000 đ is 10.000 off every amount of
    # LC-MOCK-0301 (700.000 / 300.000 / 400.000) ⇒ amount_mismatch (its detail image agrees)
    "ck-lech-tien-0331.png": {"image_kind": "transfer", "order_code": C0301,
                              "amount": "410.000 đ", "paid_at": "10:04 04/11/2026",
                              "transaction_ref": "TF-MOCK-0301-2"},
    # #2158 (R-18) + #2266 (R-27): LC-MOCK-0301 paid by two transfers (300.000 + 400.000), each
    # picture printing the order's code; together they equal the detail image's «Tổng cộng»
    "ck-ma-don-0331-lan-1.png": {"image_kind": "transfer", "order_code": C0301,
                                 "amount": "300.000 đ", "paid_at": "10:03 04/11/2026",
                                 "transaction_ref": "TF-MOCK-0301-1"},
    "ck-ma-don-dung-0331.png": {"image_kind": "transfer", "order_code": C0301,
                                "amount": "400.000 đ", "paid_at": "10:04 04/11/2026",
                                "transaction_ref": "TF-MOCK-0301-2"},
    "ck-ma-don-khac-0301.png": {"image_kind": "transfer",
                                "order_code": "99001000000000000000999",
                                "amount": "400.000 đ", "paid_at": "10:04 04/11/2026",
                                "transaction_ref": "TF-MOCK-0301-2"},
    # #2175 (TADS-67115): an order paid by a wallet — the picture shows the wallet's own
    # transaction code (getPaymentHistory eWalletsOnline[].transactionId); a picture whose
    # "code" is the wallet's NAME (transactionVendor) is never a matched code
    "momo-ma-giao-dich-0305.png": {"image_kind": "transfer", "order_code": C0305,
                                   "amount": "184.000 đ", "paid_at": "10:05 06/11/2026",
                                   "transaction_ref": "EW-MOCK-0305-1"},
    "momo-ten-vi-0305.png": {"image_kind": "transfer", "order_code": C0305,
                             "amount": "184.000 đ", "paid_at": "10:05 06/11/2026",
                             "transaction_ref": "MoMo"},
    # #2217 → #2252 (TADS-67126 / TADS-67115): the picture's code is the wallet's own (the
    # payment gateway keeps none of it) and the OCR reads the wallet as «Ví MoMo» (the gateway
    # says «MoMo»): matched by AMOUNT alone (184.000 đ = total of LC-MOCK-0305); no wallet rule
    "momo-vi-khop-0305.png": {"image_kind": "transfer", "order_code": C0305, "wallet": "Ví MoMo",
                              "amount": "184.000 đ", "paid_at": "10:06 06/11/2026",
                              "transaction_ref": "MOMO-MOCK-0305-A"},
    # #2266 (R-27): 190.000 đ is 6.000 off the detail image (184.000 đ) and off RSA
    "momo-lech-tien-0305.png": {"image_kind": "transfer", "order_code": C0305, "wallet": "MoMo",
                                "amount": "190.000 đ", "paid_at": "10:06 06/11/2026",
                                "transaction_ref": "MOMO-MOCK-0305-D"},
    # #2231 (TADS-67150): a bank transfer whose code lives only on getPaymentHistory
    # transfers[] — PC-MOCK-0306 answers isConfirm 0 (a number) and must still be read; the
    # order (537.000 đ) is paid by that transfer (337.000 đ) + a QR (200.000 đ). PC-MOCK-0307's
    # history read fails (aegis 504) ⇒ the order is not looked up, never a mismatch
    "ck-isconfirm-0-0306.png": {"image_kind": "transfer", "order_code": C0306,
                                "amount": "337.000 đ", "paid_at": "09:03 07/11/2026",
                                "transaction_ref": "FT-MOCK-0306-1"},
    "qr-isconfirm-0306.png": {"image_kind": "transfer", "order_code": C0306,
                              "amount": "200.000 đ", "paid_at": "09:04 07/11/2026",
                              "transaction_ref": "QR-MOCK-0306-1"},
    "ck-lich-su-loi-0307.png": {"image_kind": "transfer", "amount": "410.000 đ",
                                "paid_at": "11:03 07/11/2026",
                                "transaction_ref": "FT-MOCK-0307-1"},
    # #2266 (R-26): the RSA Ecom «Chi tiết đơn hàng» screens — the order number top-left (the
    # last 7 digits of the order code) and «Tổng cộng»
    "chi-tiet-don-0330.png": {"image_kind": "order_detail", "order_suffix": "0000330",
                              "amount": "700.000 đ"},
    "chi-tiet-don-0331.png": {"image_kind": "order_detail", "order_suffix": "0000331",
                              "amount": "700.000 đ"},
    "chi-tiet-lech-tien-0331.png": {"image_kind": "order_detail", "order_suffix": "0000331",
                                    "amount": "410.000 đ"},
    "chi-tiet-don-0334.png": {"image_kind": "order_detail", "order_suffix": "0000334",
                              "amount": "198.000 đ"},
    "chi-tiet-don-0335.png": {"image_kind": "order_detail", "order_suffix": "0000335",
                              "amount": "184.000 đ"},
    "chi-tiet-don-0336.png": {"image_kind": "order_detail", "order_suffix": "0000336",
                              "amount": "537.000 đ"},
    "chi-tiet-lech-5000-0330.png": {"image_kind": "order_detail", "order_suffix": "000 0330",
                                    "amount": "705.000 đ"},   # 5.000 đ off: still ok
    "chi-tiet-sai-so-0330.png": {"image_kind": "order_detail", "order_suffix": "0000999",
                                 "amount": "700.000 đ"},      # 7 digits of no ticket order
    "chi-tiet-6-so-0330.png": {"image_kind": "order_detail", "order_suffix": "000330",
                               "amount": "700.000 đ"},        # 6 digits: not clear enough
    "anh-khac-0330.png": {"image_kind": "other"},              # neither kind: never counted
}


def _inc031_ocr_text(name: str) -> str | None:
    return ocr_text(INC031_IMAGES, name)


def ocr_text(images: dict[str, dict[str, str | None]], name: str) -> str | None:
    """The text the vision tier reads on one listed image (shared by the INC-03.x doubles)."""
    f = images.get(name)
    if f is None:
        return None
    if f.get("image_kind") == "order_detail":
        return (f"Chi tiết đơn hàng\n{f.get('order_suffix') or ''}\n"
                f"Tổng cộng: {f.get('amount') or ''}")
    if f.get("image_kind") != "transfer":
        return "Ảnh chụp màn hình khác (mẫu)"
    return (f"Giao dịch thành công\nSố tiền: {f['amount']}\nThời gian: {f['paid_at']}"
            + (f"\nMã đơn hàng: {f['order_code']}" if f.get("order_code") else "")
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
    fields of that image (seven since #2266: + ``image_kind`` / ``order_suffix``; #2217 added
    ``wallet``, #2252 keeps it as shown data), nothing else; a field the image does not carry
    is None."""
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
