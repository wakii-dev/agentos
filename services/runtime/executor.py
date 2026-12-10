"""In-process workflow executor for the HO AgentOS MVP.

Mirrors what a Temporal workflow would do: iterate steps, call activities,
persist run/step status, raise approvals and `await` a signal to resume.
"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from .dsl import WorkflowDefinition, WorkflowStep
from .store import Store
from .bus import bus  # noqa: F401 — referenced as patch target in test_ma4_governance
from .activities import activity_kwargs, get as get_activity
from .workers.runtime import _compute_invocation_id
from .observability import get_tracer, span
from .worker_observability import enrich_step_span
from .executor_governance import (
    _ApprovalRejected,
    GovernanceDenied,
    handle_governance_gate,
    handle_approval,
    maybe_attach_narrative,
)
from .refs import UnresolvedReferenceError, maybe_literal as _maybe_literal, walk_path as _walk_path
from .executor_handoff import finish_run_dev, run_handoff_step
from .executor_vars import start_vars
from .executor_parity import ai_step_inputs, resolve_live_fetch, wire_cells
from .step_for_each import run_in_process as run_for_each_in_process

logger = logging.getLogger(__name__)

_REF_RE = re.compile(r"\$\{([^}]+)\}")


class RunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


def _resolve_value(val: Any, vars_: dict, *, fail_loud: bool = False) -> Any:
    """Resolve ``${ref}`` placeholders against ``vars_`` — PARITY with the Temporal
    body's ``workflow._resolve`` (MR-M / P3-3).

    Namespaced ``${step_id.key}`` is preferred (no cross-step collision); the flat
    ``${key}`` form stays honored for backward compat. ``fail_loud`` (passed True at
    the step-input call sites only — NOT for guard/config resolution): a FULL-MATCH
    ``${ref}`` resolving to ``None`` RAISES ``UnresolvedReferenceError`` unless the
    ref is optional (``${ref?}``) or has a ``|| fallback``. Embedded refs keep the
    legacy ``''`` behaviour (log a warning on a missing segment). ``fail_loud=False``
    is the verbatim legacy behaviour."""
    if isinstance(val, str):
        m = _REF_RE.fullmatch(val)
        if m:
            inner = m.group(1)
            optional = inner.endswith("?")
            ref = inner[:-1] if optional else inner
            resolved = _lookup(ref, vars_)
            if (resolved is None and fail_loud and not optional
                    and " || " not in ref):
                raise UnresolvedReferenceError(ref)
            return resolved
        def repl(match: re.Match) -> str:
            inner = match.group(1)
            ref = inner[:-1] if inner.endswith("?") else inner
            v = _lookup(ref, vars_)
            if v is None and fail_loud and not inner.endswith("?"):
                logger.warning(
                    "unresolved embedded reference ${%s} in %r → ''", ref, val)
            return str(v) if v is not None else ""
        return _REF_RE.sub(repl, val)
    if isinstance(val, dict):
        return {k: _resolve_value(v, vars_, fail_loud=fail_loud) for k, v in val.items()}
    if isinstance(val, list):
        return [_resolve_value(v, vars_, fail_loud=fail_loud) for v in val]
    return val


def _lookup(path: str, vars_: dict) -> Any:
    """Dotted-path lookup with ``|| fallback`` support — PARITY with
    ``workflow._lookup``. A fallback ALTERNATIVE may be a literal ('default', 0,
    false, null), returned as-is when reached."""
    if " || " in path:
        for alt in path.split(" || "):
            alt = alt.strip()
            is_lit, lit = _maybe_literal(alt)
            if is_lit:
                return lit
            result = _lookup(alt, vars_)
            if result is not None:
                return result
        return None
    return _walk_path(vars_, path.split("."))


def _guard_verdict(expr: str | None, vars_: dict, *, strict: bool = False) -> bool | None:
    """Tri-state step-guard verdict (P1-11 + TD-0159): ``True``/``False`` if evaluable, else
    ``None`` (CONTROL barriers: fail-CLOSED) or, ``strict``, a ``GUARD_UNEVALUABLE`` raise.
    Pre-pass: empty guard → ``True``; a ``${ref}`` resolving to a bool short-circuits."""
    if not expr:
        return True
    expr_resolved = _resolve_value(expr, vars_)
    if isinstance(expr_resolved, bool):
        return expr_resolved
    from services.runtime.specs.guard import eval_guard_strict, eval_guard_tristate
    target = expr_resolved if isinstance(expr_resolved, str) else expr
    if strict:
        return eval_guard_strict(target, vars_, raise_with=lambda msg, **_k: RuntimeError(msg))
    return eval_guard_tristate(target, vars_)


def _eval_guard(expr: str | None, vars_: dict) -> bool:
    """Effectful step: the durable engine's strict contract (TD-0460) — unevaluable raises."""
    return _guard_verdict(expr, vars_, strict=True)


@dataclass
class ExecutionContext:
    run_id: str
    workspace: Path
    store: Store
    inputs: dict
    vars: dict
    initiator: str | None = None

    def as_activity_ctx(self) -> dict:
        return {
            "run_id": self.run_id,
            "workspace": str(self.workspace),
            "store": self.store,
            "inputs": self.inputs,
            "vars": self.vars,
            "initiator": self.initiator,
        }


class Executor:
    def __init__(self, store: Store, workspace_root: str | Path):
        self.store = store
        self.workspace_root = Path(workspace_root)
        self.workspace_root.mkdir(parents=True, exist_ok=True)

    _resolve_value = staticmethod(_resolve_value)
    _eval_guard = staticmethod(_eval_guard)
    _guard_verdict = staticmethod(_guard_verdict)

    async def start(self, wf: WorkflowDefinition, inputs: dict, initiator: str | None = None) -> str:
        workspace = self.workspace_root / f"{wf.id}"
        run_id = self.store.create_run(
            workflow_id=wf.id, workflow_version=wf.version,
            inputs=inputs, workspace=str(workspace), initiator=initiator,
        )
        run_workspace = self.workspace_root / run_id
        run_workspace.mkdir(parents=True, exist_ok=True)
        with self.store._conn() as c:
            self.store._exec(c, "UPDATE runs SET workspace=? WHERE run_id=?", (str(run_workspace), run_id))
        asyncio.create_task(self._run(wf, inputs, run_id, run_workspace, initiator))
        return run_id

    async def run_sync(self, wf: WorkflowDefinition, inputs: dict, initiator: str | None = None) -> str:
        """Run synchronously (for tests / CLI)."""
        workspace = self.workspace_root / "_pending"
        run_id = self.store.create_run(
            workflow_id=wf.id, workflow_version=wf.version, inputs=inputs,
            workspace=str(workspace), initiator=initiator,
        )
        run_workspace = self.workspace_root / run_id
        run_workspace.mkdir(parents=True, exist_ok=True)
        with self.store._conn() as c:
            self.store._exec(c, "UPDATE runs SET workspace=? WHERE run_id=?", (str(run_workspace), run_id))
        await self._run(wf, inputs, run_id, run_workspace, initiator)
        return run_id

    async def _run(self, wf: WorkflowDefinition, inputs: dict, run_id: str, workspace: Path, initiator: str | None) -> None:
        vars_, bad_default = start_vars(inputs, run_id, initiator, wf.inputs)  # R-16, #2128
        if bad_default:  # a relative-date default / clock that cannot be applied: failed, loudly
            await finish_run_dev(self, run_id, vars_, RunStatus.FAILED.value, error=bad_default)
            return
        ctx = ExecutionContext(run_id=run_id, workspace=workspace, store=self.store, inputs=inputs, vars=vars_, initiator=initiator)
        tracer = get_tracer("ho-agentos.executor")
        if any(s.depends_on is not None for s in wf.steps):
            await self._run_dag(wf, ctx, tracer)
        else:
            await self._run_linear(wf, ctx, tracer)

    async def _run_linear(self, wf: WorkflowDefinition, ctx: ExecutionContext, tracer: Any) -> None:
        try:
            for step in wf.steps:
                worker_skill_type = _step_skill_type(step)
                with span("agentos.runtime.step", run_id=ctx.run_id, step_id=step.id, step_type=step.type, workflow_id=wf.id):
                    if tracer is not None:
                        with tracer.start_as_current_span(f"step:{step.id}") as otel_span:
                            enrich_step_span(otel_span, step=step, run_id=ctx.run_id, workflow_id=wf.id, vars_=ctx.vars, skill_type=worker_skill_type)
                            ctx.vars["_otel_step_span"] = otel_span
                            try:
                                await self._run_step(wf, step, ctx)
                            finally:
                                ctx.vars.pop("_otel_step_span", None)
                    else:
                        await self._run_step(wf, step, ctx)
            await finish_run_dev(self, ctx.run_id, ctx.vars, RunStatus.SUCCEEDED.value, outputs=_pluck_serializable(ctx.vars))
        except GovernanceDenied as gd:
            # MR-H (Hazard-3): a governance_gate deny BLOCKS the run fail-closed —
            # record failed with a SPECIFIC reason; the protected downstream step
            # never ran (the raise short-circuited the step loop). Parity with the
            # Temporal engine's deny branch (set_run_status "failed", reason).
            logger.warning("Run %s blocked by governance deny on %s: %s",
                           ctx.run_id, gd.step_id, gd.reason)
            await finish_run_dev(self,
                ctx.run_id, ctx.vars, RunStatus.FAILED.value,
                error=f"governance denied ({gd.step_id}): {gd.reason}")
        except _ApprovalRejected as rej:
            await finish_run_dev(self, ctx.run_id, ctx.vars, RunStatus.SUCCEEDED.value, outputs={"rejected_step": rej.step_id, "reason": rej.reason})
        except Exception as exc:
            logger.exception("Run %s failed: %s", ctx.run_id, exc)
            await finish_run_dev(self, ctx.run_id, ctx.vars, RunStatus.FAILED.value, error=str(exc))

    async def _run_dag(self, wf: WorkflowDefinition, ctx: ExecutionContext, tracer: Any) -> None:
        from .dag_scheduler import DAGScheduler, NodeStatus

        async def execute_step(step: WorkflowStep) -> dict | None:
            worker_skill_type = _step_skill_type(step)
            with span("agentos.runtime.step", run_id=ctx.run_id, step_id=step.id, step_type=step.type, workflow_id=wf.id):
                if tracer is not None:
                    with tracer.start_as_current_span(f"step:{step.id}") as otel_span:
                        enrich_step_span(otel_span, step=step, run_id=ctx.run_id, workflow_id=wf.id, vars_=ctx.vars, skill_type=worker_skill_type)
                        ctx.vars["_otel_step_span"] = otel_span
                        try:
                            return await self._run_step(wf, step, ctx)
                        finally:
                            ctx.vars.pop("_otel_step_span", None)
                else:
                    return await self._run_step(wf, step, ctx)

        scheduler = DAGScheduler(wf, execute_step)
        try:
            final_status = await scheduler.run()
            if final_status == "succeeded":
                await finish_run_dev(self, ctx.run_id, ctx.vars, RunStatus.SUCCEEDED.value, outputs=_pluck_serializable(ctx.vars))
            elif final_status == "waiting":
                self.store.set_run_status(ctx.run_id, RunStatus.AWAITING_APPROVAL.value)
            else:
                errors = [f"{n.step.id}: {n.error}" for n in scheduler.nodes.values() if n.status == NodeStatus.FAILED]
                await finish_run_dev(self, ctx.run_id, ctx.vars, RunStatus.FAILED.value, error="; ".join(errors) if errors else "dag failed")
        except GovernanceDenied as gd:
            # MR-H (Hazard-3): a governance_gate ``deny`` on a DAG workflow BLOCKS
            # the run fail-closed with the SAME terminal status + reason message as
            # the linear path (and parity with the Temporal deny branch). The
            # DAGScheduler now re-raises this control signal out of ``run()`` (it
            # used to swallow it into a node FAILED + generic "dag failed"), so this
            # dedicated handler — previously DEAD for DAG runs — fires. The
            # protected downstream step provably never ran (the raise short-circuited
            # the scheduler).
            logger.warning("Run %s blocked by governance deny on %s: %s",
                           ctx.run_id, gd.step_id, gd.reason)
            await finish_run_dev(self,
                ctx.run_id, ctx.vars, RunStatus.FAILED.value,
                error=f"governance denied ({gd.step_id}): {gd.reason}")
        except _ApprovalRejected as rej:
            # MR-H (Hazard-3): an escalate/approval REJECT on a DAG workflow records
            # the run 'succeeded' with {rejected_step, reason} — the SAME terminal
            # outcome as the linear path and the Temporal reject branch (which sets
            # 'succeeded' + governance_rejected). The DAGScheduler now re-raises this
            # control signal out of ``run()`` so this handler (previously DEAD for
            # DAG runs, which recorded the reject as 'failed') fires.
            await finish_run_dev(self, ctx.run_id, ctx.vars, RunStatus.SUCCEEDED.value, outputs={"rejected_step": rej.step_id, "reason": rej.reason})
        except Exception as exc:
            logger.exception("Run %s DAG failed: %s", ctx.run_id, exc)
            await finish_run_dev(self, ctx.run_id, ctx.vars, RunStatus.FAILED.value, error=str(exc))

    async def _run_step(self, wf: WorkflowDefinition, step: WorkflowStep, ctx: ExecutionContext) -> dict | None:
        sid = self.store.step_started(ctx.run_id, step.id, step.type)
        # Resolved inputs for the cohesive per-step record. The generic branch sets
        # this; the ai_generated branch stashes its resolved inputs under `_inputs`
        # in outputs (extracted below). None → no inputs recorded (e.g. noop/gate).
        resolved_inputs: dict | None = None
        try:
            if step.type == "governance_gate" and step.guard and _guard_verdict(step.guard, ctx.vars) is False:
                # MR-H (Hazard-3) P2: a governance_gate HONORS its ``guard`` — a
                # guard-false gate is SKIPPED, NOT escalated (parity with the Temporal
                # engine; ``approval`` keeps its own auto-skip in ``handle_approval``).
                # TD-0159 fail-CLOSED: only a CLEANLY-FALSE guard skips — an unevaluable
                # guard (verdict None) enforces the gate, never silently disables it.
                logger.info("Step %s skipped (governance_gate guard false: %s)", step.id, step.guard)
                self.store.step_finished(sid, "skipped", outputs=ctx.vars.setdefault(step.id, {"guard": step.guard, "skipped": True}))  # blackboard marker: Temporal parity
                return {"skipped": True}
            if getattr(step, "for_each", None):  # S1c-data: once per item, same _run_step
                outputs = await run_for_each_in_process(self, wf, step, ctx)
            elif step.type == "approval":
                outputs = await self._handle_approval(wf, step, ctx)
                if outputs.get("status") == "auto_skipped":  # no decision (approval_skip)
                    from .approval_skip import SKIPPED_OUTPUT
                    self.store.step_finished(sid, "skipped", outputs=dict(SKIPPED_OUTPUT))
                    return outputs
            elif step.type == "governance_gate":
                outputs = await self._handle_governance_gate(step, ctx)
            elif step.guard and not _eval_guard(step.guard, ctx.vars):
                logger.info("Step %s skipped (guard false: %s)", step.id, step.guard)
                self.store.step_finished(sid, "skipped", outputs=ctx.vars.setdefault(step.id, {"guard": step.guard, "skipped": True}))  # blackboard marker: Temporal parity
                return {"skipped": True}
            elif step.type == "ai_generated":
                outputs = await self._run_ai_generated_step(step, ctx)
            elif step.type == "handoff":  # ADR-0093 / T-6 parity (TD-1959): detached child
                outputs = await run_handoff_step(self, step, ctx)
            elif step.type == "noop":
                # P1-4 (Temporal parity): a node with no executable spec = ``noop`` with no
                # ``activity``; the generic branch would KeyError on it. Skip, no work.
                logger.info("Step %s skipped (noop — node has no executable spec)", step.id)
                self.store.step_finished(sid, "skipped", outputs={"skipped": True})
                return {"skipped": True}
            else:
                activity = step.activity or step.id
                fn = get_activity(activity)
                # MR-M / P3-3 (CONSERVATIVE scope): fail-loud is NOT applied to the
                # generic action/transform branch. Shipped hand-written templates
                # (e.g. finance.tax_reconciliation.v1's ``resolve_inputs``) pass
                # BOTH an upload-path ref (``${cqt_files}``) and a fetched-path ref
                # (``${fetch_cqt_sources.cqt_files}``) into one merge step on purpose
                # — exactly ONE side is present per run-mode, so the other is
                # LEGITIMATELY None. Fail-loud here would break every such either/or
                # template. Fail-loud is scoped to ``ai_generated`` (LLM-composed)
                # steps, where a hallucinated ${ref} to a non-existent step is the
                # real silent-corruption hazard (see _run_ai_generated_step).
                resolved_inputs = wire_cells(_resolve_value(step.inputs, ctx.vars))  # Temporal cells
                if step.config:
                    resolved_inputs["_step_config"] = step.config
                # W6 / OQ-3 pre_action gate (generic activity path). A risky_action
                # step dispatched as a plain activity DOES reach the worker's
                # _enforce_risky_preconditions — but that gate dead-BLOCKS on the
                # missing pre_action audit (nothing emitted it; OQ-3). Emit it here
                # (the production writer) BEFORE _apply_risk_gate so an approved risky
                # action clears the precondition and an un-approved one is blocked.
                # Only fires for a step the build stamped risky_action=True.
                if getattr(step, "risky_action", False):
                    self._enforce_pre_action(step, ctx, (step.config or {}).get("skill_spec"))
                # MR-E (P1-1) RISK GATE PARITY. The Temporal worker gates every
                # generic-branch activity via WorkerRuntime.invoke (deny-by-default
                # for sensitive, full pre-condition chain for risky_action). The dev
                # executor used to call the activity DIRECTLY with no gate — a
                # parity hole that left sensitive/risky_action workers un-gated on
                # dev. Run the SAME shared gate here so the verdict is identical on
                # both engines. Returns a blocked result → fail-closed (raise so the
                # step records failed and the run does NOT proceed un-governed).
                block = self._apply_risk_gate(step, ctx, resolved_inputs)
                if block is not None:
                    raise PermissionError(block.error or "Policy gate blocked step")
                outputs = await fn(ctx.as_activity_ctx(), **activity_kwargs(fn, resolved_inputs))

            # Cohesive per-step record: pull the per-op trace (Log) + the
            # ai_generated branch's resolved inputs (stashed under `_inputs`) OUT of
            # outputs BEFORE the blackboard merge, so they don't pollute vars_ /
            # output_ref — they go only into run_steps.log_json / inputs_json.
            step_log = None
            if isinstance(outputs, dict):
                step_log = outputs.pop("_trace", None)
                _ai_inputs = outputs.pop("_inputs", None)
                if resolved_inputs is None and _ai_inputs is not None:
                    resolved_inputs = _ai_inputs

            if outputs:
                ctx.vars[step.id] = outputs
                if isinstance(outputs, dict):
                    for k, v in outputs.items():
                        ctx.vars.setdefault(k, v)

            activity_name = step.activity or step.id
            if activity_name in ("detect_anomalies", "reconcile_bi_cqt", "write_reports"):
                try:
                    maybe_attach_narrative(self, activity_name, ctx, outputs or {})
                except Exception as exc:
                    logger.warning("Narrative generation failed for %s/%s: %s", ctx.run_id, step.id, exc)

            # Persist a DISPLAY-READABLE record. The interpreter's outputs/inputs are
            # live pandas DataFrames / ReportArtifacts (kept verbatim in ctx.vars for
            # downstream ${ref}); ``jsonsafe_outputs`` coerces them to the SAME
            # structured records the Temporal engine persists (DataFrame → list[dict]),
            # so the per-step {inputs, outputs} record reads as DATA on BOTH engines
            # instead of a ``str(df)`` blob. (``_pluck_serializable`` kept the live obj
            # and let ``default=str`` render an unreadable frame repr — engine-divergent.)
            from .specs.run_skill_spec_exec import jsonsafe_outputs as _jsonsafe
            self.store.step_finished(
                sid, "succeeded",
                outputs=_jsonsafe(outputs) if outputs else {},
                inputs=_jsonsafe(resolved_inputs) if resolved_inputs else None,
                log=step_log)
            self._insert_contribution(ctx, step, sid)
            return outputs
        except _ApprovalRejected:
            self.store.step_finished(sid, "succeeded", outputs={"approval": "rejected"})
            raise
        except Exception as exc:
            self.store.step_finished(sid, "failed", error=str(exc))
            raise

    async def _handle_governance_gate(self, step, ctx) -> dict:
        """Thin wrapper for test patching compatibility."""
        return await handle_governance_gate(self, step, ctx, RunStatus)

    async def _handle_approval(self, wf, step, ctx) -> dict:
        """Thin wrapper for test patching compatibility."""
        return await handle_approval(self, wf, step, ctx, RunStatus)

    async def _run_ai_generated_step(self, step, ctx) -> dict:
        """Execute an AI-authored skill_spec via the skill-fidelity interpreter.

        The spec lives in ``step.config.skill_spec``; inputs are resolved from
        ``step.inputs`` (refs into ``ctx.vars`` — DataFrames stay in-memory).
        Fail-closed: an invalid spec / unknown op kind / unresolved ref / gated
        code-gen all raise and fail the step (never silent-green). This is the
        SAME interpreter the pre-activation trial uses.

        MR-A: the interpreter call + ``worker_invocations`` persistence live in the
        shared ``specs.run_skill_spec_exec.execute_skill_spec_step`` so the prod
        Temporal ``run_skill_spec`` activity runs the IDENTICAL path (structural
        parity — one implementation). The ``contributions`` row + ``run_steps``
        lifecycle stay in ``_run_step`` (generic, all step types).
        """
        from .specs.run_skill_spec_exec import execute_skill_spec_step

        config = step.config or {}
        spec = config.get("skill_spec")

        # W6 / OQ-3 pre_action gate (dev PARITY with the Temporal ai_generated
        # branch). The interpreter path bypasses WorkerRuntime.invoke, so a risky_action
        # publish composed as an ai_generated step would run UN-gated on dev. Emit the
        # worker.pre_action audit (production writer) + BLOCK unless approved BEFORE the
        # interpreter runs. Only fires for a step the build stamped risky_action=True.
        if getattr(step, "risky_action", False):
            self._enforce_pre_action(step, ctx, spec)

        # MR-M / P3-3: fail loud on a missing required ${ref} (Temporal body parity).
        resolved_inputs = ai_step_inputs(  # + the run inputs under ``_inputs``, like Temporal
            _resolve_value(step.inputs, ctx.vars, fail_loud=True) if step.inputs else {},
            getattr(ctx, "inputs", None))
        # ``store`` may be absent on a bare Executor (``Executor.__new__``, interpreter-only
        # unit tests): no worker_invocations write, no live fetch — same outputs.
        store = getattr(self, "store", None)
        tenant = self._resolve_run_tenant(ctx.run_id) if store is not None else None
        ai_outputs = await execute_skill_spec_step(
            spec,
            resolved_inputs,
            run_id=ctx.run_id,
            step_id=step.id,
            store=store,
            attempt=1, workspace=ctx.workspace,
            tenant_id=tenant,  # live fetch ops resolved like run_skill_spec (workflow.py):
            fetch=await resolve_live_fetch(spec, config.get("fetch"), run_id=ctx.run_id,
                                           step_id=step.id, inputs=resolved_inputs,
                                           store=store, tenant_id=tenant),
        )
        # Stash the RESOLVED inputs (the ${ref} values pulled from the blackboard =
        # upstream workers' outputs) so _run_step can record them in the cohesive
        # per-step row. _run_step pops `_inputs` (+ `_trace`) before the blackboard
        # merge, so this never leaks into vars_/output_ref.
        if isinstance(ai_outputs, dict) and resolved_inputs:
            ai_outputs.setdefault("_inputs", resolved_inputs)
        return ai_outputs

    def _resolve_run_tenant(self, run_id: str) -> str | None:
        """Best-effort tenant lookup for the run (stamped onto the invocation row
        so the Worker Work diagram + tenant-scoped reads see this node). Never
        raises — a missing/legacy run simply yields ``None``."""
        store = getattr(self, "store", None)
        if store is None:
            return None
        try:
            run = store.get_run(run_id)
        except Exception as exc:  # noqa: BLE001 - tenant stamp is best-effort
            logger.warning("tenant lookup failed for run %s: %s", run_id, exc)
            return None
        if isinstance(run, dict):
            t = run.get("tenant_id")
            return t if isinstance(t, str) and t else None
        return None

    def _enforce_pre_action(self, step: WorkflowStep, ctx: ExecutionContext,
                            spec: dict | None) -> None:
        """W6 / OQ-3 pre_action gate (dev engine). EMIT the ``worker.pre_action`` audit
        (production writer) + BLOCK a risky_action step unless approved, BEFORE it
        acts. Delegates to the SHARED ``workers.pre_action.evaluate_pre_action`` the
        Temporal ``emit_pre_action_audit`` activity uses, so the verdict is IDENTICAL
        on both engines (parity).

        Raises :class:`_ApprovalRejected` on a BLOCK — caught by ``_run_step``'s /
        ``_run_dag``'s handler which records the run 'succeeded' with
        ``{rejected_step, reason}`` (the SAME terminal outcome as the Temporal
        pre_action-block branch). The protected action never runs (the raise
        short-circuits the step before the interpreter dispatch)."""
        store = getattr(self, "store", None)
        if store is None:
            # No store (bare interpreter-only Executor in unit tests): nothing to
            # audit/gate against — the side-effecting publish path always carries a
            # store in production. Skip rather than false-block the interpreter tests.
            return
        from .workers.registry import worker_registry
        from .workers.pre_action import evaluate_pre_action

        verdict = evaluate_pre_action(
            store, worker_registry,
            run_id=ctx.run_id,
            step_id=step.id,
            capability=getattr(step, "capability", None) or "",
            worker_id=(spec or {}).get("skill_id") or "",
            action=getattr(step, "activity", None) or step.id,
        )
        if verdict.blocked:
            raise _ApprovalRejected(step.id, "pre_action_block")

    def _apply_risk_gate(self, step: WorkflowStep, ctx: ExecutionContext, resolved_inputs: dict,
                         *, capability: str | None = None, activity_name: str | None = None,
                         task_id: str | None = None):
        """Run the shared per-step risk gate (MR-E P1-1 parity with the worker).

        Resolves the step's spec by its declared ``capability`` (else activity
        name) and, if the spec is sensitive/risky_action, applies the
        deny-by-default policy gate. Returns a blocked ``WorkerResult`` or ``None``.
        A ``normal``-risk / unregistered step is never gated (returns ``None``).

        ``capability``/``activity_name``/``task_id`` may be passed explicitly to
        gate a dispatch whose binding differs from the step's own (MR-E P0: the
        approval step's ``on_approve`` branch dispatches a SEPARATE protected
        activity — e.g. ``resubmit_invoices`` with capability ``resubmit.einvoice``
        — that must be gated under its OWN capability, not the approval step's).
        """
        from .workers.registry import worker_registry
        from .workers.risk_gate import resolve_spec_and_gate
        from .workers.runtime import WorkerContext

        worker_ctx = WorkerContext(
            run_id=ctx.run_id,
            task_id=task_id or step.id,
            attempt=1,
            workspace=str(ctx.workspace),
            initiator=ctx.initiator,
            tenant_id=self._resolve_run_tenant(ctx.run_id),
        )
        return resolve_spec_and_gate(
            worker_registry,
            self.store,
            capability=capability if capability is not None else getattr(step, "capability", None),
            activity_name=activity_name if activity_name is not None else (step.activity or step.id),
            ctx=worker_ctx,
            inputs=resolved_inputs,
        )

    def _insert_contribution(self, ctx: ExecutionContext, step: WorkflowStep, sid: int) -> None:
        from .workers.registry import worker_registry
        skill_spec = worker_registry.find_by_activity(step.activity or step.id)
        worker_id = skill_spec.worker_id if skill_spec else "workflow_runtime"
        invocation_id = _compute_invocation_id(ctx.run_id, step.id, 1)
        try:
            with self.store._conn() as c:
                self.store._exec(c, "INSERT INTO contributions (run_id, step_id, invocation_id, worker_id, role, action, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (ctx.run_id, step.id, invocation_id, worker_id, "contributor", step.id, self.store._now()))
        except Exception as exc:
            logger.warning("Contribution insert failed: %s", exc)

    def _insert_approval_contribution(self, ctx: ExecutionContext, step: WorkflowStep, decision: dict) -> None:
        invocation_id = _compute_invocation_id(ctx.run_id, step.id, 1)
        comment = decision.get("comment") or ""
        try:
            with self.store._conn() as c:
                self.store._exec(c, "INSERT INTO contributions (run_id, step_id, invocation_id, worker_id, role, action, evidence_uri, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (ctx.run_id, step.id, invocation_id, "human_approver", "reviewer", step.id, comment if comment else None, self.store._now()))
        except Exception as exc:
            logger.warning("Approval contribution insert failed: %s", exc)


def _step_skill_type(step: WorkflowStep) -> str:
    """Map a workflow step's type to a worker skill_type (AgentKind removed).

    Returns "" for infra/coordination steps with no transform-skill_type.
    """
    t = (step.type or "").lower()
    if t == "approval":
        return "approval"
    if t in ("browser", "browser_action", "automation_browser", "fetch_worker"):
        return "fetch"
    if t == "mapping":
        return "mapping"
    if t in ("ai", "ai_reasoning"):
        return "narrative"
    if t in ("transform", "preview", "data_transform"):
        return "transform"
    if t in ("policy", "guardrail", "governance"):
        return "approval"
    if t in ("api", "http", "api_service"):
        return "action"
    return ""


def _pluck_serializable(obj: Any) -> Any:
    import json
    try:
        json.dumps(obj, default=str)
        return obj
    except TypeError:
        if isinstance(obj, dict):
            return {k: _pluck_serializable(v) for k, v in obj.items() if _is_jsonable(v)}
        if isinstance(obj, list):
            return [_pluck_serializable(v) for v in obj if _is_jsonable(v)]
        return str(obj)


def _is_jsonable(obj: Any) -> bool:
    import json
    try:
        json.dumps(obj, default=str)
        return True
    except TypeError:
        return False
