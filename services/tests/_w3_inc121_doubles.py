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
         # AD-69 (2.1.6): the real "not found" answers (OMS 403 OMSAPI:00602, PIS 404) + another 403
         "1210016", "1210017", "1210018",
         # #2783 (2.2.0): PIS 404 + portal-read 403 — the reroute lookup error changes nothing
         "1210022",
         # #2783 (2.2.0): portal mixed / unknown transaction types must not reroute (OQ-2)
         "1210023", "1210024",
         "1230001", "1230002", "1230003", "1230004", "1230005", "1230006", "1230007",
         # #3355: INC-12.3 whose partner image shows the PIS code as a run of digits (matched code)
         "1230008")
# F-80: PIS transaction codes that are runs of digits, built at run time (no run of 9+ digits in
# the source): 23 digits (pis-app transaction.http shape) and 32 digits (finish-transaction dto)
PIS_23 = SHOP + "7" * 18
PIS_32 = SHOP + "8" * 27
OTHER_23 = SHOP + "6" * 18   # a run of 23 digits on the partner screen that is no code of the order
#: order code → its PIS transaction code (digits), added to the mocks by :func:`doubles`
PIS_DIGIT_ORDERS = {f"{SHOP}-MOCK-ORDER-1210014": PIS_23, f"{SHOP}-MOCK-ORDER-1210015": PIS_32}
# #3337 (2.8.4): the order code itself is a run of digits (the real booking id, 24 digits; built at
# run time like the PIS codes) and the extractor returned the partner chat's CUT line (22 digits)
BOOKING_ORDER = SHOP + "4" * 19
BOOKING_PIS = SHOP + "2" * 27
BOOKING_CUT = BOOKING_ORDER[:22]
PIS_DIGIT_ORDERS[BOOKING_ORDER] = BOOKING_PIS
# #3355: the same on an INC-12.3 online order (23 digits, built at run time)
ONLINE_PIS_23 = ONLINE + "5" * 18
PIS_DIGIT_ORDERS[f"{ONLINE}-MOCK-ORDER-1230008"] = ONLINE_PIS_23
PIS_DIGIT_CODES = (*PIS_DIGIT_ORDERS.values(), BOOKING_ORDER)  # the codes the doubles build
# F-81: a phone in groups — spaces in the OCR text, dots in the handler the extractor returns
PHONE_SPACED = " ".join(("090", "111", "2222"))
PHONE_DOTTED = ".".join(("090", "111", "2222"))
#: G8 fix6 F-102: the other ways a phone is written (built at run time, never a literal):
#: brackets, '/', ',', and two groups (4 + 6, 3 + 7)
PHONE_FORMS = ("(090) " + "-".join(("111", "2222")), "/".join(("090", "111", "2222")),
               ",".join(("090", "111", "2222")), "0901 " + "11" + "2222", "090 " + "111" + "2222")


#: AD-66: ``pis-check-<run_id>.png`` of an earlier run (run_id = ``run_`` + 16 hex; no run of 9+
#: digits in the source)
BOT_EVIDENCE = "pis-check-run_a1b2c3d4e5f60718.png"


def _code(tail: str) -> str:
    if tail == "1210009":
        return "11201np-MOCK-ORDER-1210009"
    return f"{ONLINE if tail.startswith('123') else SHOP}-MOCK-ORDER-{tail}"


#: AD-68 (2.1.4): the partner's chat screen of the real ticket — a long, wordy image
CHAT_LONG = "doi-tac-chat-dai.png"
CHAT_LINES = 56


def chat_long_text() -> str:
    """A partner chat of :data:`CHAT_LINES` bubbles, 44+ words each (as much text as the four
    images of the real ticket together), with runs of digits on two lines out of three: a lone
    run of 12 digits, two runs joined by '/', a phone in each :data:`PHONE_FORMS` shape, one
    bubble with six phones — and the 32-digit PIS code of the order. Built at run time: the
    source carries no run of 9+ digits."""
    filler = " ".join(["đối", "tác", "đang", "kiểm", "tra", "giao", "dịch", "mẫu"] * 5 + ["ạ"] * 4)
    lines = ["Kiểm tra với đối tác", "Đơn vị xử lý: Đối tác mẫu"]
    for k in range(CHAT_LINES):
        digit, other = str(k % 9 + 1), str((k + 3) % 9 + 1)
        extra = ("" if k % 3 == 1 else f"mã tham chiếu {digit * 12} nhé" if k % 3 == 0
                 else f"số {digit * 10}/{other * 11} và" if k % 2 else f"gọi {PHONE_FORMS[k % 5]} nhé")
        lines.append(f"[{10 + k // 6}:{k % 6}5] Đối tác mẫu: {filler} {extra}".rstrip())
    lines.append("Liên hệ: " + "; ".join((*PHONE_FORMS, PHONE_SPACED)) + " (mẫu)")
    lines += [f"Mã giao dịch: {PIS_32}", "Phản hồi: Đối tác xác nhận giao dịch còn chờ xử lý (mẫu)"]
    return "\n".join(lines)


def booking_chat_text() -> str:
    """#3337: the partner chat of the real ticket (FADS-54119 shape). FRT writes «booking ID :
    <order code> - <time>»; the OCR also carries the same line cut at the tail (a 22-digit run
    glued to «-», which the workflow's mask leaves alone, so the extractor reads THAT one)."""
    return "\n".join([
        "CSKH XPLORI - FRT", f"booking ID : {BOOKING_ORDER} - 16/12/2026 14:18:47",
        "Sim Du Lịch Trung Quốc 1 ngày 600MB",
        "Nhờ anh/chị kiểm tra có ghi nhận mã booking id này không ạ, giao dịch đang bị treo ạ",
        "Đang xử lý Số đơn hàng 2034579 MÃ GD FRT 2036194",
        "XPLORI: @FRT bên mình chưa ghi nhận nhé 14:21", f"booking ID : {BOOKING_CUT}-"])


def _pending(suffix: str) -> dict[str, str | None]:
    return {"image_kind": "pending_status", "order_suffix": suffix}


def _mrsa(number: str) -> dict[str, str | None]:
    """The real mRSA order-detail screen: «Mã đơn hàng: <number>» under the status."""
    return {"image_kind": "pending_status", "order_code": number, "ocr": (
        f"Chi tiết đơn hàng\nHoàn tất cọc\nMã đơn hàng: {number}\nThẻ nạp (mẫu)\n"
        "Trạng thái NCC: Đang xử lý")}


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
    "doi-tac-ma-pis-so-23-online.png": _partner(ONLINE_PIS_23),  # #3355: INC-12.3, matched code
    "doi-tac-ma-pis-so-32-nhom.png": _partner(" ".join(PIS_32[k:k + 4] for k in range(0, 32, 4))),
    "doi-tac-ma-pis-so-lech.png": _partner(OTHER_23),
    # AD-68: the long chat — the PIS code is masked in the text the extractor reads, (ii) finds it
    # in the raw OCR text
    CHAT_LONG: {**_partner(PIS_32), "ocr": chat_long_text()},
    # #3337 (2.8.4): the partner chat shows the ORDER code (a booking id), the extractor returns
    # its cut line; the app screen carries the 7-digit order number
    "pending-booking.png": _pending(BOOKING_ORDER[-7:]),
    "doi-tac-chat-booking.png": {**_partner(BOOKING_CUT, result="bên mình chưa ghi nhận nhé"),
                                 "partner_handler": "XPLORI", "order_code": "2036194",
                                 "ocr": booking_chat_text()},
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
    # AD-66 (2.1.2): the real mRSA order-detail screen writes «Mã đơn hàng: <7 digits>» under the
    # status «Hoàn tất cọc»; the PIM «Quản lý tình trạng đơn hàng» screen prints the whole code.
    # AD-67 (2.1.3): the model reads that line into ``order_code`` and leaves ``order_suffix`` empty
    # (real run on CI) — 7 digits there are the order suffix; 6 or 8 digits are not
    **{f"mrsa-chi-tiet-{name}.png": _mrsa(number) for name, number in (
        ("1210001", "1210001"), ("lech", "1219999"), ("6-so", "210001"), ("8-so", "21210001"))},
    "pim-tinh-trang-1210001.png": {
        "image_kind": "pending_status", "order_code": _code("1210001"), "ocr": (
            "Quản lý tình trạng đơn hàng\n" + _code("1210001") + "\nThẻ nạp (mẫu) Đang xử lý\n"
            "Log gửi / nhận NCC")},
    # #2782 (2.1.8, FADS-53235): the RSA Ecom screen prints the whole order code while the
    # model returns only the 5-digit shop prefix «30298» — s02e's code_in_text fallback
    # still counts the verbatim code in the OCR text
    "rsa-ecom-ma-shop-1230001.png": {
        "image_kind": "pending_status", "order_code": "30298", "ocr": (
            "Đơn hàng trên RSA Ecom\nMã đơn hàng: " + _code("1230001")
            + "\nTrạng thái: Đang xử lý")},
    # AD-66: the evidence image a previous run attached (s06d / s06e file name). It reads like a
    # pending screen of the order — the entry gate must drop it by name before any read
    BOT_EVIDENCE: {**_pending("1210001"), "ocr": (
        "Kết quả kiểm tra của đơn\nSố đơn (7 số cuối) 1210001\nTrạng thái NCC Đang xử lý")},
}


def ocr_text(name: str) -> str | None:
    f = IMAGES.get(name)
    if f is None:
        return None
    if f.get("ocr"):
        return f["ocr"]
    if f["image_kind"] == "pending_status":
        return f"Chi tiết đơn hàng\n{f['order_suffix']}\nTrạng thái NCC: Đang xử lý"
    if f["image_kind"] == "partner_check":
        return (f"Kiểm tra với đối tác\nĐơn vị xử lý: {f['partner_handler']}\n"
                f"Mã giao dịch: {f['pending_txn_code']}\nPhản hồi: {f['partner_result']}")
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
    nothing else; a field the image does not carry is None.

    AD-66 (2.1.2): only the MODEL is doubled. What it answers (``data`` + one quote per value, no
    quote for an ``enum`` label) goes through the platform's own Phase-C check
    (:func:`validate_extraction_result`, as op ``extract`` does) with the step's own ``fields``:
    a value the document does not carry, or a label declared as free text, comes back null —
    the 2.1.1 double returned its values unchecked and hid that ``image_kind`` was a ``string``."""
    from services.api.config import settings
    from services.runtime.ai.eval.extraction_validation import validate_extraction_result
    from services.runtime.ai.extraction_contract import ENUM_TYPE, validate_field_config

    kinds = {op["kind"] for op in spec["operations"]}
    assert "extract" in kinds and str(step["id"]).startswith("s02d_image_fields"), (
        step["id"], sorted(kinds))
    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    fields = validate_field_config(op["params"]["fields"], limits=settings)
    img = vars_.get("img") or {}
    got = IMAGES.get(str(img.get("file")), {})
    doc = str(img.get("text") or "")
    data = {f["name"]: _grounded(got.get(f["name"]), doc) or None for f in fields}
    evidence = {f["name"]: {"source_span": None if f["type"] == ENUM_TYPE or data[f["name"]] is None
                            else {"quote": data[f["name"]]}} for f in fields}
    return {"extraction": validate_extraction_result(doc, {"data": data, "evidence": evidence},
                                                     fields)}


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

    def base_of(order: str) -> str:  # #3355: an online (INC-12.3) order copies the online sample
        return _code("1230001") if order.startswith(ONLINE) else base_order

    for tool in fixture.get("tools") or []:
        over = tool.get("fixture_overrides") or {}
        if server == "ict-order-read" and tool["name"] == "getOrderCheckSnapshot":
            for order in PIS_DIGIT_ORDERS:
                if not order.startswith(ONLINE):
                    over[order] = {**copy.deepcopy(over[base_order]), "orderCode": order}
        elif server == "ict-order-read" and tool["name"] == "getOrderByOrderCode":
            for order in PIS_DIGIT_ORDERS:  # #3355: the online (INC-12.3) orders read this tool
                if order.startswith(ONLINE):
                    over[order] = {**copy.deepcopy(over[base_of(order)]), "orderCode": order}
        elif server == "ict-pis-read" and tool["name"] == "getTransactionStatusByOrderCode":
            for order, txn in PIS_DIGIT_ORDERS.items():
                pis = copy.deepcopy(over[base_of(order)])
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
