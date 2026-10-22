"""R-4 + R-9 — the thread's memory: topic anchoring and a resolved question's pin.

Spec ``kb-quality-wave-2`` R-4 (#16 / TD-0341) and R-9 (N7 / E-16); wave-4 §13.3
round 2 (R-39 / TD-0589) restores DOCUMENT-grain anchoring (the section-grain R-35
and the category-grain round-1 net-regressed the baseline_v1 multi-turn golden).

The fixtures below are the #16 pair, reduced to the property that makes it hard:
two support policies that share almost every word and differ only in the case
they cover ("Hỗ trợ xăng xe khi điều động luân chuyển" vs "Hỗ trợ phương tiện đi
làm hằng ngày" — both say "nhân viên cửa hàng" and "khối văn phòng"). No topic
word can tell them apart, so only the THREAD can.

Both R-4 branches are red-when-removed:

* ``third_turn_stays_on_the_first_document`` — delete the narrowing in
  ``kb_evidence_admit.candidates`` (or make ``binds`` return ``False``) and the
  look-alike document is back in the pool;
* ``a_topicless_followup_is_not_answered_from_another_document`` — delete the
  refusal branch and a pure anaphor gets answered from whatever ranked first.

Pure unit tests: every rule here is a function of transcript rows + hit dicts.
"""
from __future__ import annotations

from services.runtime.ai import kb_evidence_admit as admit
from services.runtime.ai import kb_followup_topic as followup

#: The #16 pair. A = the thread's subject, B = the look-alike it drifted to.
DOC_A = 620
DOC_B = 310

A_TEXT = (
    "Điều 2. Đối tượng được hưởng là nhân viên cửa hàng có quyết định điều động "
    "luân chuyển sang tỉnh khác. Điều 3. Không áp dụng cho nhân viên khối văn phòng."
)
B_TEXT = (
    "Điều 2. Đối tượng được hưởng là nhân viên khối văn phòng và nhân viên cửa "
    "hàng ký hợp đồng chính thức, không phụ thuộc quyết định điều động."
)


def _hit(document_id: int, *, score: float, text: str, chunk_id: int = 0) -> dict:
    return {
        "chunk_id": chunk_id or document_id,
        "document_id": document_id,
        "score": score,
        "fts_rank": 1,
        "vector_rank": 1,
        "vector_score": 0.8,
        "text": text,
        "title": "Hỗ trợ xăng xe" if document_id == DOC_A else "Hỗ trợ phương tiện",
        "section_path": "Điều 2",
        "section_id": document_id,
    }


def _answered(document_ids, *, standalone: str = "") -> dict:
    return {
        "role": "assistant",
        "verdict": "answered",
        "citations": [{"document_id": d} for d in document_ids],
        "standalone_question": standalone,
        "content": "…",
    }


def _asked(question: str) -> dict:
    return {"role": "user", "content": question, "verdict": None,
            "citations": None, "standalone_question": None}


class _Turn:
    """Minimal ``KbTurn`` stand-in: the rules read the transcript + the question."""

    def __init__(self, rows: list[dict], question: str) -> None:
        self.turn_id = "kbt_test"
        self.clean_question = question
        self.search_question = question
        self.standalone_question = ""
        self._kb_history_rows = list(rows)


# ── R-4 · the anchor ─────────────────────────────────────────────────────────


def test_the_anchor_is_the_last_answered_turns_documents():
    rows = [_asked("mức hỗ trợ xăng xe luân chuyển"), _answered([DOC_A])]

    found = followup.anchor_from_rows(rows)
    assert found is not None and found.document_ids == frozenset({DOC_A})


def test_an_ask_back_or_refusal_never_anchors():
    """A turn that settled nothing must not fix the thread's subject — inheriting
    its documents would propagate a mistake down the whole conversation."""
    for verdict in ("needs_clarify", "needs_scope", "abstained", "verify_failed"):
        rows = [_asked("gì đó"),
                {"role": "assistant", "verdict": verdict,
                 "citations": [{"document_id": DOC_A}], "standalone_question": ""}]
        assert followup.anchor_from_rows(rows) is None, verdict


def test_the_newest_answered_turn_wins():
    """A thread may legitimately move on; a pronoun refers to the latest subject."""
    rows = [_asked("q1"), _answered([DOC_A]), _asked("q2"), _answered([DOC_B])]

    found = followup.anchor_from_rows(rows)
    assert found is not None and found.document_ids == frozenset({DOC_B})


def test_a_first_turn_has_no_anchor():
    assert followup.anchor_from_rows([_asked("mức hỗ trợ xăng xe")]) is None


# ── R-4 · branch 1: the thread keeps the turn ────────────────────────────────


def test_third_turn_stays_on_the_first_document():
    """R-4 red-when-removed — the #16 defect itself.

    Turn 3 of the real chain ("là chỉ nhân viên cửa hàng thôi hay cả khối văn
    phòng") was answered from the look-alike policy. Both documents score almost
    identically because they share the vocabulary, so the thread is the only
    tie-breaker: B must not survive into the pool, which is what keeps its figure
    (310.000) and its code out of the reply, the citations AND the ask-back
    options.
    """
    rows = [_asked("mức hỗ trợ xăng xe khi điều động luân chuyển là bao nhiêu"),
            _answered([DOC_A]),
            _asked("ai được hưởng chính sách hỗ trợ xăng xe này"),
            _answered([DOC_A]),
            _asked("là chỉ nhân viên cửa hàng thôi hay cả khối văn phòng")]
    turn = _Turn(rows, "là chỉ nhân viên cửa hàng thôi hay cả khối văn phòng")
    # B ranks FIRST — the drift the real system showed.
    pool = [_hit(DOC_B, score=0.0170, text=B_TEXT),
            _hit(DOC_A, score=0.0164, text=A_TEXT)]

    got = admit.candidates(turn, pool)

    assert got.reason is None
    assert {h["document_id"] for h in got.hits} == {DOC_A}


def test_the_mirror_chain_stays_on_its_own_document():
    """Symmetry — the fix must not be "always prefer A". Anchored on B, a drift
    lands on A, and the held-out split exercises exactly this mirror."""
    rows = [_asked("mức hỗ trợ phương tiện đi làm hằng ngày là bao nhiêu"),
            _answered([DOC_B]),
            _asked("ai được hưởng khoản này")]
    turn = _Turn(rows, "ai được hưởng khoản này")
    pool = [_hit(DOC_A, score=0.0170, text=A_TEXT),
            _hit(DOC_B, score=0.0164, text=B_TEXT)]

    got = admit.candidates(turn, pool)

    assert {h["document_id"] for h in got.hits} == {DOC_B}


def test_a_genuine_change_of_subject_releases_the_anchor():
    """The employee moved on: the pool's best evidence has left the thread's
    document far behind, so the thread must not hold the turn hostage."""
    rows = [_asked("mức hỗ trợ xăng xe luân chuyển"), _answered([DOC_A]),
            _asked("công tác phí đi tỉnh tính thế nào")]
    turn = _Turn(rows, "công tác phí đi tỉnh tính thế nào")
    travel = 777
    pool = [_hit(travel, score=0.0330, text="Điều 1. Mức khoán công tác phí đi tỉnh"),
            _hit(DOC_A, score=0.0050, text=A_TEXT)]

    got = admit.candidates(turn, pool)

    assert got.reason is None
    assert {h["document_id"] for h in got.hits} == {travel, DOC_A}


def test_binds_is_a_relative_bar_on_the_pool():
    """The rule needs no question text, no word list and no model — which is what
    makes it behave identically with the R-29 rewrite on or off (the benchmark
    runs it off)."""
    found = followup.Anchor(frozenset({DOC_A}))
    close = [_hit(DOC_B, score=1.0, text=B_TEXT), _hit(DOC_A, score=0.80, text=A_TEXT)]
    far = [_hit(DOC_B, score=1.0, text=B_TEXT), _hit(DOC_A, score=0.10, text=A_TEXT)]

    assert followup.binds(close, found) is True
    assert followup.binds(far, found) is False
    assert followup.binds(close, None) is False
    assert followup.binds([], found) is False


# ── R-4 · branch 2: fail loud instead of answering elsewhere ─────────────────


def test_a_topicless_followup_is_not_answered_from_another_document():
    """R-4 red-when-removed (the second branch).

    "còn cái kia?" names no subject. Its thread's document is not in the pool, so
    there is nothing to anchor to — and answering from whatever ranked first would
    be the worst kind of silent-wrong: the employee asked about A and gets B's
    figures with no sign the subject changed.
    """
    rows = [_asked("mức hỗ trợ xăng xe luân chuyển"), _answered([DOC_A]),
            _asked("còn cái kia")]
    turn = _Turn(rows, "còn cái kia")
    pool = [_hit(DOC_B, score=0.0170, text=B_TEXT)]  # A is absent

    got = admit.candidates(turn, pool)

    assert got.hits == []
    assert got.reason == admit.REASON_OFF_TOPIC_FOLLOWUP


def test_a_question_the_pool_cannot_confirm_is_never_answered_from_elsewhere():
    """The refusal branch is narrow on purpose: it fires only when the pool's best
    candidate is not on the question's own topic either. A question whose subject
    the pool DOES cover is answered normally — no demonstrative word list is
    involved, so nothing here is tuned to one phrasing."""
    assert followup.pool_confirms_topic(
        [_hit(777, score=0.03, text="Điều 1. Mức khoán công tác phí đi tỉnh")],
        "công tác phí đi tỉnh tính thế nào") is True
    assert followup.pool_confirms_topic(
        [_hit(DOC_B, score=0.03, text=B_TEXT)], "còn cái kia") is False
    assert followup.pool_confirms_topic(
        [_hit(DOC_B, score=0.03, text=B_TEXT)], "vậy thì sao") is False
    assert followup.pool_confirms_topic([], "bất kỳ câu nào") is False


# ── R-39 (TD-0589, wave-4 §13.3 round 2) · a Q&A workbook is anchored by ─────
#    DOCUMENT; restrict_to keeps the WHOLE anchored document, so a sibling-row
#    continuation stays answerable.
#
# A workbook is ONE document (docs 116/118 on kind) whose every ROW is a
# different subject in its own section. R-35 (TD-0572) narrowed the anchor to the
# SECTION and round-1 (TD-0585) to the CATEGORY, to stop a follow-up answering
# from the wrong row — but on the baseline_v1 multi-turn golden each grain
# narrower than the document LOST recall (0.8981 → 0.8704 → 0.8611): a workbook
# sibling-row continuation that the employee genuinely asked ("Thế nếu các hành
# vi bị cấm…" after "…nội quy lao động…") was either released (section grain) or
# narrowed onto a subset that starved the composer. R-39 restores DOCUMENT grain:
# the anchor's only job is #16 (don't answer off a DIFFERENT document), and which
# row of the anchored workbook answers is decided downstream by the pool + gate +
# verifier, not by this module. These fixtures use SYNTHETIC workbook rows (no
# golden text, no PII): ONE workbook document (DOC_WB) with several rows, plus a
# foreign look-alike document (#16).
DOC_WB = 118
SEC_A = "DS bo Q&A › DS bo Q&A · Quan hệ lao động - nội quy lao động ở đâu?"
SEC_B = "DS bo Q&A › DS bo Q&A · Quan hệ lao động - các hành vi bị cấm gồm những gì?"
SEC_C = "DS bo Q&A › DS bo Q&A · HRBP - điều kiện tham gia Quản lý Hạt giống?"


def _wb_hit(section_path: str, *, score: float, chunk_id: int,
            document_id: int = DOC_WB) -> dict:
    """A workbook-row hit: same ``document_id``, a per-row ``section_path``."""
    return {"chunk_id": chunk_id, "document_id": document_id, "score": score,
            "fts_rank": 1, "vector_rank": 1, "vector_score": 0.8,
            "text": "nội dung động — không phải văn bản thật", "title": "Câu hỏi chatbox",
            "section_path": section_path, "section_id": chunk_id}


def _wb_answered(section_path: str, *, document_id: int = DOC_WB) -> dict:
    """An answered turn that cited ONE workbook row — citations carry
    ``section_path`` (``kb_citation_compact``) but no ``section_id``, exactly as a
    stored ``kb_message.citations`` row does."""
    return {"role": "assistant", "verdict": "answered",
            "citations": [{"document_id": document_id, "section_path": section_path}],
            "standalone_question": "", "content": "…"}


def test_the_anchor_is_the_document_not_the_section():
    """R-39: the unit of topic is the DOCUMENT. A workbook citation anchors the
    whole document, not the one row it cited, so the anchor carries no section
    key (section/category grain was reverted — it net-regressed the golden)."""
    found = followup.anchor_from_rows([_asked("nội quy lao động"),
                                       _wb_answered(SEC_A)])
    assert found is not None
    assert found.document_ids == frozenset({DOC_WB})
    assert not hasattr(found, "section_keys")  # the R-35/round-1 field is gone


def test_a_workbook_sibling_row_continuation_stays_answerable():
    """R-39 red-when-reverted (the regression the section/category grains caused).

    Turn 0 answered workbook row SEC_A ("nội quy lao động ở đâu"). The follow-up
    is a sibling row SEC_B ("các hành vi bị cấm") — same workbook document. With
    DOCUMENT-grain ``holds`` the anchor still binds and ``restrict_to`` keeps every
    row of the anchored workbook, so SEC_B (the row the employee actually asked
    about) survives in the pool and the turn is answered.

    Narrow the grain back to the section/category (make ``holds`` key on the
    ``section_path``) and ``restrict_to`` drops SEC_B — the composer then can only
    see SEC_A and refuses. The two asserts below are what go red.
    """
    found = followup.anchor_from_rows([_asked("nội quy lao động ở đâu"),
                                       _wb_answered(SEC_A)])
    pool = [_wb_hit(SEC_B, score=1.0, chunk_id=201),   # the answerable sibling row
            _wb_hit(SEC_A, score=0.9, chunk_id=202),
            _wb_hit(SEC_C, score=0.8, chunk_id=203),   # another row of the same doc
            _hit(777, score=0.6, text="Điều 1. công tác phí")]  # a foreign document
    assert found.holds(pool[0]) is True            # a sibling row IS the thread's
    assert followup.binds(pool, found) is True     # ⇒ the anchor holds
    kept = followup.restrict_to(pool, found)
    # every workbook row survives (so the asked-about SEC_B is present); only the
    # foreign document (#16) is dropped.
    assert {h["chunk_id"] for h in kept} == {201, 202, 203}
    assert 777 not in {h.get("chunk_id") for h in kept}


def test_candidates_answers_a_sibling_row_continuation_end_to_end():
    """Through the ONE admission door: a workbook sibling-row continuation is
    answered from the thread's document pool, never emptied — the behaviour the
    golden turns needed (answered, not abstained)."""
    turn = _Turn([_asked("nội quy lao động"), _wb_answered(SEC_A),
                  _asked("thế nếu các hành vi bị cấm thì thế nào")],
                 "thế nếu các hành vi bị cấm thì thế nào")
    pool = [_wb_hit(SEC_B, score=1.0, chunk_id=211),
            _wb_hit(SEC_A, score=0.9, chunk_id=212)]
    result = admit.candidates(turn, pool)
    assert result.reason is None
    assert result.hits                                    # pool is NOT emptied
    assert all(h["document_id"] == DOC_WB for h in result.hits)


def test_a_workbook_followup_still_drops_a_foreign_lookalike():
    """The #16 guarantee on a workbook anchor: ``restrict_to`` keeps the whole
    anchored document but still drops a DIFFERENT document, so a look-alike policy
    can never be cited through a workbook thread."""
    found = followup.anchor_from_rows([_asked("nội quy lao động"),
                                       _wb_answered(SEC_A)])
    pool = [_wb_hit(SEC_A, score=1.0, chunk_id=221),
            _wb_hit(SEC_B, score=0.95, chunk_id=222),
            _hit(DOC_B, score=0.9, text=B_TEXT)]          # a foreign look-alike
    kept = followup.restrict_to(pool, found)
    assert {h["document_id"] for h in kept} == {DOC_WB}   # no foreign document


def test_restrict_to_floors_a_single_passage_document_without_crossing():
    """R-39 floor as a safety net: a document that contributed only ONE admitted
    passage cannot be topped up across a document boundary — the result stays that
    one passage (the #16 guarantee), it never reaches for N from another document."""
    found = followup.anchor_from_rows([_asked("nội quy lao động"),
                                       _wb_answered(SEC_A)])
    pool = [_wb_hit(SEC_A, score=1.0, chunk_id=231),      # the only anchored passage
            _hit(DOC_B, score=0.9, text=B_TEXT),          # foreign
            _hit(777, score=0.85, text="công tác phí")]   # foreign
    kept = followup.restrict_to(pool, found)
    assert {h["document_id"] for h in kept} == {DOC_WB}
    assert len(kept) == 1                                 # never crosses a document


def test_a_legacy_citation_without_a_section_binds_by_document():
    """Back-compat and the common case alike: a citation anchors by document id
    regardless of whether it carried a ``section_path`` (R-39 reads only the
    document id now)."""
    found = followup.anchor_from_rows([_asked("q"), _answered([DOC_A])])
    assert found.holds(_hit(DOC_A, score=0.5, text=A_TEXT)) is True
    assert found.holds(_hit(DOC_B, score=0.5, text=B_TEXT)) is False


# ── kb-v2-port S4 (T-21 smoke) · R-4 reads the pool's RELEVANCE, not RRF ────
#
# The probe conversation: turn 1 cites the leave policy AND a multi-topic Q&A
# workbook; much later the employee asks about maternity, which only a THIRD
# document answers. The workbook lands in every pool (it has a row for everything)
# and RRF scores are flat, so under RRF the thread "bound" every later turn to the
# workbook and dropped the maternity document. The rerank tier's score — the
# number the pool is already ORDERED by — says the workbook rows are irrelevant.

DOC_LEAVE, DOC_SHEET, DOC_BHXH = 1, 116, 109
_RR = "semantic_rerank_score"
SHEET_ROW = ("### DS bo Q&A · Lương - Ngày nhận lương? - CÂU HỎI: ngày mấy nhận "
             "lương? - TRẢ LỜI: Công ty chi trả lương vào ngày 15 hàng tháng.")
BHXH_TEXT = ("TS mẹ · Ngày nghỉ chế độ sinh con: lao động nữ được nghỉ chế độ thai "
             "sản 6 tháng khi sinh con.")


def _rr(hit: dict, rerank: float) -> dict:
    return {**hit, _RR: rerank}


def _probe_rows(final_question: str) -> list[dict]:
    return [_asked("Nghỉ phép năm được mấy ngày?"), _answered([DOC_LEAVE, DOC_SHEET]),
            _asked("ngày mấy nhận lương em?"), _answered([DOC_SHEET]),
            _asked(final_question)]


def test_a_catch_all_workbook_does_not_capture_an_unrelated_later_turn():
    """Red-when-reverted (``binds`` on RRF): the T-21 smoke chain, turn 1 → 11.

    The workbook out-scores the maternity document under RRF (0.0325 vs 0.0310),
    so RRF-``binds`` narrows the pool to the workbook and the only passage that
    answers is gone. On the rerank score the workbook row is irrelevant (0.02 vs
    0.91): the thread has moved on and the maternity document must stay."""
    question = "chế độ nghỉ thai sản?"
    turn = _Turn(_probe_rows(question), question)
    pool = [_rr(_hit(DOC_BHXH, score=0.0310, text=BHXH_TEXT, chunk_id=1262), 0.91),
            _rr(_hit(DOC_SHEET, score=0.0325, text=SHEET_ROW, chunk_id=1593), 0.02),
            _rr(_hit(DOC_SHEET, score=0.0300, text=SHEET_ROW, chunk_id=1595), 0.01)]

    got = admit.candidates(turn, pool)

    assert got.reason is None
    assert got.hits[0]["document_id"] == DOC_BHXH
    assert DOC_BHXH in {h["document_id"] for h in got.hits}


def test_a_self_contained_question_is_confirmed_by_the_ranked_best_passage():
    """Red-when-reverted (``pool_confirms_topic`` on RRF): "làm sao xin nghỉ phép".

    The anchor's document is not in the pool, so R-4 asks whether the pool's BEST
    passage is on the question's topic. RRF's maximum is a passage that misses a
    topic word; the passage the pool ranks first (rerank 0.98) covers it. Judging
    by RRF refused a question the pool answers (``followup_off_topic``)."""
    question = "làm sao xin nghỉ phép"
    turn = _Turn(_probe_rows(question), question)
    covers = "Điều 5. Muốn xin nghỉ phép, nhân viên làm đơn trên hệ thống."
    misses = "Trình tự đăng ký nghỉ phép: gửi quản lý trực tiếp duyệt."
    pool = [_rr(_hit(280, score=0.0275, text=covers, chunk_id=3958), 0.98),
            _rr(_hit(280, score=0.0300, text=misses, chunk_id=3962), 0.91)]

    got = admit.candidates(turn, pool)

    assert got.reason is None
    assert [h["chunk_id"] for h in got.hits] == [3958, 3962]


def test_the_lookalike_pair_still_binds_when_the_reranker_scores_both_close():
    """#16 is unchanged on the rerank scale: two look-alike policies the reranker
    scores close together still leave the thread's document competitive."""
    found = followup.Anchor(frozenset({DOC_A}))
    pool = [_rr(_hit(DOC_B, score=0.0170, text=B_TEXT), 0.80),
            _rr(_hit(DOC_A, score=0.0164, text=A_TEXT), 0.72)]

    assert followup.binds(pool, found) is True
    assert {h["document_id"] for h in followup.restrict_to(pool, found)} == {DOC_A}


def test_relevance_never_mixes_the_rerank_and_rrf_scales():
    """All-or-nothing: tier off/degraded (no key) or a passage appended after the
    rerank cut ⇒ RRF for every candidate, byte-identical to v2 ``a51e47ba``."""
    ranked = _rr(_hit(DOC_A, score=0.0164, text=A_TEXT), 0.9)
    appended = _hit(DOC_B, score=0.0170, text=B_TEXT)

    assert followup.relevance([ranked, _rr(appended, 0.1)]) == [0.9, 0.1]
    assert followup.relevance([ranked, appended]) == [0.0164, 0.0170]
    assert followup.relevance([]) == []


# ── R-9 · one question, one outcome ──────────────────────────────────────────


def test_same_question_replays_the_threads_own_resolution():
    """R-9 (E-16): asked twice in one conversation, the second ask must reuse the
    FIRST resolution. The thread grows between the two, so a fresh rewrite sees a
    different history and drifts to a different pool — 13 groups / 24 turns did."""
    rows = [_asked("vậy còn nghỉ phép"),
            _answered([DOC_A], standalone="nghỉ phép năm được mấy ngày"),
            _asked("vậy còn nghỉ phép")]

    assert followup.pinned_question(rows, "vậy còn nghỉ phép") == \
        "nghỉ phép năm được mấy ngày"


def test_the_pin_ignores_diacritics_and_spacing():
    """Typing the same ask with different diacritics must not buy a different
    outcome — folded through the platform's one folder (``kb_scope.fold``)."""
    rows = [_asked("Nghỉ  phép năm?"),
            _answered([DOC_A], standalone="nghỉ phép năm được mấy ngày"),
            _asked("nghi phep nam?")]

    assert followup.pinned_question(rows, "nghi phep nam?") == \
        "nghỉ phép năm được mấy ngày"


def test_the_first_resolution_wins():
    """A question asked five times keeps its FIRST answer's question instead of
    drifting with the history."""
    rows = [_asked("vậy còn nghỉ phép"), _answered([DOC_A], standalone="first"),
            _asked("vậy còn nghỉ phép"), _answered([DOC_A], standalone="second"),
            _asked("vậy còn nghỉ phép")]

    assert followup.pinned_question(rows, "vậy còn nghỉ phép") == "first"


def test_a_new_question_has_nothing_to_pin():
    rows = [_asked("nghỉ phép"), _answered([DOC_A], standalone="x"),
            _asked("công tác phí")]

    assert followup.pinned_question(rows, "công tác phí") is None


def test_a_turn_that_needed_no_rewrite_pins_nothing():
    """``standalone_question`` is NULL when the raw question was already
    standalone — it is then its own stable key and there is nothing to replay."""
    rows = [_asked("nghỉ phép năm"), _answered([DOC_A], standalone=""),
            _asked("nghỉ phép năm")]

    assert followup.pinned_question(rows, "nghỉ phép năm") is None


def test_the_current_turn_cannot_pin_itself():
    """The turn's own user row is already persisted and is the LAST row."""
    rows = [_asked("nghỉ phép năm")]

    assert followup.pinned_question(rows, "nghỉ phép năm") is None


def test_the_pin_sets_the_question_retrieval_runs_on():
    """Pinning the displayed line but searching with a fresh rewrite would defeat
    the point — ``search_question`` is what retrieval and the scope protocol use."""
    rows = [_asked("vậy còn nghỉ phép"),
            _answered([DOC_A], standalone="nghỉ phép năm được mấy ngày"),
            _asked("vậy còn nghỉ phép")]
    turn = _Turn(rows, "vậy còn nghỉ phép")

    got = followup.pinned(turn)

    assert got is not None
    assert got.standalone_question == "nghỉ phép năm được mấy ngày"
    assert turn.standalone_question == "nghỉ phép năm được mấy ngày"
    assert "nghỉ phép năm" in turn.search_question
    assert got.needs_clarify is False  # a replay is never an ask-back
