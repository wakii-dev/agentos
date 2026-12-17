"""#3253 — wf_ams_inc_09_1: the Bước 5 note (``ticket_note``, built at ``s06e_ticket_text``) is laid out
on lines like INC-18.1 and ends with the evidence picture ``!<file>|thumbnail!`` (spec ams-inc-09-1-aegis).

The shipped derivations run through the real ``derive_column`` (``_inc091_pipeline.derive``), then the real W1-02
``s02e_transform`` (note_text + ticket_note_block, cut at 4 000). Pure: ``pytest --noconftest``. Every value is synthetic.
Locked: one line per fact (labels ``*Đã kiểm:*`` / ``*Gói bảo hành:*`` / ``*Kết luận:*`` / ``*Hướng xử lý:*``, bullets
``- ``), the picture line last and only when there is a picture, ≤ 3 900 whatever ICT sends (the fixed part is capped,
whole package lines are cut and counted «…còn N gói»), ICT text can open no markup, no bullet and no picture of its own,
the ``typed_note`` bullet stays, W1-02 writes it as it is. Each mutation below breaks at least one check.
#3328: the same step also builds ``team_comment`` (the AMS form W1-02 prints instead of the note); see the end."""
from __future__ import annotations

import copy
import json
import re

import pytest

from services.runtime.specs.expr_engine import evaluate
from services.tests import _inc091_pipeline as P

CODE, ORIG, SPLIT = "314381048821772182130671", "314381048821772182130671", "314381048821772182130999"
IMG = "boltech-evidence-run_24c3e81cb1fc4671.png"
PKG = ("gói 00892505 (Bảo hành rơi vỡ Bolttech cho iPhone 15.000.001 - 25.000.000 6 tháng): Đơn trả chưa hoàn tất; "
       "hợp đồng: Hoàn tất; đơn trả: 31438261216041654 (Chưa hoàn tất)")
REASON = f"Đơn trả chứa gói bảo hành của đơn {CODE} chưa hoàn tất — đã chuyển đội ICT (PL ICT1) xử lý."
GUIDE = "Đội ICT kiểm tra đơn trả chưa hoàn tất và hỗ trợ hủy hợp đồng bảo hành Boltech."
HOSTILE = "x\r\n* đậm\n- bullet !a|thumbnail! [~u] {c} h1. ]}"


def _step() -> dict:
    return P.steps(P.load_pack())["s06e_ticket_text"]


def _row(step: dict, **over) -> dict:
    row = {k: "" for k in step["inputs"]["rows"][0]}
    row.update(route="team", reason=REASON, guidance=GUIDE, greeting=False, details=[PKG], order_code=CODE,
               orig_code=ORIG, split_code="", order_status="Hoàn tất", pay="Tiền mặt", evidence_ref="minio://x",
               evidence_filename=IMG, typed_note="", reporter="nv.mau", reporter_name="nv.mau")
    row.update(over)
    return row


def _note(step: dict | None = None, **over) -> str:
    step = step or _step()
    return P.derive(step, [_row(step, **over)])[0]["ticket_note"]


def _pkgs(n: int, size: int = 300) -> list[str]:
    return [f"gói 009{i:05d} (Đặc quyền [ưu đãi] {{combo}} | dài " + "x" * size + "): ok; hợp đồng: H; đơn trả: 1 (X)"
            for i in range(n)]


# the cases the invariants run on: name -> (row overrides, number of packages ICT sent)
CASES = {
    "one_pkg": ({}, 1),
    "no_image": ({"evidence_ref": ""}, 1),
    "split_and_typed": ({"split_code": SPLIT, "typed_note": f" Mã đơn của lượt ({CODE}) không có trong ticket "
                         f"(ticket ghi: {SPLIT})."}, 1),
    "no_pkg": ({"details": []}, 0),
    "long_300": ({"details": _pkgs(300)}, 300),
    "short_130": ({"details": [f"gói {i}" for i in range(130)]}, 130),
    "hostile": ({"details": [PKG.replace("(Bảo", f"({HOSTILE} Bảo")], "order_status": HOSTILE, "pay": HOSTILE,
                 "reason": REASON + HOSTILE, "guidance": GUIDE + HOSTILE}, 1),
    "huge_reason_guidance": ({"reason": "R" * 5000, "guidance": "G" * 5000, "details": _pkgs(40)}, 40),
}


def _problems(name: str, note: str) -> list[str]:
    over, total = CASES[name]
    raw = note.split("\n")
    bad, lines = [], [x for x in raw if x != ""]
    if "\n\n\n" in note or note.startswith("\n") or note.endswith("\n"):
        bad.append("dòng trống thừa")
    for i, x in enumerate(raw[1:], 1):  # the bold labels after the list and the picture each start a paragraph
        if (x.startswith(("*Gói bảo hành:*", "*Kết luận:* ", "*Hướng xử lý:* ", "!boltech-"))
                and raw[i - 1] != ""):
            bad.append(f"thiếu dòng trống trước: {x[:20]}")
    for i, x in enumerate(raw[1:], 1):  # #3253 FADS-54063: Jira folds the line after a bullet into the bullet
        if x != "" and raw[i - 1].startswith("- ") and not x.startswith("- "):
            bad.append(f"thiếu dòng trống sau bullet: {x[:20]}")
    image = over.get("evidence_ref", "x") != ""
    if len(note) > 3900:
        bad.append(f"dài {len(note)}")
    if len(lines) < 5 or not lines[0].startswith(f"Đơn {CODE}"):
        bad.append("không xuống dòng / dòng đầu sai")
    for label in ("*Đã kiểm:*", "*Kết luận:* ", "*Hướng xử lý:* "):
        if not any(x.startswith(label) for x in lines):
            bad.append(f"thiếu {label}")
    if image and lines[-1] != f"!{IMG}|thumbnail!":
        bad.append("dòng ảnh không ở cuối")
    if image and (note.count("!") != 2 or note.count("|") != 1):
        bad.append("ICT sinh thêm ! hoặc |")
    if not image and ("!" in note or "|" in note or "thumbnail" in note):
        bad.append("có dòng ảnh khi không có ảnh")
    if re.search(r"[\[\]{}]", note):
        bad.append("còn [ ] { }")
    shown = len([x for x in lines if x.startswith("- gói ")])
    more = [x for x in lines if x.startswith("- …còn ")]
    if total and shown + (int(re.search(r"\d+", more[0]).group()) if more else 0) != total:
        bad.append(f"đếm gói sai ({shown} + {more})")
    if more and lines[lines.index(more[0]) + 1].startswith("- "):
        bad.append("dòng «còn N gói» không ở cuối danh sách")
    # every non-picture line is one of ours: a label, a bullet of ours, the order line
    own = [x for x in lines if not (x.startswith(("Đơn ", "*Đã kiểm:*", "*Gói bảo hành:*", "*Kết luận:* ",
                                                 "*Hướng xử lý:* ", "- Trạng thái đơn: ", "- Đơn gốc: ",
                                                 "- Mã đơn của lượt", "- gói ", "- …còn ", "!boltech-")))]
    if own:
        bad.append(f"dòng lạ: {own[:2]}")
    expect = 3 + (1 if over.get("split_code") else 0) + (1 if over.get("typed_note") else 0) \
        + ((1 + shown + len(more)) if total else 0) + 2 + (1 if image else 0)
    if len(lines) != expect:
        bad.append(f"số dòng sai ({len(lines)})")
    if over.get("typed_note") and "Mã đơn của lượt" not in note:
        bad.append("mất typed_note")
    if over.get("split_code") and "- Đơn gốc: " not in note:
        bad.append("mất đơn gốc / đơn tách")
    return bad


@pytest.mark.parametrize("name", CASES)
def test_the_shipped_comment_meets_every_invariant(name):
    over, _ = CASES[name]
    assert _problems(name, _note(**over)) == []


def test_comment_for_the_real_ticket_shape_is_exactly_this():
    """FADS-54051: one package, return order not finished, picture attached."""
    assert _note() == (
        f"Đơn {CODE}\n*Đã kiểm:*\n- Trạng thái đơn: Hoàn tất; thanh toán: Tiền mặt.\n\n*Gói bảo hành:*\n- {PKG}\n\n"
        f"*Kết luận:* {REASON}\n\n*Hướng xử lý:* {GUIDE}\n\n!{IMG}|thumbnail!")


def test_a_blank_line_ends_every_bullet_list_before_the_next_label():
    """FADS-54063: Jira wiki folds the line right after a `- ` bullet into it (the labels and the picture came out
    indented). Every list (status bullets, packages) must be followed by an empty line; so with no packages too."""
    for over in ({}, {"details": []}, {"split_code": SPLIT, "typed_note": "ghi chú"}):
        raw = _note(**over).split("\n")
        last_bullet = max(i for i, x in enumerate(raw) if x.startswith("- "))
        assert raw[last_bullet + 1] == "" and raw[last_bullet + 2].startswith("*"), over
    raw = _note().split("\n")
    assert raw[raw.index("*Gói bảo hành:*") - 1] == "" and raw[raw.index(f"!{IMG}|thumbnail!") - 1] == ""


def test_long_package_list_is_cut_by_whole_lines_and_counted_from_what_ict_sent():
    lines = _note(details=_pkgs(300)).split("\n")
    shown = [x for x in lines if x.startswith("- gói ")]
    assert 0 < len(shown) < 120 and all(x.endswith("(X)") for x in shown)  # never cut in the middle of a line
    assert f"- …còn {300 - len(shown)} gói" in lines
    # more than the 120 cleaned lines: N still counts ICT's list, not the cleaned one
    lines = _note(details=[f"gói {i}" for i in range(130)]).split("\n")
    assert len([x for x in lines if x.startswith("- gói ")]) == 120 and "- …còn 10 gói" in lines


def test_a_5000_character_reason_or_guidance_cannot_push_the_picture_out():
    note = _note(reason="R" * 5000, guidance="G" * 5000, details=_pkgs(40))
    assert len(note) <= 3900 and note.endswith(f"!{IMG}|thumbnail!") and "*Kết luận:* RRR" in note


def test_the_picture_survives_w1_02_with_its_lines_and_is_not_cut():
    packs = P.ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
    w1 = json.loads(packs.read_text(encoding="utf-8"))
    wf = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")
    d = {x["as"]: x["expr"] for x in next(s for s in wf["definition"]["steps"]
                                          if s["id"] == "s02e_transform")["params"]["derivations"]}
    for name in ("one_pkg", "long_300", "huge_reason_guidance", "hostile"):
        note = _note(**CASES[name][0])
        col = {"ticket_note": note}
        col["note_text"] = evaluate(d["note_text"], {"col": col})
        block = evaluate(d["ticket_note_block"], {"col": col}).lstrip()
        assert block == note and "đã cắt" not in block, name
        assert block.count("\n") >= 5 and block.endswith(f"!{IMG}|thumbnail!"), name


# ---- red when reverted: each mutation breaks one of the invariants above --------------------------------------
def _sub(step: dict, name: str, old: str, new: str) -> None:
    d = next(x for x in step["params"]["derivations"] if x["as"] == name)
    assert old in d["expr"], (name, old)
    d["expr"] = d["expr"].replace(old, new)


def _all_clean(step: dict) -> None:
    for name in ("clean_details", "status_c", "pay_c", "reason_c", "guidance_c"):
        _sub(step, name, "'!', ''", "'!', '!'")


MUTANTS = {
    "no newline join": lambda s: _sub(s, "ticket_note", "'\\n\\n')", "' ')"),
    "no picture line": lambda s: _sub(s, "evidence_line", "('!' + col['evidence_filename'] + '|thumbnail!')", "''"),
    "picture line without a picture": lambda s: _sub(s, "evidence_line", "if len(col['evidence_files']) > 0",
                                                    "if True"),
    "no '!' cleaning": _all_clean,
    "no '|' cleaning": lambda s: _sub(s, "reason_c", "'|', '/'", "'|', '|'"),
    "reason uncapped": lambda s: _sub(s, "reason_c", "[:600]", "[:60000]"),
    "guidance uncapped": lambda s: _sub(s, "guidance_c", "[:600]", "[:60000]"),
    "no budget for packages": lambda s: _sub(s, "pkg_avail", "3900 -", "99999 -"),
    "count from the cleaned list": lambda s: _sub(s, "pkg_more", "len(col['details'] or [])",
                                                  "len(col['pkg_lines'])"),
    "no typed_note": lambda s: _sub(s, "typed_line", "if cell_text(col['typed_note']) != ''", "if False"),
    "no blank line before Kết luận": lambda s: _sub(s, "ticket_note", "'\\n\\n')", "'\\n')"),
    "no blank line before picture": lambda s: _sub(s, "tail", "'\\n\\n')", "'\\n')"),
    "no Kết luận label": lambda s: _sub(s, "tail", "'*Kết luận:* '", "'Kết luận: '"),
}


@pytest.mark.parametrize("label", MUTANTS)
def test_each_mutation_is_caught(label):
    step = copy.deepcopy(_step())
    MUTANTS[label](step)
    caught = {}
    for name, (over, _) in CASES.items():
        try:
            got = _problems(name, _note(step, **over))
        except Exception as exc:  # the engine refused the expression: also caught
            got = [f"engine: {type(exc).__name__}"]
        if got:
            caught[name] = got
    assert caught, label


# ---- #3328 (AMS 17/12, FADS-54181): the Bước 5 comment in the AMS form (``team_comment``) -------------------------
CARD = {"pkg": "00892505", "name": "Bảo hành rơi vỡ Bolttech cho iPhone 15.000.001 - 25.000.000 6 tháng",
        "contract": "Hoàn tất", "ret": "31438261216041654 (Chưa hoàn tất)"}
ASK = "Nhờ anh/chị {assignee} và team kiểm tra và xử lý giúp em ạ"
IMG_LINE = f"!{IMG}|thumbnail!"
W1_PACK = P.ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
LABELS = ("*Đơn hàng:*", "*Trạng thái đơn:*", "*Gói bảo hành:*", "*Trạng thái đơn trả:*", "*Kết luận:*")


def _tc(step: dict | None = None, **over) -> str:
    over.setdefault("cards", [CARD])
    return _note_row(step, **over)["team_comment"]


def _note_row(step: dict | None, **over) -> dict:
    step = step or _step()
    return P.derive(step, [_row(step, **over)])[0]


def test_the_bước_5_comment_is_the_ams_form_exactly():
    assert _tc() == (
        f"*Đơn hàng:* {CODE}\n*Trạng thái đơn:* Hoàn tất\n*Gói bảo hành:* {CARD['name']}; hợp đồng: Hoàn tất\n"
        f"*Trạng thái đơn trả:* {CARD['ret']}\n*Kết luận:* {REASON}\n\n{ASK}\n\n{IMG_LINE}")


def test_the_form_has_its_labels_in_order_a_blank_line_before_the_ask_and_the_picture_last():
    raw = _tc().split("\n")
    at = [next(i for i, x in enumerate(raw) if x.startswith(lab)) for lab in LABELS]
    assert at == sorted(at) and len(set(at)) == 5
    assert raw[at[-1] + 1] == "" and raw[at[-1] + 2] == ASK and raw[-1] == IMG_LINE and raw[-2] == ""
    assert _tc().count("{assignee}") == 1 and not any(x.startswith("- ") for x in raw)


def test_no_picture_means_no_picture_line_and_a_non_team_route_has_no_team_comment():
    tc = _tc(evidence_ref="")
    assert tc.endswith(ASK) and "!" not in tc and "|" not in tc
    assert _tc(route="monitor") == "" and _tc(route="requester") == ""


def test_many_packages_and_many_return_orders_are_one_line_each_with_the_label_repeated():
    cards = [CARD, {**CARD, "pkg": "00892506", "name": "Gói hai", "contract": "Chưa rõ",
                    "ret": "31438261216041999 (Đang lấy hàng)"}, {**CARD, "pkg": "00892507", "name": "Gói ba"}]
    lines = _tc(cards=cards).split("\n")
    assert [x for x in lines if x.startswith("*Gói bảo hành:*")] == [
        f"*Gói bảo hành:* {CARD['name']}; hợp đồng: Hoàn tất", "*Gói bảo hành:* Gói hai; hợp đồng: Chưa rõ",
        "*Gói bảo hành:* Gói ba; hợp đồng: Hoàn tất"]
    assert [x for x in lines if x.startswith("*Trạng thái đơn trả:*")] == [  # the same return order once
        f"*Trạng thái đơn trả:* {CARD['ret']}", "*Trạng thái đơn trả:* 31438261216041999 (Đang lấy hàng)"]


def test_a_split_order_and_the_typed_note_stay_on_the_order_line_block():
    tc = _tc(split_code=SPLIT, typed_note=f" Mã đơn của lượt ({CODE}) không có trong ticket (ticket ghi: {SPLIT}).")
    lines = tc.split("\n")
    assert lines[0] == f"*Đơn hàng:* {CODE} (đơn gốc {ORIG}; đơn tách {SPLIT})"
    assert lines[1] == "*Trạng thái đơn:* Hoàn tất" and lines[2].startswith("Mã đơn của lượt (")


@pytest.mark.parametrize("n", [1, 60, 300, 400])
def test_the_team_comment_stays_within_3900_and_is_cut_by_whole_lines_and_counted(n):
    cards = [{**CARD, "name": f"Đặc quyền [ưu đãi] {{combo}} | {i} " + "x" * 200, "ret": f"R{i} (Chưa hoàn tất)"}
             for i in range(n)]
    tc = _tc(cards=cards, reason="R" * 5000)
    lines = tc.split("\n")
    assert len(tc) <= 3900 and lines[-1] == IMG_LINE and tc.count(ASK) == 1
    gs = [x for x in lines if x.startswith("*Gói bảo hành:* ") and "…còn" not in x]
    more = [x for x in lines if x.startswith("*Gói bảo hành:* …còn ")]
    assert len(gs) + (int(re.search(r"\d+", more[0]).group()) if more else 0) == min(n, 120)
    assert all(x.endswith("; hợp đồng: Hoàn tất") for x in gs)  # never cut in the middle of a line


def test_ict_text_cannot_open_markup_add_a_picture_or_forge_the_assignee_placeholder():
    h = "x\r\n* đậm\n- bullet !a|thumbnail! [~u] {assignee} h1. ]}"
    tc = _tc(cards=[{**CARD, "name": h, "contract": h, "ret": h}], reason=REASON + h, order_status=h)
    assert tc.count("{assignee}") == 1 and tc.count("!") == 2 and tc.count("|") == 1 and "[" not in tc
    assert all(x.startswith(LABELS + ("Nhờ", "!boltech-")) or x == "" for x in tc.split("\n"))


def test_w1_02_prints_the_form_once_with_the_assignee_tagged_and_the_lines_and_picture_intact():
    w1 = json.loads(W1_PACK.read_text(encoding="utf-8"))
    wf = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s04e_comment_text")
    out = _note_row(None, cards=[CARD])
    base = {"assignee_placeholder": "{assignee}", "old_body": out["ticket_note"], "team_comment": out["team_comment"],
            "uc_note": "", "nc_text": "", "no_conclusion": "", "existing_comments": []}
    got = P.derive(step, [{**base, "assignee": "vanltb8"}])[0]["comment_body"]
    assert got == out["team_comment"].replace("{assignee}", "[~vanltb8]")
    assert "*Đã kiểm:*" not in got and got.count("Đơn hàng") == 1 and got.endswith(IMG_LINE)
    nobody = P.derive(step, [{**base, "assignee": ""}])[0]["comment_body"]
    assert "{assignee}" not in nobody and "  " not in nobody and "Nhờ anh/chị và team kiểm tra" in nobody


def test_the_handoff_carries_the_form_and_keeps_the_note_for_the_approval_card():
    hi = P.steps(P.load_pack())["s06g_handoff"]["params"]["handoff_inputs"]
    assert hi["team_comment"] == "${s06e_ticket_text.rows_derived.0.team_comment}"
    assert hi["ticket_note"] == "${s06e_ticket_text.rows_derived.0.ticket_note}"
    assert _step()["inputs"]["rows"][0]["cards"] == "${s06b_pick.rows_derived.0.cards}"


def test_the_cards_are_the_packages_as_fields_through_s06b():
    pl = P.Pipeline(P.load_pack())
    got = pl.pick([{"code": "00892505", "check_id": "return_open_handoff", "name": "Gói A", "status_name": "Hoàn tất",
                    "return_text": "31438261216041654 (Chưa hoàn tất)"}])
    assert got["cards"] == [{"pkg": "00892505", "name": "Gói A", "contract": "Hoàn tất",
                             "ret": "31438261216041654 (Chưa hoàn tất)"}]


TC_MUTANTS = {
    "no ask line": lambda s: _sub(s, "tc_ask", "Nhờ anh/chị {assignee} và", "Nhờ anh/chị và"),
    "assignee placeholder lost": lambda s: _sub(s, "tc_ask", "{assignee}", "chị"),
    "no blank line before the ask": lambda s: _sub(s, "team_comment", "'\\n\\n')", "'\\n')"),
    "no picture": lambda s: _sub(s, "team_comment", "col['evidence_line']]", "'']"),
    "no budget": lambda s: _sub(s, "tc_avail", "3900 -", "99999 -"),
    "team comment on every route": lambda s: _sub(s, "team_comment", "if col['route'] == 'team'", "if True"),
    "no Kết luận": lambda s: _sub(s, "tc_concl", "'*Kết luận:* '", "''"),
    "no return orders": lambda s: _sub(s, "r_lines", "for r in col['r_rets']", "for r in []"),
    "ict '!' not cleaned": lambda s: _sub(s, "c_cards", "'!', ''", "'!', '!'"),
    "ict braces not cleaned": lambda s: (_sub(s, "c_cards", "'{', '('", "'{', '{'"),
                                         _sub(s, "c_cards", "'}', ')'", "'}', '}'")),
}


def _form_problems(step: dict) -> list[str]:
    bad = []
    for name, over in (("one", {}), ("noimg", {"evidence_ref": ""}), ("other_route", {"route": "monitor"}),
                       ("many", {"cards": [{**CARD, "name": f"g{i} " + "x" * 300} for i in range(60)]}),
                       ("hostile", {"cards": [{**CARD, "name": "a!b|c{assignee}d"}]})):
        try:
            tc = _tc(step, **over)
        except Exception as exc:
            bad.append(f"{name}: engine {type(exc).__name__}")
            continue
        team = over.get("route", "team") == "team"
        if team != (tc != ""):
            bad.append(f"{name}: route")
        if tc and not (tc.count("{assignee}") == 1 and "\n\n" + ASK in tc and len(tc) <= 3900
                       and "*Kết luận:*" in tc and "*Trạng thái đơn trả:*" in tc):
            bad.append(f"{name}: form")
        if tc and (over.get("evidence_ref", "x") != "") != tc.endswith(IMG_LINE):
            bad.append(f"{name}: picture")
        if name == "hostile" and tc and (tc.count("!") != 2 or tc.count("|") != 1):
            bad.append("hostile: markup")
    return bad


def test_the_shipped_form_meets_the_invariants_and_each_mutation_is_caught():
    assert _form_problems(_step()) == []
    for label, mutate in TC_MUTANTS.items():
        step = copy.deepcopy(_step())
        mutate(step)
        assert _form_problems(step), label
