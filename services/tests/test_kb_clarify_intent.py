"""Ask back about the INTENT, never about search results (spec kb-clarify-intent-first).

Every test here is one branch of the 2026-10-15 CI incident, pinned at the tier
that caused it and RED when that branch is removed:

====  ===================================================================  ======
R-1   a section that merely shares a word with the question was offered    topic
      as a "case" ("ngày phép" inside a salary formula)                    gate
R-2   three of the four buttons were spreadsheet ROWS (``<sheet> ·         row
      dòng N``) — a line of an allowance grid is not a case               filter
R-3   the buttons read as search results ("Bao ve · dòng 18", "Điều 7:     label =
      Hiệu lực") instead of as the case the employee is in                diff
R-4   a closed list with no way out: the user recognised none of the four  escape
R-5   the refusal said "chưa thấy chỗ nào nói rõ việc này" — generic,      topic
      so it read as if the question had not been understood               phrase
R-8   "Hi Tím" / "hello" / "ủa" were abstained with a backlog row (0/3)    greeting
====  ===================================================================  ======

Pure functions only — no DB, no model, no GPU: the whole rule is deterministic
(rules.md §0 Validation), so the suite is the specification. The E2E half (the
``done`` frame, persistence, the budget) stays in ``test_kb_conversation.py``.

The four CI options below are VERBATIM from the incident report: the labels and
the passage text are what the tenant's KB actually returned for "Nghỉ phép năm
được mấy ngày?" on a corpus with no annual-leave document at all.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_answer_router as router
from services.runtime.ai import kb_clarify as clarify
from services.runtime.ai import kb_persona, kb_tone

# ── the real CI case (2026-10-15, tenant long_chau) ─────────────────────────

CI_QUESTION = "Nghỉ phép năm được mấy ngày?"

#: The four sections the retrieval leg actually returned, verbatim. Scores are the
#: RRF band they arrived in (all within SCORE_RATIO of each other — which is why
#: conditions 3-5 could not stop the ask-back).
CI_HITS = [
    {
        "section_id": 11, "chunk_id": 1, "score": 0.045,
        "section_path": "CSKH · dòng 2", "title": "Chính sách CSKH",
        "text": "### CSKH · dòng 2\n- mức hưởng: < 31: 800.000đ/tháng * "
                "(ngày công thực tế + ngày phép + nghỉ lễ + nghỉ bù lễ)",
    },
    {
        "section_id": 12, "chunk_id": 2, "score": 0.043,
        "section_path": "Điều 7: Hiệu lực",
        "title": "FRT_QĐ CS HỖ TRỢ MUA MTXT",
        "text": "Điều 7: Hiệu lực\nQuyết định này có hiệu lực thi hành kể từ "
                "ngày 01/01/2026 và thay thế các quy định trước đây.",
    },
    {
        "section_id": 13, "chunk_id": 3, "score": 0.042,
        "section_path": "Bao ve · dòng 18", "title": "Định biên bảo vệ",
        "text": "### Bao ve · dòng 18\n- số ngày nghỉ trong tháng: 02 ngày/tháng",
    },
    {
        "section_id": 14, "chunk_id": 4, "score": 0.041,
        "section_path": "Sheet1 · dòng 5", "title": "Các loại phụ cấp",
        "text": "### Sheet1 · dòng 5\n- phúng viếng công đoàn: 500.000 đồng",
    },
]

# ── the genuine ambiguity that must KEEP asking (same doc, two real cases) ──
# Mirrors ``test_kb_conversation.TWO_CASE_DOC``, so the two suites cannot drift.

TWO_CASE_QUESTION = "trực cuối tuần được phụ cấp bao nhiêu"
TWO_CASE_HITS = [
    {
        "section_id": 1, "chunk_id": 1, "score": 0.0500,
        "section_path": "Điều 4. Phụ cấp trực cuối tuần cho nhân sự chính thức",
        "title": "Nội quy trực cuối tuần",
        "text": "Điều 4. Phụ cấp trực cuối tuần cho nhân sự chính thức\n"
                "Nhân sự chính thức trực cuối tuần được phụ cấp 300.000 đồng mỗi ngày.",
    },
    {
        "section_id": 2, "chunk_id": 2, "score": 0.0490,
        "section_path": "Điều 8. Phụ cấp trực cuối tuần cho cộng tác viên thời vụ",
        "title": "Nội quy trực cuối tuần",
        "text": "Điều 8. Phụ cấp trực cuối tuần cho cộng tác viên thời vụ\n"
                "Cộng tác viên thời vụ trực cuối tuần được phụ cấp 150.000 đồng mỗi ngày.",
    },
]


def _cases(options):
    """The real CASE options — i.e. everything but the R-4 escape button."""
    return [o for o in options if not clarify.is_escape(o.section_id)]


# ── R-1 + R-2: the incident itself ──────────────────────────────────────────


def test_the_ci_incident_asks_nothing():
    """THE regression: four score-tied sections, none of them about annual leave."""
    assert clarify.detect(CI_HITS, question=CI_QUESTION) == ()


def test_the_ci_incident_would_still_ask_without_the_two_gates(monkeypatch):
    """Proof the fixture really is the failing case, not a vacuous one.

    With R-1 neutralised (every section "covers the topic"), R-2 neutralised
    (no section is a row) and the later narrowing-only conditions 8-9 (#2839)
    neutralised (every candidate competes), as is the #2966 option gate
    (``offerable`` — every case may be a button), the PRE-FIX conditions 1-5 are
    reached again and the four search results come back as buttons — exactly what
    the employee saw.
    """
    monkeypatch.setattr(clarify, "covers_topic", lambda text, terms: True)
    monkeypatch.setattr(clarify, "offerable", lambda cases, question: list(cases))
    monkeypatch.setattr(clarify, "is_spreadsheet_row", lambda heading: False)
    monkeypatch.setattr(clarify, "competing_cases", lambda found, *, question: (found, {}))
    assert len(_cases(clarify.detect(CI_HITS, question=CI_QUESTION))) >= 2


def test_a_section_off_the_topic_is_never_a_case():
    """R-1 at the function level: the laptop policy's effectivity clause."""
    terms = clarify.topic_terms(CI_QUESTION)
    assert clarify.covers_topic(CI_HITS[1]["text"], terms) is False
    # ... while a real annual-leave passage does cover it.
    assert clarify.covers_topic(
        "Nhân viên được nghỉ 12 ngày phép hằng năm, tính theo năm dương lịch.",
        terms) is True


def test_topic_terms_drop_question_words_and_keep_the_subject():
    assert clarify.topic_terms(CI_QUESTION) == {"nghi", "phep", "nam", "ngay"}
    # "phụ cấp" / "quy định" are structure noise between two HEADINGS but are the
    # SUBJECT of a question — they must survive here (see topic_terms docstring).
    assert {"phu", "cap"} <= clarify.topic_terms("phụ cấp trực đêm bao nhiêu")
    assert {"quy", "dinh"} <= clarify.topic_terms("quy định nghỉ bù thế nào")


def test_a_question_of_only_question_words_can_never_ask_back():
    """Nothing to check topicality against ⇒ do not ask back (fail-safe)."""
    assert clarify.topic_terms("được không ạ?") == frozenset()
    assert clarify.covers_topic("bất kỳ văn bản nào", frozenset()) is False
    assert clarify.detect(TWO_CASE_HITS, question="thế nào ạ?") == ()


@pytest.mark.parametrize("terms,text,covered", [
    # ≤ 3 topic words ⇒ every one of them must appear
    ({"nghi", "phep"}, "quy định nghỉ phép năm", True),
    ({"nghi", "phep"}, "quy định nghỉ lễ", False),
    # 4 topic words ⇒ 3 of 4 is enough (ceil(4 × 2/3))
    ({"nghi", "phep", "nam", "ngay"}, "nghỉ phép năm", True),
    ({"nghi", "phep", "nam", "ngay"}, "ngày phép", False),
])
def test_the_coverage_bar_is_all_for_short_questions_and_two_thirds_for_long(
        terms, text, covered):
    assert clarify.covers_topic(text, terms) is covered


@pytest.mark.parametrize("heading", [
    "CSKH · dòng 2", "Bao ve · dòng 18", "Sheet1 · dòng 5",
    "Bảng lương · dòng 1203", "Phu cap › Phu cap · dòng 7",
])
def test_a_spreadsheet_row_is_never_a_case(heading):
    assert clarify.is_spreadsheet_row(heading) is True


@pytest.mark.parametrize("heading", [
    "Điều 4. Phụ cấp trực cuối tuần cho nhân sự chính thức",
    "Điều 7: Hiệu lực", "Chương II › Điều 12", "Phụ lục 3 — Mức khoán",
    "Quy định về dòng tiền",          # "dòng" without a row number
    "",
])
def test_a_prose_heading_is_not_a_row(heading):
    assert clarify.is_spreadsheet_row(heading) is False


def test_the_row_marker_is_the_one_sheet_markdown_emits():
    """Producer ↔ consumer, checked against the PRODUCER itself (rules.md §8.5).

    ``kb_clarify`` recognises a row by the heading shape, so the shape must be
    read from the module that WRITES it rather than from a copy of the format
    string: this calls ``sheet_markdown._render_sheet`` and asserts every heading
    it produces for a data row is recognised. A change to the Markdown layout
    therefore breaks this test instead of silently re-opening the 2026-10-15 hole.
    """
    from services.runtime.knowledge.sheet_markdown import _render_sheet

    rendered = _render_sheet("Bao ve", [
        ["Vị trí", "Số ngày nghỉ trong tháng"],
        ["Bảo vệ ca ngày", "02 ngày/tháng"],
        ["Bảo vệ ca đêm", "03 ngày/tháng"],
    ])
    row_headings = [block.lstrip("#").strip() for block in rendered
                    if block.startswith("###")]
    assert len(row_headings) == 2, rendered
    for heading in row_headings:
        assert clarify.is_spreadsheet_row(heading) is True, heading
    # The SHEET heading ("## Bao ve") is not a row — it is a real section.
    assert clarify.is_spreadsheet_row("Bao ve") is False


def test_the_best_evidence_being_a_row_stops_the_ask_back_entirely():
    """A grid row on top is not an ambiguity between cases, whatever follows it.

    Also the guard against R-2 making things WORSE: if rows were merely filtered
    out of the candidate list, the two prose sections below them would become
    "score-tied top and rival" and produce an ask-back that did not exist before.
    """
    row_on_top = [
        {"section_id": 9, "chunk_id": 1, "score": 0.090,
         "section_path": "Bang luong · dòng 4", "title": "Bảng lương",
         "text": "### Bang luong · dòng 4\n- ngày phép: 12 ngày"},
        *TWO_CASE_HITS,
    ]
    assert clarify.detect(row_on_top, question=TWO_CASE_QUESTION) == ()


# ── the genuine ambiguity still asks, and asks BY CASE (R-3) ────────────────


def test_two_real_cases_in_one_scope_still_ask_which_one():
    options = clarify.detect(TWO_CASE_HITS, question=TWO_CASE_QUESTION)
    assert len(_cases(options)) == 2
    assert [o.section_id for o in _cases(options)] == [1, 2]


def test_the_button_is_the_case_not_the_section_heading():
    """R-3: the label is what the employee chooses BETWEEN, verbatim."""
    labels = [o.label for o in _cases(
        clarify.detect(TWO_CASE_HITS, question=TWO_CASE_QUESTION))]
    assert labels == ["nhân sự chính thức", "cộng tác viên thời vụ"]
    for label in labels:
        # No numbering, no shared subject, nothing structural.
        assert "Điều" not in label and "Phụ cấp" not in label
        assert "trực cuối tuần" not in label


def test_the_document_title_stays_the_secondary_note():
    for option in _cases(clarify.detect(TWO_CASE_HITS, question=TWO_CASE_QUESTION)):
        assert option.document_title == "Nội quy trực cuối tuần"
        assert option.as_option().keys() == {
            "section_id", "label", "document_title"}


def test_a_label_falls_back_to_the_heading_when_nothing_distinguishes_it():
    """``_distinguishing_label`` strips; it never invents. An empty strip result
    keeps the pre-R-3 behaviour (the heading) rather than an empty button."""
    assert clarify._distinguishing_label("Điều 4. Phụ cấp", {"cap"}) == ""
    assert clarify._distinguishing_label(
        "Điều 4. Phụ cấp cho nhân sự chính thức", {"cap"}) == "nhân sự chính thức"


def test_naming_the_case_in_the_question_still_answers_instead_of_asking():
    """Unchanged condition 5: the user already disambiguated."""
    assert clarify.detect(
        TWO_CASE_HITS,
        question="cộng tác viên trực cuối tuần được phụ cấp bao nhiêu") == ()


# ── R-4: always a way out ───────────────────────────────────────────────────


def test_every_ask_back_ends_with_a_way_out():
    options = clarify.detect(TWO_CASE_HITS, question=TWO_CASE_QUESTION)
    assert clarify.is_escape(options[-1].section_id)
    assert len(_cases(options)) == len(options) - 1
    assert options[-1].label == kb_persona.CLARIFY_ESCAPE_LABEL
    assert options[-1].document_title == ""


def test_picking_the_way_out_keeps_all_the_evidence_instead_of_narrowing():
    """R-4 behaviour: answer from the best passage of the whole scope.

    ``restrict`` is the one place a picked option narrows the evidence, so the
    sentinel is honoured THERE — the cascade needs no branch of its own, and a
    section-pinned turn never consults :func:`detect` again, so there is no loop.
    """
    assert clarify.restrict(TWO_CASE_HITS, clarify.ESCAPE_SECTION_ID) == TWO_CASE_HITS
    # A real pick still narrows to exactly one section …
    assert [h["section_id"] for h in clarify.restrict(TWO_CASE_HITS, 2)] == [2]
    # … and a forged id still refuses (fail-closed, unchanged).
    assert clarify.restrict(TWO_CASE_HITS, 987654) == []


def test_the_escape_sentinel_can_never_collide_with_a_real_section_id():
    """Why this exact number: it survives the route's ``ge=1`` validator and a
    JSON/JS round-trip (``Number.MAX_SAFE_INTEGER``), and a BIGSERIAL would have
    to issue 9·10¹⁵ rows to reach it. The FE mirror is pinned in
    ``ui-v2/src/lib/kbTypes.ts`` (+ its own vitest)."""
    assert clarify.ESCAPE_SECTION_ID == 2**53 - 1 == 9007199254740991
    assert clarify.is_escape(clarify.ESCAPE_SECTION_ID) is True
    for other in (1, 2, 987654, 0, -1, None, "abc", ""):
        assert clarify.is_escape(other) is False


def test_the_way_out_round_trips_through_the_persisted_option_rows():
    """A reopened transcript must offer the SAME buttons, escape included."""
    options = clarify.detect(TWO_CASE_HITS, question=TWO_CASE_QUESTION)
    rows = [o.as_option() for o in options]
    assert clarify.options_from_rows(rows) == options


def test_the_escape_label_is_in_tim_voice():
    """It is persona copy (rules.md §4.7) even though it is a button, so it is
    linted here — :data:`kb_persona.FIXED_COPY` only walks terminal REPLIES."""
    label = kb_persona.CLARIFY_ESCAPE_LABEL
    assert kb_tone.lint(label) == []
    assert kb_persona.PERSONA_NAME in label
    assert len(label) <= clarify.LABEL_CHARS
    # It must not read like one of the cases ("cộng tác viên", "chính thức").
    assert "trường hợp trên" in label


# ── R-3 / R-5: the copy names the topic ─────────────────────────────────────


def test_the_refusal_names_the_topic_the_employee_asked_about():
    topic = clarify.topic_phrase(CI_QUESTION)
    assert topic == "nghỉ phép năm"
    reply = kb_persona.with_topic(kb_persona.REFUSAL_NO_EVIDENCE, topic)
    assert "về nghỉ phép năm" in reply
    assert "việc này" not in reply
    assert reply != kb_persona.REFUSAL_NO_EVIDENCE
    assert kb_tone.lint(reply) == []


def test_the_refusal_never_names_a_subsidiary_warehouse():
    """R-5 as approved (B 2026-10-15): the topic, not the company — a reader sees
    a UNION of warehouses (own + FRT parent), so naming one would be wrong."""
    reply = kb_persona.with_topic(kb_persona.REFUSAL_NO_EVIDENCE,
                                  clarify.topic_phrase(CI_QUESTION))
    for name in ("Long Châu", "FPTShop", "FPT Shop", "FRT"):
        assert name not in reply


def test_the_ask_back_names_the_topic_too():
    asked = kb_persona.with_topic(kb_persona.NEEDS_CLARIFY_REPLY,
                                  clarify.topic_phrase(TWO_CASE_QUESTION))
    assert asked.startswith("Về trực cuối tuần thì")
    assert asked.rstrip().endswith("?")
    assert kb_tone.lint(asked) == []


def test_any_other_refusal_is_left_untouched():
    """The registry is closed: a conflict/verify refusal must not grow a topic."""
    for body in (kb_persona.REFUSAL_CONFLICT, kb_persona.REFUSAL_VERIFY_FAILED,
                 kb_persona.OUT_OF_SCOPE_REPLY, kb_persona.ASK_BACK_LIMIT_REPLY):
        assert kb_persona.with_topic(body, "nghỉ phép năm") == body


def test_no_topic_means_the_copy_is_byte_identical_to_before():
    assert kb_persona.with_topic(kb_persona.REFUSAL_NO_EVIDENCE, "") == \
        kb_persona.REFUSAL_NO_EVIDENCE
    assert kb_persona.with_topic(kb_persona.NEEDS_CLARIFY_REPLY, "") == \
        kb_persona.NEEDS_CLARIFY_REPLY


def test_the_topic_phrase_is_a_contiguous_quote_of_the_question():
    """The guarantee is CONTIGUITY, not prettiness: the phrase is always a literal
    fragment of what the employee typed, so a refusal can never state something
    they did not ask. Scattered words are never re-assembled ("nghỉ phép năm" +
    a later "ngày" must not become "nghỉ phép năm ngày")."""
    assert clarify.topic_phrase(CI_QUESTION) == "nghỉ phép năm"
    for question in (CI_QUESTION, "chế độ FPT Care gồm những gì",
                     "chính sách mua MTXT", "ngày nghỉ sắp tới",
                     "nghỉ phép năm ngày nào cũng được"):
        phrase = clarify.topic_phrase(question)
        assert phrase and phrase.lower() in question.lower(), question
    # A short word bridges a phrase instead of cutting it in half …
    assert clarify.topic_phrase("chế độ FPT Care gồm những gì") == "chế độ FPT Care"
    # … but a FIGURE never joins it (a quoted number would read as a claim).
    assert clarify.topic_phrase("nghỉ phép 12 ngày đúng không") == "nghỉ phép"


@pytest.mark.parametrize("question", [
    "",
    "được không?",                       # only question words
    "nghỉ phép <script>alert(1)</script>",   # not letters/digits/space/hyphen
    "x" * (clarify.TOPIC_PHRASE_CHARS + 40),  # a pasted paragraph
])
def test_an_unsafe_or_empty_topic_degrades_to_the_generic_refusal(question):
    assert clarify.topic_phrase(question) == ""


# ── #2818: the quoted topic is a whole span, never a fragment ──────────────


@pytest.mark.parametrize("question, phrase", [
    # The two CI refusals of 2026-12-08, verbatim (the second as the turn's
    # normalised search_question, which is what ``kb_answer_frames.refuse`` reads).
    # Before: "đi lại nộp" (short edge syllables "PC" / "hồ sơ" trimmed) and
    # "tính xách tay lap top" ("máy" folded onto the stop word "mấy").
    ("PC đi lại nộp hồ sơ mấy ngày?", "PC đi lại nộp hồ sơ"),
    ("Mua máy tính xách tay (lap top) có được hỗ trợ?", "mua máy tính xách tay"),
    ("Mua MTXT (lap top) có được hỗ trợ?", "mua MTXT"),
    # The same fold trap on other content words that collide with a stop word.
    ("Thẻ nhân viên bị mất thì làm sao?", "thẻ nhân viên bị mất"),
])
def test_the_topic_is_a_whole_span_between_sentence_boundaries(question, phrase):
    assert clarify.topic_phrase(question) == phrase
    reply = kb_persona.with_topic(kb_persona.REFUSAL_NO_EVIDENCE, phrase)
    assert f"về {phrase} " in reply
    assert kb_tone.lint(reply) == []


def test_a_span_cut_by_a_figure_loses_a_tie_to_a_whole_span():
    """#2879: the rewritten follow-up of mt_calc_prior_01 (ci 2026-12-09, verbatim).
    "nhân viên làm | 7 | năm" is half of the word group "làm 7 năm"; it ties
    "ngày phép năm" on topic words and used to win as the first span, so the
    refusal read "… nói rõ về nhân viên làm". A figure still wins nothing on its
    own: a figure-bounded span with MORE topic words is kept ("nghỉ phép")."""
    rewritten = ("Nếu nhân viên làm 7 năm đã nghỉ 4 ngày rồi thì còn lại bao nhiêu "
                 "ngày phép năm?")
    assert clarify.topic_phrase(rewritten) == "ngày phép năm"
    assert clarify.topic_phrase("nghỉ phép 12 ngày đúng không") == "nghỉ phép"


def test_an_unmarked_question_is_not_quoted_back():
    """Without marks "may" (how many) and "máy" (machine) are one token, so a span
    boundary there is a guess — the generic refusal is the safe copy."""
    assert clarify.topic_phrase("nghi phep nam duoc may ngay") == ""
    assert clarify.topic_phrase("mua may tinh xach tay co duoc ho tro") == ""


# ── R-8: a greeting is a greeting ───────────────────────────────────────────


@pytest.mark.parametrize("question", [
    "Hi Tím", "hello", "ủa",                  # the three CI failures, verbatim
    "hi", "hey", "hello em", "chào em", "xin chào", "chào Tím nhé",
    "alo", "em ơi", "hi ad", "ok", "hmm", "ủa ???",
])
def test_a_greeting_is_smalltalk_however_low_the_knn_scored_it(question):
    """R-8: 0 of 3 greetings handled on CI — each landed in retrieval and came
    back "Tím chưa thấy chỗ nào nói rõ việc này" with a backlog row. A two-word
    greeting has almost no lexical surface, so it cannot reach TAU_SHORT_CIRCUIT
    (which must NOT be lowered — test_kb_intent_routing pins that)."""
    assert router.is_greeting_only(question) is True
    measured = {"policy_question": 0.81, "smalltalk": 0.84}   # BELOW the bar
    decision = router.decide_intent(measured, question=question)
    assert decision.intent == router.INTENT_SMALLTALK
    assert decision.path == "greeting"


@pytest.mark.parametrize("question", [
    # a greeting PLUS a question is a question
    "hi em, nghỉ phép năm được mấy ngày",
    "chào em, cho hỏi quy trình tạm ứng",
    "Nghỉ phép năm được mấy ngày?",
    "ủa 300.000 là mức của ai",
    # follow-up pointers the R-29 rewrite must still get
    "thế?", "vậy còn phép năm thì sao", "còn nhân viên thử việc",
    # address words alone are NOT a greeting (possibly a truncated question)
    "anh chị", "em", "gì",
    # the measured transcript cases from test_kb_intent_routing
    "kể anh 1 câu chuyện cười", "hôm nay trời có mưa không",
    "khoán ăn trưa một suất là bao nhiêu", "hoàng sa là của nước nào em",
    "",
])
def test_anything_with_something_to_look_up_is_not_a_greeting(question):
    assert router.is_greeting_only(question) is False


def test_a_greeting_gets_the_intro_copy_and_no_backlog_intent():
    """The reply class is unchanged (``kb_persona.smalltalk_reply``) and smalltalk
    is not a BACKLOG intent, so the greeting no longer files a documentation gap."""
    assert kb_persona.smalltalk_reply("Hi Tím") == kb_persona.SMALLTALK_REPLY
    assert router.INTENT_SMALLTALK not in router.BACKLOG_INTENTS


def test_the_greeting_guard_does_not_touch_the_similarity_rules():
    """Everything that is not a bare greeting still goes through the measured kNN
    thresholds — the guard is an ADDITIONAL door, not a replacement."""
    real_hr = {"out_of_scope": 0.895, "policy_question": 0.890}
    assert router.decide_intent(
        real_hr, question="chế độ thai sản thế nào").intent == router.INTENT_POLICY
    weather = {"out_of_scope": 0.954, "smalltalk": 0.866, "policy_question": 0.832}
    assert router.decide_intent(
        weather, question="hôm nay trời có mưa không").intent == \
        router.INTENT_OUT_OF_SCOPE
    # No question text at all ⇒ similarity-only, exactly as before.
    assert router.decide_intent({"smalltalk": 0.95, "policy_question": 0.84}).path == \
        "knn"


# ── the conservative invariant (spec §Design, Autonomous Decisions) ─────────


def test_every_new_condition_only_narrows_when_the_bot_asks_back():
    """R-1/R-2 may only ever REMOVE ask-backs. Monkeypatching both gates open is
    the pre-fix rule, so the post-fix option set must be a SUBSET of it for the
    same input — if a new condition ever created an ask-back, this fails."""
    for hits, question in ((CI_HITS, CI_QUESTION),
                           (TWO_CASE_HITS, TWO_CASE_QUESTION)):
        after = {o.section_id for o in _cases(clarify.detect(hits, question=question))}
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(clarify, "covers_topic", lambda text, terms: True)
            mp.setattr(clarify, "is_spreadsheet_row", lambda heading: False)
            before = {o.section_id for o in _cases(
                clarify.detect(hits, question=question))}
        assert after <= before, (question, after, before)
