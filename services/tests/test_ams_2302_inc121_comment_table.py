"""#2302 AD-70 / T-12 — wf_ams_inc_12_1 2.1.7: the conclusion comment is a TABLE (owner chat
02/12 item 111, spec ams-inc-12-1-aegis).

Only the comment text changed. The shipped ``s06e_ticket_text`` runs through the real
``derive_column`` on synthetic rows, then through the real W1-02 ``s02e_transform`` (note_text +
ticket_note_block, cut at 4.000) or W1-04 ``s01b_reply_check``. Locked here:

* the Jira table shape ``||Mục||Kết quả||`` / ``|key|value|``; a cell never breaks it (``|``, newline);
* ≤ 10 provider-transaction rows, the rest folded into «… và M giao dịch khác» (Đang xử lý first);
* a «Kết luận:» line on every outcome, still there after W1-02's 4.000-char cut;
* no internal «luật PL …» sentence; a transaction code shows only as «…<7 last digits>»;
* ``pack_lint`` ticket_note clean; ICT5 ⇒ W1-02 ``skip_narrative`` true, W1-04 ⇒ ``reply_body``.
Red when reverted: each mutation below breaks at least one check. Every code is synthetic.
"""
from __future__ import annotations

import asyncio
import copy
import json
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import MAX_EXPRESSION_LENGTH, ExprEngine, evaluate
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
WF, W3, W1 = "wf_ams_inc_12_1", "ams-w3-finance-reconciliation", "ams-w1-ticket-coordination"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden" / f"{WF}.jsonl"
N_ROWS = 10
TABLE_HEAD, TABLE_ROW = "||Mục||Kết quả||", re.compile(r"^\|[^|\n]+\|[^|\n]+\|$")
NEW_HEAD = ("||Mã đơn hàng||Trạng thái đơn hàng||Mã giao dịch FRT||Trạng thái FRT||"
            "Trạng thái đối tác||")  # #3198: QC order, no «(Đã tạo/ Đang xử lý)»
SHORT = ("need_code", "need_info")
# #2932: lookup_error is no W1-04 comment any more (degrades to the #2517 fallback card)
TO_W1_04 = ("need_code", "need_info", "pis_not_found", "not_matched")


def _wf(pack: dict, wid: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wid)


def _step(pack: dict, wid: str, sid: str) -> dict:
    return next(s for s in _wf(pack, wid)["definition"]["steps"] if s["id"] == sid)


@pytest.fixture(scope="module")
def packs() -> tuple[dict, dict]:
    return load_pack(W3), load_pack(W1)


def _status(w3: dict) -> dict:
    return {r["code"]: r["name"] for t in w3["tables"] if t["name"] == "ams_w3_pis_status"
            for r in t["rows"]}


def _code(i: int) -> str:
    """A synthetic 32-digit PIS code whose 7 last digits differ by ``i``."""
    return "9" * 25 + str(1000000 + i * 1111)[-7:]


def _txn(status_names: dict, i: int, status: int) -> dict:
    return {"type": 3, "type_text": "Thẻ nạp (3)", "code": _code(i), "status": status,
            "status_text": f"{status_names[status]} ({status})", "sku": "SKU-MOCK",
            "sku_name": "Thẻ nạp (mẫu)", "provider": "NCC-MOCK", "updated": ""}


ORDER = "30001" + "MOCKSO" + "0" * 13 + "123"


def _row(**kw) -> dict:
    row = {"action_row": "", "asks": [], "branch": "INC-12.1", "channel_note": "", "check_id": "ict5",
           "code": ORDER, "detail": "", "missing": [], "fetch_failed_text": "", "image_check": "đạt (mẫu)",
           "log_note": "NCC đã trả kết quả cho giao dịch …1230456 (mẫu)", "mismatch_text": "",
           "missing_text": "", "mixed_note": "", "need_partner": "1", "has_part": 1, "order_error": "",
           "order_lines": "", "order_status": "Hoàn tất cọc (6)", "order_suffix": ORDER[-7:],
           "partner_text": "", "pis_error_text": "", "pl_row": "ICT5", "provider": "NCC-MOCK",
           "provider_status": "", "reason": "r", "reporter": "Requester Mock",
           "reporter_name": "requester.mock", "sales_channel": "RSA", "service": "",
           "service_type": "", "shop": "30001", "ticket_error": "", "typed_note": "",
           "order_failed": 0, "images_ok": 1, "ticket_read": 1, "fetch_failed_count": 0,
           "txns": [], "pis_found": 1, "pis_not_found": 0, "order_found": 1}
    row.update(kw)
    return row


def _cases(st: dict) -> dict[str, dict]:
    t = lambda i, s: _txn(st, i, s)  # noqa: E731
    many = [t(i, 9) for i in range(1, 14)] + [t(20, 2), t(21, 2)]  # 15, both Đang xử lý last
    longv = [dict(t(i, 2), code=_code(i) + "|X" * 40, status_text="Đang xử lý (2) " + "dài|\n" * 60)
             for i in range(1, 16)]
    worst = dict(txns=longv, code=ORDER + "X" * 200, shop="30001" + "Y" * 200,
                 order_status="Hoàn tất cọc (6) " + "z|" * 200,
                 partner_text="đối tác trả lời rất dài | " * 120, reporter_name="u" * 300,
                 typed_note=" Mã đơn nhập khi chạy (" + "Q" * 500 + ") không có trong ticket.")
    return {
        "ict5_one": _row(txns=[t(1, 2)], partner_text="NCC-MOCK: giao dịch còn treo (mẫu)"),
        "ict5_four_mixed": _row(txns=[t(1, 9), t(2, 3), t(3, 2), t(4, 9)], mixed_note="lệch"),
        "ict5_over_n": _row(txns=many),
        "ict5_worst": _row(**worst),
        "need_info": _row(check_id="need_info", txns=[t(1, 2)], images_ok=0,
                          asks=["thiếu ảnh check với đối tác (mẫu)", "ảnh a.png chưa thấy số đơn"]),
        "need_info_worst": _row(check_id="need_info", images_ok=0,
                                asks=["mục " + str(i) + " " + "x" * 400 for i in range(12)], **worst),
        "need_info_all_none": _row(check_id="need_info", txns=None, images_ok=0,
                                   fetch_failed_count=None, pis_found=None, order_found=None,
                                   order_status=None, partner_text=None, typed_note=None,
                                   reporter_name=None, asks=["thiếu mã đơn"]),
        "need_code": _row(check_id="need_code", txns=None, images_ok=0, code="", shop="",
                          order_status="", missing_text="mã shop, mã đơn hàng", missing=["mã shop", "mã đơn hàng"],
                          pis_found=None, pis_not_found=None, order_found=None, image_check="",
                          log_note=""),
        "not_matched": _row(check_id="not_matched", txns=[t(1, 3), t(2, 9)], order_status="Hoàn tất (3)",
                            action_row="Nhờ anh/chị kiểm tra lại giao dịch (mẫu)."),
        "not_matched_online": _row(check_id="not_matched", branch="INC-12.3", shop="30298",
                                   code="30298" + ORDER[5:], txns=[t(1, 9)], order_status="Đã huỷ (4)"),
        "pis_not_found": _row(check_id="pis_not_found", txns=[], pis_found=0, pis_not_found=1,
                              action_row="Nhờ anh/chị kiểm tra lại mã đơn (mẫu)."),
        "lookup_error": _row(check_id="lookup_error", txns=[t(1, 2), t(2, 9)], order_status="",
                             order_failed=1, order_error="tra đơn lỗi (HTTP 504)",
                             log_note="chưa kiểm log NCC (tra giao dịch PIS lỗi)",
                             mixed_note=" Trạng thái NCC lệch: " + _code(1),
                             detail="tra đơn lỗi (HTTP 504); tra giao dịch PIS lỗi (HTTP 504)"),
    }


def _derive(step: dict, row: dict) -> dict:
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _w1_02(w1: dict, note: str) -> str:
    """The comment W1-02 writes from ``ticket_note`` (skip_narrative ⇒ only this part)."""
    d = {x["as"]: x["expr"] for x in _step(w1, "wf_ams_w1_02", "s02e_transform")["params"]["derivations"]}
    col = {"ticket_note": note}
    col["note_text"] = evaluate(d["note_text"], {"col": col})
    return evaluate(d["ticket_note_block"], {"col": col}).lstrip()


def _w1_04(w1: dict, out: dict) -> str:
    row = {"issue_key": "MOCK-1", "result": out["reply_result"], "cause": out["reply_cause"],
           "requester_action": out["reply_action"], "keep_status": True,
           "greeting": out["reply_greeting"], "reply_body": out["reply_body"]}
    got = _derive(_step(w1, "wf_ams_w1_04", "s01b_reply_check"), row)
    assert got["stop_reason"] == "", got["stop_reason"]
    assert got["reply_text"] == out["reply_body"]  # W1-04 writes the body as it is
    return got["reply_text"]


def _problems(cid: str, comment: str, txns: list) -> list[str]:
    bad = []
    if cid in SHORT:  # #2903: one sentence + the missing items, no result block
        head, *items = comment.split("\n")
        ok = head.endswith(", nhờ anh/chị bổ sung thông tin còn thiếu:") and items \
            and all(x.startswith("- ") for x in items) and len(comment) <= 1200
        return [] if ok else ["sai khuôn hỏi bổ sung"]
    if len(comment) > 4000 or "đã cắt" in comment:
        bad.append(f"dài {len(comment)} / bị cắt")
    if cid == "ict5":  # #3355: every ICT5 is the QC 5-column template + the ask (no «Kết quả/Kết luận»)
        lines = comment.split("\n")
        rows = [ln for ln in lines if ln.startswith("|") and not ln.startswith("||")]
        if NEW_HEAD not in lines:
            bad.append("thiếu tiêu đề bảng 5 cột")
        if not rows or any(len(r.strip("|").split("|")) != 5 for r in rows):
            bad.append("dòng bảng không đủ 5 cột")
        if any(len(r.split("|")[5]) > 80 for r in rows):
            bad.append("ô đối tác dài quá 80")
        if len(rows) > 12:
            bad.append(f"{len(rows)} dòng bảng > 12")
        if "Dear anh/ chị" not in comment or "Nhờ anh chị kiểm tra" not in comment:
            bad.append("thiếu lời chào / câu nhờ Assignee")
        if "Kết luận" in comment or "Kết quả:" in comment:
            bad.append("còn khuôn cũ")
        return bad
    if not re.search(r"(?m)^Kết luận: \S", comment):
        bad.append("thiếu dòng Kết luận")
    if not re.search(r"(?m)^Kết quả: \S", comment):
        bad.append("thiếu dòng Kết quả")
    if "luật PL" in comment or "ICT5 của" in comment:
        bad.append("câu luật nội bộ")
    if re.search(r"[0-9]{8,}", comment.replace(ORDER, "").replace("30298" + ORDER[5:], "")):
        bad.append("mã giao dịch không rút gọn")
    first = comment.split("\n", 1)[0]
    if first.startswith("Dear anh/chị [~") and not first.endswith("],"):
        bad.append("tag requester cắt dở")
    lines = comment.split("\n")
    if TABLE_HEAD not in lines:
        bad.append("thiếu tiêu đề bảng")
    rows = [ln for ln in lines if ln.startswith("|") and not ln.startswith("||")]
    if not rows or any(not TABLE_ROW.match(ln) for ln in rows):
        bad.append("dòng bảng sai khuôn")
    tx_rows = [ln for ln in rows if ln.startswith("|Giao dịch NCC …")]
    # key = «…» + the 7 last characters of the (sanitised) code; a real code ⇒ 7 digits
    if any(not re.match(r"^\|Giao dịch NCC …[^|]{7}\|", ln) for ln in tx_rows):
        bad.append("khoá giao dịch không phải …7 ký tự cuối")
    if all(x.get("code", "").isdigit() for x in txns) and \
            any(not re.match(r"^\|Giao dịch NCC …[0-9]{7}\|", ln) for ln in tx_rows):
        bad.append("khoá giao dịch không phải …7 số cuối")
    if len(tx_rows) > N_ROWS:
        bad.append(f"{len(tx_rows)} dòng giao dịch > {N_ROWS}")
    hidden = len(txns) - len(tx_rows)
    if hidden > 0 and not any(ln.startswith(f"|… và {hidden} giao dịch khác|") for ln in rows):
        bad.append("thiếu dòng «… và M giao dịch khác»")
    pending = [x for x in txns if x["status"] == 2]
    if cid == "ict5" and pending:
        marked = [ln for ln in tx_rows if ln.endswith("← cần cập nhật|")]
        if len(marked) != min(len(pending), N_ROWS):
            bad.append("dòng Đang xử lý bị giấu / thiếu đánh dấu")
    return bad


def _comments(w3: dict, w1: dict, step: dict) -> dict[str, tuple[str, str, list]]:
    out = {}
    for name, row in _cases(_status(w3)).items():
        got = _derive(step, row)
        if got["check_id"] == "lookup_error":  # #2932: nothing is written to the ticket
            assert got["reply_body"] == got["ticket_note"] == got["reply_result"] == "", name
            continue
        if got["check_id"] == "ict5":
            assert got["reply_body"] == "", name
            comment = _w1_02(w1, got["ticket_note"])
        else:
            assert got["ticket_note"] == "", name
            comment = _w1_04(w1, got)
        out[name] = (got["check_id"], comment, row["txns"] or [])
    return out


def test_pack_is_2_1_7_and_hands_the_table_over(packs):
    w3, _ = packs
    wf = _wf(w3, WF)
    assert wf["version"] == "2.9.5"  # 2.9.5 #3355 (vòng 3); 2.9.4 #3355 (vòng 2); 2.9.3 #3355 (review: mọi ICT5); 2.9.2 #3355; 2.9.1 #3335 (cắt bình luận); 2.9.0 #3335; 2.8.4 #3337; 2.8.3 #3246; 2.8.2 #3198; 2.8.1 #3181 review; 2.8.0 #3181; 2.7.1 #3071; 2.7.0 #3059; 2.6.1 #2958; 2.6.0 #2932 (reply to requester after ICT5; lookup_error to the #2517 fallback); 2.5.0 #2903 (log part only when read); 2.4.0 #2903; 2.3.0 spec ams-inc-12-1-ncc-log; 2.2.1 #2783: rerouted run ends reviewed — no W1-02 fallback card
    s06f = _step(w3, WF, "s06f_reply_handoff")["params"]["handoff_inputs"]
    s06g = _step(w3, WF, "s06g_handoff")["params"]["handoff_inputs"]
    assert s06f["reply_text"] == "${s06e_ticket_text.rows_derived.0.reply_body}"
    assert s06g["skip_narrative"] is True
    assert s06g["ticket_note"] == "${s06e_ticket_text.rows_derived.0.ticket_note}"
    # #3059: the same reply fields go through W1-02, which keeps the ticket status
    for key in ("reply_result", "reply_cause", "reply_action", "reply_greeting", "reply_only"):
        assert key in s06f, key
    step = _step(w3, WF, "s06e_ticket_text")
    assert "note_facts" not in step["inputs"]["rows"][0]
    assert max(len(d["expr"]) for d in step["params"]["derivations"]) <= MAX_EXPRESSION_LENGTH


def test_every_outcome_gets_the_table_comment(packs):
    w3, w1 = packs
    comments = _comments(w3, w1, _step(w3, WF, "s06e_ticket_text"))
    bad = {n: p for n, (cid, c, tx) in comments.items() if (p := _problems(cid, c, tx))}
    assert bad == {}
    assert {cid for cid, _, _ in comments.values()} == {"ict5", *TO_W1_04}


def test_over_ten_transactions_list_only_the_pending_rows(packs):
    """#3355: the template lists the «Đang xử lý» transactions (here 2 of 15), not the 13 failed ones."""
    w3, w1 = packs
    _, comment, _ = _comments(w3, w1, _step(w3, WF, "s06e_ticket_text"))["ict5_over_n"]
    rows = [ln for ln in comment.split("\n") if ln.startswith("|") and not ln.startswith("||")]
    assert [r.split("|")[4] for r in rows] == ["Đang xử lý"] * 2 and "Thất bại" not in comment


def test_not_matched_keeps_the_business_condition(packs):
    w3, w1 = packs
    got = _comments(w3, w1, _step(w3, WF, "s06e_ticket_text"))
    assert "trạng thái Hoàn tất cọc (6) và giao dịch NCC ở trạng thái Đang xử lý (2)" in got["not_matched"][1]
    assert "Cần xử lý (1) hoặc Hoàn tất cọc (6)" in got["not_matched_online"][1]


def test_pack_lint_ticket_note_is_clean(packs):
    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_ticket_note import note_hits

    assert note_hits(_wf(packs[0], WF)) == []


def test_the_golden_pins_the_new_comment():
    cases = [json.loads(ln) for ln in GOLDEN.read_text(encoding="utf-8").splitlines()[1:] if ln.strip()]
    key = "outputs.s06e_ticket_text.rows_derived.0."
    notes = [c["expect"]["decisions"][key + "ticket_note"] for c in cases
             if key + "ticket_note" in c["expect"]["decisions"]]
    bodies = [c["expect"]["decisions"][key + "reply_body"] for c in cases
              if c["expect"]["decisions"].get(key + "reply_body")]  # "" = no comment (#2932)
    assert len(notes) >= 4 and len(bodies) >= 30
    old = [n for n in notes if NEW_HEAD not in n.split("\n")]  # #3181: INC-12.1 ict5 uses the 5-column table
    # #3355: the golden has no old-format note left (an ICT5 without a matched code takes the template)
    assert all(TABLE_HEAD in n.split("\n") and "\nKết luận: " in n for n in old)
    new = [n for n in notes if NEW_HEAD in n.split("\n")]
    assert len(new) >= 5
    assert all("Kết luận" not in n and len(n.split("\n\n")[1].split("\n")[0].strip("|").split("||")) == 5
               and all(len(r.strip("|").split("|")) == 5 for r in n.split("\n\n")[1].split("\n")[1:])
               for n in new)
    short = [b for b in bodies if "bổ sung thông tin còn thiếu:" in b]
    assert short and all("\nKết luận: " in b for b in bodies if b not in short)
    assert not [t for t in notes + bodies if "luật PL" in t]
    skips = [c for c in cases if c["expect"]["decisions"].get("outputs.s06g_handoff.target_workflow")]
    assert skips and all(c["expect"]["decisions"].get("outputs.s06g_handoff.inputs.skip_narrative") is True
                         for c in skips)


def _mutated(w3: dict, name: str, old: str, new: str) -> dict:
    step = copy.deepcopy(_step(w3, WF, "s06e_ticket_text"))
    d = next(x for x in step["params"]["derivations"] if x["as"] == name)
    assert old in d["expr"], (name, old)
    d["expr"] = d["expr"].replace(old, new)
    return step


MUTANTS = {
    # #3355: ICT5 is the 5-column template; these break the template path (the old note is no longer
    # reachable for ict5)
    "no N limit": ("rows12", "col['tx_img'][:12]", "col['tx_img'][:99]"),
    "'|' kept in a cell": ("tx_img", "text_replace(text_replace(cell_text(map_value('code', t, '')), '|', '/'), ' ', '')",
                           "text_replace(cell_text(map_value('code', t, '')), ' ', '')"),
    "no ask to the Assignee": ("ticket_note", "'Nhờ anh chị kiểm tra các trạng thái giao dịch trên'", "''"),
    "partner text uncapped": ("pfb", "> 80 else", "> 8000 else"),
    "full transaction code": ("tx", "('…' + c[-7:]) if len(c) > 7", "c if len(c) > 7"),
}


@pytest.mark.parametrize("label", MUTANTS)
def test_each_mutation_is_caught(packs, label):
    w3, w1 = packs
    step = _mutated(w3, *MUTANTS[label])
    try:
        comments = _comments(w3, w1, step)
    except AssertionError:
        return  # a W1-02 / W1-04 gate refused it: caught
    assert {n: p for n, (cid, c, tx) in comments.items() if (p := _problems(cid, c, tx))}, label


# ---- #3181: INC-12.1 ict5 lists only the PIS transactions that are in the requester's image ----
def _img13(st: dict, img: list[tuple[int, str]], **kw) -> dict:
    """13 PIS transactions (3 Đang xử lý, the rest Thất bại / Hoàn tất); ``img`` = (index, partner st)."""
    txns = [_txn(st, i, 2 if i in (3, 7, 11) else 9 if i % 2 else 3) for i in range(1, 14)]
    return _row(txns=txns, txn_img=[{"code": _code(i), "st": s} for i, s in img], **kw)


def _note(packs, row: dict) -> str:
    return _derive(_step(packs[0], WF, "s06e_ticket_text"), row)["ticket_note"]


def test_inc121_table_has_only_the_image_transactions(packs):
    st = _status(packs[0])
    note = _note(packs, _img13(st, [(3, "no"), (7, "yes"), (11, "yes")]))
    lines = note.split("\n\n")
    assert lines[0] == "Đã kiểm: trạng thái đơn, giao dịch PIS, ảnh requester gửi"
    assert lines[-2:] == ["Dear anh/ chị {assignee},", "Nhờ anh chị kiểm tra các trạng thái giao dịch trên"]
    table = lines[1].split("\n")
    assert table[0] == NEW_HEAD
    assert table[1:] == [
        f"|{ORDER}|Hoàn tất cọc|{_code(3)}|Đang xử lý|Không ghi nhận|",
        f"|{ORDER}|Hoàn tất cọc|{_code(7)}|Đang xử lý|Có ghi nhận|",
        f"|{ORDER}|Hoàn tất cọc|{_code(11)}|Đang xử lý|Có ghi nhận|"]
    assert all(len(r.strip("|").split("|")) == 5 for r in table[1:])
    for bad in ("Giao dịch NCC", "giao dịch khác", "Kết luận", "Kết quả", _code(1), _code(2)):
        assert bad not in note
    assert len(note) <= 4000


def test_inc121_unread_partner_reply_is_never_guessed(packs):
    note = _note(packs, _img13(_status(packs[0]), [(3, "no"), (7, ""), (11, "yes")]))
    rows = [ln for ln in note.split("\n") if ln.startswith(f"|{ORDER}|")]
    assert [r.split("|")[5] for r in rows] == ["Không ghi nhận", "Theo ảnh đính kèm", "Có ghi nhận"]


def test_inc123_with_a_matched_code_takes_the_template_too(packs):
    """#3355: INC-12.3 ICT5 is the template whether or not its image matched a code."""
    note = _note(packs, _img13(_status(packs[0]), [(3, "no")], branch="INC-12.3"))
    assert NEW_HEAD in note.split("\n") and "Kết luận" not in note and "Nhờ anh chị kiểm tra" in note


@pytest.mark.parametrize("label", ["lists every PIS txn", "table without the image filter"])
def test_inc121_new_table_mutations_are_caught(packs, label):
    st = _status(packs[0])
    step = copy.deepcopy(_step(packs[0], WF, "s06e_ticket_text"))
    d = next(x for x in step["params"]["derivations"] if x["as"] == "new_fmt")
    if label == "lists every PIS txn":
        t = next(x for x in step["params"]["derivations"] if x["as"] == "tx_img_hit")
        assert "if m['code'] == c" in t["expr"]
        t["expr"] = t["expr"].replace("if m['code'] == c", "if True")
    else:
        d["expr"] = "0"
    got = _derive(step, _img13(st, [(3, "no"), (7, "yes"), (11, "yes")]))["ticket_note"]
    assert got.count(f"|{ORDER}|") != 3 or NEW_HEAD not in got


def test_inc121_table_is_capped_so_the_note_fits_w1_02(packs):
    st = _status(packs[0])
    txns = [_txn(st, i, 3) for i in range(1, 41)]
    row = _row(txns=txns, txn_img=[{"code": _code(i), "st": "yes"} for i in range(1, 41)])
    note = _note(packs, row)
    assert note.count(f"|{ORDER}|") == 12 and "... và 28 giao dịch khác trong ảnh" in note
    assert len(note) <= 4000
