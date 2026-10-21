"""Citations: the ONE shape (builders) and the gate on the ``done`` door — no
``answered`` turn without a source.

Builders (:func:`citation_from_hit`, :func:`citation_from_faq`) moved here unchanged
from ``kb_answer_frames`` (500-LOC budget), which re-exports them.

B, 2026-10-21 (kb-v2-port T-11): on the H100 model the share of answered turns with a
citation fell to 93 %. An answer the employee cannot trace to a document is exactly the
silent-wrong rules §0 invariant 4 forbids, and §4.6 says unverifiable text is HELD,
never shown. The verifier already demands a ``[c:<id>]`` marker that names a retrieved
chunk, but the citation LIST is built after it (cache hit, T1 FAQ, salvage, frame strip,
condition audit), so a list can still arrive empty or malformed at ``emit_done``.

This is the deterministic backstop, applied once, at :func:`kb_answer_frames.emit_done`
— the door every tier's ``done`` frame goes through — so no tier can forget it:

* :func:`valid_citations` keeps only well-formed entries: an integer ``document_id``
  plus either an integer ``chunk_id`` (T2 / cache) or an integer ``faq_id`` (T1);
* an ``answered`` verdict with **zero** valid entries is replaced by the standard
  "không xác minh được" refusal (:func:`kb_answer_frames.verify_failed_frame`), with
  reason :data:`REASON_NO_VALID_CITATION`. That refusal is counted by the tier metric
  (``verify_failed``) and filed in ``kb_unanswered`` like every other verify failure,
  so the rate stays measurable instead of disappearing.

Malformed entries next to a valid one are dropped from the frame (the FE renders only
sources it can open). No model call, no threshold.
"""
from __future__ import annotations

import logging
from typing import Any

from . import kb_answer_prompt as copy
from . import kb_answer_router as router
from . import kb_cell_coords as cell_coords
from . import kb_citation_compact as compact

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: ``kb_unanswered.reason`` / log reason of an answered turn held for lack of a source.
REASON_NO_VALID_CITATION = "no_valid_citation"


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_valid(citation: Any) -> bool:
    """One citation the FE can open: a document plus the chunk or FAQ it came from."""
    if not isinstance(citation, dict) or not _is_int(citation.get("document_id")):
        return False
    return _is_int(citation.get("chunk_id")) or _is_int(citation.get("faq_id"))


def valid_citations(citations: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """The well-formed subset of ``citations``, order kept."""
    return [c for c in (citations or []) if is_valid(c)]


def held_frame(turn: Any, resolution: Any, *, tier: str) -> dict[str, Any]:
    """The ``done`` frame that REPLACES an answered turn with no valid source."""
    from . import kb_answer_frames as frames

    logger.warning("kb turn %s: answered %s turn carried no valid citation — held",
                   getattr(turn, "turn_id", "?"), tier)
    return frames.verify_failed_frame(turn, resolution, [], reason=REASON_NO_VALID_CITATION)




def citation_from_hit(hit: dict[str, Any], *, query: str = "") -> dict[str, Any]:
    """The ONE citation shape (spec §API ``done.data.citations[]``).

    R-4 (``kb-feedback-wave``) added three fields and changed NONE: ``doc_code``
    falls back to the code printed inside the passage when the column is empty,
    ``section_label`` carries the readable leaf of ``section_path`` (the full ladder
    still travels), and ``snippet`` is a ≤``SNIPPET_CHARS`` window around the
    ``query``-matching sentence (omitted ⇒ the passage's opening, never an error).

    R-5 (``kb-quality-wave-2``): built COORDINATE-FREE at BIRTH — label/excerpt by
    :mod:`kb_citation_compact`, the ladder here — because this dict is what the
    cache stores and what lands in ``kb_message.citations``.
    """
    text = str(hit.get("text") or "")
    section_path = hit.get("section_path") or ""
    return {
        "chunk_id": int(hit["chunk_id"]),
        "document_id": int(hit["document_id"]),
        "title": cell_coords.without_coords(str(hit.get("title") or "")),
        "section_path": cell_coords.without_coords(str(section_path)),
        "page_from": hit.get("page_from"),
        "effective_from": hit.get("effective_from"),
        **compact.compact_fields(
            text=text, section_path=section_path, doc_code=hit.get("doc_code"),
            query=query, limit=copy.SNIPPET_CHARS),
    }


def citation_from_faq(faq: router.FaqHit, *, query: str = "") -> dict[str, Any]:
    """Same shape for a T1 answer. ``chunk_id`` is ``None``: an FAQ is sourced from a
    document SECTION, not a retrieved chunk — the key stays present so the FE reads one
    shape only. Coordinate-free like :func:`citation_from_hit` (R-5 (c), "cột NGUỒN")."""
    return {
        "chunk_id": None,
        # Exact FAQ attribution for 👎 auto-retract (R-25) — see faq_lifecycle.
        "faq_id": faq.id,
        "document_id": faq.document_id,
        "title": cell_coords.without_coords(str(faq.title or "")),
        "section_path": cell_coords.without_coords(str(faq.section_path or "")),
        "page_from": None,
        "effective_from": faq.effective_from,
        **compact.compact_fields(
            text=faq.answer, section_path=faq.section_path, doc_code=faq.doc_code,
            query=query, limit=copy.SNIPPET_CHARS),
    }


__all__ = [
    "REASON_NO_VALID_CITATION", "citation_from_faq", "citation_from_hit", "held_frame",
    "is_valid", "valid_citations",
]
