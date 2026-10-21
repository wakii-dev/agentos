"""SQL writers/readers for derived structured facts (``kb_fact``; spec R-24, T-17).

Sibling of :mod:`services.runtime.knowledge.faq_store` — kept separate so neither
file carries two table vocabularies, and because a fact has a different identity
than an FAQ: an FAQ is identified by its *question*, a fact by its *attribute*
(``{phạm vi, thuộc tính, giá trị, đơn vị, nguồn}``, D-19).

``kb_fact`` has no ``source_document_id`` column — lineage runs through
``section_id`` → ``kb_section.document_id``, so every read here joins via the
section and stays tenant-scoped.

ADR-0067 note: :data:`_FACT_SQL` binds a tenant **set** (``tenants``), and every
call site passes it EXPLICITLY — ``[tenant_id]`` for the admin/dedupe/gate/write
functions, :func:`knowledge.tenant_scope.visible_tenants` for :func:`served_facts`
alone. Explicit per call site on purpose: the serving read is the only one allowed
to see a parent tenant's facts, and a shared default would make widening the
others a one-character accident.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from . import tenant_scope

logger = logging.getLogger(__name__)

_FACT_SQL = """
    SELECT f.id, f.attribute, f.value, f.unit, f.value_type, f.section_id,
           f.evidence_span, f.status, f.published_by, f.published_at, f.reject_reason,
           f.subject_entity_id, f.attribute_key,
           f.created_at, f.updated_at, s.section_path, s.document_id, f.tenant_id,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id) FROM kb_applicability ap
             WHERE ap.status = 'active' AND ap.subject_kind = 'fact' AND ap.subject_id = f.id) AS scope_ids
    FROM kb_fact f
    LEFT JOIN kb_section s ON s.id = f.section_id
    WHERE f.tenant_id = ANY(%(tenants)s::text[])
"""


def insert_fact(
    conn: Any, tenant_id: str, *, attribute: str, value: str, value_type: str,
    evidence_span: str, unit: str | None = None, section_id: int | None = None,
    status: str = "candidate", published_by: str | None = None,
    reject_reason: str | None = None,
) -> int:
    """Insert one ``kb_fact`` row; returns its id. Caller commits."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_fact (tenant_id, attribute, value, unit, value_type, "
            "    section_id, evidence_span, status, published_by, published_at, "
            "    reject_reason) "
            "VALUES (%(tenant)s, %(attr)s, %(val)s, %(unit)s, %(vtype)s, %(section)s, "
            "    %(span)s, %(status)s::text, %(pub_by)s, "
            "    CASE WHEN %(status)s::text = 'published' THEN NOW() ELSE NULL END, %(reject)s) "
            "RETURNING id",
            {"tenant": tenant_id, "attr": attribute[:200], "val": value[:500],
             "unit": (unit or None), "vtype": value_type, "section": section_id,
             "span": evidence_span, "status": status, "pub_by": published_by,
             "reject": reject_reason},
        )
        return int(cur.fetchone()["id"])


def find_existing_fact(conn: Any, tenant_id: str, *, attribute: str,
                       section_id: int | None) -> dict[str, Any] | None:
    """The fact row this proposal repeats (same attribute, same source section).

    Write-path probe ⇒ SINGLE tenant (ADR-0067 R-4): a subsidiary must never
    dedupe its own publish against the holding company's fact, nor edit it.
    """
    with conn.cursor() as cur:
        cur.execute(
            _FACT_SQL + " AND f.status <> 'archived' AND f.attribute = %(attr)s"
            "   AND (%(section)s::bigint IS NULL OR f.section_id = %(section)s::bigint)"
            " ORDER BY f.id LIMIT 1",
            {"tenants": [tenant_id], "attr": attribute,
             "section": int(section_id) if section_id else None})
        row = cur.fetchone()
    return dict(row) if row else None


def published_fact_rivals(conn: Any, tenant_id: str, *, attribute: str,
                          scope_ids: Sequence[int],
                          exclude_id: int | None = None) -> list[dict[str, Any]]:
    """Published facts for the SAME attribute in an overlapping scope (condition 4).

    Publish-gate input ⇒ SINGLE tenant (ADR-0067 R-4). A holding-company fact is
    NOT a rival that may block a subsidiary's publish: under D-2 the subsidiary's
    own value wins, so treating it as a contradiction would refuse the more
    specific answer. Cross-level disagreement is handled at the document level by
    ``supersede.apply_parent_precedence`` instead.
    """
    scopes = sorted({int(s) for s in scope_ids or []})
    if not scopes:
        return []
    with conn.cursor() as cur:
        cur.execute(
            _FACT_SQL + " AND f.status = 'published' AND f.attribute = %(attr)s"
            "   AND (%(exclude)s::bigint IS NULL OR f.id <> %(exclude)s::bigint)"
            "   AND EXISTS (SELECT 1 FROM kb_applicability ap"
            "               WHERE ap.status = 'active' AND ap.subject_kind = 'fact' AND ap.subject_id = f.id"
            "                 AND ap.scope_id = ANY(%(scopes)s::bigint[]))"
            " ORDER BY f.id",
            {"tenants": [tenant_id], "attr": attribute, "scopes": scopes,
             "exclude": int(exclude_id) if exclude_id else None})
        return [dict(r) for r in cur.fetchall()]


def set_fact_status(conn: Any, tenant_id: str, fact_id: int, *, status: str,
                    reject_reason: str | None = None) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_fact SET status = %s, reject_reason = COALESCE(%s, reject_reason), "
            "updated_at = NOW() WHERE id = %s AND tenant_id = %s RETURNING id",
            (status, reject_reason, int(fact_id), tenant_id))
        return cur.fetchone() is not None


def retract_facts_for_document(conn: Any, tenant_id: str, document_id: int, *,
                               reason: str, section_ids: Sequence[int] | None = None) -> list[int]:
    """Retract published/candidate facts derived from a document (or given sections)."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_fact f SET status = 'retracted', "
            "    reject_reason = %(reason)s, updated_at = NOW() "
            "WHERE f.tenant_id = %(tenant)s AND f.status IN ('published', 'candidate') "
            "  AND f.section_id IN (SELECT s.id FROM kb_section s "
            "                       WHERE s.document_id = %(doc)s AND s.tenant_id = %(tenant)s "
            "                         AND (%(sections)s::bigint[] IS NULL "
            "                              OR s.id = ANY(%(sections)s::bigint[])))"
            "RETURNING f.id",
            {"tenant": tenant_id, "doc": int(document_id), "reason": reason[:120],
             "sections": [int(s) for s in section_ids] if section_ids else None})
        return [int(r["id"]) for r in cur.fetchall()]


def list_facts(conn: Any, tenant_id: str, *, status: str | None = None,
               document_id: int | None = None, limit: int = 100) -> list[dict[str, Any]]:
    """Admin listing ⇒ SINGLE tenant (ADR-0067 R-4): a subsidiary's admin screens
    show only what that subsidiary owns and may edit."""
    with conn.cursor() as cur:
        cur.execute(
            _FACT_SQL + "   AND (%(status)s::text IS NULL OR f.status = %(status)s)"
            "   AND (%(doc)s::bigint IS NULL OR s.document_id = %(doc)s::bigint)"
            " ORDER BY f.updated_at DESC, f.id DESC LIMIT %(limit)s",
            {"tenants": [tenant_id], "status": status or None,
             "doc": int(document_id) if document_id else None,
             "limit": max(1, min(int(limit), 500))})
        return [dict(r) for r in cur.fetchall()]


def served_facts(conn: Any, tenant_id: str, *, scope_ids: Sequence[int] | None = None,
                 attribute_keys: Sequence[str] | None = None,
                 subject_entity_id: int | None = None,
                 limit: int = 100) -> list[dict[str, Any]]:
    """The answer-time serving read path (spec kb-entity-layer R-3, T-3).

    Returns ONLY facts that are ``published`` AND carry a registry ``attribute_key``.
    Junk / unmapped facts (``attribute_key IS NULL``) are therefore NEVER served — the
    structured-knowledge analogue of the FAQ/fact publish gate. This is the single
    reader the answer path must use to surface structured facts; the entity-aware
    retrieval (Stage 2, T-7) calls it rather than reading ``kb_fact`` directly, so the
    "only mapped+published is served" invariant lives in ONE place.

    Optional filters narrow by applicability scope, registry key, and subject entity;
    identity (tenant) is always server-side.

    ADR-0067: being the serving read, this is the ONE function here that spans the
    reader's visible tenant set — own tenant + active ancestors — so a holding-company
    fact answers for a subsidiary without being copied. Two subsidiaries are never in
    each other's set, and ``f.tenant_id`` comes back on every row so a caller can tell
    whose fact it is.
    """
    clauses = [" AND f.status = 'published'", " AND f.attribute_key IS NOT NULL"]
    params: dict[str, Any] = {
        "tenants": tenant_scope.visible_tenants(conn, tenant_id),
        "limit": max(1, min(int(limit), 500)),
    }
    if attribute_keys:
        clauses.append(" AND f.attribute_key = ANY(%(keys)s::text[])")
        params["keys"] = [str(k) for k in attribute_keys]
    if subject_entity_id is not None:
        clauses.append(" AND f.subject_entity_id = %(subj)s::bigint")
        params["subj"] = int(subject_entity_id)
    if scope_ids:
        clauses.append(
            " AND EXISTS (SELECT 1 FROM kb_applicability ap WHERE ap.status = 'active' AND ap.subject_kind = 'fact'"
            "             AND ap.subject_id = f.id AND ap.scope_id = ANY(%(scopes)s::bigint[]))")
        params["scopes"] = sorted({int(s) for s in scope_ids})
    with conn.cursor() as cur:
        cur.execute(
            _FACT_SQL + "".join(clauses) + " ORDER BY f.id LIMIT %(limit)s", params)
        return [dict(r) for r in cur.fetchall()]


__all__ = [
    "find_existing_fact", "insert_fact", "list_facts", "published_fact_rivals",
    "retract_facts_for_document", "served_facts", "set_fact_status",
]
