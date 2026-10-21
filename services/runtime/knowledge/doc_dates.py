"""In-document date extraction with verbatim evidence (spec R-27, T-20; ADR-0054).

Supersede must be decided by the date **written in the document**, never by
``created_at`` / upload time (ADR-0054 amendment B 2026-10-08). That makes the
extraction a *Validation* problem, not a prompting problem (rules.md §0):

* the proposer here is a **deterministic regex over Vietnamese date forms** — the
  same text always yields the same date, with no model in the loop and therefore
  no per-case prompt tuning to chase;
* whatever is proposed is then re-grounded through the shared
  :func:`services.runtime.ai.eval.grounding.verify_span`, the exact same gate the
  FAQ publish gate uses. A date that cannot be proved verbatim is **discarded**;
* :func:`verify_doc_date_proposal` is the public door, so an optional LLM proposer
  (Part B) can be added later WITHOUT a second verification path — it would have to
  pass the identical check. No LLM is called today.

Two kinds are recognised, ranked: ``effective`` (ngày hiệu lực) outranks ``issued``
(ngày ban hành), matching ADR-0054 "ngày hiệu lực, hoặc ngày ban hành nếu không ghi
ngày hiệu lực".

**Ambiguity is never resolved by guessing.** Two *different* effective dates in one
document ⇒ no date is returned, so the document simply does not participate in
automatic supersede (the caller raises a ``kb_conflict`` instead). Repeats of the
same date are fine.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date

logger = logging.getLogger(__name__)

KIND_EFFECTIVE = "effective"
KIND_ISSUED = "issued"

#: How far BEFORE a date we look for a marker phrase. Wide enough for
#: "Quyết định này có hiệu lực thi hành kể từ ngày …", tight enough that a marker
#: belonging to a different sentence cannot capture the date.
MARKER_WINDOW = 90

# Date forms. Deliberately a SUBSET of grounding._DATE_PATTERN so that everything
# this module proposes is verifiable by the shared verifier — if the two drifted,
# we would propose dates the gate always rejects.
_DATE_RE = re.compile(
    r"(?P<words>ngày\s+\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+\d{4})"
    r"|(?P<numeric>\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b)"
    r"|(?P<iso>\b\d{4}-\d{1,2}-\d{1,2}\b)",
    re.IGNORECASE,
)

# Marker phrases, matched as a SUFFIX of the accent-folded, lower-cased,
# whitespace-collapsed window immediately before the date — so "Có Hiệu Lực" / "co
# hieu luc" / a line break all hit the same rule, while a marker belonging to an
# earlier sentence cannot capture this date ("ban hành ngày X. Có hiệu lực từ Y"
# must classify Y as effective, not issued).
#
# Markers deliberately STOP before the date's own leading "ngày": the ``words`` date
# form starts at "ngày", so "ban hành ngày …" leaves only "ban hành" in the window.
_EFFECTIVE_MARKERS = (
    "co hieu luc tu", "co hieu luc ke tu", "hieu luc ke tu", "hieu luc tu",
    "hieu luc thi hanh tu", "hieu luc thi hanh ke tu", "thi hanh ke tu",
    "ap dung ke tu", "ap dung tu", "bat dau ap dung tu", "co gia tri tu",
    "co hieu luc", "hieu luc",
)
_ISSUED_MARKERS = (
    "ban hanh", "ngay ban hanh", "ngay ky", "ky ngay", "da ky", "nguoi ky",
)

_WS_RE = re.compile(r"\s+")
#: Trailing punctuation between a marker and its date ("Hiệu lực: 01/10/2026").
_MARKER_TRAIL = " \t:.,;-–—=>"
#: The date's own leading word. The ``words`` form CONSUMES it ("ngày 01 tháng 10
#: năm 2026"), the ``numeric``/``iso`` forms do NOT — so for "ban hành ngày
#: 15/09/2026" the marker window still ends in "ngay" and the marker list, which
#: deliberately stops before it, would miss. :func:`_marker_before` therefore
#: retries once without it instead of doubling every entry in both marker tables.
#: Bug found by the synthetic golden gate (T-8/T-18, 2026-10-09): a policy saying
#: "có hiệu lực từ ngày 01/06/2026" — the most common Vietnamese phrasing — got NO
#: date, so it never participated in supersede and two versions stayed live.
_DATE_LEAD = "ngay"
# Vietnamese diacritics → ASCII. Explicit table (not unicodedata.normalize) because
# "đ" has no decomposition and must still fold to "d".
_FOLD = str.maketrans({
    **{c: "a" for c in "àáạảãâầấậẩẫăằắặẳẵ"},
    **{c: "e" for c in "èéẹẻẽêềếệểễ"},
    **{c: "i" for c in "ìíịỉĩ"},
    **{c: "o" for c in "òóọỏõôồốộổỗơờớợởỡ"},
    **{c: "u" for c in "ùúụủũưừứựửữ"},
    **{c: "y" for c in "ỳýỵỷỹ"},
    "đ": "d",
})


@dataclass(frozen=True)
class DocDate:
    """A date proven to be written in the document.

    ``span`` is a VERBATIM slice of the source text (the evidence stored on
    ``kb_document.doc_date_span``), ``kind`` is :data:`KIND_EFFECTIVE` or
    :data:`KIND_ISSUED`.
    """

    value: date
    kind: str
    span: str

    @property
    def iso(self) -> str:
        return self.value.isoformat()


def _fold(text: str) -> str:
    return _WS_RE.sub(" ", text.casefold().translate(_FOLD))


def _parse_match(match: re.Match[str]) -> date | None:
    """Parse one date match the SAME way the shared verifier does."""
    try:
        if match.group("iso"):
            year, month, day = (int(p) for p in match.group("iso").split("-"))
        elif match.group("numeric"):
            day, month, year = (int(p) for p in re.split(r"[/-]", match.group("numeric")))
        else:
            day, month, year = (int(p) for p in re.findall(r"\d+", match.group("words")))
        return date(year, month, day)
    except ValueError:
        # Out-of-range day/month (e.g. 31/02/2026) — a typo in the source, not a date.
        return None


def _marker_before(text: str, start: int, markers: tuple[str, ...]) -> tuple[str, int] | None:
    """Longest marker from ``markers`` ending right before ``start``.

    Returns ``(marker, offset)`` where ``offset`` is the index in ``text`` at which
    the marker begins, so the caller can slice a VERBATIM evidence span. Scanning
    offsets (rather than indexing the folded string) is required because folding
    collapses whitespace and therefore does not preserve offsets.
    """
    window_start = max(0, start - MARKER_WINDOW)
    for offset in range(window_start, start):
        folded = _fold(text[offset:start]).rstrip(_MARKER_TRAIL)
        if folded in markers:
            return folded, offset
        # "ban hành ngày 15/09/2026" / "có hiệu lực từ ngày 01/06/2026": the
        # numeric date did not consume its leading "ngày", so drop that one word
        # and compare again (see :data:`_DATE_LEAD`). The offset is unchanged, so
        # the evidence span still covers the marker phrase verbatim.
        if folded.endswith(f" {_DATE_LEAD}"):
            trimmed = folded[: -(len(_DATE_LEAD) + 1)].rstrip(_MARKER_TRAIL)
            if trimmed in markers:
                return trimmed, offset
    return None


def _classify(text: str, start: int) -> str | None:
    """Which kind of date starts at ``start``, from the marker phrase before it.

    Effective outranks issued (ADR-0054): a document that states both a ban-hành and
    a hiệu-lực date is superseded on the hiệu-lực one.
    """
    for markers, kind in ((_EFFECTIVE_MARKERS, KIND_EFFECTIVE),
                          (_ISSUED_MARKERS, KIND_ISSUED)):
        if _marker_before(text, start, markers) is not None:
            return kind
    return None


def _evidence_span(text: str, match: re.Match[str], kind: str) -> str:
    """Verbatim slice covering the marker phrase + the date.

    Falls back to the bare date text when the wider slice would contain a SECOND
    date — the verifier requires exactly one date in the quote, so a greedy span
    would make an otherwise good extraction unverifiable.
    """
    markers = _EFFECTIVE_MARKERS if kind == KIND_EFFECTIVE else _ISSUED_MARKERS
    found = _marker_before(text, match.start(), markers)
    if found is not None:
        candidate = text[found[1]:match.end()].strip()
        if len(_DATE_RE.findall(candidate)) == 1:
            return candidate
    return match.group(0).strip()


#: Why :func:`extract_doc_date` returned ``None`` — the bounded label of
#: ``agentos_kb_doc_date_missing_total`` (TD-0294).
MISSING_REASONS = ("empty", "no_marked_date", "conflicting_dates", "unverified")


def _missing(reason: str) -> None:
    from . import metrics as _m

    _m.DOC_DATE_MISSING.labels(reason=reason).inc()
    return None


def extract_doc_date(text: str) -> DocDate | None:
    """The document's own date, or ``None`` when it cannot be proved.

    ``None`` is returned for every ambiguous or unverifiable case — no date is a
    valid, safe outcome (the caller then refuses to auto-supersede and files a
    ``kb_conflict``), whereas a guessed date would silently retire a live policy.
    """
    if not text or not text.strip():
        return _missing("empty")
    found: dict[str, list[tuple[date, str]]] = {KIND_EFFECTIVE: [], KIND_ISSUED: []}
    for match in _DATE_RE.finditer(text):
        kind = _classify(text, match.start())
        if kind is None:
            continue
        value = _parse_match(match)
        if value is None:
            continue
        found[kind].append((value, _evidence_span(text, match, kind)))

    for kind in (KIND_EFFECTIVE, KIND_ISSUED):
        hits = found[kind]
        if not hits:
            continue
        distinct = {value for value, _ in hits}
        if len(distinct) > 1:
            logger.info(
                "doc_date: %d different %s dates in one document (%s) — refusing to "
                "pick one; the document will not auto-supersede (R-27)",
                len(distinct), kind, sorted(d.isoformat() for d in distinct),
            )
            return _missing("conflicting_dates")
        value, span = hits[0]
        verified = verify_doc_date_proposal(text, value.isoformat(), span)
        if verified is None:
            logger.info("doc_date: %s date %s failed verify_span — discarded",
                        kind, value.isoformat())
            return _missing("unverified")
        return DocDate(value=value, kind=kind, span=verified)
    return _missing("no_marked_date")


def verify_doc_date_proposal(text: str, iso_value: str, quote: str) -> str | None:
    """Ground a proposed ``(date, quote)`` pair; returns the quote or ``None``.

    The single verification door for ANY proposer (the regex above today, an LLM
    Part-B extraction later): the quote must exist verbatim in ``text`` and must
    denote exactly ``iso_value`` as a date.
    """
    from services.runtime.ai.eval.grounding import verify_span

    if not isinstance(quote, str) or not quote.strip():
        return None
    try:
        date.fromisoformat(iso_value)
    except (TypeError, ValueError):
        return None
    result = verify_span(text, iso_value, {"quote": quote}, "date")
    return quote.strip() if result.get("status") == "verified" else None


__all__ = [
    "KIND_EFFECTIVE", "KIND_ISSUED", "MARKER_WINDOW", "MISSING_REASONS", "DocDate",
    "extract_doc_date", "verify_doc_date_proposal",
]
