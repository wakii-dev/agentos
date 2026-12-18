"""Offline doubles for the SR-12.1 golden (spec ams-sr-12-1-aegis, wf 2.0.0): the OCR
(``read_ref`` document mode of ``document_text_extract``) has no stand-in in the fake engine,
so the test supplies it, keyed by the golden's image FILE NAME (same shape as
``_w3_inc121_doubles`` — the jira-files record's ``base64`` is a ``minio://…`` ref that ends
with the file name). An unlisted file is unreadable: ``read_ref`` fails the item
(``on_item_error: continue``), which the workflow counts as a system-side attachment error.

SR-12.1 has no ``extract`` / ``llm_generate`` op — PO codes are picked out of the OCR text by
``column_derive`` regexes — so unlike INC-12.1 there is no ``model`` double; only the document
read is patched."""
from __future__ import annotations

SR121 = "wf_ams_sr_12_1"

#: attachment file name → the text its screenshot carries (synthetic: one PO tổng code each)
IMAGES: dict[str, str] = {
    "po-90017.png": "Đơn hàng mẫu\nPO tổng: PO20261207_0007\nNCC: 00520007",
}


def _read_document(data, params, ctx) -> dict:
    import pandas as pd

    from services.runtime.operations._ref_document import IMAGE_NO_TEXT
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d)
        for d in (data if isinstance(data, list) else [data])]
    assert len(refs) <= int(params.get("max_files") or 10)
    texts = [IMAGES.get(str(r).rsplit("/", 1)[-1]) for r in refs]
    if not all(texts):
        raise OperationError(f"read_ref (document): [{IMAGE_NO_TEXT}] không đọc được chữ nào "
                             "từ tệp đính kèm", kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def doubles(monkeypatch) -> dict:
    """The offline doubles the SR-12.1 golden needs (only the OCR read)."""
    from services.runtime.operations import _ref_document

    monkeypatch.setattr(_ref_document, "read_document", _read_document)
    return {}
