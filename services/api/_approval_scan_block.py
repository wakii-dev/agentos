"""The scan block of a rejected approval, as the approvals screen needs it (spec
``approvals-rejected-block-failed-runs`` R-2, D-1, D-4).

Harness component: **Governance** (the read side of "this ticket is no longer scanned" and the
one door that lifts it). The block itself lives in ``ticket_scan_blocks`` and is written/lifted by
``runtime.triggers.ticket_scan_block``; this module only

* :func:`with_scan_blocks` — adds ``scan_block`` to each REJECTED approval row of a list: the
  ticket the approval's run belongs to (``run_lineage.ticket_root``, the same walk that wrote the
  block) → the newest block row of that ticket. Rows of other statuses, or whose run no ticket
  started, or whose ticket was never blocked, are returned untouched (the key is absent). ONE
  query for the blocks and ONE for the domains of the whole list; ``can_release`` is the rule of
  ``_approval_scope.can_release`` (OQ-6), computed only for an ACTIVE block;
* :func:`release_block` — the "Cho quét lại" write for one approval, after the route's gates.

No error handling on purpose: an unreadable block table fails the request, it never reads as
"not blocked".
"""
from __future__ import annotations

from typing import Any, Iterable, Sequence

from ..runtime.triggers.ticket_scan_block import ReleaseResult, release
from ._approval_scope import can_release, domains_of_runs, lead_domains

_LATEST_SQL = (
    "SELECT DISTINCT ON (tenant_id, item_key) tenant_id, item_key, status, blocked_at, "
    "released_by, released_at FROM ticket_scan_blocks "
    "WHERE tenant_id = ANY(%s) AND item_key = ANY(%s) ORDER BY tenant_id, item_key, id DESC")


def _latest_blocks(store: Any, conn: Any,
                   pairs: Iterable[tuple[str, str]]) -> dict[tuple[str, str], dict[str, Any]]:
    """The newest block row of each ``(tenant, ticket)`` pair."""
    wanted = set(pairs)
    if not wanted:
        return {}
    rows = store._fetchall(conn, _LATEST_SQL, (sorted({t for t, _ in wanted}),
                                               sorted({k for _, k in wanted})))
    return {(r["tenant_id"], r["item_key"]): dict(r) for r in rows or []
            if (r["tenant_id"], r["item_key"]) in wanted}


def _shape(block: dict[str, Any], *, can: bool) -> dict[str, Any]:
    out = {"status": block["status"], "item_key": block["item_key"],
           "blocked_at": block["blocked_at"], "can_release": can}
    if block["status"] == "released":
        out.update(released_by=block["released_by"], released_at=block["released_at"])
    return out


def with_scan_blocks(store: Any, p: Any, rows: Sequence[dict]) -> list[dict]:
    """``rows`` with ``scan_block`` on each rejected approval whose ticket was ever blocked."""
    from ..runtime.run_lineage import ticket_root

    rows = list(rows)
    run_ids = sorted({str(r["run_id"]) for r in rows
                      if r.get("status") == "rejected" and r.get("run_id")})
    if not run_ids:
        return rows
    with store._conn() as conn:
        roots = {run_id: ticket_root(store, conn, run_id) for run_id in run_ids}
        blocks = _latest_blocks(store, conn, ((root.tenant_id, root.item_key)
                                              for root in roots.values() if root))
    if not blocks:
        return rows
    active = [run_id for run_id in run_ids if roots[run_id]
              and blocks.get((roots[run_id].tenant_id, roots[run_id].item_key), {})
              .get("status") == "active"]
    domains = domains_of_runs(store, active)
    leads = lead_domains(p) if active else frozenset()
    out: list[dict] = []
    for row in rows:
        root = roots.get(str(row.get("run_id"))) if row.get("status") == "rejected" else None
        block = blocks.get((root.tenant_id, root.item_key)) if root else None
        if block is None:
            out.append(row)
            continue
        can = block["status"] == "active" and can_release(
            p, row, domains.get(str(row["run_id"]), ""), leads=leads)
        out.append({**row, "scan_block": _shape(block, can=can)})
    return out


def block_of_approval(store: Any, approval: dict) -> tuple[str, str] | None:
    """``(tenant_id, item_key)`` of the ticket behind ``approval``'s run that has a block row
    (active or released), else ``None`` — a run no ticket started, or a ticket never blocked."""
    from ..runtime.run_lineage import ticket_root

    if not approval.get("run_id"):
        return None
    with store._conn() as conn:
        root = ticket_root(store, conn, str(approval["run_id"]))
        if root is None:
            return None
        found = _latest_blocks(store, conn, [(root.tenant_id, root.item_key)])
    return (root.tenant_id, root.item_key) if found else None


def release_block(store: Any, ticket: tuple[str, str], *, released_by: str,
                  note: str | None) -> ReleaseResult:
    """Open the active block of ``ticket`` = ``(tenant_id, item_key)`` (a no-op when none)."""
    return release(store, tenant_id=ticket[0], item_key=ticket[1], released_by=released_by,
                   note=note)


__all__ = ["block_of_approval", "release_block", "with_scan_blocks"]
