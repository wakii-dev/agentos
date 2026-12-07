"""#2302 AD-68 — wf_ams_inc_12_1 2.1.4 (owner 2026-11-26; real run on CI, a ticket with four
images, one of them the partner's chat: long, wordy, many long numbers).

``s02c_image_text.read_items`` masks runs of digits in the text of every image before the
extractor reads it. 2.1.3 opened EVERY word of every line of every image (2 loop elements a
word), so that ticket passed the expression ceiling (5000 loop elements an evaluation) and the
run failed at s02c. 2.1.4 keeps the masks (same patterns, same ``col['codes']`` exception, same
``***`` / «(đã ẩn: quá nhiều dãy số)») and spends its loop elements on the numbers instead:

* a line with fewer than 9 digits is passed through (1 element);
* on a line that has them, only the words that carry a lone run of 9+ digits are opened and
  replaced as whole words (up to 6 distinct such words, line of at most 1000 characters);
  beyond that every word of the line is read, 1 element a plain word.

Red when reverted: the golden case ``c121_partner_chat_long_many_digit_runs`` (the 2.1.3 word
loop passes the ceiling on it) and every test here. No run of 9+ digits in this source: the
numbers are built at run time."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from services.runtime.specs.expr_engine import ExprLimitError, evaluate
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w3_inc121_doubles import (
    CHAT_LINES, CHAT_LONG, INC121, PHONE_FORMS, PHONE_SPACED, PIS_32, chat_long_text, doubles,
)

PACK_ID = "ams-w3-finance-reconciliation"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{INC121}.jsonl"
CASE = "c121_partner_chat_long_many_digit_runs"
HIDDEN = "(đã ẩn: quá nhiều dãy số)"
LONE_RUN = "'(?<![A-Za-z0-9_-])[0-9]{9,}(?![A-Za-z0-9_-])'"
#: the three places 2.1.4 saves loop elements — taking all three out is the 2.1.3 word loop
PLAIN_LINE = ("join_text(split_text(ln, ' '), ' ') if len(ln) <= 10000 and '§' not in ln and "
              "not regex_match(ln, '(?:[0-9][^0-9]*){9}') else ")
WHOLE_WORDS = "if len(ln) <= 1000 and '§' not in ln else None"
PLAIN_WORD = f"w if len(w) <= 10000 and not regex_match(w, {LONE_RUN}) else "
RUN = "1" + "2" * 10          # a lone run of 11 digits (a serial)
RUN_B = "3" + "4" * 11
CODE = "11201" + "5" * 9      # a run that is a code of the ticket: never masked


def _step(pack: dict) -> dict:
    wf = next(w for w in pack["workflows"] if w["id"] == INC121)
    return next(s for s in wf["definition"]["steps"] if s["id"] == "s02c_image_text")


def _read_items(pack: dict) -> dict:
    return next(d for d in _step(pack)["params"]["derivations"] if d["as"] == "read_items")


def _word_loop(expr: str) -> str:
    """The 2.1.3 rule in the 2.1.4 expression: every line worked, every word opened."""
    for part, old in ((PLAIN_LINE, ""), (WHOLE_WORDS, "if False else None"), (PLAIN_WORD, "")):
        assert expr.count(part) == 1, part
        expr = expr.replace(part, old)
    return expr


def _texts(expr: str, texts: list[str], codes: tuple[str, ...] = (CODE,)) -> list[str]:
    col = {"images": [{"filename": f"anh-{k}.png"} for k in range(len(texts))],
           "ocr": [{"document": {"text": t}} for t in texts], "codes": list(codes)}
    return [item["text"] for item in evaluate(expr, {"col": col})]


def _row(step_output: dict) -> dict:
    """The one derived row of a facts step (a frame envelope carries it under ``records``)."""
    rows = step_output["rows_derived"]
    return (rows["records"] if isinstance(rows, dict) and "records" in rows else rows)[0]


def _one_case(tmp_path: Path) -> Path:
    head, *cases = GOLDEN.read_text(encoding="utf-8").splitlines()
    path = tmp_path / GOLDEN.name   # the doubles are picked by the golden's file name
    path.write_text("\n".join([head, *(c for c in cases if json.loads(c)["id"] == CASE)]) + "\n",
                    encoding="utf-8")
    return path


def _run(tmp_path: Path, monkeypatch, pack: dict):
    out = tmp_path / "out"
    out.mkdir()
    code, scores, _ = run_golden(_one_case(tmp_path), out, compile_workflows(pack, "fptshop"),
                                 tenant="fptshop", **doubles(monkeypatch))
    results = [json.loads(line) for line in
               (out / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    return code, scores, results


def test_the_long_partner_chat_is_read_masked_and_its_pis_code_still_matches(tmp_path, monkeypatch):
    code, scores, results = _run(tmp_path, monkeypatch, load_pack(PACK_ID))
    assert code == 0 and [c["id"] for c in scores["cases"]] == [CASE], scores["cases"]
    out = results[0]["run"]["outputs"]
    items = _row(out["s02c_image_text"])["read_items"]
    assert [i["file"] for i in items] == ["pending-1210015.png", CHAT_LONG]
    text = items[1]["text"]
    # every bubble is still there, word for word, but its numbers
    assert text.count("Đối tác mẫu: đối tác đang kiểm tra") == CHAT_LINES
    assert not re.search(r"[0-9]{9,}", text)
    assert not [p for p in PHONE_FORMS if p in text]
    assert text.count("mã tham chiếu *** nhé") == len(range(0, CHAT_LINES, 3))
    assert "số ***/*** và" in text and "gọi *** nhé" in text
    assert f"Liên hệ: {HIDDEN}" not in text and text.count(HIDDEN) == 1   # six phones on a line
    assert text.endswith("Mã giao dịch: *** Phản hồi: Đối tác xác nhận giao dịch còn chờ xử lý (mẫu)")
    # (ii): the masked PIS code is found in the RAW OCR text, which stays in the OCR step only
    assert PIS_32 in json.dumps(out["s02b_image_ocr"], ensure_ascii=False)
    for step in ("s02c_image_text", "s02d_image_fields", "s02e_image_rows"):
        assert PIS_32 not in json.dumps(out[step], ensure_ascii=False), step
    part = _row(out["s04c_facts"])["part_check"][0]
    assert (part["file"], part["i"], part["ii"], part["ii_ok"], part["iii"]) == (
        CHAT_LONG, True, True, True, True)


def test_the_word_loop_of_2_1_3_passes_the_ceiling_on_that_chat(tmp_path, monkeypatch):
    """Mutation: with every word of every line opened again (2 loop elements a word) the same
    ticket fails at s02c on the expression ceiling — the failure of the real run."""
    pack = copy.deepcopy(load_pack(PACK_ID))
    item = _read_items(pack)
    item["expr"] = _word_loop(item["expr"])
    code, scores, results = _run(tmp_path, monkeypatch, pack)
    assert code == 1 and [c["strict"] for c in scores["cases"]] == [False]
    run = results[0]["run"]
    assert run["status"] == "failed"
    assert "vượt trần an toàn" in json.dumps(run, ensure_ascii=False)
    assert "s06g_handoff" not in run["outputs"]


def test_four_such_images_stay_under_the_ceiling():
    """Headroom: four images each as long as that chat (four times the text that failed)."""
    expr = _read_items(load_pack(PACK_ID))["expr"]
    chat = chat_long_text()
    got = _texts(expr, [chat] * 4)
    assert len(got) == 4 and len(set(got)) == 1 and not re.search(r"[0-9]{9,}", got[0])
    try:
        _texts(_word_loop(expr), [chat])
    except ExprLimitError as exc:
        assert "vượt trần an toàn" in str(exc)
    else:
        raise AssertionError("the 2.1.3 word loop should pass the ceiling on one such image")


#: one line each: what the word-by-word rule of 2.1.3 answers, 2.1.4 must answer too
LINES = (
    f"Serial {RUN} chưa kích hoạt",
    f"hai dãy {RUN}/{RUN_B} trong một từ",
    f"ba dãy {RUN}/{RUN_B}/{RUN}9 trong một từ",                # 3 lone runs in a word: the word
    f"mã của ticket {CODE} giữ nguyên, {RUN} thì ẩn",
    f"{CODE}/{RUN} một từ có cả mã lẫn dãy",
    f"{RUN} lặp lại {RUN} và {RUN}",                            # the same word three times
    f"SN{RUN} dính chữ không ẩn, {RUN} đứng riêng thì ẩn",       # a substring of another word
    f"X-{RUN} A{RUN}{RUN_B} {RUN}",                             # a lone run inside a longer one
    f"A***{RUN_B} cạnh A{RUN}{RUN_B} và {RUN}",                 # a masked word equal to another
    "  nhiều   khoảng trắng \t và tab  " + RUN + "   ",
    " ".join(f"{RUN}{k}" for k in range(7)),                    # 7 distinct words: every word read
    " ".join(f"{RUN}{k}" for k in range(6)),                    # 6: whole words
    " ".join(["chữ"] * 300 + [RUN]),                            # over 1000 characters
    f"dòng có dấu § và {RUN}", "dòng có §§§§ không số", "§§§§ " + RUN,
    "gọi " + "; ".join(PHONE_FORMS) + " nhé",                   # 5 phones: each masked
    "gọi " + "; ".join((*PHONE_FORMS, PHONE_SPACED)) + " nhé",  # 6: the line is hidden
    "không có số nào", "[10:05] chỉ có giờ và 12 34 56",
    f"|{RUN}|{RUN_B}| bảng | {RUN} |",
)


def test_the_masks_are_the_word_by_word_masks_of_2_1_3():
    expr = _read_items(load_pack(PACK_ID))["expr"]
    old = _word_loop(expr)
    for line in LINES:
        assert _texts(expr, [line]) == _texts(old, [line]), line
    whole = "\n".join(LINES)
    assert _texts(expr, [whole, whole]) == _texts(old, [whole, whole])
    assert _texts(expr, [LINES[0], LINES[1], LINES[2], LINES[3], LINES[6]]) == [
        "Serial *** chưa kích hoạt", "hai dãy ***/*** trong một từ", "ba dãy *** trong một từ",
        f"mã của ticket {CODE} giữ nguyên, *** thì ẩn",
        f"SN{RUN} dính chữ không ẩn, *** đứng riêng thì ẩn"]
    assert _texts(expr, [LINES[17]]) == [HIDDEN] and _texts(expr, [LINES[18]]) == [LINES[18]]
