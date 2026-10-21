"""R-39 (TD-0589, wave-4 §13.3 round 2) — a deictic follow-up that continues a
Q&A workbook thread and asks about a SIBLING ROW must stay answerable.

This file replaces its round-1 (TD-0585) contents, which tested a CATEGORY-grain
``_section_key`` fold that round 2 removed. The honest root (§13.3 step 6): no
grain of ``section_path`` narrower than the DOCUMENT can separate a sibling-row
continuation that should stay answerable from one that should release — they are
the same structural event with opposite correct outcomes, and the discriminator
is the live pool + verifier, not the section path. On the baseline_v1 multi-turn
golden each tightening of the anchor grain LOST recall:

    wave-3 document grain   multiturn verdict_accuracy 0.8981
    wave-4 section grain                               0.8704
    round-1 category grain                             0.8611  (worse)

so round 2 reverts to document grain: the anchor only stops answering off a
DIFFERENT document (#16), and ``restrict_to`` keeps every admitted row of the
anchored workbook, so the row the employee actually asked about survives.

These fixtures use SYNTHETIC workbook rows (no golden text, no PII). Every rule
is a pure function of transcript rows + hit dicts.
"""
from __future__ import annotations

from services.runtime.ai import kb_evidence_admit as admit
from services.runtime.ai import kb_followup_topic as followup

#: ONE Q&A workbook document; each ROW is its own leaf section under a category
#: node. The path grammar mirrors the real corpus: ``<book> › <book> · <category>
#: - <row question>``.
DOC_WB = 918
FOREIGN = 207
_BOOK = "Workbook QA › Workbook QA · "

#: Two sibling rows of the SAME category — the thread settles on SALARY_GOLD, the
#: deictic follow-up ("Còn … thì có khác không?") is about SALARY_ECOM.
SALARY_GOLD = _BOOK + "Salary - vi sao thuong gold tap the chua len bang luong"
SALARY_ECOM = _BOOK + "Salary - cach tinh thuong ecom ra sao"
#: A row of a DIFFERENT category of the SAME workbook document.
OTHER_ROW = _BOOK + "Nghi viec - thu tuc xin nghi viec gom nhung gi"


def _wb_hit(section_path: str, *, score: float, chunk_id: int,
            document_id: int = DOC_WB) -> dict:
    """A workbook-row hit: same ``document_id``, a per-row ``section_path``."""
    return {"chunk_id": chunk_id, "document_id": document_id, "score": score,
            "fts_rank": 1, "vector_rank": 1, "vector_score": 0.8,
            "text": "noi dung dong — khong phai van ban that", "title": "Workbook QA",
            "section_path": section_path, "section_id": chunk_id}


def _foreign_hit(*, score: float, chunk_id: int) -> dict:
    """A look-alike row of a DIFFERENT document (#16)."""
    return {"chunk_id": chunk_id, "document_id": FOREIGN, "score": score,
            "fts_rank": 1, "vector_rank": 1, "vector_score": 0.8,
            "text": "chinh sach khac — look-alike", "title": "Khac",
            "section_path": "FAQ › FAQ · thanh toan - cach lam de nghi thanh toan",
            "section_id": chunk_id}


def _wb_answered(section_path: str) -> dict:
    """An answered turn that cited ONE workbook row (citation carries
    ``section_path`` but no ``section_id`` — the stored shape)."""
    return {"role": "assistant", "verdict": "answered",
            "citations": [{"document_id": DOC_WB, "section_path": section_path}],
            "standalone_question": "", "content": "…"}


def _asked(question: str) -> dict:
    return {"role": "user", "content": question, "verdict": None,
            "citations": None, "standalone_question": None}


class _Turn:
    """Minimal ``KbTurn`` stand-in — the rules read transcript + question only."""

    def __init__(self, rows: list[dict], question: str) -> None:
        self.turn_id = "kbt_deictic_test"
        self.clean_question = question
        self.search_question = question
        self.standalone_question = ""
        self._kb_history_rows = list(rows)


def test_the_anchor_does_not_split_a_workbook_into_rows():
    """R-39: a workbook citation anchors the whole DOCUMENT. ``holds`` is true for
    every row of that document — the sibling row the deictic follow-up asks about
    is still "the thread's", which is what keeps it in the pool."""
    found = followup.anchor_from_rows(
        [_asked("vi sao thuong gold tap the"), _wb_answered(SALARY_GOLD)])
    assert found.document_ids == frozenset({DOC_WB})
    assert found.holds(_wb_hit(SALARY_ECOM, score=1.0, chunk_id=1)) is True
    assert found.holds(_wb_hit(OTHER_ROW, score=1.0, chunk_id=2)) is True
    assert found.holds(_foreign_hit(score=1.0, chunk_id=3)) is False


def test_a_sibling_row_deictic_continuation_stays_answerable():
    """R-39 red-when-reverted (the exact regression the narrower grains caused).

    Turn 0 answered SALARY_GOLD. The deictic follow-up ("Còn cách tính thưởng ecom
    thì có khác không?") is the SALARY_ECOM sibling row. Document grain keeps every
    workbook row in ``restrict_to``, so SALARY_ECOM — the row actually asked about —
    survives and the turn is answered.

    Re-narrow the grain (make ``holds``/``restrict_to`` key on the ``section_path``
    or its category fold, as R-35 / round-1 did) and SALARY_ECOM is dropped from
    ``restrict_to``: the composer can only see SALARY_GOLD and the turn abstains.
    The membership assert below is what goes red.
    """
    found = followup.anchor_from_rows(
        [_asked("vi sao thuong gold tap the"), _wb_answered(SALARY_GOLD)])
    pool = [_wb_hit(SALARY_ECOM, score=1.0, chunk_id=201),   # the asked-about row
            _wb_hit(SALARY_GOLD, score=0.9, chunk_id=202),
            _wb_hit(OTHER_ROW, score=0.85, chunk_id=203),
            _foreign_hit(score=0.8, chunk_id=204)]           # #16 look-alike
    assert followup.binds(pool, found) is True
    kept = followup.restrict_to(pool, found)
    kept_ids = {h["chunk_id"] for h in kept}
    assert 201 in kept_ids                       # the sibling row MUST survive
    assert kept_ids == {201, 202, 203}           # whole workbook kept, foreign dropped


def test_candidates_answers_a_sibling_row_continuation_from_the_document():
    """End-to-end through the ONE admission door: a sibling-row deictic
    continuation is answered from the thread's document pool, never emptied."""
    turn = _Turn([_asked("thuong gold tap the"), _wb_answered(SALARY_GOLD),
                  _asked("con cach tinh thuong ecom thi co khac khong")],
                 "con cach tinh thuong ecom thi co khac khong")
    pool = [_wb_hit(SALARY_ECOM, score=1.0, chunk_id=211),
            _wb_hit(SALARY_GOLD, score=0.9, chunk_id=212)]
    result = admit.candidates(turn, pool)
    assert result.reason is None
    assert result.hits                                   # pool is NOT emptied
    assert all(h["document_id"] == DOC_WB for h in result.hits)


def test_a_workbook_thread_still_drops_a_foreign_lookalike():
    """The #16 guarantee survives document grain: a DIFFERENT document is dropped
    by ``restrict_to`` even though the whole anchored workbook is kept."""
    found = followup.anchor_from_rows(
        [_asked("thuong gold tap the"), _wb_answered(SALARY_GOLD)])
    pool = [_wb_hit(SALARY_ECOM, score=1.0, chunk_id=221),
            _foreign_hit(score=0.95, chunk_id=222)]
    kept = followup.restrict_to(pool, found)
    assert {h["document_id"] for h in kept} == {DOC_WB}
