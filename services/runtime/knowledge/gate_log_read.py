"""The gate journal read (``kb_gate_log``) with the read-tab department scope
(spec kb-doc-faq-lifecycle v2 R-37, D-23) and the decision ``origin`` (R-52 sub-tabs).

``faq_store.list_gate_log`` delegates here (``faq_store`` sits at its 500-LOC budget). Same
columns and order as before, plus ``department_slug`` and ``origin``. A row's department is
the owner department of its document: the journalled ``document_id``, else the FAQ's
source document. A row with no document (or a category without owner) is seen by every
reader of the tab (:mod:`read_scope`). ``departments=None`` (admin) reads everything.
Filtered in SQL before ``LIMIT``.

``origin`` tells a person's decision from the automatic gate's own, from values the
journal already stores (no new decision word): a chain decision carries its
``approval_stage_id`` and the acting role (``faq_approval.journal``); the publish gate's
rejects / source-change retracts carry neither (``faq_store.log_gate`` docstring). So
``origin = 'human'`` when a stage or a role is recorded, else ``'system'``. The R-52 tab
"Cổng chặn" = ``decision=rejected`` + ``origin=system``; "Huỷ" = ``decision=rejected`` +
``origin=human`` (a Cấp 1/2 cancel always names its stage, ``faq_delete``).
"""
from __future__ import annotations

from typing import Any, Collection

from . import read_scope

ORIGIN_HUMAN = "human"
ORIGIN_SYSTEM = "system"
ORIGINS: frozenset[str] = frozenset({ORIGIN_HUMAN, ORIGIN_SYSTEM})

_ORIGIN_SQL = ("CASE WHEN g.approval_stage_id IS NOT NULL OR coalesce(g.actor_role, '') <> '' "
               f"THEN '{ORIGIN_HUMAN}' ELSE '{ORIGIN_SYSTEM}' END")

_SQL = (
    "SELECT g.id, g.subject_kind, g.subject_id, g.document_id, g.section_path, "
    "       g.decision, g.reason_code, g.detail, g.gate_version, g.actor, "
    "       g.actor_role, g.approval_stage_id, s.stage_key, s.label AS stage_label, "
    "       g.created_at, nullif(c.owner_department_slug, '') AS department_slug, "
    f"      {_ORIGIN_SQL} AS origin "
    "FROM kb_gate_log g "
    "LEFT JOIN kb_approval_stage s ON s.id = g.approval_stage_id "
    "LEFT JOIN kb_faq f ON g.subject_kind = 'faq' AND f.id = g.subject_id "
    "LEFT JOIN kb_document d ON d.id = coalesce(g.document_id, f.source_document_id) "
    "LEFT JOIN kb_category c ON c.id = d.category_id "
    "WHERE g.tenant_id = %(tenant)s "
    "  AND (%(decision)s::text IS NULL OR g.decision = %(decision)s) "
    f"  AND (%(origin)s::text IS NULL OR {_ORIGIN_SQL} = %(origin)s) "
    f"  AND {read_scope.predicate('c.owner_department_slug')} "
    "ORDER BY g.created_at DESC, g.id DESC LIMIT %(limit)s")


def list_gate_log(conn: Any, tenant_id: str, *, decision: str | None = None,
                  limit: int = 100, departments: Collection[str] | None = None,
                  origin: str | None = None) -> list[dict[str, Any]]:
    """The gate journal, newest first (``actor_role`` + stage: R-19), narrowed to the
    reader's ``departments`` (``read_scope.visible``; ``None`` = all) and, when given,
    to one ``origin`` (``human`` | ``system``; anything else ⇒ ``ValueError``)."""
    if origin is not None and origin not in ORIGINS:
        raise ValueError(f"origin must be one of {sorted(ORIGINS)}")
    with conn.cursor() as cur:
        cur.execute(_SQL, {"tenant": tenant_id, "decision": decision or None,
                           "origin": origin, "limit": max(1, min(int(limit), 500)),
                           "depts": read_scope.bind(departments)})
        return [dict(r) for r in cur.fetchall()]


__all__ = ["ORIGINS", "ORIGIN_HUMAN", "ORIGIN_SYSTEM", "list_gate_log"]
