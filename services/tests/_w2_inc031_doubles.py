"""Offline doubles for the INC-03.1 golden (spec ams-inc-03-1-aegis, wf 2.1.0): the OCR and
the grounded extractor have no stand-in in the fake engine. Used by test_s3_w2_golden."""
from __future__ import annotations

#: spec ams-inc-03-1-aegis (wf 2.0.0): the OCR (``read_ref`` document mode) and the grounded
#: extractor (op ``extract``) have no offline stand-in in the fake engine, so the test supplies
#: both, keyed by the golden's image FILE NAME (synthetic); an unlisted file is unreadable.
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
                       "transaction_ref": "TF-MOCK-0300-1"},
}


def _inc031_ocr_text(name: str) -> str | None:
    f = INC031_IMAGES.get(name)
    if f is None:
        return None
    return (f"Giao dịch thành công\nSố tiền: {f['amount']}\nThời gian: {f['paid_at']}\n"
            f"Mã giao dịch: {f['transaction_ref']}")


def _inc031_read_document(data, params, ctx) -> dict:
    """Stands in for ``_ref_document.read_document`` (MinIO + vision tier) offline."""
    import pandas as pd

    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d)
        for d in (data if isinstance(data, list) else [data])]
    assert len(refs) <= int(params.get("max_files") or 10)
    texts = [_inc031_ocr_text(str(r).rsplit("/", 1)[-1]) for r in refs]
    if not all(texts):
        raise OperationError("read_ref (document): không đọc được chữ nào từ tệp đính kèm",
                             kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def _inc031_model(vars_: dict, step: dict, spec: dict) -> dict:
    """The grounded extractor of ``s02d_image_fields`` (one image per item): the four
    allowlisted fields of that image, nothing else."""
    kinds = {op["kind"] for op in spec["operations"]}
    assert "extract" in kinds and str(step["id"]).startswith("s02d_image_fields"), (
        step["id"], sorted(kinds))
    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    names = [f["name"] for f in op["params"]["fields"]]
    got = INC031_IMAGES.get(str((vars_.get("img") or {}).get("file")), {})
    return {"extraction": {"data": {n: got.get(n) for n in names}}}


def doubles(monkeypatch, workflow: str) -> dict:
    """The offline doubles a workflow's golden needs (only INC-03.1 reads images)."""
    if workflow != INC031:
        return {}
    from services.runtime.operations import _ref_document

    monkeypatch.setattr(_ref_document, "read_document", _inc031_read_document)
    return {"model": _inc031_model}
