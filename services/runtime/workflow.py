"""Temporal workflow that mirrors Executor's step-by-step logic.

The workflow accepts inputs by reference (run_id, workflow_def_id, inputs dict),
loads the DSL via an activity (so workflow code stays deterministic), then
iterates steps. Approval steps wait on a `approve` signal.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import timedelta
from pathlib import Path
from typing import Any

from temporalio import workflow, activity
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError, CancelledError

# MR-M / P3-3: the fail-loud error type + literal detector are shared with the dev
# executor (``services.runtime.refs``) so both engines fail IDENTICALLY. ``refs`` is
# pure stdlib — safe to import into the deterministic workflow module.
from .refs import UnresolvedReferenceError, maybe_literal as _maybe_literal

# W6 / guard-hang P1: import the SHARED step-guard evaluator at workflow MODULE TOP
# (not lazily inside the workflow body). ``specs.guard`` is pure + deterministic and
# its ONLY transitive deps are ``specs.expr_engine`` → ``simpleeval`` (stdlib + ast),
# none of which touch ``platform``/``attrs``/``jsonschema`` — so it is sandbox-safe.
#
# WHY this matters: the body used to do ``from .specs.guard import eval_guard``
# lazily, which imports the ``specs`` PACKAGE → runs ``specs/__init__`` → (before the
# companion fix) eagerly imported ``.validator`` → ``jsonschema`` → ``attrs``, and
# ``attrs`` calls ``platform.python_implementation()`` AT IMPORT TIME → the Temporal
# workflow sandbox raises ``RestrictedWorkflowAccessError`` → the workflow TASK fails
# and RETRIES FOREVER (the guard-hang). ``specs/__init__`` no longer eager-imports the
# validator (lazy PEP-562 ``__getattr__``), so this import is clean; doing it at module
# top (inside ``imports_passed_through``) ALSO silences the per-run "imported after
# initial workflow load" warning and avoids re-importing the guard module on every run
# (Temporal sandbox perf guidance — verified via Context7 against temporalio python
# SDK). Passthrough is safe because ``eval_guard`` is deterministic and side-effect-free
# (no I/O, no global mutation): a guard verdict depends only on (expr, vars_).
with workflow.unsafe.imports_passed_through():
    # Pull the transitive guard deps (``simpleeval`` + the local
    # ``specs.expr_engine``) through the sandbox FIRST so the whole guard import
    # tree is passed through in one go — this also silences the per-run "imported
    # after initial workflow load" warning the SDK emits for each lazily-loaded
    # module. All three are deterministic + side-effect-free (stdlib + ast).
    import simpleeval  # noqa: F401 — pulled through; used transitively by expr_engine
    from .specs import expr_engine as _expr_engine  # noqa: F401 — transitive guard dep
    from .specs.guard import (eval_guard as _shared_eval_guard, select_guard as _select_guard,
                              eval_guard_tristate as _shared_eval_guard_tristate)
    from .specs.run_terminal import DEGRADE_PATCH, terminal_run_status  # F-2 writer

logger = logging.getLogger("agentos.workflow")

# R-09 / Lane F2 — REGISTRY-DRIVEN barrier classification.
#
# A "barrier" is a step that MUST run one-at-a-time (never inside a parallel
# ``asyncio.gather`` batch) because it gates the steps that depend on it: a
# governance gate or human approval can BLOCK/terminate the run, and a parallel
# batch ignores that control signal. ``_is_barrier`` (in ``_run_frontier``) keys
# off THIS set instead of a hand-maintained inline literal so a new
# gate/approval-class executable step type is recognised in ONE place — the pin
# test (``test_barrier_registry.py``) asserts every gate/approval designer kind in
# ``specs.step_vocab`` routes (via ``map_designer_kind``) to a type IN this set, so
# a future executable gate type that is not listed here makes the pin test go RED
# rather than silently lose its serialization under the frontier scheduler.
# ``risky_action`` is a per-step MARKER (``step['risky_action']``), not a step
# *type*, so it is OR-ed in by the predicate separately (see ``_is_barrier``).
BARRIER_STEP_TYPES: frozenset[str] = frozenset({"governance_gate", "approval"})


def _describe_failure(exc: BaseException) -> str:
    """Build a SPECIFIC, human-readable failure reason from a Temporal exception.

    R-4 (spec spec-and-run-fixes-2026-06-09 §R-4): the workflow ``except`` branch
    used to record ``str(exc)`` where ``exc`` is the Temporal ``ActivityError``
    WRAPPER, whose ``str()`` is the opaque ``"Activity task failed"`` — the run
    table then lost the inner cause and the UI had nothing actionable to show.

    Temporal nests the real cause on ``.cause`` (verified via Context7 against
    temporalio python SDK 1.27.2): an activity that raises is surfaced as an
    ``ActivityError`` whose ``.cause`` is the inner ``ApplicationError``; that
    ``ApplicationError`` carries ``.type`` (the worker's ``error_code`` —
    ``ValueError`` / ``PermissionError`` / ``SESSION_EXPIRED`` / ``WorkerFailed`` …)
    and ``.message``. A guard raised directly in the workflow body (the R-2
    ``NOT_RUNNABLE`` guard) is itself an ``ApplicationError`` with its own
    ``.type`` / ``.message`` and no ``.cause``.

    This walks the ``.cause`` chain defensively (some links have no ``.cause``;
    ``ActivityError`` / ``FailureError`` expose ``.message`` but NOT ``.type`` in
    1.27.2) to find the deepest ``ApplicationError`` carrying a ``.type``, then
    returns ``"TYPE: message"`` so the FE can map ``error -> {message, CTA}``
    (e.g. ``"ValueError: session sess_x has no bound fetch worker"`` or
    ``"NOT_RUNNABLE: workflow has no executable worker steps …"``). It NEVER raises
    — the error-capture path must stay non-fatal — and falls back to the best
    available string if no typed cause is found.
    """
    try:
        best_typed: ApplicationError | None = None
        best_msg: str | None = None
        cur: BaseException | None = exc
        seen: set[int] = set()
        # Defensive bound: cause chains are short; guard against cycles too.
        for _ in range(16):
            if cur is None or id(cur) in seen:
                break
            seen.add(id(cur))
            # An ApplicationError with a non-empty .type is the richest signal —
            # prefer the FIRST (outermost) typed one we meet so a workflow-body
            # guard (NOT_RUNNABLE) wins over a deeper generic wrapper, and the
            # innermost worker ApplicationError wins when the wrapper is untyped.
            if isinstance(cur, ApplicationError) and getattr(cur, "type", None):
                if best_typed is None:
                    best_typed = cur
            # Track the best human-readable message seen (prefer a FailureError's
            # .message over a bare str(); skip the opaque wrapper string).
            msg = getattr(cur, "message", None)
            if not msg:
                msg = str(cur) or None
            if msg and msg.strip() and msg.strip() != "Activity task failed":
                if best_msg is None:
                    best_msg = msg.strip()
            cur = getattr(cur, "cause", None)

        if best_typed is not None:
            typed_msg = (getattr(best_typed, "message", None) or "").strip()
            if not typed_msg:
                typed_msg = best_msg or ""
            etype = best_typed.type or ""
            # If the message already leads with the type (str(ApplicationError)
            # renders "TYPE: message"), don't double-prefix.
            if typed_msg and not typed_msg.startswith(f"{etype}:"):
                return f"{etype}: {typed_msg}" if typed_msg else etype
            return typed_msg or etype
        if best_msg:
            return best_msg
        # Last resort: the raw string (may be the wrapper). Never empty/raise.
        return str(exc) or type(exc).__name__
    except Exception:  # noqa: BLE001 - error-capture must NEVER throw.
        try:
            return str(exc) or type(exc).__name__
        except Exception:  # noqa: BLE001
            return "unknown error"


# Activities that talk to external portals — retry on transient failures.
_FETCH_ACTIVITIES = {
    "fetch_tax_sources",
    "fetch_cqt_sources",
    "fetch_bi_source",
    "fetch_einvoice_sources",
}
_BI_FETCH_ACTIVITIES = {"fetch_bi_source"}
_CQT_FETCH_ACTIVITIES = {"fetch_tax_sources", "fetch_cqt_sources"}
# Price-intelligence crawl (W5 T-5.1). A long / rate-limited EXTERNAL crawl on its
# OWN dedicated task-queue (``agentos-price-crawler``) — kept SEPARATE from the
# finance ``_FETCH_ACTIVITIES`` so a slow competitor crawl never blocks finance
# fetches. Retries transient HTTP failures; a ToS-allowlist rejection raises a
# ValueError (TargetNotAllowedError) → non-retryable.
_PRICE_CRAWLER_ACTIVITIES = {"fetch_competitor_prices"}


def _is_fetch_step(step: dict, activity_name: str = "") -> bool:
    """Classify a step as a FETCH step for task-queue routing (MR-N / P1-9).

    PURE (no I/O, no env, no clock) — safe to call from the deterministic workflow
    body. A step is a fetch step when ANY of:
      * its dispatched ``activity_name`` is a registered long-fetch activity
        (``_FETCH_ACTIVITIES``), OR
      * it carries a ``config.fetch`` block (an ``ai_generated`` spec's fetch op /
        a generic step's fetch config), OR
      * its canonical designer type is ``fetch`` (``step.type`` / ``step.stepType``
        / ``step.data.stepType``).
    """
    name = activity_name or step.get("activity") or ""
    if name in _FETCH_ACTIVITIES:
        return True
    cfg = step.get("config") or {}
    if isinstance(cfg, dict) and cfg.get("fetch"):
        return True
    if step.get("fetch"):
        return True
    data = step.get("data") or {}
    declared = step.get("stepType") or (data.get("stepType") if isinstance(data, dict) else None)
    # ``step.type`` is the EXECUTABLE type (ai_generated/noop/…) post-compile, so we
    # do NOT key on it for "fetch" — only on an explicit canonical designer stepType.
    if declared == "fetch":
        return True
    return False


def _retry_policy_for(activity_name: str, worker_retry: dict | None = None) -> RetryPolicy:
    """Build retry policy. Worker-level config takes precedence over defaults."""
    if worker_retry:
        return RetryPolicy(
            initial_interval=timedelta(seconds=worker_retry.get("initial_interval_s", 60)),
            maximum_interval=timedelta(seconds=worker_retry.get("max_interval_s", 900)),
            maximum_attempts=worker_retry.get("max_attempts", 3),
            backoff_coefficient=worker_retry.get("backoff_coefficient", 2.0),
        )
    if activity_name in _FETCH_ACTIVITIES:
        return RetryPolicy(
            initial_interval=timedelta(minutes=2),
            maximum_interval=timedelta(minutes=15),
            maximum_attempts=3,
            non_retryable_error_types=[
                "PermissionError",
                "ValueError",
                # D1c (harness-hardening): a missing workflow/def is permanent —
                # belt-and-suspenders with the non_retryable=True flag on the raise.
                "WorkflowNotFound",
                "WorkflowDefNotFound",
                # A missing login-session binding is DETERMINISTIC: no retry can bind a
                # session the user never created → fail fast (was a 30+ min retry storm).
                "SessionNotBoundError",
            ],
        )
    if activity_name in _PRICE_CRAWLER_ACTIVITIES:
        # Price crawl: the connector already does in-activity retry+backoff+jitter
        # per request, so the Temporal-level policy is lighter. A ToS-allowlist
        # rejection is non-retryable — and it must be listed by its CONCRETE class
        # name: Temporal matches ``non_retryable_error_types`` against the
        # ApplicationError's type string (the raising class's name), NOT Python
        # subclassing, so "ValueError" alone would NOT cover TargetNotAllowedError.
        return RetryPolicy(
            initial_interval=timedelta(seconds=30),
            maximum_interval=timedelta(minutes=5),
            maximum_attempts=3,
            non_retryable_error_types=["PermissionError", "ValueError", "TargetNotAllowedError"],
        )
    # D1c (harness-hardening): even the DEFAULT policy marks a missing workflow/def
    # non-retryable so a permanent "not found" never storms the worker (the live
    # cluster saw create_scheduled_run/load_workflow_def retried 3000+ times).
    return RetryPolicy(
        maximum_attempts=3,
        non_retryable_error_types=[
            "PermissionError",
            "ValueError",
            "WorkflowNotFound",
            "WorkflowDefNotFound",
            # Missing login-session binding is permanent → fail fast, never retry-storm.
            "SessionNotBoundError",
        ],
    )


# ── DSL-loader activity (lives here so it's always registered with the worker)
@activity.defn(name="load_workflow_def")
async def load_workflow_def(workflow_def_id: str) -> dict:
    """Load the definition a run must execute.

    R-21/T-26: the source of truth is the run's **pinned** ``workflow_versions`` row,
    NOT the live ``workflows.definition_json`` an owner may be editing mid-run.
    ``definition_for_activity`` resolves the run via ``activity.info().workflow_id``
    (== ``run_id`` on both start paths), so the deterministic body AND this signature
    are unchanged — in-flight runs replay byte-identically. Details + the no-pin
    (pre-T-26) degrade path: ``workflow_versions/runtime_load``.
    """
    # MR-N / P1-9 (fetch-queue routing): the fetch queue NAME must reach the
    # DETERMINISTIC workflow body without reading ``os.environ`` there (the AST
    # determinism scan forbids that, and an env read in the body would diverge on
    # replay if the deploy env changed). Resolve it HERE in the activity (where I/O
    # is allowed) and stamp it onto the loaded definition under ``_fetch_task_queue``
    # so the body reads it from ``wf_def`` — a value frozen into the run's history on
    # the first load and replayed identically thereafter. '' when fetch-split is OFF
    # → the body routes fetch steps to the DEFAULT queue (today's behaviour).
    from services.api.config import get_effective_fetch_task_queue

    fetch_task_queue = get_effective_fetch_task_queue()

    # R-10 / R-14 (Lane G2) kill-switch: the operator force-serialize flag must reach
    # the DETERMINISTIC workflow body the SAME way as ``_fetch_task_queue`` — resolved
    # HERE (where I/O is allowed) and FROZEN onto the loaded definition under
    # ``_parallel_frontier_enabled`` so the body reads a value stamped into the run's
    # history on the first load and replayed identically thereafter (never an
    # ``os.environ`` read in the body, which the AST determinism scan forbids and which
    # would diverge on replay if the deploy env changed). Default True (parallel ON);
    # an operator sets it False to force one-at-a-time without breaking replay.
    from services.api.config import get_parallel_frontier_enabled

    parallel_frontier_enabled = get_parallel_frontier_enabled()

    # 1. Canonical source: the PINNED version row, else the live workflows row.
    from .store import Store
    from .workflow_versions.runtime_load import definition_for_activity

    defn, _source = definition_for_activity(Store(), workflow_def_id)
    if isinstance(defn, dict) and defn:
        defn.setdefault("id", workflow_def_id)
        defn["_fetch_task_queue"] = fetch_task_queue
        defn["_parallel_frontier_enabled"] = parallel_frontier_enabled
        return defn

    # 2. Fallback: static templates on disk (legacy / seed data not yet in DB)
    tpl_dir = Path("/app/templates")
    if not tpl_dir.exists():
        tpl_dir = Path(__file__).resolve().parents[2] / "templates"
    for p in tpl_dir.glob("*.json"):
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("id") == workflow_def_id:
            data["_fetch_task_queue"] = fetch_task_queue
            data["_parallel_frontier_enabled"] = parallel_frontier_enabled
            return data

    # D1a (harness-hardening): a missing workflow def is a PERMANENT condition — a
    # retry re-runs to the same "not found" forever (the live cluster saw attempt
    # 3592). Raise a non_retryable ApplicationError so the firing fails ONCE instead
    # of storming the worker. non_retryable=True overrides the activity's RetryPolicy
    # (Context7-verified, Temporal Python SDK 1.x).
    raise ApplicationError(
        f"workflow def not found: {workflow_def_id}", type="WorkflowDefNotFound", non_retryable=True
    )


@activity.defn(name="record_approval_step")
async def record_approval_step(
    run_id: str, step_id: str, role: str, summary: str, auto_skip: bool
) -> dict:
    """Create an approval row + step row for the run. Auto-skip means decided=approved by system.

    MR-F / P1-8 idempotency: this activity runs AT LEAST ONCE. ``step_started`` is
    UPSERT-idempotent (reuses the row), and we REUSE an existing pending approval
    for the step instead of minting a duplicate ``approval_id`` on a retry — so a
    transient failure that retries the whole activity never leaves a phantom step
    row OR a duplicate pending approval the operator must also clear."""
    from .store import Store

    store = Store()
    sid = store.step_started(run_id, step_id, "approval")
    payload = {"summary": summary, "auto_skipped": auto_skip}
    # Reuse an existing approval for this step on a retry instead of minting a
    # duplicate. The auto-skip path decides the approval terminal in THIS same
    # activity, so on a retry it is already terminal → match any status; the
    # human-wait path reuses the outstanding pending request.
    existing = store.find_open_approval(run_id, step_id, include_terminal=auto_skip)
    appr_id = (
        existing["approval_id"]
        if existing
        else store.create_approval(run_id, step_id, role, payload)
    )
    if auto_skip:
        # decide_approval is a hard no-op on an already-terminal row (compute_decision
        # current_status guard), so re-deciding the reused approval is safe.
        store.decide_approval(
            appr_id, status="approved", decided_by="system", comment="guard_false"
        )
        store.step_finished(sid, "succeeded", outputs={"approval": "auto_approved"})
    return {"approval_id": appr_id, "step_id": step_id, "auto_skipped": auto_skip}


@activity.defn(name="record_governed_approval_step")
async def record_governed_approval_step(
    run_id: str,
    step_id: str,
    role: str,
    summary: str,
    auto_skip: bool,
    amount: float | None,
    payload: dict | None = None,
) -> dict:
    """Governance-aware approval creation (Temporal side, mirrors the in-process
    engine via the SAME shared ``governance_policy_store.evaluate``).

    Resolves nothing itself — ``amount`` is resolved deterministically in the
    workflow body and passed in. Evaluates the platform policy here (store I/O
    belongs in an activity), then:

      * ``auto_skip`` (guard false) → behaves exactly as the legacy auto-skip:
        approve by ``system``, finish the step. Returns ``auto_skip=True``.
      * policy auto-approve below threshold → create (required=1) + decide
        ``system:policy`` approved (terminal) + audit. Returns ``auto_approved=True``.
      * else → create with the policy's ``required_approvers``/``escalated``/
        ``amount``; the workflow then waits for a TERMINAL decision.

    Returns ``{approval_id, auto_skip, auto_approved, required_approvers,
    escalated}``."""
    from .store import Store
    from .directory.approval_payload import approval_payload
    from .governance_policy_store import evaluate

    store = Store()
    sid = store.step_started(run_id, step_id, "approval")
    base_payload = await approval_payload(store, run_id, payload, summary=summary)

    # MR-F / P1-8: this activity runs AT LEAST ONCE. step_started is UPSERT-
    # idempotent; reuse an existing approval for the step on a retry instead of
    # minting a duplicate. The auto-skip / auto-approve branches decide the
    # approval terminal in THIS invocation (→ match any status on retry); the
    # human-wait branch reuses the outstanding pending request.

    if auto_skip:
        existing = store.find_open_approval(run_id, step_id, include_terminal=True)
        appr_id = (
            existing["approval_id"]
            if existing
            else store.create_approval(
                run_id, step_id, role, {**base_payload, "auto_skipped": True}, required_approvers=1
            )
        )
        store.decide_approval(
            appr_id, status="approved", decided_by="system", comment="guard_false"
        )
        store.step_finished(sid, "succeeded", outputs={"approval": "auto_approved"})
        return {
            "approval_id": appr_id,
            "auto_skip": True,
            "auto_approved": False,
            "required_approvers": 1,
            "escalated": False,
        }

    eff = evaluate(store, amount)
    if eff.auto_approve and not eff.escalate:
        existing = store.find_open_approval(run_id, step_id, include_terminal=True)
        appr_id = (
            existing["approval_id"]
            if existing
            else store.create_approval(
                run_id,
                step_id,
                role,
                {
                    **base_payload,
                    "_auto_approved_below_threshold": True,
                    "amount": amount,
                    "escalated": False,
                },
                required_approvers=1,
                escalated=False,
                amount=amount,
            )
        )
        store.decide_approval(
            appr_id,
            status="approved",
            decided_by="system:policy",
            comment="auto_approved_below_threshold",
        )
        store.audit(
            run_id=run_id,
            event_type="approval.auto_approved_below_threshold",
            payload={
                "approval_id": appr_id,
                "step_id": step_id,
                "amount": amount,
                "reason": eff.reason,
            },
        )
        store.step_finished(sid, "succeeded", outputs={"approval": "auto_approved_below_threshold"})
        return {
            "approval_id": appr_id,
            "auto_skip": False,
            "auto_approved": True,
            "required_approvers": 1,
            "escalated": False,
        }

    existing = store.find_open_approval(run_id, step_id)
    appr_id = (
        existing["approval_id"]
        if existing
        else store.create_approval(
            run_id,
            step_id,
            role,
            {**base_payload, "escalated": eff.escalate, "amount": amount},
            required_approvers=eff.required_approvers,
            escalated=eff.escalate,
            amount=amount,
        )
    )
    return {
        "approval_id": appr_id,
        "auto_skip": False,
        "auto_approved": False,
        "required_approvers": eff.required_approvers,
        "escalated": eff.escalate,
    }


@activity.defn(name="governance_decide")
async def governance_decide(payload: dict) -> dict:
    """Evaluate a ``governance_gate`` policy and return its EFFECT (+ metadata).

    MR-H (Hazard-3). The deterministic Temporal workflow body must NOT touch the
    DSL engine or the DB, so ALL policy evaluation + persistence live HERE, inside
    an ``@activity.defn`` — the workflow body only branches on the returned
    ``effect``. This is the prod counterpart of the dev engine's
    ``executor_governance.handle_governance_gate``: it evaluates the SAME named
    policy via the SAME ``PolicyEngine`` the dev ``GovernanceWorker.execute`` uses,
    so the effect is IDENTICAL on both engines (parity).

    It also (a) writes the ``run_steps`` lifecycle row for the gate step, (b)
    persists the ``policy_decisions`` row keyed on the deterministic
    ``invocation_id = sha256(run_id:step_id:1)`` the downstream runtime gate reads
    (mirrors the dev gate's persistence), and (c) inserts the governance
    contribution row — so the run page reflects the gate on both engines.

    ``payload`` carries ``{run_id, step_id, policy, action, policy_context}``
    resolved deterministically in the workflow body.

    Returns ``{effect, reason, accountable_role, policy_name, policy_version,
    decision_id}`` where ``effect`` ∈ {``allow``, ``deny``, ``escalate``}.
    Fail-CLOSED: any evaluation/persistence error raises so the workflow body's
    except records the run failed (never a silent allow)."""
    from .store import Store
    from .workers.policy_engine import PolicyEngine
    from .workers.runtime import _compute_invocation_id
    from .activities.governance import _persist_decision

    run_id = payload.get("run_id")
    step_id = payload.get("step_id") or ""
    policy_name = payload.get("policy") or ""
    action = payload.get("action") or ""
    policy_context = payload.get("policy_context") or {}

    store = Store()
    sid = None
    if run_id:
        try:
            sid = store.step_started(run_id, step_id, "governance_gate")
        except Exception as exc:  # noqa: BLE001 - step row is for display; the
            # decision below is authoritative.
            logger.warning(
                "governance step_started failed (run=%s step=%s): %s", run_id, step_id, exc
            )

    try:
        from services.api.config import get_policies_dir

        engine = PolicyEngine(policies_dir=get_policies_dir())
        decision = engine.evaluate(action, context=policy_context)
        result = {
            "effect": decision.effect,
            "reason": decision.reason,
            "accountable_role": decision.accountable_role,
            "policy_name": decision.policy_name,
            "policy_version": decision.policy_version,
            "input_hash": decision.input_hash,
            "decision_hash": decision.decision_hash,
        }
        # Persist keyed on the SAME invocation_id the dev gate uses
        # (sha256(run_id:step_id:1)) so the downstream runtime gate reads the row.
        decision_id = _persist_decision(run_id, result, task_id=step_id, store=store)
        result["decision_id"] = decision_id
    except Exception as exc:
        # Fail-closed: a policy/persist failure must NOT silently allow. Record
        # the gate step failed and re-raise a typed error so the workflow body's
        # except maps it to a specific run.error (parity with dev's raise).
        if sid is not None:
            try:
                store.step_finished(sid, "failed", error=str(exc))
            except Exception as exc2:  # noqa: BLE001 - the raise is authoritative
                logger.warning("governance step_finished(failed) write failed: %s", exc2)
        from temporalio.exceptions import ApplicationError

        raise ApplicationError(
            f"governance evaluation failed: {exc}", type=type(exc).__name__, non_retryable=True
        ) from exc

    if run_id:
        try:
            invocation_id = _compute_invocation_id(run_id, step_id, 1)
            with store._conn() as c:
                store._exec(
                    c,
                    "INSERT INTO contributions "
                    "(run_id, step_id, invocation_id, worker_id, role, action, decided_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id,
                        step_id,
                        invocation_id,
                        "governance_finance_v1",
                        "accountable",
                        step_id,
                        store._now(),
                    ),
                )
        except Exception as exc:  # noqa: BLE001 - contribution is audit metadata
            logger.warning("governance contribution insert failed: %s", exc)

    if sid is not None:
        try:
            store.step_finished(sid, "succeeded", outputs=result)
        except Exception as exc:  # noqa: BLE001 - display row, non-fatal
            logger.warning("governance step_finished(succeeded) write failed: %s", exc)

    if result["effect"] == "deny":
        try:
            store.audit(
                run_id=run_id,
                event_type="governance.denied",
                payload={
                    "step_id": step_id,
                    "policy": policy_name,
                    "reason": result.get("reason", ""),
                },
            )
        except Exception as exc:  # noqa: BLE001 - audit is best-effort
            logger.warning("governance.denied audit failed: %s", exc)

    return result


@activity.defn(name="emit_pre_action_audit")
async def emit_pre_action_audit(payload: dict) -> dict:
    """PRODUCTION writer for the ``worker.pre_action`` audit + the risky_action BLOCK
    gate (W6 / OQ-3). Runs BEFORE a risky_action step acts.

    Closes OQ-3: the An Long ``resubmit.einvoice`` path (and now An Đăng Bài
    ``publish.post``) had NO production writer for the ``worker.pre_action`` audit the
    runtime gate (``WorkerRuntime._enforce_risky_preconditions``) REQUIRES — so a
    risky_action either dead-blocked forever or (on the interpreter/``ai_generated``
    path, which bypasses ``WorkerRuntime.invoke``) ran UN-gated. This activity is the
    single prod entry point; the actual emit+gate logic is the SHARED
    ``workers.pre_action.evaluate_pre_action`` both engines call (parity, DRY).

    Determinism: ALL DB I/O (registry lookup, ``store.audit``, approval read) lives
    inside this ``@activity.defn``; the workflow body only branches on the returned
    ``{risky, blocked, reason}``. The workflow body calls it ONLY for a step the
    build stamped ``risky_action=True`` (so non-risky steps pay nothing).

    ``payload`` carries ``{run_id, step_id, capability, worker_id, action}`` — all
    resolved deterministically in the workflow body. Returns ``{risky, blocked,
    reason, event_type}``. Fail-CLOSED: an audit-write failure raises a typed,
    RETRYABLE ApplicationError (a transient DB blip should retry, not silently allow);
    an approvals-read error fails closed to blocked inside the shared evaluator."""
    from .store import Store
    from .workers.registry import worker_registry
    from .workers.pre_action import evaluate_pre_action

    try:
        verdict = evaluate_pre_action(
            Store(),
            worker_registry,
            run_id=payload.get("run_id"),
            step_id=payload.get("step_id") or "",
            capability=payload.get("capability") or "",
            worker_id=payload.get("worker_id") or "",
            action=payload.get("action"),
        )
    except RuntimeError as exc:  # mandatory audit write failed → fail-closed.
        from temporalio.exceptions import ApplicationError

        raise ApplicationError(str(exc), type="PreActionAuditFailed", non_retryable=False) from exc
    return {
        "risky": verdict.risky,
        "blocked": verdict.blocked,
        "reason": verdict.reason,
        "event_type": verdict.event_type,
    }


@activity.defn(name="approval_is_terminal")
async def approval_is_terminal(approval_id: str) -> dict:
    """Query the store for an approval's TERMINAL state + outcome.

    The SINGLE source of terminal truth is the store (``decide_approval`` /
    ``get_approval``). The workflow polls this (after each ``approve`` signal) so
    it resumes ONLY when quorum is met or the request is rejected — never on a
    partial approve. Returns ``{terminal, status}``."""
    from .store import Store

    appr = Store().get_approval(approval_id)
    if not appr:
        return {"terminal": False, "status": "unknown"}
    return {"terminal": bool(appr.get("terminal")), "status": appr.get("status")}


@activity.defn(name="set_run_status")
async def set_run_status(
    run_id: str, status: str, outputs: dict | None = None, error: str | None = None
) -> dict:
    """Update run lifecycle status from Temporal workflow code."""
    from .store import Store

    Store().set_run_status(run_id, status, outputs=outputs, error=error)
    return {"run_id": run_id, "status": status}


async def _reap_orphan_schedule(workflow_id: str) -> None:
    """D2 (harness-hardening): DELETE the Temporal Schedule that fired this orphan.

    An orphan schedule is one whose ``workflow_id`` no longer exists in
    ``workflows`` (the workflow was deleted / never persisted). Its cron keeps
    starting ``ScheduledRunWorkflow`` forever — each fire FK-violates
    ``runs_workflow_id_fkey`` (the live cluster saw attempt 3439) and drains the
    worker. When ``create_scheduled_run`` detects the workflow is gone it calls this
    to delete the schedule by its DETERMINISTIC id (``sched_<workflow_id>`` — the id
    ``activate_flow._create_temporal_schedule`` mints), so the NEXT fire never
    happens (self-heal: one more fire, then silence).

    Connects a client exactly like ``activate_flow._create_temporal_schedule``
    (``get_temporal_host``/``get_temporal_namespace`` from the config SoT). BEST-
    EFFORT: idempotent (``ScheduleHandle.delete()`` swallows a missing schedule —
    Context7-verified, Temporal Python SDK 1.x) and NEVER raises — a reaper failure
    must not mask the non-retryable ``WorkflowNotFound`` the caller raises. When
    Temporal is unconfigured (no host) it is a no-op.
    """
    try:
        from services.api.config import get_temporal_host, get_temporal_namespace

        host = get_temporal_host()
        if not host:
            return
        from temporalio.client import Client

        from services.runtime.perf.payload_codec import build_data_converter
        client = await Client.connect(
            host, namespace=get_temporal_namespace(),
            data_converter=build_data_converter())
        await client.get_schedule_handle(f"sched_{workflow_id}").delete()
        logger.warning(
            "reaped orphan Temporal schedule sched_%s (workflow no longer exists)", workflow_id
        )
    except Exception as exc:  # noqa: BLE001 - best-effort self-heal; never raise.
        logger.warning("orphan-schedule reap failed for %s: %s", workflow_id, exc)


@activity.defn(name="create_scheduled_run")
async def create_scheduled_run(workflow_def_id: str, default_inputs: dict | None = None) -> dict:
    """Mint a VISIBLE, tenant-stamped ``runs`` row for a scheduled/cron firing
    (MR-B / P0-2 + Hazard-1).

    A Temporal Schedule fires WITHOUT a pre-existing ``run_id`` — and ``store.create_run``
    is DB I/O that must NOT run in the deterministic workflow body. So this activity
    (DB I/O belongs here, exactly like ``record_approval_step`` / ``run_skill_spec``)
    does what the MANUAL path (``routes_runs.start_run``) does before dispatching the
    workflow:

      * resolves the run's TENANT from the parent ``workflows.tenant_id`` (the hard
        isolation boundary — a scheduled run inherits the OWNING workflow's tenant,
        never weakens it). A workflow with no tenant (legacy NULL) yields ''.
      * builds the run inputs from the schedule's stored ``default_inputs``
        (``department_scope`` / ``notify_on`` persisted on ``workflow_schedules``),
        stamping the server-authoritative ``chain`` = the resolved tenant so
        ``store.create_run`` writes ``runs.tenant_id`` from it (identical to the
        manual path, which sets ``inputs["chain"] = tenant`` before create_run).
      * calls ``store.create_run`` → the run is VISIBLE in ``list_runs`` and
        tenant-scoped, with a ``run.created`` audit row, exactly like a manual run.

    Returns ``{run_id, workflow_def_id, inputs}`` so the bootstrap workflow can start
    ``RunWorkflow`` with the CORRECT 3-arg arity ``(run_id, workflow_def_id, inputs)``.
    """
    from pathlib import Path
    from .store import Store
    from services.runtime.schedule_identity import apply_schedule_identity

    store = Store()
    # Tenant inheritance: a scheduled run belongs to the workflow's tenant. Resolve
    # it from the SoT (workflows.tenant_id); legacy NULL → '' (visible to all, the
    # same legacy semantics list_runs/_run_visible_to already apply).
    tenant_id = ""
    definition: dict[str, Any] = {}
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT tenant_id, definition_json, created_by, owner_role "
               "FROM workflows WHERE id=%s", (workflow_def_id,)
        )
    # D1b+D2: the workflow is GONE (deleted / never persisted) — an ORPHAN schedule fired this. Falling through to store.create_run below would
    # FK-violate runs_workflow_id_fkey and, under the default retry policy, storm the
    # worker forever (the live cluster saw attempt 3439). Instead: (1) REAP the orphan
    # schedule so it never fires again (self-heal), then (2) fail ONCE with a
    # non_retryable ApplicationError (non_retryable=True overrides the retry policy —
    # Context7-verified) so this firing is terminal, not a retry storm.
    if row is None:
        await _reap_orphan_schedule(workflow_def_id)
        raise ApplicationError(
            f"workflow {workflow_def_id} not found — orphan schedule reaped",
            type="WorkflowNotFound",
            non_retryable=True,
        )
    rd = dict(row)
    if row is not None:
        t = rd.get("tenant_id")
        tenant_id = t if isinstance(t, str) and t else ""
        # The definition drives WHICH fetch workers the run needs, so a tenant-level
        # service session can be resolved for them (MR-O / F-1). Parse defensively:
        # JSONB hands back a dict, a non-jsonb connection a JSON string; a missing /
        # malformed definition degrades to {} (no service-session resolution, not a
        # crash — the fetch step then fails loud at run time, which is correct).
        raw = rd.get("definition_json")
        if isinstance(raw, dict):
            definition = raw
        elif isinstance(raw, str) and raw:
            import json as _json

            try:
                parsed = _json.loads(raw)
                definition = parsed if isinstance(parsed, dict) else {}
            except (ValueError, TypeError):
                definition = {}

        from services.runtime.dataset_read_access import requires_raw_dataset_read, scheduled_actor_has_raw_dataset_access
        grant = (definition.get("_authorization_grants") or {}).get("datasets.raw_read")
        if requires_raw_dataset_read(definition) and not scheduled_actor_has_raw_dataset_access(
                grant=grant, tenant_id=tenant_id):
            raise ApplicationError(
                f"scheduled workflow {workflow_def_id} lacks datasets.raw_read authorization",
                type="DatasetRawReadForbidden", non_retryable=True,
            )

    # Seed run inputs from default_inputs + stamp the server-authoritative chain (as the
    # manual path does) and the schedule creator's identity (O-3 gate + O-5 BYOT).
    run_inputs: dict[str, Any] = dict(default_inputs or {})
    run_inputs["chain"] = tenant_id
    apply_schedule_identity(store, workflow_def_id, rd, run_inputs)

    # relative-date-inputs (RD-2): a scheduled firing resolves any relative-date
    # descriptor in default_inputs — e.g.
    #   {"from_Date": {"relative": "D-1", "format": "dd/MM/yyyy"}}
    # against the FIRING TIME in the SCHEDULE's timezone (never the server's UTC
    # clock: a D-1 at 00:30 ICT is a different calendar day than in UTC). Legal here
    # because this is an @activity.defn — a non-deterministic now() in the workflow
    # body would break Temporal determinism. Literal inputs pass through unchanged, so
    # a legacy schedule holding fixed dates is unaffected.
    from services.runtime.relative_date import is_relative_descriptor, resolve_run_inputs
    if any(is_relative_descriptor(v) for v in run_inputs.values()):
        from datetime import datetime as _dt
        from zoneinfo import ZoneInfo
        sched_tz = "Asia/Ho_Chi_Minh"
        try:
            with store._conn() as c:
                trow = store._fetchone(
                    c, "SELECT timezone FROM workflow_schedules WHERE workflow_id=%s "
                    "ORDER BY created_at DESC LIMIT 1", (workflow_def_id,))
            tz_val = dict(trow).get("timezone") if trow else None
            if isinstance(tz_val, str) and tz_val.strip():
                sched_tz = tz_val.strip()
        except Exception as exc:  # noqa: BLE001 - tz lookup best-effort; default ICT
            logger.warning("schedule tz lookup failed (wf=%s): %s — using %s",
                           workflow_def_id, exc, sched_tz)
        try:
            now_local = _dt.now(ZoneInfo(sched_tz))
        except Exception as exc:  # noqa: BLE001 - unknown tz string → default ICT
            logger.warning("bad schedule tz %r (wf=%s): %s — using Asia/Ho_Chi_Minh",
                           sched_tz, workflow_def_id, exc)
            now_local = _dt.now(ZoneInfo("Asia/Ho_Chi_Minh"))
        try:
            run_inputs = resolve_run_inputs(run_inputs, now_local)
        except ValueError as exc:
            # A malformed token is a config error that will NOT self-heal — fail this
            # firing terminally (non_retryable) instead of a retry storm, mirroring
            # the orphan-schedule guard above.
            raise ApplicationError(
                f"invalid relative-date descriptor in schedule for {workflow_def_id}: {exc}",
                type="InvalidRelativeDate", non_retryable=True)

    # MR-O / board F-1: a scheduled/Autopilot firing has NO human at run-start to bind
    # a login session, so a fetch step would fail closed ("no bound login session").
    # Resolve a TENANT-LEVEL SERVICE SESSION the owner pre-authorized once
    # (service_eligible binding, tenant-matched, non-revoked) for the fetch workers this
    # definition needs, and thread it into the SAME _session_worker_map / _run_chain seam
    # the manual path uses (routes_runs.start_run) so _read_session_state resolves it at
    # fetch time. Fail-closed + tenant-scoped: no eligible service session → the map is
    # empty and the fetch step still fails loud (surfacing the missing pre-authorization,
    # NOT a silent pass). Best-effort: a resolution error must not abort the run row —
    # the run is then minted without the map and fails loud at fetch time as before.
    try:
        from .session_preflight import service_session_bindings

        service_map = service_session_bindings(
            store,
            definition,
            tenant_id,
            workflow_id=workflow_def_id,
        )
        if service_map:
            run_inputs["_session_worker_map"] = service_map
            run_inputs["_run_chain"] = tenant_id
    except Exception as exc:  # noqa: BLE001 - service-session resolve is best-effort;
        # the run row + dispatch are what matter (a fetch step without a bound
        # session fails loud at run time, which is the correct fail-closed outcome).
        logger.warning("service-session resolve failed (wf=%s): %s", workflow_def_id, exc)

    # Use the SAME config-driven workspace root the manual path uses
    # (routes_runs.start_run → ``WORKSPACE_DIR / "temporal"``) so a scheduled run's
    # workspace cannot diverge from a manual run's when an operator overrides
    # ``AGENTOS_DATA_DIR``. Fall back to the documented default home path only if
    # the config import is unavailable (the executor recreates the dir per-step, so
    # this is best-effort either way).
    try:
        from services.api.config import WORKSPACE_DIR

        workspace = str(WORKSPACE_DIR / "temporal")
    except Exception as exc:  # noqa: BLE001 - config import is best-effort; the
        # run row + dispatch are what matter.
        logger.warning("WORKSPACE_DIR import failed, using default (%s)", exc)
        workspace = str(Path.home() / ".agentos" / "workspaces" / "temporal")
    try:
        Path(workspace).mkdir(parents=True, exist_ok=True)
    except Exception as exc:  # noqa: BLE001 - workspace dir is best-effort; the
        # run row + dispatch are what matter, and the executor recreates it per-step.
        logger.warning("scheduled-run workspace mkdir failed (%s): %s", workspace, exc)

    # MR !394 package 2B: the scheduled lane runs the SAME typed session gate the
    # interactive and Mode-B trial lanes run — HERE, before ``store.create_run`` below
    # and therefore before the DAG is dispatched. A dead or unverifiable required login
    # fails this firing loud and non-retryably (typed SESSION_EXPIRED /
    # SESSION_NOT_READY carrying the keyed ``session_outcomes`` rows) instead of minting
    # a run that dies inside a fetch/replay activity on every cron tick.
    from .session_scheduled_gate import assert_scheduled_sessions_live

    await assert_scheduled_sessions_live(
        store, definition, run_inputs,
        tenant_id=tenant_id,
        workflow_def_id=workflow_def_id,
        extra_keys=tuple(run_inputs.get("_session_worker_map") or ()),
    )

    # R-21/T-26: a scheduled firing pins per ``workflow_schedules.pin_policy``
    # (``latest_published`` default | ``pinned``); ``None`` (no schedule / nothing
    # published) lets ``create_run`` pin — this lane never mints an unpinned run.
    from .workflow_versions import resolve_pin_for_schedule
    with store._conn() as c:
        sched_version_id = resolve_pin_for_schedule(c.cursor(), workflow_def_id)
    run_id = store.create_run(
        workflow_id=workflow_def_id,
        workflow_version="",
        inputs=run_inputs,
        workspace=workspace,
        initiator="scheduler",
        workflow_version_id=sched_version_id,
    )
    # The persisted run inputs already carry the authoritative chain; thread the
    # SAME inputs into the workflow start so RunWorkflow's vars_ match the manual
    # path (which passes the corrected run_inputs into the workflow start).
    return {"run_id": run_id, "workflow_def_id": workflow_def_id, "inputs": run_inputs}


@activity.defn(name="finish_approval_step")
async def finish_approval_step(
    run_id: str, step_id: str, status: str, outputs: dict | None = None, error: str | None = None
) -> dict:
    """Finish the latest running approval step for a run."""
    from .store import Store

    store = Store()
    with store._conn() as c:  # noqa: SLF001 - workflow compatibility helper
        row = store._fetchone(  # noqa: SLF001
            c,
            "SELECT id FROM run_steps WHERE run_id=%s AND step_id=%s "
            "AND status='running' ORDER BY id DESC LIMIT 1",
            (run_id, step_id),
        )
    if not row:
        return {"run_id": run_id, "step_id": step_id, "finished": False}
    sid = row["id"]
    store.step_finished(sid, status, outputs=outputs, error=error)
    return {"run_id": run_id, "step_id": step_id, "finished": True}


def _is_deterministic_spec_error(exc: BaseException) -> bool:
    """Classify an interpreter failure as DETERMINISTIC (retry cannot fix) vs
    TRANSIENT (a network/IO blip a retry can survive) — MR-A P2.

    A deterministic failure (invalid spec, unknown op ``kind``, unresolved input
    ref, gated code-gen, a fail-closed ``fetch`` with no data, a schema/validation
    error) re-runs to the same outcome forever, so it MUST be ``non_retryable`` —
    failing fast with the typed cause is correct. But an ``ai_generated`` spec can
    carry a live ``fetch`` op (``known_kinds`` includes ``fetch``), and a genuinely
    TRANSIENT fetch failure (portal 503, network reset, DNS blip) surfaces as a
    network/IO exception — that one SHOULD retry, exactly as the registered-fetch
    path does (``_FETCH_ACTIVITIES`` retries 3× and only marks
    ``PermissionError``/``ValueError`` non-retryable). Marking such a blip
    non_retryable here would diverge an in-spec fetch from a registered fetch — a
    one-off blip the registered path survives would fail an ``ai_generated`` run.

    Returns ``True`` (→ ``non_retryable=True``) for the deterministic classes and
    their subclasses (``CodeGenNotApproved`` ⊂ ``InterpreterError``;
    ``FetchNotAvailable`` ⊂ ``OperationError`` — a pre-activation "no data" fetch is
    deterministic, NOT a transient blip). Everything else (network/IO/unknown) is
    treated as transient → retryable so the activity's ``RetryPolicy`` (default
    ``maximum_attempts=3``) applies. Never raises — a classifier hiccup defaults to
    deterministic (fail fast) so we never retry-storm on an unknown error."""
    try:
        from .specs.interpreter import InterpreterError
        from .operations.base import OperationError
    except Exception:  # noqa: BLE001 - if the modules can't import, fail fast
        return True
    deterministic = (InterpreterError, OperationError, ValueError, PermissionError)
    return isinstance(exc, deterministic)


@activity.defn(name="run_skill_spec")
async def run_skill_spec(payload: dict) -> dict:
    """Execute an ``ai_generated`` step's ``skill_spec`` on the Temporal worker
    (MR-A / P0-1).

    This is the prod counterpart of the dev executor's ``_run_ai_generated_step``:
    ALL the non-deterministic work (the interpreter, expr eval, fetch/tool calls)
    and ALL DB writes happen HERE, inside an ``@activity.defn`` — never in the
    workflow body (Temporal determinism constraint). The actual interpreter call +
    ``worker_invocations`` persistence are delegated to the SHARED
    ``specs.run_skill_spec_exec.execute_skill_spec_step``, the exact same function
    the in-process Executor calls — so prod == dev structurally (same outputs, same
    ``worker_invocations`` row the run-page Worker Work diagram reads).

    The ``run_steps`` lifecycle (``step_started``/``step_finished``) and the
    ``contributions`` row are written here to mirror the dev executor's per-step
    persistence (``_run_step`` + ``_insert_contribution``) byte-for-byte:
      * on success → step_finished("succeeded", outputs) + a contributor row;
      * on failure → step_finished("failed", error) then re-raise so the activity
        genuinely FAILS (the workflow body's except records the specific cause via
        ``_describe_failure`` — no silent green).

    ``payload`` carries ``{skill_spec, inputs, run_id, step_id, attempt, tenant_id,
    fetch}`` resolved deterministically in the workflow body.
    """
    from .store import Store
    from .specs.run_skill_spec_exec import (
        execute_skill_spec_step,
        jsonsafe_outputs,
        _compute_invocation_id,
    )

    skill_spec = payload.get("skill_spec")
    inputs = payload.get("inputs") or {}
    run_id = payload.get("run_id")
    step_id = payload.get("step_id")
    # MR-M / P2-3 (per-attempt identity). Override the payload's ``attempt`` with the
    # LIVE Temporal activity attempt (the real retry number) so the invocation_id =
    # sha256(run_id:step_id:attempt) varies per retry — each Temporal retry of this
    # activity mints a NEW worker_invocations row instead of overwriting the prior
    # attempt's. Same activity-side read as the generic worker path. Outside an
    # activity context (a direct unit call), ``activity.info()`` raises RuntimeError
    # → fall back to the payload's ``attempt`` (legacy behaviour). No determinism
    # gate: this runs INSIDE the activity, not the deterministic workflow body.
    from temporalio import activity as _activity

    try:
        attempt = _activity.info().attempt
    except RuntimeError:
        attempt = payload.get("attempt", 1)
    fetch = payload.get("fetch") or {}
    # Config-driven workspace (respects AGENTOS_DATA_DIR). The previous hardcoded
    # "/root/.agentos/workspaces/{run_id}" literal broke the DEPLOYED worker, which
    # runs NON-ROOT (pooluser) and cannot write /root — a real "works as root in
    # tests, unusable in the deployed cluster" bug surfaced by a real file-based run.
    from services.api.config import WORKSPACE_DIR

    workspace = payload.get("workspace") or (str(WORKSPACE_DIR / run_id) if run_id else None)

    store = Store()
    # Resolve the run's tenant HERE (DB I/O belongs in the activity, not the
    # deterministic workflow body) — mirrors the dev executor's _resolve_run_tenant
    # so the worker_invocations row is stamped identically on both engines.
    tenant_id = payload.get("tenant_id")
    if tenant_id is None and run_id:
        try:
            run = store.get_run(run_id)
            if isinstance(run, dict):
                t = run.get("tenant_id")
                tenant_id = t if isinstance(t, str) and t else None
        except Exception as exc:  # noqa: BLE001 - tenant stamp is best-effort
            logger.warning("tenant lookup failed for run %s: %s", run_id, exc)
    sid = None
    if run_id:
        try:
            sid = store.step_started(run_id, step_id, "ai_generated")
        except Exception as exc:  # noqa: BLE001 - step row is for display; the
            # interpreter result below is authoritative.
            logger.warning("step_started failed (run=%s step=%s): %s", run_id, step_id, exc)
    try:
        # Browser-download wiring: replay any TAUGHT browser-recording fetch op in this
        # spec → download the real file → parse to a DataFrame → fetch_data, so the
        # interpreter's fetch op returns the freshly-downloaded data (no user upload).
        # No-op unless the spec has a recording-backed fetch with a real recording_id.
        from .activities.recording_fetch import resolve_browser_recording_fetch_data

        fetch = await resolve_browser_recording_fetch_data(
            skill_spec, fetch, run_id=run_id, task_id=step_id, inputs=inputs, store=store
        )
        # Price-intel wiring (W5 T-5.1, correction ④): crawl any competitor-price
        # fetch op (access_method=fetch_competitor_prices) through the crawler
        # connector (mock while price_crawler_live is OFF) and thread the rows into
        # fetch_data, so An Dò Giá's fetch op returns live/mock crawl data instead
        # of failing closed. No-op unless the spec carries such a fetch op.
        from .activities.price import resolve_price_fetch_data
        fetch = await resolve_price_fetch_data(
            skill_spec, fetch, run_id=run_id, task_id=step_id, inputs=inputs, store=store
        )
        # API-fetch wiring: run any source="api" fetch op (SSRF-guarded httpx + vault auth)
        # and thread the parsed rows into fetch_data, so the interpreter's fetch op returns
        # the API data instead of failing closed. No-op unless the spec has an api fetch op.
        from .activities.api_fetch import resolve_api_fetch_data

        fetch = await resolve_api_fetch_data(
            skill_spec,
            fetch,
            run_id=run_id,
            task_id=step_id,
            inputs=inputs,
            store=store, tenant_id=tenant_id)
        from .activities.document_fetch import resolve_document_fetch_data
        fetch = await resolve_document_fetch_data(skill_spec, fetch, run_id=run_id,
                                                  task_id=step_id, inputs=inputs, store=store)
        # Generic live-capability wiring: resolve any source="live" fetch op via the
        # GENERIC registry (live_capabilities) — invoke the bound activity, thread its
        # rows into fetch_data. Wired AFTER resolve_price_fetch_data so the dedicated
        # price resolver owns its op first (the generic resolver then SKIPS price, whose
        # capability is generic_resolvable=False — double-resolution avoided). No-op
        # unless the spec carries a generically-resolvable live op.
        from .activities.live_resolver import resolve_live_fetch_data

        fetch = await resolve_live_fetch_data(
            skill_spec,
            fetch,
            run_id=run_id,
            task_id=step_id,
            inputs=inputs,
            store=store,
            tenant_id=tenant_id,
        )
        outputs = await execute_skill_spec_step(
            skill_spec,
            inputs,
            run_id=run_id,
            step_id=step_id,
            store=store,
            attempt=attempt,
            workspace=workspace,
            tenant_id=tenant_id,
            fetch=fetch,
        )
    except Exception as exc:
        if sid is not None:
            try:
                store.step_finished(sid, "failed", error=str(exc))
            except Exception as exc2:  # noqa: BLE001 - the raise is authoritative
                logger.warning("step_finished(failed) write failed (sid=%s): %s", sid, exc2)
        # Surface as a TYPED failure carrying the inner error class so the workflow
        # body's except maps it to a specific run.error via ``_describe_failure``
        # instead of the opaque "Activity task failed". The retry disposition is
        # split (MR-A P2): a DETERMINISTIC interpreter failure (invalid spec /
        # unknown op kind / unresolved ref / gated code-gen / fail-closed fetch /
        # validation) is ``non_retryable`` (a retry re-runs to the same outcome);
        # a TRANSIENT failure (an in-spec live ``fetch`` hitting a portal 503 /
        # network blip) is left retryable so the activity's RetryPolicy
        # (maximum_attempts=3) applies — parity with the registered-fetch path,
        # which retries transient fetches and only marks ValueError/PermissionError
        # non-retryable.
        from temporalio.exceptions import ApplicationError

        raise ApplicationError(
            str(exc), type=type(exc).__name__, non_retryable=_is_deterministic_spec_error(exc)
        ) from exc

    # Coerce to a JSON-serializable form for the Temporal boundary (the activity
    # return is serialized by the data converter; DataFrames → records). The dev
    # engine keeps the live objects in vars_; this is the only engine-boundary
    # difference (serialization), not a logic divergence.
    # Spill large tabular outputs to a TableRef here (run_id/step_id present) so the
    # 516MB-class frame crosses the activity boundary as a kilobyte handle, not as
    # exploded records (perf.table_transport). The downstream step's interpreter
    # resolves the ref back to a frame. Runs activity-side → determinism preserved.
    safe_outputs = (
        jsonsafe_outputs(outputs, run_id=run_id, step_id=step_id)
        if isinstance(outputs, dict)
        else {}
    )
    # Extract the per-op trace (it rode out under "_trace") into the step's LOG
    # record and REMOVE it from outputs so the blackboard (vars_) + output_ref stay
    # the real result. Persist the RESOLVED inputs (the ${ref} values this activity
    # already received = upstream workers' outputs) so the per-step record is
    # cohesive: {inputs, outputs, log} in one run_steps row. Determinism-safe — this
    # is the same activity layer that already writes outputs_json.
    step_log = safe_outputs.pop("_trace", None) if isinstance(safe_outputs, dict) else None
    if sid is not None:
        try:
            store.step_finished(
                sid,
                "succeeded",
                outputs=safe_outputs,
                inputs=jsonsafe_outputs(inputs) if inputs else None,
                log=step_log,
            )
        except Exception as exc:  # noqa: BLE001 - display row, non-fatal
            logger.warning("step_finished(succeeded) write failed (sid=%s): %s", sid, exc)
    # Contribution row — mirrors the dev executor's generic _insert_contribution
    # (same invocation_id formula, same find_by_activity → workflow_runtime
    # fallback, role "contributor") so the accountability chain is identical.
    if run_id:
        try:
            from .workers.registry import worker_registry

            skill_spec_obj = worker_registry.find_by_activity(step_id)
            contrib_worker_id = skill_spec_obj.worker_id if skill_spec_obj else "workflow_runtime"
            invocation_id = _compute_invocation_id(run_id, step_id, attempt)
            with store._conn() as c:
                store._exec(
                    c,
                    "INSERT INTO contributions "
                    "(run_id, step_id, invocation_id, worker_id, role, action, decided_at, tenant_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id,
                        step_id,
                        invocation_id,
                        contrib_worker_id,
                        "contributor",
                        step_id,
                        store._now(),
                        tenant_id,
                    ),
                )
        except Exception as exc:  # noqa: BLE001 - contribution is audit metadata
            logger.warning("contribution insert failed (run=%s step=%s): %s", run_id, step_id, exc)
    return safe_outputs


def _activity_timeout(activity_name: str = "") -> timedelta:
    if activity_name in _BI_FETCH_ACTIVITIES:
        return timedelta(hours=2)
    if activity_name in _CQT_FETCH_ACTIVITIES:
        return timedelta(hours=1)
    if activity_name in _FETCH_ACTIVITIES:
        return timedelta(minutes=30)
    # Default covers data-processing activities (transform/detect/reconcile/report)
    # which are single-shot CPU work over REAL-volume frames (e.g. a 173k-row BI
    # export reconciled against ~10k CQT invoices takes minutes). 10min was too
    # tight for production data and timed the run out; 30min gives real headroom.
    return timedelta(minutes=30)


def _heartbeat_timeout(activity_name: str = "") -> timedelta:
    if activity_name in _BI_FETCH_ACTIVITIES:
        return timedelta(minutes=90)
    if activity_name in _FETCH_ACTIVITIES:
        return timedelta(minutes=10)
    # The data-processing activities run a single _to_thread CPU op and do NOT
    # heartbeat, so a 30s heartbeat timeout KILLED a multi-minute real-volume
    # transform/reconcile (the activity was healthy, just busy). Use a generous
    # heartbeat window matching the start_to_close budget so a non-heartbeating
    # CPU activity isn't reaped mid-compute; a genuinely hung one still fails by
    # start_to_close.
    return timedelta(minutes=15)


# ── R1 (UC10-succeed hardening): defensive arity shim for legacy orphan firings ──
# Root cause (live: 20 stuck ``RunWorkflow`` executions, started 2026-06-11): the
# OLD activate_flow Schedule started ``RunWorkflow`` with ``args=[payload]`` (ONE
# dict) against the real 3-arg ``run(self, run_id, workflow_def_id, inputs)``. With
# no defaults, Python raised ``TypeError: RunWorkflow.run() missing 2 required
# positional arguments`` BEFORE the body — a WORKFLOW-*TASK* failure, and workflow
# tasks have NO max-attempts, so Temporal retried it FOREVER (churning the worker).
#
# Fix: give the 2nd/3rd params a module-level SENTINEL default so a legacy 1-arg
# firing binds cleanly (no TypeError) and reaches the body, where the guard below
# converts it into a TERMINAL non-retryable workflow FAILURE (an ApplicationError
# from @workflow.run fails the EXECUTION, not the task → no infinite retry).
_ARITY_SENTINEL: object = object()


def _is_legacy_arity(run_id: Any, workflow_def_id: Any, inputs: Any) -> bool:
    """True iff this firing is the LEGACY single-dict orphan shape, NOT a valid
    3-arg ``RunWorkflow`` start.

    Pure + deterministic (reads only its args, no I/O / clock / random, issues NO
    workflow commands) → safe to call from the deterministic workflow body, and
    unit-testable WITHOUT a Temporal server. A VALID call
    (``run_id:str``, ``workflow_def_id`` set, ``inputs`` set) returns False; the
    legacy ``args=[{...}]`` firing (run_id := the dict, the other two missing →
    sentinel) returns True via ANY of the three independent checks.
    """
    return (
        workflow_def_id is _ARITY_SENTINEL
        or inputs is _ARITY_SENTINEL
        or not isinstance(run_id, str)
    )


@workflow.defn
class RunWorkflow:
    def __init__(self) -> None:
        self._approved: dict[str, bool] = {}
        self._approval_payload: dict[str, dict] = {}
        self._signal_seq: dict[str, int] = {}

    @workflow.signal
    def approve(self, payload: dict) -> None:
        approval_id = payload.get("approval_id", "")
        self._approval_payload[approval_id] = payload
        # A monotonically increasing counter per approval — each signal bumps it so
        # the governed wait loop can detect "a new signal arrived, re-check the
        # store for terminal" (a partial approve must re-arm the wait, not resume).
        self._approved[approval_id] = True
        self._signal_seq[approval_id] = self._signal_seq.get(approval_id, 0) + 1

    async def _await_terminal(self, appr_id: str) -> str:
        """Block until the STORE reports the approval terminal; return its final
        status (``approved``/``rejected``).

        The store (``decide_approval``) is the single source of terminal truth.
        The API only signals the workflow on a TERMINAL decision, so in practice
        the first signal already corresponds to terminal — but we still CONFIRM
        with the store (defense-in-depth: a stray/partial signal must not resume
        the run). On a non-terminal signal we re-arm and keep waiting, so a run can
        never resume before quorum (no premature resume) and, because every
        terminal decision sends exactly one signal, never hangs after quorum (no
        deadlock)."""
        seen = 0
        while True:
            await workflow.wait_condition(lambda: self._signal_seq.get(appr_id, 0) > seen)
            seen = self._signal_seq.get(appr_id, 0)
            res = await workflow.execute_activity(
                "approval_is_terminal",
                args=[appr_id],
                start_to_close_timeout=timedelta(seconds=30),
            )
            if res.get("terminal"):
                return res.get("status") or "approved"
            # Partial approve (k<N): re-arm and keep awaiting the next signal.

    async def _pre_action_gate(
        self,
        step: dict,
        vars_: dict,
        outputs: dict,
        *,
        run_id: str,
        inputs: dict,
    ) -> str | None:
        """W6 / OQ-3 pre_action gate. For a step the build stamped
        ``risky_action=True`` (e.g. An Đăng Bài ``publish.post``, An Long
        ``resubmit.einvoice``), EMIT the ``worker.pre_action`` audit (production
        writer) and BLOCK the action unless a human approval cleared the run — BEFORE
        the side-effecting activity is dispatched.

        Returns ``None`` when the step is NOT risky or is cleared (caller proceeds to
        dispatch the action), or the control signal ``"return"`` when BLOCKED (the
        gate already recorded the run terminal; the caller must NOT dispatch the
        action). All policy/DB work happens inside the ``emit_pre_action_audit``
        activity (determinism); the body only branches on its verdict.

        Gated by ``workflow.patched('pre-action-audit-v1')`` at the call site so an
        in-flight workflow recorded BEFORE this deploy replays its ORIGINAL command
        stream (no extra activity) deterministically."""
        step_id = step["id"]
        # Resolve the step's declared identity for the gate. ``config.skill_spec``
        # carries the bound worker (ai_generated path); the generic path carries a
        # ``capability``. Pure dict reads — deterministic.
        skill_spec = (step.get("config") or {}).get("skill_spec") or {}
        verdict = await workflow.execute_activity(
            "emit_pre_action_audit",
            {
                "run_id": run_id,
                "step_id": step_id,
                "capability": step.get("capability") or "",
                "worker_id": skill_spec.get("skill_id") or "",
                "action": step.get("action") or step.get("activity") or step_id,
            },
            start_to_close_timeout=timedelta(seconds=30),
        )
        if not verdict.get("blocked"):
            return None  # not risky, or pre_action-cleared → proceed to the action.

        # BLOCKED: the risky action must NOT run. Record the run terminal with a
        # specific reason (parity with the governance reject branch: 'succeeded' +
        # a ``rejected_step`` marker, NOT 'failed' — a missing approval is a HITL
        # outcome, not an engine error). The protected action is never dispatched.
        vars_[step_id] = {
            "status": "blocked",
            "effect": "pre_action_block",
            "reason": verdict.get("reason", ""),
        }
        outputs[step_id] = vars_[step_id]
        await workflow.execute_activity(
            "set_run_status",
            args=[run_id, "succeeded", {"rejected_step": step_id, "reason": "pre_action_block"}],
            start_to_close_timeout=timedelta(seconds=30),
        )
        return "return"

    async def _execute_step(
        self,
        step: dict,
        vars_: dict[str, Any],
        outputs: dict[str, Any],
        *,
        run_id: str,
        inputs: dict,
        guard: "Any",
        fail_loud_refs: bool,
        route_fetch: bool,
        fetch_task_queue: str,
    ) -> str:
        """Execute ONE step, mutating ``vars_``/``outputs`` in place; return a
        control signal (``"continue"`` / ``"break"`` / ``"return"``).

        MR-N / P1-3: this is the SINGLE per-step dispatcher shared by BOTH the
        legacy linear loop (the ``else`` of ``intra-run-parallel-frontier-v1``,
        which preserves today's command stream byte-for-byte) AND the new gated
        frontier scheduler. The branch bodies are MOVED here verbatim from the old
        inline loop — moving an ``execute_activity`` call into a helper does NOT
        change Temporal's recorded command stream (the SDK records the command, not
        the Python call frame), so the recorded fixture still replays via the legacy
        loop deterministically.

        Signals (the caller maps them onto loop control):
          * ``"continue"`` — step done, proceed to the next.
          * ``"break"``    — stop the run (an approval was rejected); the caller
                             falls through to the terminal ``set_run_status`` +
                             return (exact legacy semantics).
          * ``"return"``   — the step already wrote the terminal run status (a
                             governance reject); the caller returns ``outputs``
                             immediately WITHOUT a second ``set_run_status``.
        """
        step_id = step["id"]
        step_type = step["type"]
        if step_type == "approval":
            guard_expr = step.get("guard")  # TD-0159 fail-closed in ``_barrier_skip``
            auto_skip = _barrier_skip(guard_expr, vars_, guard) if guard_expr else True
            role = step.get("approver_role") or step.get("role", "approver")
            payload = _resolve(step.get("payload", {}), vars_)
            summary = payload.get("summary") or step.get("summary", f"Approve {step_id}")

            # Governance-policy enforcement (Temporal). Gated by
            # workflow.patched so in-flight workflows recorded BEFORE this
            # change replay against the legacy path (determinism). New
            # workflows take the governed path: resolve amount_expr
            # deterministically here, then let the activity evaluate the
            # shared policy + create with required_approvers/escalated.
            if workflow.patched("governance-policy-quorum-v1"):
                amount = _resolve_amount(step.get("amount_expr"), vars_)
                rec = await workflow.execute_activity(
                    "record_governed_approval_step",
                    args=[run_id, step_id, role, summary, auto_skip, amount, payload],
                    start_to_close_timeout=timedelta(seconds=30),
                )
                appr_id = rec["approval_id"]
                if rec.get("auto_skip"):
                    vars_[step_id] = {"status": "auto_approved"}
                    outputs[step_id] = vars_[step_id]
                    return "continue"
                if rec.get("auto_approved"):
                    # Policy auto-approved below threshold (terminal already);
                    # dispatch on_approve without awaiting a human.
                    decision = {"status": "approved", "decided_by": "system:policy"}
                else:
                    await workflow.execute_activity(
                        "set_run_status",
                        args=[run_id, "awaiting_approval"],
                        start_to_close_timeout=timedelta(seconds=30),
                    )
                    # Resume ONLY when the store reports TERMINAL (quorum
                    # met or rejected). Each approve signal flips
                    # _approved; we then confirm terminal with the store
                    # (single source of truth) and keep waiting on a
                    # partial (k<N) approve.
                    terminal_status = await self._await_terminal(appr_id)
                    await workflow.execute_activity(
                        "set_run_status",
                        args=[run_id, "running"],
                        start_to_close_timeout=timedelta(seconds=30),
                    )
                    decision = {
                        "status": terminal_status,
                        **self._approval_payload.get(appr_id, {}),
                    }
                    decision["status"] = terminal_status
                if decision.get("status") == "approved" and step.get("on_approve"):
                    on = step["on_approve"]
                    resolved = _resolve(on.get("inputs", {}), vars_)
                    resolved.setdefault("_run_id", run_id)
                    resolved.setdefault("_inputs", inputs)
                    resolved.setdefault("_approval_id", appr_id)
                    resolved.setdefault("_approval_decision", decision)
                    # MR-E (P0) RISK GATING ON THE on_approve DISPATCH. The
                    # roster's ONLY risky_action worker (api_einvoice_resubmit,
                    # capability resubmit.einvoice, activity resubmit_invoices)
                    # is dispatched HERE. Without threading the declared
                    # capability the worker falls back to workflow_runtime
                    # (risk=normal) → WorkerRuntime.invoke's policy gate +
                    # _enforce_risky_preconditions NEVER run for the live
                    # CQT-portal POST. Thread it so the worker binds the REAL
                    # risky_action spec and the gate fires (the human approval
                    # above resolves the require_human precondition; a deny
                    # policy still blocks). Deterministic: pure dict
                    # substitution, no I/O (identical to the generic branch).
                    if on.get("capability"):
                        resolved.setdefault("_capability", on["capability"])
                    # W6 / OQ-3 — EMIT the ``worker.pre_action`` audit BEFORE the
                    # on_approve dispatch. This is the An Long LIVE path (the
                    # roster's risky_action resubmit is dispatched HERE, not as a
                    # standalone generic/ai_generated step, so neither W6 gate
                    # above fires for it). The worker-side
                    # _enforce_risky_preconditions REQUIRES the audit row — with
                    # no writer the dispatch dead-blocks even after the human
                    # approval. The just-granted approval clears the gate
                    # (blocked is a defensive impossibility here); a non-risky
                    # capability no-ops inside the activity. Same
                    # workflow.patched gate as the other emit sites so an
                    # in-flight pre-deploy run replays its original commands.
                    if on.get("capability") and workflow.patched("pre-action-audit-v1"):
                        ctl = await self._pre_action_gate(
                            {
                                "id": step_id,
                                "capability": on["capability"],
                                "activity": on.get("activity"),
                                "config": {},
                            },
                            vars_,
                            outputs,
                            run_id=run_id,
                            inputs=inputs,
                        )
                        if ctl is not None:
                            return ctl
                    res = await workflow.execute_activity(
                        on["activity"],
                        resolved,
                        start_to_close_timeout=_activity_timeout(),
                    )
                    vars_[step_id] = {"status": "approved", "result": res}
                    outputs[step_id] = vars_[step_id]
                    await workflow.execute_activity(
                        "finish_approval_step",
                        args=[run_id, step_id, "succeeded", vars_[step_id]],
                        start_to_close_timeout=timedelta(seconds=30),
                    )
                    return "continue"
                vars_[step_id] = {"status": decision.get("status", "rejected")}
                outputs[step_id] = vars_[step_id]
                await workflow.execute_activity(
                    "finish_approval_step",
                    args=[run_id, step_id, "succeeded", vars_[step_id]],
                    start_to_close_timeout=timedelta(seconds=30),
                )
                if decision.get("status") != "approved":
                    return "break"
                return "continue"

            # ── Legacy path (pre-patch; preserved verbatim for replay) ──
            rec = await workflow.execute_activity(
                "record_approval_step",
                args=[run_id, step_id, role, summary, auto_skip],
                start_to_close_timeout=timedelta(seconds=30),
            )
            if auto_skip:
                vars_[step_id] = {"status": "auto_approved"}
                outputs[step_id] = vars_[step_id]
                return "continue"

            await workflow.execute_activity(
                "set_run_status",
                args=[run_id, "awaiting_approval"],
                start_to_close_timeout=timedelta(seconds=30),
            )
            appr_id = rec["approval_id"]
            await workflow.wait_condition(lambda: self._approved.get(appr_id, False))
            await workflow.execute_activity(
                "set_run_status",
                args=[run_id, "running"],
                start_to_close_timeout=timedelta(seconds=30),
            )
            decision = self._approval_payload.get(appr_id, {})
            if decision.get("status") == "approved" and step.get("on_approve"):
                on = step["on_approve"]
                resolved = _resolve(on.get("inputs", {}), vars_)
                resolved.setdefault("_run_id", run_id)
                resolved.setdefault("_inputs", inputs)
                resolved.setdefault("_approval_id", appr_id)
                resolved.setdefault("_approval_decision", decision)
                # MR-E (P0): same risk-gating wiring as the governed branch —
                # thread the on_approve capability so a risky_action side
                # effect dispatched on the legacy replay path is also gated.
                if on.get("capability"):
                    resolved.setdefault("_capability", on["capability"])
                res = await workflow.execute_activity(
                    on["activity"],
                    resolved,
                    start_to_close_timeout=_activity_timeout(),
                )
                vars_[step_id] = {"status": "approved", "result": res}
                outputs[step_id] = vars_[step_id]
                await workflow.execute_activity(
                    "finish_approval_step",
                    args=[run_id, step_id, "succeeded", vars_[step_id]],
                    start_to_close_timeout=timedelta(seconds=30),
                )
                return "continue"
            else:
                vars_[step_id] = {"status": "rejected"}
                outputs[step_id] = vars_[step_id]
                await workflow.execute_activity(
                    "finish_approval_step",
                    args=[run_id, step_id, "succeeded", vars_[step_id]],
                    start_to_close_timeout=timedelta(seconds=30),
                )
                return "break"
        elif step_type == "ai_generated":
            # P0-1: an AI-authored team node. The dev Executor runs the
            # spec through the interpreter; the prod Temporal engine used to
            # fall through to the generic branch and dispatch an activity
            # named after the bare node id (unregistered) → "Activity task
            # failed". Now it runs through the dedicated ``run_skill_spec``
            # activity, which calls the SAME shared executor as dev (parity).
            #
            # Guard check (mirrors the generic branch + the dev executor).
            guard_expr = step.get("guard")
            if guard_expr and not guard(guard_expr, vars_):
                vars_[step_id] = {"skipped": True, "guard": guard_expr}
                outputs[step_id] = vars_[step_id]
                return "continue"

            # W6 / OQ-3 pre_action gate. The ai_generated (interpreter) path does NOT
            # go through WorkerRuntime.invoke, so its risky_action precondition chain
            # would NEVER fire — a risky publish spec composed as an ai_generated step
            # could act UN-gated. Emit the worker.pre_action audit + BLOCK unless
            # approved BEFORE dispatching the interpreter. Gated by workflow.patched
            # so a pre-deploy in-flight run replays without the extra command.
            if step.get("risky_action") and workflow.patched("pre-action-audit-v1"):
                ctl = await self._pre_action_gate(
                    step, vars_, outputs, run_id=run_id, inputs=inputs
                )
                if ctl is not None:
                    return ctl

            # Resolve inputs DETERMINISTICALLY in the workflow body (pure
            # string/dict substitution over vars_) — the actual interpreter
            # work + all DB writes happen INSIDE the activity (determinism).
            resolved = _resolve(step.get("inputs", {}), vars_, fail_loud=fail_loud_refs)
            # Thread the FULL run inputs under ``_inputs`` (parity with the
            # generic activity branch, workflow.py:_inputs setdefault). The
            # run-start binding keys (``_session_worker_map`` / ``_run_chain``,
            # injected by start_run) live ONLY in the run-level inputs, not in
            # this step's data-flow wired inputs. Without this, the activity's
            # browser-recording run-path wiring
            # (``resolve_browser_recording_fetch_data`` →
            # ``_resolve_session_worker_map``) finds no bound session and a
            # TAUGHT recording fetch fails closed on EVERY run — i.e. the
            # browser-download feature would be dead on the Temporal engine.
            # Deterministic: pure dict substitution, no I/O.
            resolved.setdefault("_inputs", inputs)
            skill_spec = (step.get("config") or {}).get("skill_spec")
            fetch = (step.get("config") or {}).get("fetch") or {}
            worker_retry = step.get("retry_policy")
            # MR-N / P1-9 (fetch-queue routing). Gated by ``route_fetch``
            # (workflow.patched 'fetch-queue-routing-v1', decided once per run).
            # A FETCH step is routed to the dedicated fetch queue (name frozen
            # onto the loaded def by the load_workflow_def activity); '' → None →
            # the default queue (today's behaviour). A pre-patch in-flight run has
            # route_fetch=False → no task_queue kwarg → identical recorded command.
            target_q = (
                (fetch_task_queue or None) if (route_fetch and _is_fetch_step(step)) else None
            )
            result = await workflow.execute_activity(
                "run_skill_spec",
                {
                    "skill_spec": skill_spec,
                    "inputs": resolved,
                    "run_id": run_id,
                    "step_id": step_id,
                    "attempt": 1,
                    # tenant resolved inside the activity (DB I/O), so the
                    # workflow body stays deterministic.
                    "fetch": fetch,
                },
                task_queue=target_q,
                start_to_close_timeout=_activity_timeout(),
                heartbeat_timeout=_heartbeat_timeout(),
                retry_policy=_retry_policy_for("run_skill_spec", worker_retry),
            )
            # Merge EXACTLY like the generic branch: bind the step output +
            # flatten its dict keys into vars_ for downstream ${name} refs.
            if isinstance(result, dict):
                vars_[step_id] = result
                for k, v in result.items():
                    vars_.setdefault(k, v)
            outputs[step_id] = result
            return "continue"
        elif step_type == "noop":
            # P1-4: a graph node with no executable spec. The dev Executor
            # short-circuits it (no activity); on Temporal it used to fall to
            # the generic branch and try to dispatch an activity named after
            # the bare node id → "Activity task failed". Mirror the dev
            # executor's guard-false skip: mark skipped, record nothing on
            # the worker, continue. No activity is dispatched.
            vars_[step_id] = {"skipped": True}
            outputs[step_id] = vars_[step_id]
            return "continue"
        elif step_type == "governance_gate" and workflow.patched("governance-gate-enforce-v1"):
            # MR-H (Hazard-3): the Temporal engine ENFORCES a
            # governance_gate at PARITY with the dev Executor
            # (executor_governance.handle_governance_gate). Previously a
            # governance_gate step fell through to the generic branch →
            # dispatched ``policy_evaluate`` which only RECORDED the
            # decision; the run proceeded REGARDLESS of effect=deny/escalate
            # (safety relied on a following approval step). Now the gate is
            # self-enforcing.
            #
            # Determinism: ALL policy evaluation + DB writes happen INSIDE
            # the ``governance_decide`` activity; the workflow body only
            # branches on the returned ``effect`` and (on escalate) reuses
            # the SAME governed approval-create + ``_await_terminal``
            # machinery the approval branch uses. Gated by
            # workflow.patched so in-flight workflows recorded BEFORE this
            # change replay against the legacy (pre-branch) path.
            #
            # Guard check (mirrors the generic + ai_generated branches and
            # the dev executor's governance_gate guard-skip): a guard-false
            # gate is SKIPPED, NOT escalated — so a templated ``guard`` on a
            # gate (e.g. finance.tax_reconciliation.v2's
            # ``governance_gate_resubmit`` guard ``logic_result.total_flagged
            # > 0``) is HONORED at parity with the dev engine. The skip adds
            # NO activity command (continue before governance_decide), so the
            # command sequence for a guard-TRUE gate is unchanged; it sits
            # INSIDE the patched block so a pre-patch in-flight gate (which
            # fell through to the generic branch — which also guard-skips)
            # replays identically.
            guard_expr = step.get("guard")  # TD-0159 fail-closed in ``_barrier_skip``
            if guard_expr and _barrier_skip(guard_expr, vars_, guard):
                vars_[step_id] = {"skipped": True, "guard": guard_expr}
                outputs[step_id] = vars_[step_id]
                return "continue"

            decision = await workflow.execute_activity(
                "governance_decide",
                {
                    "run_id": run_id,
                    "step_id": step_id,
                    "policy": step.get("policy") or "",
                    "action": step.get("action") or "",
                    # Resolve the gate's declared inputs deterministically
                    # in the workflow body — pure dict substitution over
                    # vars_ — so the activity gets the same context the dev
                    # gate passes (ctx.vars). DB/DSL work stays in the
                    # activity.
                    "policy_context": _resolve(step.get("inputs", {}), vars_),
                },
                start_to_close_timeout=timedelta(seconds=30),
            )
            effect = decision.get("effect")
            vars_[step_id] = decision
            outputs[step_id] = decision
            for k, v in decision.items():
                vars_.setdefault(k, v)

            if effect == "deny":
                # Fail-CLOSED BLOCK: the protected downstream step MUST NOT
                # run. Raise a typed, non-retryable error → the run records
                # FAILED with a specific reason via the body's except
                # (_describe_failure → "GOVERNANCE_DENIED: …"). Parity with
                # the dev engine raising GovernanceDenied.
                raise ApplicationError(
                    f"GOVERNANCE_DENIED: policy {step.get('policy')} "
                    f"denied {step.get('action')} — "
                    f"{decision.get('reason', '')}".strip(),
                    type="GOVERNANCE_DENIED",
                    non_retryable=True,
                )

            if effect in ("escalate", "require_human"):
                # ESCALATE: create a governed approval + AWAITING_APPROVAL +
                # await the approve signal, REUSING the exact machinery the
                # approval branch uses (record_governed_approval_step +
                # _await_terminal). Proceed only on approve; a terminal
                # reject BLOCKS (return — the protected step never runs).
                role = decision.get("accountable_role") or "finance.tax_lead"
                amount = _resolve_amount(step.get("amount_expr"), vars_)
                gov_payload = {
                    "_governance_gate": True,
                    "summary": (
                        f"Policy {step.get('policy')} → escalate. Người duyệt ({role}) cần duyệt"
                    ),
                    "policy_name": decision.get("policy_name", ""),
                    "policy_version": decision.get("policy_version", ""),
                    "effect": "escalate",
                    "reason": decision.get("reason", ""),
                }
                rec = await workflow.execute_activity(
                    "record_governed_approval_step",
                    args=[
                        run_id,
                        step_id,
                        role,
                        gov_payload["summary"],
                        False,
                        amount,
                        gov_payload,
                    ],
                    start_to_close_timeout=timedelta(seconds=30),
                )
                appr_id = rec["approval_id"]
                if rec.get("auto_approved"):
                    # Platform policy auto-approved below threshold
                    # (terminal already) — proceed without a human wait.
                    terminal_status = "approved"
                else:
                    await workflow.execute_activity(
                        "set_run_status",
                        args=[run_id, "awaiting_approval"],
                        start_to_close_timeout=timedelta(seconds=30),
                    )
                    terminal_status = await self._await_terminal(appr_id)
                    await workflow.execute_activity(
                        "set_run_status",
                        args=[run_id, "running"],
                        start_to_close_timeout=timedelta(seconds=30),
                    )
                vars_[step_id] = {
                    "effect": "escalate",
                    "status": terminal_status,
                    "approval_id": appr_id,
                }
                outputs[step_id] = vars_[step_id]
                if terminal_status != "approved":
                    # Terminal reject blocks the protected action: end the
                    # run here (rejected), do NOT run the downstream step.
                    await workflow.execute_activity(
                        "set_run_status",
                        args=[
                            run_id,
                            "succeeded",
                            {"rejected_step": step_id, "reason": "governance_rejected"},
                        ],
                        start_to_close_timeout=timedelta(seconds=30),
                    )
                    return "return"
                return "continue"

            # effect == "allow" (or any cleared verdict): proceed.
            return "continue"
        else:
            activity_name = step.get("activity") or step_id
            # Guard check
            guard_expr = step.get("guard")
            if guard_expr and not guard(guard_expr, vars_):
                vars_[step_id] = {"skipped": True, "guard": guard_expr}
                outputs[step_id] = vars_[step_id]
                return "continue"

            # W6 / OQ-3 pre_action gate (generic activity path). A risky_action step
            # dispatched as a plain activity DOES reach WorkerRuntime._enforce_risky_
            # preconditions on the worker — but that gate BLOCKS on a MISSING
            # pre_action audit, and nothing emitted it (OQ-3). Emit it here (the
            # production writer) + BLOCK unless approved BEFORE dispatch, so an
            # approved risky action clears the worker-side precondition and an
            # un-approved one is stopped before any side effect. Same workflow.patched
            # gate as the ai_generated branch for in-flight replay determinism.
            if step.get("risky_action") and workflow.patched("pre-action-audit-v1"):
                ctl = await self._pre_action_gate(
                    step, vars_, outputs, run_id=run_id, inputs=inputs
                )
                if ctl is not None:
                    return ctl

            # MR-M / P3-3 (CONSERVATIVE): the generic action/transform branch
            # is NOT fail-loud — shipped hand-written templates pass
            # conditionally-absent either/or refs into merge steps on purpose
            # (one side is legitimately None per run-mode). Fail-loud is
            # scoped to the ``ai_generated`` (LLM-composed) branch only, where
            # a hallucinated ${ref} is the real silent-corruption hazard.
            resolved = _resolve(step.get("inputs", {}), vars_)
            resolved.setdefault("_run_id", run_id)
            resolved.setdefault("_inputs", inputs)
            resolved.setdefault("_step_config", step.get("config") or {})
            resolved.setdefault("_tenant_id", vars_.get("chain"))
            # MR-M / P2-1 (per-node identity). Thread the step id through as
            # ``_task_id`` so the worker keys the WorkerContext.task_id (and
            # thus the invocation_id = sha256(run_id:step_id:attempt)) on the
            # REAL node — not the activity NAME, which collides when two nodes
            # share one activity (every such node would overwrite ONE
            # worker_invocations row). This MUTATES the activity-input payload →
            # it changes the recorded activity args, so it MUST be gated behind
            # workflow.patched: a pre-patch in-flight workflow replays its
            # ORIGINAL payload (no _task_id) deterministically, while new runs
            # carry the per-node id. The worker falls back to the activity name
            # when _task_id is absent (legacy path), so the omission is safe.
            if workflow.patched("per-node-invocation-id-v1"):
                resolved.setdefault("_task_id", step_id)
            # MR-E (P1-1) RISK GATING WIRING. The worker resolves the worker
            # (and thus its risk_level) by ``_capability`` first, then by
            # ``find_by_activity(name)``. A step's activity name (e.g.
            # ``fetch_cqt_sources``) is NOT the capability name (``fetch.cqt``),
            # so WITHOUT this the worker falls all the way back to
            # ``workflow_runtime`` (risk=normal) and the policy gate in
            # WorkerRuntime.invoke NEVER fires for a sensitive/risky_action
            # worker — risk gating was DEAD. Thread the step's declared
            # ``capability`` through so the worker binds the REAL spec and
            # the gate keys on its true risk_level. Deterministic: pure dict
            # substitution over the step definition, no I/O.
            capability = step.get("capability")
            if capability:
                resolved.setdefault("_capability", capability)
            worker_retry = step.get("retry_policy")
            # MR-N / P1-9 (fetch-queue routing) — same gated routing as the
            # ai_generated branch. A fetch step (registered fetch activity /
            # config.fetch / canonical stepType=='fetch') is routed to the
            # dedicated fetch queue; '' → None → default queue. route_fetch
            # False (pre-patch replay) → task_queue=None → identical command.
            target_q = (
                (fetch_task_queue or None)
                if (route_fetch and _is_fetch_step(step, activity_name))
                else None
            )
            result = await workflow.execute_activity(
                activity_name,
                resolved,
                task_queue=target_q,
                start_to_close_timeout=_activity_timeout(activity_name),
                heartbeat_timeout=_heartbeat_timeout(activity_name),
                retry_policy=_retry_policy_for(activity_name, worker_retry),
            )
            if isinstance(result, dict):
                vars_[step_id] = result
                for k, v in result.items():
                    vars_.setdefault(k, v)
            outputs[step_id] = result
            return "continue"

    async def _run_frontier(
        self,
        steps: list[dict],
        vars_: dict[str, Any],
        outputs: dict[str, Any],
        *,
        run_id: str,
        inputs: dict,
        guard: "Any",
        fail_loud_refs: bool,
        route_fetch: bool,
        fetch_task_queue: str,
        parallel_enabled: bool = True,
    ) -> str:
        """Schedule steps on the depends_on FRONTIER with true intra-run
        parallelism (MR-N / P1-3). Returns a control signal:
          * ``"break"``  — a barrier approval was rejected (caller falls through to
                           the terminal set_run_status, exactly like the legacy
                           loop's break).
          * ``"return"`` — a barrier governance gate wrote the terminal status
                           (governance reject); the caller returns ``outputs``.
          * ``"done"``   — every step ran; the caller writes the terminal success.

        Determinism rules honoured:
          * adjacency / indegree are PURE dict math (no I/O, no clock, no random).
          * a PARALLELIZABLE batch is dispatched with ``asyncio.gather`` — the SDK
            issues commands in gather START order (deterministic). Each step reads a
            SNAPSHOT of ``vars_`` taken BEFORE the batch (its predecessors are all
            done, so its inputs are stable) and writes into its OWN scratch dict;
            results are MERGED back into the shared ``vars_``/``outputs`` AFTER the
            gather in a STABLE order (original step-array index), so the
            setdefault-flatten order is replay-identical regardless of which
            coroutine finishes first.
          * BARRIER steps (approval / governance_gate / risky_action) run ONE AT A
            TIME after the current parallel batch drains, reusing ``_execute_step``
            verbatim (incl. _await_terminal + set_run_status), so their command
            stream is unchanged. Barrier *type* classification is REGISTRY-DRIVEN via
            the module-level ``BARRIER_STEP_TYPES`` (R-09 / Lane F2).
          * ``parallel_enabled`` (R-10 / R-14, Lane G2 operator KILL-SWITCH): when
            False, the parallelizable batch's coroutines are awaited ONE AT A TIME in
            array order instead of via ``asyncio.gather`` (an operator throttle). The
            flag is FROZEN onto the loaded def (recorded in history), so a REPLAY of a
            given run reads the SAME value, takes the SAME branch, and reproduces ITS
            OWN recorded command stream exactly — so NO ``workflow.patched`` gate is
            needed (a parallel run and a serialized run are different runs with
            different histories; only self-replay must match). The array-order await
            keeps the downstream scratch/merge byte-identical to the parallel path, so
            OUTPUTS match regardless of the flag.
        """
        # Stable original index per step id (for deterministic merge ordering).
        order_index: dict[str, int] = {}
        by_id: dict[str, dict] = {}
        for i, s in enumerate(steps):
            sid = s["id"]
            order_index[sid] = i
            by_id[sid] = s

        # depends_on adjacency filtered to KNOWN step ids only — a stray reference
        # to a non-step id is ignored (it would otherwise deadlock the frontier;
        # build_workflow_definition already filters edges to real nodes).
        all_ids = set(order_index)
        deps: dict[str, list[str]] = {
            s["id"]: [d for d in (s.get("depends_on") or []) if d in all_ids] for s in steps
        }

        done: set[str] = set()

        while len(done) < len(steps):
            # READY = steps whose deps are all done, not yet started. Iterate in
            # ORIGINAL array order so the ready list (and thus gather start order)
            # is deterministic.
            ready = [
                s for s in steps if s["id"] not in done and all(d in done for d in deps[s["id"]])
            ]
            if not ready:
                # No progress possible — a cycle or a dangling dep. The activate-time
                # topo-sort + validate_graph already preclude this; fail loud rather
                # than spin forever.
                remaining = [s["id"] for s in steps if s["id"] not in done]
                raise ApplicationError(
                    "FRONTIER_STUCK: no ready steps but work remains "
                    f"(unsatisfiable depends_on among {remaining})",
                    type="FRONTIER_STUCK",
                    non_retryable=True,
                )

            # A barrier (approval / governance_gate / risky_action) cannot run
            # concurrently with data steps — it gates them, and (W6 / OQ-3) a
            # risky_action step's pre_action gate can RETURN/terminate the run (block
            # without approval). A parallelizable batch IGNORES the control signal
            # (it assumes "continue" only), so a risky_action step MUST be a barrier
            # — run one-at-a-time so its block "return" is honored (else the protected
            # downstream step would still run). Partition the ready set.
            def _is_barrier(s: dict) -> bool:
                # REGISTRY-DRIVEN (R-09 / Lane F2): the module-level
                # ``BARRIER_STEP_TYPES`` set is the single source for which step
                # *types* gate. ``risky_action`` is a per-step MARKER (not a type),
                # so it is OR-ed in separately.
                return s["type"] in BARRIER_STEP_TYPES or bool(s.get("risky_action"))

            barrier = [s for s in ready if _is_barrier(s)]
            parallelizable = [s for s in ready if not _is_barrier(s)]

            if parallelizable:
                # Snapshot vars_ for the batch's reads (predecessors already merged).
                # Each step writes into its OWN scratch vars/outputs so concurrent
                # mutation can't interleave; merge deterministically afterwards.
                snapshot = dict(vars_)
                batch = sorted(parallelizable, key=lambda s: order_index[s["id"]])
                scratch: list[tuple[dict, dict, dict]] = []
                coros = []
                for s in batch:
                    s_vars = dict(snapshot)
                    s_out: dict[str, Any] = {}
                    scratch.append((s, s_vars, s_out))
                    coros.append(
                        self._execute_step(
                            s,
                            s_vars,
                            s_out,
                            run_id=run_id,
                            inputs=inputs,
                            guard=guard,
                            fail_loud_refs=fail_loud_refs,
                            route_fetch=route_fetch,
                            fetch_task_queue=fetch_task_queue,
                        )
                    )
                if parallel_enabled:
                    # gather start order == batch (array-index) order → deterministic
                    # command issue order. A failing step propagates its exception (the
                    # run-level except records it), exactly like the linear loop.
                    await asyncio.gather(*coros)
                else:
                    # R-10 / R-14 (Lane G2) operator KILL-SWITCH: force-serialize. Await
                    # each batch coroutine ONE AT A TIME in array (batch) order so
                    # independent steps no longer overlap (an operator throttle).
                    #
                    # DETERMINISM: the flag is FROZEN onto the loaded def
                    # (``_parallel_frontier_enabled``, recorded in history by the
                    # load_workflow_def activity), so a REPLAY of THIS run reads the
                    # SAME value and takes the SAME branch → the recorded command
                    # stream (whichever branch produced it) is reproduced exactly. No
                    # ``workflow.patched`` gate is needed: the gate's job is to stop a
                    # run from CHANGING behaviour vs its OWN history, and a frozen-input
                    # branch never does. (A serialized run and a parallel run are
                    # DIFFERENT runs with different histories — that is fine; only
                    # self-replay must match.) The array-order await also keeps the
                    # downstream scratch/merge byte-identical to the parallel path, so
                    # OUTPUTS match. A raising step propagates exactly as under gather.
                    for coro in coros:
                        await coro
                # MERGE in STABLE (array-index) order so the flatten/setdefault order
                # into the shared vars_ is replay-identical. A parallelizable step
                # only ever returns "continue" (no break/return), so we ignore the
                # signal here.
                for s, s_vars, s_out in scratch:
                    sid = s["id"]
                    # The step's own keyed result (vars_[sid]) + any flattened keys
                    # it setdefault-ed: re-apply the SAME merge the step did, but now
                    # against the SHARED vars_ in deterministic order.
                    if sid in s_vars:
                        vars_[sid] = s_vars[sid]
                    for k, v in s_vars.items():
                        if k == sid:
                            continue
                        vars_.setdefault(k, v)
                    for k, v in s_out.items():
                        outputs[k] = v
                    done.add(sid)
                # Re-loop: newly-satisfied steps (incl. barriers) may now be ready.
                continue

            # No parallelizable work ready → run ONE barrier step (lowest original
            # index for determinism), one at a time, against the SHARED vars_ (it
            # may set_run_status / await a human). It can return break/return.
            barrier_step = min(barrier, key=lambda s: order_index[s["id"]])
            ctl = await self._execute_step(
                barrier_step,
                vars_,
                outputs,
                run_id=run_id,
                inputs=inputs,
                guard=guard,
                fail_loud_refs=fail_loud_refs,
                route_fetch=route_fetch,
                fetch_task_queue=fetch_task_queue,
            )
            done.add(barrier_step["id"])
            if ctl in ("break", "return"):
                return ctl
            # "continue" → proceed; the loop re-derives the ready frontier.

        return "done"

    @workflow.run
    async def run(self, run_id, workflow_def_id=_ARITY_SENTINEL, inputs=_ARITY_SENTINEL) -> dict:
        # ── R1 arity shim — these are the VERY FIRST statements, BEFORE any
        # ``workflow.execute_activity`` / any workflow command. A legacy single-dict
        # orphan firing (the OLD Schedule's ``args=[payload]``) now binds WITHOUT a
        # TypeError thanks to the sentinel defaults, then is caught here and FAILS
        # TERMINALLY: an ``ApplicationError`` raised from ``@workflow.run`` is a
        # FailureError → it fails the WORKFLOW EXECUTION (non-retryable), NOT the
        # workflow TASK. That is the whole fix — the old TypeError failed the TASK,
        # and workflow tasks have no max-attempts, so Temporal retried it forever
        # (20 stuck orphans churning the worker since 2026-06-11).
        #
        # DETERMINISM (why NO ``workflow.patched`` gate is needed): for a VALID
        # 3-arg call (run_id:str, workflow_def_id set, inputs set) ``_is_legacy_arity``
        # returns False and this block issues NO workflow command, so the FIRST
        # recorded command remains ``execute_activity("load_workflow_def", ...)`` —
        # an in-flight legitimate run replays its history BYTE-IDENTICALLY. The raise
        # branch is reachable ONLY by malformed firings that previously died at the
        # Python TypeError and so NEVER produced valid history to diverge against.
        if _is_legacy_arity(run_id, workflow_def_id, inputs):
            raise ApplicationError(
                "legacy single-dict schedule firing — terminal",
                type="LegacyScheduleArity",
                non_retryable=True,
            )
        try:
            wf_def = await workflow.execute_activity(
                "load_workflow_def",
                workflow_def_id,
                start_to_close_timeout=timedelta(seconds=30),
            )

            vars_: dict[str, Any] = dict(inputs)
            vars_.setdefault("run_id", run_id)
            outputs: dict[str, Any] = {}

            # P1-11: ONE shared, compound-correct guard evaluator (the legacy
            # single-binary one mis-read 'a > 0 and b < 5'). Gate the switch behind
            # workflow.patched so an in-flight workflow started before this deploy
            # replays its ORIGINAL (legacy) guard verdict deterministically, while new
            # runs get the compound-correct shared evaluator (parity with the dev
            # executor). Decided once per run (deterministic).
            _guard = _select_guard(workflow.patched, shared=_eval_guard,
                                   legacy=_legacy_eval_guard,
                                   raise_with=ApplicationError)

            # MR-M / P3-3 (fail-loud on a missing required ref). Decided ONCE per run
            # (deterministic) and gated by workflow.patched so an in-flight workflow
            # started before this deploy keeps its ORIGINAL behaviour: a full-match
            # ``${ref}`` that resolves to None returned None silently (and the step
            # ran on nothing). New runs FAIL LOUD — a required ``${ref}`` → None
            # raises UnresolvedReferenceError (surfaced as a non_retryable
            # ApplicationError by the run-level except) unless the ref is optional
            # (``${ref?}``) or has a ``|| fallback``.
            #
            # CONSERVATIVE scope (avoid breaking existing teams): applied ONLY to the
            # ``ai_generated`` (LLM-composed) branch — that is where a hallucinated
            # ${ref} to a non-existent step is the silent-corruption hazard the board
            # flagged. The generic action/transform branch is NOT fail-loud:
            # hand-written templates (e.g. finance.tax_reconciliation.v1's
            # ``resolve_inputs``) deliberately pass BOTH an upload-path ref and a
            # fetched-path ref into one merge step, so exactly one side is
            # legitimately None per run-mode — fail-loud there would break every such
            # either/or template. Payload/policy_context/amount resolution likewise
            # keep the lenient path.
            _fail_loud_refs = workflow.patched("fail-loud-missing-ref-v1")

            # MR-N / P1-9 (fetch-queue routing). Decided ONCE per run (deterministic)
            # and gated by workflow.patched so an in-flight workflow started BEFORE
            # this deploy replays its ORIGINAL dispatch (no task_queue kwarg) byte-for-
            # byte. New runs route a FETCH step to the dedicated fetch queue (the name
            # frozen onto the loaded def by the load_workflow_def activity, NOT read
            # from os.environ in this body). When the resolved queue name is '' /
            # absent (fetch-split OFF, today's default) → task_queue=None → the
            # default queue, so enabling the gate WITHOUT enabling fetch-split is a
            # no-op. The default worker still serves fetch activities (de-registering
            # them is a documented follow-up), so routing alone is safe.
            _route_fetch = workflow.patched("fetch-queue-routing-v1")
            _fetch_task_queue = wf_def.get("_fetch_task_queue") or ""

            # R-10 / R-14 (Lane G2) operator kill-switch. Read the value FROZEN onto
            # the loaded def by ``load_workflow_def`` (recorded in history → replayed
            # identically), NOT from os.environ here. When False, ``_run_frontier``
            # dispatches each parallelizable step ONE AT A TIME (array order) instead
            # of via ``asyncio.gather`` — the command issue order is IDENTICAL either
            # way (gather issues commands in start order == array order), so this needs
            # NO ``workflow.patched`` gate and an in-flight run replays byte-for-byte
            # regardless of the flag's value at replay time. Default True (parallel ON)
            # when the key is absent (a def loaded before this deploy → still parallel).
            _parallel_frontier_enabled = wf_def.get("_parallel_frontier_enabled", True)

            # R-2 fail-loud (defence-in-depth). The API ``start_run`` gate already
            # refuses a stepless (bare-graph) workflow at submit time, but a
            # LEGACY stepless workflow activated before that gate could still carry
            # a live Temporal *Schedule* whose cron trigger dispatches RunWorkflow
            # DIRECTLY on the worker, bypassing the API. Without this guard the loop
            # below would iterate zero work and fall through to set_run_status
            # "succeeded" — the SILENT fake-success the user reported. A runnable
            # WorkflowDefinition always carries a non-empty ``steps`` list; raise so
            # the run is recorded FAILED (via the except branch) with an actionable
            # message instead of a noop "success".
            #
            # MUST be a non_retryable ``ApplicationError`` (a FailureError), NOT a
            # bare ``RuntimeError``: per the Temporal SDK, only FailureError-derived
            # exceptions FAIL the workflow — any other exception fails the workflow
            # TASK and retries it forever, so a plain RuntimeError would hang the run
            # in "running" instead of failing it loudly. non_retryable=True makes the
            # failure terminal (a stepless def will never become runnable on retry).
            # Deterministic: a never-runnable definition has no in-flight history to
            # diverge against (an old run that already completed never re-enters
            # ``run``); the raise is a terminal decision identical on every replay.
            if not wf_def.get("steps"):
                raise ApplicationError(
                    "NOT_RUNNABLE: workflow has no executable worker steps — "
                    "(re)generate the team specs before running",
                    type="NOT_RUNNABLE",
                    non_retryable=True,
                )

            steps = wf_def.get("steps", [])

            # TD-0579: a step missing ``id``/``type`` would raise a bare KeyError that
            # fails the Temporal task and retries FOREVER (run pinned in ``running``).
            # Validate here (before either branch) and raise the terminal non_retryable
            # error so a malformed def is recorded FAILED with the offending index.
            for _i, _s in enumerate(steps):
                if not isinstance(_s, dict) or not _s.get("id") or not _s.get("type"):
                    raise ApplicationError(
                        f"INVALID_STEP: step[{_i}] is missing a required 'id' or "
                        f"'type' (run_id={run_id}); refusing to run a malformed "
                        "definition instead of hanging on KeyError",
                        type="INVALID_STEP",
                        non_retryable=True,
                    )

            # MR-N / P1-3 (true intra-run parallelism). Decided ONCE per run
            # (deterministic) and gated by workflow.patched: a pre-patch in-flight
            # workflow replays the LEGACY linear loop (the ``else`` below, preserved
            # byte-for-byte) so its recorded command stream is reproduced exactly,
            # while a NEW run schedules independent steps CONCURRENTLY on the
            # depends_on frontier. asyncio.gather over multiple execute_activity calls
            # is the SDK-sanctioned concurrency primitive (Context7-confirmed): the
            # commands are ISSUED in gather start order, which is deterministic, so
            # replay of a NEW (parallel) run is itself deterministic. Barrier steps
            # (approval / governance_gate) run ONE AT A TIME after the current
            # parallel batch drains, reusing today's branches verbatim (incl.
            # _await_terminal + set_run_status).
            if workflow.patched("intra-run-parallel-frontier-v1"):
                # O-5 (v3-teach-byot): một bước không đọc được phiên của CHÍNH người
                # chạy thì ca làm đỗ lại ở `awaiting_login` (có thông báo trong hộp
                # việc) và chờ người đó đăng nhập, rồi vào lại frontier với CHỈ các
                # bước chưa xong — chạy tiếp TỪ ĐÚNG BƯỚC ĐÓ. Logic ở `session_resume`
                # (module này đang đúng ceiling). Ca làm không đỗ thì phát ra đúng
                # cùng command theo cùng thứ tự ⇒ replay an toàn, không cần patch gate.
                from .session_resume import frontier_with_login_waits
                ctl = await frontier_with_login_waits(
                    self, steps, vars_, outputs, run_id=run_id, inputs=inputs,
                    guard=_guard, fail_loud_refs=_fail_loud_refs,
                    route_fetch=_route_fetch, fetch_task_queue=_fetch_task_queue,
                    parallel_enabled=_parallel_frontier_enabled)
                if ctl == "return":
                    return outputs
                # ``break`` from a rejected approval falls through to the terminal
                # set_run_status + return, exactly like the legacy loop's break.
            else:
                # ── LEGACY linear loop (preserved VERBATIM for deterministic replay
                # of in-flight workflows). The per-step dispatch now lives in
                # _execute_step (a pure code move — the recorded command stream is
                # unchanged), called here in plain array order. Control signals:
                # "continue" → next step; "break" → stop (rejected approval) and fall
                # through to the terminal set_run_status; "return" → the step already
                # wrote the terminal status (governance reject) so return immediately.
                for step in steps:
                    ctl = await self._execute_step(
                        step,
                        vars_,
                        outputs,
                        run_id=run_id,
                        inputs=inputs,
                        guard=_guard,
                        fail_loud_refs=_fail_loud_refs,
                        route_fetch=_route_fetch,
                        fetch_task_queue=_fetch_task_queue,
                    )
                    if ctl == "break":
                        break
                    if ctl == "return":
                        return outputs
                    # "continue" (or None) → proceed to the next step.

            await workflow.execute_activity(
                "set_run_status",
                args=[run_id, *terminal_run_status(steps, _json_safe(outputs), degrade_enabled=workflow.patched(DEGRADE_PATCH))],
                start_to_close_timeout=timedelta(seconds=30),
            )
            return outputs
        except CancelledError:
            # MR-F / Hazard-2: a cancelled run must STAY cancelled. Temporal
            # surfaces cancellation in the workflow body as
            # ``temporalio.exceptions.CancelledError`` — which (unlike the raw
            # ``asyncio.CancelledError``) IS an ``Exception`` subclass, so the
            # generic ``except Exception`` below USED to catch it and write
            # ``failed``, CLOBBERING the ``cancelled`` row the cancel route had
            # already set. Catch it FIRST and do NOT write ``failed``: the cancel
            # route is the authoritative writer of ``cancelled`` (it set the DB row
            # before issuing the Temporal cancel), and the store-layer guard
            # (set_run_status) is the defense-in-depth backstop. Executing a new
            # ``set_run_status`` activity here would itself be cancelled, so we
            # simply re-raise to let the workflow finish cancelled.
            raise
        except UnresolvedReferenceError as exc:
            # MR-M / P3-3: a required ``${ref}`` resolved to None in the workflow
            # body (NOT inside an activity). A plain Exception raised in the body
            # fails the workflow TASK and Temporal retries it FOREVER (the run hangs
            # in 'running'); only a FailureError-derived exception FAILS the run.
            # Record the specific cause, then re-raise as a non_retryable
            # ApplicationError so the run is terminally FAILED with an actionable
            # message (a missing-ref is deterministic — a retry resolves identically).
            await workflow.execute_activity(
                "set_run_status",
                args=[run_id, "failed", None, f"UNRESOLVED_REFERENCE: {exc}"],
                start_to_close_timeout=timedelta(seconds=30),
            )
            raise ApplicationError(
                str(exc),
                type="UnresolvedReferenceError",
                non_retryable=True,
            ) from exc
        except Exception as exc:
            # R-4: record a SPECIFIC reason ("TYPE: message") extracted from the
            # Temporal cause chain instead of the opaque ActivityError wrapper
            # ("Activity task failed"), so the run table carries an actionable
            # cause the FE can map to a human message + call-to-action.
            await workflow.execute_activity(
                "set_run_status",
                args=[run_id, "failed", None, _describe_failure(exc)],
                start_to_close_timeout=timedelta(seconds=30),
            )
            raise


@workflow.defn
class ScheduledRunWorkflow:
    """Thin bootstrap workflow a Temporal *Schedule* starts on each cron firing
    (MR-B / P0-2 + Hazard-1).

    What this does
    --------------
    1. ``create_scheduled_run`` activity (DB I/O) mints a VISIBLE, tenant-stamped
       ``runs`` row (tenant inherited from ``workflows.tenant_id``) and returns the
       fresh ``run_id`` + run inputs — the same shape the manual ``start_run`` path
       produces before dispatch.
    2. Start ``RunWorkflow`` with the CORRECT 3-arg arity
       ``(run_id, workflow_def_id, inputs)`` as a DETACHED child keyed by ``run_id``
       (``ParentClosePolicy.ABANDON``) so it runs INDEPENDENTLY — exactly like a
       manual run started by the API (a standalone ``RunWorkflow`` whose workflow id
       IS the ``run_id``). The bootstrap returns as soon as the child is accepted; it
       does NOT block for the (possibly long, approval-gated) run.

    The Schedule is configured (in routes_workflows / activate_flow) to start THIS
    workflow with ``args=[workflow_def_id, default_inputs]``."""

    @workflow.run
    async def run(self, workflow_def_id: str, default_inputs: dict | None = None) -> dict:
        from temporalio.workflow import ParentClosePolicy

        boot = await workflow.execute_activity(
            "create_scheduled_run",
            args=[workflow_def_id, default_inputs or {}],
            start_to_close_timeout=timedelta(seconds=30),
        )
        run_id = boot["run_id"]
        run_inputs = boot.get("inputs") or {}
        # Mirror the manual path's workflow-input shape: RunWorkflow's vars_ seed
        # from these inputs + run_id. The manual path adds initiator + run_id; the
        # scheduler is the initiator and run_id is threaded as the workflow arg.
        workflow_inputs = {**run_inputs, "initiator": "scheduler", "run_id": run_id}
        await workflow.start_child_workflow(
            RunWorkflow.run,
            args=[run_id, workflow_def_id, workflow_inputs],
            id=run_id,
            task_queue="agentos-default",
            parent_close_policy=ParentClosePolicy.ABANDON,
        )
        return {"run_id": run_id, "workflow_def_id": workflow_def_id}


# ── Tiny resolver (workflow-deterministic) ──────────────────────────────────
_REF_RE = re.compile(r"\$\{([^}]+)\}")


def _lookup(path: str, vars_: dict) -> Any:
    """Lookup a dotted path in vars. Supports || fallback: 'a || b' tries a first,
    then b. A fallback ALTERNATIVE may be a literal ('default', 0, false, null) —
    returned as-is when reached (so ``${missing || 'd'}`` yields ``'d'``)."""
    if " || " in path:
        for alt in path.split(" || "):
            alt = alt.strip()
            is_lit, lit = _maybe_literal(alt)
            if is_lit:
                # A literal alternative ALWAYS resolves (even to None for ``null``) —
                # it is the explicit default, so stop here and return it.
                return lit
            result = _lookup(alt, vars_)
            if result is not None:
                return result
        return None
    cur: Any = vars_
    for p in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(p)
        else:
            cur = getattr(cur, p, None)
        if cur is None:
            return None
    return cur


def _resolve_amount(amount_expr: Any, vars_: dict) -> float | None:
    """Resolve a step's ``amount_expr`` to a number (or None) — deterministic.

    Mirrors ``executor_governance.resolve_amount`` so both engines feed the SAME
    shared policy ``evaluate`` an identical amount. Missing/non-numeric → None
    (the amount-thresholds then don't apply). Never raises (workflow-safe)."""
    if amount_expr is None or amount_expr == "":
        return None
    try:
        val = _resolve(amount_expr, vars_)
    except Exception:
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return float(val.replace(",", "").strip())
        except (TypeError, ValueError):
            return None
    return None


def _eval_guard(expr: str, vars_: dict) -> bool:
    """Shared compound-correct guard (P1-11); ``default=False`` legacy verdict — the
    PRE-``GUARD_STRICT_PATCH`` behaviour an in-flight run replays (``select_guard``)."""
    return _shared_eval_guard(expr, vars_, default=False)


def _barrier_skip(guard_expr: str, vars_: dict, guard_fn) -> bool:
    """CONTROL barrier (governance_gate / approval) skip? TD-0159 fail-CLOSED, patch-gated:
    when patched, skip ONLY on cleanly-false — true/UNEVALUABLE(None) enforces (tri-state
    never raises across sandbox). Pre-patch keeps legacy fail-open for replay determinism."""
    if workflow.patched("barrier-guard-failclosed-v1"):
        return _shared_eval_guard_tristate(guard_expr, vars_) is False
    try:
        return not guard_fn(guard_expr, vars_)
    except Exception:  # noqa: BLE001 - legacy fail-safe parity
        return False


def _legacy_eval_guard(expr: str, vars_: dict) -> bool:
    """LEGACY single-binary guard evaluator — kept VERBATIM for deterministic replay of
    workflows started before the P1-11 shared-evaluator patch. Do NOT change. New runs
    use ``_eval_guard`` (the shared compound-correct evaluator) via the workflow.patched
    gate in ``RunWorkflow.run``."""
    import operator

    ops = {
        ">": operator.gt,
        "<": operator.lt,
        ">=": operator.ge,
        "<=": operator.le,
        "==": operator.eq,
        "!=": operator.ne,
    }
    for sym, fn in ops.items():
        if sym in expr:
            lhs_s, rhs_s = [s.strip() for s in expr.split(sym, 1)]
            lhs = _lookup(lhs_s, vars_)
            # Parse RHS: booleans, numbers, strings
            if rhs_s.lower() == "true":
                rhs: Any = True
            elif rhs_s.lower() == "false":
                rhs = False
            elif rhs_s.lower() in ("null", "none"):
                rhs = None
            else:
                try:
                    rhs = int(rhs_s)
                except ValueError:
                    try:
                        rhs = float(rhs_s)
                    except ValueError:
                        rhs = rhs_s
            if lhs is None:
                return False
            return bool(fn(lhs, rhs))
    return bool(_lookup(expr, vars_))


def _resolve(val: Any, vars_: dict, *, fail_loud: bool = False) -> Any:
    """Resolve ``${ref}`` placeholders against ``vars_`` (the blackboard).

    Namespaced ``${step_id.key}`` is the PREFERRED form (each step's result is
    stored under ``vars_[step_id]`` so dotted lookup never collides across steps);
    the flat ``${key}`` form is still honored for backward compat with existing
    teams (the workflow body also setdefault-flattens each step's keys into vars_).

    ``fail_loud`` (MR-M / P3-3, gated by ``fail-loud-missing-ref-v1`` in the body):
    when True, a FULL-MATCH ``${ref}`` that resolves to ``None`` RAISES
    ``UnresolvedReferenceError`` — UNLESS the ref is optional (``${ref?}``) or
    carries a ``|| fallback``. Embedded refs inside a larger string keep the legacy
    ``str()``/``''`` behaviour (just log a warning on a missing segment), so a
    template string never hard-fails on a missing piece. ``fail_loud=False`` is the
    verbatim legacy behaviour (return ``None`` / ``''``)."""
    if isinstance(val, str):
        m = _REF_RE.fullmatch(val)
        if m:
            inner = m.group(1)
            optional = inner.endswith("?")
            ref = inner[:-1] if optional else inner
            resolved = _lookup(ref, vars_)
            if resolved is None and fail_loud and not optional and " || " not in ref:
                raise UnresolvedReferenceError(ref)
            return resolved

        def repl(match: "re.Match") -> str:
            inner = match.group(1)
            ref = inner[:-1] if inner.endswith("?") else inner
            v = _lookup(ref, vars_)
            if v is None and fail_loud and not inner.endswith("?"):
                # Embedded (not full-match) missing ref: keep the legacy '' so a
                # template string never hard-fails, but surface the gap in the log.
                logger.warning("unresolved embedded reference ${%s} in %r → ''", ref, val)
            return str(v) if v is not None else ""

        return _REF_RE.sub(repl, val)
    if isinstance(val, dict):
        return {k: _resolve(v, vars_, fail_loud=fail_loud) for k, v in val.items()}
    if isinstance(val, list):
        return [_resolve(v, vars_, fail_loud=fail_loud) for v in val]
    return val


def _json_safe(val: Any) -> Any:
    try:
        json.dumps(val, ensure_ascii=False, default=str)
        return val
    except TypeError:
        return json.loads(json.dumps(val, ensure_ascii=False, default=str))
