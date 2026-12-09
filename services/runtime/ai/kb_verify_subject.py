"""R-3 — the answer must be about the case the question NAMES (offence ``subject_mismatch``).

Spec ``docs/specs/kb-role-clarify-conflict-precision.html`` R-3 · T-3 · harness
component 3 (**Validation**). CI 2026-10-29: "Nhân viên bán thuốc được thưởng
FriendSell thế nào?" was answered from the TVDVKH passage and PASSED the verifier —
every figure was in a cited chunk and every sentence was cited, just from the
wrong case. The checks of :func:`kb_answer_verify.verify_answer` prove a sentence
is grounded; none proved it is grounded in the RIGHT subject.

The rule, deterministic and without a model: when the question names a branch
(:func:`kb_branch.named_branch` over THIS turn's retrieved set — the one definition
of "branch", no list of job titles), a content sentence may cite only passages of
that branch or NEUTRAL passages. A sentence citing a passage that carries a
competing branch's distinguishing terms is offence ``subject_mismatch``. "Neutral"
is exactly what :func:`kb_branch.narrow` keeps, so the R-1 narrowing and this
check cannot disagree on which passage belongs to which case. A case named by a
table ROW KEY rather than a heading ("CBQL" in ``| CBQL | 5.000.000 đồng |``) is
:mod:`kb_branch_rows`'s, read the same way (#2889). No named case (or no question)
⇒ the rule does not run.

A failure is handled like every other verifier failure: the turn is held
(``verify_failed``) and :mod:`kb_verify_salvage` may drop the offending sentence;
the remainder re-faces the full verifier, this rule included.
"""
from __future__ import annotations

from typing import Any, Sequence

from . import kb_branch
from . import kb_branch_rows
from . import kb_number_grounding as numbers
from . import metrics as ai_metrics

REASON_SUBJECT_MISMATCH = "subject_mismatch"

#: Closed ``code`` label space of ``agentos_kb_verify_offence_total`` (R-6): the
#: verifier's ``REASON_*`` values (literals — importing them would close a cycle; a
#: test pins the two equal). Anything else folds to ``other``.
OFFENCE_CODES = frozenset({
    "no_citation_marker", "citation_not_retrieved", "claim_not_in_cited_chunk",
    "redaction_sentinel_leftover", "uncited_content_sentence", REASON_SUBJECT_MISMATCH,
})


def _verifier():
    # Lazy: :mod:`kb_answer_verify` imports THIS module to call :func:`verdict`, and
    # the sentence walk + marker grammar below are its own (one definition, §6.4).
    from . import kb_answer_verify

    return kb_answer_verify


def sentence_citations(text: str) -> dict[tuple[int, int], frozenset[int]]:
    """``(line_index, sentence_index) → cited ids`` for every sentence of ``text``.

    Same addressing as :func:`kb_answer_verify.content_sentences` and the same two
    marker placements it accepts: inside the sentence, or the trailing convention
    ("…năm. [c:1] …") where the marker opens the NEXT fragment. A leading marker of
    a non-first sentence therefore belongs to the sentence BEFORE it, not to it.
    """
    verify = _verifier()
    out: dict[tuple[int, int], frozenset[int]] = {}
    lines = [ln for ln in verify._LINE_SPLIT_RE.split(text or "") if ln.strip()]
    for line_index, line in enumerate(lines):
        sentences = verify.split_sentences(line)
        for i, sentence in enumerate(sentences):
            own = sentence.strip()
            if i:
                while (lead := verify.CITATION_RE.match(own)) is not None:
                    own = own[lead.end():].lstrip()
            ids = set(verify.parse_markers(own))
            nxt = sentences[i + 1].lstrip() if i + 1 < len(sentences) else ""
            while (trail := verify.CITATION_RE.match(nxt)) is not None:
                ids.update(verify.parse_markers(trail.group(0)))
                nxt = nxt[trail.end():].lstrip()
            out[(line_index, i)] = frozenset(ids)
    return out


def subject_offences(
    text: str, hits: Sequence[dict[str, Any]], *, question: str,
) -> tuple[numbers.Offence, ...]:
    """Every content sentence of ``text`` citing a passage of a case the question
    did NOT name, located (R-7 (1) addressing). ``()`` when the rule does not run."""
    if not (question or "").strip():
        return ()
    by_id = {int(h["chunk_id"]): h for h in hits if h.get("chunk_id") is not None}
    # #2889: a whole table ROW KEY said in the question ("CBQL") is the case, and then
    # the headings are not consulted — the same precedence as kb_clarify.decide.
    off_branch = set(kb_branch_rows.off_case_ids(hits, question=question))
    if not off_branch:
        branch = kb_branch.named_branch(
            kb_branch.branches(hits, question=question, score_ratio=None),
            question=question)
        if branch is None:
            return ()
        off_branch = {cid for cid, hit in by_id.items()
                      if not kb_branch.narrow([hit], branch)}
    if not off_branch:
        return ()
    cited = sentence_citations(text)
    return tuple(
        numbers.Offence(i, line, REASON_SUBJECT_MISMATCH, sentence[:160])
        for line, i, sentence, _c in _verifier().content_sentences(text, by_id)
        if cited.get((line, i), frozenset()) & off_branch)


def verdict(text: str, hits: Sequence[dict[str, Any]], cited_ids: tuple[int, ...],
            *, question: str) -> Any:
    """The verifier's LAST check: ``ok`` unless a sentence is about the wrong case."""
    verify = _verifier()
    offending = subject_offences(text, hits, question=question)
    if not offending:
        return verify.VerifyResult(True, "", cited_ids=cited_ids)
    return verify.VerifyResult(
        False, REASON_SUBJECT_MISMATCH, cited_ids=cited_ids,
        detail=tuple(o.claim for o in offending), offending=offending)


def record_offence(code: str) -> None:
    """Count the reason that failed a WHOLE answer (R-6). Called once per such turn
    by :func:`kb_verify_salvage.salvage` — the one call every whole-answer failure
    reaches — never per streamed prefix, so a held sentence is not counted N times."""
    ai_metrics.KB_VERIFY_OFFENCE.labels(
        code=code if code in OFFENCE_CODES else "other").inc()


__all__ = [
    "OFFENCE_CODES", "REASON_SUBJECT_MISMATCH", "record_offence", "sentence_citations",
    "subject_offences", "verdict",
]
