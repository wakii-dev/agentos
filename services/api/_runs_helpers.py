"""Helper functions for routes_runs.py — DAG node/edge/trust-signal builders.

TD-0058 (P2): the DAG node/edge builders + run_steps IO summarizers were split
into cohesive sibling modules to bring this file under the 500-LOC budget:
  * ``_runs_step_io``      — run_steps outputs/inputs/log summarizers
  * ``_runs_dag_builders`` — worker-work graph NODE builders + shared primitives
  * ``_runs_dag_edges``    — worker-work graph EDGE builders
Their public helpers are re-exported below so every existing
``from services.api._runs_helpers import ...`` keeps working unchanged (VERBATIM
move, no behavior change). This module still owns the workflow display/phase
constants, timestamp localization, the phase builder and the trust-signal builder.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone as tz

# TD-0058 (P2): re-export the split-out helpers so callers importing them from
# ``_runs_helpers`` keep working unchanged.
from ._runs_step_io import (  # noqa: F401
    _PRIVATE_INPUT_KEYS,
    _summarize_step_inputs,
    _summarize_step_outputs,
    _step_log_entries,
)
from ._runs_dag_builders import (  # noqa: F401
    CAPABILITY_LABEL_VI,
    _build_nodes_from_definition,
    _build_nodes_from_invocations,
    _build_nodes_from_steps,
    _compute_duration_ms,
    _index_invocations,
    _lookup_skill_spec,
    _planned_steps_from_definition,
)
from ._runs_dag_edges import (  # noqa: F401
    _build_edges,
    _build_handoff_only_edges,
)


# -- Shared constants ---------------------------------------------------------


WORKFLOW_DISPLAY_NAME_VI: dict[str, str] = {
    "finance.tax_reconciliation.v2": "Đối soát thuế CQT vs BI",
    "finance.tax_reconciliation": "Đối soát thuế CQT vs BI",
}


PHASES_BY_WORKFLOW: dict[str, list[dict]] = {
    "finance.tax_reconciliation.v2": [
        {"id": "p1", "label_key": "run.phase.fetch_sources", "label_vi": "Lấy dữ liệu",
         "worker_ids": ["automation_cqt_browser", "automation_einvoice_browser", "automation_bi_browser"]},
        {"id": "p2", "label_key": "run.phase.normalize", "label_vi": "Chuẩn hoá",
         "worker_ids": ["workflow_runtime_default", "transform_cqt_v1", "transform_bi_v1", "ai_mapping_worker", "heuristic_mapping_worker"]},
        {"id": "p3", "label_key": "run.phase.reconcile", "label_vi": "Đối soát",
         "worker_ids": ["detect_anomalies_v1", "reconcile_bi_cqt_v1"]},
        {"id": "p4", "label_key": "run.phase.report_approve", "label_vi": "Báo cáo & Duyệt",
         "worker_ids": ["report_writer_v1", "governance_finance_v1", "api_einvoice_resubmit", "human_approver"]},
    ],
}


# -- Helper functions ---------------------------------------------------------


def _convert_timestamps_to_local(run: dict) -> None:
    """Convert UTC timestamps to GMT+7 for display."""
    vn = tz(timedelta(hours=7))
    ts_fields = ("started_at", "finished_at", "created_at", "decided_at")
    def _fix(obj: dict) -> None:
        for f in ts_fields:
            v = obj.get(f)
            if isinstance(v, str) and "+00:00" in v:
                try:
                    dt = datetime.fromisoformat(v)
                    obj[f] = dt.astimezone(vn).strftime("%Y-%m-%d %H:%M:%S")
                except Exception:
                    pass
    _fix(run)
    for s in run.get("steps", []):
        _fix(s)
    for a in run.get("approvals", []):
        _fix(a)


def _build_phases(workflow_id: str, task_order: list[str], node_by_worker: dict[str, list[str]],
                  nodes: list[dict] | None = None) -> list[dict]:
    # Cross-domain runs: one phase per domain (swimlane bucket). Detected when
    # any node carries a ``domain``. Falls back to the single-domain behaviour
    # below otherwise so existing runs are unaffected.
    if nodes:
        by_domain: dict[str, list[str]] = {}
        for n in nodes:
            dom = n.get("domain")
            if dom:
                by_domain.setdefault(dom, []).append(n.get("worker_id") or "")
        if by_domain:
            return [
                {"id": f"domain_{dom}", "label_key": "graph.domain.label",
                 "label_vi": dom, "domain": dom,
                 "worker_ids": sorted({a for a in workers if a})}
                for dom, workers in sorted(by_domain.items())
            ]
    spec = PHASES_BY_WORKFLOW.get(workflow_id)
    if spec:
        # Curated phases are keyed by *display* worker ids; the FE sidebar buckets
        # a node by matching ``node.worker_id`` against ``phase.worker_ids``. The
        # definition-derived planned graph carries a step-id ``task_id`` and an
        # EMPTY ``worker_id`` until the node's invocation lands, so those nodes
        # match no curated phase → the FE collapses them all into the first phase
        # (mis-grouped sidebar). Detected by ANY node lacking a worker id (the
        # legacy invocation-derived path never yields one), fall back to the
        # single honest "all" phase. Canvas is unaffected (keys on ``task_id``).
        if not any(not (n.get("worker_id") or "") for n in (nodes or [])):
            return [{"id": p["id"], "label_key": p.get("label_key", ""),
                     "label_vi": p["label_vi"], "worker_ids": list(p["worker_ids"])} for p in spec]
    return [{"id": "all", "label_key": "run.phase.all", "label_vi": "Toàn bộ",
             "worker_ids": sorted({aid for aids in node_by_worker.values() for aid in aids})}]


def _build_trust_signals(status, nodes, rerun_counts):
    """Build trust signals for awaiting_approval status."""
    if status != "awaiting_approval":
        return None
    verified_by = []
    for n in nodes:
        if n["status"] == "succeeded" and n.get("worker_id"):
            verified_by.append({
                "worker_id": n["worker_id"], "display_name": n["display_name"],
                "duration_ms": n.get("duration_ms") or 0, "verdict": n.get("summary") or "ok",
            })
    rerun_history = [{"task_id": tid, "rerun_count": cnt, "last_actor": None, "last_at": None}
                     for tid, cnt in rerun_counts.items() if cnt > 0]
    return {
        "summary": {"input_rows": None, "output_rows": None,
                    "errors": sum(1 for n in nodes if n["status"] == "failed"), "amount_at_risk": None},
        "verified_by": verified_by, "rerun_history": rerun_history,
    }
