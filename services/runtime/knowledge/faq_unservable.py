"""Drift detector for the FAQ ↔ document lifecycle invariant (spec kb-golden-90 R-1).

:mod:`faq_lifecycle` holds the RULE ("published FAQ ⇒ its source document is live")
and enforces it at every writer that moves ``kb_document.status``. This module holds
the two things that make the rule observable and self-healing rather than merely
intended:

* :func:`count_published_unservable` / :func:`refresh_unservable_gauge` — the number
  of rows currently violating it, per tenant. Before this existed the violation was
  invisible: on CI, 209 FAQ sat ``published`` behind three documents archived by the
  connector sync on 2026-10-15, and the only symptom was the KB answering "chưa tìm
  thấy văn bản" to 59 questions it held HR-approved answers for.
* :func:`sweep_unservable` — the LEVEL-triggered reconcile. The per-writer hooks are
  edge-triggered and therefore only as complete as the list of writers; this one
  reads STATE, so a status written by a path with no hook (``doc_ingest.mark_failed``
  cannot take one — that module is at its 500-LOC budget), by a writer added next
  quarter, or by hand in SQL during an incident, is still corrected.

Split from :mod:`faq_lifecycle` for the 500-LOC budget (§6.2) and NOT from
:mod:`metrics` by preference — that module is itself exactly at budget, so the gauge
could not be added beside the other KB series. It is one concern in two files, not a
second rule: everything here calls :func:`faq_lifecycle.sync_for_document`.

Pure DB + Prometheus. Every function takes the ``conn`` it is handed and **the caller
commits**, so a sweep can run inside the boot transaction that discovered the drift.
"""
from __future__ import annotations

import logging
from typing import Any


from . import faq_lifecycle, metrics as _m
from .business_date import BUSINESS_DATE_SQL
from .metrics_extra import FAQ_PUBLISHED_UNSERVABLE  # T-3 owns the series

logger = logging.getLogger(__name__)

#: "The source document is not live", as SQL — the same three grounds
#: :func:`faq_gate.verify_source_live` applies in Python (status, plus lifecycle in
#: ``faq_gate.LIVE_LIFECYCLE`` for a managed row / both ends of the effective window
#: for a legacy row). ONE constant shared by the count and the sweep so the
#: number an operator sees and the set the reconcile repairs can never disagree: a
#: gauge counting something the reconcile does not fix could never reach zero, and a
#: sweep repairing something the gauge does not count would look like a no-op.
NOT_LIVE_SQL = (
    "(d.status <> 'ready' "
    " OR (d.lifecycle_status IS NOT NULL "
    "     AND d.lifecycle_status NOT IN ('pending_effective', 'effective')) "
    " OR (d.lifecycle_status IS NULL AND ( "
    f"     (d.effective_from IS NOT NULL AND d.effective_from > {BUSINESS_DATE_SQL}) "
    f"     OR (d.effective_to IS NOT NULL AND d.effective_to < {BUSINESS_DATE_SQL}))))"
)

#: Published FAQ that cannot be served because their source document is not live.
#: A GAUGE, not a counter: the operator's question is "how many are broken right
#: now", and the answer has to be able to go back DOWN when a document returns to
#: service. ``tenant`` is the only label, folded to the closed set in :mod:`metrics`
#: (R-10 bounded cardinality — never document id, title or question).

_COUNT_SQL = (
    "SELECT f.tenant_id AS tenant_id, count(*) AS n "
    "FROM kb_faq f JOIN kb_document d ON d.id = f.source_document_id "
    "WHERE f.status = 'published' AND " + NOT_LIVE_SQL + " GROUP BY f.tenant_id"
)

_TARGETS_SQL = (
    "SELECT DISTINCT f.source_document_id AS doc, f.tenant_id AS tenant_id "
    "FROM kb_faq f JOIN kb_document d ON d.id = f.source_document_id "
    "WHERE f.status = 'published' AND " + NOT_LIVE_SQL + " ORDER BY 1 LIMIT %s"
)


def count_published_unservable(conn: Any) -> dict[str, int]:
    """``{tenant_id: n}`` published FAQ whose source document is not live (R-1).

    The cheapest shape the question has: two tables joined on a primary key, one
    aggregate, no sub-selects and no per-row work — safe to run at boot and after a
    reconcile. An empty dict means the invariant holds, which is exactly what the
    spec's acceptance ("đếm trên CI = 0") asserts. Read-only.
    """
    with conn.cursor() as cur:
        cur.execute(_COUNT_SQL)
        return {str(row["tenant_id"]): int(row["n"]) for row in cur.fetchall()}


def refresh_unservable_gauge(conn: Any) -> int:
    """Publish :data:`FAQ_PUBLISHED_UNSERVABLE` from the drift query; return the total.

    Every known tenant is written — zeros included — so a tenant that has been
    repaired reports 0 instead of keeping its last non-zero sample forever. A gauge
    only set when something is found is indistinguishable from a gauge nobody
    updates, which is the failure mode this metric exists to end.
    """
    totals: dict[str, int] = {tenant: 0 for tenant in _m.KNOWN_TENANTS}
    for tenant, number in count_published_unservable(conn).items():
        key = tenant if tenant in _m.KNOWN_TENANTS else "other"
        totals[key] = totals.get(key, 0) + number
    for tenant, number in totals.items():
        FAQ_PUBLISHED_UNSERVABLE.labels(tenant=tenant).set(number)
    return sum(totals.values())


def sweep_unservable(conn: Any, *, limit: int = 200,
                     actor: str = faq_lifecycle.ACTOR_LIFECYCLE) -> dict[str, Any]:
    """Reconcile every document currently violating the invariant. Caller commits.

    Returns ``{"documents": n, "retracted": [faq_id, ...]}``. Each document goes
    through :func:`faq_lifecycle.sync_for_document`, so a sweep and a writer hook
    produce the same rows, the same revisions and the same journal entries — there
    is no "repair mode" that behaves differently from the live path.

    ``limit`` bounds one pass in DOCUMENTS (not FAQ), so a large backlog degrades
    into several passes instead of one unbounded transaction at boot. A sweep that
    finds anything logs at WARNING with the count: by construction the only way to
    get here is a writer that did not enforce the rule, and that is worth a line in
    the log even though the sweep repairs it.
    """
    with conn.cursor() as cur:
        cur.execute(_TARGETS_SQL, (max(1, int(limit)),))
        targets = [(int(row["doc"]), str(row["tenant_id"])) for row in cur.fetchall()]
    retracted: list[int] = []
    for document_id, tenant in targets:
        retracted += faq_lifecycle.sync_for_document(
            conn, document_id, tenant_id=tenant, actor=actor)["retracted"]
    if targets:
        logger.warning(
            "kb faq lifecycle sweep reconciled %d document(s) and retracted %d FAQ — "
            "a kb_document.status writer left the invariant broken (R-1)",
            len(targets), len(retracted))
    return {"documents": len(targets), "retracted": retracted}


def startup_check(conn: Any, *, repair: bool = True,
                  limit: int = 200) -> dict[str, Any]:
    """Boot-time drift check: count → optionally repair → publish the gauge.

    Returns ``{"before": n, "documents": n, "retracted": [...], "after": n}``.
    Commits only when it actually repaired something.

    Never raises, and never blocks boot (R-1): the caller is the API bootstrap, and
    an unreachable/locked ``kb_faq`` must not stop the service from starting — the
    invariant is enforced per-write anyway, this pass is the backstop. A failure is
    logged with its exception class and the gauge is simply left unset, which is
    itself visible (no samples ⇒ nobody measured).
    """
    out: dict[str, Any] = {"before": 0, "documents": 0, "retracted": [], "after": 0}
    try:
        out["before"] = sum(count_published_unservable(conn).values())
        if out["before"] and repair:
            swept = sweep_unservable(conn, limit=limit)
            out.update(swept)
            conn.commit()
        out["after"] = refresh_unservable_gauge(conn)
    except Exception as exc:  # noqa: BLE001 — a drift check must never block boot
        logger.warning("kb faq unservable startup check skipped (%s): %s",
                       type(exc).__name__, exc)
        return out
    if out["before"]:
        logger.warning(
            "kb faq lifecycle drift at boot: %d published FAQ had a non-live source "
            "document (repaired %d document(s), retracted %d FAQ, %d still drifted)",
            out["before"], out["documents"], len(out["retracted"]), out["after"])
    else:
        logger.info("kb faq lifecycle invariant holds at boot (0 unservable published FAQ)")
    return out


__all__ = [
    "FAQ_PUBLISHED_UNSERVABLE", "NOT_LIVE_SQL", "count_published_unservable",
    "refresh_unservable_gauge", "startup_check", "sweep_unservable",
]
