"""INC-12.4 on wf_ams_inc_12_2 1.3.4 (spec ams-inc-12-2-aegis Nháp 12 §Design.11, R-11…R-18).

The online branch (shop 30298, RSA Ecom) runs on the same workflow and the same aegis tool
(``ict-pis-portal-read`` ``findTransactionStatusByCode``, Monitor SSO); no tool, route or engine
change. What differs from INC-12.2, all in the workflow's own derivations:

* R-12 / §11.3: a code is INC-12.4 when its 5 first digits are 30298, or when the ticket names
  shop 30298 (title / description label, or the ``shop_code`` input) and no other shop. Codes of
  both branches, or shop 30298 + another shop with a code of another shop ⇒ ``mixed_branch`` ⇒
  AMS chooses (DD-2, AD-82).
* R-13: INC-12.4 needs only a pending image (no partner / KTHO image); the ask never names one.
* R-14: INC-12.4 status 1 or 2 ⇒ ict5 (PL ICT5 through ``ams_w3_conclusions``); no ICT2.1 any more.
  INC-12.2 status 1 stays «AMS chọn».
* R-15: an INC-12.4 pending image contradicts when it shows a final status, «Đã tạo» on a PIM 2 or
  «Đang xử lý» on a PIM 1 (per code).
* R-16 / R-17 / OQ-6: the note names PIM as the source and quotes the requester's «đã thu tiền»
  sentence when there is one (never required, 9+ digit runs masked, 160 chars).

Every rule runs through the step's real derivations (``column_derive`` / expression engine) or the
golden on the shared fake engine (hub path ``contract_view`` → ``drop_undeclared`` →
``validate_schema``, ``assert_no_system_fault``). Each mutation below turns a case red."""
from __future__ import annotations

import copy
import json
import random
import re
from pathlib import Path

import pytest

from services.runtime.workforce_seed import load_pack
from services.tests._w3_inc122_doubles import INC122, code, code124
from services.tests.test_ams_2579_inc122_aegis import GOLDEN, _derive, _pack, _pim, _run, _step, _wf

ROOT = Path(__file__).resolve().parents[2]

# ── s00b: the branch of each code (R-12, 8 combinations) ──────────────────────────────────────

def _gate(text: str = "", summary: str = "", shop_code=None) -> dict:
    row = {"summary": summary, "description": text, "attachments": [], "error": "", "typed_code": None,
           "handoff_parent": "", "monitor_email": "m@mock.example", "monitor_reassign": None,
           "shop_code": shop_code}
    return _derive(_step(_pack(), "s00b_ticket_facts"), row)

ONLINE, OTHER = code124("1240001"), code("1220001")

@pytest.mark.parametrize("codes, label_30298, other_shop, branches, mixed, ticket", [
    ([ONLINE], False, False, ["INC-12.4"], 0, "INC-12.4"),
    ([ONLINE], True, False, ["INC-12.4"], 0, "INC-12.4"),
    ([ONLINE], False, True, ["INC-12.4"], 0, "INC-12.4"),     # the code names the branch
    ([ONLINE], True, True, ["INC-12.4"], 0, "INC-12.4"),
    ([OTHER], False, False, ["INC-12.2"], 0, "INC-12.2"),
    ([OTHER], True, False, ["INC-12.4"], 0, "INC-12.4"),      # OW-13: shop 30298 on the ticket
    ([OTHER], False, True, ["INC-12.2"], 0, "INC-12.2"),
    ([OTHER], True, True, ["INC-12.2"], 1, "INC-12.2"),       # AD-82: two shops ⇒ AMS chọn
])
def test_each_code_gets_its_branch(codes, label_30298, other_shop, branches, mixed, ticket):
    text = ("Mã shop: 30298\n" if label_30298 else "") + ("Shop: 11201\n" if other_shop else "")
    text += "".join(f"||*Mã GD FRT*|{c}|\n" for c in codes)
    got = _gate(text)
    assert (got["branches"], got["mixed_branch"], got["ticket_branch"]) == (branches, mixed, ticket), got
    assert [i["branch"] for i in got["lookup_items"]] == branches

def test_codes_of_both_branches_are_mixed_and_the_shop_input_counts():
    got = _gate(f"{ONLINE}\n{OTHER}")
    assert got["branches"] == ["INC-12.4", "INC-12.2"] and got["mixed_branch"] == 1
    assert _gate(OTHER, shop_code="30298")["ticket_branch"] == "INC-12.4"
    assert _gate(OTHER, shop_code="30298\n")["ticket_branch"] == "INC-12.2"   # no trailing newline
    assert _gate(OTHER, shop_code="3029")["ticket_branch"] == "INC-12.2"
    # no code: the ticket's branch still follows the shop label (need_code asks the 12.4 way)
    assert (_gate("Shop 30298, chưa có mã")["ticket_branch"], _gate("chưa có mã")["ticket_branch"]) == (
        "INC-12.4", "INC-12.2")

def test_a_shop_label_needs_its_own_word_and_five_digits():
    for text in ("Mã shop: 302981", "đơn 30298 ở kho", "Shop: 3029", "workshop30298x"):
        assert _gate(text + "\n" + OTHER)["shop_labels"] == [], text
    for text in ("Mã shop: 30298", "mã shop 30298", "Cửa hàng #30298", "shop|30298", "[30298] Thu hộ"):
        assert _gate(text + "\n" + OTHER)["shop_labels"] == ["30298"], text

def _keywords_shop_rx() -> re.Pattern:
    """The shop-30298 alternative of the INC-12.4 keyword rows of W1 (ams_use_case_keywords)."""
    w1 = load_pack("ams-w1-ticket-coordination")
    rows = next(t for t in w1["tables"] if t["name"] == "ams_use_case_keywords")["rows"]
    pat = next(p for r in rows if r["use_case"] == "INC-12.4" for p in r["all_of"] if "30298(?![0-9])" in p)
    return re.compile(pat)

def test_the_shop_label_pattern_agrees_with_the_w1_keywords_on_a_seeded_corpus():
    """§Verification.4.2: the two places must not drift (labels only, not the code alternative)."""
    rng = random.Random(124)
    heads = ["Mã shop", "mã shop", "Ma shop", "mãshop", "Shop", "shop", "Cửa hàng", "cửa hàng", "cua hang",
             "Mã cửa hàng", "kho", "store", "SHOP"]
    seps = ["", " ", ": ", " | ", "*: ", " # ", " - ", ".", "_", "\t", " : "]
    shops = ["30298", "302981", "3029", "30299", "130298"]
    kw = _keywords_shop_rx()
    for _ in range(400):
        text = rng.choice(["", "Thu hộ ", "x"]) + rng.choice(heads) + rng.choice(seps) + rng.choice(shops)
        ours = _gate(text + "\n" + OTHER)["online_ticket"] == 1
        theirs = bool(kw.search(text)) and not re.search(r"30298[A-Za-z0-9_-]{17,27}", text)
        assert ours == theirs, text

# ── s00b: the requester's «đã thu tiền» sentence (OQ-6, R-16, R-17) ────────────────────────────

def test_the_paid_sentence_is_quoted_masked_and_cut_only_on_12_4():
    got = _gate(f"Mã shop: 30298\n{ONLINE}\nKhách đã thanh toán qua ví, SĐT 0123456789, mã 123456789012")
    assert got["paid_quote"] == "Khách đã thanh toán qua ví, SĐT ***, mã ***"
    assert _gate(f"{OTHER}\nKhách đã thanh toán qua ví")["paid_quote"] == ""           # 12.2: never
    assert _gate(f"{ONLINE}\nKhách chưa đã thanh toán")["paid_quote"] == ""             # negated
    assert _gate(f"{ONLINE}\nKhách không đã trừ tiền")["paid_quote"] == ""
    assert _gate(f"{ONLINE}\nGiao dịch treo")["paid_quote"] == ""
    long = _gate(f"{ONLINE}\n" + "x" * 70 + " khách đã thu tiền " + "y" * 200)["paid_quote"]
    assert 0 < len(long) <= 160 and "đã thu tiền" in long
    assert _gate(f"{ONLINE}\n{OTHER}\nkhách đã thu tiền")["paid_quote"] == ""          # mixed

@pytest.mark.parametrize("text, want", [
    # G8 P2 #1 (a): a phone written with two spaces between its groups
    ("khách đã thanh toán, sđt 0123  456  789 nhé", "khách đã thanh toán, sđt *** nhé"),
    # dots / dashes / one space / tab between groups
    ("khách đã trả tiền, tk 0123.456.789.012", "khách đã trả tiền, tk ***"),
    ("khách đã trả tiền, sđt 0123-456-789", "khách đã trả tiền, sđt ***"),
    ("khách đã trả tiền, sđt 0123\t456 789", "khách đã trả tiền, sđt ***"),
    # 8 digits stay (not a phone / account): the rule is ≥ 9
    ("khách đã trả tiền, mã 1234 5678", "khách đã trả tiền, mã 1234 5678"),
])
def test_every_9_digit_run_is_masked_whatever_the_separator(text, want):
    assert _gate(f"{ONLINE}\n{text}")["paid_quote"] == want

def test_the_window_never_cuts_a_number_in_half():
    """G8 P2 #1 (b): the line is masked BEFORE the 80 / 60 / 160 character windows are cut."""
    got = _gate(f"{ONLINE}\nkhách đã thanh toán qua ví " + "y" * 45 + " sđt 0123456789 cảm ơn")["paid_quote"]
    assert got.endswith("sđt *** cảm ơn") and not re.search(r"[0-9]", got), got   # 1.3.3: whole sentence
    long = _gate(f"{ONLINE}\n" + "x" * 150 + " 0123456789 khách đã thu tiền")["paid_quote"]
    assert not re.search(r"[0-9]", long) and "đã thu tiền" in long, long

_FADS_53102 = ("Khách đã thanh toán đủ tiền, SĐT liên hệ 0900 123 456, nhưng giao dịch vẫn Pending trên RSA Ecom. "
               "Nhờ kiểm tra.")

@pytest.mark.parametrize("text, want", [
    # 1.3.3 (CI FADS-53102): the 60-char tail window cut the sentence at «…Pending trên »
    (_FADS_53102, "Khách đã thanh toán đủ tiền, SĐT liên hệ ***, nhưng giao dịch vẫn Pending trên "
                  "màn giao dịch thu hộ online"),
    # the system name in the middle of the sentence, phone written without separators
    ("Khách đã thanh toán qua RSA, ví trừ tiền rồi, SĐT 0900123456 nhưng vẫn Pending",
     "Khách đã thanh toán qua màn giao dịch thu hộ online, ví trừ tiền rồi, SĐT *** nhưng vẫn Pending"),
    # any case / punctuation around the names; the tool name is dropped
    ("khách đã chuyển khoản, sđt 0900123456, xem trên (rsa) ecom, aegis báo lỗi",
     "khách đã chuyển khoản, sđt ***, xem trên (màn giao dịch thu hộ online) ecom, báo lỗi"),
])
def test_the_quote_keeps_the_whole_sentence_without_system_names(text, want):
    got = _gate(f"{ONLINE}\n{text}")["paid_quote"]
    assert got == want
    assert not re.search(r"[0-9]", got) and not re.search(r"(?i)\brsa\b|aegis", got), got

def test_a_sentence_over_160_chars_is_cut_on_a_word_with_an_ellipsis():
    text = "Khách đã thanh toán đủ tiền qua RSA " + "rất lâu rồi mà giao dịch vẫn đang treo " * 6 + "cảm ơn"
    got = _gate(f"{ONLINE}\n{text}")["paid_quote"]
    assert 100 < len(got) <= 160 and got.endswith("…"), got
    words = text.replace("RSA", "màn giao dịch thu hộ online").split(" ")
    assert got[:-1].split(" ") == words[:len(got[:-1].split(" "))], got   # whole words only
    assert not re.search(r"(?i)\brsa\b", got)

def _text(cid: str, is124: int, rows: list[dict], **kw) -> dict:
    """s06e_ticket_text's real derivations for one ticket (1.3.4 comment format, spec Nháp 13)."""
    row = {"check_id": cid, "rows": rows, "choose": [], "asks": [], "updated_text": "19/08/2026 14:52 (giờ theo PIM)",
           "total_codes": len(rows), "unqueried": [], "waiver_quote": "", "missing_text": "", "typed_note": "",
           "reporter_name": "nv.mau02", "evidence_ref": "minio://agentos/x.png",
           "evidence_filename": "inc122-check-run_x.png", "is124": is124,
           "ticket_branch": "INC-12.4" if is124 else "INC-12.2", "paid_quote": "", "images_ok": 1, "image_failed": 0}
    row.update(kw)
    return _derive(_step(_pack(), "s06e_ticket_text"), row)

def _row(code_: str, status: str, result: str, branch: str = "INC-12.4", service: str = "Điện Lực Miền Nam") -> dict:
    return {"code": code_, "branch": branch, "type": "Thu hộ (5)", "service": service, "status": status,
            "provider": "P", "updated": "19/08/2026 14:52 (giờ theo PIM)", "result": result}

_TABLE_HEAD = "||Mã giao dịch||Dịch vụ||Trạng thái trên PIM||Cập nhật gần nhất (giờ PIM)||Kết quả||"
_SRC = "- Trạng thái giao dịch trên PIM «Quản lý tình trạng đơn hàng», đọc lúc chạy bằng phiên Monitor."

def test_the_12_4_ict5_comment_of_fads_53102_follows_the_new_format():
    """Owner item 125 (e3298): the example of tmp format, character for character."""
    quote = _gate(f"{ONLINE}\n{_FADS_53102}")["paid_quote"]
    tx = "3029822914070555941787125742351"
    note = _text("ict5", 1, [_row(tx, "Đang xử lý (2)", "Khớp luật ICT5")], paid_quote=quote)["ticket_note"]
    assert note == "\n\n".join([
        "*Kết quả:* Giao dịch thu hộ đang chờ xử lý trên PIM, chuyển ICT5 kiểm tra.",
        "\n".join(["*Đã kiểm:*", _SRC, "- Ảnh trạng thái pending requester gửi: đạt.",
                   '- Requester ghi: "Khách đã thanh toán đủ tiền, SĐT liên hệ ∗∗∗, nhưng giao dịch vẫn Pending '
                   'trên màn giao dịch thu hộ online."']),
        _TABLE_HEAD + f"\n|{tx}|Điện Lực Miền Nam|Đang xử lý (2)|19/08/2026 14:52|Chờ ICT5 xử lý|",
        "*Kết luận:* Nhờ anh/chị ICT5 kiểm tra lại trạng thái mới nhất trên hệ thống trước khi xử lý. "
        "Ảnh bằng chứng đính kèm ticket."]), note
    assert "0900" not in note and not re.search(r"(?i)\brsa\b|aegis|nhánh|khớp luật", note), note

def test_the_12_2_ict5_comment_uses_the_same_format():
    note = _text("ict5", 0, [_row(OTHER, "Đang xử lý (2)", "Khớp luật ICT5", "INC-12.2")],
                 waiver_quote="chưa có mã GD NCC nên KTHO không check được")["ticket_note"]
    parts = note.split("\n\n")
    assert parts[0] == "*Kết quả:* Giao dịch thu hộ đang chờ xử lý trên PIM, chuyển ICT5 kiểm tra."
    assert parts[1].split("\n") == ["*Đã kiểm:*", _SRC,
                                    "- Ảnh requester gửi (trạng thái pending, check với đối tác hoặc xác nhận KTHO): đạt.",
                                    '- Ticket ghi: "chưa có mã GD NCC nên KTHO không check được"']
    assert parts[2] == _TABLE_HEAD + f"\n|{OTHER}|Điện Lực Miền Nam|Đang xử lý (2)|19/08/2026 14:52|Chờ ICT5 xử lý|"
    assert parts[3].startswith("*Kết luận:* Nhờ anh/chị ICT5 kiểm tra lại") and len(parts) == 4

def test_the_ask_to_the_requester_uses_the_same_format_through_w1_04():
    ask = "thiếu ảnh trạng thái giao dịch đang pending (màn giao dịch thu hộ online / PIM, thấy mã giao dịch)"
    got = _text("need_info", 1, [_row(ONLINE, "Đang xử lý (2)", "Khớp luật ICT5")], images_ok=0, asks=[ask])
    assert got["ticket_note"] == ""                                       # W1-02 only on ict5 / ams_choose
    parts = got["reply_body"].split("\n\n")
    assert parts[0] == "Dear anh/chị [~nv.mau02],"
    assert parts[1] == "*Kết quả:* Chưa kết luận được giao dịch thu hộ vì ảnh trên ticket còn thiếu."
    assert parts[2].split("\n") == ["*Đã kiểm:*", _SRC, "- Ảnh trạng thái pending requester gửi: chưa đạt."]
    assert parts[3].startswith(_TABLE_HEAD + "\n|" + ONLINE + "|")
    assert parts[4].split("\n") == ["*Kết luận:* Còn thiếu hoặc chưa đúng:", "- " + ask,
                                    "Nhờ anh/chị bổ sung hoặc gửi lại theo từng mục ở trên (ảnh JPG/PNG, dưới 3 MB) "
                                    "rồi phản hồi trên ticket. Ảnh bằng chứng đính kèm ticket."]
    # the structured reply (result / cause / action) is unchanged and still sent
    assert got["reply_result"] == "Chưa kết luận được giao dịch thu hộ vì ảnh trên ticket còn thiếu."
    assert got["reply_cause"] == "Còn thiếu hoặc chưa đúng:\n- " + ask
    hi = _step(_pack(), "s06f_reply_handoff")["params"]["handoff_inputs"]
    assert hi["reply_body"] == "${s06e_ticket_text.rows_derived.0.reply_body}" and hi["keep_status"] is True

def test_ams_choose_need_code_and_not_matched_change_only_the_result_and_conclusion():
    choose = _text("ams_choose", 0, [_row(OTHER, "Đã tạo (1)", "Cần chọn hướng xử lý", "INC-12.2")],
                   choose=["thông tin trên ticket khác dữ liệu tra cứu PIS"])["ticket_note"].split("\n\n")
    assert choose[0] == "*Kết quả:* Quy trình chưa tự kết luận được giao dịch thu hộ, cần chọn hướng xử lý."
    assert choose[3].startswith("*Kết luận:* Cần chọn hướng xử lý vì: thông tin trên ticket khác dữ liệu tra cứu PIS. "
                                "Nhờ anh/chị kiểm tra lại trạng thái mới nhất")
    empty = _text("ams_choose", 1, [_row(ONLINE, "chưa lấy được thông tin giao dịch từ dữ liệu tra cứu PIS",
                                         "Cần chọn hướng xử lý")])["ticket_note"]
    assert empty.startswith("*Kết quả:* Chưa lấy được thông tin giao dịch trên PIM, nhờ kiểm tra thêm.")
    code_ = _text("need_code", 1, [], missing_text="mã giao dịch thu hộ FRT")["reply_body"].split("\n\n")
    assert code_[1:] == ["*Kết quả:* Chưa kiểm tra được giao dịch vì ticket chưa có mã giao dịch thu hộ FRT.",
                         "*Đã kiểm:*\n- Mô tả ticket; chưa tra PIM vì ticket chưa đủ thông tin.",
                         "*Kết luận:* Để kiểm tra giao dịch thu hộ treo cần mã giao dịch FRT và ảnh trạng thái giao "
                         "dịch đang pending. Nhờ anh/chị bổ sung mã giao dịch thu hộ FRT vào mô tả ticket."]
    end = _text("not_matched", 0, [_row(OTHER, "Hoàn tất (3)", "Trạng thái kết thúc", "INC-12.2")])["reply_body"]
    assert "*Kết quả:* Giao dịch thu hộ đã ở trạng thái kết thúc trên PIM" in end
    assert f"|{OTHER}|Điện Lực Miền Nam|Hoàn tất (3)|19/08/2026 14:52|Trạng thái kết thúc|" in end

def _no_mask(pack: dict) -> dict:
    """Mutation (R-17): the quote is cut from the line as it is, without the 9+ digit mask."""
    d = next(x for x in _step(pack, "s00b_ticket_facts")["params"]["derivations"] if x["as"] == "paid_quote")
    i = d["expr"].index("for mk in [") + len("for mk in [")
    j = d["expr"].rindex("]][0]")
    d["expr"] = d["expr"][:i] + "ln" + d["expr"][j:]
    return pack

def test_without_the_mask_the_phone_reaches_the_quote():
    step = _step(_no_mask(copy.deepcopy(_pack())), "s00b_ticket_facts")
    row = {"summary": "", "description": f"{ONLINE}\nkhách đã thanh toán, SĐT 0123456789", "attachments": [],
           "error": "", "typed_code": None, "handoff_parent": "", "monitor_email": "m@mock.example",
           "monitor_reassign": None, "shop_code": None}
    assert "0123456789" in _derive(step, row)["paid_quote"]

def test_without_the_mask_the_golden_is_red(tmp_path, monkeypatch):
    code_, _, _ = _run(tmp_path, monkeypatch, _subset(tmp_path, {"c124_ict5_paid_quote"}), _no_mask(copy.deepcopy(_pack())))
    assert code_ == 1

# ── s04b: per-code results (R-14) ────────────────────────────────────────────────────────────

def _item(tx: str, status=2, typ=5) -> dict:
    return {"transactionCode": tx, "internalReferenceCode": "PM-MOCK", "partnerTransactionCode": "NCC",
            "transactionType": typ, "transactionStatus": status, "sku": "S", "skuName": "Thu hộ",
            "providerCode": "P", "shopCode": "30298", "creationTime": "18/11/2026 09:00:00",
            "lastModificationTime": "18/11/2026 10:10:30", "internalReferenceSystem": "RSA"}

@pytest.mark.parametrize("branch, status, typ, result", [
    ("INC-12.4", 2, 5, "ict5"), ("INC-12.4", 1, 5, "ict5"), ("INC-12.4", 3, 5, "not_matched"),
    ("INC-12.4", 9, 5, "not_matched"), ("INC-12.4", 5, 5, "ams_choose"), ("INC-12.4", 13, 5, "ams_choose"),
    ("INC-12.4", 2, 3, "ams_choose"), ("INC-12.2", 1, 5, "ams_choose"), ("INC-12.2", 2, 5, "ict5"),
])
def test_status_1_is_ict5_only_on_the_online_branch(branch, status, typ, result):
    got = _pim([{"totalCount": 1, "items": [_item(ONLINE, status, typ)]}], [ONLINE], branch=branch)[0]
    assert (got["result"], got["branch"]) == (result, branch), got
    assert "30298" not in got["why"]

# ── s04c: images, asks, contradiction (R-13, R-15) ────────────────────────────────────────────

def _facts(status: list[int], images: list[dict], branch: str = "INC-12.4", claim: str = "",
           waiver: str = "") -> dict:
    codes = [code124(f"124000{k + 1}") if branch == "INC-12.4" else code(f"122000{k + 1}")
             for k in range(len(status))]
    res = [{"code": c, "result": "ict5", "status": s, "status_text": f"x ({s})", "why": "", "branch": branch,
            "type_text": "Thu hộ (5)", "service": "S", "provider": "P", "updated": "u"}
           for c, s in zip(codes, status)]
    imgs = [{"file": f"i{k}.png", "kind": i.get("kind", "pending_status"), "code_ok": True,
             "code": codes[i.get("of", 0)], "code_match": "full", "label": i.get("label", ""),
             "is_partner": i.get("is_partner", "unknown"), "result": i.get("result", "")}
            for k, i in enumerate(images)]
    row = {"ticket_read": 1, "ticket_error": "", "ready": 1, "lookup": 1, "has_monitor": 1, "reassign": 0,
           "codes": codes, "total_codes": len(codes), "unqueried": [], "mixed_branch": 0,
           "ticket_branch": branch, "missing_text": "", "typed_note": "", "waiver_quote": waiver,
           "text_claim": claim, "images_over": 0, "not_read": [], "images": imgs, "unusable": [],
           "fetch_failed_count": 0, "results": res, "error_count": 0, "error_text": "", "use_case": branch,
           "project": "FADS"}
    return _derive(_step(_pack(), "s04c_facts"), row)

def test_the_online_branch_needs_only_a_pending_image():
    assert _facts([2], [{"label": "Đang xử lý"}])["state"] == "ict5"
    assert _facts([2], [{"label": "Đang xử lý"}], branch="INC-12.2")["state"] == "need_info"   # 12.2 kept
    got = _facts([2], [{"kind": "other"}])
    assert got["state"] == "need_info" and len(got["asks"]) == 1
    assert "đối tác" not in got["asks"][0] and "KTHO" not in got["asks"][0]

@pytest.mark.parametrize("status, label, state", [
    ([1], "Đã tạo", "ict5"), ([2], "Đang xử lý", "ict5"), ([1], "Chưa hoàn tất", "ict5"),
    ([2], "Pending", "ict5"), ([2], "Đã tạo", "ams_choose"), ([1], "Đang xử lý", "ams_choose"),
    ([1], "Hoàn tất", "ams_choose"), ([2], "Thất bại", "ams_choose"),
])
def test_an_online_pending_image_contradicts_per_code(status, label, state):
    assert _facts(status, [{"label": label}])["state"] == state

def test_two_online_codes_status_1_and_2_each_judged_on_its_own_image():
    ok = _facts([1, 2], [{"label": "Đã tạo", "of": 0}, {"label": "Đang xử lý", "of": 1}])
    assert ok["state"] == "ict5" and ok["contradiction"] == 0
    bad = _facts([1, 2], [{"label": "Đang xử lý", "of": 0}, {"label": "Đang xử lý", "of": 1}])
    assert bad["state"] == "ams_choose"

def test_the_ticket_text_created_claim_contradicts_only_when_every_online_code_is_2():
    assert _facts([1], [{"label": "Đã tạo"}], claim="created")["state"] == "ict5"
    assert _facts([2], [{"label": "Đang xử lý"}], claim="created")["state"] == "ams_choose"
    assert _facts([2], [{"label": "Đang xử lý"}, {"kind": "partner_check", "is_partner": "yes",
                                                  "result": "ok"}], branch="INC-12.2",
                  claim="created")["state"] == "ams_choose"

# ── the golden, mutations (§Verification.4.2) ────────────────────────────────────────────────

def _subset(tmp_path, ids: set[str]) -> Path:
    lines = GOLDEN.read_text("utf-8").splitlines()
    keep = [lines[0]] + [ln for ln in lines[1:] if json.loads(ln)["id"] in ids]
    assert len(keep) == 1 + len(ids), sorted(ids)
    out = tmp_path / "subset.jsonl"
    out.write_text("\n".join(keep) + "\n", encoding="utf-8")
    return out

C124 = {json.loads(ln)["id"] for ln in GOLDEN.read_text("utf-8").splitlines()[1:]
        if json.loads(ln)["id"].startswith("c124_")}

def test_the_golden_has_every_case_of_the_spec():
    want = {"c124_ict5_status_2", "c124_ict5_status_1", "c124_ict5_shop_on_ticket", "c124_ict5_paid_quote",
            "c124_ict5_two_codes_1_and_2", "c124_need_code_shop_only", "c124_need_info_no_pending",
            "c124_not_matched_status_3", "c124_choose_status_5", "c124_choose_type_not_thu_ho",
            "c124_choose_empty", "c124_choose_contradiction_image", "c124_choose_mixed_branch",
            "c124_choose_two_shops", "c124_lookup_error_403"}
    ids = [json.loads(ln)["id"] for ln in GOLDEN.read_text("utf-8").splitlines()[1:]]
    assert want <= C124 and "c122_choose_online_30298" not in ids
    assert {"c122_choose_status_1", "c122_need_info_no_partner"} <= set(ids)

def _mutated(pack: dict, step: str, name: str, old: str, new: str) -> dict:
    d = next(x for x in _step(pack, step)["params"]["derivations"] if x["as"] == name)
    assert d["expr"].count(old) == 1, (step, name, old)
    d["expr"] = d["expr"].replace(old, new)
    return pack

MUTATIONS = {
    "drop_shop_label": ("s00b_ticket_facts", "branches",
                        " or (col['online_ticket'] == 1 and col['other_shop'] == 0)", "",
                        "c124_ict5_shop_on_ticket"),
    "partner_image_on_12_4": ("s04c_facts", "images_ok", "col['is124'] == 1 or ", "",
                              "c124_ict5_status_2"),
    "status_1_of_12_4_to_choose": ("s04b_pis_facts", "code_results",
                                   " or (t['status'] == 1 and br == 'INC-12.4')", "", "c124_ict5_status_1"),
    "status_1_of_12_2_to_ict5": ("s04b_pis_facts", "code_results",
                                 " or (t['status'] == 1 and br == 'INC-12.4')", " or t['status'] == 1",
                                 "c122_choose_status_1"),
    "drop_pim_source_line": ("s06e_ticket_text", "src_line", " PIM «Quản lý tình trạng đơn hàng»", "",
                             "c124_ict5_status_2"),
    "drop_mixed_branch": ("s04c_facts", "state", "col['mixed_branch'] == 1 or ", "", "c124_choose_two_shops"),
}

@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_each_rule_of_12_4_is_load_bearing(tmp_path, monkeypatch, name):
    step, der, old, new, case = MUTATIONS[name]
    pack = _mutated(copy.deepcopy(_pack()), step, der, old, new)
    code_, scores, _ = _run(tmp_path, monkeypatch, _subset(tmp_path, {case}), pack)
    assert code_ == 1, (name, scores["metrics"])

def test_without_the_12_4_conclusion_row_the_online_ict5_hands_nothing_off(tmp_path, monkeypatch):
    pack = copy.deepcopy(_pack())
    table = next(t for t in pack["tables"] if t["name"] == "ams_w3_conclusions")
    table["rows"] = [r for r in table["rows"] if r["use_case"] != "INC-12.4"]
    code_, _, _ = _run(tmp_path, monkeypatch, _subset(tmp_path, {"c124_ict5_status_2"}), pack)
    assert code_ == 1

def test_the_online_runs_hand_off_once_and_carry_pim_as_source(tmp_path, monkeypatch):
    code_, _, _ = _run(tmp_path, monkeypatch, _subset(tmp_path, C124))
    assert code_ == 0
    for line in (tmp_path / "out" / "results.jsonl").read_text("utf-8").splitlines():
        res = json.loads(line)
        steps = {s["step_id"]: s["status"] for s in res["run"]["steps"]}
        sent = [s for s in ("s06f_reply_handoff", "s06g_handoff") if steps.get(s) == "succeeded"]
        assert len(sent) == (0 if res["run"]["status"] == "degraded" else 1), res["id"]
        blob = json.dumps(res, ensure_ascii=False)
        assert "ICT2.1" not in blob and "ict2_1" not in blob, res["id"]
        derived = {k: v for k, v in (res["run"].get("outputs") or {}).items()
                   if k not in ("s00a_jira_get_issue", "ib_get_issue")}   # the ticket read itself
        assert "0123456789" not in json.dumps(derived, ensure_ascii=False), res["id"]

# ── the pack (R-18, AD-83, AD-85) ────────────────────────────────────────────────────────────

def test_the_pack_keeps_one_tool_and_drops_the_12_4_placeholder():
    pack, wf = _pack(), _wf()
    assert wf["version"] == "1.4.1"  # 1.4.1 #2783: rerouted run ends reviewed — no W1-02 fallback card
    text = json.dumps(wf, ensure_ascii=False)
    for gone in ("chưa xử lý tự động", "ICT2.1", "ict2_1", "has_online"):
        assert gone not in text, gone
    tools = [s["id"] for s in wf["definition"]["steps"] if s["skill_ref"]["skill_id"].startswith("mcp_")]
    assert tools == ["s00a_jira_get_issue", "ib_get_issue", "s02a_jira_get_attachment",
                     "s04a_find_transaction_status_by_code"]
    read = _step(pack, "s04a_find_transaction_status_by_code")
    assert read["for_each"]["actor_from"] == "${txn.monitor_email}" and read["params"] == {"keyword": "${txn.code}"}
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == "ict-pis-portal-read")
    assert server["allow_tools"] == ["findTransactionStatusByCode"]
    table = next(t for t in pack["tables"] if t["name"] == "ams_w3_conclusions")
    assert table["version"] == "1.3.0"
    assert {"use_case": "INC-12.4", "project": "FADS", "conclusion": "ict5", "pl": "ICT5", "in_masterdata": True,
            "labels": [], "requester_action": ""} in table["rows"]
    assert _step(pack, "s04c_facts")["inputs"]["rows"][0]["use_case"] == "${s00b_ticket_facts.rows_derived.0.ticket_branch}"

SOURCE_NOTE = ("Nguồn: PIM «Quản lý tình trạng đơn hàng», đọc lúc chạy bằng phiên Monitor, không phải ảnh chụp màn hình; "
               "không có thông tin khách, số hợp đồng, số tiền.")

def test_the_evidence_image_and_the_note_name_pim_as_the_source():
    """R-16 / §11.5, 1.3.4 (spec Nháp 13): both branches' image carries one short source line: PIM, read at run
    time, not a screenshot. pack_lint forbids «rsa» on evidence images and ticket notes, «aegis» in the note."""
    step = _step(_pack(), "s06d_evidence")
    assert step["inputs"]["title"] == "${s04c_facts.rows_derived.0.image_title}"
    assert step["inputs"]["source_note"] == "${s04c_facts.rows_derived.0.source_note}"
    assert [i["from"] for i in step["params"]["info"]] == ["reason", "images", "pl"]   # as 1.0.1
    on = _facts([2], [{"label": "Đang xử lý"}])
    assert on["image_title"].startswith("INC-12.4") and on["source_note"] == SOURCE_NOTE
    off = _facts([2], [{"label": "Đang xử lý"}, {"kind": "partner_check", "is_partner": "yes", "result": "ok"}],
                 branch="INC-12.2")
    assert off["source_note"] == SOURCE_NOTE and off["image_title"].startswith("INC-12.2")
    assert not re.search(r"(?i)\brsa\b|aegis", on["source_note"] + " ".join(on["asks"]))

def test_w1_rows_of_12_2_and_12_4_are_equal():
    w1 = load_pack("ams-w1-ticket-coordination")
    tables = {t["name"]: t for t in w1["tables"]}
    for name in ("ams_use_case_routes", "ams_use_case_fields"):
        rows = {r["use_case"]: r for r in tables[name]["rows"] if r["use_case"] in ("INC-12.2", "INC-12.4")}
        assert {k: v for k, v in rows["INC-12.4"].items() if k != "use_case"} == {
            k: v for k, v in rows["INC-12.2"].items() if k != "use_case"}, name
    assert INC122 in next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_01"
                          for s in w["definition"]["steps"] if s["id"] == "s07c_action")["params"]["allowed_targets"]

def test_the_shop_code_input_is_used_and_documented():
    shop = next(i for i in _wf()["definition"]["inputs"] if i["name"] == "shop_code")
    assert "không dùng" not in shop["note"] and "30298" in shop["note"]
    assert _step(_pack(), "s00b_ticket_facts")["inputs"]["rows"][0]["shop_code"] == "${shop_code?}"

# ── §Verification.4.2: the note at 5 codes + a long quote; W1-01 routing of the label case ─────

def test_the_note_of_five_online_codes_and_a_long_quote_stays_under_3900():
    rows = [{"code": code124(f"124000{k}"), "branch": "INC-12.4", "type": "Thu hộ (5)",
             "service": ("Thu hộ hóa đơn |*[~x]{color}! " * 12)[:220], "status": "Đã tạo (1)", "provider": "P",
             "updated": "18/11/2026 10:10 (giờ theo PIM)", "result": "Khớp luật ICT5"} for k in range(1, 6)]
    quote = _gate(f"{ONLINE}\n" + "Ghi chú dài " * 8 + "khách đã thanh toán đủ tiền " + "z" * 200)["paid_quote"]
    assert 100 < len(quote) <= 160
    note = _text("ict5", 1, rows, paid_quote=quote, total_codes=5)["ticket_note"]
    assert 0 < len(note) <= 3900, len(note)
    lines = note.split("\n")
    assert lines[0] == "*Kết quả:* Giao dịch thu hộ đang chờ xử lý trên PIM, chuyển ICT5 kiểm tra."
    assert sum(1 for ln in lines if ln.startswith("|30298")) == 5
    assert any(ln.startswith('- Requester ghi: "') for ln in lines)
    assert lines[-1].startswith("*Kết luận:* Nhờ anh/chị ICT5 kiểm tra lại") and lines[-1].endswith(
        "Ảnh bằng chứng đính kèm ticket.")
    for ln in lines:
        if ln.startswith("|30298"):
            assert ln.count("|") == 6 and ln.endswith("|Chờ ICT5 xử lý|"), ln     # 5 cells, never broken

def test_w1_01_routes_a_shop_30298_label_with_another_shops_code_to_this_workflow():
    from services.tests.test_s1_w1_pack import _table, _w1_01_route

    w1 = load_pack("ams-w1-ticket-coordination")
    rules = _table(w1, "ams_use_case_keywords")
    routes = {r["use_case"]: r["workflow_id"] for r in _table(w1, "ams_use_case_routes")}
    title = f"Mã shop: 30298. Giao dịch thu hộ đang xử lý, mã giao dịch {OTHER}"
    assert _w1_01_route(title, rules) == "INC-12.4"
    assert routes[_w1_01_route(title, rules)] == INC122
    assert _gate(title)["branches"] == ["INC-12.4"] and _gate(title)["mixed_branch"] == 0
