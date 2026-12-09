"""Offline doubles for the INC-03.1 golden (spec ams-inc-03-1-aegis, wf 2.1.0): the OCR and
the image read have no stand-in in the fake engine. Used by test_s3_w2_golden."""
from __future__ import annotations

#: spec ams-inc-03-1-aegis (wf 2.0.0): the OCR (``read_ref`` document mode) and the field read
#: (op ``extract``) have no offline stand-in in the fake engine, so the test supplies both,
#: keyed by the golden's image FILE NAME (synthetic); an unlisted file is unreadable (no text:
#: an image too blurred to read). A file without ``order_code`` is an image that prints no
#: order code (#2158: never an error).
#:
#: #2304: the OCR double returns the TEXT of the screen in the layout the real screens have
#: (the E2E tickets TADS-67272…67274, synthetic values): ``screen`` = ``transfer`` (a bank /
#: wallet «Chi Tiết Giao Dịch» screen), ``detail`` (the RSA Ecom «Chi tiết đơn hàng» screen:
#: the order number first, «Giao hàng», «Kho», «Tổng cộng»), ``blank`` (the OCR reads only
#: «Trống …») or ``other``.
#:
#: #2305 (spec document-image-read R-1…R-5): s02d reads each picture ON THE IMAGE (skill
#: document_image_extract). The values of an entry are what the VISION read answers on that
#: picture; ``doc_type`` follows ``screen`` (``doc_type`` overrides it), ``ocr`` overrides what
#: the OCR text shows (a misread), ``size`` is the pixel size (default a desktop screenshot).
#: The double never decides: its raw answer goes through the REAL deterministic checks of the
#: extract op (``extraction_contract.validate_field_config`` +
#: ``extraction_validation.validate_extraction_result`` with ``cross_text`` = the OCR text of
#: the same picture, as the step wires it).
#:
#: ocr-core-quality R-5: a ``code`` field read on the image is verified only by a second
#: source — (b) the re-read of the same picture cut into tiles (the op's own call), or (c)
#: the pack's ``code_candidates``; the OCR text no longer counts. ``tiles`` is what that
#: re-read answers; by default it reads what the picture PRINTS, i.e. the vision values. An
#: entry overrides it (a) where the whole-image read is WRONG — ``tiles`` = the true value, so
#: the misread is caught — or (b) where the ticket documents a second read that lost a digit
#: (TADS-67274 / 67321) — ``tiles`` = that same loss (one model: OQ-1). A code the
#: picture does not print is read on no tile.
#: The 23-digit codes are the mock's aliases of the LC-MOCK orders (tools/mcp_mock/fixtures/
#: lc-rsa-order-read.json): …0330 = LC-MOCK-0300 · …0331 = 0301 · …0334 = 0304 · …0335 = 0305 ·
#: …0336 = 0306.
INC031 = "wf_ams_inc_03_1"
C0300, C0301, C0304 = ("99001000000000000000330", "99001000000000000000331",
                       "99001000000000000000334")
C0305, C0306 = "99001000000000000000335", "99001000000000000000336"
#: the pixel size of a listed picture that names none (a desktop screenshot, TADS-67272)
DEFAULT_SIZE = (1919, 916)
#: the kind the vision read answers for each screen layout (``blank``: nothing to see)
SCREEN_DOC_TYPE = {"transfer": "transfer", "detail": "order_detail", "other": "other",
                   "blank": None}
INC031_IMAGES: dict[str, dict] = {
    "ck-thanh-cong-0301.png": {"screen": "transfer", "amount": "400.000 đ",
                               "paid_at": "10:04 04/11/2026",
                               "transaction_ref": "TF-MOCK-0301-2"},
    "qr-thanh-toan-0304.png": {"screen": "transfer", "amount": "198.000đ",
                               "paid_at": "12:06 01/11/2026",
                               "transaction_ref": "QR-MOCK-0304-1"},
    "ck-don-0300.png": {"screen": "transfer", "amount": "700.000 đ",
                        "paid_at": "09:04 04/11/2026", "transaction_ref": "TF-MOCK-0300-1"},
    "ck-don-0303.png": {"screen": "transfer", "amount": "350.000 đ",
                        "paid_at": "08:00 05/11/2026", "transaction_ref": "TF-MOCK-0303-1"},
    # #2266: transfers that print the order's own 23-digit code (R-25: no confirmation needed)
    "ck-ma-don-0330.png": {"screen": "transfer", "order_code": C0300,
                           "amount": "700.000 đ", "paid_at": "09:04 04/11/2026",
                           "transaction_ref": "TF-MOCK-0300-1"},
    "qr-ma-don-0334.png": {"screen": "transfer", "order_code": C0304,
                           "amount": "198.000đ", "paid_at": "12:06 01/11/2026",
                           "transaction_ref": "QR-MOCK-0304-1"},
    # R-7 kept: 4.999 đ off the order (and off its detail image) still matches; 5.001 does not
    "qr-lech-4999-0334.png": {"screen": "transfer", "order_code": C0304,
                              "amount": "202.999 đ", "paid_at": "12:06 01/11/2026",
                              "transaction_ref": "QR-MOCK-0304-1"},
    "qr-lech-5001-0334.png": {"screen": "transfer", "order_code": C0304,
                              "amount": "203.001 đ", "paid_at": "12:06 01/11/2026",
                              "transaction_ref": "QR-MOCK-0304-1"},
    # #2252 (amount rule): a transaction code on no order of RSA, 700.000 đ = the order's total
    "ck-sai-ma-0330.png": {"screen": "transfer", "order_code": C0300,
                           "amount": "700.000 đ", "paid_at": "09:04 04/11/2026",
                           "transaction_ref": "TF-MOCK-9999-1"},
    # #2252: the code TF-MOCK-0301-2 is the order's but 410.000 đ is 10.000 off every amount of
    # LC-MOCK-0301 (700.000 / 300.000 / 400.000) ⇒ amount_mismatch (its detail image agrees)
    "ck-lech-tien-0331.png": {"screen": "transfer", "order_code": C0301,
                              "amount": "410.000 đ", "paid_at": "10:04 04/11/2026",
                              "transaction_ref": "TF-MOCK-0301-2"},
    # #2158 (R-18) + #2266 (R-27): LC-MOCK-0301 paid by two transfers (300.000 + 400.000), each
    # picture printing the order's code; together they equal the detail image's «Tổng cộng»
    "ck-ma-don-0331-lan-1.png": {"screen": "transfer", "order_code": C0301,
                                 "amount": "300.000 đ", "paid_at": "10:03 04/11/2026",
                                 "transaction_ref": "TF-MOCK-0301-1"},
    "ck-ma-don-dung-0331.png": {"screen": "transfer", "order_code": C0301,
                                "amount": "400.000 đ", "paid_at": "10:04 04/11/2026",
                                "transaction_ref": "TF-MOCK-0301-2"},
    "ck-ma-don-khac-0301.png": {"screen": "transfer",
                                "order_code": "99001000000000000000999",
                                "amount": "400.000 đ", "paid_at": "10:04 04/11/2026",
                                "transaction_ref": "TF-MOCK-0301-2"},
    # #2175 (TADS-67115): an order paid by a wallet — the picture shows the wallet's own
    # transaction code (getPaymentHistory eWalletsOnline[].transactionId); a picture whose
    # "code" is the wallet's NAME (transactionVendor) is never a matched code
    "momo-ma-giao-dich-0305.png": {"screen": "transfer", "order_code": C0305,
                                   "amount": "184.000 đ", "paid_at": "10:05 06/11/2026",
                                   "transaction_ref": "EW-MOCK-0305-1"},
    "momo-ten-vi-0305.png": {"screen": "transfer", "order_code": C0305,
                             "amount": "184.000 đ", "paid_at": "10:05 06/11/2026",
                             "transaction_ref": "MoMo"},
    # #2217 → #2252 (TADS-67126 / TADS-67115): the picture's code is the wallet's own (the
    # payment gateway keeps none of it) and the OCR reads the wallet as «Ví MoMo» (the gateway
    # says «MoMo»): matched by AMOUNT alone (184.000 đ = total of LC-MOCK-0305); no wallet rule
    "momo-vi-khop-0305.png": {"screen": "transfer", "order_code": C0305, "wallet": "Ví MoMo",
                              "amount": "184.000 đ", "paid_at": "10:06 06/11/2026",
                              "transaction_ref": "MOMO-MOCK-0305-A"},
    # #2266 (R-27): 190.000 đ is 6.000 off the detail image (184.000 đ) and off RSA
    "momo-lech-tien-0305.png": {"screen": "transfer", "order_code": C0305, "wallet": "MoMo",
                                "amount": "190.000 đ", "paid_at": "10:06 06/11/2026",
                                "transaction_ref": "MOMO-MOCK-0305-D"},
    # #2231 (TADS-67150): a bank transfer whose code lives only on getPaymentHistory
    # transfers[] — PC-MOCK-0306 answers isConfirm 0 (a number) and must still be read; the
    # order (537.000 đ) is paid by that transfer (337.000 đ) + a QR (200.000 đ). PC-MOCK-0307's
    # history read fails (aegis 504) ⇒ the order is not looked up, never a mismatch
    "ck-isconfirm-0-0306.png": {"screen": "transfer", "order_code": C0306,
                                "amount": "337.000 đ", "paid_at": "09:03 07/11/2026",
                                "transaction_ref": "FT-MOCK-0306-1"},
    "qr-isconfirm-0306.png": {"screen": "transfer", "order_code": C0306,
                              "amount": "200.000 đ", "paid_at": "09:04 07/11/2026",
                              "transaction_ref": "QR-MOCK-0306-1"},
    "ck-lich-su-loi-0307.png": {"screen": "transfer", "amount": "410.000 đ",
                                "paid_at": "11:03 07/11/2026",
                                "transaction_ref": "FT-MOCK-0307-1"},
    # #2266 (R-26) / #2304 (R-31): the RSA Ecom «Chi tiết đơn hàng» screens — the order number
    # at the head of the screen (6–9 digits that END the order code) and «Tổng cộng»
    "chi-tiet-don-0330.png": {"screen": "detail", "order_number": "0000330",
                              "amount": "700.000 đ"},
    "chi-tiet-don-0331.png": {"screen": "detail", "order_number": "0000331",
                              "amount": "700.000 đ"},
    "chi-tiet-lech-tien-0331.png": {"screen": "detail", "order_number": "0000331",
                                    "amount": "410.000 đ"},
    "chi-tiet-don-0334.png": {"screen": "detail", "order_number": "0000334",
                              "amount": "198.000 đ"},
    "chi-tiet-don-0335.png": {"screen": "detail", "order_number": "0000335",
                              "amount": "184.000 đ"},
    "chi-tiet-don-0336.png": {"screen": "detail", "order_number": "0000336",
                              "amount": "537.000 đ"},
    "chi-tiet-lech-5000-0330.png": {"screen": "detail", "order_number": "000 0330",
                                    "amount": "705.000 đ"},   # 5.000 đ off: still ok
    "chi-tiet-sai-so-0330.png": {"screen": "detail", "order_number": "0000999",
                                 "amount": "700.000 đ"},      # ends no ticket order code
    # #2305: 5 digits read the same on the image and by the OCR — a sure read that is no
    # order number (6–9 digits, R-31(2)) ⇒ the detail number matches no code
    "chi-tiet-5-so-0330.png": {"screen": "detail", "order_number": "00330",
                               "amount": "700.000 đ"},
    "anh-khac-0330.png": {"screen": "other"},     # #2305: another screen ⇒ not counted
    # the E2E tickets (synthetic values): the transfer screen prints the order code split over
    # two lines (14 + 9 digits); its code is a transaction of LC-MOCK-0305, so the detail
    # picture decides these cases
    "e2e-ck-0305.png": {"screen": "transfer", "order_code": "99001000000000 000000335",
                        "content": "9900100000000 0000000335", "amount": "184.000đ",
                        "paid_at": "12:23 - 27/10/2026", "transaction_ref": "EW-MOCK-0305-1"},
    # TADS-67272: the order number has 8 digits and ends no ticket code, «Tổng cộng» differs
    "e2e-chi-tiet-8-so-0305.png": {"screen": "detail", "order_number": "51730264",
                                   "amount": "245,000 đ"},
    # TADS-67274: the image read says 0000335, the OCR text says «000033đ» (a digit lost, «đ»
    # added) ⇒ the two reads disagree ⇒ the Monitor looks at the picture
    "e2e-chi-tiet-doc-nham-0305.png": {"screen": "detail", "order_number": "0000335",
                                       "amount": "184,000 đ", "status": "Hoàn tất cọc",
                                       "ocr": {"order_number": "000033đ"},
                                       # R-5 (b): the tile re-read loses the same digit
                                       "tiles": {"order_number": "000033"}},
    # #2360 (document-image-read R-10): the image read 0000335 IS the end of the ticket code
    # …0335, so e2e-chi-tiet-doc-nham-0305.png is confirmed by the system and the order is paid.
    # A misread that ends NO ticket code (0000353) with the OCR disagreeing still goes to the
    # Monitor (golden e2e_detail_number_read_twice_differs_goes_to_the_monitor)
    "e2e-chi-tiet-doc-nham-khac-0305.png": {"screen": "detail", "order_number": "0000353",
                                            "amount": "184,000 đ", "status": "Hoàn tất cọc",
                                            "ocr": {"order_number": "000035đ"},
                                            # R-5 (a): the picture prints the order's 0000335
                                            "tiles": {"order_number": "0000335"}},
    # TADS-67274 when the OCR reads the number right ⇒ both reads agree ⇒ the order concludes
    "e2e-chi-tiet-0305.png": {"screen": "detail", "order_number": "0000335",
                              "amount": "184,000 đ", "status": "Hoàn tất cọc"},
    # #2368 (document-image-read R-14, TADS-67352 shape): the image read leaves the order code
    # EMPTY while the OCR text prints it after «Nội dung» (13 + 10 digits) and «Mã đơn hàng»
    # (14 + 9 digits) — both the same 23 digits ⇒ s02e takes it from that text
    "e2e-ck-ma-trong-0305.png": {"screen": "transfer", "amount": "184.000đ",
                                 "paid_at": "12:23 - 27/10/2026",
                                 "transaction_ref": "EW-MOCK-0305-1",
                                 "ocr": {"order_code": "99001000000000 000000335",
                                         "content": "9900100000000 0000000335"}},
    # TADS-67273: a shrunk picture (480 × 229 px) the OCR reads as «Trống (…)»
    "e2e-trong-0305.png": {"screen": "blank", "size": (480, 229)},
    # #2420 (TADS-67492 shape): a 1,57 MB photo aegis answers shrunk to JPEG (max_px 1600,
    # max_bytes 300000) — the same screens as ck-ma-don-0330.png / chi-tiet-don-0330.png, read
    # at the shrunk size (long edge 1600 ≥ 800: still not «small»)
    "ck-ma-don-lon-0330.jpg": {"screen": "transfer", "order_code": C0300,
                               "amount": "700.000 đ", "paid_at": "09:04 04/11/2026",
                               "transaction_ref": "TF-MOCK-0300-1", "size": (1600, 764)},
    "chi-tiet-don-lon-0330.jpg": {"screen": "detail", "order_number": "0000330",
                                  "amount": "700.000 đ", "size": (1600, 900)},
    # #2426 (TADS-67497 shape, synthetic): the «Chi tiết đơn hàng» screen under a popup — the
    # OCR and the first image read see only the popup (another screen, no number); the detail
    # re-read (``reread``) sees the number top-left (the end of …0335) and the amount, neither
    # in the OCR text ⇒ confirmed by the system (#2360); without the amount it stays «other»
    "chi-tiet-popup-0335.png": {"screen": "other", "reread": {
        "doc_type": "order_detail", "order_number": "0000335", "amount": "184.000 đ"}},
    "chi-tiet-popup-thieu-tien-0335.png": {"screen": "other", "reread": {
        "doc_type": "order_detail", "order_number": "0000335"}},
}


def _seen_by_ocr(f: dict) -> dict:
    """The entry as the OCR text shows it: the vision values, overridden by ``ocr``."""
    return {**f, **(f.get("ocr") or {})}


def transfer_screen(f: dict) -> str:
    """The OCR text of a bank / wallet «Chi Tiết Giao Dịch» screen (layout of the E2E ticket
    TADS-67272's transfer, synthetic shop / bank names)."""
    f = _seen_by_ocr(f)
    return ("12:31 Chi Tiết Giao Dịch THANH TOÁN NHÀ THUỐC MẪU "
            f"-{f.get('amount') or ''} Trạng thái: Thành công "
            f"Thời gian: {f.get('paid_at') or ''} Quá trình giao dịch "
            + (f"Mã giao dịch: {f['transaction_ref']} " if f.get("transaction_ref") else "")
            + "Tài khoản/thẻ: Ngân hàng Mẫu"
            + (f" Nội dung: {f['content']}" if f.get("content") else "")
            + (f" Mã đơn hàng: {f['order_code']}" if f.get("order_code") else "")
            + (f" Ví: {f['wallet']}" if f.get("wallet") else ""))


def detail_screen(f: dict) -> str:
    """The OCR text of the RSA Ecom «Chi tiết đơn hàng» screen (layout of the E2E tickets
    TADS-67272 / 67274): the order number first, beside the order status."""
    f = _seen_by_ocr(f)
    return (f"| {f.get('order_number') or ''} | {f.get('status') or 'Đang xử lý (đã đẩy đơn)'} "
            "| Giao hàng: Đã xác nhận | Đặt hàng thành công 17/11/2026 11:04:45 AM | "
            "Tên sản phẩm | Số lượng | Đơn giá | Thành tiền | Kho | Dự án | "
            f"Tổng cộng | {f.get('amount') or ''} | Tổng tiền ban đầu | {f.get('amount') or ''} "
            "| Kênh bán hàng | Web NT Mẫu | Phương thức thanh toán | Ví Mẫu")


#: TADS-67273: what the OCR answered on the shrunk picture
BLANK_SCREEN = "Trống (không có nội dung…)"
OTHER_SCREEN = "Ảnh chụp màn hình khác (mẫu)"


def _inc031_ocr_text(name: str) -> str | None:
    return ocr_text(INC031_IMAGES, name)


def ocr_text(images: dict[str, dict], name: str) -> str | None:
    """The text the OCR reads on one listed image (shared by the INC-03.x doubles)."""
    f = images.get(name)
    if f is None:
        return None
    screen = f.get("screen")
    if screen == "transfer":
        return transfer_screen(f)
    if screen == "detail":
        return detail_screen(f)
    return BLANK_SCREEN if screen == "blank" else OTHER_SCREEN


def _tile_seen(f: dict) -> dict:
    """The entry as the tile re-read sees it: the vision values, overridden by ``tiles``."""
    return {**f, **(f.get("tiles") or {})}


def tile_reads(images: dict[str, dict], name: str, fields: list[dict], raw: dict,
               candidates: list[str]) -> dict[str, list[str]]:
    """Source (b) of R-5 as the op gathers it (``_code_crosscheck.reread_codes``): only the
    code fields ``fields_to_reread`` picks (a value read, not one of the candidates); each
    reads on one tile what the entry's tiles see (:func:`_tile_seen`), nothing where they
    see none."""
    from services.runtime.operations._code_crosscheck import fields_to_reread

    seen = _tile_seen(images.get(name) or {})
    return {fd["name"]: [str(seen[fd["name"]])] if seen.get(fd["name"]) else []
            for fd in fields_to_reread(fields, raw, candidates)}


def vision_answer(images: dict[str, dict], name: str, fields: list[dict]) -> dict:
    """The RAW answer of the vision read (the model's tool input) on one picture: the declared
    fields' values of that entry, no quote (an image has no text to quote)."""
    f = images.get(name) or {}
    doc_type = f.get("doc_type", SCREEN_DOC_TYPE.get(f.get("screen")))
    data = {fd["name"]: (doc_type if fd["name"] == "doc_type" else f.get(fd["name"]))
            for fd in fields}
    return {"data": data, "evidence": {n: {"source_span": None} for n in data}}


def image_extraction(images: dict[str, dict], name: str, fields: list, cross_text,
                     candidates: list[str] | None = None) -> dict:
    """What the ``extract`` op returns for one picture (spec document-image-read R-1…R-4): the
    vision answer through the REAL deterministic checks — the field contract, then
    ``validate_extraction_result`` with ``cross_text`` (enum ∈ options, a ``cross_check``
    field found in the OCR text, the rest grounded in it) and, for a ``code`` field, the
    tile re-read (:func:`tile_reads`) + ``candidates`` (ocr-core-quality R-5) — plus the
    pixel size."""
    from services.api.config import settings
    from services.runtime.ai.eval.extraction_validation import validate_extraction_result
    from services.runtime.ai.extraction_contract import validate_field_config
    from services.runtime.operations.extract import _restore_and_derive_provenance

    clean = validate_field_config(fields, limits=settings)
    source = cross_text or ""
    raw = vision_answer(images, name, clean)
    known = list(candidates or [])
    out = validate_extraction_result(
        source, raw, clean, cross_text=cross_text, image_input=True,
        code_reads=tile_reads(images, name, clean, raw, known), code_candidates=known)
    width, height = (images.get(name) or {}).get("size", DEFAULT_SIZE)
    out = {**out, "image": {"width": width, "height": height}}
    return _restore_and_derive_provenance(out, redactor=None, token_map=None, source_text=source)


def image_model(images: dict[str, dict]):
    """The model double of ``s02d_image_fields`` (one picture per item, skill
    document_image_extract): it reads the step's OWN wiring — the image ref names the picture,
    ``cross_text`` must be the OCR text of that same picture — and answers through
    :func:`image_extraction`. #2426: also the detail re-read ``s02d4_detail_reread`` (same
    skill, same wiring); there the entry's ``reread`` values (what the second read sees on the
    picture) override the first read's."""
    def _model(vars_: dict, step: dict, spec: dict) -> dict:
        from services.runtime.executor import _resolve_value

        op = next(o for o in spec["operations"] if o["kind"] == "extract")
        sid = str(step["id"])
        assert sid.startswith(("s02d_image_fields", "s02d4_detail_reread")), step["id"]
        wired = _resolve_value(step["inputs"], vars_, fail_loud=True)
        name = str(wired["image"]["ref"]).rsplit("/", 1)[-1]
        assert " ".join(str(wired["cross_text"]).split()) == " ".join(
            (ocr_text(images, name) or "").split()), (name, wired["cross_text"])
        seen = images
        if sid.startswith("s02d4_detail_reread") and name in images:
            seen = {**images, name: {**images[name], **(images[name].get("reread") or {})}}
        # #2823 T-5c: source (c) as the op receives it — the step's own code_candidates
        return {"extraction": image_extraction(seen, name, op["params"]["fields"],
                                               wired["cross_text"],
                                               wired.get("code_candidates"))}
    return _model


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
    """The image read of ``s02d_image_fields`` on the INC-03.1 pictures."""
    kinds = {op["kind"] for op in spec["operations"]}
    assert "extract" in kinds, (step["id"], sorted(kinds))
    return image_model(INC031_IMAGES)(vars_, step, spec)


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
