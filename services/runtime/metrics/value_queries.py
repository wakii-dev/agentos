"""Tenant-scoped, read-only SQL helpers for the value-metrics pipeline (T-02).

These functions take a ``store`` (PgStore, Postgres-only per rules.md §5)
and a ``tenant_id`` and return plain dict rows.

The tenant source of truth is the chain claim recorded at run start
(``inputs_json['chain']``), mirroring ``routes_runs_views._run_chain``. We also
``COALESCE`` the convenience ``runs.tenant_id`` column (backfilled by the
migration) so that scans stay correct even before backfill completes.

ALL queries are parameterized — never f-string interpolate ``tenant_id`` or any
filter value (security guardrail §4.1).
"""
from __future__ import annotations

from typing import Any

# A window is a (start_iso, end_iso) pair of timezone-aware ISO timestamps.
Window = tuple[str, str]


def _tenant_expr(store: Any) -> str:
    """SQL expression that yields a run's tenant.

    Prefers the indexed ``runs.tenant_id`` column, falling back to the chain
    claim embedded in ``inputs_json`` (the authoritative source).
    """
    return "COALESCE(r.tenant_id, r.inputs_json->>'chain')"


def _has_runs_tenant_column(store: Any) -> bool:
    """Whether ``runs`` has the ``tenant_id`` column (added by migration).

    The Postgres migration adds it idempotently, so this is normally True. Kept
    defensive so a pre-migration DB still answers (falls back to the JSON claim
    only).
    """
    try:
        with store._conn() as c:
            store._fetchone(c, "SELECT r.tenant_id FROM runs r LIMIT 0", ())
        return True
    except Exception:
        return False


def _tenant_expr_safe(store: Any) -> str:
    if _has_runs_tenant_column(store):
        return _tenant_expr(store)
    # No column yet → JSON claim only.
    return "r.inputs_json->>'chain'"


def _domain_expr(store: Any) -> str:
    """SQL expression yielding a run's domain from ``inputs_json``."""
    return "r.inputs_json->>'domain'"


def _apply_filters(store: Any, sql: str, params: list[Any], *,
                   workflow_id: str | None, domain: str | None) -> str:
    """Append optional workflow_id / domain predicates (parameterized)."""
    if workflow_id:
        sql += " AND r.workflow_id = %s"
        params.append(workflow_id)
    if domain:
        sql += f" AND {_domain_expr(store)} = %s"
        params.append(domain)
    return sql


def step_outcomes(store: Any, *, tenant_id: str, window: Window,
                  workflow_id: str | None = None, domain: str | None = None) -> list[dict]:
    """Per-step outcome rows for automation/escalation math (R-01/R-03).

    Returns one row per run_step within the window for the tenant, annotated
    with whether the step is a "decision" step and whether it auto-completed.

    A step is a DECISION step when it is an approval/worker step OR it produced a
    policy decision with effect escalate/deny. It AUTO-COMPLETED when it finished
    ``completed``/``succeeded`` AND raised no approval AND was not escalated/denied.
    """
    texpr = _tenant_expr_safe(store)
    # LEFT JOIN approvals (per step) and policy_decisions (via invocation→run).
    # We aggregate booleans in Python to keep the SQL portable across dialects.
    sql = (
        "SELECT rs.run_id AS run_id, rs.step_id AS step_id, rs.step_type AS step_type, "
        "rs.status AS status, "
        "(SELECT COUNT(*) FROM approvals a WHERE a.run_id = rs.run_id "
        " AND a.step_id = rs.step_id) AS approval_count, "
        "(SELECT COUNT(*) FROM policy_decisions pd "
        " JOIN worker_invocations ai ON ai.invocation_id = pd.invocation_id "
        " WHERE ai.run_id = rs.run_id AND ai.task_id = rs.step_id "
        " AND pd.effect IN ('escalate','deny')) AS escalate_deny_count, "
        "r.workflow_id AS workflow_id "
        "FROM run_steps rs "
        "JOIN runs r ON r.run_id = rs.run_id "
        f"WHERE {texpr} = %s AND r.started_at >= %s AND r.started_at < %s"
    )
    params: list[Any] = [tenant_id, window[0], window[1]]
    sql = _apply_filters(store, sql, params, workflow_id=workflow_id, domain=domain)
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple(params))
    out: list[dict] = []
    for row in rows:
        rd = dict(row)
        step_type = rd.get("step_type") or ""
        approvals_n = int(rd.get("approval_count") or 0)
        esc_deny_n = int(rd.get("escalate_deny_count") or 0)
        status = (rd.get("status") or "").lower()
        is_decision = step_type in ("approval", "worker") or approvals_n > 0 or esc_deny_n > 0
        auto_completed = (
            status in ("completed", "succeeded")
            and approvals_n == 0
            and esc_deny_n == 0
            and step_type != "approval"
        )
        out.append({
            "run_id": rd.get("run_id"),
            "step_id": rd.get("step_id"),
            "step_type": step_type,
            "status": status,
            "workflow_id": rd.get("workflow_id"),
            "is_decision": is_decision,
            "auto_completed": auto_completed,
            "escalated": esc_deny_n > 0 or approvals_n > 0,
        })
    return out


def run_durations_ms(store: Any, *, tenant_id: str, window: Window,
                     workflow_id: str | None = None, domain: str | None = None) -> list[float]:
    """Completed-run durations in milliseconds (R-02).

    Computes ``finished_at - started_at`` in Python (portable across the
    TIMESTAMPTZ / TEXT column types) for runs that have both timestamps and a
    terminal-success status.
    """
    texpr = _tenant_expr_safe(store)
    sql = (
        "SELECT r.started_at AS started_at, r.finished_at AS finished_at "
        "FROM runs r "
        f"WHERE {texpr} = %s AND r.started_at >= %s AND r.started_at < %s "
        "AND r.finished_at IS NOT NULL AND r.status = 'succeeded'"
    )
    params: list[Any] = [tenant_id, window[0], window[1]]
    sql = _apply_filters(store, sql, params, workflow_id=workflow_id, domain=domain)
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple(params))
    durations: list[float] = []
    for row in rows:
        rd = dict(row)
        d = _duration_ms(rd.get("started_at"), rd.get("finished_at"))
        if d is not None and d >= 0:
            durations.append(d)
    return durations


def approval_stats(store: Any, *, tenant_id: str, window: Window,
                   workflow_id: str | None = None, domain: str | None = None) -> dict:
    """Approval decision breakdown + mean time-to-decide (R-03)."""
    texpr = _tenant_expr_safe(store)
    sql = (
        "SELECT a.status AS status, a.created_at AS created_at, a.decided_at AS decided_at "
        "FROM approvals a JOIN runs r ON r.run_id = a.run_id "
        f"WHERE {texpr} = %s AND r.started_at >= %s AND r.started_at < %s"
    )
    params: list[Any] = [tenant_id, window[0], window[1]]
    sql = _apply_filters(store, sql, params, workflow_id=workflow_id, domain=domain)
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple(params))
    approved = rejected = pending = 0
    decide_durations: list[float] = []
    for row in rows:
        rd = dict(row)
        st = (rd.get("status") or "").lower()
        if st == "approved":
            approved += 1
        elif st == "rejected":
            rejected += 1
        else:
            pending += 1
        d = _duration_ms(rd.get("created_at"), rd.get("decided_at"))
        if d is not None and d >= 0:
            decide_durations.append(d)
    avg_ms = (sum(decide_durations) / len(decide_durations)) if decide_durations else None
    return {
        "approved": approved,
        "rejected": rejected,
        "pending": pending,
        "total": approved + rejected + pending,
        "avg_time_to_decide_ms": avg_ms,
    }


def token_usage(store: Any, *, tenant_id: str, window: Window,
                workflow_id: str | None = None, domain: str | None = None) -> dict:
    """Token usage + invocation count for the cost chain (R-04).

    Reads ``ai_invocations`` (input/output tokens, tenant-scoped) within the
    window. Returns zeros when the table is absent or empty so cost math never
    raises — it just yields cost 0 with a clear assumption flag upstream.

    When ``workflow_id`` or ``domain`` is given, the invocations are scoped to the
    matching runs via a join on ``ai_invocations.run_id = runs.run_id``.
    """
    # ai_invocations carries its own tenant_id column.
    if workflow_id or domain:
        sql = (
            "SELECT COALESCE(SUM(COALESCE(ai.input_tokens,0)),0) AS input_tokens, "
            "COALESCE(SUM(COALESCE(ai.output_tokens,0)),0) AS output_tokens, "
            "COUNT(*) AS invocations "
            "FROM ai_invocations ai JOIN runs r ON r.run_id = ai.run_id "
            "WHERE ai.tenant_id = %s AND ai.created_at >= %s AND ai.created_at < %s"
        )
        params: list[Any] = [tenant_id, window[0], window[1]]
        sql = _apply_filters(store, sql, params, workflow_id=workflow_id, domain=domain)
    else:
        sql = (
            "SELECT COALESCE(SUM(COALESCE(input_tokens,0)),0) AS input_tokens, "
            "COALESCE(SUM(COALESCE(output_tokens,0)),0) AS output_tokens, "
            "COUNT(*) AS invocations "
            "FROM ai_invocations WHERE tenant_id = %s AND created_at >= %s AND created_at < %s"
        )
        params = [tenant_id, window[0], window[1]]
    try:
        with store._conn() as c:
            row = store._fetchone(c, sql, tuple(params))
        rd = dict(row) if row else {}
        return {
            "input_tokens": int(rd.get("input_tokens") or 0),
            "output_tokens": int(rd.get("output_tokens") or 0),
            "invocations": int(rd.get("invocations") or 0),
        }
    except Exception:
        # Table missing / shape mismatch → treat as no usage (cost 0).
        return {"input_tokens": 0, "output_tokens": 0, "invocations": 0}


def run_started_rows(store: Any, *, tenant_id: str, window: Window,
                     workflow_id: str | None = None, domain: str | None = None) -> list[dict]:
    """``(run_id, workflow_id, started_at, finished_at, status, domain)`` rows.

    Used for trend bucketing (R-05) and per-flow/domain breakdown (R-07). Domain
    is read from ``inputs_json['domain']`` when present.
    """
    texpr = _tenant_expr_safe(store)
    sql = (
        "SELECT r.run_id AS run_id, r.workflow_id AS workflow_id, "
        "r.started_at AS started_at, r.finished_at AS finished_at, r.status AS status, "
        f"{_domain_expr(store)} AS domain "
        "FROM runs r "
        f"WHERE {texpr} = %s AND r.started_at >= %s AND r.started_at < %s"
    )
    params: list[Any] = [tenant_id, window[0], window[1]]
    sql = _apply_filters(store, sql, params, workflow_id=workflow_id, domain=domain)
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple(params))
    return [dict(r) for r in rows]


def explicit_baseline_ms(store: Any, *, tenant_id: str,
                         workflow_id: str | None = None,
                         domain: str | None = None) -> float | None:
    """Explicit manual-cycle-time baseline from ``business_outcomes`` (R-02 tier 1).

    Looks for the most recent ``metric_name='manual_cycle_time_ms'`` row for the
    tenant (and workflow/domain when provided, recorded in ``metadata.workflow_id``
    / ``metadata.domain``). Returns the value in ms, or None when no explicit
    baseline is set.
    """
    sql = (
        "SELECT metric_value, metadata FROM business_outcomes "
        "WHERE tenant_id = %s AND metric_name = 'manual_cycle_time_ms' "
        "ORDER BY captured_at DESC"
    )
    params: list[Any] = [tenant_id]
    try:
        with store._conn() as c:
            rows = store._fetchall(c, sql, tuple(params))
    except Exception:
        return None
    import json as _json
    for row in rows:
        rd = dict(row)
        meta = rd.get("metadata")
        if isinstance(meta, str):
            try:
                meta = _json.loads(meta)
            except (ValueError, TypeError):
                meta = {}
        meta = meta if isinstance(meta, dict) else {}
        if workflow_id and meta.get("workflow_id") not in (None, "", workflow_id):
            continue
        if domain and meta.get("domain") not in (None, "", domain):
            continue
        try:
            return float(rd.get("metric_value"))
        except (TypeError, ValueError):
            continue
    return None


def _duration_ms(start: Any, end: Any) -> float | None:
    """Milliseconds between two timestamps that may be datetime or ISO strings."""
    from datetime import datetime

    def _dt(v: Any) -> datetime | None:
        if v is None:
            return None
        if isinstance(v, datetime):
            return v
        if isinstance(v, str):
            try:
                return datetime.fromisoformat(v.replace("Z", "+00:00"))
            except ValueError:
                return None
        return None

    s, e = _dt(start), _dt(end)
    if s is None or e is None:
        return None
    return (e - s).total_seconds() * 1000.0
