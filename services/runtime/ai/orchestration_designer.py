"""AI Orchestration Designer (G4) — generates DSL v2 workflow from team proposal.

Mock mode: LLM_MOCK=1 env var bypasses real LLM with deterministic heuristic.
"""
from __future__ import annotations

import logging
from collections import deque
from typing import Any

from services.runtime.ai.injection_defense import defended_prompt
from services.runtime.ai.llm_service import LLMService
from services.runtime.builder_dsl import STEP_KINDS, validate_dsl

logger = logging.getLogger("agentos.ai.orchestration_designer")

# SkillType → DSL step kind mapping
_SKILL_TYPE_TO_STEP: dict[str, str] = {
    "fetch": "fetch",
    "transform": "transform",
    "reconcile": "reconcile",
    "detect": "transform",  # anomaly_detect not in STEP_KINDS
    "report": "report",
    "approval": "approval",
    "notify": "notify",
    "mapping": "mapping",
    "human": "approval",
    "governance_gate": "rules",  # not in STEP_KINDS, use rules
    "action": "action",
    "rules": "rules",
}

_SUBMIT_ORCHESTRATION_TOOL = {
    "name": "submit_orchestration",
    "description": "Submit the orchestration design as a DSL v2 workflow.",
    "input_schema": {
        "type": "object",
        "required": ["steps", "edges", "parallel_groups"],
        "properties": {
            "steps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "type", "label"],
                    "properties": {
                        "id": {"type": "string"},
                        "type": {"type": "string"},
                        "label": {"type": "string"},
                        "config": {"type": "object"},
                    },
                },
            },
            "edges": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["source", "target"],
                    "properties": {
                        "source": {"type": "string"},
                        "target": {"type": "string"},
                    },
                },
            },
            "parallel_groups": {
                "type": "array",
                "items": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
}


def _resolve_step_kind(skill_type: str) -> tuple[str, str | None]:
    """Map skill_type to STEP_KINDS. Returns (kind, warning_or_None)."""
    kind = _SKILL_TYPE_TO_STEP.get(skill_type)
    if kind and kind in STEP_KINDS:
        return kind, None
    # Direct match in STEP_KINDS
    if skill_type in STEP_KINDS:
        return skill_type, None
    # Fallback
    return "transform", f"SkillType '{skill_type}' has no exact STEP_KIND match; fell back to 'transform'"


# ── Cycle detection + topo sort ─────────────────────────────────────────────


def _topo_sort(node_ids: list[str], edges: list[dict[str, str]]) -> list[str] | None:
    """Return topological order or None if cycle detected."""
    adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
    indegree: dict[str, int] = {nid: 0 for nid in node_ids}
    for e in edges:
        src, tgt = e["source"], e["target"]
        if src in adj and tgt in indegree:
            adj[src].append(tgt)
            indegree[tgt] += 1
    queue = deque(n for n, d in indegree.items() if d == 0)
    order: list[str] = []
    while queue:
        n = queue.popleft()
        order.append(n)
        for nxt in adj[n]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if len(order) != len(node_ids):
        return None
    return order


def _find_parallel_groups(node_ids: list[str], edges: list[dict[str, str]]) -> list[list[str]]:
    """Find groups of nodes that share the same set of predecessors (can run in parallel)."""
    preds: dict[str, set[str]] = {nid: set() for nid in node_ids}
    for e in edges:
        if e["target"] in preds:
            preds[e["target"]].add(e["source"])
    # Group by identical predecessor sets (only groups of size > 1)
    from collections import defaultdict
    groups_map: dict[frozenset[str], list[str]] = defaultdict(list)
    for nid in node_ids:
        if preds[nid]:  # skip roots
            groups_map[frozenset(preds[nid])].append(nid)
    return [g for g in groups_map.values() if len(g) > 1]


def relabel_nodes_with_personas(graph: dict[str, Any] | None, skills: list[dict[str, Any]]) -> bool:
    """Relabel graph nodes IN PLACE with the matching skill PERSONA name ("An …").

    The designer labels nodes by task description, dropping the display name —
    but the UI must surface persona names (recurring defect class). The prior
    task label is preserved as ``data.desc`` so nothing is lost. Shared by the
    POST /propose route AND the chat ``build_team`` executor (one relabel rule,
    no drift). Returns True when at least one node changed (caller persists).
    """
    if not graph or not graph.get("nodes") or not skills:
        return False
    name_by_id = {a.get("id"): a.get("name") for a in skills}
    relabeled = False
    for n in graph["nodes"]:
        nm = name_by_id.get(n.get("id"))
        if not nm:
            continue
        data = n.setdefault("data", {})
        if data.get("label") != nm:
            task = data.get("desc") or data.get("title") or data.get("label")
            if task and task != nm:
                data["desc"] = task
            data["label"] = nm
            data["title"] = nm
            relabeled = True
    return relabeled


# ── Mock heuristic ──────────────────────────────────────────────────────────


def _mock_design(team_proposal: dict[str, Any]) -> dict[str, Any]:
    """Deterministic heuristic: topo-sort skills from proposal edges, map to DSL."""
    skills = team_proposal.get("skills", [])
    orchestration = team_proposal.get("orchestration", {})
    edges_raw = orchestration.get("edges", [])

    if not skills:
        return {"ok": False, "error": "EMPTY_TEAM"}

    # Build skill lookup
    skill_map: dict[str, dict[str, Any]] = {}
    for a in skills:
        aid = a.get("id") or a.get("name", "")
        skill_map[aid] = a

    # Normalize edges
    edges: list[dict[str, str]] = []
    node_ids: list[str] = list(skill_map.keys())
    for e in edges_raw:
        src = e.get("from") or e.get("source", "")
        tgt = e.get("to") or e.get("target", "")
        if src in skill_map and tgt in skill_map:
            edges.append({"source": src, "target": tgt})

    # Cycle detection
    order = _topo_sort(node_ids, edges)
    if order is None:
        return {"ok": False, "error": "CYCLE_DETECTED"}

    # Build DSL nodes + edges
    warnings: list[str] = []
    dsl_nodes: list[dict[str, Any]] = []
    for i, aid in enumerate(order):
        skill = skill_map[aid]
        skill_type = skill.get("skill_type", skill.get("type", "transform"))
        kind, warn = _resolve_step_kind(skill_type)
        if warn:
            warnings.append(warn)
        dsl_nodes.append({
            "id": aid,
            "type": kind,
            "position": {"x": 100, "y": 100 + i * 120},
            "data": {
                "label": skill.get("name", aid),
                "stepType": kind,
                "title": skill.get("name", aid),
                "config": {},
            },
        })

    dsl_edges: list[dict[str, Any]] = [
        {"id": f"e_{e['source']}_{e['target']}", "source": e["source"], "target": e["target"]}
        for e in edges
    ]

    parallel_groups = _find_parallel_groups(order, edges)

    dsl = {
        "version": 2,
        "template_id": "ai_generated.orchestration",
        "metadata": {"name": "AI-Generated Orchestration", "description": "Generated from team proposal"},
        "nodes": dsl_nodes,
        "edges": dsl_edges,
    }

    # Validate
    vresult = validate_dsl(dsl)
    if not vresult.ok:
        return {
            "ok": False,
            "error": "INVALID_DSL",
            "validation": {"ok": False, "errors": vresult.errors, "warnings": warnings},
        }

    return {
        "ok": True,
        "data": {
            "dsl": dsl,
            "graph": {"nodes": dsl_nodes, "edges": dsl_edges, "parallel_groups": parallel_groups},
            "validation": {"ok": True, "errors": [], "warnings": warnings},
        },
    }


# ── LLM path ───────────────────────────────────────────────────────────────


def _build_llm_prompt(team_proposal: dict[str, Any], analysis: dict[str, Any] | None) -> tuple[str, str]:
    """Build system + user prompts for orchestration design."""
    valid_kinds = ", ".join(STEP_KINDS)
    system = (
        "You are an orchestration designer. Given a team of AI skills, produce a DAG workflow "
        "using the submit_orchestration tool. Each step must have a type from the allowed set: "
        f"[{valid_kinds}]. The graph MUST be acyclic (DAG). "
        "Map skill_types to step types. If unsure, use 'transform'. "
        "CRITICAL: each step's `id` MUST be exactly the `id` of the corresponding skill in the "
        "team proposal (one step per skill) — never invent new ids — otherwise the step cannot "
        "bind to that skill's executable spec and would run as a no-op."
    )
    import json
    user_parts = [f"Team proposal:\n{json.dumps(team_proposal, ensure_ascii=False, indent=2)}"]
    if analysis:
        user_parts.append(f"\nAnalysis context:\n{json.dumps(analysis, ensure_ascii=False, indent=2)}")
    user = "\n".join(user_parts)
    return system, user


def _llm_result_to_dsl(tool_input: dict[str, Any]) -> dict[str, Any]:
    """Convert LLM tool_input to DSL v2 format."""
    steps = tool_input.get("steps", [])
    edges_raw = tool_input.get("edges", [])
    parallel_groups = tool_input.get("parallel_groups", [])

    dsl_nodes: list[dict[str, Any]] = []
    for i, step in enumerate(steps):
        kind = step.get("type", "transform")
        if kind not in STEP_KINDS:
            kind = "transform"
        dsl_nodes.append({
            "id": step["id"],
            "type": kind,
            "position": {"x": 100, "y": 100 + i * 120},
            "data": {
                "label": step.get("label", step["id"]),
                "stepType": kind,
                "title": step.get("label", step["id"]),
                "config": step.get("config", {}),
            },
        })

    dsl_edges = [
        {"id": f"e_{e['source']}_{e['target']}", "source": e["source"], "target": e["target"]}
        for e in edges_raw
    ]

    dsl = {
        "version": 2,
        "template_id": "ai_generated.orchestration",
        "metadata": {"name": "AI-Generated Orchestration", "description": "LLM-designed workflow"},
        "nodes": dsl_nodes,
        "edges": dsl_edges,
    }
    return dsl, dsl_nodes, dsl_edges, parallel_groups


def _pin_activity_kinds(dsl_nodes: list[dict[str, Any]], team_proposal: dict[str, Any]) -> None:
    """Keep the I/O-activity step kinds the COMPOSER chose — never the designer's guess.

    An activity-backed kind (``activity_graph.ACTIVITY_BY_SKILL_TYPE`` — ``dataset_source``
    → ``dataset_read``, ``dataset_sink`` → ``dataset_store``) compiles to a real I/O step
    with its own required config (a reporting ``period``, a ``dataset_ref``). The LLM
    designer only sees ``STEP_KINDS`` and once labelled an uploaded-file skill
    ``dataset_source``: the trial then ran ``dataset_read`` with ``period=None`` and the
    whole request 500'd (teach E2E 2026-10-18). Rule, deterministic and registry-driven:
    a node that IS a team skill gets an activity kind iff its skill_type is that activity
    type; any other activity kind on it falls back to the skill_type's own step kind.
    Mutates ``dsl_nodes`` in place (``data.stepType`` follows ``type``).
    """
    from .activity_graph import ACTIVITY_BY_SKILL_TYPE

    # Keyed exactly the way ``design_orchestration`` derives a node id (``id`` else
    # ``name``) and read with the SAME accessor ``_rule_design`` uses (``skill_type``
    # else ``type``) — a second spelling here would silently skip (or mis-pin) the very
    # nodes it exists to protect.
    skill_type_by_id = {
        str(s.get("id") or s.get("name") or ""): str(s.get("skill_type") or s.get("type") or "")
        for s in team_proposal.get("skills") or []
        if isinstance(s, dict) and (s.get("id") or s.get("name"))
    }
    for node in dsl_nodes:
        skill_type = skill_type_by_id.get(str(node.get("id")))
        if not skill_type:
            # Not a team skill, or a skill with no declared type: no evidence to pin
            # with, so the designer's kind stands (never guess — rules §0 #4).
            continue
        kind = node.get("type")
        if skill_type in ACTIVITY_BY_SKILL_TYPE:
            pinned = skill_type
        elif kind in ACTIVITY_BY_SKILL_TYPE:
            pinned = _resolve_step_kind(skill_type)[0]
        else:
            continue
        if pinned != kind:
            logger.info("orchestration: step %s kind %r → %r (skill_type %r)",
                        node.get("id"), kind, pinned, skill_type)
            node["type"] = pinned
            node.setdefault("data", {})["stepType"] = pinned


def _llm_design(
    team_proposal: dict[str, Any],
    analysis: dict[str, Any] | None,
    llm: LLMService,
    tenant_id: str,
    session_id: str,
) -> dict[str, Any]:
    """Use LLM to design orchestration."""
    system, user = _build_llm_prompt(team_proposal, analysis)
    final_system, wrapped_user, _events = defended_prompt(system, user, surface="builder")

    resp = llm.complete_with_tool(
        feature="design_orchestration",
        system_prompt=final_system,
        user_prompt=wrapped_user,
        tools=[_SUBMIT_ORCHESTRATION_TOOL],
        tool_choice={"type": "tool", "name": "submit_orchestration"},
        metadata={"tenant_id": tenant_id, "session_id": session_id, "dataset_kind": "synthetic"},
    )

    if not resp.tool_input:
        return {"ok": False, "error": "LLM_NO_TOOL_OUTPUT"}

    dsl, dsl_nodes, dsl_edges, parallel_groups = _llm_result_to_dsl(resp.tool_input)
    vresult = validate_dsl(dsl)

    if not vresult.ok:
        # Retry once with validation errors as context
        retry_user = (
            f"{wrapped_user}\n\nPrevious attempt had validation errors: {vresult.errors}. "
            "Fix these issues and resubmit."
        )
        resp2 = llm.complete_with_tool(
            feature="design_orchestration",
            system_prompt=final_system,
            user_prompt=retry_user,
            tools=[_SUBMIT_ORCHESTRATION_TOOL],
            tool_choice={"type": "tool", "name": "submit_orchestration"},
            metadata={"tenant_id": tenant_id, "session_id": session_id, "dataset_kind": "synthetic"},
        )
        if not resp2.tool_input:
            return {
                "ok": False,
                "error": "INVALID_DSL",
                "validation": {"ok": False, "errors": vresult.errors, "warnings": []},
            }
        dsl, dsl_nodes, dsl_edges, parallel_groups = _llm_result_to_dsl(resp2.tool_input)
        vresult = validate_dsl(dsl)
        if not vresult.ok:
            return {
                "ok": False,
                "error": "INVALID_DSL",
                "validation": {"ok": False, "errors": vresult.errors, "warnings": []},
            }

    _pin_activity_kinds(dsl_nodes, team_proposal)
    return {
        "ok": True,
        "data": {
            "dsl": dsl,
            "graph": {"nodes": dsl_nodes, "edges": dsl_edges, "parallel_groups": parallel_groups},
            "validation": {"ok": True, "errors": [], "warnings": []},
        },
    }


# ── Public API ──────────────────────────────────────────────────────────────


def design_orchestration(
    team_proposal: dict[str, Any],
    analysis: dict[str, Any] | None = None,
    *,
    tenant_id: str = "",
    session_id: str = "",
    llm: LLMService | None = None,
    mock: bool | None = None,
) -> dict[str, Any]:
    """Design workflow orchestration from a team proposal.

    Returns: {ok, data: {dsl, graph, validation}, error?}
    """
    from services.api.config import llm_mock_enabled
    use_mock = llm_mock_enabled(mock)

    # Validate input
    skills = team_proposal.get("skills", [])
    if not skills:
        return {"ok": False, "error": "EMPTY_TEAM"}

    # Check for cycles early
    orchestration = team_proposal.get("orchestration", {})
    edges_raw = orchestration.get("edges", [])
    skill_ids = [a.get("id") or a.get("name", "") for a in skills]
    edges_norm: list[dict[str, str]] = []
    for e in edges_raw:
        src = e.get("from") or e.get("source", "")
        tgt = e.get("to") or e.get("target", "")
        if src and tgt:
            edges_norm.append({"source": src, "target": tgt})

    order = _topo_sort(skill_ids, edges_norm)
    if order is None:
        return {"ok": False, "error": "CYCLE_DETECTED"}

    if use_mock:
        return _mock_design(team_proposal)

    if llm is None:
        llm = LLMService()

    return _llm_design(team_proposal, analysis, llm, tenant_id, session_id)
