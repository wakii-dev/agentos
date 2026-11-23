"""Offline doubles for the INC-12.1 / INC-12.3 golden (spec ams-inc-12-1-aegis, wf 2.0.0): the OCR
(``read_ref`` document mode) and the grounded extractor (op ``extract`` of
``s02d_image_fields``) have no stand-in in the fake engine, so the test supplies both, keyed by
the golden's image FILE NAME (synthetic, same shape as ``_w2_inc031_doubles``). An unlisted file
is unreadable (no text: an image too blurred to read). The extractor is GROUNDED like the real
one: a value it would return that the document it is given no longer carries, because the
workflow masked a run of 9+ digits in the OCR text (``***``), comes back masked.

Each listed image names its ``image_kind`` (R-11): ``pending_status`` (the mRSA / RSA Ecom / PIM
screen of the pending order: ``order_suffix`` = the order number top-left = the last 7 digits of
the code) or ``partner_check`` (the provider's check: ``is_partner``, ``pending_txn_code``,
``partner_result`` — all three needed). Codes are the mock orders of
``tools/mcp_mock/fixtures/ict-*.json`` (``<shop>-MOCK-ORDER-<7 digits>``, 24 characters like a
real SO, no run of 9+ digits in the source: the one masked result builds its digits at run time).

G8 pass 3 F-80: a real PIS ``transactionCode`` is a run of 23–32 digits. A mock fixture is a
tracked JSON file and may not carry such a run (G9), so :func:`doubles` adds the two orders whose
PIS codes are digits at run time (:data:`PIS_DIGIT_ORDERS`: the order snapshot, the PIS read and
the provider-call log of the 23-digit code) on top of ``tools/mcp_mock/fixtures`` — the fixture
files are unchanged. F-81: a phone written in groups (``0xx xxx xxxx`` / ``0xx.xxx.xxxx``) is
built at run time too."""
from __future__ import annotations

import re

INC121 = "wf_ams_inc_12_1"
SHOP, ONLINE = "11201", "30298"
TAILS = ("1210001", "1210002", "1210003", "1210004", "1210005", "1210006", "1210007",
         "1210008", "1210009", "1210010", "1210011", "1210012", "1210013", "1210014", "1210015",
         "1230001", "1230002", "1230003", "1230004")
# F-80: PIS transaction codes that are runs of digits, built at run time (no run of 9+ digits in
# the source): 23 digits (pis-app transaction.http shape) and 32 digits (finish-transaction dto)
PIS_23 = SHOP + "7" * 18
PIS_32 = SHOP + "8" * 27
OTHER_23 = SHOP + "6" * 18   # a run of 23 digits on the partner screen that is no code of the order
#: order code → its PIS transaction code (digits), added to the mocks by :func:`doubles`
PIS_DIGIT_ORDERS = {f"{SHOP}-MOCK-ORDER-1210014": PIS_23, f"{SHOP}-MOCK-ORDER-1210015": PIS_32}
PIS_DIGIT_CODES = tuple(PIS_DIGIT_ORDERS.values())
# F-81: a phone in groups — spaces in the OCR text, dots in the handler the extractor returns
PHONE_SPACED = " ".join(("090", "111", "2222"))
PHONE_DOTTED = ".".join(("090", "111", "2222"))
#: G8 fix6 F-102: the other ways a phone is written (built at run time, never a literal):
#: brackets, '/', ',', and two groups (4 + 6, 3 + 7)
PHONE_FORMS = ("(090) " + "-".join(("111", "2222")), "/".join(("090", "111", "2222")),
               ",".join(("090", "111", "2222")), "0901 " + "11" + "2222", "090 " + "111" + "2222")


def _code(tail: str) -> str:
    if tail == "1210009":
        return "11201np-MOCK-ORDER-1210009"
    return f"{ONLINE if tail.startswith('123') else SHOP}-MOCK-ORDER-{tail}"


def _pending(suffix: str) -> dict[str, str | None]:
    return {"image_kind": "pending_status", "order_suffix": suffix}


def _partner(txn: str, *, partner: str = "yes", result: str = "Đối tác xác nhận giao dịch "
             "còn chờ xử lý (mẫu)") -> dict[str, str | None]:
    return {"image_kind": "partner_check", "is_partner": partner,
            "partner_handler": "Đối tác mẫu", "pending_txn_code": txn, "partner_result": result}


IMAGES: dict[str, dict[str, str | None]] = {
    **{f"pending-{t}.png": _pending(t) for t in TAILS},
    **{f"doi-tac-{t}.png": _partner(_code(t)) for t in TAILS},
    # R-11 (ii): the pending code on the partner screen is the PIS transactionCode, not on the ticket
    "doi-tac-ma-pis-1210001.png": _partner("PIS-MOCK-1210001"),
    # F-80: the PIS code is a run of digits (masked in the OCR text before the extractor) — (ii)
    # finds it in the raw OCR text: as one run, printed in groups of 4, or a run that is not it
    "doi-tac-ma-pis-so-23.png": _partner(PIS_23),
    "doi-tac-ma-pis-so-32-nhom.png": _partner(" ".join(PIS_32[k:k + 4] for k in range(0, 32, 4))),
    "doi-tac-ma-pis-so-lech.png": _partner(OTHER_23),
    # F-81: a phone in groups in the partner's answer (in the OCR text) and in the handler name
    # the extractor returns (not on the image: the extractor broke its instruction)
    "doi-tac-sdt-nhom.png": {**_partner(_code("1210001"), result="Đối tác hẹn gọi lại số "
                                        + PHONE_SPACED + " (mẫu)"),
                             "partner_handler": "Đối tác mẫu ĐT" + PHONE_DOTTED},
    # F-102: every PHONE_FORMS shape in the partner's answer (in the OCR text)
    "doi-tac-sdt-dang-khac.png": _partner(_code("1210001"), result="Đối tác hẹn gọi lại số "
                                          + "; ".join(PHONE_FORMS) + " (mẫu)"),
    "doi-tac-thieu-i.png": _partner(_code("1210001"), partner="no"),
    "doi-tac-thieu-ii.png": _partner(""),
    "doi-tac-thieu-iii.png": _partner(_code("1210001"), result=""),
    "doi-tac-lech-ma.png": _partner("11201-MOCK-ORDER-1219999"),
    # partner_result carrying a run of 11 digits (a card serial): masked *** before any note
    "doi-tac-day-so.png": _partner(_code("1210001"),
                                   result="Đối tác báo serial " + "1" + "2" * 10 + " chưa kích hoạt"),
    # a serial read as the pending code (G8 pass 1 F-10): masked before the extractor reads it
    "doi-tac-ma-la-serial.png": _partner("1" + "2" * 10),
    # a serial glued to letters (G8 pass 2 F-42): not a lone run, so it reaches the extractor;
    # s02e masks it in every column
    "doi-tac-ma-dinh-chu.png": _partner("SN" + "1" + "2" * 10),
    "pending-lech.png": _pending("1219999"),
    "pending-6-so.png": _pending("210001"),
    "pending-8-so.png": _pending("21210001"),
    "anh-khac.png": {"image_kind": "other"},
}


def ocr_text(name: str) -> str | None:
    f = IMAGES.get(name)
    if f is None:
        return None
    if f["image_kind"] == "pending_status":
        return f"Chi tiết đơn hàng\n{f['order_suffix']}\nTrạng thái NCC: Đang xử lý"
    if f["image_kind"] == "partner_check":
        return (f"Kiểm tra với đối tác\nMã giao dịch: {f['pending_txn_code']}\n"
                f"Phản hồi: {f['partner_result']}")
    return "Ảnh chụp màn hình khác (mẫu)"


def _read_document(data, params, ctx) -> dict:
    import pandas as pd

    from services.runtime.operations._ref_document import IMAGE_NO_TEXT
    from services.runtime.operations.base import OperationError

    refs = data["ref"].tolist() if isinstance(data, pd.DataFrame) else [
        (d["ref"] if isinstance(d, dict) else d)
        for d in (data if isinstance(data, list) else [data])]
    assert len(refs) <= int(params.get("max_files") or 10)
    texts = [ocr_text(str(r).rsplit("/", 1)[-1]) for r in refs]
    if not all(texts):
        raise OperationError(f"read_ref (document): [{IMAGE_NO_TEXT}] không đọc được chữ nào "
                             "từ tệp đính kèm", kind="read_ref")
    return {"content_kind": "document", "text": "\n".join(texts), "metadata": {}}


def _model(vars_: dict, step: dict, spec: dict) -> dict:
    """The grounded extractor of ``s02d_image_fields``: the seven allowlisted fields of one image,
    nothing else; a field the image does not carry is None."""
    kinds = {op["kind"] for op in spec["operations"]}
    assert "extract" in kinds and str(step["id"]).startswith("s02d_image_fields"), (
        step["id"], sorted(kinds))
    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    names = [f["name"] for f in op["params"]["fields"]]
    img = vars_.get("img") or {}
    got = IMAGES.get(str(img.get("file")), {})
    doc = str(img.get("text") or "")
    return {"extraction": {"data": {n: _grounded(got.get(n), doc) for n in names}}}


_LONG_RUN = re.compile(r"(?<![A-Za-z0-9_-])[0-9]{9,}(?![A-Za-z0-9_-])")
#: F-81: a phone-like group standing alone (groups of 1–4 digits, 9+ digits in all) — the
#: workflow's LONE_GROUPS rule, so the grounded value is masked the way the document is
_SEP = r"(?:[)]? ?[.-] ?|[)]? |[)/,])"  # F-102: + '/', ',', ')' as the workflow's DSEP
_LONE_GROUPS = re.compile(rf"(?<![A-Za-z0-9_.-])[(]?(?=(?:[0-9]{_SEP}?){{9}})(?:[0-9]{{1,4}}"
                          rf"(?:{_SEP}[0-9]{{1,4}})+|(?:0[0-9]{{2,3}}|84[0-9]{{1,3}}){_SEP}[0-9]{{5,8}})"
                          r"(?![A-Za-z0-9_]|:[0-9])")


def _grounded(value, doc: str):
    """The value as the document carries it: masked when the workflow masked it there."""
    if not isinstance(value, str) or value in doc:
        return value
    masked = _LONE_GROUPS.sub("***", _LONG_RUN.sub("***", value))
    return masked if masked in doc else value


def _with_digit_codes(fixture: dict, server: str) -> dict:
    """F-80: the mock answers of :data:`PIS_DIGIT_ORDERS`, copied from order 1210001 (FinishDeposit,
    PIS Đang xử lý, the provider answered) with the code built at run time; the 32-digit code has
    no provider-call log (the log read finds nothing)."""
    import copy

    base_order, base_txn = _code("1210001"), "PIS-MOCK-1210001"
    for tool in fixture.get("tools") or []:
        over = tool.get("fixture_overrides") or {}
        if server == "ict-order-read" and tool["name"] == "getOrderCheckSnapshot":
            for order in PIS_DIGIT_ORDERS:
                over[order] = {**copy.deepcopy(over[base_order]), "orderCode": order}
        elif server == "ict-pis-read" and tool["name"] == "getTransactionStatusByOrderCode":
            for order, txn in PIS_DIGIT_ORDERS.items():
                pis = copy.deepcopy(over[base_order])
                pis["internalReferenceCode"] = order
                for t in pis["transactions"]:
                    t["transactionCode"] = txn
                over[order] = pis
        elif server == "ict-log-read" and tool["name"] == "searchPisPartnerCallLogs":
            over[PIS_23] = copy.deepcopy(over[base_txn])
    return fixture


def doubles(monkeypatch) -> dict:
    """The offline doubles the INC-12.1 golden needs (engine ``model`` + the OCR patch + the
    run-time PIS codes that are runs of digits, F-80)."""
    import tools.mcp_mock as mcp_mock
    from services.runtime.operations import _ref_document

    monkeypatch.setattr(_ref_document, "read_document", _read_document)
    load = mcp_mock.load_fixture

    def load_fixture(server_key: str) -> dict:
        data = load(server_key)
        if server_key in ("ict-order-read", "ict-pis-read", "ict-log-read"):
            data = _with_digit_codes(data, server_key)
        return data

    monkeypatch.setattr(mcp_mock, "load_fixture", load_fixture)
    return {"model": _model}
