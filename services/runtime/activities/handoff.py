"""``start_handoff_run`` — mint the run a ``handoff`` step hands work to (T-6, AMS-61).

Same mould as ``workflow.create_scheduled_run`` (DB I/O in an activity; the workflow
body then starts ``RunWorkflow`` as a detached child, ``triggers.workflows``). In
order, every refusal non-retryable (``targets.SpawnRefused`` → ``ApplicationError``) but
``HandoffInputReadFailed`` (#2167: an item-keyed hand whose opted-in input read hit a
TRANSIENT fault is retried, never compared incomplete; exhausted ⇒ the step fails with
that reason; a permanent refusal such as account access leaves the field blank):

1. the parent run must exist; its tenant is the child's tenant (inherited, never
   widened) and its acting person is the child's (``_on_behalf_of`` / initiator —
   "người đứng tên = người đứng tên run cha");
2. **idempotent** — ``spawn_key("handoff", parent_run, step, item_key)``: a retried
   activity or a replayed step returns the SAME run; across parents :func:`live_handoff`
   reuses a live / succeeded hand of the item unless the step's ``item_version`` is after
   that hand's whole chain ended (#2190, :mod:`.handoff_version`) — unless the step declares
   ``single_card`` (#2259, :mod:`.handoff_single_card`): then ONE card stays open per item
   (kept and pushed up when the proposal is unchanged, cancelled and re-made when it changed);
   a fingerprinted item (#2375) is re-handed at most ``rerun_limit_per_day`` times a day
   (:mod:`.handoff_rerun_limit`, refusal code ``rerun_limit``);
3. **loop / depth** — the target may not already be in the parent chain
   (``runs.parent_run_id``), and the chain is at most :data:`MAX_DEPTH` handoffs deep — both
   counted inside the current segment (back to the nearest ``allow_reentry`` boundary, #2373);
   the whole chain is at most :data:`MAX_CHAIN_DEPTH`;
4. **target permission** — tenant, ``published``, ``may_run_as_subject`` for the
   acting person, credential readiness (``assert_bindings_ready``);
5. **input contract** — ``inputs`` against the target's ``definition.inputs``, fail-loud.

Before 3: a step that declares ``allowed_targets`` (required when its target is a run-time
binding, ``handoff_compile``) hands only to a listed workflow — the resolved id, or its
tenant instance (``pack_v2.instance_id``: an HO-shared pack's allowlist is re-pointed at
``<id>.<tenant>`` while a lookup table yields the canonical id). Anything else →
``HandoffTargetNotAllowed``; a binding without a list → ``HandoffInputInvalid``. An allowed
id of ANOTHER worker's HO-shared pack (cross-worker handoff) then resolves to the caller
tenant's instance (:func:`tenant_instance`) before the loop/permission/readiness checks.

Registered explicitly in ``worker.py`` (a plain ``@activity.defn``, like
``create_scheduled_run``), not through the ``register()`` ctx bridge.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from temporalio import activity

from ..triggers.targets import tenant_instance  # noqa: F401  (module-level name: tests patch it)

logger = logging.getLogger("agentos.runtime.activities.handoff")

#: Spec §Chuyển giao: "Độ sâu tối đa 3" — counted inside ONE segment (see below).
MAX_DEPTH = 3
#: #2373: a step declaring ``allow_reentry: true`` is a CONTINUATION BOUNDARY: the child it mints
#: is stamped ``_handoff.reentry`` and roots a new segment. The loop and depth checks walk back
#: only to the nearest boundary, so the use-case chain of the continuation may use W1-02 again.
#: At most this many boundaries in a whole chain (a second one is a HandoffLoop).
MAX_REENTRY = 1
#: Hand-offs in a whole chain: ONE source for ``ai/chat_run_chain`` (its walk depth).
MAX_CHAIN_DEPTH = (MAX_REENTRY + 1) * MAX_DEPTH
REENTRY_KEY = "reentry"
#: #3044: a run minted for an EXTERNAL EVENT (a mail reply found by the scan, hours later) is
#: a fresh root: depth and re-entry count start again below it. Only platform code sets it
#: (``start_handoff(event_root=True)``; never read from a step payload); parentage is kept.
EVENT_ROOT_KEY = "event_root"
ORIGIN = "handoff"
INITIATOR = "handoff"


def _inputs_of(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw) if isinstance(raw, str) and raw else {}
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _run_row(store: Any, run_id: str) -> dict[str, Any] | None:
    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT run_id, workflow_id, COALESCE(tenant_id, '') AS tenant_id, "
                  "parent_run_id, initiator, inputs_json, workspace, started_at, status FROM runs "
                  "WHERE run_id = %s", (run_id,))
    return dict(row) if row else None


def _hold_system_fault(store: Any, run_id: str, tenant_id: str,
                       payload: dict[str, Any] | None = None) -> None:
    """Nothing is handed on after a system fault of the PARENT run (``SystemFaultHeld``,
    non-retryable): a hand-off is the door a failed lookup would otherwise turn into a comment
    (spec approvals-rejected-block-failed-runs D-2). Both engines pass here. A held hand-off is
    recorded (target + redacted business inputs, ``run_held_writes``) for the "Chạy lỗi" detail."""
    from ..run_faults import HELD_CODE, assert_no_system_fault
    from ..run_held_writes import held_handoff
    from ..triggers.targets import SpawnRefused

    step = payload or {}
    with store._conn() as conn:
        assert_no_system_fault(store, conn, run_id, tenant_id=tenant_id, door="handoff",
                               refuse=lambda message: SpawnRefused(message, code=HELD_CODE),
                               held=lambda: held_handoff(
                                   step_id=step.get("step_id"),
                                   target_workflow=step.get("target_workflow"),
                                   inputs=step.get("inputs"), tenant_id=tenant_id))


def _utc_text(moment: Any) -> str | None:
    """A run's start as UTC ISO text, the shape log sources write (``…T02:15:04.120000Z``), so a
    target can compare it with a log line's time. Unknown ⇒ ``None``, never a made-up time."""
    if not isinstance(moment, datetime):
        return None
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _stamped(row: dict[str, Any], key: str) -> bool:
    stamp = _inputs_of(row.get("inputs_json")).get("_handoff")
    return isinstance(stamp, dict) and stamp.get(key) is True


def _is_boundary(row: dict[str, Any]) -> bool:
    """A segment start: an ``allow_reentry`` boundary or an event root (#3044)."""
    return _stamped(row, REENTRY_KEY) or _stamped(row, EVENT_ROOT_KEY)


def ancestor_workflows(store: Any, parent: dict[str, Any]) -> list[str]:
    """Workflow ids from ``parent`` up its ``parent_run_id`` chain (parent first), back to the
    nearest continuation boundary (inclusive): the CURRENT segment."""
    chain: list[str] = [parent["workflow_id"]]
    seen = {parent["run_id"]}
    row: dict[str, Any] | None = parent
    while row is not None and not _is_boundary(row):
        cursor = row.get("parent_run_id")
        if not cursor or cursor in seen or len(chain) > MAX_DEPTH + 1:
            break
        seen.add(cursor)
        row = _run_row(store, cursor)
        if row is not None:
            chain.append(row["workflow_id"])
    return chain


def boundaries_in_chain(store: Any, parent: dict[str, Any]) -> int:
    """Continuation boundaries from ``parent`` up the chain, back to the nearest event root
    (#3044: an external event starts a fresh chain; its own re-entry budget)."""
    count, seen = 0, set()
    row: dict[str, Any] | None = parent
    while row is not None and row["run_id"] not in seen and len(seen) <= MAX_CHAIN_DEPTH + 1:
        seen.add(row["run_id"])
        if _stamped(row, EVENT_ROOT_KEY):
            break
        count += _stamped(row, REENTRY_KEY)
        cursor = row.get("parent_run_id")
        row = _run_row(store, cursor) if cursor else None
    return count


def acting_subject(parent: dict[str, Any]) -> str:
    """The person the parent run acts for (explicit stamp, else its initiator)."""
    from ..run_owner import NON_PERSON_INITIATORS
    from ..session_runner_gate import RUN_ACTOR_INPUT_KEY

    inputs = _inputs_of(parent.get("inputs_json"))
    for value in (inputs.get(RUN_ACTOR_INPUT_KEY), parent.get("initiator")):
        text = str(value or "").strip()
        if text and text not in NON_PERSON_INITIATORS:
            return text
    return ""


def allowed_target(payload: dict[str, Any], target_id: str, tenant_id: str) -> str:
    """The target the step may hand to, against its ``allowed_targets`` (docstring)."""
    from ..triggers.targets import SpawnRefused
    from ..workforce_seed.pack_v2 import instance_id

    allowed = payload.get("allowed_targets")
    if allowed is None:
        if payload.get("target_binding"):
            raise SpawnRefused(f"đích chuyển giao lấy từ {payload['target_binding']} nhưng "
                               "bước không khai allowed_targets", code="HandoffInputInvalid")
        return target_id
    if not isinstance(allowed, list) or not all(isinstance(a, str) for a in allowed):
        raise SpawnRefused("allowed_targets của bước chuyển giao phải là danh sách id",
                           code="HandoffInputInvalid")
    for candidate in (target_id, instance_id(target_id, tenant_id, True)):
        if candidate in allowed:
            return candidate
    raise SpawnRefused(f"quy trình đích {target_id!r} không nằm trong allowed_targets "
                       f"{sorted(allowed)} của bước", code="HandoffTargetNotAllowed")


#: Run statuses after which the same item may be handed again (a retry of a failed hand).
RETRYABLE_STATUSES = ("failed", "cancelled", "degraded", "partially_failed")


def _refuse_cancelled_fallback(parent: dict[str, Any], step_id: str) -> None:
    """#2517: a person cancelled the run (the cancel route writes ``cancelled`` first) ⇒ its
    ``on_no_handback`` fallback hand never runs, whatever path the cancel took in the engine."""
    from ..specs.no_handback import STEP_ID
    from ..triggers.targets import SpawnRefused

    if step_id == STEP_ID and str(parent.get("status") or "") == "cancelled":
        raise SpawnRefused("run đã bị huỷ — không chuyển việc dự phòng",
                           code="HandoffParentCancelled")


def _no_handback(payload: dict[str, Any]) -> dict[str, Any]:
    """#2517: the step's resolved ``on_no_handback`` contract, stamped on the child as a
    platform key (``when`` not true / malformed ⇒ nothing stamped; ``specs.no_handback``)."""
    from ..specs.no_handback import CONTRACT_KEY, stamp

    contract = stamp(payload.get(CONTRACT_KEY))
    return {CONTRACT_KEY: contract} if contract else {}


def _business_inputs(raw: Any) -> dict[str, Any]:
    """A hand's inputs without the platform keys stamped at spawn (``_*`` and
    ``spawn.STAMPED_INPUT_KEYS``: ``chain``, ``worker_id``). The stored run of a hand carries
    ``worker_id`` (``mint_spawned_run``) while the step's inputs never do — without stripping
    it two identical proposals never compare equal (#2190)."""
    from ..triggers.spawn import STAMPED_INPUT_KEYS

    return {k: v for k, v in _inputs_of(raw).items()
            if not str(k).startswith("_") and k not in STAMPED_INPUT_KEYS}


def latest_hand(store: Any, *, tenant_id: str, target_id: str,
                item_key: str, item_version: str = "") -> dict[str, Any] | None:
    """The newest hand of ``item_key`` to ``target_id`` whose run is not retryable. With an
    ``item_version`` a degraded / partially_failed hand counts (#2345, handoff_version)."""
    from .handoff_version import retryable_statuses

    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT s.spawn_key, s.run_id, s.dispatched_at, s.item_version, r.status, "
                  "r.inputs_json, r.outcome "
                  "FROM run_spawns s JOIN runs r ON r.run_id = s.run_id "
                  "WHERE s.tenant_id = %s AND s.origin = %s AND s.workflow_id = %s "
                  "AND s.item_key = %s AND NOT (r.status = ANY(%s)) "
                  "ORDER BY s.claimed_at DESC LIMIT 1",
            (tenant_id, ORIGIN, target_id, item_key,
             list(retryable_statuses(item_version, RETRYABLE_STATUSES))))
    return dict(row) if row else None


def live_handoff(store: Any, *, tenant_id: str, target_id: str, item_key: str,
                 inputs: dict[str, Any] | None = None,
                 item_version: str = "") -> dict[str, Any] | None:
    """A handoff of the same ``item_key`` to the same target that is still running or
    has succeeded — from ANY parent run. A source that re-spawns its intake run per
    item update (ticket poll) must not hand the same item twice (#1835); a hand whose
    run failed / degraded may be made again. No ``item_key`` ⇒ no dedupe.

    A hand whose run ended REJECTED (``runs.outcome = 'rejected'``: the approver said
    "not right") blocks only the SAME proposal: when ``inputs`` (business keys) differ
    from the rejected run's, the item may be handed again — the source changed, so the
    approver gets a new card. Unchanged inputs keep reusing the rejected run, so a poll
    never re-asks the same rejected question.

    ``item_version`` (#2190, :mod:`.handoff_version`): an item updated AFTER the found
    hand's whole chain ended may be handed again; same / older / unknown version ⇒ reuse.
    The returned row carries ``reuse_reason`` for the audit."""
    if not item_key:
        return None
    found = latest_hand(store, tenant_id=tenant_id, target_id=target_id, item_key=item_key,
                        item_version=item_version)
    if found is None:
        return None
    if found.get("outcome") == "rejected":
        if inputs is not None and (_business_inputs(found["inputs_json"])
                                   != _business_inputs(inputs)):
            return None
        return {**found, "reuse_reason": "rejected_same_inputs"}
    from .handoff_version import reuse_reason

    reason = reuse_reason(store, found, item_version)
    if reason is None:
        return None
    if reason == "version_unparsed":
        logger.warning("handoff %s item %s: version %r is not a moment — reusing run %s",
                       target_id, item_key, item_version, found["run_id"])
    return {**found, "reuse_reason": reason}


def start_handoff(store: Any, payload: dict[str, Any], *,
                  event_root: bool = False) -> dict[str, Any]:
    """The activity body (store-injectable). Raises ``targets.SpawnRefused``.
    ``event_root`` (#3044, platform callers only) stamps the child as a fresh root. A
    ``single_card`` step decides and mints under the item's lock
    (:func:`.handoff_single_card.lock`), keyed by the run's tenant and the RESOLVED target
    (after :func:`tenant_instance`), so two raw spellings of one target share one lock."""
    from ..factory_metrics import record_handoff_rerun, record_run
    from ..intent.run_input_derive import prepare_handoff
    from ..devices.origin import carried_origin
    from ..session_runner_gate import RUN_ACTOR_INPUT_KEY
    from ..triggers.spawn import mint_spawned_run, spawn_key
    from ..triggers.targets import (SpawnRefused, assert_target_runnable,
                                    check_declared_inputs, load_target)
    from .handoff_single_card import decide, lock, options

    parent_run_id = str(payload.get("parent_run_id") or "")
    step_id = str(payload.get("step_id") or "")
    raw_target = payload.get("target_workflow")
    if raw_target is not None and not isinstance(raw_target, str):
        raise SpawnRefused(f"quy trình đích phải là một id, nhận {type(raw_target).__name__}",
                           code="HandoffInputInvalid")
    target_id = str(raw_target or "").strip()
    item_key = str(payload.get("item_key") or "")
    raw_version = payload.get("item_version")
    if raw_version is not None and not isinstance(raw_version, str):
        raise SpawnRefused("item_version của bước chuyển giao phải là chuỗi",
                           code="HandoffInputInvalid")
    item_version = str(raw_version or "").strip()
    single_card, business_keys = options(payload, item_key)
    rerun_on_upgrade = payload.get("rerun_on_target_upgrade")
    if rerun_on_upgrade is not None and not isinstance(rerun_on_upgrade, bool):
        raise SpawnRefused("rerun_on_target_upgrade của bước chuyển giao phải là true/false",
                           code="HandoffInputInvalid")
    inputs = payload.get("inputs") or {}
    if not parent_run_id or not step_id or not target_id:
        raise SpawnRefused("bước chuyển giao thiếu run cha, bước hoặc quy trình đích",
                           code="HandoffInputInvalid")
    if not isinstance(inputs, dict):
        raise SpawnRefused("inputs của bước chuyển giao phải là một đối tượng",
                           code="HandoffInputInvalid")
    parent = _run_row(store, parent_run_id)
    if parent is None:
        raise SpawnRefused(f"không có run cha {parent_run_id!r}", code="HandoffParentNotFound")
    _refuse_cancelled_fallback(parent, step_id)
    _hold_system_fault(store, parent_run_id, parent["tenant_id"], payload)
    tenant_id = parent["tenant_id"]
    target_id = tenant_instance(store, allowed_target(payload, target_id, tenant_id),
                                tenant_id)
    chain = ancestor_workflows(store, parent)
    allow_reentry = payload.get("allow_reentry")
    if allow_reentry is not None and not isinstance(allow_reentry, bool):
        raise SpawnRefused("allow_reentry của bước chuyển giao phải là true/false",
                           code="HandoffInputInvalid")
    if allow_reentry:   # a boundary: the child roots a new segment (once per chain)
        if boundaries_in_chain(store, parent) >= MAX_REENTRY:
            raise SpawnRefused(f"chuyển giao quay lại lần thứ hai trong một chuỗi: {chain}",
                               code="HandoffLoop")
    elif target_id in chain:
        raise SpawnRefused(f"chuyển giao lặp: {target_id!r} đã có trong chuỗi {chain}",
                           code="HandoffLoop")
    if len(chain) >= MAX_DEPTH + 1:
        raise SpawnRefused(f"chuyển giao vượt độ sâu tối đa {MAX_DEPTH}: {chain}",
                           code="HandoffDepthExceeded")
    subject = acting_subject(parent)
    target = load_target(store, target_id)
    derived = prepare_handoff(store, target, inputs, tenant_id=tenant_id, subject=subject,
                              retry_read_errors=bool(item_key))
    inputs = derived.inputs
    derive_refs = ({"input_derive_reasons": derived.reasons} if derived.reasons else {})
    assert_target_runnable(store, target, tenant_id=tenant_id, subject_sub=subject,
                           inputs=inputs)
    check_declared_inputs(target.definition, inputs, store=store, tenant_id=target.tenant_id)
    # Platform keys (``_*``, ``chain``) are stamped HERE, never carried from the step: a
    # child trusts ``_run_chain`` / ``_session_worker_map`` as its tenant and sessions
    # (senior review 2026-10-25).
    inputs = {k: v for k, v in inputs.items() if not str(k).startswith("_") and k != "chain"}
    own_key = spawn_key(ORIGIN, parent_run_id, step_id, item_key)
    # #2259: the decide-and-mint of one (tenant, RESOLVED target, item) is serialised.
    with lock(store, single_card=single_card, tenant_id=tenant_id, target_id=target_id,
              item_key=item_key):
        superseded_runs: tuple[str, ...] = ()
        if single_card:   # #2259: ONE open card per (tenant, target, item_key)
            found = latest_hand(store, tenant_id=tenant_id, target_id=target_id,
                                item_key=item_key)
            verdict = decide(
                store, found=found, own_key=own_key, business_keys=business_keys,
                old_inputs=_business_inputs(found["inputs_json"]) if found else {},
                new_inputs=_business_inputs(inputs), tenant_id=tenant_id,
                target_id=target_id, item_key=item_key, parent_run_id=parent_run_id,
                step_id=step_id, actor=subject, item_version=item_version)
            existing, superseded_runs = verdict.existing, verdict.superseded_run_ids
        else:
            existing = live_handoff(store, tenant_id=tenant_id, target_id=target_id,
                                    item_key=item_key, inputs=inputs,
                                    item_version=item_version)
        fresh_reason, taken_over = "", None
        if existing is not None and not single_card and existing["spawn_key"] != own_key:
            from .handoff_takeover import TAKEOVER, takeover   # TADS-68504: person ⇒ new card
            superseded_runs = takeover(store, found=existing, tenant_id=tenant_id,
                                       parent_run_id=parent_run_id, step_id=step_id,
                                       target_id=target_id, item_key=item_key, actor=subject)
            if superseded_runs:
                taken_over = {"run_id": existing["run_id"]}
                existing, fresh_reason = None, TAKEOVER
        if existing is not None and rerun_on_upgrade:   # #2379: opt-in, per step
            from .handoff_version import TARGET_UPGRADED, target_upgraded
            if target_upgraded(store, existing, target_id):
                logger.info("handoff %s→%s item %s: run %s predates the published version",
                            parent_run_id, target_id, item_key, existing["run_id"])
                existing, fresh_reason = None, TARGET_UPGRADED
        # #2375 R-5 (AD-7, AD-9): a fingerprinted item the CONTENT re-hands runs ≤ N times a
        # day — decided after the final reuse verdict; a #2379 upgrade re-run is not gated.
        if existing is None and not single_card and not fresh_reason:
            from .handoff_rerun_limit import check as check_rerun_limit

            check_rerun_limit(store, payload, parent=parent, tenant_id=tenant_id,
                              target_id=target_id, item_key=item_key,
                              item_version=item_version)
        # ``superseded_run_ids``: the async wrapper still has to cancel their durable
        # workflows — also on an activity retry of the step that cancelled them (OWN_RETRY).
        cancelled = {"superseded_run_ids": list(superseded_runs)} if superseded_runs else {}
        if existing is not None:
            logger.info("handoff %s→%s item %s reuses run %s (%s, %s)", parent_run_id,
                        target_id, item_key, existing["run_id"], existing["status"],
                        existing.get("reuse_reason"))
            store.audit(event_type=existing.get("audit_event") or "run.handoff.reused",
                        run_id=parent_run_id, actor=subject,
                        tenant_id=tenant_id,
                        payload={"step_id": step_id, "target_workflow": target_id,
                                 "child_run_id": existing["run_id"], "item_key": item_key,
                                 "child_status": existing["status"],
                                 "item_version": item_version,
                                 "reuse_reason": existing.get("reuse_reason"),
                                 **(existing.get("audit_extra") or {})})
            out = {"spawn_key": existing["spawn_key"], "run_id": existing["run_id"],
                   "workflow_id": target_id, "inputs": _inputs_of(existing["inputs_json"]),
                   "dispatched": existing["dispatched_at"] is not None, **derive_refs}
            if existing["spawn_key"] == own_key:   # an activity retry finds its own hand
                return {**out, **cancelled, "reused": False}
            # #2239 R-2: the step result says the hand was folded into an existing one.
            return {**out, "reused": True, "reuse_reason": existing.get("reuse_reason"),
                    "child_status": existing["status"]}
        # #2190: the hand this one replaces (the item changed after its chain ended), if
        # any; #2259: the run whose card ``single_card`` cancelled.
        superseded = taken_over or ({"run_id": superseded_runs[0]} if superseded_runs else
                      latest_hand(store, tenant_id=tenant_id, target_id=target_id,
                                  item_key=item_key) if item_key and item_version else None)
        spawned = mint_spawned_run(
            store, key=own_key,
            tenant_id=tenant_id, origin=ORIGIN, source_ref=parent_run_id, item_key=item_key,
            item_version=item_version, workflow_id=target_id,
            inputs={**inputs, "chain": tenant_id, RUN_ACTOR_INPUT_KEY: subject,
                    **carried_origin(_inputs_of(parent.get("inputs_json"))),
                    "_handoff": {"parent_run_id": parent_run_id, "step_id": step_id,
                                 "from_workflow": parent["workflow_id"], "item_key": item_key,
                                 "parent_started_at": _utc_text(parent.get("started_at")),
                                 **({REENTRY_KEY: True} if allow_reentry else {}),
                                 **({EVENT_ROOT_KEY: True} if event_root else {}),
                                 **_no_handback(payload)}},
            initiator=INITIATOR, workspace=str(parent.get("workspace") or ""),
            parent_run_id=parent_run_id)
    if spawned.created:
        record_run(worker=target.worker_id, workflow=target_id, trigger=ORIGIN,
                   outcome="started")
        from .handoff_rerun_limit import rerun_reason

        rerun = None if fresh_reason else rerun_reason(item_version, superseded)
        if rerun:
            record_handoff_rerun(rerun)
        store.audit(event_type="run.handoff", run_id=parent_run_id, actor=subject,
                    tenant_id=tenant_id,
                    payload={"step_id": step_id, "target_workflow": target_id,
                             "child_run_id": spawned.run_id, "item_key": item_key,
                             "requester": subject, "depth": len(chain),
                             "item_version": item_version,
                             "supersedes_run_id": (superseded or {}).get("run_id"),
                             **({"reuse_reason": fresh_reason} if fresh_reason else {})})
    # ``reused`` False also on an idempotent replay (``spawned.created`` False): the run is
    # THIS step's own hand (same spawn key), not one folded in from another item hand.
    return {**spawned.as_dispatch(), "dispatched": spawned.dispatched, **derive_refs,
            **cancelled, "reused": False,
            **({"reuse_reason": fresh_reason} if fresh_reason else {})}


@activity.defn(name="start_handoff_run")
async def start_handoff_run(payload: dict) -> dict:
    """Temporal seam of :func:`start_handoff`; a refusal fails the step terminally."""
    from ..store import Store
    from ..triggers.targets import SpawnRefused, application_error

    try:
        result = start_handoff(Store(), dict(payload or {}))
    except SpawnRefused as exc:
        logger.warning("handoff refused (%s): %s", exc.code, exc)
        from ..factory_metrics import record_run

        record_run(worker=None, workflow=(payload or {}).get("target_workflow"),
                   trigger=ORIGIN, outcome="refused")
        raise application_error(exc) from exc
    superseded = result.pop("superseded_run_ids", None)
    if superseded:   # #2259: the DB side is done; end the old runs' durable workflows too
        from .handoff_single_card import cancel_durable

        await cancel_durable(list(superseded))
    return result


__all__ = ["EVENT_ROOT_KEY", "MAX_CHAIN_DEPTH", "MAX_DEPTH", "MAX_REENTRY", "REENTRY_KEY",
           "RETRYABLE_STATUSES", "acting_subject", "allowed_target",
           "ancestor_workflows", "boundaries_in_chain", "latest_hand", "live_handoff", "start_handoff",
           "start_handoff_run",
           "tenant_instance"]
