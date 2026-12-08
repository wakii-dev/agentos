"""#2884 — a computed TAIL of a composed answer is cut (+ gap line), not the whole answer held.

Spec ``kb-faq-generation-coverage`` · harness component 3 (**Validation**), degrade
to resolvable (G0 inv. 4).

Owner decision #2871 (09/12): a total the platform computes is NOT shown
(``AGENTOS_KB_CALC_DISPLAY`` off) — Tím states the rule, the sources and the
"chưa tính được" gap line. The composer still does the arithmetic itself on a
derivation question ("… Khối Draco thì sao?" → "Vì vậy … được 18 ngày"), the
verifier correctly finds "18" in no cited passage, and the WHOLE answer was held
(``verify_failed``) although the rule sentences before it were proven and already
streamed — measured on ci (image dev-c37553317b0f) 5/5 for mt_switch_unit_03 and
mt_calc_prior_05, 2/5 for mt_calc_prior_02.

**Safe by construction — a TAIL cut only.** The answer is cut at the FIRST sentence
carrying an unsourced figure; that sentence and everything after it go, nothing
after a cut is ever kept. What is kept is a prefix the SAME
:func:`kb_answer_verify.verify_answer` re-proves in full; the caller appends the
existing calculation gap line and re-runs the output guard on the final body. The
verifier is not relaxed and no computed figure is ever shown.

**The cut refuses (the answer stays held, exactly as before) when** any of:

* an unsourced figure is NOT derived — derived means a figure of the QUESTION, or
  the result of ONE ``+ − × ÷`` between two figures of the KEPT text or the
  question; identities (a−a, a÷a, a×1, a+0 …) and article/section numbers
  ("Điều 1") are not operands. An invented figure therefore keeps the answer held;
* a cut sentence conditions, negates, restricts or contrasts
  (:func:`kb_verify_conditions.restricts` — the claim graph's condition vocabulary
  plus "không/chỉ/chưa/nhưng/dù/riêng/trừ/miễn" read on accented text): removing it
  could invert the answer ("… người đang thử việc không có phép năm");
* a cut sentence does not itself state a COMPUTED figure (an unsourced figure that
  IS one arithmetic step on the kept text / question — merely repeating the
  employee's own figure is not one) — the cut removes computations, never a claim
  of its own;
* a cut sentence states a passage figure the kept text does not (wrong by omission);
* a cut sentence is the only one citing one of its chunks (its source would vanish);
* a cut sentence is a list item and the answer has another list item — an
  alternative of a list is never dropped on its own (R-7 rule (a));
* the kept prefix fails verification, has no content, or no longer answers the
  question (R-7 rule (e)).
"""
from __future__ import annotations

import logging
import re
import unicodedata
from itertools import product
from typing import Any, Sequence

from . import kb_number_grounding as numbers
from . import kb_verify_salvage as salvage_mod
from .kb_answer_verify import (
    REASON_UNGROUNDED_CLAIM,
    VerifyResult,
    content_sentences,
    count_content_sentences,
    parse_markers,
    strip_markers,
    verify_answer,
)
from .kb_verify_conditions import restricts
from .kb_verify_text import CITATION_RE

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: A claim token that is a plain number (``claim_set`` already folded "1.500.000").
_NUMBER_RE = re.compile(r"^\d+(?:\.\d+)?$")
#: A legal reference — "Điều 1", "khoản 2", "mục 3" — names a place, not a quantity.
_ARTICLE_RE = re.compile(r"(?<!\w)(?:điều|khoản|mục|chương|điểm|phụ lục)\s+\d+",
                         re.IGNORECASE)
#: Relative tolerance of "a op b == figure" (a ÷ that does not divide exactly).
_REL_TOL = 1e-9


def _operands(text: str) -> set[float]:
    tokens = numbers.claim_set(_ARTICLE_RE.sub(" ", strip_markers(text or "")))
    return {float(t) for t in tokens if _NUMBER_RE.match(t)}


def _passage_figures(text: str, unsourced: Sequence[str]) -> set[str]:
    """Figures ``text`` states other than ``unsourced`` ones (article numbers aside)."""
    tokens = numbers.claim_set(_ARTICLE_RE.sub(" ", strip_markers(text or "")))
    return tokens - set(unsourced)


def _equal(a: float, b: float) -> bool:
    return abs(a - b) <= _REL_TOL * max(1.0, abs(a), abs(b))


def _one_step(value: float, pool: set[float]) -> bool:
    """``value`` = ``a op b`` for ``a, b`` in ``pool``, op in ``+ − × ÷``; a−a and
    a÷a are not steps. (A result equal to an operand needs no step: that figure is
    in the kept text, hence grounded, or in the question.)"""
    for a, b in product(pool, repeat=2):
        results = [a + b, a * b] + ([a - b] + ([a / b] if b else []) if a != b else [])
        if any(_equal(r, value) for r in results):
            return True
    return False


def _asked(question: str) -> set[str]:
    """The figures the employee typed."""
    return numbers.claim_set(_ARTICLE_RE.sub(" ", question or ""))


#: A figure and the word that counts it ("7 năm", "600.000 đồng", "20 ngày").
_COUNTED_RE = re.compile(r"(\d[\d.,]*\d|\d)\s+([^\W\d_]+)")


def _counted(text: str) -> set[tuple[str, str]]:
    """``(figure, counted word)`` pairs of ``text`` — the figure as the claim layer
    normalises it, the word folded; read on NFC text, markers and article numbers out."""
    from .kb_scope import fold

    clean = _ARTICLE_RE.sub(" ", strip_markers(unicodedata.normalize("NFC", text or "")))
    return {(numbers.normalize_claim(n), fold(w)) for n, w in _COUNTED_RE.findall(clean)}


def derived_figures(ungrounded: Sequence[str], *, kept: str,
                    question: str) -> tuple[str, ...]:
    """The figures of ``ungrounded`` that are DERIVED from ``kept`` + ``question``."""
    asked = _asked(question)
    pool = _operands(kept) | _operands(question)
    return tuple(t for t in ungrounded if t in asked
                 or (_NUMBER_RE.match(t) and _one_step(float(t), pool)))


def _cut_offset(text: str, line_index: int, sentence: str) -> int | None:
    """Character offset in ``text`` where the content sentence at ``line_index``
    begins — after any marker the trailing-marker convention put in front of it,
    which belongs to the sentence BEFORE (kept)."""
    own = sentence
    while (lead := CITATION_RE.match(own)) is not None:
        own = own[lead.end():].lstrip()
    lines = [m for m in re.finditer(r"[^\n]+", text or "") if m.group(0).strip()]
    if line_index >= len(lines):
        return None
    found = lines[line_index].group(0).find(own)
    return None if found < 0 else lines[line_index].start() + found


def _refuse(failure: VerifyResult, outcome: str, cut: Sequence[str] = ()):
    logger.info("kb verify derived: refusing (%s)", outcome)
    return salvage_mod.Salvage(False, result=failure, dropped=tuple(cut), outcome=outcome)


def drop_derived(
    text: str, hits: Sequence[dict[str, Any]], failure: VerifyResult, *,
    question: str, tool_numbers: Sequence[Any] = (),
) -> salvage_mod.Salvage | None:
    """Cut the computed tail, or refuse as before.

    ``None`` ⇒ the failure is not an unsourced-figure failure with located offences,
    and the R-7 salvage decides as today. Otherwise a
    :class:`kb_verify_salvage.Salvage`: ``ok`` with ``derived=True`` (the caller says
    the gap and guards the body), or refused — counted, after which the R-7 salvage
    decides exactly as it did before this module existed."""
    offences = [o for o in failure.offending if o.reason == REASON_UNGROUNDED_CLAIM]
    if failure.ok or failure.reason != REASON_UNGROUNDED_CLAIM or not offences \
            or any(o.sentence_index < 0 for o in offences):
        return None
    first = min(offences, key=lambda o: (o.line_index, o.sentence_index))
    by_id = {int(h["chunk_id"]): h for h in hits if h.get("chunk_id") is not None}
    walked = list(content_sentences(text, by_id))
    at = next((w for w in walked if (w[0], w[1]) == (first.line_index,
                                                     first.sentence_index)), None)
    offset = None if at is None else _cut_offset(text, at[0], at[2])
    if offset is None:
        return _refuse(failure, salvage_mod.OUTCOME_REFUSED_UNSALVAGEABLE)
    kept = text[:offset].rstrip()
    cut = [w for w in walked if (w[0], w[1]) >= (at[0], at[1])]
    cut_text = [w[2] for w in cut]
    if set(derived_figures(failure.detail, kept=kept, question=question)) \
            != set(failure.detail):
        return _refuse(failure, salvage_mod.OUTCOME_REFUSED_UNSALVAGEABLE, cut_text)
    pool = _operands(kept) | _operands(question)
    computed = {t for t in failure.detail
                if _NUMBER_RE.match(t) and _one_step(float(t), pool)}
    # A figure the employee typed, written with the word they wrote after it ("làm
    # 7 năm" → "7 năm"), is a repetition even when a step also yields it (7 = 10 − 3):
    # it proves no arithmetic. "4 năm" asked → "4 ngày" answered is a new quantity.
    typed = _counted(question)
    if any(not {t for t in _counted(s) - typed if t[0] in computed} for s in cut_text):
        # Every cut sentence must itself state a COMPUTED figure (not merely the
        # employee's own): a sentence that does not is a claim of its own, and no
        # word list can say it is safe to lose.
        return _refuse(failure, salvage_mod.OUTCOME_REFUSED_DEPENDENCY, cut_text)
    if any(_passage_figures(s, failure.detail) - _passage_figures(kept, ()) for s in cut_text):
        # A policy figure only the cut part states would vanish ⇒ wrong by omission.
        return _refuse(failure, salvage_mod.OUTCOME_REFUSED_DEPENDENCY, cut_text)
    if any(restricts(strip_markers(s)) for s in cut_text):
        return _refuse(failure, salvage_mod.OUTCOME_REFUSED_CONDITION, cut_text)
    kept_ids = set(parse_markers(kept))
    graph = salvage_mod.claim_graph(text, by_id)
    items = {n.line_index for n in graph.nodes if n.list_item}
    if any(not set(parse_markers(s)) <= kept_ids for s in cut_text) or (
            len(items) > 1 and any(w[0] in items for w in cut)):
        return _refuse(failure, salvage_mod.OUTCOME_REFUSED_DEPENDENCY, cut_text)
    result = verify_answer(kept, hits, question=question, tool_numbers=tool_numbers)
    if not result.ok or not count_content_sentences(kept) \
            or not salvage_mod.still_answers(kept, question):
        return _refuse(failure, salvage_mod.OUTCOME_REFUSED_REMAINDER, cut_text)
    logger.info("kb verify derived: cut a computed tail of %d sentence(s)", len(cut))
    return salvage_mod.Salvage(True, kept, result, tuple(cut_text),
                               salvage_mod.OUTCOME_PRUNED_DERIVED, derived=True)


__all__ = ["derived_figures", "drop_derived"]
