"""WorkerRuntime — the central invocation contract for multi-worker workflows.

Implements the 11-step invoke pseudo-code from plan §4E:
1. Resolve invocation_id (deterministic from run_id:task_id:attempt)
2. Check idempotency (return cached if succeeded)
3. Input schema validation
4. Policy gate (only if risk_level in {sensitive, risky_action})
5. Pre-action audit + idempotency keys (only if risky_action)
6. Dispatch via Adapter Registry
7. Output schema validation
8. Contributions + handoff persistence
9. Post-action audit
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from services.runtime.workers.registry import Worker
from services.runtime.store import Store
from services.runtime.workers.runtime_adapters import (
    WorkerHandler,  # noqa: F401 — re-exported for test fixtures (test_ma0_schemas)
    ADAPTER_REGISTRY,
)

logger = logging.getLogger("agentos.runtime")


class WorkerContext(BaseModel):
    """Frozen per-invocation context passed to every worker invocation."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    task_id: str
    workflow_id: str = ""
    capability: str = ""
    requested_worker_id: str | None = None
    actor: str | None = None
    roles: list[str] = []
    correlation_id: str | None = None
    invocation_id: str | None = None
    attempt: int = 1
    policy_context: dict[str, Any] = {}
    schema_refs: dict[str, str] = {}
    workspace: str = "/tmp"
    initiator: str | None = None
    tenant_id: str | None = None


class WorkerResult(BaseModel):
    """Standardized result from any worker invocation."""

    status: Literal["succeeded", "failed", "skipped", "waiting", "blocked"]
    outputs: dict[str, Any] = {}
    evidence_refs: list[str] = []
    handoff_message: str | None = None
    error_code: str | None = None
    error_detail: str | None = None
    output_hash: str | None = None
    invocation_id: str | None = None

    @property
    def output(self) -> dict[str, Any] | None:
        return self.outputs or None

    @property
    def error(self) -> str | None:
        if self.error_code and self.error_detail:
            return f"{self.error_code}: {self.error_detail}"
        return self.error_code or self.error_detail

    @classmethod
    def model_validate(cls, obj: Any, *args: Any, **kwargs: Any) -> "WorkerResult":
        if isinstance(obj, dict):
            obj = dict(obj)
            if "output" in obj and "outputs" not in obj:
                val = obj.pop("output")
                obj["outputs"] = val if isinstance(val, dict) else ({} if val is None else {"value": val})
            if "error" in obj and "error_detail" not in obj and "error_code" not in obj:
                obj["error_detail"] = obj.pop("error")
        return super().model_validate(obj, *args, **kwargs)

    def __init__(self, **data: Any) -> None:
        if "output" in data and "outputs" not in data:
            val = data.pop("output")
            data["outputs"] = val if isinstance(val, dict) else ({} if val is None else {"value": val})
        if "error" in data and "error_detail" not in data and "error_code" not in data:
            data["error_detail"] = data.pop("error")
        super().__init__(**data)


def _compute_invocation_id(run_id: str, task_id: str, attempt: int) -> str:
    """Deterministic invocation_id from sha256(run_id:task_id:attempt)[:32]."""
    raw = f"{run_id}:{task_id}:{attempt}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _decode_output_refs(raw: Any) -> list[Any]:
    """Decode the ``handoff_events.output_refs`` column into a Python list,
    defensively across dialects.

    On Postgres the column is ``JSONB`` → psycopg returns the already-decoded
    Python ``list``. On the legacy/SQLite path it is ``TEXT`` holding a
    ``json.dumps`` string. Anything else (None / unexpected scalar) degrades to an
    empty list — never raises (a corrupt evidence pointer must not break a cache
    hit)."""
    if raw is None:
        return []
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        try:
            decoded = json.loads(raw)
        except (TypeError, ValueError):
            return []
        return decoded if isinstance(decoded, list) else []
    return []


def _resolve_contribution_role(spec: Worker, adapter_type: str) -> str:
    if adapter_type == "human_task":
        return "reviewer"
    if spec.worker_id == "governance_finance_v1":
        return "accountable"
    return "contributor"


class WorkerRuntime:
    """Central runtime that orchestrates worker invocations."""

    def __init__(self, store: Store | None = None) -> None:
        self.store = store

    async def invoke(
        self,
        spec: Worker,
        ctx: WorkerContext,
        inputs: dict[str, Any],
    ) -> WorkerResult:
        """Execute the 11-step invocation contract."""
        invocation_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)

        if self.store:
            cached = self._check_cached_invocation(invocation_id)
            if cached is not None:
                return cached
            # MR-M / P0-5-residual (single-flight): the first cache check above is a
            # fast un-locked path (the common case: no concurrent twin). When it
            # MISSES, take the per-invocation advisory lock and RUN THE REAL WORK
            # under it (double-checked locking). Two concurrent invocations sharing
            # one invocation_id (Temporal at-least-once + parallel branches) then
            # serialize on the lock: the WINNER executes the adapter + persists; the
            # LOSER blocks, re-checks the cache INSIDE the lock, and returns the
            # winner's succeeded output — it NEVER re-executes the adapter. The lock
            # is fail-safe (a lock error degrades to today's unlocked behaviour).
            with self.store.invocation_singleflight(invocation_id):
                cached = self._check_cached_invocation(invocation_id)
                if cached is not None:
                    return cached
                return await self._invoke_locked(spec, ctx, inputs, invocation_id)

        return await self._invoke_locked(spec, ctx, inputs, invocation_id)

    async def _invoke_locked(
        self,
        spec: Worker,
        ctx: WorkerContext,
        inputs: dict[str, Any],
        invocation_id: str,
    ) -> WorkerResult:
        """Steps 3-9 of the contract — run under the single-flight lock when a store
        is present (the cache re-check happened in :meth:`invoke`). Split out so the
        store-less path (no lock, no cache) and the locked store path share ONE body
        with zero duplication."""
        input_schema_ref = inputs.get("_input_schema_ref")
        if input_schema_ref:
            validation_err = self._validate_input(input_schema_ref, inputs)
            if validation_err:
                return WorkerResult(status="failed", error=validation_err, invocation_id=invocation_id)

        risk_level = getattr(spec, "risk_level", "normal")

        # Record the invocation row BEFORE evaluating policy so any policy_decision
        # persisted during the gate has its FK parent (worker_invocations) present.
        # PostgreSQL enforces policy_decisions_invocation_id_fkey; the prior order
        # (persist the decision, THEN record the invocation) violated it whenever a
        # sensitive/risky worker was gated, and left the later on-approve gate path
        # with no invocation row to reference. SQLite never enforced the FK, masking
        # this. Recording first also gives blocked/escalated invocations an audit row.
        if self.store:
            self._record_invocation_start(spec, ctx, invocation_id)

        if risk_level in ("sensitive", "risky_action"):
            policy_result = self._evaluate_policy(spec, ctx, invocation_id, inputs)
            if policy_result is not None:
                return policy_result

        if risk_level == "risky_action":
            block_result = self._enforce_risky_preconditions(spec, ctx, inputs, invocation_id)
            if block_result is not None:
                return block_result

        adapter_type = inputs.get("_adapter_type", "activity")
        adapter = ADAPTER_REGISTRY.get(adapter_type)
        if adapter is None:
            return WorkerResult(status="failed", error=f"Unknown adapter type: {adapter_type}", invocation_id=invocation_id)

        if "_store" not in inputs and self.store is not None:
            inputs = {**inputs, "_store": self.store}

        # R-08: consult worker memory (semantic + episodic) before reasoning.
        # Opt-in — only when the caller injected a TypedMemoryStore via `_memory`
        # and the context carries a tenant. Best-effort: never blocks the run.
        mem = inputs.get("_memory")
        if mem is not None and ctx.tenant_id:
            mem_ctx = self._consult_memory(mem, spec, ctx, inputs)
            if mem_ctx:
                inputs = {**inputs, "_memory_context": mem_ctx}

        try:
            output = await adapter.execute(spec, ctx, inputs)
        except Exception as exc:
            # Issue #8 (P1): preserve the raising exception's CLASS NAME as
            # error_code so the worker can map it to ApplicationError.type and the
            # fetch RetryPolicy's non_retryable_error_types (ValueError,
            # PermissionError) still gates. The runtime contract never re-raises;
            # without this, every adapter failure collapses to error_code=None →
            # ApplicationError.type="WorkerFailed" → deterministic
            # session-expired / access-denied errors get retried 3x instead of
            # failing fast. error_detail still carries the human-readable message.
            if self.store:
                self._record_invocation_finish(invocation_id, "failed", error=str(exc))
            return WorkerResult(
                status="failed",
                error_code=type(exc).__name__,
                error_detail=str(exc),
                invocation_id=invocation_id,
            )

        output_schema_ref = inputs.get("_output_schema_ref")
        if output_schema_ref:
            out_err = self._validate_output(output_schema_ref, output)
            if out_err:
                if self.store:
                    self._record_invocation_finish(invocation_id, "failed", error=out_err)
                return WorkerResult(status="failed", error=out_err, invocation_id=invocation_id)

        result = WorkerResult(status="succeeded", output=output, invocation_id=invocation_id)

        # R-08: record the successful action as an episode (payload redacted by
        # the store). Opt-in + best-effort, mirroring the recall hook above.
        if mem is not None and ctx.tenant_id:
            self._record_memory_episode(mem, spec, ctx, output)

        if self.store:
            adapter_type_for_role = inputs.get("_adapter_type", "activity")
            await self._persist_contribution_and_handoff(spec, ctx, invocation_id, result, adapter_type_for_role)

        if self.store:
            self._record_invocation_finish(invocation_id, "succeeded", output=output)

        return result

    # ── Memory hooks (R-08) ─────────────────────────────────────────────

    def _consult_memory(self, mem: Any, spec: Worker, ctx: WorkerContext, inputs: dict[str, Any]) -> dict[str, Any]:
        """Recall semantic + episodic memory for this worker before reasoning."""
        from services.runtime.workers.memory_hooks import recall_context
        query = inputs.get("_memory_query") or ctx.capability or ""
        return recall_context(mem, spec.worker_id, query, run_id=ctx.run_id)

    def _record_memory_episode(self, mem: Any, spec: Worker, ctx: WorkerContext, output: dict[str, Any]) -> None:
        """Record the completed action as a redacted episode (best-effort)."""
        from services.runtime.workers.memory_hooks import record_episode
        payload = {
            "capability": ctx.capability,
            "task_id": ctx.task_id,
            "outputs": output,
        }
        record_episode(mem, spec.worker_id, ctx.run_id, "worker.action", payload)

    # ── Internal helpers ────────────────────────────────────────────────

    def _check_cached_invocation(self, invocation_id: str) -> WorkerResult | None:
        # MR-D / P0-5: on an at-least-once retry (same invocation_id), return the
        # REAL persisted output (deserialized from output_json) so downstream
        # steps (reconciliation) see the actual prior data — NOT a {_cached:True}
        # sentinel that silently drops the fetch/worker result.
        #
        # output_hash is kept for the audit/diagram overlay; the cache hit value
        # comes from output_json. A NULL output_json (legacy row written before
        # the MR-D migration, OR a succeeded row whose output was empty) is NOT a
        # safe cache value — returning an empty sentinel would make downstream
        # operate on nothing. So we fall back to re-running (return None), which
        # is the data-preserving choice: re-execution recomputes the output and
        # re-persists it (the UPDATE in _record_invocation_finish is idempotent on
        # the invocation_id PK row already INSERTed by _record_invocation_start).
        with self.store._conn() as c:
            row = self.store._fetchone(c, "SELECT status, output_json FROM worker_invocations WHERE invocation_id=?", (invocation_id,))
        if row is None:
            return None
        from services.runtime.workers.db import as_dict
        r = as_dict(row)
        if r.get("status") != "succeeded":
            return None
        raw = r.get("output_json")
        if raw is None:
            # No re-readable output persisted (legacy row) → re-run rather than
            # return empty data.
            return None
        try:
            output = json.loads(raw)
        except (TypeError, ValueError):
            # Corrupt/unparseable persisted output → re-run (fail-safe, never
            # hand downstream a malformed sentinel).
            return None
        if not isinstance(output, dict):
            output = {"value": output}
        # MR-M / P0-5-residual (cache fidelity): a cache hit must restore the FULL
        # WorkerResult — not just ``outputs``. The first invocation persisted its
        # ``handoff_message`` + ``evidence_refs`` into the ``handoff_events`` row
        # (the SoT for the handoff/contribution chain); returning them as an empty
        # ``[]`` / ``None`` on the retry would silently DROP the prior handoff
        # narrative + evidence pointers, so a downstream step (or the run-detail
        # Worker Work diagram) reading the cached result loses the accountability
        # trail. Re-read the latest handoff_events row for this invocation and
        # reconstruct those fields. No schema change — handoff_events stays the SoT.
        #
        # Fallback (no row): keep today's behaviour — evidence_refs=[] /
        # handoff_message=None — and do NOT re-run (the succeeded output is the
        # authoritative cache value; a missing handoff row is the normal case for a
        # 'normal'-risk worker whose async handoff write hadn't flushed, or for a
        # legacy pre-handoff invocation).
        handoff_message: str | None = None
        evidence_refs: list[Any] = []
        try:
            with self.store._conn() as c:
                hrow = self.store._fetchone(
                    c,
                    "SELECT message, output_refs, status FROM handoff_events "
                    "WHERE invocation_id=? ORDER BY id DESC LIMIT 1",
                    (invocation_id,),
                )
            if hrow is not None:
                h = as_dict(hrow)
                msg = h.get("message")
                # Empty string message → treat as no handoff narrative (the write
                # path stores ``handoff_message or ""``), preserving the original
                # ``None`` semantics.
                handoff_message = msg if msg else None
                evidence_refs = _decode_output_refs(h.get("output_refs"))
        except Exception as exc:  # noqa: BLE001 - handoff restore is best-effort;
            # never fail the cache hit (the succeeded output is authoritative).
            logger.warning(
                "handoff restore on cache hit failed (invocation=%s): %s",
                invocation_id, exc)
        return WorkerResult(
            status="succeeded", output=output, invocation_id=invocation_id,
            handoff_message=handoff_message, evidence_refs=evidence_refs,
        )

    def _validate_input(self, ref: str, inputs: dict[str, Any]) -> str | None:
        from services.runtime.schemas import resolve
        try:
            model_cls = resolve(ref)
        except KeyError as e:
            return str(e)
        try:
            model_cls.model_validate(inputs)
        except Exception as e:
            return f"Input validation failed: {e}"
        return None

    def _validate_output(self, ref: str, output: dict[str, Any]) -> str | None:
        from services.runtime.schemas import resolve
        try:
            model_cls = resolve(ref)
        except KeyError as e:
            return str(e)
        try:
            model_cls.model_validate(output)
        except Exception as e:
            return f"Output validation failed: {e}"
        return None

    def _evaluate_policy(self, spec: Worker, ctx: WorkerContext, invocation_id: str, inputs: dict[str, Any] | None = None) -> WorkerResult | None:
        # MR-E (P1-10) DENY-BY-DEFAULT for sensitive/risky_action.
        #
        # Without a store we cannot read OR record a policy decision, so a
        # sensitive/risky_action action MUST NOT proceed un-governed — fail CLOSED
        # (config-default: deny when uncertain).
        if not self.store:
            return WorkerResult(
                status="blocked", error_code="precondition_missing",
                error_detail="Policy gate cannot evaluate without a store — denied (fail-closed)",
                invocation_id=invocation_id,
            )
        with self.store._conn() as c:
            row = self.store._fetchone(c, "SELECT effect FROM policy_decisions WHERE invocation_id=?", (invocation_id,))

        if row is None:
            # P1-10 ROOT-CAUSE FIX. The gate used to SELF-GRANT ``allow`` for a
            # sensitive action with no prior decision — a BLIND allow that
            # evaluated NOTHING (fail-OPEN: a policy that should deny/escalate the
            # worker never ran). Replace the blind allow with REAL policy evaluation
            # (deny-by-default = never allow without evaluating). The DSL policy
            # engine returns the matching policy's effect, or ``allow`` only when NO
            # policy matches. Evaluation FAILURE itself fails CLOSED (block) — we
            # never proceed on an un-evaluable sensitive action.
            decision = self._evaluate_via_engine(spec, ctx, inputs or {})
            effect = decision.get("effect", "deny")
            reason = decision.get("reason") or f"policy evaluation → {effect}"
            self._persist_policy_decision(spec, ctx, invocation_id, effect, reason=reason, decision=decision)
            return self._gate_verdict(spec, effect, reason, invocation_id, persisted=False)

        effect = row["effect"] if isinstance(row, dict) else dict(row)["effect"]
        return self._gate_verdict(spec, effect, reason=None, invocation_id=invocation_id, persisted=True)

    def _gate_verdict(self, spec: Worker, effect: str, reason: str | None,
                      invocation_id: str, *, persisted: bool) -> WorkerResult | None:
        """Translate a policy effect into the step-4 gate verdict (fail-closed).

        ``deny`` ALWAYS blocks. ``allow`` ALWAYS clears (risky_action still runs the
        precondition chain next — never cleared by policy evaluation alone).
        ``escalate``/``require_human`` BLOCKS for a ``sensitive`` action (unresolved
        human gate), but for ``risky_action`` it DEFERS to
        ``_enforce_risky_preconditions`` — whose human-approval leg is exactly what
        resolves the require_human (matching that chain's own rule: escalate is
        acceptable, only deny blocks). Without this defer,
        ``risky_worker_human_review_v1`` would permanently block a legitimate
        post-approval resubmit even after a human approved it.
        """
        if effect == "allow":
            return None
        risk_level = getattr(spec, "risk_level", "normal")
        if effect != "deny" and risk_level == "risky_action":
            return None  # defer require_human/escalate to the precondition chain
        detail = "Policy denied" if effect == "deny" else f"Policy requires human review (effect={effect})"
        kwargs: dict[str, Any] = {}
        if not persisted and reason:
            kwargs["handoff_message"] = f"Policy gate blocked: {reason}"
        return WorkerResult(
            status="blocked", error_code="precondition_missing", error_detail=detail,
            invocation_id=invocation_id, **kwargs,
        )

    def _evaluate_via_engine(self, spec: Worker, ctx: WorkerContext, inputs: dict[str, Any]) -> dict[str, Any]:
        """Evaluate the DSL policy engine for a sensitive/risky_action action with
        no prior recorded decision. Returns the full decision dict (effect, reason,
        accountable_role, policy_name, policy_version, decision_hash, input_hash).

        Deny-by-default semantics: a policy that MATCHES the action wins its
        declared effect (deny / require_human → block); when NO policy matches the
        result is ``allow`` — but only AFTER evaluating, never a blind self-grant.
        Any failure of the evaluation itself fails CLOSED → ``deny``."""
        try:
            from services.runtime.workers.governance_worker import GovernanceWorker

            # Strip private (_-prefixed) inputs from the policy context; expose the
            # worker risk_level so risk-targeting policies (risky_worker_human_review_v1)
            # match.
            public_inputs = {k: v for k, v in inputs.items() if not k.startswith("_")}
            invocation = {
                "invocation": {"id": ctx.invocation_id, "input": public_inputs},
                "worker": {"risk_level": spec.risk_level, "kind": spec.skill_type, "worker_id": spec.worker_id},
                "tenant": {"id": ctx.tenant_id},
                "task": {"id": ctx.task_id},
            }
            worker = GovernanceWorker(store=None)  # no double-persist: the gate persists the row
            decision = worker.decide(invocation, run_id=ctx.run_id, task_id=ctx.task_id, attempt=ctx.attempt)
            # Normalise a fail-safe effect so callers never read a missing key.
            decision.setdefault("effect", "deny")
            if not decision.get("reason"):
                decision["reason"] = f"policy evaluation → {decision['effect']}"
            return decision
        except Exception as exc:  # noqa: BLE001 - evaluation failure fails CLOSED
            logger.error("policy evaluation failed for %s (run=%s) — denying (fail-closed): %s", spec.worker_id, ctx.run_id, exc)
            return {"effect": "deny", "reason": f"policy evaluation error (fail-closed): {exc}"}

    def _enforce_risky_preconditions(self, spec: Worker, ctx: WorkerContext, inputs: dict[str, Any], invocation_id: str) -> WorkerResult | None:
        if not self.store:
            return WorkerResult(status="blocked", error_code="precondition_missing", error_detail="No store — cannot verify risky preconditions", invocation_id=invocation_id)

        with self.store._conn() as c:
            audit_row = self.store._fetchone(c, "SELECT id FROM audit_events WHERE run_id=? AND event_type=?", (ctx.run_id, "worker.pre_action"))
        if audit_row is None:
            return WorkerResult(status="blocked", error_code="precondition_missing", error_detail="Missing pre-action audit for risky action", handoff_message="An Long blocked: missing pre-action audit", invocation_id=invocation_id)

        with self.store._conn() as c:
            policy_row = self.store._fetchone(c, "SELECT effect FROM policy_decisions WHERE invocation_id=?", (invocation_id,))
            if policy_row is None:
                policy_row = self.store._fetchone(c, "SELECT effect FROM policy_decisions pd JOIN worker_invocations ai ON ai.invocation_id = pd.invocation_id WHERE ai.run_id=? ORDER BY pd.id DESC LIMIT 1", (ctx.run_id,))
            if policy_row is None:
                all_pd = self.store._fetchall(c, "SELECT effect FROM policy_decisions WHERE invocation_id IN (SELECT invocation_id FROM worker_invocations WHERE run_id=?)", (ctx.run_id,))
                if all_pd:
                    policy_row = all_pd[0]

        if policy_row is None:
            return WorkerResult(status="blocked", error_code="precondition_missing", error_detail="Missing policy decision for risky action", handoff_message="An Long blocked: missing policy decision", invocation_id=invocation_id)
        effect = policy_row["effect"] if isinstance(policy_row, dict) else dict(policy_row)["effect"]
        if effect == "deny":
            return WorkerResult(status="blocked", error_code="precondition_missing", error_detail="Policy denied risky action", handoff_message="An Long blocked: policy denied", invocation_id=invocation_id)

        entities = inputs.get("_entities", [])
        if entities:
            with self.store._conn() as c:
                for ent in entities:
                    ent_key = f"{ctx.run_id}:{ctx.task_id}:{ent.get('type', '')}:{ent.get('id', '')}"
                    key_hash = hashlib.sha256(ent_key.encode()).hexdigest()
                    row = self.store._fetchone(c, "SELECT key FROM idempotency_keys WHERE key=?", (key_hash,))
                    if row is None:
                        return WorkerResult(status="blocked", error_code="precondition_missing", error_detail="Missing idempotency key for entity", handoff_message="An Long blocked: missing idempotency key", invocation_id=invocation_id)

        with self.store._conn() as c:
            approval_row = self.store._fetchone(c, "SELECT status FROM approvals WHERE run_id=? AND status='approved'", (ctx.run_id,))
        if approval_row is None:
            return WorkerResult(status="blocked", error_code="precondition_missing", error_detail="Missing human approval for risky action", handoff_message="An Long blocked: missing human approval", invocation_id=invocation_id)
        return None

    def _persist_policy_decision(self, spec: Worker, ctx: WorkerContext, invocation_id: str, effect: str, reason: str = "", accountable_role: str = "", decision: dict[str, Any] | None = None) -> None:
        # Dialect-aware write via store._exec (``?`` rebound to the dialect
        # placeholder by the store). Columns match the real policy_decisions
        # schema (id, invocation_id, policy_name, version, effect, reason,
        # accountable_role, decision_hash, input_hash) on BOTH dialects.
        #
        # MR-E (P2 audit provenance): when the evaluation returned a real DSL
        # decision dict, bind its REAL policy_name / policy_version /
        # decision_hash / input_hash so the audit row records WHICH named policy
        # fired (e.g. ``risky_worker_human_review_v1``) and its hashes — not the old
        # hardcoded ``default``/``1.0``/``""``. Falls back to the safe literals only
        # when no decision dict is available (e.g. a direct call without one).
        d = decision or {}
        # PG CHECK parity (chk_policy_decisions_effect ∈ {allow,deny,require_human}):
        # normalize the legacy 'escalate' effect to 'require_human' IDENTICALLY to
        # activities.governance._persist_decision, so BOTH writers to
        # policy_decisions.effect satisfy the same constraint. Today's DSL policies
        # emit 'require_human' (this is never reached with 'escalate'), but the prior
        # asymmetry — one writer normalizing, this one binding the effect raw — would
        # let a future/legacy DSL 'escalate' effect RAISE the CHECK on Postgres here
        # while SQLite silently accepted it. 'escalate' == "a human must decide".
        if effect == "escalate":
            effect = "require_human"
        policy_name = d.get("policy_name") or "default"
        version = d.get("policy_version") or "1.0"
        accountable = d.get("accountable_role") or accountable_role or None
        decision_hash = d.get("decision_hash")
        input_hash = d.get("input_hash") or ""
        with self.store._conn() as c:
            self.store._exec(c, "INSERT INTO policy_decisions (invocation_id, policy_name, version, effect, reason, accountable_role, decision_hash, input_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (invocation_id, policy_name, version, effect, reason or effect, accountable, decision_hash, input_hash))

    def _record_invocation_start(self, spec: Worker, ctx: WorkerContext, invocation_id: str) -> None:
        # Phase-2a: stamp tenant_id directly (ctx carries the tenant) so the audit
        # row is tenant-scopable without a join; backfill covers legacy rows.
        with self.store._conn() as c:
            self.store._exec(c, "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, task_id, attempt, status, correlation_id, display_name_at_decision, started_at, tenant_id) VALUES (?, ?, ?, ?, ?, 'running', ?, ?, ?, ?) ON CONFLICT (invocation_id) DO UPDATE SET status='running', started_at=?", (invocation_id, spec.worker_id, ctx.run_id, ctx.task_id, ctx.attempt, ctx.correlation_id or "", spec.display_name, self.store._now(), ctx.tenant_id or "", self.store._now()))

    def _record_invocation_finish(self, invocation_id: str, status: str, output: dict[str, Any] | None = None, error: str | None = None) -> None:
        # MR-D / P0-5: persist the REAL output (JSON TEXT) alongside its hash so a
        # later at-least-once retry (same invocation_id) can return the actual
        # prior output from the cache instead of a {_cached:True} sentinel that
        # silently drops data. output_hash stays for the diagram/audit overlay.
        output_hash = ""
        output_json: str | None = None
        if output:
            serialized = json.dumps(output, sort_keys=True, default=str)
            output_hash = hashlib.sha256(serialized.encode()).hexdigest()[:16]
            # Store as a plain JSON string (never bind a dict into a TEXT column).
            output_json = json.dumps(output, default=str)
        with self.store._conn() as c:
            self.store._exec(c, "UPDATE worker_invocations SET status=?, output_hash=?, output_json=?, finished_at=?, error_code=? WHERE invocation_id=?", (status, output_hash, output_json, self.store._now(), error, invocation_id))

    def _persist_contribution(self, spec: Worker, ctx: WorkerContext, invocation_id: str) -> None:
        role = _resolve_contribution_role(spec, "activity")
        with self.store._conn() as c:
            self.store._exec(c, "INSERT INTO contributions (run_id, step_id, invocation_id, worker_id, role, action, evidence_uri, decided_at, tenant_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (ctx.run_id, ctx.task_id, invocation_id, spec.worker_id, role, ctx.task_id, None, self.store._now(), ctx.tenant_id))

    async def _persist_contribution_and_handoff(self, spec: Worker, ctx: WorkerContext, invocation_id: str, result: "WorkerResult", adapter_type: str) -> None:
        risk_level = getattr(spec, "risk_level", "normal")
        if risk_level == "normal":
            asyncio.create_task(self._do_persist_contribution_and_handoff(spec, ctx, invocation_id, result, adapter_type))
        else:
            await self._do_persist_contribution_and_handoff(spec, ctx, invocation_id, result, adapter_type)

    async def _do_persist_contribution_and_handoff(self, spec: Worker, ctx: WorkerContext, invocation_id: str, result: "WorkerResult", adapter_type: str) -> None:
        role = _resolve_contribution_role(spec, adapter_type)
        evidence_uri = result.evidence_refs[0] if result.evidence_refs else None

        def _insert() -> None:
            with self.store._conn() as c:
                self.store._exec(c, "INSERT INTO contributions (run_id, step_id, invocation_id, worker_id, role, action, evidence_uri, decided_at, tenant_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (ctx.run_id, ctx.task_id, invocation_id, spec.worker_id, role, ctx.task_id, evidence_uri, self.store._now(), ctx.tenant_id))
                if result.handoff_message is not None or result.status in ("succeeded", "failed", "skipped"):
                    self.store._exec(c, "INSERT INTO handoff_events (invocation_id, from_worker_id, to_worker_id, to_capability, message, output_refs, status, created_at, tenant_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (invocation_id, spec.worker_id, None, None, result.handoff_message or "", json.dumps(result.evidence_refs), result.status, self.store._now(), ctx.tenant_id))

        await asyncio.to_thread(_insert)
