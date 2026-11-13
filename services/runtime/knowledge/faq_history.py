"""One FAQ's history for the Portal (spec kb-doc-faq-lifecycle R-20 "tab lịch sử", R-24 /
BR-14 audit): its content revisions + every ``kb_gate_log`` journal line written for it.

Observability component, read-only. The journal is the audit trail the transitions
already write (``faq_approval.journal`` / ``faq_store.log_gate``: actor, role, stage,
decision, reason) — this reads it per FAQ instead of making the screen page through
the tenant-wide ``/kb/gate-log``. Revisions come from ``faq_store.list_revisions`` (the
one revision reader). Department scope is the caller's business (the route).
"""
from __future__ import annotations

from typing import Any

#: Journal lines returned per FAQ (newest first). A longer history is cut and said so
#: (``journal_truncated``), never silently.
JOURNAL_LIMIT = 500

_JOURNAL_SQL = """
SELECT g.id, g.decision, g.reason_code, g.detail, g.actor, g.actor_role,
       g.approval_stage_id, s.stage_key, s.label AS stage_label, g.document_id,
       g.created_at AS at
  FROM kb_gate_log g
  LEFT JOIN kb_approval_stage s ON s.id = g.approval_stage_id
 WHERE g.tenant_id = %(t)s AND g.subject_kind = 'faq' AND g.subject_id = %(faq)s
 ORDER BY g.created_at DESC, g.id DESC
 LIMIT %(limit)s
"""


def history(conn: Any, tenant_id: str, faq_id: int) -> dict[str, Any]:
    """``{faq_id, revisions, journal, journal_truncated}`` — the caller checked the FAQ
    exists in the tenant and that the reader may see its department."""
    from .faq_store import list_revisions

    with conn.cursor() as cur:
        cur.execute(_JOURNAL_SQL, {"t": tenant_id, "faq": int(faq_id),
                                   "limit": JOURNAL_LIMIT + 1})
        journal = [dict(r) for r in cur.fetchall()]
    return {"faq_id": int(faq_id),
            "revisions": list_revisions(conn, tenant_id, faq_id, limit=200),
            "journal": journal[:JOURNAL_LIMIT],
            "journal_truncated": len(journal) > JOURNAL_LIMIT}


__all__ = ["JOURNAL_LIMIT", "history"]
