"""#3071 (FADS-53543, wf_ams_inc_12_1 2.7.1): a partner screen with several replies.

The real chat answers three top-ups («không có ghi nhận» for one, «có ghi nhận» for two). With
one ``partner_result`` field the model joined the replies; the joined text is not on the image, the
platform's grounding check demoted it, and the run asked for «(iii) kết quả đối tác phản hồi» again.
2.7.1 reads one reply word for word into ``partner_result`` and a differing one into
``partner_result_other``; s02e masks each on its own and joins them.

Only the MODEL is doubled (``_w3_inc121_doubles._model``): what it answers still goes through the
platform's check with the step's own fields."""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.specs.expr_engine import MAX_EXPRESSION_LENGTH, evaluate
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w3_inc121_doubles import CHAT_LONG, IMAGES, INC121, PIS_32, _partner, doubles

PACK_ID = "ams-w3-finance-reconciliation"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{INC121}.jsonl"
CASE = "c121_partner_chat_long_many_digit_runs"
NOT_FOUND = "không có ghi nhận ạ"
FOUND = "có ghi nhận ạ"
CHAT = "\n".join([
    "Kiểm tra với đối tác", "Đơn vị xử lý: Đối tác mẫu",
    "Thẻ nạp 10.000đ Đang xử lý", f"Mã giao dịch: {PIS_32}", f"@FRT {NOT_FOUND} 17:13",
    "Thẻ nạp 20.000đ Đang xử lý", f"@FRT {FOUND} 17:14",
    "Thẻ nạp 50.000đ Đang xử lý", f"@FRT {FOUND} 17:15",
])


def _steps(pack: dict) -> dict:
    wf = next(w for w in pack["workflows"] if w["id"] == INC121)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _run(tmp_path: Path, monkeypatch, answers: dict, ocr: str = CHAT) -> dict:
    """The long-chat golden case with this chat on its partner image; step outputs."""
    monkeypatch.setitem(IMAGES, CHAT_LONG, {**_partner(PIS_32), **answers, "ocr": ocr})
    head, *cases = GOLDEN.read_text(encoding="utf-8").splitlines()
    golden = tmp_path / GOLDEN.name  # the doubles are picked by the golden's file name
    golden.write_text("\n".join([head, *(c for c in cases if json.loads(c)["id"] == CASE)]) + "\n",
                      encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    run_golden(golden, out, compile_workflows(load_pack(PACK_ID), "fptshop"), tenant="fptshop",
               **doubles(monkeypatch))
    return json.loads((out / "results.jsonl").read_text(encoding="utf-8"))["run"]["outputs"]


def _row(outputs: dict, step: str) -> dict:
    rows = outputs[step]["rows_derived"]
    return (rows["records"] if isinstance(rows, dict) and "records" in rows else rows)[0]


def test_a_joined_answer_is_still_demoted_and_the_other_reply_carries_iii(tmp_path, monkeypatch):
    """The failure of the real run: the model joins two bubbles into one value."""
    out = _run(tmp_path, monkeypatch, {"partner_result": f"{NOT_FOUND}; {FOUND}",
                                       "partner_result_other": FOUND})
    image = out["s02d_image_fields"]["items"][1]["extraction"]
    assert image["data"]["partner_result"] is None  # grounding is unchanged: not on the image
    facts = _row(out, "s04c_facts")
    assert facts["part_check"][0]["iii"] is True
    assert facts["partner_text"] == f"Đối tác mẫu: {FOUND}"


def test_two_differing_replies_both_reach_the_ticket_note(tmp_path, monkeypatch):
    tmp_path.mkdir(parents=True, exist_ok=True)
    out = _run(tmp_path, monkeypatch, {"partner_result": NOT_FOUND, "partner_result_other": FOUND})
    facts = _row(out, "s04c_facts")
    assert facts["partner_text"] == f"Đối tác mẫu: {NOT_FOUND}; {FOUND}"
    assert facts["images_ok"] == 1
    assert _row(out, "s06e_ticket_text")["ticket_note"].split("\n\n")[1:] == [  # #3181: 5-column table
        "||Mã đơn hàng||Trạng thái đơn hàng||Mã giao dịch FRT||Trạng thái FRT||"
        "Trạng thái đối tác||\n"
        f"|11201-MOCK-ORDER-1210015|Hoàn tất cọc|{PIS_32}|Đang xử lý|Không ghi nhận|",
        "Dear anh/ chị {assignee},", "Nhờ anh chị kiểm tra các trạng thái giao dịch trên"]
    assert PIS_32 not in json.dumps(out["s02e_image_rows"], ensure_ascii=False)


def _partner_cell(tmp_path, monkeypatch, ocr: str) -> list[str]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    out = _run(tmp_path, monkeypatch, {"partner_result": NOT_FOUND, "partner_result_other": FOUND}, ocr)
    note = _row(out, "s06e_ticket_text")["ticket_note"]
    return [ln.split("|")[5] for ln in note.split("\n") if ln.startswith("|11201-MOCK")]


def test_partner_cell_is_read_from_the_ocr_text_after_the_code(tmp_path, monkeypatch):
    """#3181: the code is masked for the model, so the status comes from the raw OCR, per code."""
    for reply, cell in ((NOT_FOUND, "Không ghi nhận"), (FOUND, "Có ghi nhận")):
        ocr = f"Mã giao dịch: {PIS_32}\n@FRT {reply} 17:13"
        assert _partner_cell(tmp_path / reply[:2], monkeypatch, ocr) == [cell]


def test_partner_cell_without_a_reply_is_not_guessed(tmp_path, monkeypatch):
    # the only reply is too far from the code to belong to it
    ocr = f"Mã giao dịch: {PIS_32}\n" + "Thẻ nạp đang xử lý " * 4 + f"\n@FRT {FOUND} 17:13"
    # #3355: no per-code status is derived (no «Có ghi nhận» / «Không ghi nhận» classification); the cell
    # carries the partner image's own text (the extractor's reading), as every ICT5 row does
    cell = _partner_cell(tmp_path, monkeypatch, ocr)
    assert cell and cell[0] not in ("Có ghi nhận", "Không ghi nhận")


# ── s02e merge rules, on the pack's own expressions ──────────────────────────


def _merged(*extractions: dict | None) -> list[str]:
    """``result`` of every image after the pack's s02e derivations (one read item per entry)."""
    col = {
        "codes": [], "fetch_failed": [], "not_read": [], "ocr_unread": [],
        "read": [{"file": f"anh-{k}.png", "text": ""} for k in range(len(extractions))],
        "ex": [None if d is None else {"extraction": {"data": {"image_kind": "partner_check",
                                                              **d}}} for d in extractions],
    }
    for d in _steps(load_pack(PACK_ID))["s02e_image_rows"]["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
        if d["as"] == "images_merged":
            return [i["result"] for i in col["images_merged"]]
    raise AssertionError("s02e has no images_merged derivation")


def _pair(first: str | None, other: str | None) -> dict:
    return {"partner_result": first, "partner_result_other": other}


def test_merge_strips_a_leading_mask_drops_repeats_and_keeps_a_lone_mask():
    assert _merged(
        _pair(f"*** {NOT_FOUND}", f"*** {FOUND}"),
        _pair(None, f"*** {FOUND}"),
        _pair(FOUND, "Có ghi nhận  ạ"),
        _pair("***", None),  # as before 2.7.1: a result that is only a mask still counts
        _pair(None, None),
        _pair("báo serial *** chưa kích hoạt", None),  # a mask inside the sentence stays
    ) == [f"{NOT_FOUND}; {FOUND}", FOUND, FOUND, "***", "", "báo serial *** chưa kích hoạt"]


def test_each_value_is_masked_on_its_own_before_the_join_and_the_cut():
    serial = "1" + "2" * 11
    many = "; ".join(f"{k}{'3' * 10}" for k in range(1, 4))  # 3 runs a side, 6 together
    masked, cut = _merged(_pair(f"serial {serial} lỗi {many}", f"mã {serial} xong {many}"),
                          _pair("x" * 290, "y" * 290))
    assert serial not in masked and "đã ẩn" not in masked
    assert "lỗi" in masked and "xong" in masked
    assert len(cut) == 300


def test_the_other_reply_stays_with_its_own_image_when_one_image_has_no_extraction():
    assert _merged(None, _pair(NOT_FOUND, FOUND)) == ["", f"{NOT_FOUND}; {FOUND}"]


def test_the_new_expressions_stay_under_the_engine_limit():
    derivations = _steps(load_pack(PACK_ID))["s02e_image_rows"]["params"]["derivations"]
    new = {d["as"]: len(d["expr"]) for d in derivations
           if d["as"] in ("result_other", "images_merged")}
    assert set(new) == {"result_other", "images_merged"}
    assert all(n < MAX_EXPRESSION_LENGTH for n in new.values()), new


def test_the_reply_fields_say_one_verbatim_bubble_and_the_data_purpose_counts_them():
    pack = load_pack(PACK_ID)
    step = _steps(pack)["s02d_image_fields"]
    fields = {f["name"]: f["instruction"] for f in step["params"]["fields"]}
    assert len(fields) == 8 and "chỉ 8 trường" in step["title"]
    for name in ("partner_result", "partner_result_other"):
        assert "NGUYÊN VĂN" in fields[name] and "ảnh khác" in fields[name]
    assert "ngắn gọn" not in fields["partner_result"]
    assert "chỉ giữ 8 trường" in next(w for w in pack["workflows"] if w["id"] == INC121)[
        "data_purpose"]


# ── #3181 review: the partner cell on txn_img, on the pack's own expression ──
CODES = ["1001230007462068", "1001230007457912", "1001230007453900"]


def _txn_img(ocr: str, codes: list[str]) -> dict[str, str]:
    expr = next(d["expr"] for d in _steps(load_pack(PACK_ID))["s04c_facts"]["params"]["derivations"]
                if d["as"] == "txn_img")
    col = {"imgs": [{"filename": "a.png"}], "ocr": [{"document": {"text": ocr}}],
           "part": [{"file": "a.png"}], "pis_digits": codes}
    return {r["code"]: r["st"] for r in evaluate(expr, {"col": col})}


def test_txn_img_reads_the_real_three_code_chat():
    ocr = (f"Mã giao dịch {CODES[0]}\n@FRT không có ghi nhận ạ 17:13\n"
           f"Mã giao dịch {CODES[1]}\n@FRT có ghi nhận ạ 17:14\n"
           f"Mã giao dịch {CODES[2]}\n@FRT có ghi nhận ạ 17:15")
    assert _txn_img(ocr, CODES) == {CODES[0]: "no", CODES[1]: "yes", CODES[2]: "yes"}


def test_txn_img_never_reads_a_negated_or_asked_reply_as_yes():
    for reply in ("ko có ghi nhận ạ", "hông có ghi nhận", "chưa có ghi nhận", "không có ghi nhận không ạ?",
                  "có ghi nhận không ạ?", "có ghi nhận chưa ạ?", "có ghi nhận ạ?"):
        assert _txn_img(f"{CODES[0]} {reply}", CODES[:1])[CODES[0]] != "yes", reply
    assert _txn_img(f"{CODES[0]} ko có ghi nhận ạ", CODES[:1])[CODES[0]] == "no"
    assert _txn_img(f"{CODES[0]} có ghi nhận không ạ?", CODES[:1])[CODES[0]] == ""


def test_txn_img_survives_a_huge_ocr():
    ocr = f"{CODES[0]} có ghi nhận ạ\n" + "Thẻ nạp đang xử lý " * 2000
    assert _txn_img(ocr, CODES[:1])[CODES[0]] == "yes"
