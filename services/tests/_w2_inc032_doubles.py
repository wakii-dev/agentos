"""Offline doubles for the INC-03.2 golden (spec ams-inc-03-2-aegis, wf 2.0.0): the same two
stand-ins as INC-03.1 (``_w2_inc031_doubles``) — the OCR (``read_ref`` document mode) and the
grounded extractor (op ``extract``) have no offline stand-in in the fake engine — with the
INC-03.2 images (synthetic file names, keyed by the golden's attachment file name). Used by
test_s3_w2_golden."""
from __future__ import annotations

from services.tests._w2_inc031_doubles import INC031, doubles as _doubles031

__all__ = ["INC031", "INC032", "doubles"]  # INC031 re-exported: test_s3_w2_golden's one import

INC032 = "wf_ams_inc_03_2"
#: file name → the allowlisted fields the OCR + extractor read from that image (the
#: orders of tools/mcp_mock/fixtures/lc-rsa-order-read.json LC-MOCK-0321…0326); an unlisted
#: file is unreadable.
INC032_IMAGES: dict[str, dict[str, str | None]] = {
    "ck-voucher-used-0321.png": {"amount": "500.000 đ", "paid_at": "10:03 05/11/2026",
                                 "transaction_ref": "TF-MOCK-0321-1"},
    "ck-voucher-unused-0322.png": {"amount": "450.000 đ", "paid_at": "11:03 05/11/2026",
                                   "transaction_ref": "TF-MOCK-0322-1"},
    "qr-chua-ghi-nhan-0323.png": {"amount": "300.000 đ", "paid_at": "12:02 05/11/2026",
                                  "transaction_ref": "QR-MOCK-0323-1"},
    "ck-sai-ma-0321.png": {"amount": "500.000 đ", "paid_at": "10:03 05/11/2026",
                           "transaction_ref": "TF-MOCK-9999-1"},
    "ck-khong-voucher-0324.png": {"amount": "400.000 đ", "paid_at": "13:03 05/11/2026",
                                  "transaction_ref": "TF-MOCK-0324-1"},
    "ck-thieu-serial-0325.png": {"amount": "350.000 đ", "paid_at": "14:03 05/11/2026",
                                 "transaction_ref": "TF-MOCK-0325-1"},
    "ck-voucher-404-0326.png": {"amount": "600.000 đ", "paid_at": "15:03 05/11/2026",
                                "transaction_ref": "TF-MOCK-0326-1"},
    # #2158 (ams-inc-03-2-aegis R-13): a 23-digit order code on the image that is no order
    # of the ticket (synthetic shop 99001)
    "ck-ma-don-khac-0321.png": {"order_code": "99001000000000000000999",
                                "amount": "500.000 đ", "paid_at": "10:03 05/11/2026",
                                "transaction_ref": "TF-MOCK-0321-1"},
    # #2175 (TADS-67115, LC-MOCK-0327): paid by a wallet — the picture shows the wallet's
    # reference code (getPaymentHistory eWallets[].referenceId); the wallet's NAME is no code
    "momo-ma-tham-chieu-0327.png": {"amount": "250.000 đ", "paid_at": "11:03 06/11/2026",
                                    "transaction_ref": "EWREF-MOCK-0327-1"},
    "momo-ten-vi-0327.png": {"amount": "250.000 đ", "paid_at": "11:03 06/11/2026",
                             "transaction_ref": "MoMo"},
    # #2217 (TADS-67115, B phương án A): matched by wallet name + amount + time against
    # getPaymentHistory eWallets[] of PC-MOCK-0327 (MoMo 250000, createdDate
    # 2026-11-06T11:03:00); X = wallet_minutes 15 of s04b
    "momo-vi-khop-0327.png": {"wallet": "MoMo", "amount": "250.000 đ",
                              "paid_at": "11:05 06/11/2026",
                              "transaction_ref": "MOMO-MOCK-0327-A"},
    "zalopay-sai-vi-0327.png": {"wallet": "ZaloPay", "amount": "250.000 đ",
                                "paid_at": "11:05 06/11/2026",
                                "transaction_ref": "ZALO-MOCK-0327-B"},
    "momo-lech-gio-0327.png": {"wallet": "MoMo", "amount": "250.000 đ",
                               "paid_at": "11:30 06/11/2026",   # 27 min > 15
                               "transaction_ref": "MOMO-MOCK-0327-C"},
    "momo-lech-tien-0327.png": {"wallet": "MoMo", "amount": "260.000 đ",   # 10000 > 5000
                                "paid_at": "11:05 06/11/2026",
                                "transaction_ref": "MOMO-MOCK-0327-D"},
    # #2231 (TADS-67150): the bank code is only on getPaymentHistory transfers[] —
    # PC-MOCK-0328 answers isConfirm 0 (a number, read as is); PC-MOCK-0329's history read
    # fails (aegis 504) ⇒ the order is not looked up (no voucher read), never a mismatch
    "ck-voucher-isconfirm-0-0328.png": {"amount": "480.000 đ", "paid_at": "10:03 07/11/2026",
                                        "transaction_ref": "DBF-MOCK-0328-1"},
    "ck-voucher-lich-su-loi-0329.png": {"amount": "420.000 đ", "paid_at": "12:03 07/11/2026",
                                        "transaction_ref": "FT-MOCK-0329-1"},
}


def _ocr_text(name: str) -> str | None:
    f = INC032_IMAGES.get(name)
    if f is None:
        return None
    return (f"Giao dịch thành công\nSố tiền: {f['amount']}\nThời gian: {f['paid_at']}\n"
            f"Mã giao dịch: {f['transaction_ref']}"
            + (f"\nVí: {f['wallet']}" if f.get("wallet") else ""))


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
    """The grounded extractor of ``s02d_image_fields`` (one image per item): the allowlisted
    fields of that image (#2217: five — + ``wallet``), nothing else."""
    kinds = {op["kind"] for op in spec["operations"]}
    assert "extract" in kinds and str(step["id"]).startswith("s02d_image_fields"), (
        step["id"], sorted(kinds))
    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    names = [f["name"] for f in op["params"]["fields"]]
    got = INC032_IMAGES.get(str((vars_.get("img") or {}).get("file")), {})
    return {"extraction": {"data": {n: got.get(n) for n in names}}}


def doubles(monkeypatch, workflow: str) -> dict:
    """The offline doubles a golden needs: INC-03.2's here, INC-03.1's from its own module (the
    two workflows are the only ones that read images); every other workflow needs none."""
    if workflow != INC032:
        return _doubles031(monkeypatch, workflow)
    from services.runtime.operations import _ref_document

    monkeypatch.setattr(_ref_document, "read_document", _read_document)
    return {"model": _model}
