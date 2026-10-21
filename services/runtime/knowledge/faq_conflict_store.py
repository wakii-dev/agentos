"""Readers for the ``kb_conflict`` oversight table (spec R-25, R-27; ADR-0055).

Split out of :mod:`services.runtime.knowledge.faq_store` when that module reached its
500-LOC budget (rules.md §6.2) — and they are the obvious piece to move, because
``kb_conflict`` is not an FAQ row: it records "two PUBLISHED things disagree", filed
by :func:`services.runtime.knowledge.faq_publish.record_value_conflict` (the writer)
and read by the KB-admin screen. ``faq_store`` re-exports both names, so
``faq_store.list_conflicts`` stays the one import surface for callers — the same
shape ``kb_answer_router`` has with ``kb_intent_guards``.

A conflict is only ever RESOLVED here (status flip + who/when). Nothing re-publishes:
the way back into T1 is the next ingest of a corrected source, which re-runs the
publish gate.
"""
from __future__ import annotations

from typing import Any

from .kb_acl_predicates import conflict_live


def list_conflicts(conn: Any, tenant_id: str, *, include_resolved: bool = False,
                   limit: int = 100) -> list[dict[str, Any]]:
    """Open conflicts (newest first): contradicting values (R-25) and unorderable
    document versions (R-27). ``include_resolved`` adds the handled ones."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.id, c.kind, c.attribute, c.subject_a, c.subject_b, c.detail, "
            "       c.status, c.scope_id, s.label AS scope_label, c.resolved_by, "
            "       c.resolved_at, c.created_at "
            "FROM kb_conflict c LEFT JOIN kb_scope s ON s.id = c.scope_id "
            "WHERE c.tenant_id = %(tenant)s "
            f"  AND {conflict_live('c')} "
            "  AND (%(all)s OR c.status = 'open') "
            "ORDER BY c.created_at DESC, c.id DESC LIMIT %(limit)s",
            {"tenant": tenant_id, "all": bool(include_resolved),
             "limit": max(1, min(int(limit), 500))})
        return [dict(r) for r in cur.fetchall()]


def resolve_conflict(conn: Any, tenant_id: str, conflict_id: int, *, actor: str) -> bool:
    """Mark one OPEN conflict handled; ``False`` when it is absent or already closed."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_conflict SET status = 'resolved', resolved_by = %s, "
            "resolved_at = NOW() WHERE id = %s AND tenant_id = %s AND status = 'open' "
            "RETURNING id", (actor[:120], int(conflict_id), tenant_id))
        return cur.fetchone() is not None


__all__ = ["list_conflicts", "resolve_conflict"]
