"""Do two FAQ answers say the same part of the source? (spec kb-faq-admin-restore R-1/R-4)

ONE definition, shared by the publish gate's same-document duplicate rule
(:func:`faq_derived.select_batch_holds`) and the FAQ golden's coverage metric
(``ai/eval/kb_faq_golden_metrics.coverage``), so "same answer" can never be measured one
way and enforced another.

Two answers overlap when their spans, located in the normalised source text, share at
least one character range. A span that cannot be located (no source text given, or a
reference recorded on a slightly different extraction) falls back to token containment:
``|A ∩ B| / min(|A|, |B|) ≥ token_overlap_min``.

Why the gate needs it (R-4 fix, golden T-11 V0 on H100): e5 question↔question cosine is
≥ 0.9 for different Vietnamese template questions ("… có hiệu lực từ ngày nào?" vs
"… áp dụng cho đối tượng nào?"), so cosine alone held 73 of 135 FAQ, 42 of which answered
something their kept partner did not. A duplicate must ask alike AND answer the same span
(OQ-25 / TD-0580: the second signal).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, Sequence

#: Token-containment floor for an unlocatable span. Mirrors
#: ``thresholds.yaml: kb_faq_golden.matching.span_token_overlap_min`` (the golden passes
#: its own value); the gate's spans are verbatim, so it nearly always locates them.
SPAN_TOKEN_OVERLAP_MIN = 0.5

_WS = re.compile(r"\s+")


def norm_text(text: Any) -> str:
    """NFC + casefold + collapsed whitespace — the comparison form of spans and source."""
    return _WS.sub(" ", unicodedata.normalize("NFC", str(text or ""))).strip().casefold()


def _intervals(spans: Iterable[Any], doc_norm: str) -> list[tuple[int, int]]:
    out = []
    for span in spans:
        s = norm_text(span)
        at = doc_norm.find(s) if s and doc_norm else -1
        if at >= 0:
            out.append((at, at + len(s)))
    return out


def _tokens(spans: Iterable[Any]) -> set[str]:
    return {t for s in spans for t in norm_text(s).split() if t}


def spans_overlap(a: Sequence[Any], b: Sequence[Any], doc_norm: str,
                  token_overlap_min: float = SPAN_TOKEN_OVERLAP_MIN) -> bool:
    """Interval overlap on the source text; token containment when a span cannot be
    located. ``doc_norm`` must already be :func:`norm_text` of the source ("" = none)."""
    ia, ib = _intervals(a, doc_norm), _intervals(b, doc_norm)
    if ia and ib:
        return any(x0 < y1 and y0 < x1 for x0, x1 in ia for y0, y1 in ib)
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / min(len(ta), len(tb)) >= token_overlap_min


def answer_spans(row: Any) -> list[str]:
    """The spans of an FAQ row; a row that carries only its answer text is one span."""
    get = row.get if hasattr(row, "get") else (lambda k, d=None: getattr(row, k, d))
    spans = [str(s) for s in (get("answer_spans") or []) if str(s).strip()]
    return spans or [str(get("answer") or "")]


__all__ = ["SPAN_TOKEN_OVERLAP_MIN", "answer_spans", "norm_text", "spans_overlap"]
