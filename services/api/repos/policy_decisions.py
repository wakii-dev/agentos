"""Repository for ``policy_decisions`` (T8 — Phase 4C Policy Engine).

Owns every SELECT / INSERT against the table. The FastAPI route layer in
``services/api/app.py`` is a thin wrapper around these functions, and the
GovernanceWorker calls :func:`insert_decision` to persist a policy outcome
durably.

The route layer is forbidden from writing raw SQL — keeping all dialect
quirks (jsonb vs TEXT) inside the repo means the API surface stays
dialect-agnostic.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from services.time_utils import utc_now_iso as _now_iso


# Closed-set effect column. Mirrored in the Postgres CHECK constraint
# (`chk_policy_decisions_effect`) added in Phase 4C; enforced at the repo
# layer for SQLite (no native CHECK ALTER pre-3.35).
_ALLOWED_EFFECTS: frozenset[str] = frozenset({"allow", "deny", "require_human"})

_COLS = (
    "id", "invocation_id", "policy_name", "policy_version", "effect",
    "reason", "accountable_role", "decision_hash", "input_hash",
    "context_snapshot", "evaluation_trace", "decided_at",
)


def _serialise_row(row: Any) -> dict[str, Any]:
    """Convert a Store row → plain dict; parse JSON columns; stringify UUID/dt."""
    if hasattr(row, "keys"):
        d = {k: row[k] for k in row.keys()}
    else:
        d = dict(zip(_COLS, row))
    for k in ("context_snapshot", "evaluation_trace"):
        v = d.get(k)
        if isinstance(v, str):
            try:
                d[k] = json.loads(v) if v else None
            except (json.JSONDecodeError, TypeError):
                d[k] = None
        elif v is None:
            d[k] = None
    # Datetime / UUID → str
    for k in ("decided_at",):
        v = d.get(k)
        if v is not None and not isinstance(v, str) and hasattr(v, "isoformat"):
            d[k] = v.isoformat()
    if "id" in d and d["id"] is not None and not isinstance(d["id"], (str, int)):
        d["id"] = str(d["id"])
    return d


# ── Insert ───────────────────────────────────────────────────────────────────


def insert_decision(store: Any, decision: Mapping[str, Any]) -> str:
    """Persist a policy_decisions row. Returns the inserted id (as string).

    Required keys in ``decision``:
        invocation_id, policy_name, policy_version, effect

    Optional keys:
        reason, accountable_role, decision_hash, input_hash,
        context_snapshot (dict), evaluation_trace (list[dict]),
        decided_at (ISO str — defaults to now).
    """
    effect = decision.get("effect")
    if effect not in _ALLOWED_EFFECTS:
        raise ValueError(
            f"effect '{effect}' not in {sorted(_ALLOWED_EFFECTS)}"
        )
    invocation_id = decision.get("invocation_id")
    if not invocation_id:
        raise ValueError("invocation_id is required")
    policy_name = decision.get("policy_name")
    if not policy_name:
        raise ValueError("policy_name is required")
    policy_version = str(decision.get("policy_version") or "1.0")
    decided_at = decision.get("decided_at") or _now_iso()

    context_snapshot = decision.get("context_snapshot")
    evaluation_trace = decision.get("evaluation_trace")
    if context_snapshot is not None and not isinstance(context_snapshot, str):
        context_snapshot = store._json(context_snapshot)
    if evaluation_trace is not None and not isinstance(evaluation_trace, str):
        evaluation_trace = store._json(evaluation_trace)

    with store._conn() as c:
        # Phase-1: stamp the tenant at write time so GET /policies/decisions can
        # be SQL-scoped. The decision's tenant is the run's tenant, resolved via
        # decision → invocation → run. If the invocation has no linked run yet
        # (or the run carries no tenant), leave NULL — the read path's join
        # fallback (COALESCE(pd.tenant_id, r.tenant_id)) still scopes it, and a
        # NULL is hidden from non-admin reads (fail-closed for an audit read).
        tenant_row = store._fetchone(
            c,
            "SELECT r.tenant_id AS tenant_id FROM worker_invocations ai "
            "JOIN runs r ON r.run_id = ai.run_id WHERE ai.invocation_id = ?",
            (invocation_id,),
        )
        decision_tenant = None
        if tenant_row is not None:
            decision_tenant = (
                tenant_row["tenant_id"] if hasattr(tenant_row, "keys")
                else tenant_row[0]
            ) or None
        # We deliberately write BOTH `policy_version` (Phase 4C) AND the
        # legacy `version` column (Phase 4A — still NOT NULL on the live
        # cluster) so the row satisfies both contracts during the
        # transitional window.
        store._exec(
            c,
            "INSERT INTO policy_decisions "
            "(invocation_id, policy_name, version, policy_version, effect, "
            " reason, accountable_role, decision_hash, input_hash, "
            " context_snapshot, evaluation_trace, decided_at, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                invocation_id,
                policy_name,
                policy_version,
                policy_version,
                effect,
                decision.get("reason") or "",
                decision.get("accountable_role") or "",
                decision.get("decision_hash") or "",
                decision.get("input_hash") or "",
                context_snapshot,
                evaluation_trace,
                decided_at,
                decision_tenant,
            ),
        )
        # Re-read by composite key so we return the row id without a sequence
        # round-trip (works on both dialects).
        row = store._fetchone(
            c,
            "SELECT id FROM policy_decisions "
            "WHERE invocation_id=? AND policy_name=? AND decided_at=? "
            "ORDER BY id DESC LIMIT 1",
            (invocation_id, policy_name, decided_at),
        )
    if row is None:
        raise RuntimeError(
            "policy_decisions invariant violated: insert ok but follow-up "
            "SELECT returned no row"
        )
    rid = row["id"] if hasattr(row, "keys") else row[0]
    return str(rid)


# ── Read ─────────────────────────────────────────────────────────────────────


def get_decision(store: Any, decision_id: str | int,
                 tenant_id: str | None = None) -> dict[str, Any] | None:
    """Fetch a single decision by id.

    Phase-1 tenant scoping (the P1 leak fix): when ``tenant_id`` is given (a
    non-admin reader), the decision is returned ONLY when its EFFECTIVE tenant
    matches. The effective tenant is ``COALESCE(pd.tenant_id, run.tenant_id)``
    resolved via ``policy_decisions → worker_invocations → runs`` so a row whose
    column lags the backfill is still scoped by the live run join. A decision
    that resolves to no tenant (legacy/unlinked) is HIDDEN from non-admin reads
    (returns None). ``tenant_id=None`` (admin) returns the row regardless.
    """
    try:
        did = int(decision_id)
    except (TypeError, ValueError):
        return None
    where = "pd.id = ?"
    params: list[Any] = [did]
    if tenant_id is not None:
        where += " AND COALESCE(pd.tenant_id, r.tenant_id) = ?"
        params.append(tenant_id)
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT pd.id, pd.invocation_id, pd.policy_name, pd.policy_version, "
            "pd.effect, pd.reason, pd.accountable_role, pd.decision_hash, "
            "pd.input_hash, pd.context_snapshot, pd.evaluation_trace, pd.decided_at "
            "FROM policy_decisions pd "
            "LEFT JOIN worker_invocations ai ON ai.invocation_id = pd.invocation_id "
            "LEFT JOIN runs r ON r.run_id = ai.run_id "
            f"WHERE {where}",
            tuple(params),
        )
    return _serialise_row(row) if row else None


def list_decisions(
    store: Any,
    *,
    effect: str | None = None,
    policy_name: str | None = None,
    invocation_id: str | None = None,
    since: str | None = None,
    until: str | None = None,
    tenant_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """Paginated list of recent decisions, newest first.

    Filters:
        - effect:        exact match on `effect` column.
        - policy_name:   exact match on `policy_name` column.
        - invocation_id: exact match.
        - since/until:   ISO-8601 timestamp inclusive on `decided_at`.
        - tenant_id:     Phase-1 tenant scope (the P1 leak fix). When given (a
          non-admin reader), only decisions whose EFFECTIVE tenant
          (``COALESCE(pd.tenant_id, run.tenant_id)`` via decision → invocation →
          run) matches are returned; decisions resolving to no tenant are hidden.
          ``None`` (admin) lists across all tenants.

    Response::

        {
          "items": [...], "page": 1, "page_size": 20, "total": N,
          "filters_applied": {...},
        }
    """
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 200))
    offset = (page - 1) * page_size

    where: list[str] = []
    params: list[Any] = []
    if effect is not None:
        if effect not in _ALLOWED_EFFECTS:
            raise ValueError(f"effect '{effect}' not in {sorted(_ALLOWED_EFFECTS)}")
        where.append("pd.effect = ?")
        params.append(effect)
    if policy_name is not None:
        where.append("pd.policy_name = ?")
        params.append(policy_name)
    if invocation_id is not None:
        where.append("pd.invocation_id = ?")
        params.append(invocation_id)
    if since is not None:
        where.append("pd.decided_at >= ?")
        params.append(since)
    if until is not None:
        where.append("pd.decided_at <= ?")
        params.append(until)
    if tenant_id is not None:
        where.append("COALESCE(pd.tenant_id, r.tenant_id) = ?")
        params.append(tenant_id)

    # Always join through to the run so the tenant predicate (when present) can
    # resolve the effective tenant. The join is a LEFT JOIN (a decision may have
    # no invocation/run), so it never drops rows in the admin (no-tenant) path.
    base_sql = (
        "FROM policy_decisions pd "
        "LEFT JOIN worker_invocations ai ON ai.invocation_id = pd.invocation_id "
        "LEFT JOIN runs r ON r.run_id = ai.run_id"
    )
    if where:
        base_sql += " WHERE " + " AND ".join(where)

    with store._conn() as c:
        count_row = store._fetchone(
            c, f"SELECT COUNT(*) AS n {base_sql}", tuple(params),
        )
        if count_row is None:
            total = 0
        else:
            total = (
                count_row["n"] if hasattr(count_row, "keys")
                else count_row[0]
            )
        rows = store._fetchall(
            c,
            "SELECT pd.id, pd.invocation_id, pd.policy_name, pd.policy_version, "
            "pd.effect, pd.reason, pd.accountable_role, pd.decision_hash, "
            "pd.input_hash, pd.context_snapshot, pd.evaluation_trace, pd.decided_at "
            f"{base_sql} ORDER BY pd.decided_at DESC, pd.id DESC LIMIT ? OFFSET ?",
            tuple([*params, page_size, offset]),
        )
    items = [_serialise_row(r) for r in rows]
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": int(total),
        "filters_applied": {
            k: v for k, v in (
                ("effect", effect),
                ("policy_name", policy_name),
                ("invocation_id", invocation_id),
                ("since", since),
                ("until", until),
            ) if v is not None
        },
    }


__all__ = [
    "insert_decision",
    "get_decision",
    "list_decisions",
]
