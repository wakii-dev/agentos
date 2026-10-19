"""Run REPORTING views — contributions, worker-work graph, audit export.

TD-0058 (P2): split out of routes_runs_views.py (code-health 400-LOC route
guardrail). VERBATIM move of the read/reporting endpoints — identical paths +
dependencies + response envelopes. ``app.py`` includes THIS router in addition to
``routes_runs_views.router`` (right after it), so every route stays reachable at
the SAME path. The fail-closed tenant-gate helpers (``require_run_access`` /
``_run_chain``) and the artifact / source-file endpoints remain in
routes_runs_views.py (widely imported + monkeypatched by tests).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from .auth import Principal, require_permission
from ._runs_helpers import (
    WORKFLOW_DISPLAY_NAME_VI,
    _build_phases,
    _build_nodes_from_invocations,
    _build_nodes_from_definition,
    _build_nodes_from_steps,
    _build_edges,
    _build_handoff_only_edges,
    _build_trust_signals,
)
from .routes_runs import _get_store
from .routes_runs_views import require_run_access, _run_chain

logger = logging.getLogger("agentos.api.routes_runs_reports")

router = APIRouter(tags=["runs"])


@router.get("/runs/{run_id}/contributions")
async def get_run_contributions(
    run_id: str,
    p: Principal = Depends(require_permission("runs.read_details")),
    _gate: str = Depends(require_run_access),  # fail-closed: no cross-tenant read
) -> list[dict]:
    """List contributions for a run, ordered by decided_at ASC."""
    store = _get_store()
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT c.invocation_id, c.worker_id, c.role, c.action, "
            "c.evidence_uri, c.decided_at, "
            "COALESCE(ai.display_name_at_decision, '') AS display_name, "
            "COALESCE(ai.status, 'succeeded') AS status "
            "FROM contributions c "
            "LEFT JOIN worker_invocations ai ON ai.invocation_id = c.invocation_id "
            "WHERE c.run_id = %s ORDER BY c.decided_at ASC",
            (run_id,),
        )
    return [dict(r) if not hasattr(r, "keys") else dict(r) for r in rows]


def _resolve_run_definition(store, run: dict, workflow_id: str) -> dict | None:
    """Load the parsed workflow definition for a run, scoped to the run's tenant.

    The run row is the authority for the run's tenant (``inputs["chain"]`` /
    ``runs.tenant_id``); scope the ``workflows`` lookup to that same chain so a
    definition read never crosses a tenant boundary even if the workflow id were
    ever shared. A legacy chain-less run falls back to an unscoped lookup (it
    cannot be tenant-isolated anyway, mirroring ``_run_visible_to``). Returns the
    parsed ``definition_json`` dict, or ``None`` when the workflow row is absent /
    the definition is empty / malformed (caller falls back to the
    invocation-derived path — no regression).
    """
    if not workflow_id:
        return None
    chain = _run_chain(run)
    try:
        with store._conn() as c:
            if chain:
                row = store._fetchone(
                    c, "SELECT definition_json FROM workflows WHERE id=%s AND tenant_id=%s",
                    (workflow_id, chain))
            else:
                row = store._fetchone(
                    c, "SELECT definition_json FROM workflows WHERE id=%s", (workflow_id,))
    except Exception as exc:  # pragma: no cover — DB hiccup must not break the view
        logger.warning("worker-work: workflow definition lookup failed for %s: %s",
                       workflow_id, exc)
        return None
    if not row:
        return None
    parsed = store._row(row, json_cols=["definition_json"])
    if not parsed:
        return None
    defn = parsed.get("definition_json") or parsed.get("definition")
    if isinstance(defn, str):
        import json
        try:
            defn = json.loads(defn)
        except (json.JSONDecodeError, TypeError):
            return None
    return defn if isinstance(defn, dict) and defn else None


@router.get("/runs/{run_id}/skill-work")
async def get_run_skill_work(
    run_id: str,
    p: Principal = Depends(require_permission("runs.read_details")),
    _gate: str = Depends(require_run_access),  # fail-closed: no cross-tenant read
) -> dict:
    """Return work graph for a run."""
    store = _get_store()
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(404, "run not found")

    workflow_id = run.get("workflow_id") or ""
    workflow_version = run.get("workflow_version") or ""
    workflow_display = WORKFLOW_DISPLAY_NAME_VI.get(workflow_id, workflow_id or "Workflow")

    with store._conn() as c:
        inv_rows = store._fetchall(c,
            "SELECT invocation_id, worker_id, task_id, status, "
            "display_name_at_decision, started_at, finished_at, error_code, domain "
            "FROM worker_invocations WHERE run_id = %s ORDER BY started_at ASC", (run_id,))
        step_rows = store._fetchall(c,
            "SELECT step_id, step_type, status, started_at, finished_at, outputs_json, "
            "inputs_json, log_json, error "
            "FROM run_steps WHERE run_id = %s ORDER BY id ASC", (run_id,))
        # Handoffs come from two sources, UNIONed: (a) per-invocation handoffs
        # (single-domain, joined via worker_invocations) and (b) cross-domain
        # boundary hops recorded directly against the run (run_id column, R-03).
        handoff_rows = store._fetchall(c,
            "SELECT he.from_worker_id, he.to_worker_id, he.to_capability, "
            "he.message, he.status, he.created_at, he.cross_domain, "
            "he.from_domain, he.to_domain "
            "FROM handoff_events he "
            "JOIN worker_invocations ai ON ai.invocation_id = he.invocation_id "
            "WHERE ai.run_id = %s "
            "UNION ALL "
            "SELECT he.from_worker_id, he.to_worker_id, he.to_capability, "
            "he.message, he.status, he.created_at, he.cross_domain, "
            "he.from_domain, he.to_domain "
            "FROM handoff_events he "
            "WHERE he.run_id = %s AND he.cross_domain "
            "ORDER BY created_at ASC", (run_id, run_id))
        contrib_rows = store._fetchall(c,
            "SELECT step_id, invocation_id, worker_id, role, action, evidence_uri, decided_at "
            "FROM contributions WHERE run_id = %s ORDER BY decided_at ASC", (run_id,))

    # Index contributions by task_id
    contrib_by_task: dict[str, dict] = {}
    for r in contrib_rows:
        rd = dict(r)
        tid = rd.get("step_id") or ""
        if tid and tid not in contrib_by_task:
            contrib_by_task[tid] = rd

    # Count reruns
    rerun_counts: dict[str, int] = {}
    seen_once: set[str] = set()
    for r in inv_rows:
        tid = dict(r).get("task_id") or ""
        if not tid:
            continue
        if tid in seen_once:
            rerun_counts[tid] = rerun_counts.get(tid, 0) + 1
        else:
            seen_once.add(tid)
            rerun_counts.setdefault(tid, 0)

    # Build nodes. Prefer the FULL planned graph from the workflow definition
    # (every planned node, status=pending by default, overlaid with live
    # invocation status) so the run-page orchestration diagram shows the whole
    # planned flow from the moment the run exists and lights up per-node live.
    # Resolve the definition tenant-scoped to the RUN's own chain (the run row is
    # the authority; the requesting principal already passed require_run_access)
    # so this read never leaks another tenant's definition.
    definition = _resolve_run_definition(store, run, workflow_id)
    built = (
        _build_nodes_from_definition(definition, inv_rows, contrib_by_task, rerun_counts,
                                     step_rows=step_rows)
        if definition else None
    )
    if built is not None:
        nodes, task_order, node_by_worker, edges = built
        # Definition control edges already capture the dependency graph; append
        # only the live handoff / cross-domain edges (no spurious linear chain).
        edges = _build_handoff_only_edges(task_order, handoff_rows, node_by_worker, existing=edges)
    else:
        # Backward-compat fallback: definition missing/unresolvable → derive
        # nodes from invocations, then run_steps. No regression.
        nodes, task_order, node_by_worker = _build_nodes_from_invocations(
            inv_rows, contrib_by_task, rerun_counts)
        if not nodes:
            nodes, task_order = _build_nodes_from_steps(step_rows)
            node_by_worker = {}
        edges = _build_edges(task_order, handoff_rows, node_by_worker)

    handoffs = [
        {"from_worker_id": dict(r)["from_worker_id"],
         "to_worker_id_or_capability": (dict(r)["to_worker_id"] or dict(r)["to_capability"] or None),
         "message": dict(r)["message"], "status": dict(r)["status"], "created_at": dict(r)["created_at"],
         "cross_domain": bool(dict(r).get("cross_domain")),
         "from_domain": dict(r).get("from_domain"), "to_domain": dict(r).get("to_domain")}
        for r in handoff_rows
    ]

    # Domains present in this run (swimlane buckets). Empty for single-domain
    # runs → FE keeps the existing flat (un-swimlaned) layout.
    domains = sorted({n["domain"] for n in nodes if n.get("domain")})
    phases = _build_phases(workflow_id, task_order, node_by_worker, nodes=nodes)
    status = run.get("status") or ""
    trust_signals = _build_trust_signals(status, nodes, rerun_counts)

    return {
        "run_id": run_id,
        "workflow": {"id": workflow_id, "display_name": workflow_display,
                     "version": str(workflow_version) if workflow_version is not None else ""},
        "status": status, "started_at": run.get("started_at"), "finished_at": run.get("finished_at"),
        "initiator": None, "phases": phases, "nodes": nodes, "edges": edges,
        "handoffs": handoffs, "trust_signals": trust_signals, "domains": domains,
    }


@router.get("/runs/{run_id}/audit")
async def get_run_audit_export(
    run_id: str,
    p: Principal = Depends(require_permission("runs.audit_export")),
    _gate: str = Depends(require_run_access),  # fail-closed: no cross-tenant read
) -> dict:
    """AuditExport JSON — full 3-role accountability chain per step."""
    store = _get_store()
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(404, "run not found")

    with store._conn() as c:
        steps = store._fetchall(c, "SELECT * FROM run_steps WHERE run_id=%s ORDER BY id", (run_id,))
        contributions = store._fetchall(c, "SELECT * FROM contributions WHERE run_id=%s ORDER BY decided_at ASC", (run_id,))
        policy_decisions = store._fetchall(c,
            "SELECT pd.* FROM policy_decisions pd "
            "JOIN worker_invocations ai ON ai.invocation_id = pd.invocation_id "
            "WHERE ai.run_id=%s", (run_id,))
        if not policy_decisions:
            policy_decisions = store._fetchall(c, "SELECT * FROM policy_decisions WHERE invocation_id LIKE %s", (f"%{run_id[:8]}%",))
        invocations = store._fetchall(c, "SELECT * FROM worker_invocations WHERE run_id=%s ORDER BY started_at ASC", (run_id,))

    contrib_by_step: dict[str, list[dict]] = {}
    for cr in contributions:
        cd = dict(cr)
        sid = cd.get("step_id", "")
        contrib_by_step.setdefault(sid, []).append(cd)

    inv_by_task: dict[str, dict] = {}
    for inv in invocations:
        ivd = dict(inv)
        inv_by_task[ivd.get("task_id", "")] = ivd

    pd_by_inv: dict[str, dict] = {}
    for pd in policy_decisions:
        pdd = dict(pd)
        pd_by_inv[pdd.get("invocation_id", "")] = pdd

    export_steps = []
    for s in steps:
        sd = dict(s)
        step_id = sd["step_id"]
        inv = inv_by_task.get(step_id, {})
        step_contribs = contrib_by_step.get(step_id, [])

        contributors = [
            {"worker_id": c["worker_id"], "display_name": "", "role": c["role"], "decided_at": c.get("decided_at", "")}
            for c in step_contribs if c.get("role") == "contributor"
        ]
        reviewer = next(
            ({"worker_id": c["worker_id"], "display_name": "", "role": "reviewer", "decided_at": c.get("decided_at", "")}
             for c in step_contribs if c.get("role") == "reviewer"), None)
        accountable = next(
            ({"worker_id": c["worker_id"], "display_name": "", "role": "accountable", "decided_at": c.get("decided_at", "")}
             for c in step_contribs if c.get("role") == "accountable"), None)

        inv_id = inv.get("invocation_id", "")
        pd_entry = pd_by_inv.get(inv_id)
        policy_decision = None
        if pd_entry:
            policy_decision = {"effect": pd_entry.get("effect", ""), "reason": pd_entry.get("reason", ""),
                               "policy_name": pd_entry.get("policy_name", ""), "policy_version": pd_entry.get("version", "")}

        export_steps.append({
            "step_id": step_id, "worker_id": inv.get("worker_id") or "",  # TD-0154: nullable worker_id → "" keeps string contract
            "display_name_at_decision": inv.get("display_name_at_decision", ""),
            "capability": sd.get("step_type", ""), "status": sd.get("status", ""),
            "contributors": contributors, "reviewer": reviewer, "accountable": accountable,
            "policy_decision": policy_decision, "evidence_refs": [], "output_hash": inv.get("output_hash", ""),
        })

    return {"run_id": run_id, "workflow_id": run.get("workflow_id", ""),
            "started_at": run.get("started_at", ""), "finished_at": run.get("finished_at", ""),
            "steps": export_steps}
