"""Offline doubles for the INC-03.2 golden (spec ams-inc-03-2-aegis, wf 2.0.0): the same two
stand-ins as INC-03.1 (``_w2_inc031_doubles``) — the OCR (``read_ref`` document mode) and the
image read (op ``extract``) have no offline stand-in in the fake engine — with the INC-03.2
images (synthetic file names, keyed by the golden's attachment file name). Used by
test_s3_w2_golden."""
from __future__ import annotations

from services.tests._w2_inc031_doubles import INC031, image_model, ocr_text
from services.tests._w2_inc031_doubles import doubles as _doubles031

__all__ = ["INC031", "INC032", "doubles"]  # INC031 re-exported: test_s3_w2_golden's one import

INC032 = "wf_ams_inc_03_2"
#: #2266: the 23-digit aliases of the INC-03.2 mock orders (tools/mcp_mock/fixtures/
#: lc-rsa-order-read.json): …0351…0358 = LC-MOCK-0321…0328, same order / payment / serials
C0321, C0322, C0323, C0324 = ("99001000000000000000351", "99001000000000000000352",
                              "99001000000000000000353", "99001000000000000000354")
C0325, C0326, C0327, C0328 = ("99001000000000000000355", "99001000000000000000356",
                              "99001000000000000000357", "99001000000000000000358")
#: file name → what the vision read answers on that picture (the orders of
#: tools/mcp_mock/fixtures/lc-rsa-order-read.json LC-MOCK-0321…0329); an unlisted file is
#: unreadable. #2266 (R-24 / R-26): a transfer prints the order's 23-digit code (R-25), a detail
#: image (RSA Ecom «Chi tiết đơn hàng») the last 7 digits of it (``order_number``) and «Tổng
#: cộng» (``amount``). ``screen`` picks the OCR text layout and the kind the vision read
#: answers; ``ocr`` overrides what the OCR text shows (``_w2_inc031_doubles``, #2305).
INC032_IMAGES: dict[str, dict] = {
    "ck-voucher-used-0321.png": {"screen": "transfer", "order_code": C0321,
                                 "amount": "500.000 đ", "paid_at": "10:03 05/11/2026",
                                 "transaction_ref": "TF-MOCK-0321-1"},
    "ck-voucher-unused-0322.png": {"screen": "transfer", "order_code": C0322,
                                   "amount": "450.000 đ", "paid_at": "11:03 05/11/2026",
                                   "transaction_ref": "TF-MOCK-0322-1"},
    "qr-chua-ghi-nhan-0323.png": {"screen": "transfer", "order_code": C0323,
                                  "amount": "300.000 đ", "paid_at": "12:02 05/11/2026",
                                  "transaction_ref": "QR-MOCK-0323-1"},
    # #2252 (amount rule): TF-MOCK-9999-1 is on no order, 500.000 đ = the total of 0321
    "ck-sai-ma-0321.png": {"screen": "transfer", "order_code": C0321,
                           "amount": "500.000 đ", "paid_at": "10:03 05/11/2026",
                           "transaction_ref": "TF-MOCK-9999-1"},
    # #2252 (amount rule): the order's own code TF-MOCK-0321-1 but 10.000 đ off every amount
    # of LC-MOCK-0321 ⇒ amount_mismatch (a matching code no longer saves a wrong amount); its
    # detail image agrees with it (chi-tiet-lech-tien-0351.png)
    "ck-lech-tien-0321.png": {"screen": "transfer", "order_code": C0321,
                              "amount": "510.000 đ", "paid_at": "10:03 05/11/2026",
                              "transaction_ref": "TF-MOCK-0321-1"},
    "ck-khong-voucher-0324.png": {"screen": "transfer", "order_code": C0324,
                                  "amount": "400.000 đ", "paid_at": "13:03 05/11/2026",
                                  "transaction_ref": "TF-MOCK-0324-1"},
    "ck-thieu-serial-0325.png": {"screen": "transfer", "order_code": C0325,
                                 "amount": "350.000 đ", "paid_at": "14:03 05/11/2026",
                                 "transaction_ref": "TF-MOCK-0325-1"},
    "ck-voucher-404-0326.png": {"screen": "transfer", "order_code": C0326,
                                "amount": "600.000 đ", "paid_at": "15:03 05/11/2026",
                                "transaction_ref": "TF-MOCK-0326-1"},
    # #2158 (ams-inc-03-2-aegis R-13): a 23-digit order code on the image that is no order
    # of the ticket (synthetic shop 99001)
    "ck-ma-don-khac-0321.png": {"screen": "transfer",
                                "order_code": "99001000000000000000999",
                                "amount": "500.000 đ", "paid_at": "10:03 05/11/2026",
                                "transaction_ref": "TF-MOCK-0321-1"},
    # #2175 (TADS-67115, LC-MOCK-0327): paid by a wallet — the picture shows the wallet's
    # reference code (getPaymentHistory eWallets[].referenceId); the wallet's NAME is no code
    "momo-ma-tham-chieu-0327.png": {"screen": "transfer", "order_code": C0327,
                                    "amount": "250.000 đ", "paid_at": "11:03 06/11/2026",
                                    "transaction_ref": "EWREF-MOCK-0327-1"},
    "momo-ten-vi-0327.png": {"screen": "transfer", "order_code": C0327,
                             "amount": "250.000 đ", "paid_at": "11:03 06/11/2026",
                             "transaction_ref": "MoMo"},
    # #2217 → #2252: the OCR reads the wallet as «Ví MoMo» (the gateway says «MoMo») and the
    # code is the wallet's own: matched by AMOUNT alone (250.000 đ = total of LC-MOCK-0327)
    "momo-vi-khop-0327.png": {"screen": "transfer", "order_code": C0327,
                              "wallet": "Ví MoMo", "amount": "250.000 đ",
                              "paid_at": "11:05 06/11/2026",
                              "transaction_ref": "MOMO-MOCK-0327-A"},
    "momo-lech-tien-0327.png": {"screen": "transfer", "order_code": C0327,   # 10000 off
                                "wallet": "MoMo", "amount": "260.000 đ",
                                "paid_at": "11:05 06/11/2026",
                                "transaction_ref": "MOMO-MOCK-0327-D"},
    # #2231 (TADS-67150): the bank code is only on getPaymentHistory transfers[] —
    # PC-MOCK-0328 answers isConfirm 0 (a number, read as is); PC-MOCK-0329's history read
    # fails (aegis 504) ⇒ the order is not looked up (no voucher read), never a mismatch
    "ck-voucher-isconfirm-0-0328.png": {"screen": "transfer", "order_code": C0328,
                                        "amount": "480.000 đ", "paid_at": "10:03 07/11/2026",
                                        "transaction_ref": "DBF-MOCK-0328-1"},
    "ck-voucher-lich-su-loi-0329.png": {"screen": "transfer", "amount": "420.000 đ",
                                        "paid_at": "12:03 07/11/2026",
                                        "transaction_ref": "FT-MOCK-0329-1"},
    # #2266 (R-26): the detail images (order number = the last 7 digits, «Tổng cộng»)
    "chi-tiet-don-0351.png": {"screen": "detail", "order_number": "0000351",
                              "amount": "500.000 đ"},
    "chi-tiet-lech-tien-0351.png": {"screen": "detail", "order_number": "0000351",
                                    "amount": "510.000 đ"},
    "chi-tiet-don-0352.png": {"screen": "detail", "order_number": "0000352",
                              "amount": "450.000 đ"},
    "chi-tiet-don-0353.png": {"screen": "detail", "order_number": "0000353",
                              "amount": "300.000 đ"},
    "chi-tiet-don-0354.png": {"screen": "detail", "order_number": "0000354",
                              "amount": "400.000 đ"},
    "chi-tiet-don-0355.png": {"screen": "detail", "order_number": "0000355",
                              "amount": "350.000 đ"},
    "chi-tiet-don-0356.png": {"screen": "detail", "order_number": "0000356",
                              "amount": "600.000 đ"},
    "chi-tiet-don-0357.png": {"screen": "detail", "order_number": "0000357",
                              "amount": "250.000 đ"},
    "chi-tiet-don-0358.png": {"screen": "detail", "order_number": "0000358",
                              "amount": "480.000 đ"},
    # #2305 (TADS-67274 shape): the image read says 0000351, the OCR text «000035đ» ⇒ the two
    # reads disagree ⇒ the Monitor looks at the picture, no voucher is read
    "chi-tiet-doc-nham-0351.png": {"screen": "detail", "order_number": "0000351",
                                   "amount": "500.000 đ", "ocr": {"order_number": "000035đ"},
                                   # ocr-core-quality R-5 (b): the tile re-read loses the digit
                                   "tiles": {"order_number": "000035"}},
    # #2360 (document-image-read R-10): 0000351 ends the ticket code ⇒ the picture above is
    # confirmed by the system; this misread (0000315) ends no ticket code ⇒ still the Monitor
    "chi-tiet-doc-nham-khac-0351.png": {"screen": "detail", "order_number": "0000315",
                                        "amount": "500.000 đ",
                                        "ocr": {"order_number": "000035đ"},
                                        # R-5 (a): the picture prints the order's 0000351
                                        "tiles": {"order_number": "0000351"}},
    # #2420: the large photos aegis answers shrunk to JPEG (same screens as the 0321 / 0351 pair)
    "ck-voucher-used-lon-0321.jpg": {"screen": "transfer", "order_code": C0321,
                                     "amount": "500.000 đ", "paid_at": "10:03 05/11/2026",
                                     "transaction_ref": "TF-MOCK-0321-1", "size": (1600, 764)},
    "chi-tiet-don-lon-0351.jpg": {"screen": "detail", "order_number": "0000351",
                                  "amount": "500.000 đ", "size": (1600, 900)},
}


def _ocr_text(name: str) -> str | None:
    return ocr_text(INC032_IMAGES, name)


def _read_document(data, params, ctx) -> dict:
    """Stands in for ``_ref_document.read_document`` (MinIO + vision tier) offline, raising
    the SAME coded refusal the real op raises for an image with no text."""
    import pandas as pd

    from services.runtime.operations._ref_document import IMAGE_NO_TEXT
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d)
        for d in (data if isinstance(data, list) else [data])]
    assert len(refs) <= int(params.get("max_files") or 10)
    texts = [_ocr_text(str(r).rsplit("/", 1)[-1]) for r in refs]
    if not all(texts):
        raise OperationError(f"read_ref (document): [{IMAGE_NO_TEXT}] không đọc được chữ nào "
                             "từ tệp đính kèm", kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def _model(vars_: dict, step: dict, spec: dict) -> dict:
    """The image read of ``s02d_image_fields`` (one picture per item) on the INC-03.2 pictures,
    through the real checks of the extract op (``_w2_inc031_doubles.image_model``)."""
    kinds = {op["kind"] for op in spec["operations"]}
    assert "extract" in kinds, (step["id"], sorted(kinds))
    return image_model(INC032_IMAGES)(vars_, step, spec)


def doubles(monkeypatch, workflow: str) -> dict:
    """The offline doubles a golden needs: INC-03.2's here, INC-03.1's from its own module (the
    two workflows are the only ones that read images); every other workflow needs none."""
    if workflow == "wf_ams_inc_11_1":  # #2700: INC-11.1 reads the ticket's pictures (the image gate)
        from services.tests import _w2_inc11_doubles

        return _w2_inc11_doubles.doubles(monkeypatch)
    if workflow != INC032:
        return _doubles031(monkeypatch, workflow)
    from services.runtime.operations import _ref_document

    monkeypatch.setattr(_ref_document, "read_document", _read_document)
    return {"model": _model}


#: Workflows that hand off only an evidence file named `<name>-(check|evidence)-run_<16 hex>.png` (s03d evidence_pattern).
PLATFORM_RUN_ID = {"wf_ams_sr_23_1", "wf_ams_sr_23_3", "wf_ams_sr_02_1_vac", "wf_ams_sr_02_2_vac", "wf_ams_sr_02_3_vac"}


def platform_run_ids(workflow: str):
    """A production-shaped run id for those workflows; every other golden expects the fake engine's own ids."""
    import contextlib

    from services.tests.test_ams_2126_sr231_pack import _platform_evidence_filenames

    return _platform_evidence_filenames() if workflow in PLATFORM_RUN_ID else contextlib.nullcontext()
