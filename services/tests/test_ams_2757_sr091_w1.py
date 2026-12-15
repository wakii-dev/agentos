"""#2757 SR-09.1 «Phân quyền IAM» (spec ams-sr-09-1 R-1, R-5, R-7, R-8, OQ-4, OQ-6, OQ-8): the W1 data rows that gate the
required data of step 2.1, route the three sample tickets (FADS-48640, TADS-66653, VADS-34660) and give SR-09.1 its
PL / Epic / Assignee = Monitor per project. SYNTHETIC paraphrases of the sample tickets (no real names, mails or codes).
Red when reverted: with the SR-09.1 required rows removed the gate asks nothing, and with the SR-09.1 keyword rows removed
the samples no longer route to SR-09.1. #2919: «hệ thống cần phân quyền» is a link OR an attached image (an any_of group of
two rows, folded by W1-01 s03r_required_values); red when the image row or the fold is removed.
"""
from __future__ import annotations
import json
import re
from pathlib import Path
import pytest
from services.tests._ams_required_check import required_check
from services.tests.test_ams_2578_inc12_w1_keywords import _score_row
from services.tests.test_ams_2077_sr223_routing import _table as _pack_table
PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
OVERLAY = PACKS / "authoring/ams-w1-ticket-coordination.json"
UC = "SR-09.1"
FIELDS = ["system", "inside_code", "email", "job_title", "purpose"]
IMG = [{"id": "1", "filename": "chung_tu_1.jpg", "mime_type": "image/jpeg"}]
def _pack():
    return json.loads(W1.read_text("utf-8"))
def _rows(name):
    return _pack_table(name, _pack())["rows"]
#: synthetic paraphrases of the sample tickets: (project, summary, description)
FADS = ("FADS", "Nhờ phân quyền user CSKH truy cập đơn hàng Ecom trên RSA",
        "Dear anh chị,\r\n\r\nCSKH cần hỗ trợ phân quyền truy cập user CSKH kiểm tra các đơn hàng RSA Ecom, hiện CSKH không có quyền truy cập "
        "nên rất bất tiện khi hỗ trợ KH. CSKH gởi lại clip thao tác trên [https://ict.example.test/] và các chức danh cần hỗ trợ bên dưới.\r\n\r\n"
        "Danh sách chức danh cần hỗ trợ :\r\n|{color:#000000}00510 - Quản Lý Giải Quyết Khiếu Nại {color}|\r\n"
        "|{color:#000000}00511 - Nhân Viên Giải Quyết Khiếu Nại {color}|")
TADS = ("TADS", "[LC247] Hỗ trợ phân quyền portal LC247 cho role Bác sĩ trưởng eCom",
        "Dear anh chị,\r\n\r\nNhờ anh chị hỗ trợ phân quyền vào portal LC247 cho các chức danh sau:\r\nChức danh: 01130-Bác sĩ trưởng eCom\r\n\r\n"
        "Chức năng tương tự acc: nv.mau01@fpt.com \r\nCảm ơn anh chị")
VADS = ("VADS", "Phân quyền vào app mRSA vaccine cho chức danh 01096 - NV Taskforce Vaccine",
        "||*Mô tả*|Dạ nhờ anh chị kiểm tra user ko được phân quyền vào app mRSA vaccine \\\\ User 40001 Nguyễn Văn A - nva.mau01@fpt.com "
        "\\\\ bạn khác 40002 thì có phân quyền (ảnh minh họa)|\n||*Người báo*|TESTER01|\n||*OA*|4286323096989563675|")
SAMPLES = {"FADS-48640": FADS, "TADS-66653": TADS, "VADS-34660": VADS}
def _w1_values_step(pack=None):
    wf = next(w for w in (pack or _pack())["workflows"] if w["id"] == "wf_ams_w1_01")
    return next(s for s in wf["definition"]["steps"] if s["id"] == "s03r_required_values")


def _check(summary, description, attachments=IMG, rows=None, comments=None, step=None):
    """The gate as W1-01 runs it: the skill (s03r_required), then the step that settles ``present`` /
    ``missing_text`` (s03r_required_values — #2919: it folds an ``any_of`` group into one item)."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    rules = [r for r in (rows if rows is not None else _rows("ams_required_fields")) if r["use_case"] == UC]
    (out,) = required_check([dict(use_case=UC, required=rules, provided={}, description=description, summary=summary,
                                  comments=comments or [], attachments=attachments, agent_comment_times=[])])
    row = {"rules": out["rules"], "initial_present": out["present"], "provided": out["provided"], "text": out["text"],
           "ticket_raw": out["ticket_raw"], "summary": summary, "description": description, "comments": comments or [],
           "excluded_indexes": out.get("_excluded_indexes", ""), "use_case": UC}
    done = asyncio.run(derive_column.execute((step or _w1_values_step())["params"], pd.DataFrame([row]),
                                             OpContext(expr=ExprEngine()))).iloc[0].to_dict()
    return {**out, "present": list(done["present"]), "missing_text": done["missing_text"],
            "complete": 1 if done["missing_text"] == "" else 0}
def _missing(out):
    return [r["field"] for r, p in zip(out["rules"], out["present"], strict=True) if p == 0]
def _route(text, project, rows=None):
    return _score_row(text, _rows("ams_use_case_keywords") if rows is None else rows, project=project)
# a ticket that states everything the sheet asks for at step 2.1
FULL = ("Phân quyền app mRSA cho nhân viên mới",
        "Nhờ anh chị phân quyền app mRSA https://rsa.example.test/ để xem đơn.\nUser 40003 - nva.mau02@fpt.com\nChức danh: 01096 - NV Taskforce")
def _full(**drop):
    summary, desc = FULL
    parts = {
        "system": "app mRSA https://rsa.example.test/",
        "inside_code": "\nUser 40003",
        "email": " - nva.mau02@fpt.com",
        "job_title": "\nChức danh: 01096 - NV Taskforce",
        "purpose": " để xem đơn",
    }
    text = "Nhờ anh chị phân quyền " + parts["system"] + parts["purpose"] + "." + parts["inside_code"] + parts["email"] + parts["job_title"]
    for k in drop:
        text = text.replace(parts[k], "")
    return summary, text
# ── required data (sheet step 2.1) ─────────────────────────────────────────────────────────────
def test_the_old_four_rows_are_gone_and_the_five_sheet_items_are_required_the_system_by_link_or_image():
    rows = [r for r in _rows("ams_required_fields") if r["use_case"] == UC]
    assert [r["field"] for r in rows] == ["system"] + FIELDS
    assert not {"target_user", "requested_role", "approval_confirmation", "requested_scope"} & {r["field"] for r in rows}
    # #2919 (R-1 «link HOẶC ảnh»): the system is ONE any_of group of two rows — the text row (a link or a picture word)
    # first, so its label / ask is the one asked; then the attached-image row
    assert [(r["field"], r["source"], r["tier"]) for r in rows[:2]] == [("system", "text", "any_of"),
                                                                       ("system", "image_attachment", "any_of")]
    assert rows[1]["pattern"] == "" and rows[1]["label"] == rows[0]["label"] and rows[1]["ask"] == rows[0]["ask"]
    texts = [rows[0]] + rows[2:]
    assert all(r["source"] == "text" and r["pattern"] and len(r["pattern"]) <= 200 for r in texts)
    assert all(r["tier"] == "" for r in rows[2:])
    assert all(r["ask"].strip() and re.search(r"[À-ỹ]", r["ask"]) for r in rows)
    assert [r["label"] for r in texts] == ["hệ thống cần phân quyền", "mã Inside", "mail @fpt.com", "chức danh", "mục đích"]


SHOT = [{"id": "10001", "filename": "screenshot-1.png", "mime_type": "image/png"}]  # the E2E ticket FADS-53341


@pytest.mark.parametrize("attachments", [SHOT, IMG, [{"id": "2", "filename": "he-thong", "mime_type": "image/jpeg"}],
                                         [{"id": "3", "filename": "Hệ thống.HEIC", "mime_type": ""}]])
def test_an_attached_image_alone_is_the_system_no_link_or_picture_word_needed(attachments):
    # #2919: FADS-53341 attached screenshot-1.png, wrote no link and no picture word, and W1-01 still asked for the system
    summary, desc = _full(system=True)
    from services.runtime.text_utils import strip_accents_vi

    assert not re.search(_system_rows()[0]["pattern"], strip_accents_vi(summary + "\n" + desc).lower())  # no link, no word
    out = _check(summary, desc, attachments=attachments)
    assert _missing(out) == [] and out["complete"] == 1, out["missing_text"]


@pytest.mark.parametrize("attachments", [[], [{"id": "4", "filename": "danh-sach.xlsx",
                                               "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}]])
def test_neither_a_link_nor_an_image_asks_for_the_system_once(attachments):
    summary, desc = _full(system=True)
    out = _check(summary, desc, attachments=attachments)
    assert _missing(out) == ["system"] and out["missing_text"] == "hệ thống cần phân quyền"
    asks = [r["ask"] for r, p in zip(out["rules"], out["present"], strict=True) if p == 0]
    assert asks == [_system_rows()[0]["ask"]]  # one question, the one of the text row (s03b_ask_reasons reads `present`)


def _system_rows(rows=None):
    return [r for r in (rows if rows is not None else _rows("ams_required_fields")) if r["use_case"] == UC and r["field"] == "system"]


def test_red_when_the_image_row_is_removed_an_attached_image_is_not_the_system():
    summary, desc = _full(system=True)
    rows = [r for r in _rows("ams_required_fields") if not (r["use_case"] == UC and r["source"] == "image_attachment")]
    assert _missing(_check(summary, desc, attachments=SHOT)) == []
    assert _missing(_check(summary, desc, attachments=SHOT, rows=rows)) == ["system"]


def test_red_when_w1_scores_each_row_alone_a_link_without_an_image_is_asked_again():
    """Reverted fold (s03r_required_values present = each row alone): the image row of the group is «missing» on a ticket
    with a link, and an image ticket still misses the text row — the two-row group would be asked twice / always."""
    import copy

    step = copy.deepcopy(_w1_values_step())
    present = next(d for d in step["params"]["derivations"] if d["as"] == "present")
    present["expr"] = ("[1 if cell_text(map_value('tier', r, '')) == 'optional' else col['row_present'][i] "
                       "for i, r in enumerate(col['rules'])]")
    summary, desc = _full()
    assert _missing(_check(summary, desc, attachments=[])) == []
    assert _missing(_check(summary, desc, attachments=[], step=step)) == ["system"]
    summary, desc = _full(system=True)
    assert _missing(_check(summary, desc, attachments=SHOT, step=step)) == ["system"]
    assert _missing(_check(summary, desc, attachments=[], step=step)) == ["system", "system"]
def test_a_ticket_with_everything_passes_the_gate_and_nothing_is_asked():
    summary, desc = _full()
    out = _check(summary, desc, attachments=[])
    assert out["complete"] == 1 and _missing(out) == [], out["missing_text"]
@pytest.mark.parametrize("absent", FIELDS)
def test_each_missing_item_is_asked_once_and_alone(absent):
    summary, desc = _full(**{absent: True})
    out = _check(summary, desc, attachments=[])
    assert _missing(out) == [absent] and out["complete"] == 0
def test_the_sample_tickets_are_gated_by_what_they_really_state():
    # FADS: a link and the job-title list, no Inside code, no mail, no stated purpose word besides «nên»
    assert _missing(_check(FADS[1], FADS[2], attachments=[])) == ["inside_code", "email"]
    # TADS: no link / image, a job title, a mail (the model account), no Inside code, no purpose
    assert _missing(_check(TADS[1], TADS[2], attachments=[])) == ["system", "inside_code", "purpose"]
    # VADS: user code + mail + job title in the title, an image mentioned; the purpose is not stated
    assert _missing(_check(VADS[1], VADS[2], attachments=IMG)) == ["purpose"]
@pytest.mark.parametrize("text", ["xem ở https://app.example.test/x", "http://10.0.0.1/portal"])
def test_the_system_row_accepts_a_link(text):
    summary, desc = _full(system=True)
    assert "system" not in _missing(_check(summary, desc + "\n" + text, attachments=[]))


@pytest.mark.parametrize("text", ["xem hình image-2026-09-17-09-55.png!", "làm theo ảnh chụp màn hình", "em gửi clip thao tác",
                                  "xem ảnh minh họa", "(ảnh chụp màn hình đính kèm)", "screenshot đính kèm", "video hướng dẫn"])
def test_words_about_a_picture_without_the_file_ask_for_the_system(text):
    """#3076 B (TADS-68709): «(ảnh chụp màn hình đính kèm)» with no file passed 2.1; only a real attachment is a picture."""
    summary, desc = _full(system=True)
    out = _check(summary, desc + "\n" + text, attachments=[])
    assert _missing(out) == ["system"] and out["missing_text"] == "hệ thống cần phân quyền"
    assert "system" not in _missing(_check(summary, desc + "\n" + text, attachments=IMG))


def test_the_system_text_row_is_a_link_only():
    rows = [r for r in _rows("ams_required_fields") if r["use_case"] == UC and r["field"] == "system"]
    assert [(r["source"], r["pattern"], r["tier"]) for r in rows] == [("text", "https?://", "any_of"), ("image_attachment", "", "any_of")]
def test_the_system_row_is_asked_when_there_is_neither_a_link_nor_a_picture_word():
    summary, desc = _full(system=True)
    assert "system" in _missing(_check(summary, desc + "\nem xin phân quyền app mRSA", attachments=[]))
@pytest.mark.parametrize("text,present", [
    ("User 40001", True), ("Mã Inside: 40001", True), ("mã NV 4001", True), ("nhân viên 123456", True), ("account: 40001", True),
    ("chức danh 01096 - NV Taskforce", False),            # a job-title code is not an Inside code
    ("00510 - Nhân viên Call Center", False),             # the digits come BEFORE the word
    ("User nva.mau01@fpt.com", False), ("User 1234567", False), ("User 123", False), ("bạn khác 40002", False),
])
def test_inside_code_needs_a_label_and_four_to_six_digits(text, present):
    out = _check("Phân quyền", text, attachments=[])
    assert ("inside_code" not in _missing(out)) is present, text
@pytest.mark.parametrize("text,present", [("Mail: nva.mau01@fpt.com", True), ("NVA.Mau_01-x@FPT.COM", True),
                                          ("nva@gmail.com", False), ("nva@fpt.com.vn.example", True), ("mail đuôi @fpt.com", False)])
def test_email_needs_a_fpt_com_address(text, present):
    assert ("email" not in _missing(_check("Phân quyền", text, attachments=[]))) is present, text
@pytest.mark.parametrize("text,present", [
    ("chức danh 01096 - NV Taskforce Vaccine", True), ("Chức danh: 01130-Bác sĩ trưởng eCom", True),
    ("Danh sách chức danh cần hỗ trợ :\r\n|00510 - Quản Lý|", True), ("Chức danh: Bác sĩ trưởng", True),
    ("cho chức danh này", False), ("NV Taskforce Vaccine 01096", False), ("chức danh 123456", False),
    # #3167 B (sheet r230): the name of the title alone is a title, with or without a colon
    ("Chức danh NV bán hàng đa nhiệm", True), ("Chức danh - NV bán hàng", True), ("Chức danh là Trưởng ca", True),
    ("|| Chức danh | NV bán hàng |", True), ("chức danh = Kế toán kho", True),
    ("chưa có chức danh", False), ("chức danh của người cần phân quyền", False), ("chức danh nào cũng được", False),
    ("chức danh: ", False), ("Chức danh", False),
])
def test_job_title_needs_the_label_with_a_code_or_a_name(text, present):
    assert ("job_title" not in _missing(_check("Phân quyền", text, attachments=[]))) is present, text
@pytest.mark.parametrize("text,present", [
    ("Mục đích: xem đơn hàng", True), ("để xem chi tiết đơn", True), ("lý do: nhân viên mới", True), ("bỏ số ghi nhầm", False),  # «nhầm» folds to «nham»: not a purpose word
    ("vì cần quyền", True), ("nên cần quyền", True), ("phục vụ công việc CSKH", True), ("nhờ anh chị phân quyền giúp em", False),
    ("Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ", False),  # the preamble of W1-01's own question is not a purpose
])
def test_purpose_needs_a_word_that_states_one(text, present):
    assert ("purpose" not in _missing(_check("Phân quyền", text, attachments=[]))) is present, text
def test_the_ask_texts_never_match_any_pattern_so_asking_never_satisfies_the_gate():
    # #2394: the question W1-04 posts must not itself make a field «present» (own pattern or a sibling's)
    from services.runtime.text_utils import strip_accents_vi
    rows = [r for r in _rows("ams_required_fields") if r["use_case"] == UC]
    combined = strip_accents_vi(" ".join(r["ask"] for r in rows)).lower()
    for r in (r for r in rows if r["pattern"]):  # the image row has no pattern: only an attachment makes it present
        assert not re.search(r["pattern"], strip_accents_vi(r["ask"]).lower()), (r["field"], r["ask"])
        assert not re.search(r["pattern"], combined), (r["field"], "combined asks")
def test_a_comment_of_the_requester_completes_the_data():
    summary, desc = _full(email=True, inside_code=True)
    out = _check(summary, desc, attachments=[], comments=[{"id": "1", "author": "reporter", "body": "User 40004 - nva.mau03@fpt.com",
                                                          "created": "2026-12-06T10:00:00.000+0700"}])
    assert _missing(out) == [], out["missing_text"]
def test_red_when_the_sr091_rows_are_removed_nothing_is_gated():
    summary, desc = _full(email=True)
    rows = [r for r in _rows("ams_required_fields") if r["use_case"] != UC]
    out = _check(summary, desc, attachments=[], rows=rows)
    assert out["has_rules"] == 0 and out["complete"] == 1  # without rows the missing mail is never asked
    assert _check(summary, desc, attachments=[])["complete"] == 0
# ── routing (sheet keywords «phân quyền», «check quyền», «kiểm tra phân quyền») ─────────────────
def _kw_rows():
    return [r for r in _rows("ams_use_case_keywords") if r["use_case"] == UC]
def _without_sr091():
    return [r for r in _rows("ams_use_case_keywords") if r["use_case"] != UC]
def _margin(scores):
    return scores[UC] - max((v for k, v in scores.items() if k != UC), default=0)
def test_the_sr091_keyword_rows_are_the_sheet_phrases_plus_iam_and_carry_no_old_iam_phrase():
    rows = _kw_rows()
    shown = [" ".join(r["all_of"]) for r in rows]
    assert len(rows) == 5 and all(r["project"] == "" for r in rows)
    # one exclusion list on every row: words owned by other access use cases (SR-10.1, SR-12.1, INC-17.2 …)
    excl = [{r["none_of"][0] for r in rows}.pop()]  # #2583: the «role» row keeps its own «(role» exclusion after this one
    assert len({r["none_of"][0] for r in rows}) == 1
    for word in ("quyền nhãn", "NCC", "PO", "Outside", "Confluence", "Jira", "tài liệu", "tailieu", "ePayment"):
        assert re.search(excl[0], word), word
    assert sum(1 for s in shown if "IAM" in s) == 1 and not [s for s in shown if "IAM" in s and "quy" not in s]
    assert [r["weight"] for r in rows] == [3, 3, 3, 0.25, 0.25]
    assert any("check" in s and "ki" in s for s in shown)
@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_the_three_sample_tickets_route_to_sr091_with_a_margin(name):
    project, summary, desc = SAMPLES[name]
    use_case, scores = _route(f"{summary}\n{desc}", project)
    assert use_case == UC, (name, scores)
    assert _margin(scores) >= 2, scores
@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_the_sample_titles_alone_route_to_sr091_without_a_tie(name):
    project, summary, _ = SAMPLES[name]
    use_case, scores = _route(summary, project)
    assert use_case == UC and _margin(scores) >= 2, (name, scores)
@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_the_samples_also_route_when_written_without_accents(name):
    from services.runtime.text_utils import strip_accents_vi
    project, summary, desc = SAMPLES[name]
    use_case, scores = _route(strip_accents_vi(f"{summary}\n{desc}"), project)
    assert use_case == UC, (name, scores)
@pytest.mark.parametrize("title", ["Check quyền user mới trên app", "Nhờ kiểm tra phân quyền của chị A", "Kiểm tra quyền truy cập RSA", "check phan quyen user"])
def test_other_sheet_phrases_route_to_sr091(title):
    for project in ("TADS", "VADS", "FADS"):
        use_case, scores = _route(title + "\nem cần hỗ trợ", project)
        assert use_case == UC, (title, project, scores)
@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_red_when_the_sr091_keyword_rows_are_removed_the_samples_leave_sr091(name):
    project, summary, desc = SAMPLES[name]
    assert _route(f"{summary}\n{desc}", project)[0] == UC
    assert _route(f"{summary}\n{desc}", project, _without_sr091())[0] != UC
NEG_CONFLUENCE = [
    ("phân quyền Confluence space cho user mới", "Nhờ anh chị phân quyền Confluence space cho user mới vào xem tài liệu"),
    ("Cấp quyền Jira project mới", "Nhờ phân quyền Jira project mới cho nhân viên"),
    ("Phân quyền truy cập tailieu space", "xin phân quyền xem tài liệu trên Confluence"),
]
@pytest.mark.parametrize("title,desc", NEG_CONFLUENCE)
def test_confluence_and_jira_access_requests_stay_with_sr101(title, desc):
    for project in ("TADS", "FADS", "VADS"):
        use_case, scores = _route(f"{title}\n{desc}", project)
        assert use_case == "SR-10.1", (title, project, scores)
        assert scores["SR-10.1"] > scores.get(UC, 0)
def _other_access_examples():
    """Every intent example of another workflow that talks about access («quyền»): the texts SR-09.1 could steal."""
    out = []
    for f in sorted(PACKS.glob("*.json")):
        for w in json.loads(f.read_text("utf-8")).get("workflows", []) or []:
            if w["id"].startswith(("wf_ams_sr_09_1", "wf_ams_w1_")):  # SR-09.1 itself; W1 = the intake, not a use case
                continue
            out += [(w["id"], e) for e in (w.get("intent") or {}).get("examples", []) if re.search(r"(?i)quy[eề]n|quyen", e)]
    return out


@pytest.mark.parametrize("wf_id,text", _other_access_examples())
def test_no_access_example_of_another_use_case_routes_to_sr091(wf_id, text):
    # owner rule (2026-12-08): SR-09.1 must not take tickets of another use case (SR-10.1, SR-12.1, INC-17.2 …).
    # Red when the SR-09.1 none_of is removed: «NCC chưa thấy được PO do chưa được phân quyền nhãn» goes to SR-09.1.
    from services.runtime.text_utils import strip_accents_vi
    for t in (text, strip_accents_vi(text)):
        use_case, scores = _route(t, "TADS")
        assert use_case != UC, (wf_id, t, scores)
# ── fields (PL / Epic / Assignee = Monitor per project, OQ-4) ───────────────────────────────────
def test_sr091_has_one_fields_row_per_project_with_assignee_monitor():
    rows = [r for r in _rows("ams_use_case_fields") if r["use_case"] == UC]
    by_project = {r["project"]: r for r in rows}
    assert len(rows) == 3 and set(by_project) == {"TADS", "FADS", "VADS"}
    assert (by_project["TADS"]["pl"], by_project["TADS"]["epic"]) == ("PL2.1", "TADS-2521")
    assert (by_project["FADS"]["pl"], by_project["FADS"]["epic"]) == ("8.ICT - Hệ thống khác", "FADS-815")
    assert (by_project["VADS"]["pl"], by_project["VADS"]["epic"]) == ("Vaccine", "VADS-604")
    assert all(r["assignee"] == "monitor" and r["monitor_only"] is True and r["monitor_ams_required"] is False for r in rows)
    assert all(re.fullmatch(rf"{r['project']}-\d+", r["epic"]) for r in rows)
def test_every_pl_of_the_fields_rows_is_a_known_pl_of_its_project():
    known = {(r["project"], r["pl"]) for r in _rows("ams_pl_tenant")}
    for r in (r for r in _rows("ams_use_case_fields") if r["use_case"] == UC):
        assert (r["project"], r["pl"]) in known, r
def test_every_pl_of_the_fields_rows_is_accepted_by_every_w1_pl_table():
    # #2757 B2: FADS uses "8.ICT - Hệ thống khác" in Jira (alongside the older "PL8. Hệ thống khác").
    # Every table W1-02 reads to accept / map a PL per project must know the SR-09.1 PL.
    fields = [r for r in _rows("ams_use_case_fields") if r["use_case"] == UC]
    for table in ("ams_pl_tenant", "ams_pl_chain", "ams_assignee_by_pl"):
        known = {(r["project"], r["pl"]) for r in _rows(table)}
        for r in fields:
            assert (r["project"], r["pl"]) in known, (table, r)
    old, new = "PL8. Hệ thống khác", "8.ICT - Hệ thống khác"
    for table, keys in (("ams_pl_tenant", ("tenant",)), ("ams_pl_chain", ("chain",)),
                        ("ams_assignee_by_pl", ("assignee_role",))):
        by_pl = {r["pl"]: r for r in _rows(table) if r["project"] == "FADS"}
        assert {k: by_pl[new][k] for k in keys} == {k: by_pl[old][k] for k in keys}, table


def test_no_pl_row_of_sr091_names_a_person_so_w1_02_never_replaces_the_monitor_assignee():
    # Assignee = Monitor is set once at the scan (ams_use_case_fields monitor_only = true). In a conclusion lane
    # W1-02 s02e_transform writes assignee_final = assignee or pl_assignee or ...: a person on the PL row of a
    # SR-09.1 project would overwrite the Monitor. Every such PL row must name nobody (or several people).
    fields = [r for r in _rows("ams_use_case_fields") if r["use_case"] == UC]
    by_pl = _rows("ams_assignee_by_pl")
    for f in fields:
        people = [r["assignee"] for r in by_pl if r["project"] == f["project"] and r["pl"] == f["pl"]]
        assert not (len(people) == 1 and people[0]), (f["project"], f["pl"], people)


def test_the_route_is_unchanged_needs_no_confirmation_and_does_not_conclude_in_w1():
    (row,) = [r for r in _rows("ams_use_case_routes") if r["use_case"] == UC]
    assert row == {"use_case": UC, "workflow_id": "wf_ams_sr_09_1", "needs_confirmation": 0, "concludes": False}
# ── versions ───────────────────────────────────────────────────────────────────────────────
def test_versions_follow_the_changed_tables_and_the_overlay_carries_w1_01():
    pack = _pack()
    versions = {t["name"]: t["version"] for t in pack["tables"]}
    # #2919: 1.25.0 = the system row of SR-09.1 is an any_of group (text + image_attachment); the other three are ci's
    assert (versions["ams_required_fields"], versions["ams_use_case_keywords"], versions["ams_use_case_fields"],
            versions["ams_use_case_routes"]) == ("1.55.0", "1.51.0", "1.60.0", "1.25.0")  # #2954: 1.38.0 = SR-09.1 asks «thiếu …»
    w01 = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")["version"]
    assert w01 == "1.153.1"
    assert json.loads(OVERLAY.read_text("utf-8"))["workflows"]["wf_ams_w1_01"]["version"] == w01
    assert next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")["version"] == "2.1.1"  # #3172; W1-02 reads the three PL tables (8.ICT row added)
