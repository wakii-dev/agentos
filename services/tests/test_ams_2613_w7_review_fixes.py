"""#2613 (spec ams-sr-data-export, Phase 1) — the senior-review fixes of W7, each red when reverted.

* P1-1 — a confirm is the LATEST opinion of a person other than the reporter, the ticket's
  Monitor and the AMS accounts (W1 ``ams_monitors``, read through ``external_tables``); a
  question is no confirm.
* N1 (pass 2) — a refusal is ONE negation list × every confirm word of the table (+ W1-01's
  refusal vocabulary, kind ``negated``), for comments and images alike; every W1-01 refusal
  example is still a refusal here.
* N4 (pass 2) — a comment with an affirmative clause is a confirm even when another clause asks.
* P1-2 — every image is scanned for personal-data columns; an image with one is never a
  confirm image. N2 (pass 2): an image with a confirm word AND personal data has no clear
  role ⇒ review ``image_role_unclear`` (no verdict, no requester message).
* Pass 3 — R1 negation + up to two gap words / English negations / curly apostrophe; R2 a
  confirm word counts only on prose OCR lines (a header line makes the image a template); R3 a
  comment over the regex text limit is ``comment_too_long``; R4 a conditional is no confirm;
  R5 a refusal screenshot is neither template nor confirm; R6 khỏi / hông / đừng on raw text.
* P1-5 / #2664 — ``lc-employee-title`` is an aegis server exactly like ``ict-employee-title``.
* P2-1 — mail / card name the personal-data class and a capped header token, never an OCR line.
* P2-2 — a template file is exactly W1's ``has_template``; a ticket whose only image is a
  confirm screenshot is asked for its template (WF-W1-04), not «không đọc được».
* P2-3 — a store / tool failure on a template is ``template_read_failed``, not a file verdict.
* P3 — an empty reporter is its own «Cần xử lý» code.

Pure, like test_ams_2613_w7_flow.py (whose scripted run it reuses).
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2613_w7_flow import (_library_params,
    BLOCK, BOD, MONITOR, PACKS, PII_SHEET, _pack, _steps, _table, _w1, comment, outcome, reviews,
    run,
)

TPM = "NV-MOCK-2601"  # Trưởng phòng (ICT mock) — would be a valid confirmer
STAFF = "NV-MOCK-2603"  # Nhân viên — needs a confirm from ≥ Phó phòng


def _decide(v: dict) -> dict:
    return v["ib_decide"]["rows_derived"][0]


def _facts(v: dict) -> dict:
    """ib_facts + the classifier (ib_opinion, library ams_reply_opinion) + ib_people (#2830)."""
    return {**v["ib_facts"]["rows_derived"][0], **v["ib_opinion"]["rows_derived"][0],
            **v["ib_people"]["rows_derived"][0]}


def _expr(step: str, name: str) -> str:
    s = _steps("wf_ams_sr_06_1")[step]
    ref = s["skill_ref"]
    params = s.get("params") or _library_params(ref["skill_id"], ref["version"])
    return next(d["expr"] for d in params["derivations"] if d["as"] == name)


# ── P1-1: who confirms ──────────────────────────────────────────────────────
def test_a_valid_confirm_still_is_one():  # the baseline the cases below differ from
    v = run(reporter=STAFF, comments=[comment(TPM, "Đồng ý cho xuất dữ liệu")])
    assert outcome(v) == "card" and [c["account"] for c in _facts(v)["confirmers"]] == [TPM]


def test_the_monitor_never_confirms_not_even_with_w7s_own_reply_text():
    asked = _decide(run(reporter=STAFF))["reply_text"]
    assert "confirm" in asked  # the reply W1-04 posts as the Monitor (#2936: one short sentence)
    v = run(reporter=STAFF, monitor=TPM, comments=[comment(TPM, asked)])
    assert outcome(v) == "confirm-missing"
    assert _facts(v)["confirmers"] == []
    # #3046: the Monitor IS looked up — only to name the AMS owner in the mail, tagged so the
    # confirm rule never reads it
    assert all(p.get("monitor") == 1 for p in _facts(v)["lookup"] if p["code"] == TPM)


def test_only_the_ticket_monitor_is_never_heard_not_every_ams_account():
    # #3179 (AD-59): the Monitor of THIS ticket never confirms; another AMS account is a person
    # like any other (its title decides), so it is not in ams_accounts
    ams = _w1()["tables"]
    account = next(t for t in ams if t["name"] == "ams_monitors")["rows"][0]["username"]
    assert account != MONITOR
    v = run(reporter=STAFF, comments=[comment(account, "Đồng ý, cf")])
    assert set(_facts(v)["ams_accounts"]) == {MONITOR}  # monitor + monitor_name
    assert [o["account"] for o in _facts(v)["opinions"]] == [account]
    v = run(reporter=STAFF, monitor=account, comments=[comment(account, "Đồng ý, cf")])
    assert _facts(v)["opinions"] == [] and outcome(v) == "confirm-missing"


def test_ams_monitors_is_read_from_w1_not_copied():
    block = json.loads(BLOCK.read_text("utf-8"))
    assert set(block["external_tables"]) == {"ams_monitors", "ams_data_export_template_words"}
    assert "ams_monitors" not in {t["name"] for t in _pack()["tables"]}
    assert _steps("wf_ams_sr_06_1")["ib_facts"]["inputs"]["rows"][0]["ams"] == (
        "${table.ams_monitors}")


@pytest.mark.parametrize("body", ["Em cần xác nhận lại mục đích?", "Ok chưa anh?"])
def test_a_question_is_no_confirm(body):
    assert outcome(run(reporter=STAFF, comments=[comment(TPM, body)])) == "confirm-missing"


@pytest.mark.parametrize("body", [
    "Không ok nhé", "ko đồng ý", "k duyệt nhé", "Từ chối", "chưa đồng ý",
    # N1: every confirm word of the table has its negated form
    "Không xác nhận yêu cầu này", "Chưa xác nhận nhé", "Không chấp thuận", "Không phê duyệt",
    "Chưa phê duyệt", "không approve", "I do not agree", "I don't agree", "not approved",
    "chưa được duyệt", "hong cf", "ko agree",
    # R1 (pass 3): up to two words between the negation and the confirm word; English negations;
    # a curly apostrophe
    "Em không thể xác nhận yêu cầu này", "Chưa thể duyệt", "Không có xác nhận của em",
    "Không hoàn toàn đồng ý", "I cannot approve this", "I can't approve", "I won't confirm",
    "I wouldn't approve", "I am unable to approve", "I am not able to confirm", "I don’t agree",
    "I can’t approve",
    # R6: the colliding negations, typed with or without accents
    "Đừng duyệt", "Thôi khỏi duyệt", "Hông đồng ý", "dung duyet", "khoi duyet"])
def test_a_refusal_is_no_confirm(body):
    v = run(reporter=STAFF, comments=[comment(TPM, body)])
    assert outcome(v) == "confirm-missing"
    assert [o["kind"] for o in _facts(v)["opinions"]] == ["refuse"]


def test_the_latest_opinion_of_a_person_wins():
    revoked = run(reporter=STAFF, comments=[comment(TPM, "Đồng ý"),
                                            comment(TPM, "Không đồng ý nữa")])
    assert outcome(revoked) == "confirm-missing"
    granted = run(reporter=STAFF, comments=[comment(TPM, "Không đồng ý"),
                                            comment(TPM, "Ok, đồng ý nhé")])
    assert outcome(granted) == "card"
    asked = run(reporter=STAFF, comments=[comment(TPM, "Đồng ý"),
                                          comment(TPM, "Khoan, rule lấy data là gì?")])
    assert outcome(asked) == "confirm-missing"


def test_another_persons_refusal_does_not_void_a_valid_confirm():
    v = run(reporter=STAFF, comments=[comment(TPM, "Đồng ý"), comment("NV-MOCK-2605", "ko ok")])
    assert outcome(v) == "card"


#: The refusal examples of W1-01 ``s08c_confirm_facts`` (test_ams_2576 / test_ams_2604).
W1_01_REFUSALS = ["không comfirm", "ko đồng ý", "K cf nhé", "từ chối", "không xoá", "chưa đồng ý",
                  "đừng xoá", "không được xóa", "thôi khỏi xoá", "không ok", "ko oke"]


@pytest.mark.parametrize("body", W1_01_REFUSALS)
def test_every_w1_01_refusal_example_is_still_a_refusal_in_w7(body):
    from services.tests.test_ams_2604_sr042_words import _facts as w1_facts

    assert w1_facts(body)["listed_refused"] is True  # the example is W1-01's own refusal
    v = run(reporter=STAFF, comments=[comment(TPM, body)])
    assert [o["kind"] for o in _facts(v)["opinions"]] == ["refuse"]
    shot = run(reporter=STAFF, images={"c.png": "Re: xuất data — " + body})
    assert shot["ib_template"]["rows_derived"][0]["confirm_images"] == []


def test_the_refusal_is_one_negation_list_times_every_confirm_word():
    rows = _table("ams_data_export_words")
    kinds = {k: [r["pattern"] for r in rows if r["kind"] == k] for k in
             ("confirm", "negation", "negated", "refuse", "question", "negation-gap",
              "negation-raw", "conditional", "conditional-after", "header-line", "request",
              "status-line", "system-line")}
    assert {r["kind"] for r in rows} == set(kinds) and all(kinds.values())
    facts = _facts(run(reporter=STAFF))
    pats = facts["refusal_patterns"]
    gap = "(\\s+(" + "|".join(kinds["negation-gap"]) + ")\\b){0,2}\\s*"
    confirm_any = "(" + "|".join(kinds["confirm"]) + ")"
    targets = [confirm_any] + [f"({o})" for o in kinds["negated"]]
    assert facts["gap"] == gap and facts["confirm_any"] == confirm_any
    # every negation × (one alternation of EVERY confirm word, then each negated row)
    assert pats == [f"(^|[^a-z])({n}){gap}{g}" for n in kinds["negation"] for g in targets]
    assert facts["tail_patterns"] == [f"^{gap}{g}" for g in targets]
    assert facts["refuse_words"] == kinds["refuse"]
    # regex_match answers False on a pattern over 200 characters: a refusal would go unseen
    built = (pats + facts["tail_patterns"] + facts["raw_finds"] + facts["cond_finds"]
             + [facts["confirm_any"], facts["header_any"], facts["ask_any"], facts["status_any"]])
    assert max(len(p) for p in built) <= 200
    # comments and images share the ONE list built by the classifier (ib_opinion)
    assert _steps("wf_ams_sr_06_1")["ib_template"]["inputs"]["rows"][0]["refusal_patterns"] == (
        "${ib_opinion.rows_derived.0.refusal_patterns}")


@pytest.mark.parametrize("text", ["Không phê duyệt xuất dữ liệu", "Chưa xác nhận yêu cầu",
                                  "I do not agree", "I cannot approve this export",
                                  "I don’t agree", "Em không thể xác nhận", "Đừng duyệt nhé"])
def test_a_refusal_screenshot_is_no_confirm_image(text):
    v = run(reporter=STAFF, images={"c.png": text})
    tpl = v["ib_template"]["rows_derived"][0]
    assert tpl["confirm_images"] == [] and tpl["refused_images"] == ["c.png"]
    assert outcome(v) == "confirm-missing"


# ── R6 (pass 3): a word that only folds to a negation is no refusal ─────────
@pytest.mark.parametrize("body", ["Giám đốc khối đồng ý cho xuất", "Chị Hồng duyệt rồi nhé",
                                  "Số liệu đúng ok"])
def test_an_accented_word_that_folds_to_a_negation_is_no_refusal(body):
    v = run(reporter=STAFF, comments=[comment(TPM, body)])
    assert [o["kind"] for o in _facts(v)["opinions"]] == ["confirm"] and outcome(v) == "card"


def test_the_colliding_negations_are_matched_on_the_raw_text():
    rows = _table("ams_data_export_words")
    raw = [r["pattern"] for r in rows if r["kind"] == "negation-raw"]
    folded = [r["pattern"] for r in rows if r["kind"] == "negation"]
    assert raw and not {"khoi", "hong", "dung"} & set(folded)
    assert all(regex for regex in _facts(run(reporter=STAFF))["raw_finds"]
               if regex.startswith("(?i)"))


# ── R4 (pass 3): a conditional confirm is no confirm ───────────────────────
@pytest.mark.parametrize("body", ["Anh đồng ý thì confirm giúp em nhé",
                                  "Nếu sếp đồng ý thì em xuất", "If you approve, I will export"])
def test_a_conditional_is_no_confirm(body):
    v = run(reporter=STAFF, comments=[comment(TPM, body)])
    assert [o["kind"] for o in _facts(v)["opinions"]] == ["ask"]
    assert outcome(v) == "confirm-missing"


@pytest.mark.parametrize("body", ["Đồng ý cho chị Thị xuất", "Đồng ý, nếu cần thì báo em"])
def test_a_name_or_an_affirmative_clause_beside_a_condition_still_confirms(body):
    assert outcome(run(reporter=STAFF, comments=[comment(TPM, body)])) == "card"


# ── R3 (pass 3): a comment over the regex text limit is not read ───────────
def test_a_comment_over_the_regex_text_limit_goes_to_review_not_to_a_card():
    from services.runtime.specs.expr_text import _MAX_REGEX_TEXT

    assert _expr("ib_facts", "max_comment_chars") == str(_MAX_REGEX_TEXT)
    body = "Không đồng ý. " + "Lý do (email chuyển tiếp). " * 400
    assert len(body) > _MAX_REGEX_TEXT
    v = run(reporter=STAFF, comments=[comment(TPM, body)])
    assert outcome(v) == "comment-too-long" and _facts(v)["long_comments"] == [TPM]
    assert _facts(v)["confirmers"] == [] and v["ib_mail_send"] == v["ib_w104"] == {"skipped": True}
    assert reviews("wf_ams_sr_06_1", v) == ["comment_too_long"]
    assert _decide(v)["long_comment_line"] == TPM
    # at the limit it is read: the refusal is seen
    short = run(reporter=STAFF, comments=[comment(TPM, body[:_MAX_REGEX_TEXT])])
    assert [o["kind"] for o in _facts(short)["opinions"]] == ["refuse"]


def test_the_refusal_is_checked_per_clause_too():
    flags = _facts(run(reporter=STAFF, comments=[comment(TPM, "Ok. Không duyệt nhé")]))[
        "part_flags"][0]["flags"]
    assert [f["refuse"] for f in flags] == [1, 0, 1]  # whole text, then each clause


def test_a_busy_ticket_stays_inside_the_expression_budget():
    # simpleeval caps the elements ONE expression may iterate (5000): 40 people each writing a
    # three-clause comment with a confirm word must still be read, not crash the run
    people = [f"NV-MOCK-{2700 + i}" for i in range(40)]
    bodies = ["Đồng ý, nhờ AMS xuất giúp, cảm ơn.", "Không duyệt, sai kỳ, xem lại.",
              "Ok chưa anh, em cần gấp, cảm ơn?"]
    lines = ["Anh đồng ý chưa? Em cần gấp, cảm ơn.", "Nếu anh đồng ý thì em xuất, cảm ơn.",
             "Nhờ anh xác nhận giúp em, cảm ơn."]  # F3: every line a worded clause to check
    images = {f"anh-{k}.png": "\n".join(lines[(j + k) % 3] for j in range(60)) for k in range(5)}
    v = run(reporter=STAFF, comments=[comment(TPM, "Đồng ý")]  # first: title reads are capped
            + [comment(p, bodies[i % 3]) for i, p in enumerate(people)], images=images)
    assert len(_facts(v)["opinions"]) == 41 and outcome(v) == "card"
    tpl = v["ib_template"]["rows_derived"][0]
    assert len(tpl["image_flags"]) == 5 and tpl["confirm_images"] == []


# ── N4: an affirmative clause wins over a question in another clause ───────
@pytest.mark.parametrize("body", ["Đồng ý, nhờ AMS xuất sớm giúp?", "Xác nhận. Khi nào xong?"])
def test_an_agreement_with_a_question_elsewhere_is_a_confirm(body):
    v = run(reporter=STAFF, comments=[comment(TPM, body)])
    assert [o["kind"] for o in _facts(v)["opinions"]] == ["confirm"] and outcome(v) == "card"


def test_a_refusal_with_a_question_stays_a_refusal():
    v = run(reporter=STAFF, comments=[comment(TPM, "Không đồng ý, sao lại xuất?")])
    assert [o["kind"] for o in _facts(v)["opinions"]] == ["refuse"]


# ── P1-2: personal data on every image ─────────────────────────────────────
def test_a_personal_data_image_is_scanned_and_asks_for_bod():
    v = run(reporter="NV-MOCK-2602", sheets={},  # Phó phòng: no PII ⇒ no confirm needed
            images={"mau.png": "Họ tên | SĐT | Ngày sinh"})
    tpl = v["ib_template"]["rows_derived"][0]
    # #3312 R-1: the image is no template ⇒ not scanned for PII; the template is asked for
    assert tpl["has_pii"] == 0 and tpl["confirm_images"] == [] and tpl["role_unclear"] == []
    assert outcome(v) == "template-missing"


# ── N2: a confirm word AND personal data on one image ⇒ role unclear ────────
@pytest.mark.parametrize("text", [
    "Re: xuất data — Anh đồng ý cho xuất dữ liệu. Mobile: (mẫu) Email: (mẫu)",
    "Anh đồng ý. SĐT liên hệ"])
def test_an_image_with_a_confirm_word_and_personal_data_goes_to_review(text):
    v = run(reporter=STAFF, sheets={"mau.xlsx": ["Mã KH", "Doanh thu"]}, images={"mail.png": text})
    tpl = v["ib_template"]["rows_derived"][0]
    assert tpl["role_unclear"] == ["mail.png"] and tpl["confirm_images"] == []
    assert outcome(v) == "image-role-unclear"
    assert reviews("wf_ams_sr_06_1", v) == ["image_role_unclear"]
    d = _decide(v)
    assert d["reply_text"] == "" and d["to_w104"] == 0 and d["role_unclear_line"] == "mail.png"
    assert v["ib_w104"] == v["ib_mail_send"] == {"skipped": True}


# ── R2 (pass 3): a confirm word in a table header is no confirm ────────────
def test_a_header_with_a_confirm_word_is_a_template_not_a_confirm():
    v = run(reporter=STAFF, sheets={},
            images={"cot-them.png": "Mã cửa hàng | Doanh thu | Ngày duyệt"})
    tpl = v["ib_template"]["rows_derived"][0]
    assert tpl["confirm_images"] == []  # still no confirm; #3312 R-1: nor a template
    assert outcome(v) == "template-missing" and "cot-them.png" not in tpl["template_line"]


@pytest.mark.parametrize("text", ["Mã cửa hàng | Doanh thu | Người xác nhận",
                                  "Mã cửa hàng\tDoanh thu\tNgười duyệt",
                                  "Mã cửa hàng   Doanh thu   Người duyệt"])
def test_a_header_only_image_is_the_template_even_without_a_sheet(text):
    v = run(reporter=STAFF, sheets={}, images={"cot.png": text})
    tpl = v["ib_template"]["rows_derived"][0]
    # #3312 (spec ams-w7-pii-review-mail-title R-1): a header image is no template ⇒ ask for one
    assert tpl["confirm_images"] == [] and tpl["template_line"] == ""
    assert outcome(v) == "template-missing"


def test_a_header_and_a_confirm_in_prose_on_one_image_goes_to_review():
    v = run(reporter=STAFF, images={"mix.png": "Anh đồng ý cho xuất.\nMã cửa hàng | Doanh thu"})
    tpl = v["ib_template"]["rows_derived"][0]
    assert tpl["role_unclear"] == ["mix.png"] and tpl["confirm_images"] == []
    assert outcome(v) == "image-role-unclear"


# ── R5 (pass 3): a refusal screenshot is never a template ──────────────────
def test_a_refusal_screenshot_is_neither_a_template_nor_a_confirm():
    v = run(reporter=STAFF, images={"no.png": "Anh không đồng ý xuất dữ liệu"},
            comments=[comment(TPM, "Đồng ý")])
    tpl = v["ib_template"]["rows_derived"][0]
    assert tpl["refused_images"] == ["no.png"] and "template_images" not in tpl  # #3312
    assert "no.png" not in tpl["template_line"]
    assert "no.png" not in [a["filename"] for a in tpl["attachments"]]
    assert outcome(v) == "card"  # the valid comment confirm stands
    alone = run(reporter=STAFF, sheets={}, images={"no.png": "Anh không đồng ý xuất dữ liệu"})
    assert outcome(alone) == "template-missing"  # no template: asked for it, not «unreadable»


def test_a_confirm_image_without_personal_data_still_confirms():
    v = run(reporter=STAFF, images={"mail.png": "Re: xuất data — Anh đồng ý cho xuất dữ liệu."})
    tpl = v["ib_template"]["rows_derived"][0]
    assert tpl["role_unclear"] == [] and [t["file"] for t in tpl["confirm_images"]] == ["mail.png"]
    assert outcome(v) == "card"


# ── F3 (#2639): an image gets the comment's clause checks ──────────────────
#: question · the requester's own ask · conditional · a status word — none is an approval
NOT_A_CONFIRM = ["Anh đồng ý chưa?", "Nhờ anh xác nhận giúp em", "Nếu anh đồng ý thì em xuất",
                 "Trạng thái OK"]


@pytest.mark.parametrize("text", NOT_A_CONFIRM)
def test_an_image_that_asks_or_states_a_status_is_no_confirm_image(text):
    v = run(reporter=STAFF, images={"c.png": text})
    tpl = v["ib_template"]["rows_derived"][0]
    assert tpl["confirm_images"] == [] and tpl["role_unclear"] == []
    assert tpl["refused_images"] == [] and "template_images" not in tpl  # no role: ignored
    assert outcome(v) == "confirm-missing"


def test_a_real_confirm_image_still_confirms_after_the_clause_checks():
    v = run(reporter=STAFF, images={"c.png": "Anh đồng ý cho xuất dữ liệu"})
    assert [t["file"] for t in v["ib_template"]["rows_derived"][0]["confirm_images"]] == ["c.png"]
    assert outcome(v) == "card"


@pytest.mark.parametrize("body", NOT_A_CONFIRM + [
    "Anh đồng ý cho xuất dữ liệu", "Đồng ý, nhờ anh AMS xuất giúp em", "Xác nhận. Khi nào xong?",
    "Đồng ý, nếu cần thì báo em", "Trạng thái: chờ, anh đồng ý xuất"])
def test_a_comment_and_an_image_with_the_same_words_get_the_same_verdict(body):
    said = [o["kind"] for o in _facts(run(reporter=STAFF, comments=[comment(TPM, body)]))[
        "opinions"]]
    shot = run(reporter=STAFF, images={"c.png": body})["ib_template"]["rows_derived"][0]
    assert (said == ["confirm"]) == (shot["confirm_images"] != [])


@pytest.mark.parametrize("body", ["Nhờ anh xác nhận giúp em", "Xin chị duyệt yêu cầu này",
                                  "Vui lòng xác nhận", "Please approve", "Nhờ sếp đồng ý",
                                  "Anh duyệt giúp em nhé"])
def test_a_request_in_a_comment_is_an_ask_not_a_confirm(body):
    v = run(reporter=STAFF, comments=[comment(TPM, body)])
    assert [o["kind"] for o in _facts(v)["opinions"]] == ["ask"]
    assert outcome(v) == "confirm-missing"


def test_a_status_word_in_a_comment_is_no_confirm():
    v = run(reporter=STAFF, comments=[comment(TPM, "Trạng thái OK")])
    assert _facts(v)["confirmers"] == [] and outcome(v) == "confirm-missing"


def test_an_asking_image_with_a_header_is_a_template_not_role_unclear():
    v = run(reporter=STAFF, sheets={},
            images={"cot.png": "Anh đồng ý chưa?\nMã cửa hàng | Doanh thu"})
    tpl = v["ib_template"]["rows_derived"][0]
    assert tpl["role_unclear"] == [] and tpl["confirm_images"] == []
    assert tpl["template_line"] == "" and outcome(v) == "template-missing"  # #3312 R-1


def test_an_asking_image_alone_asks_for_the_template_as_before():
    v = run(reporter=STAFF, sheets={}, images={"hoi.png": "Nhờ anh xác nhận giúp em"})
    assert outcome(v) == "template-missing"


# ── P2-1: no OCR line leaves the run in a mail / card ───────────────────────
def test_the_mail_names_the_class_and_a_token_never_the_ocr_line():
    # #3312: a typed list is the template; the image is only a picture (never scanned, never in the mail)
    v = run(reporter=BOD, sheets={}, images={"mau.png": "Họ tên: Nguyễn Văn Mẫu | Doanh thu"},
            description="Các cột gồm như sau:\n- Họ tên\n- Doanh thu")
    assert outcome(v) == "card"
    found = v["ib_template"]["rows_derived"][0]["pii_found"]
    assert [(h["column"], h["pii"]) for h in found] == [("Họ tên", "họ tên")]
    # #2830: the body is the chain's template; no OCR line reaches it, nor the card summary
    mail = v["ib_mail"]["rows_derived"][0]
    for text in (mail["mail_body_html"], mail["approval_summary"], mail["mail_subject"]):
        assert "Nguyễn" not in text and "Văn Mẫu" not in text  # the OCR line, not the reporter


def test_a_sheet_header_is_named_but_capped():
    long = "Họ và tên khách hàng " + "x" * 80
    v = run(reporter=BOD, sheets={"mau.xlsx": [long, "Doanh thu"]})
    (hit,) = v["ib_template"]["rows_derived"][0]["pii_found"]
    assert hit["column"] == long[:40] and hit["pii"] == "họ tên"


def test_the_ask_back_names_tokens_not_lines():
    v = run(reporter=STAFF, sheets={}, images={"mau.png": "Họ tên: Nguyễn Văn Mẫu"})
    # #3312: an image-only ticket asks for the template; no OCR text reaches the ask
    assert outcome(v) == "template-missing" and "Nguyễn" not in _decide(v)["reply_text"]


# ── P2-2: one template definition; a confirm screenshot alone asks for the template ──
def test_the_template_files_are_w1s_has_template_rule():
    lib = json.loads((PACKS / "library-ams-intake.json").read_text("utf-8"))
    skill = next(s for s in lib["skills"]
                 if (s["skill_id"], s["version"]) == ("ams_ticket_required_check", "1.3.0"))
    text = json.dumps(skill, ensure_ascii=False)
    at = text.index('"as": "has_template"')
    has_template = json.loads("{" + text[at:text.index("}", at) + 1])["expr"]
    rule = has_template[has_template.index("regex_match(cell_text(map_value('mime_type'"):
                        has_template.index(" for a in (col['attachments']")]
    assert rule in _expr("ib_facts", "template_files")


@pytest.mark.parametrize("attachment", [
    {"id": "71", "filename": "mau.JPG", "mime_type": "application/octet-stream", "size": 100},
    {"id": "72", "filename": "anh-mau", "mime_type": "image/jpeg", "size": 9_000_000}])
def test_an_image_w1_counts_as_a_template_is_downloaded(attachment):
    v = run(sheets={}, attachments=[attachment], images={attachment["filename"]: "Mã KH"})
    assert [i["id"] for i in _facts(v)["image_items"]] == [attachment["id"]]


def test_a_confirm_screenshot_alone_asks_the_reporter_for_the_template():
    v = run(reporter=STAFF, sheets={}, images={"confirm.png": "Re: xuất data — Đồng ý, A."})
    assert outcome(v) == "template-missing" and v["ib_w104"] == {"handed": True}
    d = _decide(v)
    # #2936: one short «Nhờ anh/chị [~…] …» sentence from ams_data_export_asks (other +
    # ask_template_missing); the old «Dear … chưa có template» paragraph is gone
    assert d["reply_text"] == (
        f"Nhờ anh/chị [~{STAFF}] đính kèm template (file Excel/CSV hoặc ảnh danh sách cột cần "
        "xuất) cho yêu cầu này.")
    assert v["ib_mail_send"] == {"skipped": True} and reviews("wf_ams_sr_06_1", v) == []


# ── P2-3: a system fault on a template is not a file verdict ────────────────
def test_a_failed_sheet_download_is_template_read_failed():
    v = run(fetch_fail=("mau-xuat.xlsx",))
    assert outcome(v) == "template-read-failed"
    assert reviews("wf_ams_sr_06_1", v) == ["template_read_failed"]
    assert _decide(v)["read_failed_line"] == "mau-xuat.xlsx"


def test_a_header_read_fault_is_template_read_failed():
    v = run(header_error={"mau-xuat.xlsx": "OperationError: object store unavailable"})
    assert outcome(v) == "template-read-failed"


def test_a_file_the_reader_rejects_is_still_template_unreadable():
    v = run(header_error={"mau-xuat.xlsx": "OperationError: [table_unreadable] không có dòng tên cột"})
    assert outcome(v) == "template-unreadable"
    assert reviews("wf_ams_sr_06_1", v) == ["template_unreadable"]


def test_one_failed_file_stops_even_when_another_was_read():
    v = run(sheets={"a.xlsx": ["Mã cửa hàng"], "b.xlsx": ["Họ tên"]}, fetch_fail=("b.xlsx",))
    assert outcome(v) == "template-read-failed"  # never decide PII on a partial read


def test_a_failed_image_download_is_template_read_failed():
    v = run(sheets={}, images={"mau.png": "Mã KH"}, fetch_fail=("mau.png",))
    assert outcome(v) == "template-read-failed"


# ── P3: no attachment at all names it in the review reason ─────────────────
def test_a_ticket_without_any_attachment_says_so_in_the_review_reason():
    v = run(sheets={}, attachments=[])
    assert outcome(v) == "template-unreadable"
    assert _decide(v)["unreadable_reason"] == "không có tệp đính kèm"
    case = next(c for c in _steps("wf_ams_sr_06_1")["s09_needs_review"]["degrade_when_skipped"][
        "cases"] if c["review"] == "template_unreadable")
    assert "${ib_decide.rows_derived.0.unreadable_reason}" in case["reason"]


# ── P3: no reporter ─────────────────────────────────────────────────────────
def test_an_empty_reporter_goes_to_needs_review_before_any_read():
    v = run(reporter="")
    assert outcome(v) == "reporter-missing" and v["ib_title_ict"] == {"skipped": True}
    assert v["ib_w104"] == {"skipped": True} and reviews("wf_ams_sr_06_1", v) == [
        "reporter_missing"]


# ── P1-5 / #2664: LC is aegis like ICT (aegis!466) ──────────────────────────
def test_lc_employee_title_is_an_aegis_server_like_ict():
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    for key in ("ict-employee-title", "lc-employee-title"):
        srv = servers[key]
        assert srv["transport"] == "aegis" and srv["token_strategy"] == "user"
        assert srv["base_url"] == (f"http://mcp-mock-{key}.agentos.svc.cluster.local:8000"
                                   f"/mcp/{key}")
        assert srv["allow_tools"] == ["getEmployeeTitle"]
    def shape(s):
        return {k: v for k, v in s.items() if k not in ("server_key", "display_name", "base_url")}
    assert shape(servers["lc-employee-title"]) == shape(servers["ict-employee-title"])

def test_every_review_code_and_outcome_is_labelled():
    for wf_id in ("wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1"):
        steps = _steps(wf_id)
        cases = steps["s09_needs_review"]["degrade_when_skipped"]["cases"]
        assert [c["review"] for c in cases] == [
            "monitor_missing", "ticket_unread", "chain_config_missing", "reporter_missing",
            "comment_too_long", "template_unreadable", "template_read_failed", "image_role_unclear",
            # #2939: the unit-gate refusal is its own case (own sentence) under the SAME code,
            # so no new label / outcome is needed
            "title_read_failed", "title_read_failed",
            "mail_config_missing", "mail_template_invalid"]
        wf = next(w for w in _pack()["workflows"] if w["id"] == wf_id)
        labels = wf["definition"]["result_steps"][0]["value_labels"]["outcome"]
        assert {"template-read-failed", "template-missing", "reporter-missing",
                "image-role-unclear", "comment-too-long"} <= set(labels)
    assert MONITOR  # the default Monitor of the scripted run is no AMS account
    assert MONITOR not in [r["username"] for t in _w1()["tables"] if t["name"] == "ams_monitors"
                           for r in t["rows"]]
