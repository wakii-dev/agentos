"""``single_card`` — one open card per ``(tenant, target, item_key)`` (#2259, spec
ams-w1-02-single-card D-1 / D-2; harness component: Orchestration).

``handoff.start_handoff`` calls this ONLY for a step that declared ``single_card: true``
(``handoff_compile``); every other step keeps the #1835 / #2190 reuse rules untouched.
The hand it finds is ``handoff.latest_hand`` (newest non-retryable hand of the item):

====================================  =====================================================
the found hand                        result
====================================  =====================================================
none                                  mint a new hand
this step's own hand (activity retry) that run, as before, plus the runs an earlier attempt
                                      superseded (``run.handoff.superseded`` audit) so their
                                      durable workflows are cancelled again (idempotent)
finished, not ``succeeded``          mint a new hand (failed / degraded / cancelled)
finished, ``succeeded`` (rejected     reuse it when BOTH ``business_keys`` are the same AND
or not)                               ``handoff_version.reuse_reason`` gives a reason (the
                                      ticket has no update after the chain ended; no
                                      ``item_version`` ⇒ ``no_version``): ``reuse_reason``
                                      ``single_card_done:<version reason>``. Otherwise
                                      (data differ / the ticket was updated since) mint a
                                      new hand — a re-run of the same source on an unchanged
                                      ticket never cuts a second card
running, no pending card (not yet at  reuse it — never cut a run off while it writes
the card, or writing after it)        (``reuse_reason`` ``single_card_running``)
pending card, ``business_keys`` same  keep the card, push it to the top of the inbox
                                      (``approvals.surfaced_at``, audit ``run.handoff.bumped``)
pending card, ``business_keys`` differ cancel the card, cancel the run, mint a new hand
                                      (audit ``run.handoff.superseded``) — EXCEPT a hand that
                                      says less (below)
pending card, new hand says less,     reuse the card, write nothing (``reuse_reason``
its chain root is a person            ``single_card_person_chain``)
====================================  =====================================================

Cancelling is one atomic ``UPDATE approvals … WHERE status='pending'``: it is the claim of
the card. Zero rows (for the cancel, or for the push of an unchanged card) = a person decided
it first ⇒ the run goes on with that decision: still running ⇒ reused (``RUNNING``, never cut
off while it writes); already ended ⇒ the finished-hand rule above. The run is left alone
(R-3). The run is then ended by ``Store.set_run_status('cancelled')`` and
its durable workflow by ``_run_lifecycle_service.cancel_durable_workflow`` — the two calls
``routes_runs.cancel_run`` makes (no second way to cancel a run). The workflow cancel is
async: :func:`decide` hands the run ids back (``Verdict.superseded_run_ids``) and the async
activity wrapper calls :func:`cancel_durable`.

**A hand that says less** (#2571, :func:`says_less`): every ``business_keys`` name that differs
is blank on the new hand (``None``, a blank string, an empty list/dict; ``False`` and ``0`` are
values) and not blank on the card; a name blank on both sides is no difference; no differing
name at all is vacuously "says less"; empty ``business_keys`` switches the rule off. It never
cancels a card whose chain root run (``run_lineage.root_run``, same tenant) was started by a
person (``run_owner.is_person_initiator``): a person cannot choose a blank, so the card holds
the person's choice. The data test runs first and needs no DB; the root is read only after it.
An unreadable root (unknown, other or empty tenant, cycle, depth, empty initiator) never
yields: the card is superseded as before and the audit reason is ``root_unknown``. Accepted
cost: "removed in the source" is indistinguishable from "never set", so a value removed while
a person's card is pending leaves the card standing (the approver sees it as cut and may reject
it; bounded by the card's TTL); the same holds when the card's value came from the plan, not
the person. An automatic chain's card is replaced as always.

``business_keys`` are compared after :func:`normalise` (strings trimmed, lists sorted) on the
hand's business inputs (the caller strips the platform keys, as ``_business_inputs`` does).
"""
from __future__ import annotations

import json
import logging
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger("agentos.runtime.activities.handoff_single_card")

#: ``decided_by`` of a card closed because a newer hand replaced it (cf. ``RUN_ENDED_DECIDER``).
SUPERSEDED_DECIDER = "system:superseded"
#: ``runs.error`` of the run whose card was replaced.
SUPERSEDED_RUN_ERROR = "Superseded by a newer handoff card"
#: ``reuse_reason`` values (the ``run.handoff.reused`` / ``.bumped`` audit).
RUNNING, BUMPED, OWN_RETRY = "single_card_running", "single_card_bumped", "own_retry"
#: a hand that says less yielded to a card whose chain a person started (#2571).
PERSON_CHAIN = "single_card_person_chain"
#: ``run.handoff.superseded`` ``reason``: the usual one, and "the chain root could not be read".
SUPERSEDE_REASON, ROOT_UNKNOWN = "business_keys_changed", "root_unknown"
#: prefix of the reason of a reused FINISHED hand: ``single_card_done:<handoff_version reason>``.
DONE = "single_card_done"
BUMPED_EVENT = "run.handoff.bumped"
SUPERSEDED_EVENT = "run.handoff.superseded"


@dataclass(frozen=True)
class Verdict:
    """``existing`` — the hand to reuse (``latest_hand`` row + ``reuse_reason``, optionally
    ``audit_event``), ``None`` ⇒ mint a new one; ``superseded_run_ids`` — runs whose card was
    cancelled here, whose durable workflow the caller still has to cancel."""

    existing: dict[str, Any] | None
    superseded_run_ids: tuple[str, ...] = ()


def options(payload: dict[str, Any], item_key: str) -> tuple[bool, list[str]]:
    """``(single_card, business_keys)`` of a handoff payload, fail-loud on a bad shape.
    ``business_keys`` follows the ONE rule of ``handoff_compile.business_keys_problem``
    (declared ⇒ at least one non-blank name; the schema says ``minItems: 1``)."""
    from ..triggers.targets import SpawnRefused
    from .handoff_compile import business_keys_problem

    flag, keys = payload.get("single_card"), payload.get("business_keys")
    if flag is None and keys is None:
        return False, []
    if flag is not None and not isinstance(flag, bool):
        raise SpawnRefused("single_card của bước chuyển giao phải là true/false",
                           code="HandoffInputInvalid")
    if keys is not None and business_keys_problem(keys):
        raise SpawnRefused("business_keys của bước chuyển giao phải là danh sách tên input, "
                           "ít nhất một tên", code="HandoffInputInvalid")
    if not flag:
        if keys is not None:
            raise SpawnRefused("business_keys chỉ có nghĩa khi single_card là true",
                               code="HandoffInputInvalid")
        return False, []
    if not item_key:
        raise SpawnRefused("single_card cần item_key (khoá của phiếu)",
                           code="HandoffInputInvalid")
    return True, sorted({k.strip() for k in keys or []})


def lock(store: Any, *, single_card: bool, tenant_id: str, target_id: str,
         item_key: str) -> AbstractContextManager:
    """Serialise the decide-and-mint of one item: two parents handing the same item at the
    same moment would both see "no hand" and mint two cards. Keyed like the hand itself —
    ``tenant:target:item_key`` with the RESOLVED target (``handoff.tenant_instance``), so two
    tenants never wait on each other and two spellings of one target share one lock. Same
    advisory lock as ``Store.invocation_singleflight`` (xact-scoped, degrades to unlocked on a
    DB hiccup). A step without ``single_card`` takes none."""
    if not single_card or not item_key:
        return nullcontext()
    return store.invocation_singleflight(
        f"handoff_single_card:{tenant_id}:{target_id}:{item_key}")


def normalise(value: Any) -> Any:
    """Strings trimmed, lists sorted (so order is not a difference), dicts by value."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        return sorted((normalise(v) for v in value),
                      key=lambda v: json.dumps(v, sort_keys=True, default=str,
                                               ensure_ascii=False))
    if isinstance(value, dict):
        return {str(k): normalise(v) for k, v in value.items()}
    return value


def same_business(old: dict[str, Any], new: dict[str, Any], business_keys: list[str]) -> bool:
    """Whether two hands say the same thing: the ``business_keys`` inputs (every business
    input when none are named) agree after :func:`normalise`. A key absent on one side
    equals ``None``, not ``""`` — a blank is a value."""
    names = business_keys or sorted(set(old) | set(new))
    return all(normalise(old.get(k)) == normalise(new.get(k)) for k in names)


def _blank(value: Any) -> bool:
    """Nothing said: ``None``, a blank string, an empty list/dict (after :func:`normalise`).
    ``False`` and ``0`` are values."""
    return value is None or value == "" or value == [] or value == {}


def says_less(old: dict[str, Any], new: dict[str, Any], business_keys: list[str]) -> bool:
    """Whether ``new`` adds nothing to ``old``: every ``business_keys`` name that differs after
    :func:`normalise` is blank on ``new`` and set on ``old``. A name blank on both sides is not
    a difference; no difference at all is vacuously true. Empty ``business_keys`` ⇒ ``False``
    (certain evidence only). Not a second sameness: :func:`same_business` stays the one.

    A card value of ``False`` / ``0`` against ``None`` / absent on the new hand counts as
    "says less" on purpose: ``False`` / ``0`` are values (not blank) on the card, while the new
    hand states nothing for that name, so it adds nothing and must not cancel the card."""
    if not business_keys:
        return False
    for name in business_keys:
        was, now = normalise(old.get(name)), normalise(new.get(name))
        if (_blank(was) and _blank(now)) or was == now:
            continue
        if not _blank(now) or _blank(was):
            return False
    return True


def _claim(store: Any, sql: str, params: tuple) -> list[dict[str, Any]]:
    with store._conn() as conn:  # noqa: SLF001 - the Store's own atomic write seam
        return [dict(r) for r in store._fetchall(conn, sql, params) or []]


def bump(store: Any, run_id: str) -> int:
    """Push the run's pending card(s) to the top of the inbox; returns rows touched
    (0 ⇒ nothing was pending any more — a person decided first)."""
    return len(_claim(store, "UPDATE approvals SET surfaced_at=%s WHERE run_id=%s "
                             "AND status='pending' RETURNING approval_id",
                      (store._now(), run_id)))


def supersede(store: Any, run_id: str, *, tenant_id: str) -> list[dict[str, Any]]:
    """Cancel the run's pending card(s) atomically and end the run. ``[]`` ⇒ nothing was
    pending (decided first): the run is left alone."""
    closed = _claim(store, "UPDATE approvals SET status='cancelled', decided_by=%s, "
                           "decided_at=%s WHERE run_id=%s AND status='pending' "
                           "RETURNING approval_id, step_id",
                    (SUPERSEDED_DECIDER, store._now(), run_id))
    for row in closed:  # the inbox drops the card on this event, as for ``run_ended``
        store.audit(run_id=run_id, event_type="approval.cancelled", tenant_id=tenant_id,
                    payload={"approval_id": row["approval_id"], "step_id": row["step_id"],
                             "reason": "superseded"})
    if closed:
        store.set_run_status(run_id, "cancelled", error=SUPERSEDED_RUN_ERROR)
    return closed


def superseded_by(store: Any, *, parent_run_id: str, step_id: str,
                  item_key: str) -> tuple[str, ...]:
    """Run ids an earlier attempt of THIS step (``parent_run_id``, ``step_id``, ``item_key``)
    superseded — read back from its ``run.handoff.superseded`` audit. An activity retry that
    finds its own hand (``OWN_RETRY``) hands them to :func:`cancel_durable` again: the first
    attempt may have died between the DB cancel and the workflow cancel. Cancelling an ended
    workflow again is harmless (logged), so this is idempotent."""
    with store._conn() as conn:  # noqa: SLF001 - the Store's own read seam
        rows = store._fetchall(
            conn, "SELECT payload_json ->> 'superseded_run_id' AS run_id "
                  "FROM audit_events WHERE run_id = %s AND event_type = %s "
                  "AND payload_json ->> 'step_id' = %s "
                  "AND payload_json ->> 'item_key' = %s ORDER BY id",
            (parent_run_id, SUPERSEDED_EVENT, step_id, item_key)) or []
    out: list[str] = []
    for row in rows:
        run_id = str(dict(row).get("run_id") or "")
        if run_id and run_id not in out:
            out.append(run_id)
    return tuple(out)


def _finished(store: Any, found: dict[str, Any], *, same: bool, item_version: str) -> Verdict:
    """A finished hand: reused only when it ``succeeded``, says the same thing and
    ``handoff_version.reuse_reason`` gives a reason; otherwise a new hand."""
    from .handoff_version import reuse_reason

    if found["status"] != "succeeded" or not same:
        return Verdict(None)
    reason = reuse_reason(store, found, item_version)
    if reason is None:                  # the ticket was updated after the chain ended
        return Verdict(None)
    return Verdict({**found, "reuse_reason": f"{DONE}:{reason}"})


def _decided_first(store: Any, found: dict[str, Any], *, same: bool,
                   item_version: str) -> Verdict:
    """The card was decided between our read and our write (the claim matched 0 rows): its
    run goes on with that decision. Still running (e.g. writing to Jira after the card) ⇒
    reuse it (:data:`RUNNING`), never cut it off; ended ⇒ the finished-hand rule."""
    from ..store import _RUN_TERMINAL_STATUSES

    status = str((store.get_run(str(found["run_id"])) or {}).get("status") or found["status"])
    now = {**found, "status": status}
    if status not in _RUN_TERMINAL_STATUSES:
        return Verdict({**now, "reuse_reason": RUNNING})
    return _finished(store, now, same=same, item_version=item_version)


def _root_of(store: Any, run_id: str, tenant_id: str) -> dict[str, Any] | None:
    """The chain root run of the found hand (``run_lineage.root_run``), ``None`` = unknown."""
    from ..run_lineage import root_run

    with store._conn() as conn:  # noqa: SLF001 - the Store's own read seam
        return root_run(store, conn, run_id, tenant_id)


def decide(store: Any, *, found: dict[str, Any] | None, old_inputs: dict[str, Any],
           new_inputs: dict[str, Any], business_keys: list[str], own_key: str,
           tenant_id: str, target_id: str, item_key: str, parent_run_id: str,
           step_id: str, actor: str, item_version: str = "") -> Verdict:
    """The decision table of the module doc; performs its side effects (bump / supersede).
    ``item_version`` only matters for a finished ``succeeded`` hand (``reuse_reason``)."""
    from ..run_owner import is_person_initiator
    from ..store import _RUN_TERMINAL_STATUSES

    if found is None:
        return Verdict(None)
    if found["spawn_key"] == own_key:   # the system retrying THIS step: its own run
        return Verdict({**found, "reuse_reason": OWN_RETRY},
                       superseded_by(store, parent_run_id=parent_run_id, step_id=step_id,
                                     item_key=item_key))
    run_id = str(found["run_id"])
    same = same_business(old_inputs, new_inputs, business_keys)
    if found["status"] in _RUN_TERMINAL_STATUSES:
        return _finished(store, found, same=same, item_version=item_version)
    if not store.list_approvals(status="pending", run_id=run_id):
        return Verdict({**found, "reuse_reason": RUNNING})
    if same:
        if bump(store, run_id) == 0:    # decided between the read and the push
            return _decided_first(store, found, same=same, item_version=item_version)
        return Verdict({**found, "reuse_reason": BUMPED, "audit_event": BUMPED_EVENT})
    reason = SUPERSEDE_REASON
    if says_less(old_inputs, new_inputs, business_keys):    # data gate first: no DB read
        root = _root_of(store, run_id, tenant_id)
        # "Person" is ``run_owner.is_person_initiator``: a BLOCKLIST (``NON_PERSON_INITIATORS``).
        # An automatic initiator not on it (e.g. a rerun that keeps the spawn origin as its
        # initiator, a service principal) is read as a person, so its pending card is kept
        # against blank hands; bounded by the card TTL, nothing is written on a yield.
        if root is not None and is_person_initiator(root):
            return Verdict({**found, "reuse_reason": PERSON_CHAIN, "audit_extra": {
                "root_run_id": root.get("run_id"), "root_initiator_kind": "person"}})
        if root is None or not str(root.get("initiator") or "").strip():
            reason = ROOT_UNKNOWN
    closed = supersede(store, run_id, tenant_id=tenant_id)
    if not closed:                      # decided first: the run goes on (R-3)
        return _decided_first(store, found, same=same, item_version=item_version)
    store.audit(event_type=SUPERSEDED_EVENT, run_id=parent_run_id, actor=actor,
                tenant_id=tenant_id,
                payload={"step_id": step_id, "target_workflow": target_id,
                         "item_key": item_key, "superseded_run_id": run_id,
                         "approval_ids": [r["approval_id"] for r in closed],
                         "reason": reason})
    return Verdict(None, (run_id,))


async def cancel_durable(run_ids: list[str]) -> None:
    """Cancel the durable workflow of each run :func:`supersede` ended — the second half of
    ``routes_runs.cancel_run``. The DB side already says ``cancelled`` and is not rolled back
    (same as ``cancel_durable_workflow``); a failure is logged loud and the new card still
    goes out."""
    from services.api import _run_lifecycle_service as lifecycle_service

    from ..triggers import arming

    try:
        client = await arming.client_factory()
    except Exception:  # noqa: BLE001 - the new hand must still be returned
        logger.exception("superseded runs %s: Temporal connect failed — their workflows "
                         "were NOT cancelled", run_ids)
        return
    if client is None:
        logger.warning("superseded runs %s: no Temporal client (dev, in-process) — nothing "
                       "durable to cancel", run_ids)
        return
    for run_id in run_ids:
        try:
            await lifecycle_service.cancel_durable_workflow(client, run_id)
        except Exception:  # noqa: BLE001 - see docstring
            logger.exception("superseded run %s: durable workflow cancel failed", run_id)


__all__ = ["BUMPED", "BUMPED_EVENT", "DONE", "OWN_RETRY", "PERSON_CHAIN", "RUNNING",
           "SUPERSEDED_DECIDER", "SUPERSEDED_EVENT", "SUPERSEDED_RUN_ERROR", "Verdict", "bump",
           "cancel_durable", "decide", "lock", "normalise", "options", "same_business",
           "says_less", "supersede", "superseded_by"]
