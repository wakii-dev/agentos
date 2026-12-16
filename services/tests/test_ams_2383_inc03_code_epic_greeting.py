"""#2383 phần A — INC-03.1 2.11.0 / INC-03.2 2.10.0 (spec document-image-read R-15 / R-16 /
R-17; ams_w2_conclusions 1.27.0).

R-15 — the order code of a transfer the image read left EMPTY is found in the OCR text of the
same picture by its SHAPE (23 digits), whatever label the bank prints above or before it
(«Lời nhắn», «Tin nhắn», «Diễn giải», …), also when the bank wraps it over two lines. Failure
(#2368 label rule): a bank that prints the code under «Lời nhắn» / «Diễn giải» left the code
empty ⇒ ``transfer_unconfirmed`` ⇒ the reporter was asked needlessly. Root: R-14 took the code
only after a fixed label list. The shape rule (``run_long`` on each line, ``run_tail`` +
``run_head`` across two lines, ``code_strip`` removed, exactly 23 digits): a 15-digit account
number or a transaction code with letters is never a code; duplicates merge; when some found
codes are the ticket's (input ``codes``) only those count; ONE value ⇒ taken, 0 or ≥ 2 ⇒ empty;
a code read on the image is never replaced; a taken code on no ticket order ⇒ code_mismatch.

R-16 — the epic is data per use case: ams_w2_conclusions rows INC-03.1 / INC-03.2 carry
TADS-18205 and ``s06i_handoff`` hands ``epic`` from the conclusion row to WF-W1-02.

R-17 — the team comment is B's template, verbatim, lines joined by «\\n»; the sentences and the
sales channel «Web NT Long Châu» are data (``s06f.team_text``); «{assignee}» is the placeholder
WF-W1-02 1.38.0 fills with the tag of the assignee it set (phần B); INC-03.2 adds «- Voucher: …»
right after «- Mã đơn hàng: …». Only the decisions of ``team_ids`` (all paid: isPayment true).

The pack's OWN expressions on the overlay AND the finished pack, both workflows, pictures
through the REAL deterministic checks of the extract op (synthetic values). Each rule reverted
must fail.
"""
from __future__ import annotations

import copy
import json

import pytest

from services.tests._w2_inc031_doubles import detail_screen, image_extraction, transfer_screen
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
    _guard,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps

#: synthetic 23-digit codes (no real order)
CODE, CODE2 = "99001000000000006875008", "99001000000000006875009"
OTHER1, OTHER2 = "99001000000000001111111", "99001000000000002222222"
TXN = "EW-MOCK-2383-1"
ACCOUNT = "190312345678901"                     # 15-digit bank account number
LETTER_TXN = "FT26324ABC12345"                  # bank transaction code with letters
PACKS = [(path, wf) for path in (W2, W2_OVERLAY) for wf in WORKFLOWS]
VERSIONS = {"wf_ams_inc_03_1": "2.22.0", "wf_ams_inc_03_2": "2.21.0"}  # #3089 B1; #2823 T-13; #2823 T-5c; #2823; #2500; #2489; #2426 (detail re-read, partial); #2420 and #2415 bumped both again; #2367 (code in name)
EPIC = "TADS-18205"
#: the ticket decisions that hand W1-02 a PL (s06i guard) and that the team comment covers
PAID = {"wf_ams_inc_03_1": "paid", "wf_ams_inc_03_2": "paid_voucher_used"}


def _vision(**extra) -> dict:
    """What the image read answers on a transfer — no order code unless ``extra`` gives one."""
    return {"screen": "transfer", "amount": "184.000đ", "paid_at": "12:23 27/10/2026",
            "transaction_ref": TXN, **extra}


#: picture → (what the image read answers, the extra OCR lines under the screen's text)
PICTURES: dict[str, tuple[dict, list[str]]] = {
    "ck-loi-nhan-duoi-2383.png": (_vision(), ["Lời nhắn", CODE]),
    "ck-tin-nhan-2383.png": (_vision(), ["Tin nhắn: 99001000000000 006875008"]),
    "ck-dien-giai-2383.png": (_vision(), ["Diễn giải:", "9900.1000.0000.0000.6875.008"]),
    "ck-tach-2-dong-2383.png": (_vision(), ["Diễn giải: 99001000000000",
                                            "006875008 thanh toan don hang"]),
    "ck-stk-ma-gd-2383.png": (_vision(), [f"Số tài khoản: {ACCOUNT}", LETTER_TXN,
                                          "Lời nhắn: thanh toan don hang"]),
    "ck-stk-ma-gd-ma-don-2383.png": (_vision(), [f"Số tài khoản: {ACCOUNT}", LETTER_TXN,
                                                 "Lời nhắn", CODE]),
    "ck-hai-ma-khac-2383.png": (_vision(), [f"Lời nhắn: {OTHER1}", f"Diễn giải: {OTHER2}"]),
    "ck-mot-ma-khac-2383.png": (_vision(), [f"Lời nhắn: {OTHER1}"]),
    "ck-ma-ticket-va-ma-khac-2383.png": (_vision(), [f"Diễn giải: {OTHER1}",
                                                     f"Lời nhắn: {CODE}"]),
    "ck-da-doc-ma-2383.png": (_vision(order_code=CODE), [f"Mã đơn hàng: {CODE}",
                                                         f"Lời nhắn: {OTHER1}"]),
    "chi-tiet-2383.png": ({"screen": "detail", "order_number": "6875008",
                           "amount": "184,000 đ"}, []),
}
IMAGES = {name: vision for name, (vision, _lines) in PICTURES.items()}
LABELLED = ["ck-loi-nhan-duoi-2383.png", "ck-tin-nhan-2383.png", "ck-dien-giai-2383.png"]
SPLIT, ACC, ACC_CODE = ("ck-tach-2-dong-2383.png", "ck-stk-ma-gd-2383.png",
                        "ck-stk-ma-gd-ma-don-2383.png")
TWO_OTHER, ONE_OTHER, TICKET_AND_OTHER, READ = (
    "ck-hai-ma-khac-2383.png", "ck-mot-ma-khac-2383.png", "ck-ma-ticket-va-ma-khac-2383.png",
    "ck-da-doc-ma-2383.png")
DETAIL = "chi-tiet-2383.png"


def _ocr(name: str) -> str:
    vision, lines = PICTURES[name]
    if vision["screen"] == "detail":
        return detail_screen(vision)
    return "\n".join([transfer_screen(vision), *lines])


@pytest.fixture(params=PACKS, ids=[f"{p.parent.name}-{wf}" for p, wf in PACKS])
def pack(request) -> tuple[str, dict]:
    path, wf = request.param
    return wf, _wf_steps(path, wf)


def _with(step: dict, name: str, new: str) -> dict:
    step = copy.deepcopy(step)
    next(d for d in step["params"]["derivations"] if d["as"] == name)["expr"] = new
    return step


def _s02e(steps: dict, *files: str, step: dict | None = None, codes=(CODE,)) -> dict:
    """``s02e`` on the listed pictures; ``codes`` = the ticket's codes (s00b run_codes)."""
    fields = steps["s02d_image_fields"]["params"]["fields"]
    read = [{"file": f, "text": _ocr(f)} for f in files]
    ex = [{"extraction": image_extraction(IMAGES, f, fields, r["text"])}
          for f, r in zip(files, read)]
    return _derive(step or steps["s02e_image_rows"], {
        "read": read, "ex": ex, "not_read": [], "ocr_unread": [], "fetch_failed": [],
        "codes": list(codes)})


def _code(steps: dict, name: str, **kw) -> tuple[str, str]:
    img = _s02e(steps, name, **kw)["images"][0]
    return img["code"], img["code_source"]


def _s04i(steps: dict, *files: str, s02e: dict | None = None) -> dict:
    """``s02e`` → ``s04i`` for ONE ticket order CODE (total 184.000đ, paid), no confirmation."""
    rows = _s02e(steps, *files, step=s02e)
    order = {"orderCode": CODE, "found": 1, "not_found": 0, "error_text": "",
             "order_status": "x", "total_bill": 184000, "created_at": "", "payment_code": "P1",
             "order_is_payment": True, "h": None, "serials": [], "total_voucher": 0,
             "order_txns": [{"code": TXN, "amounts": [184000]}]}
    got = _derive(steps["s04i_order_facts"], {
        "orders": [order], "usable": rows["usable"], "details": rows["details"],
        "unusable": rows["unusable"], "unusable_count": rows["unusable_count"],
        "unconfirmed": rows["unconfirmed"], "confirmed_codes": [],
        "fetch_failed_count": rows["fetch_failed_count"], "multi": 0, "tolerance": 5000,
        "use_case": "x", "project": "TADS", "monitor": "m@mock.example",
        "pending": rows["pending"]})
    return {"rows": rows, "fact": got["facts"][0]}


# ── versions ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_versions_are_bumped_in_the_overlay_and_the_finished_pack(wf):
    finished = json.loads(W2.read_text("utf-8"))
    overlay = json.loads(W2_OVERLAY.read_text("utf-8"))
    assert next(w for w in finished["workflows"] if w["id"] == wf)["version"] == VERSIONS[wf]
    assert overlay["workflows"][wf]["version"] == VERSIONS[wf]
    tables = [next(t for t in p if t["name"] == "ams_w2_conclusions")
              for p in (finished["tables"], overlay["pack"]["tables"])]
    assert tables[0]["version"] == tables[1]["version"] == "1.58.0"  # 1.48.0: INC-24.1 assigned_after_push (#2536); 1.38.0: INC-21.1 cột pl_classify_only, kết luận không lỗi PL Data (#2515); 1.37.0: INC-06.1 carrier_mismatch / carrier_match + PL1.1 team shipment (#2499); 1.36.0: SR-22.1 order_read team rsa_offline (#2485); 1.35.0: INC-19.1 epic TADS-2778 (#2484); 1.34.0: SR-22.1 every conclusion + reply_* (#2132); 1.33.0: SR-24.01 orphan_book / book_has_transactions PL5.2 (#2377); 1.32.0: + SR-13.1 system_sent / need_info TADS / VADS (#2172); 1.31.0: SR-22.2 team rsa_offline (#2433); 1.30.0: INC-06.1 order_shipment_mismatch row removed (#2417); 1.29.0: INC-13.1 PL1.1 + epic TADS-1079 (#2416); 1.28.0: + INC-06.1 order_shipment_mismatch (#2414); 1.27.0: INC-03.x epic TADS-18205 (#2383); 1.26.0: ci (#2395)


# ── R-15: the code by its shape ──────────────────────────────────────────────

@pytest.mark.parametrize("name", LABELLED)
def test_a_code_under_or_after_any_label_is_taken(pack, name):
    _wf, steps = pack
    assert _code(steps, name) == (CODE, "ocr_extract")


@pytest.mark.parametrize("name", LABELLED)
def test_a_code_under_a_label_without_any_ticket_code_is_taken_too(pack, name):
    _wf, steps = pack
    assert _code(steps, name, codes=()) == (CODE, "ocr_extract")


def test_a_code_split_over_two_lines_is_joined(pack):
    _wf, steps = pack
    assert _code(steps, SPLIT) == (CODE, "ocr_extract")


def test_red_when_two_lines_are_not_joined(pack):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "run_head", "'(?!)'")
    assert _code(steps, SPLIT, step=off) == ("", "")


def test_an_account_number_and_a_lettered_transaction_code_are_never_a_code(pack):
    _wf, steps = pack
    assert _code(steps, ACC) == ("", "")
    assert _s04i(steps, ACC, DETAIL)["fact"]["state"] == "transfer_unconfirmed"
    # the same picture with the order code under «Lời nhắn»: the code, not the account
    assert _code(steps, ACC_CODE) == (CODE, "ocr_extract")


def test_two_codes_none_of_the_ticket_leave_the_code_empty(pack):
    _wf, steps = pack
    got = _s04i(steps, TWO_OTHER, DETAIL)
    assert (got["rows"]["images"][0]["code"], got["fact"]["state"]) == (
        "", "transfer_unconfirmed")


def test_one_code_not_of_the_ticket_is_taken_and_is_a_code_mismatch(pack):
    _wf, steps = pack
    got = _s04i(steps, ONE_OTHER, DETAIL)
    assert got["rows"]["images"][0]["code"] == OTHER1
    assert (got["fact"]["state"], got["fact"]["mismatch_field"]) == ("code_mismatch", "mã đơn")


def test_of_a_ticket_code_and_another_code_the_ticket_code_is_taken(pack):
    _wf, steps = pack
    got = _s04i(steps, TICKET_AND_OTHER, DETAIL)
    assert got["rows"]["images"][0]["code"] == CODE and got["fact"]["state"] == "ok"


def test_red_when_the_ticket_codes_are_not_preferred(pack):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "ticket_codes", "[]")
    assert _code(steps, TICKET_AND_OTHER, step=off) == ("", "")


def test_a_code_the_image_read_is_never_changed(pack):
    _wf, steps = pack
    rows = _s02e(steps, READ)
    assert rows["fields_raw"][0]["extracted"] == []
    assert (rows["images"][0]["code"], rows["images"][0]["code_source"]) == (CODE, "image")


def test_red_when_no_field_may_be_taken_from_the_ocr(pack):
    _wf, steps = pack
    off = _with(steps["s02e_image_rows"], "ocr_extract", "[]")
    for name in (*LABELLED, SPLIT):
        assert _code(steps, name, step=off) == ("", ""), name


# ── R-16: epic TADS-18205 from the conclusion row to WF-W1-02 ────────────────

def _rows(path) -> list[dict]:
    pack = json.loads(path.read_text("utf-8"))
    tables = pack["tables"] if path == W2 else pack["pack"]["tables"]
    return next(t for t in tables if t["name"] == "ams_w2_conclusions")["rows"]


def _epic_handed(steps: dict, wf: str, decision: str, rows: list[dict]) -> tuple[bool, str]:
    """The s06d lookup (use_case, project, conclusion) → the s06i guard + its epic input."""
    from services.runtime.executor import _resolve_value

    uc = "INC-03.1" if wf == "wf_ams_inc_03_1" else "INC-03.2"
    (row,) = [r for r in rows if (r["use_case"], r["project"], r["conclusion"]) == (
        uc, "TADS", decision)]
    lookup = steps["s06d_conclusion"]
    assert lookup["inputs"]["reference"] == "${table.ams_w2_conclusions}"
    assert lookup["params"]["right_on"] == ["use_case", "project", "conclusion"]
    vars_ = {"s06c_ticket_decision": {"decisions": [{"check_id": decision}]},
             "s06d_conclusion": {"rows_mapped": [{"pl": row["pl"], "epic": row["epic"]}]},
             "s06f_ticket_text": {"rows_derived": [{"stop_to_monitor": 0}]}, "pl": None}
    hand = steps["s06i_handoff"]["params"]["handoff_inputs"]
    epic = _resolve_value({"epic": hand["epic"]}, vars_, fail_loud=True)["epic"]
    return _guard(steps["s06i_handoff"]["guard"], vars_) is True, epic


@pytest.mark.parametrize("path", [W2, W2_OVERLAY], ids=["finished", "overlay"])
@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize("which", ["paid", "not_paid"])
def test_the_epic_of_the_use_case_is_handed_to_w1_02(path, wf, which):
    steps = _wf_steps(path, wf)
    decision = PAID[wf] if which == "paid" else "not_paid"
    assert _epic_handed(steps, wf, decision, _rows(path)) == (True, EPIC)


@pytest.mark.parametrize("path", [W2, W2_OVERLAY], ids=["finished", "overlay"])
def test_red_when_the_rows_carry_no_epic(path):
    rows = [{**r, "epic": ""} for r in _rows(path)]
    steps = _wf_steps(path, "wf_ams_inc_03_1")
    handed, epic = _epic_handed(steps, "wf_ams_inc_03_1", "paid", rows)
    assert handed is True and epic != EPIC and not epic


def test_only_the_inc03_rows_carry_the_epic():
    for path in (W2, W2_OVERLAY):
        epics = {(r["use_case"], r["conclusion"]) for r in _rows(path) if r["epic"] == EPIC}
        assert epics == {("INC-03.1", c) for c in ("paid", "not_paid", "mixed")} | {
            ("INC-03.2", c) for c in ("paid_voucher_used", "not_paid", "paid_voucher_unused",
                                      "mixed")}, path


# ── R-17: the team comment, verbatim ─────────────────────────────────────────

def _team(steps: dict, decision: str, codes: list[str], *, vouchers=None,
          step: dict | None = None) -> str:
    row = {"note_lines": [], "image_lines": [], "fields": [], "decision": decision,
           "decision_reason": "r", "reporter_name": "Nhân viên Mẫu", "reporter": "",
           "unusable_text": "", "fetch_failed_text": "", "unconfirmed_text": "",
           "sys_note": "", "requester_lines": [], "asks": [], "has_monitor": 1,
           "codes_phrase": "đơn " + ", ".join(codes), "bad_codes_text": "",
           "codes_text": ", ".join(codes)}
    if vouchers is not None:
        row["vouchers"] = vouchers
    return _derive(step or steps["s06f_ticket_text"], row)["team_comment"]


ONE_CODE = (
    "Dear anh/chị {assignee}, nhờ anh/chị kiểm tra giúp em trường hợp này\n"
    "- Kênh bán hàng: Web NT Long Châu\n"
    "- Mã đơn hàng: 99001000000000006875008\n"
    "- Hiện tượng: đơn thanh toán online (TTOL) đã thành công, RSA đã map tiền vào đơn nhưng "
    "đơn chưa đẩy sang shop.\n"
    "- Em đã đính kèm ảnh kiểm tra thanh toán trong ticket.\n"
    "Em cảm ơn.")
TWO_CODES = ONE_CODE.replace("99001000000000006875008",
                             "99001000000000006875008, 99001000000000006875009")
WITH_VOUCHER = ONE_CODE.replace(
    "- Mã đơn hàng: 99001000000000006875008\n",
    "- Mã đơn hàng: 99001000000000006875008\n"
    "- Voucher: VC-MOCK-1: đã sử dụng; VC-MOCK-2: chưa sử dụng\n")


def test_inc031_team_comment_is_the_template_with_one_and_two_codes():
    for path in (W2, W2_OVERLAY):
        steps = _wf_steps(path, "wf_ams_inc_03_1")
        assert _team(steps, "paid", [CODE]) == ONE_CODE
        assert _team(steps, "paid", [CODE, CODE2]) == TWO_CODES


@pytest.mark.parametrize("decision", ["paid_voucher_used", "paid_voucher_unused"])
def test_inc032_team_comment_has_the_voucher_line_after_the_codes(decision):
    vouchers = [{"orderCode": CODE, "serial": "VC-MOCK-1", "state": "used"},
                {"orderCode": CODE, "serial": "VC-MOCK-2", "state": "unused"}]
    for path in (W2, W2_OVERLAY):
        steps = _wf_steps(path, "wf_ams_inc_03_2")
        assert _team(steps, decision, [CODE], vouchers=vouchers) == WITH_VOUCHER
        assert _team(steps, decision, [CODE, CODE2], vouchers=[]) == TWO_CODES


def test_the_team_comment_is_only_for_the_paid_decisions(pack):
    wf, steps = pack
    data = {d["as"]: d["expr"] for d in steps["s06f_ticket_text"]["params"]["derivations"]}
    assert data["team_ids"] == ("['paid']" if wf == "wf_ams_inc_03_1"
                                else "['paid_voucher_used', 'paid_voucher_unused']")
    for decision in ("not_paid", "mixed", "needs_requester", "read_unconfirmed"):
        assert _team(steps, decision, [CODE], vouchers=[]) == "", decision


def test_the_channel_and_sentences_are_data_not_code(pack):
    _wf, steps = pack
    data = {d["as"]: d["expr"] for d in steps["s06f_ticket_text"]["params"]["derivations"]}
    assert "'channel': 'Web NT Long Châu'" in data["team_text"]
    assert "Web NT Long Châu" not in data["team_comment"]
    assert "{assignee}" in data["team_text"] and "{assignee}" not in data["team_comment"]


def test_red_when_the_template_data_changes(pack):
    wf, steps = pack
    step = steps["s06f_ticket_text"]
    expr = next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "team_text")
    off = _with(step, "team_text", expr.replace("Web NT Long Châu", "Web"))
    assert _team(steps, PAID[wf], [CODE], vouchers=[], step=off) != ONE_CODE


def test_red_when_the_voucher_line_is_dropped():
    steps = _wf_steps(W2, "wf_ams_inc_03_2")
    off = _with(steps["s06f_ticket_text"], "voucher_line", "''")
    got = _team(steps, "paid_voucher_used", [CODE], step=off,
                vouchers=[{"serial": "VC-MOCK-1", "state": "used"}])
    assert "- Voucher:" not in got and got == ONE_CODE


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_overlay_and_the_finished_pack_say_the_same(wf):
    names = {"s02e_image_rows": {"run_long", "run_tail", "run_head", "ticket_codes",
                                 "ocr_extract", "fields_raw"},
             "s06f_ticket_text": {"team_ids", "voucher_line", "team_text", "team_comment"}}
    for sid, want in names.items():
        exprs = [{d["as"]: d["expr"] for d in _wf_steps(p, wf)[sid]["params"]["derivations"]
                  if d["as"] in want} for p in (W2, W2_OVERLAY)]
        assert set(exprs[0]) == want and exprs[0] == exprs[1], (wf, sid)
    hands = [_wf_steps(p, wf)["s06i_handoff"]["params"]["handoff_inputs"] for p in (W2, W2_OVERLAY)]
    assert hands[0] == hands[1] and hands[0]["epic"] == "${s06d_conclusion.rows_mapped.0.epic?}"
