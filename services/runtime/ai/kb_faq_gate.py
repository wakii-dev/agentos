"""T1 precision gate: may this FAQ candidate be served VERBATIM? (ADR-0048, R-14)

Extracted verbatim from :mod:`kb_answer_router` so that module stays inside the
500-LOC budget (rules.md §6.2) — the SAME split, and the same reason, as
``kb_intent_guards`` (the deterministic half of T0) and ``kb_faq_sql`` (the
statement). ``kb_answer_router`` re-exports every name below, so
``kb_answer_router.faq_overlap`` / ``.faq_hit_is_unambiguous`` /
``.FAQ_MIN_OVERLAP`` stay the one import surface for callers and tests.

Nothing here changed with R-3: the gate's thresholds, its measurements and its
rationale are byte-identical. What changed is WHERE it is applied — it decides the
verbatim path only, never whether a FAQ may GROUND an answer
(:mod:`kb_faq_grounding`).
"""
from __future__ import annotations

import re
from typing import Any, Sequence

#: T1 precision guard (measured 2026-10-09 on 400 real HR questions, exact source
#: row as label): cosine alone at TAU_FAQ served the wrong FAQ ~70% of the time —
#: e5 similarities of same-domain Vietnamese questions sit in a narrow band. A
#: clear margin over the runner-up (when the runner-up says something else) plus
#: content-word overlap with the FAQ question lifts precision to ~80% at the cost
#: of recall, and recall is recovered by T2.
FAQ_MARGIN = 0.02
#: Minimum SYMMETRIC (Jaccard) content-word overlap — see :func:`faq_overlap`.
#:
#: TD-0323 (measured 2026-10-12 on all 2352 servable published FAQs): the previous
#: rule divided the intersection by the FAQ's own word count only, so a SHORT query
#: against a LONG FAQ question passed on coincidental words. Real failure —
#: "nhân viên bình thường thì nhận lương ngày nào?" was served the verbatim FAQ
#: "Lương tính bao nhiêu ngày nếu sinh thường?" because {lương, ngày, thường}
#: covered 3/7 = 0.43 ≥ 0.34, even though "thường" matched "bình thường" against
#: "sinh thường" (childbirth) — a silent-wrong T1 answer, served with no verifier.
#:
#: Jaccard counts BOTH sides' uncovered words (that pair scores 3/10 = 0.30) and is
#: 1.0 for an exact question, so the primary recall leg does not move at all.
#: Measured before → after at 0.35:
#:   * self-recall (each FAQ's own question as the query): 94.0% → 94.0% (unchanged),
#:     wrong FAQ 0.5% → 0.5%;
#:   * paraphrase leg (606 stored paraphrases): hit 50.0% → 45.4%, WRONG FAQ
#:     8.6% → 7.4%.
#: The 4.6-point paraphrase cost is accepted on purpose: a blocked T1 falls through
#: to T2 (retrieval + grounded composer + verifier), which answers the same question
#: from the same source WITH a proof, so the trade is "slower but provable" against
#: "fast and silently wrong". Alternatives measured and rejected: max-ratio 0.45
#: closed the same trap but cost 5.8 points, Jaccard 0.30/0.32 left too little
#: headroom over the failing pair.
#:
#: Since R-5 (kb-harness-hardening) that paraphrase leg is measured against the
#: formulation that MATCHED (:func:`matched_formulation`), so a stored way of asking
#: now scores ~1.0 here instead of being judged by its distance from the canonical
#: wording — the bar itself does not move, and the primary (own-question) leg is
#: byte-identical to the numbers above.
FAQ_MIN_OVERLAP = 0.35
_FAQ_STOP = frozenset(
    "la gi thi sao co khong duoc nao the nhu toi em minh ban cho hoi hay va cua cac "
    "nhung mot khi neu ve voi o tai de da se dang bi can phai lam nhe a ak vay roi ma "
    "chi anh chu ai lien he muon biet".split())


def _content_words(text: str) -> set[str]:
    import unicodedata

    folded = unicodedata.normalize("NFD", (text or "").replace("đ", "d").replace("Đ", "D"))
    folded = "".join(c for c in folded if not unicodedata.combining(c)).lower()
    return {w for w in re.findall(r"\w+", folded) if len(w) > 1 and w not in _FAQ_STOP}


def faq_overlap(question: str, faq_question: str) -> float:
    """Jaccard overlap of the two questions' content words (0.0 when either is empty).

    SYMMETRIC on purpose: the asker's uncovered words matter as much as the FAQ's.
    "nhân viên bình thường …" vs "… nếu sinh thường?" share 3 words but each side
    carries 3-4 the other does not, which is exactly what makes them different
    questions (see :data:`FAQ_MIN_OVERLAP`).
    """
    asked = _content_words(question)
    faq = _content_words(faq_question)
    if not asked or not faq:
        return 0.0
    return len(asked & faq) / len(asked | faq)


def matched_formulation(row: dict[str, Any]) -> str:
    """The FAQ wording the score was earned with: the way of asking that won, else
    the canonical question (R-5; ``""`` on a pre-variant row shape)."""
    return str(row.get("matched_text") or row.get("question") or "")


def margin_is_clear(rows: Sequence[dict[str, Any]]) -> bool:
    """Is the top candidate clearly AHEAD of the runner-up? (``FAQ_MARGIN``)

    The "WHICH of two approved answers did you mean" half. ``rows`` carries one row
    per FAQ, so the runner-up is always a different FAQ; two FAQs with the same
    answer are not a conflict.
    """
    if len(rows) <= 1:
        return True
    top, second = rows[0], rows[1]
    same_answer = (_content_words(str(second.get("answer") or ""))
                   == _content_words(str(top.get("answer") or "")))
    if same_answer:
        return True
    return float(top.get("sim") or 0) - float(second.get("sim") or 0) >= FAQ_MARGIN


def overlap_is_sufficient(question: str, rows: Sequence[dict[str, Any]]) -> bool:
    """Is the top candidate the SAME SUBJECT as the question? (``FAQ_MIN_OVERLAP``)

    The "is this your question at all" half (TD-0323): a short query against a long
    FAQ question used to pass on coincidental words — "nhân viên bình thường thì
    nhận lương ngày nào?" scoring against "Lương tính bao nhiêu ngày nếu sinh
    thường?". That is a RELEVANCE signal, which is why it is the half that applies
    to grounding too (:func:`faq_hit_is_relevant`): pinning the childbirth-pay
    section into a payday question would only add noise.
    """
    top = rows[0]
    if not question or not _content_words(matched_formulation(top)):
        return True
    return faq_overlap(question, matched_formulation(top)) >= FAQ_MIN_OVERLAP


def faq_hit_is_unambiguous(question: str, rows: Sequence[dict[str, Any]]) -> bool:
    """Deterministic acceptance test for the top FAQ candidate (pure).

    Both halves, unchanged — this is the bar for SERVING a FAQ's curated prose
    verbatim, where there is no verifier behind the answer.

    The overlap half measures the asker's words against :func:`matched_formulation`,
    NOT against the canonical question: since R-5 an approved way of asking can be
    what matched, and judging it by how closely it echoes the canonical wording would
    put the recall R-5 adds straight back in the hands of that wording.
    """
    return margin_is_clear(rows) and overlap_is_sufficient(question, rows)


def faq_hit_is_relevant(question: str, rows: Sequence[dict[str, Any]]) -> bool:
    """May the top candidate GROUND an answer? (R-3 — the RELEVANCE half only.)

    Dropping the ambiguity half here is the whole of R-3, and it is a statement
    about what each half MEASURES rather than a relaxed threshold:

    * ``FAQ_MARGIN`` answers "which of two approved answers did you mean". Fatal
      when the curated prose IS the answer; benign when the FAQ only contributes
      the LOCATION of evidence, because the composer must still find the answer in
      that text and the deterministic verifier must still prove every claim from a
      cited chunk (D-4, :mod:`kb_faq_grounding`).
    * ``FAQ_MIN_OVERLAP`` answers "is this your question at all" — a relevance
      signal, so it still applies: evidence from a different subject is noise, and
      noise in the pool is not free.

    Measured consequence on CI (golden ``20261017-ci-restore-s200t``): the two turns
    whose approved answer was lost purely to the tie-break (``g_multi_000405`` t2,
    margin 0.008; ``g_multi_000712`` t2, margin 0.003) get their source section
    pinned; the TD-0323 trap case, which fails OVERLAP, still pins nothing.
    """
    return overlap_is_sufficient(question, rows)


__all__ = [
    "FAQ_MARGIN", "FAQ_MIN_OVERLAP", "faq_hit_is_relevant", "faq_hit_is_unambiguous",
    "faq_overlap", "margin_is_clear", "matched_formulation", "overlap_is_sufficient",
]
