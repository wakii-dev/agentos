"""Offline doubles for the INC-14.1 golden (#2171, wf 2.4.0): the OCR (``read_ref`` document mode) and the vision
read (op ``extract``) of the ticket's pictures have no offline stand-in in the fake engine. The pictures are
synthetic file names; their OCR text is a synthetic screen shaped like the tester's pictures of TADS-68689 (a
bank «Chuyển tiền thành công» screen paying Long Châu, or the POS error popup), the vision answer is that entry's
fields and goes through the real extraction checks (``_w2_inc031_doubles.image_extraction``).
Used by test_s3_w2_golden / test_ams_2171_inc141_aegis through ``_w2_inc032_doubles.doubles``.

Bản giả offline cho golden INC-14.1 (#2171, 2.4.0): OCR và đọc trên ảnh của ảnh ticket; chữ OCR là màn giả theo
dạng ảnh tester TADS-68689, câu trả lời vision đi qua đúng các phép kiểm thật của bước extract."""
from __future__ import annotations

from services.tests._w2_inc031_doubles import image_extraction

INC141 = "wf_ams_inc_14_1"


_LC = "CONG TY CO PHAN NHA THUOC LONG CHAU (MAU)"


def _bank(amount: str, when: str, ref: str, to: str = _LC, status: str = "Chuyển tiền thành công",
          memo: str = "KHACH MAU chuyen tien") -> str:
    """A bank transfer result screen (synthetic names) / Màn kết quả chuyển tiền (tên giả)."""
    return (f"{status}\n{amount}\n{when}\nNgười nhận\n{to}\n"
            f"Ngân hàng nhận\nVPBank (VPB)\nMã giao dịch\n{ref}\nNội dung\n{memo}")


def _paid(amount: str, when: str, ref: str, to: str = _LC, **screen) -> dict:
    return {"text": _bank(amount, when, ref, to, **screen), "doc_type": "transfer", "amount": amount,
            "paid_at": when, "transaction_ref": ref, "recipient": to}


INC141_IMAGES: dict[str, dict] = {
    # the POS error popup of the golden cases kept from 2.3.x: not a transfer ⇒ the conclusion does not change
    # màn lỗi POS của các ca golden cũ: không phải ảnh chuyển khoản ⇒ kết luận không đổi
    "loi-hoan-tat.png": {"text": "Thanh toán\nKhách cần trả 0đ\nThanh toán [Chuyển khoản] không thành công! Vui lòng thử lại",
                         "doc_type": "other"},
    # paid 15 minutes after the order was created (15:25 10/12/2026) ⇒ paid_unrecorded
    # chuyển 15 phút sau giờ tạo đơn ⇒ paid_unrecorded
    "ck-mbbank-28000.png": _paid("28,000 VND", "15:40 - 10/12/2026", "ZLPMOCK0000001418"),
    # the tester's case: the same screen but 07/10/2026, before the order existed ⇒ not_paid, says why
    # ca tester: cùng màn nhưng ngày 07/10/2026, trước giờ tạo đơn ⇒ not_paid, nêu lý do
    "ck-mbbank-cu.png": _paid("28,000 VND", "21:49 - 07/10/2026", "ZLPMOCK0000001419"),
    # paid someone else; only the memo names Long Châu ⇒ not Long Châu's money (review P2)
    # chuyển cho người khác, chỉ nội dung nhắc Long Châu ⇒ không tính
    "ck-nguoi-khac.png": _paid("28,000 VND", "15:40 - 10/12/2026", "ZLPMOCK0000001420", to="NGUYEN VAN MAU",
                               memo="tra tien don long chau"),
    # the transfer is still pending ⇒ not paid yet (review P3) / giao dịch đang xử lý ⇒ chưa tính
    "ck-dang-xu-ly.png": _paid("28,000 VND", "15:40 - 10/12/2026", "ZLPMOCK0000001421",
                               status="Lệnh chuyển thành công, giao dịch đang được xử lý"),
}


def _name(ref) -> str:
    return str(ref).rsplit("/", 1)[-1]


def read_document(data, params, ctx) -> dict:
    """Stands in for ``_ref_document.read_document`` offline (the coded refusal for an unlisted file)."""
    import pandas as pd

    from services.runtime.operations._ref_document import IMAGE_NO_TEXT
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d) for d in (data if isinstance(data, list) else [data])]
    assert len(refs) <= int(params.get("max_files") or 10)
    texts = [(INC141_IMAGES.get(_name(r)) or {}).get("text") for r in refs]
    if not all(texts):
        raise OperationError(f"read_ref (document): [{IMAGE_NO_TEXT}] không đọc được chữ nào từ tệp đính kèm",
                             kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def model(vars_: dict, step: dict, spec: dict) -> dict:
    """The vision read of ``s02f_image_fields`` (one picture per item): the step's own wiring names the picture,
    ``cross_text`` must be that picture's OCR text; the answer goes through the real checks."""
    from services.runtime.executor import _resolve_value

    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    assert str(step["id"]).startswith("s02f_image_fields"), step["id"]
    wired = _resolve_value(step["inputs"], vars_, fail_loud=True)
    name = _name(wired["image"]["ref"])
    assert " ".join(str(wired["cross_text"]).split()) == " ".join(
        str((INC141_IMAGES.get(name) or {}).get("text") or "").split()), (name, wired["cross_text"])
    images = {name: {k: v for k, v in (INC141_IMAGES.get(name) or {}).items() if k != "text"}}
    return {"extraction": image_extraction(images, name, op["params"]["fields"], wired["cross_text"])}


def doubles(monkeypatch) -> dict:
    from services.runtime.operations import _ref_document

    monkeypatch.setattr(_ref_document, "read_document", read_document)
    return {"model": model}
