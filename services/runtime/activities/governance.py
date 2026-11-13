"""Governance activities — policy evaluation for governance_gate steps.

Registers the ``policy_evaluate`` activity that the workflow template
``finance.tax_reconciliation.v2`` (and others) reference via
``"activity": "policy_evaluate"`` on governance_gate steps.

Implementation delegates to ``PolicyEngine`` and persists a
``policy_decisions`` row for audit. Returns the decision payload that the
template consumes (effect, reason, policy_decision_id, etc.).
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any

import psycopg

from . import register

logger = logging.getLogger(__name__)

# Specific DB error class we expect from a policy_decisions write. We catch
# (log + re-raise) this — NOT a bare ``Exception`` — so a genuine DB fault is
# loud, while a non-DB programming error propagates untouched.
_DB_ERRORS = (psycopg.Error,)


def _decision_invocation_id(run_id: str | None, task_id: str | None, attempt: int = 1) -> str:
    """Deterministic invocation id for a governance decision — identical formula
    to ``WorkerRuntime._compute_invocation_id`` (``sha256(run_id:task_id:attempt)``)
    so the row this writes is the SAME one ``WorkerRuntime._evaluate_policy`` reads
    by ``invocation_id`` on the gate's next step."""
    raw = f"{run_id or ''}:{task_id or ''}:{attempt}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _persist_decision(
    run_id: str | None,
    decision_payload: dict,
    *,
    task_id: str | None = None,
    store: Any = None,
) -> str:
    """Persist a policy_decisions row via the DIALECT-AWARE store path.

    MR-E (P1-6) root-cause fix. The old write was SQLite-only — it bound ``?``
    placeholders + ``datetime('now')`` and targeted columns that DO NOT EXIST in
    the real ``policy_decisions`` schema (``decision_id``/``run_id``/
    ``policy_version``/``created_at``). On Postgres it raised "column does not
    exist", and a bare ``except`` SWALLOWED it — so NO policy_decisions row ever
    persisted on prod. This now:

      * binds via ``store._exec`` (the store rebinds ``?`` → the dialect
        placeholder; no ``datetime('now')`` — the row's ``decided_at`` defaults to
        NOW()/CURRENT_TIMESTAMP at the DB);
      * targets the ACTUAL schema columns (``invocation_id, policy_name, version,
        effect, reason, accountable_role, decision_hash, input_hash``) so it runs on
        BOTH dialects;
      * keys the row on the deterministic ``invocation_id`` the runtime gate reads;
      * does NOT swallow a real DB error — it catches the specific DB driver
        error classes (see ``_DB_ERRORS``), logs, and re-raises so the failure is
        loud (no more silent prod no-persist).

    Returns the ``invocation_id`` (used as the decision's stable key downstream).
    """
    invocation_id = _decision_invocation_id(run_id, task_id)
    if store is None:
        from services.runtime.store import Store
        store = Store()
    # Q1: 'escalate' is a legacy effect NOT in chk_policy_decisions_effect
    # ({allow,deny,require_human}); the phase4c migration already translated existing
    # rows. Normalize new writes identically so a policy that emits 'escalate' (e.g.
    # finance_resubmit_v1) does not violate the CHECK on Postgres (SQLite had no CHECK
    # and silently accepted it). 'escalate' == "a human must decide" → require_human.
    effect = decision_payload.get("effect")
    if effect == "escalate":
        effect = "require_human"
    try:
        with store._conn() as c:  # noqa: SLF001
            # Q2: a STANDALONE governance gate has no preceding WorkerRuntime invocation,
            # but policy_decisions.invocation_id FK-references worker_invocations. Seed the
            # gate's invocation under the sentinel '__governance__' worker (created by the
            # phase4c migration) so the decision row is FK-valid + auditable. ON CONFLICT
            # DO NOTHING leaves a real invocation (the non-standalone case) intact.
            store._exec(
                c,
                "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, status) "
                "VALUES (?, '__governance__', ?, 'succeeded') "
                "ON CONFLICT (invocation_id) DO NOTHING",
                (invocation_id, run_id),
            )
            store._exec(
                c,
                "INSERT INTO policy_decisions "
                "(invocation_id, policy_name, version, effect, reason, "
                " accountable_role, decision_hash, input_hash) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    invocation_id,
                    decision_payload.get("policy_name"),
                    decision_payload.get("policy_version") or "1.0",
                    effect,
                    decision_payload.get("reason"),
                    decision_payload.get("accountable_role"),
                    decision_payload.get("decision_hash"),
                    decision_payload.get("input_hash"),
                ),
            )
    except _DB_ERRORS as exc:
        # A real DB error (table missing on a mis-migrated env, constraint, type
        # mismatch) is NOT swallowed — log + re-raise so it surfaces loudly. The
        # governance gate downstream fail-closes when no decision row exists, so a
        # silent no-persist here would have re-opened the fail-OPEN hole MR-E shuts.
        logger.error(
            "policy_decisions persist FAILED (run=%s invocation=%s): %s",
            run_id, invocation_id, exc,
        )
        raise
    return invocation_id


@register("policy_evaluate")
async def policy_evaluate(
    ctx: dict,
    *,
    policy: str,
    action: str,
    run_id: str | None = None,
    **kwargs: Any,
) -> dict:
    """Evaluate a named policy and return decision payload.

    Inputs (from workflow step ``inputs``):
      - ``policy``       — policy name (e.g. ``finance_resubmit_v1``)
      - ``action``       — action being gated (e.g. ``resubmit_invoices``)
      - ``logic_result`` — domain-specific context passed by the template (optional)

    Returns dict consumed by the template's governance_gate output:
      ``{effect, reason, policy_name, policy_version, accountable_role,
         policy_decision_id}``
    """
    from services.runtime.workers.policy_engine import PolicyEngine
    from services.api.config import get_policies_dir

    engine = PolicyEngine(policies_dir=get_policies_dir())
    # PolicyEngine.evaluate signature: (action, context) → PolicyDecision
    policy_context = {k: v for k, v in kwargs.items() if not k.startswith("_")}
    decision = engine.evaluate(action, context=policy_context)

    payload = {
        "effect": decision.effect,
        "reason": decision.reason,
        "policy_name": decision.policy_name,
        "policy_version": decision.policy_version,
        "accountable_role": decision.accountable_role,
        "input_hash": decision.input_hash,
        "decision_hash": decision.decision_hash,
    }
    # Reuse the activity's store + the gate's task_id (passed in inputs as
    # ``_task_id``) so the persisted row keys on the SAME ``invocation_id`` the
    # runtime gate reads on the next step. Falls back to the deterministic id.
    inner_inputs = ctx.get("inputs") if isinstance(ctx, dict) else None
    task_id = None
    if isinstance(inner_inputs, dict):
        task_id = inner_inputs.get("_task_id")
    store = ctx.get("store") if isinstance(ctx, dict) else None
    decision_id = _persist_decision(
        run_id or ctx.get("run_id"), payload, task_id=task_id, store=store,
    )
    payload["policy_decision_id"] = decision_id
    logger.info(
        "policy_evaluate: %s/%s → %s (decision_id=%s)",
        policy, action, decision.effect, decision_id,
    )
    return payload
