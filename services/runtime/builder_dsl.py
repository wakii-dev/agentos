"""Workflow Builder DSL validator + dry-run engine (T5 — Sprint 14).

This module owns the **single source of truth** for the AgentOps workflow DSL:

1. Schema loading — reads ``templates/_schema/workflow-dsl.v1.json`` once at
   import time and constructs a ``Draft202012Validator``. The schema itself is
   self-checked (``check_schema``) so a malformed schema crashes the API on
   boot rather than 500-ing per request.

2. Structural validation (``validate_dsl``) — runs jsonschema first, then the
   3 cross-cutting rules that jsonschema can't express:
   - all edge ``source``/``target`` must reference an existing node ``id``
   - node ``id`` must be unique inside ``nodes[]``
   - the graph must be acyclic (DFS, returns the first cycle path it finds)

   Returns a structured ``ValidationResult`` rather than raising — callers
   decide whether to 422 or surface as JSON.

3. Dry-run engine (``dry_run``) — walks the DAG in topological order and
   invokes per-kind ``_DRY_RUN_ADAPTERS`` to produce a mock output dict per
   step. The adapter signature is purposefully tiny — ``(step, input_payload)
   -> output_payload`` — because the goal is **preview only**: no Temporal, no
   network, no real side-effects. Adapters are pure-function mock executors.

   The output schema is documented inline on ``DryRunResult``.

Design decisions (recorded in SDD §T5):
- jsonschema over pydantic — Pydantic v2 validates a fixed Python class shape,
  but our DSL needs schema-by-data-file semantics (the same schema is also
  loaded by FE for client-side hints), and ``$id``/``$ref`` interop. The
  jsonschema library handles Draft 2020-12 with stable error paths.
- Draft 2020-12 over Draft 7 — current default in 4.25+ ; ``best_match`` works
  cleanly with ``anyOf``/``oneOf``.
- Dry-run mock-only — running the real Temporal worker for a preview would
  (a) make the Builder feel like a 3-second loading spinner instead of a sub-
  100 ms preview, and (b) leak side-effects (file writes, e-invoice posts).
  The adapter pattern keeps the door open: once the runtime exposes a
  ``WorkflowExecutor.preview`` method, swap the adapter to call it.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import json

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match


# ── Schema loading ───────────────────────────────────────────────────────────

_SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "templates" / "_schema" / "workflow-dsl.v1.json"
)

with _SCHEMA_PATH.open("r", encoding="utf-8") as _fh:
    _DSL_SCHEMA: dict[str, Any] = json.load(_fh)

# Boot-time check — surfaces a malformed schema at import, not first request.
Draft202012Validator.check_schema(_DSL_SCHEMA)
_VALIDATOR = Draft202012Validator(_DSL_SCHEMA)


# Closed set of step kinds — kept in sync with the schema enum at import time
# so a typo here is caught by the schema-driven test in test_builder_dsl.py.
STEP_KINDS: tuple[str, ...] = tuple(
    _DSL_SCHEMA["$defs"]["stepKind"]["enum"]  # type: ignore[index]
)


# ── Validation ───────────────────────────────────────────────────────────────


@dataclass
class ValidationResult:
    """Outcome of ``validate_dsl``. ``ok`` mirrors ``not errors``."""

    ok: bool
    errors: list[str] = field(default_factory=list)
    # Optional structured detail (json_path → message) for FE inspector panel.
    error_details: list[dict[str, str]] = field(default_factory=list)


def validate_dsl(dsl: dict[str, Any]) -> ValidationResult:
    """Validate a workflow DSL dict. Never raises — returns a result object."""
    errors: list[str] = []
    details: list[dict[str, str]] = []

    # 1) JSON Schema pass — collect ALL errors (not just first) so the FE
    # inspector can show every issue in one round-trip.
    for err in _VALIDATOR.iter_errors(dsl):
        msg = err.message
        path = err.json_path
        errors.append(f"{path}: {msg}")
        details.append({"path": path, "message": msg, "kind": "schema"})

    # 2) Cross-cutting graph rules (jsonschema can't express these).
    nodes = dsl.get("nodes") if isinstance(dsl.get("nodes"), list) else []
    edges = dsl.get("edges") if isinstance(dsl.get("edges"), list) else []

    seen_ids: set[str] = set()
    duplicate_ids: list[str] = []
    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = n.get("id")
        if not isinstance(nid, str):
            continue
        if nid in seen_ids:
            duplicate_ids.append(nid)
        seen_ids.add(nid)
    for nid in duplicate_ids:
        msg = f"Duplicate node id: {nid}"
        errors.append(msg)
        details.append({"path": "$.nodes", "message": msg, "kind": "graph"})

    for e in edges:
        if not isinstance(e, dict):
            continue
        src, tgt = e.get("source"), e.get("target")
        if src not in seen_ids:
            msg = f"Edge references non-existent source: {src}"
            errors.append(msg)
            details.append({"path": "$.edges", "message": msg, "kind": "graph"})
        if tgt not in seen_ids:
            msg = f"Edge references non-existent target: {tgt}"
            errors.append(msg)
            details.append({"path": "$.edges", "message": msg, "kind": "graph"})

    # 3) Cycle detection — DFS with grey/black colouring.
    cycle = _find_cycle(nodes, edges)
    if cycle:
        msg = f"Cycle detected: {' → '.join(cycle)}"
        errors.append(msg)
        details.append({"path": "$.edges", "message": msg, "kind": "graph"})

    return ValidationResult(ok=not errors, errors=errors, error_details=details)


def _adjacency(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
) -> dict[str, list[str]]:
    adj: dict[str, list[str]] = {
        n["id"]: [] for n in nodes if isinstance(n, dict) and isinstance(n.get("id"), str)
    }
    for e in edges:
        if not isinstance(e, dict):
            continue
        src, tgt = e.get("source"), e.get("target")
        if isinstance(src, str) and isinstance(tgt, str) and src in adj:
            adj[src].append(tgt)
    return adj


def _find_cycle(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
) -> list[str] | None:
    """Return the first cycle as a list of node ids, or None if acyclic."""
    adj = _adjacency(nodes, edges)
    WHITE, GREY, BLACK = 0, 1, 2
    colour: dict[str, int] = {nid: WHITE for nid in adj}
    parent: dict[str, str | None] = {nid: None for nid in adj}

    def dfs(start: str) -> list[str] | None:
        stack: list[str] = [start]
        while stack:
            nid = stack[-1]
            if colour[nid] == WHITE:
                colour[nid] = GREY
            advanced = False
            for nxt in adj.get(nid, []):
                if nxt not in colour:
                    continue
                if colour[nxt] == WHITE:
                    parent[nxt] = nid
                    stack.append(nxt)
                    advanced = True
                    break
                if colour[nxt] == GREY:
                    # Walk back through parent chain from nid → nxt's ancestor
                    cycle = [nxt, nid]
                    cur = parent.get(nid)
                    while cur is not None and cur != nxt:
                        cycle.append(cur)
                        cur = parent.get(cur)
                    cycle.reverse()
                    return cycle
            if not advanced:
                colour[nid] = BLACK
                stack.pop()
        return None

    for nid in adj:
        if colour[nid] == WHITE:
            cyc = dfs(nid)
            if cyc:
                return cyc
    return None


def best_error_message(dsl: dict[str, Any]) -> str | None:
    """Convenience wrapper around ``best_match`` for single-error UX surfaces."""
    err = best_match(_VALIDATOR.iter_errors(dsl))
    return err.message if err else None


# ── Dry-run engine ───────────────────────────────────────────────────────────


@dataclass
class StepTrace:
    step_id: str
    kind: str
    label: str
    status: str  # "ok" | "skipped" | "error"
    duration_ms: int
    output: dict[str, Any]
    error: str | None = None


@dataclass
class DryRunResult:
    success: bool
    steps_executed: int
    outputs_per_step: list[StepTrace]
    errors: list[str]
    total_duration_ms: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "steps_executed": self.steps_executed,
            "outputs_per_step": [s.__dict__ for s in self.outputs_per_step],
            "errors": self.errors,
            "total_duration_ms": self.total_duration_ms,
        }


# ── Per-kind mock adapters ──────────────────────────────────────────────────
# Each adapter receives (node_data, incoming_payloads_list, sample_input)
# and returns a mock output dict that downstream steps can consume.

_AdapterFn = Callable[[dict[str, Any], list[dict[str, Any]], dict[str, Any]], dict[str, Any]]


def _adapter_transform(data: dict[str, Any], incoming: list[dict[str, Any]], sample: dict[str, Any]) -> dict[str, Any]:
    expr = data.get("transformExpr") or "identity"
    src = data.get("sourceField", "input")
    return {
        "kind": "transform",
        "expr": expr,
        "source_field": src,
        "row_count_preview": len(incoming) or 1,
        "preview_rows": [{"_mock": True, "expr": expr}],
    }


def _adapter_fetch(data: dict[str, Any], incoming: list[dict[str, Any]], sample: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "fetch",
        "source": data.get("source", "stub://"),
        "row_count_preview": int(data.get("limit", 10)),
        "preview_rows": [{"_mock": True, "id": i} for i in range(min(int(data.get("limit", 3)), 3))],
    }


def _adapter_approval(data: dict[str, Any], incoming: list[dict[str, Any]], sample: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "approval",
        "approver_role": data.get("approverRole", "finance.approver"),
        "timeout_hours": int(data.get("timeoutHours", 24)),
        "status_preview": "would_pause_for_approval",
    }


def _adapter_notify(data: dict[str, Any], incoming: list[dict[str, Any]], sample: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "notify",
        "channel": data.get("channel", "email"),
        "recipients_preview": data.get("recipients", "finance@local"),
        "would_send": True,
    }


def _adapter_mapping(data: dict[str, Any], incoming: list[dict[str, Any]], sample: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "mapping",
        "field_map_size": len(data.get("fieldMap") or {}),
        "preview_mapped": {"_mock": True},
    }


def _adapter_reconcile(data: dict[str, Any], incoming: list[dict[str, Any]], sample: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "reconcile",
        "source_a": data.get("sourceA", "stub_a"),
        "source_b": data.get("sourceB", "stub_b"),
        "match_key": data.get("matchKey", "id"),
        "matched_preview": 0,
        "unmatched_preview": 0,
    }


def _adapter_rules(data: dict[str, Any], incoming: list[dict[str, Any]], sample: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "rules",
        "condition": data.get("condition", "true"),
        "would_take_branch": "true",
    }


def _adapter_report(data: dict[str, Any], incoming: list[dict[str, Any]], sample: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "report",
        "template": data.get("template", "default"),
        "format": data.get("format", "xlsx"),
        "preview_filename": f"preview_{data.get('template', 'default')}.{data.get('format', 'xlsx')}",
    }


def _adapter_action(data: dict[str, Any], incoming: list[dict[str, Any]], sample: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "action",
        "action_type": data.get("actionType", "noop"),
        "target_url_preview": data.get("targetUrl", ""),
        "would_dispatch": True,
    }


def _adapter_dataset(data: dict[str, Any], incoming: list[dict[str, Any]], sample: dict[str, Any]) -> dict[str, Any]:
    """Side-effect-free preview for period-dataset activity nodes."""
    config = data.get("config") if isinstance(data.get("config"), dict) else {}
    ref = config.get("dataset_ref") if isinstance(config.get("dataset_ref"), dict) else {}
    upstream_id = next((item.get("dataset_id") for item in incoming if item.get("dataset_id")), None)
    return {
        "dataset_id": ref.get("dataset_id") or upstream_id,
        "rows": sample.get("rows", []),
        "simulated": True,
    }


_DRY_RUN_ADAPTERS: dict[str, _AdapterFn] = {
    "transform": _adapter_transform,
    "fetch": _adapter_fetch,
    "approval": _adapter_approval,
    "notify": _adapter_notify,
    "mapping": _adapter_mapping,
    "reconcile": _adapter_reconcile,
    "rules": _adapter_rules,
    "report": _adapter_report,
    "action": _adapter_action,
    "dataset_source": _adapter_dataset,
    "dataset_sink": _adapter_dataset,
}


def _topological_order(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> list[str]:
    """Kahn's algorithm. Caller has already validated acyclicity."""
    adj = _adjacency(nodes, edges)
    indegree: dict[str, int] = {nid: 0 for nid in adj}
    for src, targets in adj.items():
        for t in targets:
            if t in indegree:
                indegree[t] += 1
    queue = deque(nid for nid, deg in indegree.items() if deg == 0)
    order: list[str] = []
    while queue:
        nid = queue.popleft()
        order.append(nid)
        for nxt in adj.get(nid, []):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    # Any remaining indicates a cycle (shouldn't happen post-validate, but be safe)
    if len(order) < len(indegree):
        for nid in indegree:
            if nid not in order:
                order.append(nid)
    return order


def dry_run(dsl: dict[str, Any], sample_input: dict[str, Any] | None = None) -> DryRunResult:
    """Walk the DAG and produce a mock output per step.

    Strict contract: caller MUST have run ``validate_dsl`` first. We still
    re-validate cheaply to fail fast — a dry-run on an invalid DSL would emit
    confusing partial output.
    """
    sample_input = sample_input or {}
    vresult = validate_dsl(dsl)
    if not vresult.ok:
        return DryRunResult(
            success=False,
            steps_executed=0,
            outputs_per_step=[],
            errors=vresult.errors,
            total_duration_ms=0,
        )

    nodes_raw = dsl.get("nodes") or []
    edges_raw = dsl.get("edges") or []
    nodes_by_id: dict[str, dict[str, Any]] = {
        n["id"]: n for n in nodes_raw if isinstance(n, dict) and isinstance(n.get("id"), str)
    }
    inbound: dict[str, list[str]] = {nid: [] for nid in nodes_by_id}
    for e in edges_raw:
        if isinstance(e, dict):
            src, tgt = e.get("source"), e.get("target")
            if tgt in inbound and isinstance(src, str):
                inbound[tgt].append(src)

    order = _topological_order(list(nodes_by_id.values()), list(edges_raw))

    traces: list[StepTrace] = []
    outputs: dict[str, dict[str, Any]] = {}
    total_ms = 0
    errors: list[str] = []

    for i, nid in enumerate(order):
        node = nodes_by_id[nid]
        data = node.get("data") or {}
        kind = (
            node.get("type")
            or data.get("stepType")
            or "transform"
        )
        if kind not in _DRY_RUN_ADAPTERS:
            errors.append(f"Unknown step kind for {nid}: {kind}")
            traces.append(StepTrace(
                step_id=nid, kind=str(kind), label=str(data.get("label", "")),
                status="error", duration_ms=0, output={},
                error=f"no dry-run adapter for kind '{kind}'",
            ))
            continue

        incoming = [outputs[src] for src in inbound[nid] if src in outputs]
        adapter = _DRY_RUN_ADAPTERS[kind]
        # Mock duration: deterministic but varied (12 ms per topo position + 80 base)
        duration = 80 + i * 12
        total_ms += duration
        out = adapter(data, incoming, sample_input)
        outputs[nid] = out
        traces.append(StepTrace(
            step_id=nid, kind=kind, label=str(data.get("label", "")),
            status="ok", duration_ms=duration, output=out,
        ))

    return DryRunResult(
        success=not errors,
        steps_executed=len(traces),
        outputs_per_step=traces,
        errors=errors,
        total_duration_ms=total_ms,
    )


__all__ = [
    "STEP_KINDS",
    "ValidationResult",
    "DryRunResult",
    "StepTrace",
    "validate_dsl",
    "dry_run",
    "best_error_message",
]
