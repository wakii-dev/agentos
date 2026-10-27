"""``start_handoff_run`` — mint the run a ``handoff`` step hands work to (T-6, AMS-61).

Same mould as ``workflow.create_scheduled_run`` (DB I/O in an activity; the workflow
body then starts ``RunWorkflow`` as a detached child, ``triggers.workflows``). In
order, every refusal non-retryable (``targets.SpawnRefused`` → ``ApplicationError``):

1. the parent run must exist; its tenant is the child's tenant (inherited, never
   widened) and its acting person is the child's (``_on_behalf_of`` / initiator —
   "người đứng tên = người đứng tên run cha");
2. **idempotent** — ``spawn_key("handoff", parent_run, step, item_key)``: a retried
   activity or a replayed step returns the SAME run;
3. **loop / depth** — the target may not already be in the parent chain
   (``runs.parent_run_id``), and the chain is at most :data:`MAX_DEPTH` handoffs deep;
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
from typing import Any

from temporalio import activity

logger = logging.getLogger("agentos.runtime.activities.handoff")

#: Spec §Chuyển giao: "Độ sâu tối đa 3".
MAX_DEPTH = 3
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
                  "parent_run_id, initiator, inputs_json, workspace FROM runs "
                  "WHERE run_id = %s", (run_id,))
    return dict(row) if row else None


def ancestor_workflows(store: Any, parent: dict[str, Any]) -> list[str]:
    """Workflow ids from ``parent`` up its ``parent_run_id`` chain (parent first)."""
    chain: list[str] = [parent["workflow_id"]]
    seen = {parent["run_id"]}
    cursor = parent.get("parent_run_id")
    while cursor and cursor not in seen and len(chain) <= MAX_DEPTH + 1:
        seen.add(cursor)
        row = _run_row(store, cursor)
        if row is None:
            break
        chain.append(row["workflow_id"])
        cursor = row.get("parent_run_id")
    return chain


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


def tenant_instance(store: Any, target_id: str, tenant_id: str) -> str:
    """A canonical workflow id → the CALLER tenant's instance ``<id>.<tenant>`` of an
    HO-shared pack (R-14), when that row exists in the tenant and IS that workflow
    (``definition._pack_ref.workflow_id`` — set by ``pack_v2.instance_view``); otherwise
    the id is unchanged (a tenant pack, or an id that already names an instance).

    This is how a cross-worker handoff reaches another pack's workflow: the caller's
    allowlist names it canonically (``instance_view`` re-points only its OWN pack's ids),
    and the run lands on the same tenant's instance — never another tenant's."""
    from ..workforce_seed.pack_v2 import instance_id

    if not tenant_id or target_id.endswith(f".{tenant_id}"):
        return target_id
    candidate = instance_id(target_id, tenant_id, True)
    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT definition_json -> '_pack_ref' ->> 'workflow_id' AS canonical "
                  "FROM workflows WHERE id = %s AND tenant_id = %s", (candidate, tenant_id))
    return candidate if row and row["canonical"] == target_id else target_id


def start_handoff(store: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """The activity body (store-injectable). Raises ``targets.SpawnRefused``."""
    from ..factory_metrics import record_run
    from ..session_runner_gate import RUN_ACTOR_INPUT_KEY
    from ..triggers.spawn import mint_spawned_run, spawn_key
    from ..triggers.targets import (SpawnRefused, assert_target_runnable,
                                    check_declared_inputs, load_target)

    parent_run_id = str(payload.get("parent_run_id") or "")
    step_id = str(payload.get("step_id") or "")
    raw_target = payload.get("target_workflow")
    if raw_target is not None and not isinstance(raw_target, str):
        raise SpawnRefused(f"quy trình đích phải là một id, nhận {type(raw_target).__name__}",
                           code="HandoffInputInvalid")
    target_id = str(raw_target or "").strip()
    item_key = str(payload.get("item_key") or "")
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
    tenant_id = parent["tenant_id"]
    target_id = tenant_instance(store, allowed_target(payload, target_id, tenant_id),
                                tenant_id)
    chain = ancestor_workflows(store, parent)
    if target_id in chain:
        raise SpawnRefused(f"chuyển giao lặp: {target_id!r} đã có trong chuỗi {chain}",
                           code="HandoffLoop")
    if len(chain) >= MAX_DEPTH + 1:
        raise SpawnRefused(f"chuyển giao vượt độ sâu tối đa {MAX_DEPTH}: {chain}",
                           code="HandoffDepthExceeded")
    subject = acting_subject(parent)
    target = load_target(store, target_id)
    assert_target_runnable(store, target, tenant_id=tenant_id, subject_sub=subject,
                           inputs=inputs)
    check_declared_inputs(target.definition, inputs)
    # Platform keys (``_*``, ``chain``) are stamped HERE, never carried from the step: a
    # child trusts ``_run_chain`` / ``_session_worker_map`` as its tenant and sessions
    # (senior review 2026-10-25).
    inputs = {k: v for k, v in inputs.items() if not str(k).startswith("_") and k != "chain"}
    spawned = mint_spawned_run(
        store, key=spawn_key(ORIGIN, parent_run_id, step_id, item_key),
        tenant_id=tenant_id, origin=ORIGIN, source_ref=parent_run_id, item_key=item_key,
        item_version="", workflow_id=target_id,
        inputs={**inputs, "chain": tenant_id, RUN_ACTOR_INPUT_KEY: subject,
                "_handoff": {"parent_run_id": parent_run_id, "step_id": step_id,
                             "from_workflow": parent["workflow_id"], "item_key": item_key}},
        initiator=INITIATOR, workspace=str(parent.get("workspace") or ""),
        parent_run_id=parent_run_id)
    if spawned.created:
        record_run(worker=target.worker_id, workflow=target_id, trigger=ORIGIN,
                   outcome="started")
        store.audit(event_type="run.handoff", run_id=parent_run_id, actor=subject,
                    tenant_id=tenant_id,
                    payload={"step_id": step_id, "target_workflow": target_id,
                             "child_run_id": spawned.run_id, "item_key": item_key,
                             "requester": subject, "depth": len(chain)})
    return {**spawned.as_dispatch(), "dispatched": spawned.dispatched}


@activity.defn(name="start_handoff_run")
async def start_handoff_run(payload: dict) -> dict:
    """Temporal seam of :func:`start_handoff`; a refusal fails the step terminally."""
    from ..store import Store
    from ..triggers.targets import SpawnRefused, application_error

    try:
        return start_handoff(Store(), dict(payload or {}))
    except SpawnRefused as exc:
        logger.warning("handoff refused (%s): %s", exc.code, exc)
        from ..factory_metrics import record_run

        record_run(worker=None, workflow=(payload or {}).get("target_workflow"),
                   trigger=ORIGIN, outcome="refused")
        raise application_error(exc) from exc


__all__ = ["MAX_DEPTH", "acting_subject", "allowed_target", "ancestor_workflows", "start_handoff",
           "start_handoff_run", "tenant_instance"]
