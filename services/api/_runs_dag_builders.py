"""DAG node builders — split out of _runs_helpers.py (TD-0058, P2).

VERBATIM extraction of the worker-work graph NODE builders (invocation-,
definition- and step-derived) plus the small shared primitives they use
(``CAPABILITY_LABEL_VI`` / ``_lookup_skill_spec`` / ``_compute_duration_ms``).
Re-exported from ``_runs_helpers`` so existing imports keep working unchanged.
"""
from __future__ import annotations

from datetime import datetime

from ._runs_step_io import (
    _summarize_step_inputs,
    _summarize_step_outputs,
    _step_log_entries,
)


CAPABILITY_LABEL_VI: dict[str, str] = {
    "fetch.cqt": "Đọc tờ khai CQT",
    "fetch.einvoice": "Đọc hoá đơn điện tử",
    "fetch.bi": "Đọc dữ liệu BI",
    "workflow.coordinate": "Điều phối luồng",
    "transform.cqt": "Chuẩn hoá tờ khai CQT",
    "transform.bi": "Chuẩn hoá BI",
    "map.columns": "Ánh xạ cột dữ liệu",
    "detect.tax_anomalies": "Phát hiện bất thường thuế",
    "reconcile.bi_cqt": "Đối soát BI vs CQT",
    "report.tax_excel": "Sinh báo cáo Excel",
    "policy.evaluate": "Đánh giá chính sách",
    "resubmit.einvoice": "Gửi lại hoá đơn",
    "approve.tax_resubmit": "Duyệt gửi lại",
}


def _lookup_skill_spec(worker_id: str):
    if not worker_id:
        return None
    try:
        from ..runtime.workers.registry import worker_registry
        return worker_registry.lookup(worker_id)
    except Exception:
        return None


def _compute_duration_ms(started: str | None, finished: str | None) -> int | None:
    if not started or not finished:
        return None
    try:
        s = datetime.fromisoformat(started.replace("Z", "+00:00"))
        f = datetime.fromisoformat(finished.replace("Z", "+00:00"))
        return max(0, int((f - s).total_seconds() * 1000))
    except Exception:
        return None


def _build_nodes_from_invocations(inv_rows, contrib_by_task, rerun_counts):
    """Build DAG nodes from worker_invocations rows."""
    nodes: list[dict] = []
    seen_tasks: set[str] = set()
    task_order: list[str] = []
    node_by_worker: dict[str, list[str]] = {}

    for r in inv_rows:
        rd = dict(r)
        task_id = rd.get("task_id") or ""
        if task_id and task_id in seen_tasks:
            for n in nodes:
                if n["task_id"] == task_id:
                    n["status"] = rd["status"]
                    n["started_at"] = rd["started_at"]
                    n["finished_at"] = rd["finished_at"]
                    n["duration_ms"] = _compute_duration_ms(rd["started_at"], rd["finished_at"])
                    n["error"] = rd.get("error_code")
            continue
        if task_id:
            seen_tasks.add(task_id)
            task_order.append(task_id)
        worker_id = rd.get("worker_id") or ""
        spec = _lookup_skill_spec(worker_id)
        display_name = rd.get("display_name_at_decision") or (spec.display_name if spec else worker_id)
        kind = spec.skill_type if spec else ""  # `kind` field removed; skill_type is the taxonomy
        capability = spec.capabilities[0].name if (spec and spec.capabilities) else ""
        cap_label_vi = CAPABILITY_LABEL_VI.get(capability, capability)
        contrib = contrib_by_task.get(task_id) if task_id else None
        node = {
            "task_id": task_id, "worker_id": worker_id, "display_name": display_name,
            "kind": kind, "capability": capability, "capability_label_vi": cap_label_vi,
            "status": rd.get("status") or "pending", "depends_on": [],
            "started_at": rd.get("started_at"), "finished_at": rd.get("finished_at"),
            "duration_ms": _compute_duration_ms(rd.get("started_at"), rd.get("finished_at")),
            "summary": (contrib or {}).get("action") or "",
            "input_ref": None,
            "output_ref": ({"type": "evidence", "ref": contrib["evidence_uri"]} if contrib and contrib.get("evidence_uri") else None),
            "rerun_count": rerun_counts.get(task_id, 0), "error": rd.get("error_code"),
            # Accountability role (contributor/reviewer/accountable) + domain
            # swimlane bucket — present for cross-domain runs, else None/"".
            "role": (contrib or {}).get("role"),
            "domain": rd.get("domain") or "",
            # Worker (registry) carries no mission field → fall back to the first
            # capability's description (closest one-line job), else "" (the FE then
            # shows capability_label_vi). Registry specs declare no operations list,
            # so planned_op_count is 0 on this path.
            "mission": (spec.capabilities[0].description
                        if (spec and spec.capabilities and spec.capabilities[0].description)
                        else ""),
            "planned_op_count": 0,
        }
        nodes.append(node)
        if worker_id:
            node_by_worker.setdefault(worker_id, []).append(task_id)

    return nodes, task_order, node_by_worker


def _planned_steps_from_definition(definition: dict) -> list[dict]:
    """Return the planned node descriptors of a workflow definition.

    A *runnable* ``WorkflowDefinition`` carries an executable ``steps`` list;
    each step ``id`` is the node/task id and (for team-built flows) the original
    graph ``nodes`` (label + skill_type ``type``) are preserved alongside. Prefer
    ``steps`` (the authoritative execution order + dependencies); fall back to a
    bare ``graph``/``nodes`` blob so the diagram still renders the planned graph
    of a definition that has no compiled steps yet.

    Each returned descriptor is normalised to::

        {"id", "title", "capability", "depends_on", "skill_type", "skill_spec_id"}

    where ``skill_spec_id`` is the slugged spec id bound to the node (team-built
    flows embed it under ``config.skill_spec.worker_id``) — used to match a live
    ``worker_invocation`` whose ``worker_id`` is the spec id rather than the node id.
    """
    if not isinstance(definition, dict):
        return []

    # Index the preserved graph nodes by id to enrich label/skill_type: a compiled
    # team step has a generic title, but the source node carries the human label
    # in ``data.label`` and the skill_type in its ``type``.
    graph_nodes = definition.get("nodes") if isinstance(definition.get("nodes"), list) else []
    node_meta: dict[str, dict] = {}
    for n in graph_nodes:
        if not isinstance(n, dict):
            continue
        nid = n.get("id")
        if nid:
            node_meta[str(nid)] = n

    out: list[dict] = []
    seen: set[str] = set()

    steps = definition.get("steps") if isinstance(definition.get("steps"), list) else []
    if steps:
        for s in steps:
            if not isinstance(s, dict):
                continue
            sid = s.get("id")
            if not sid or sid in seen:
                continue
            seen.add(sid)
            meta = node_meta.get(str(sid), {})
            data = meta.get("data") if isinstance(meta.get("data"), dict) else {}
            # Title precedence: step.title → graph node label/title → id.
            title = (s.get("title") or data.get("label") or data.get("title") or sid)
            # SkillType precedence: graph node ``type`` (design-time skill_type for
            # hand-built flows) → the bound ``skill_spec.skill_type`` (the authoritative
            # skill_type for compiled TEAM flows: fetch/transform/reconcile/report…) →
            # step ``type``. A compiled team step is typed ``ai_generated``/``noop``
            # (NOT a skill_type), so without the skill_spec skill_type every team node
            # would report ``ai_generated`` and the run DAG would colour them all the
            # same instead of by skill_type (like teams/new).
            spec = (s.get("config") or {}).get("skill_spec") if isinstance(s.get("config"), dict) else None
            spec_skill_type = spec.get("skill_type") if isinstance(spec, dict) else None
            skill_type = meta.get("type") or spec_skill_type or s.get("type") or ""
            skill_spec_id = spec.get("skill_id") if isinstance(spec, dict) else ""
            # Mission = the worker's one-line job (so the run node conveys the TASK,
            # not just a generic capability/persona name). Team-built specs carry it
            # (``op_to_skill`` stamps ``mission``); fall back to the graph node's
            # task one-liner (``data.desc``) so a hand-built node still shows intent.
            spec_mission = spec.get("mission") if isinstance(spec, dict) else None
            mission = spec_mission or data.get("desc") or ""
            # Planned op count = how many operations this worker runs (drives the FE
            # "N bước" hint while running). 0 when the spec declares no op list.
            spec_ops = spec.get("operations") if isinstance(spec, dict) else None
            planned_op_count = len(spec_ops) if isinstance(spec_ops, list) else 0
            out.append({
                "id": str(sid), "title": str(title),
                "capability": s.get("capability") or "",
                "depends_on": [str(d) for d in (s.get("depends_on") or []) if d],
                "skill_type": str(skill_type), "skill_spec_id": skill_spec_id or "",
                "mission": str(mission).strip(), "planned_op_count": planned_op_count,
            })
        return out

    # Fallback: a bare graph (nodes/edges, no compiled steps). depends_on is
    # derived from incoming edges so the planned graph still renders + lays out.
    if graph_nodes:
        edges = definition.get("edges") if isinstance(definition.get("edges"), list) else []
        deps: dict[str, list[str]] = {}
        for e in edges:
            if not isinstance(e, dict):
                continue
            src = e.get("source") or e.get("from")
            tgt = e.get("target") or e.get("to")
            if src and tgt and str(src) != str(tgt):
                deps.setdefault(str(tgt), [])
                if str(src) not in deps[str(tgt)]:
                    deps[str(tgt)].append(str(src))
        for n in graph_nodes:
            if not isinstance(n, dict):
                continue
            nid = n.get("id")
            if not nid or str(nid) in seen:
                continue
            seen.add(str(nid))
            data = n.get("data") if isinstance(n.get("data"), dict) else {}
            title = data.get("label") or data.get("title") or nid
            out.append({
                "id": str(nid), "title": str(title), "capability": "",
                "depends_on": deps.get(str(nid), []),
                "skill_type": str(n.get("type") or ""), "skill_spec_id": "",
                "mission": str(data.get("desc") or "").strip(), "planned_op_count": 0,
            })
    return out


def _index_invocations(inv_rows, contrib_by_task, rerun_counts):
    """Index live invocations by both task_id and worker_id (slug-tolerant) so a
    planned node can be matched whichever id the executor recorded. Later rows
    win (a retry's terminal status overwrites the earlier 'running'). Returns
    ``(by_task_id, by_worker_id)`` of fully-built overlay node dicts."""
    from services.runtime.specs.ids import slug_skill_id

    by_task: dict[str, dict] = {}
    by_worker: dict[str, dict] = {}
    for r in inv_rows:
        rd = dict(r)
        task_id = rd.get("task_id") or ""
        worker_id = rd.get("worker_id") or ""
        spec = _lookup_skill_spec(worker_id)
        display_name = rd.get("display_name_at_decision") or (spec.display_name if spec else worker_id)
        kind = spec.skill_type if spec else ""  # `kind` field removed; skill_type is the taxonomy
        capability = spec.capabilities[0].name if (spec and spec.capabilities) else ""
        contrib = contrib_by_task.get(task_id) if task_id else None
        overlay = {
            "worker_id": worker_id, "display_name": display_name, "kind": kind,
            "capability": capability,
            "status": rd.get("status") or "pending",
            "started_at": rd.get("started_at"), "finished_at": rd.get("finished_at"),
            "duration_ms": _compute_duration_ms(rd.get("started_at"), rd.get("finished_at")),
            "summary": (contrib or {}).get("action") or "",
            "output_ref": ({"type": "evidence", "ref": contrib["evidence_uri"]}
                           if contrib and contrib.get("evidence_uri") else None),
            "rerun_count": rerun_counts.get(task_id, 0), "error": rd.get("error_code"),
            "role": (contrib or {}).get("role"), "domain": rd.get("domain") or "",
        }
        if task_id:
            by_task[task_id] = overlay
        if worker_id:
            by_worker[worker_id] = overlay
            by_worker[slug_skill_id(worker_id, "skill")] = overlay
    return by_task, by_worker


def _build_nodes_from_definition(definition, inv_rows, contrib_by_task, rerun_counts,
                                 step_rows=None):
    """Build the FULL planned graph (every definition node) overlaid with live
    status — the contract behind the run-page orchestration diagram.

    Each planned node starts ``pending`` and is overlaid with its real status from
    TWO sources, in priority order: (1) a matching ``worker_invocation`` (richest —
    carries identity/rerun/role/domain; matched by node id == ``task_id``, by
    slug(node id) == ``worker_id``, or by the node's bound ``skill_spec`` id), then
    (2) the authoritative ``run_steps`` lifecycle keyed by ``step_id`` == node id.

    Why the run_steps fallback matters: ``run_steps`` (step_started/step_finished)
    is written for EVERY step by both engines, but an ``worker_invocation`` row is
    NOT — an ``ai_generated`` worker whose node-id is a graph node (not a registered
    capability) hits the ``worker_invocations.worker_id`` FK to ``workers`` and its
    invocation row is rejected. Without the run_steps overlay such a node stays
    ``pending`` forever even though the step actually succeeded, making a SUCCEEDED
    run look like it never ran. run_steps is the source of truth for node status.

    Returns ``(nodes, task_order, node_by_worker, edges)`` or ``None`` when the
    definition declares no planned nodes (caller falls back to the
    invocation-derived path — no regression).
    """
    from services.runtime.specs.ids import slug_skill_id

    planned = _planned_steps_from_definition(definition)
    if not planned:
        return None

    by_task, by_worker = _index_invocations(inv_rows, contrib_by_task, rerun_counts)
    # Index run_steps status by step_id (== node id); a later attempt (ORDER BY id)
    # overwrites an earlier one so the latest lifecycle state wins.
    step_by_id: dict[str, dict] = {}
    for s in (step_rows or []):
        sd = dict(s)
        sid = sd.get("step_id")
        if sid:
            step_by_id[sid] = sd

    nodes: list[dict] = []
    task_order: list[str] = []
    node_by_worker: dict[str, list[str]] = {}

    for p in planned:
        nid = p["id"]
        task_order.append(nid)
        # Match a live invocation: prefer task_id == node id, then the bound spec
        # id, then slug(node id) — all three resolve to the same worker_invocation
        # the executor wrote (task_id=step id, worker_id=spec id=slug(node id)).
        overlay = (by_task.get(nid)
                   or (by_worker.get(p["skill_spec_id"]) if p["skill_spec_id"] else None)
                   or by_worker.get(slug_skill_id(nid, "skill")))
        cap = (overlay or {}).get("capability") or p["capability"]
        # capability_label_vi prefers the capability label; for a bare team node
        # with no capability, fall back to the design-time skill_type as the kind.
        cap_label_vi = CAPABILITY_LABEL_VI.get(cap, cap) or p["skill_type"]
        worker_id = (overlay or {}).get("worker_id") or p["skill_spec_id"]
        display_name = (overlay or {}).get("display_name") or p["title"]
        kind = (overlay or {}).get("kind") or p["skill_type"]
        # Authoritative status fallback: when no invocation overlaid this node, use
        # the run_steps lifecycle (keyed by step_id == node id) so a node that
        # actually ran never shows a phantom "pending".
        step = step_by_id.get(nid) or {}
        ov_started = (overlay or {}).get("started_at")
        ov_finished = (overlay or {}).get("finished_at")
        started_at = ov_started or step.get("started_at")
        finished_at = ov_finished or step.get("finished_at")
        duration_ms = (overlay or {}).get("duration_ms")
        if duration_ms is None:
            duration_ms = _compute_duration_ms(started_at, finished_at)
        # Parallel OUTPUT fallback (mirrors the status fallback above): the
        # invocation overlay carries no output for an ``ai_generated`` node (its
        # worker_invocations row was rejected by the worker_id FK), but the
        # authoritative per-step output lives in run_steps.outputs_json. When the
        # overlay has no summary/output_ref, derive both from the step output so
        # WorkerDetailPanel shows the real result instead of "Chưa có kết quả".
        summary = (overlay or {}).get("summary") or ""
        output_ref = (overlay or {}).get("output_ref")
        if not summary or not output_ref:
            step_summary, step_output_ref = _summarize_step_outputs(step.get("outputs_json"))
            summary = summary or (step_summary or "")
            output_ref = output_ref or step_output_ref
        # The RESOLVED input + per-op log come from the SAME cohesive run_steps row
        # (an ai_generated node has no worker_invocations overlay, so this is the only
        # source). input_ref mirrors output_ref → WorkerDetailPanel's Input tab shows
        # the upstream-handed data; `log` drives the Log tab.
        input_ref = _summarize_step_inputs(step.get("inputs_json"))
        step_log = _step_log_entries(step.get("log_json"))
        node = {
            "task_id": nid, "worker_id": worker_id, "display_name": display_name,
            "kind": kind, "capability": cap, "capability_label_vi": cap_label_vi,
            "status": (overlay or {}).get("status") or step.get("status") or "pending",
            "depends_on": p["depends_on"],
            "started_at": started_at,
            "finished_at": finished_at,
            "duration_ms": duration_ms,
            "summary": summary,
            "input_ref": input_ref, "output_ref": output_ref,
            "rerun_count": (overlay or {}).get("rerun_count", 0),
            "error": (overlay or {}).get("error"),
            "role": (overlay or {}).get("role"),
            "domain": (overlay or {}).get("domain") or "",
            "log": step_log,
            # Mission + planned op count are DESIGN-TIME (what the worker is meant to
            # do / how many ops it runs) — taken from the planned descriptor, NOT the
            # live overlay, so they're stable from pending through terminal.
            "mission": p.get("mission") or "",
            "planned_op_count": p.get("planned_op_count") or 0,
        }
        nodes.append(node)
        if worker_id:
            node_by_worker.setdefault(worker_id, []).append(nid)

    # Edges from the planned dependency graph (depends_on per node). The
    # sequential control-flow pass in _build_edges still adds a next-step chain
    # over task_order; the explicit depends_on edges here capture fan-in/fan-out.
    edges: list[dict] = []
    node_id_set = set(task_order)
    for p in planned:
        for dep in p["depends_on"]:
            if dep in node_id_set and dep != p["id"]:
                edges.append({"from": dep, "to": p["id"], "type": "control"})

    return nodes, task_order, node_by_worker, edges


def _build_nodes_from_steps(step_rows):
    """Fallback: build nodes from run_steps when no invocations exist."""
    nodes: list[dict] = []
    task_order: list[str] = []
    for r in step_rows:
        rd = dict(r)
        task_id = rd["step_id"]
        task_order.append(task_id)
        step_summary, step_output_ref = _summarize_step_outputs(rd.get("outputs_json"))
        nodes.append({
            "task_id": task_id, "worker_id": "", "display_name": "", "kind": "",
            "capability": rd.get("step_type") or "",
            "capability_label_vi": CAPABILITY_LABEL_VI.get(rd.get("step_type") or "", rd.get("step_type") or ""),
            "status": rd.get("status") or "pending", "depends_on": [],
            "started_at": rd.get("started_at"), "finished_at": rd.get("finished_at"),
            "duration_ms": _compute_duration_ms(rd.get("started_at"), rd.get("finished_at")),
            "summary": step_summary or "",
            "input_ref": _summarize_step_inputs(rd.get("inputs_json")),
            "output_ref": step_output_ref,
            "rerun_count": 0, "error": rd.get("error"),
            "role": None, "domain": "",
            "log": _step_log_entries(rd.get("log_json")),
            # No worker/spec on the bare-steps fallback → no mission/op count.
            "mission": "", "planned_op_count": 0,
        })
    return nodes, task_order
