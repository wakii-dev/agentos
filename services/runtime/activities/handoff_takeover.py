"""A person takes over the pending card of an automatic chain (harness component:
Orchestration; trace TADS-68504 / TADS-68531, 2026-12-09).

``handoff.live_handoff`` reuses the hand of an item whose chain is still open. When the
ticket poll (no person behind it) handed the item first, its chain may stop at a card a
person must decide: the poll ran before the ticket had a Monitor, so W1-02 put the
conclusion on the card no policy auto-approves. A person then runs the ticket from the chat,
approves the Monitor card, and W1-01 continues — but the use case hand is reused, so the
person's approval never reaches the old card, the chat cannot follow the reused hand, and the
ticket gets no comment until someone finds that card.

Rule: a hand reused for a chain whose ROOT is a person (``run_owner.is_person_initiator``)
does not keep a pending card of a chain whose root is automatic. Those cards are cancelled
(the same atomic claim as ``handoff_single_card.supersede``) and a new hand is minted under
the person's chain, so the new card follows the person's policy (inherit / auto). Never:

* a card of a chain a PERSON started (one person's card is never cancelled by another run);
* an unreadable root on either side (``run_lineage.root_run`` ⇒ ``None`` is "unknown");
* a card decided first (the claim matched 0 rows ⇒ the old hand is reused as before).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.activities.handoff_takeover")

#: ``run.handoff.superseded`` ``reason`` and the ``reuse_reason`` of the new hand.
TAKEOVER = "person_takes_over_auto_card"

_PENDING_SQL = (
    "WITH RECURSIVE chain(run_id, depth) AS ("
    " SELECT run_id, 0 FROM runs WHERE run_id = %s AND tenant_id = %s"
    " UNION ALL"
    " SELECT r.run_id, c.depth + 1 FROM runs r JOIN chain c ON r.parent_run_id = c.run_id"
    " WHERE c.depth < %s AND r.tenant_id = %s)"
    " SELECT DISTINCT a.run_id FROM approvals a JOIN chain c ON c.run_id = a.run_id"
    " WHERE a.status = 'pending' ORDER BY a.run_id")


def pending_card_runs(store: Any, run_id: str, tenant_id: str) -> list[str]:
    """Runs of ``run_id``'s chain (itself and the runs it handed on) with a pending card."""
    from .handoff import MAX_CHAIN_DEPTH

    with store._conn() as conn:  # noqa: SLF001 - the Store's own read seam
        rows = store._fetchall(conn, _PENDING_SQL,
                               (run_id, tenant_id, MAX_CHAIN_DEPTH, tenant_id)) or []
    return [str(dict(r)["run_id"]) for r in rows]


def _roots(store: Any, new_parent: str, old_run: str,
           tenant_id: str) -> tuple[dict | None, dict | None]:
    from ..run_lineage import root_run

    with store._conn() as conn:  # noqa: SLF001 - the Store's own read seam
        return (root_run(store, conn, new_parent, tenant_id),
                root_run(store, conn, old_run, tenant_id))


def takeover(store: Any, *, found: dict[str, Any], tenant_id: str, parent_run_id: str,
             step_id: str, target_id: str, item_key: str, actor: str) -> tuple[str, ...]:
    """Cancel the automatic chain's pending cards for a person's hand; returns the runs
    ended here (their durable workflows still have to be cancelled), ``()`` ⇒ reuse as
    before."""
    from ..run_owner import is_person_initiator
    from .handoff_single_card import SUPERSEDED_EVENT, supersede

    old_run = str(found.get("run_id") or "")
    if not old_run or not item_key:
        return ()
    cards = pending_card_runs(store, old_run, tenant_id)
    if not cards:
        return ()
    new_root, old_root = _roots(store, parent_run_id, old_run, tenant_id)
    if new_root is None or old_root is None:
        return ()
    if not is_person_initiator(new_root) or is_person_initiator(old_root):
        return ()
    ended: list[str] = []
    approval_ids: list[str] = []
    for run_id in cards:
        closed = supersede(store, run_id, tenant_id=tenant_id)
        if closed:
            ended.append(run_id)
            approval_ids += [str(r["approval_id"]) for r in closed]
    if not ended:                       # every card was decided first: reuse as before
        return ()
    logger.info("handoff %s→%s item %s: person chain %s takes over the cards of %s",
                parent_run_id, target_id, item_key, new_root.get("run_id"), ended)
    store.audit(event_type=SUPERSEDED_EVENT, run_id=parent_run_id, actor=actor,
                tenant_id=tenant_id,
                payload={"step_id": step_id, "target_workflow": target_id,
                         "item_key": item_key, "superseded_run_id": old_run,
                         "card_run_ids": ended, "approval_ids": approval_ids,
                         "reason": TAKEOVER, "root_run_id": new_root.get("run_id"),
                         "superseded_root_run_id": old_root.get("run_id")})
    return tuple(ended)


__all__ = ["TAKEOVER", "pending_card_runs", "takeover"]
