"""Document → document ``thay_thế`` / ``sửa_đổi`` relations at ingest (spec
``kb-entity-layer`` R-6, T-6; ADR-0054 D-17).

When a newly ingested document's text CITES the code it supersedes or amends
("… thay thế Quyết định số QĐ-2026-014", "… sửa đổi, bổ sung QĐ-DM-01"), that
citation is lifted into a first-class, span-verified :data:`kb_relation` between
two ``van_ban`` entities — the newer document (subject) and the referenced one
(object). This is the *textual* ground, complementary to the *date* ground in
:mod:`services.runtime.knowledge.supersede` (which flips a peer's status by
in-document date). The two never conflict: supersede-by-date owns the lifecycle
``status`` flip; this module only records the relation the text states.

Why a separate module (not inside ``supersede.py``): the Wave-2 cache worker adds
an eviction hook in ``supersede.py``; keeping relation creation here avoids a
write-conflict on that file, and the two concerns are independent anyway.

Design invariants (harness-first — reliability from the frame, not the model):

* **No LLM.** The citation is found by a deterministic phrase+code regex; the
  object code is extracted verbatim from the source.
* **Span-verified.** Every relation goes through
  :func:`entity_store.admit_relation`, which reuses the FAQ gate's verbatim-span
  check — a relation whose evidence span is not word-for-word in the section is
  REFUSED, never inserted.
* **Idempotent.** Re-ingesting the same document resolves to the same folded
  entities + same source document, so :func:`entity_store.relation_exists`
  suppresses a duplicate insert.
* **Never auto-merge an entity clash.** A referenced code that collides with an
  ambiguous entity (shared alias) raises :class:`entity_store.EntityClash`; the
  reference is skipped and left for a human, consistent with OQ-3.
* **Best-effort.** The caller (``kb_ingest``) runs this after the document is
  already ``ready``; a failure here must never fail the upload.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from services.runtime.ai.kb_scope import fold

logger = logging.getLogger(__name__)

#: Trigger phrase → relation predicate (closed vocab). Diacritics kept — the stored
#: content is real Vietnamese; ``IGNORECASE`` covers casing.
_TRIGGERS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"thay\s+thế", re.IGNORECASE), "thay_the"),
    (re.compile(r"sửa\s+đổi", re.IGNORECASE), "sua_doi"),
)

#: How far after the trigger phrase to look for the referenced document code.
_WINDOW = 80

#: A candidate code token: starts alnum (incl. ``Đ``/``đ``), then alnum + the
#: separators legal codes use (``- / .``). Hyphenated/slashed codes stay one token.
_CODE_TOKEN = re.compile(r"[0-9A-Za-zĐđ][0-9A-Za-zĐđ./\-]*")

#: Folded (ascii, upper) abbreviations that mark a token as a document code. A code
#: must ALSO contain a digit, so a bare prose word never qualifies. Deliberately a
#: SMALL list of the common FRT/VN legal document kinds — precision over recall
#: (the relational share is ~1%, so a false relation costs more than a missed one).
_CODE_ABBREVS = ("QD", "TT", "ND", "CV", "HD", "QC", "BB", "KH", "QYD")


@dataclass(frozen=True)
class DocReference:
    """One supersede/amend citation found in a section."""

    predicate: str
    code: str
    span: str


def _looks_like_code(token: str) -> bool:
    """A document-code token: contains a known legal abbreviation AND a digit."""
    folded = fold(token).upper().replace(" ", "")
    return any(abbr in folded for abbr in _CODE_ABBREVS) and any(c.isdigit() for c in token)


def _find_code(tail: str) -> re.Match[str] | None:
    """The first code-like token in ``tail`` (the text right after a trigger)."""
    for match in _CODE_TOKEN.finditer(tail):
        if _looks_like_code(match.group(0)):
            return match
    return None


def extract_doc_references(text: str) -> list[DocReference]:
    """Supersede/amend citations in ``text`` (deterministic, de-duplicated).

    For each ``thay thế`` / ``sửa đổi`` trigger, the first document code within
    :data:`_WINDOW` chars after it becomes the object; the evidence span is the
    VERBATIM slice from the trigger to the end of that code (so it passes the span
    gate unchanged). At most one reference per ``(predicate, folded-code)``.
    """
    if not text:
        return []
    out: list[DocReference] = []
    seen: set[tuple[str, str]] = set()
    for trigger, predicate in _TRIGGERS:
        for match in trigger.finditer(text):
            tail = text[match.end(): match.end() + _WINDOW]
            code_match = _find_code(tail)
            if code_match is None:
                continue
            code = code_match.group(0).strip(".-/")
            if not code:
                continue
            key = (predicate, fold(code))
            if key in seen:
                continue
            seen.add(key)
            span = text[match.start(): match.end() + code_match.end()].strip()
            out.append(DocReference(predicate=predicate, code=code, span=span))
    return out


def _ensure_subject_entity(conn: Any, tenant_id: str, doc: dict[str, Any]) -> dict[str, Any] | None:
    """The ``van_ban`` entity for the document being ingested (canonical = its code,
    else its title). The other identifier is kept as an alias so entity-aware
    retrieval (T-7) can expand on either. ``None`` on an unresolved clash."""
    from services.runtime.knowledge import entity_store

    code = str(doc.get("doc_code") or "").strip()
    title = str(doc.get("title") or "").strip()
    canonical = code or title
    if not canonical:
        return None
    aliases: list[str] = []
    if code and title and fold(title) != fold(canonical):
        aliases.append(title)
    try:
        return entity_store.ensure_entity(
            conn, tenant_id, type="van_ban", canonical_name=canonical, aliases=aliases)
    except entity_store.EntityClash as exc:
        logger.info("kb doc-relations: subject %r is an ambiguous entity — skipped (%s)",
                    canonical, exc)
        return None


def create_doc_relations(conn: Any, tenant_id: str, document_id: int) -> dict[str, Any]:
    """Create ``thay_thế`` / ``sửa_đổi`` relations cited by ``document_id`` (T-6).

    Scans the document's sections for supersede/amend citations and, for each,
    admits a span-verified relation ``this_document → predicate → referenced_code``.
    Idempotent (re-ingest adds nothing new), clash-safe (ambiguous entities skipped),
    and self-reference-safe (a document never supersedes itself). Caller commits.

    Returns ``{document_id, admitted, refused, skipped_existing, references, reason?}``.
    """
    from services.runtime.knowledge import entity_store, faq_gate

    out: dict[str, Any] = {"document_id": int(document_id), "admitted": 0,
                           "refused": 0, "skipped_existing": 0, "references": 0}
    if not entity_store.entity_layer_present(conn):
        out["reason"] = "entity_layer_absent"
        return out

    doc = faq_gate.load_document(conn, tenant_id, int(document_id))
    if doc is None:
        out["reason"] = "document_not_found"
        return out
    content = str(doc.get("content") or "")
    sections = faq_gate.load_sections(conn, tenant_id, int(document_id), content)

    references: list[tuple[DocReference, int, str]] = []
    for section in sections.values():
        section_text = str(section.get("text") or "")
        for ref in extract_doc_references(section_text):
            references.append((ref, int(section["id"]), section_text))
    out["references"] = len(references)
    if not references:
        return out

    subject = _ensure_subject_entity(conn, tenant_id, doc)
    if subject is None:
        out["reason"] = "subject_unresolved"
        return out
    subject_id = int(subject["id"])
    subject_folded = subject.get("name_folded")

    done: set[tuple[str, str]] = set()
    for ref, section_id, section_text in references:
        key = (ref.predicate, fold(ref.code))
        if key in done:
            continue
        done.add(key)
        if fold(ref.code) == subject_folded:
            continue  # a document never supersedes itself
        try:
            obj = entity_store.ensure_entity(
                conn, tenant_id, type="van_ban", canonical_name=ref.code)
        except entity_store.EntityClash as exc:
            out["refused"] += 1
            logger.info("kb doc-relations: object %r ambiguous — skipped (%s)", ref.code, exc)
            continue
        object_id = int(obj["id"])
        if object_id == subject_id:
            continue
        if entity_store.relation_exists(
                conn, tenant_id, subject_entity_id=subject_id, predicate=ref.predicate,
                object_entity_id=object_id, source_document_id=int(document_id)):
            out["skipped_existing"] += 1
            continue
        admission = entity_store.admit_relation(
            conn, tenant_id, subject_entity_id=subject_id, predicate=ref.predicate,
            evidence_span=ref.span, section_text=section_text,
            object_entity_id=object_id, source_document_id=int(document_id),
            section_id=section_id)
        if admission.admitted:
            out["admitted"] += 1
        else:
            out["refused"] += 1
            logger.info("kb doc-relations: relation refused (%s): %s",
                        admission.reason, admission.detail)
    if out["admitted"]:
        logger.info("kb doc-relations tenant=%s doc=%s admitted=%s predicates=%s",
                    tenant_id, document_id, out["admitted"],
                    sorted({r.predicate for r, _, _ in references}))
    return out


__all__ = ["DocReference", "create_doc_relations", "extract_doc_references"]
