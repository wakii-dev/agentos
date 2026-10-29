"""Answer-time conflict gate — an OPEN ``kb_conflict`` blocks its sources (R-25).

R-25 says: same attribute, same applicability scope, different values from two
sources that are both in force ⇒ file a ``kb_conflict`` **and block answering in
that scope** until the sources are fixed. The filing half already existed in two
places (:mod:`.supersede` for unorderable document versions, :mod:`.faq_publish`
for disagreeing derived values); the BLOCKING half did not, so the T2 composer
still answered from whichever chunk happened to rank first — a silent-wrong
answer on exactly the data the platform had already flagged as untrustworthy
(rules.md §0: "fail-loud, never guess silently").

This module is that missing half, as a *Validation*-tier read: one tenant-scoped
query over the open conflicts, no model, no heuristics.

Three properties it is built to have:

1. **Document-grained, not scope-grained.** A conflict is blocking when one of
   its two subject documents is in the EVIDENCE set of this turn. Blocking the
   whole scope on any open conflict would take an unrelated question down with
   it; blocking only when BOTH sides are retrieved would let top-k truncation
   hide the contradiction (answering from one side is precisely the failure, so
   one side in evidence still blocks — spec kb-role-clarify OQ-3).

   R-4 (spec ``kb-role-clarify-conflict-precision``): the evidence set is what
   the caller names as the BASIS of the answer (``evidence_document_ids`` —
   after admission, scope restriction and branch narrowing, on the question's
   topic), not every document that surfaced in retrieval. On CI 2026-10-29 five
   ``doc_date`` flags between off-topic documents (online sales, refunds…)
   blocked "phép năm cộng dồn" because those documents merely ranked in the pool.
2. **Self-healing.** Both subject documents must still be ``ready``. The moment
   an admin supersedes/archives one of them — or a later sync does — the pair
   stops blocking, with no second place to remember to flip. ``status`` on the
   conflict row ('resolved') is honoured too, so an explicit admin decision also
   releases the gate.
3. **Only document subjects.** FAQ/fact-level ``value`` conflicts are already
   enforced at their own tier (``faq_gate`` pulls BOTH sides out of T1), so this
   gate deliberately looks at ``document:<id>`` subjects only — the T2 evidence
   path. A subject string of any other shape is ignored rather than parsed
   loosely.
"""
from __future__ import annotations

import logging
from typing import Any, Iterable, Sequence

from services.runtime.ai import metrics as ai_metrics

from .metrics import record_conflict_blocked

logger = logging.getLogger(__name__)

#: ``kb_conflict.subject_a`` / ``subject_b`` prefix written by
#: :func:`.supersede.record_doc_date_conflict`.
SUBJECT_DOCUMENT_PREFIX = "document:"

#: Backlog/refusal reason code (bounded vocabulary — label + UI copy).
REASON_OPEN_CONFLICT = "kb_conflict_open"

# Both subjects must be ``document:<digits>``; the regex is applied in SQL so a
# malformed row can never reach the ``int()`` below. ``status='open'`` means an
# admin has not decided yet (a 'resolved' row no longer blocks).
_OPEN_SQL = """
    SELECT id, kind, attribute, detail, scope_id, subject_a, subject_b
    FROM kb_conflict
    WHERE tenant_id = %(tenant)s
      AND status = 'open'
      AND subject_a ~ '^document:[0-9]+$'
      AND subject_b ~ '^document:[0-9]+$'
    ORDER BY id
"""

# Which of the referenced documents are still live. Tenant-scoped through
# ``kb_collection`` exactly like retrieval, so a cross-tenant id cannot be probed.
_READY_SQL = """
    SELECT d.id
    FROM kb_document d
    JOIN kb_collection c ON c.id = d.collection_id
    WHERE c.tenant_id = %(tenant)s
      AND d.status = 'ready'
      AND d.id = ANY(%(doc_ids)s::bigint[])
"""


def _document_id(subject: str) -> int | None:
    """``"document:812"`` → ``812``; anything else → ``None`` (never guessed)."""
    raw = str(subject or "")
    if not raw.startswith(SUBJECT_DOCUMENT_PREFIX):
        return None
    try:
        return int(raw[len(SUBJECT_DOCUMENT_PREFIX):])
    except ValueError:
        return None


def _clean_ids(document_ids: Iterable[Any]) -> set[int]:
    out: set[int] = set()
    for raw in document_ids or ():
        try:
            out.add(int(raw))
        except (TypeError, ValueError):
            continue  # a hit without a document id cannot match a conflict subject
    return out


def blocking_conflicts(
    conn: Any, tenant_id: str, *, document_ids: Sequence[Any],
    evidence_document_ids: Sequence[Any] | None = None,
) -> list[dict[str, Any]]:
    """Open conflicts that forbid answering from this turn's evidence (R-25, R-4).

    ``document_ids`` are the documents of the turn's pool (the retrieval hits);
    ``evidence_document_ids`` the subset the answer is BASED on (R-4). ``None`` =
    the whole pool is evidence (the pre-R-4 rule). An id in the evidence set that
    is not in the pool is ignored — the evidence set can only NARROW. A conflict
    touching the pool but none of the evidence is logged as ``not_in_evidence``
    and does not block. Returns one row per blocking conflict::

        {"conflict_id": int, "kind": str, "attribute": str, "detail": str,
         "scope_id": int | None, "document_ids": [int, int]}

    Empty list = nothing blocks. Read-only; the caller owns the transaction.

    Raises ``ValueError`` on an empty ``tenant_id`` — fail-closed, mirroring
    ``hybrid_search`` / ``list_visible_scopes``: a gate that silently queried
    every tenant would be worse than no gate.
    """
    if not tenant_id:
        raise ValueError("blocking_conflicts requires a non-empty tenant_id (fail-closed)")
    pool = _clean_ids(document_ids)
    candidates = pool if evidence_document_ids is None else (
        pool & _clean_ids(evidence_document_ids))
    if not pool:
        _record_outcome(blocked=False, outside=False)
        return []
    with conn.cursor() as cur:
        cur.execute(_OPEN_SQL, {"tenant": tenant_id})
        rows = [dict(r) for r in cur.fetchall()]
    pairs: list[tuple[dict[str, Any], int, int]] = []
    referenced: set[int] = set()
    outside: list[int] = []
    for row in rows:
        left, right = _document_id(row["subject_a"]), _document_id(row["subject_b"])
        if left is None or right is None or left == right:
            continue
        if not candidates & {left, right}:
            if pool & {left, right}:
                outside.append(int(row["id"]))  # R-4: surfaced, but not the basis
            continue  # the contradiction is not in this turn's evidence
        pairs.append((row, left, right))
        referenced.update((left, right))
    if outside:
        logger.info("kb conflict gate: tenant=%s conflict(s) %s not_in_evidence "
                    "(document in the pool, not the basis of the answer)",
                    tenant_id, outside)
    if not pairs:
        _record_outcome(blocked=False, outside=bool(outside))
        return []
    with conn.cursor() as cur:
        cur.execute(_READY_SQL, {"tenant": tenant_id, "doc_ids": sorted(referenced)})
        live = {int(r["id"]) for r in cur.fetchall()}

    out: list[dict[str, Any]] = []
    for row, left, right in pairs:
        if left not in live or right not in live:
            # One side was retired (superseded/archived) or belongs to another
            # tenant — there is no live contradiction left to protect against.
            continue
        out.append({
            "conflict_id": int(row["id"]),
            "kind": str(row.get("kind") or ""),
            "attribute": str(row.get("attribute") or ""),
            "detail": str(row.get("detail") or ""),
            "scope_id": int(row["scope_id"]) if row.get("scope_id") is not None else None,
            "document_ids": sorted((left, right)),
        })
    _record_outcome(blocked=bool(out), outside=bool(outside))
    if out:
        record_conflict_blocked()
        logger.warning(
            "kb conflict gate: tenant=%s blocked by %d open conflict(s) %s",
            tenant_id, len(out), [row["conflict_id"] for row in out],
        )
    return out


def _record_outcome(*, blocked: bool, outside: bool) -> None:
    """R-6: one verdict per gate call — ``blocked`` wins over ``not_in_evidence``
    (a turn refused is refused, whatever else surfaced), else ``clear``."""
    outcome = "blocked" if blocked else ("not_in_evidence" if outside else "clear")
    ai_metrics.KB_CONFLICT_GATE.labels(outcome=outcome).inc()


__all__ = ["REASON_OPEN_CONFLICT", "SUBJECT_DOCUMENT_PREFIX", "blocking_conflicts"]
