"""Wave 3: chat-driven skill decomposition (spec: llm-skill-edit-spec-reproposal R-07).

Split ONE skill into N per-entity skills — atomically across ``skill_specs``,
``current_graph`` (replace the node, fan out its edges) and ``team_proposal.skills``.
Two-phase like the spec/graph directives: ``handle_decompose`` parks a validated team
change + returns the FeedbackState ``proposed`` with a team-level diff; ``approve_team_directive``
re-validates (fail-closed) and commits. Extracted from routes_teams_directives.py to keep
that router under the 400-LOC guardrail.
"""
from __future__ import annotations

import copy

from fastapi import HTTPException

from ._teams_helpers import _emit_sse, _record_audit


def _empty_diff() -> dict:
    return {"added": [], "removed": [], "changed": []}


def handle_decompose(session_id, sess, store, tenant_id, p, current_spec, result, directive_id) -> dict:
    """Build + park a decompose; return FeedbackState 'proposed' + team diff (skills +N/-1)."""
    from services.runtime.ai.directive_engine import decompose_node, validate_graph

    new_specs = result["proposed_specs"] or []
    remove_id = result["remove_skill_id"]
    graph = sess.get("current_graph") or {"nodes": [], "edges": []}
    old_node = next((n for n in graph.get("nodes", []) if n.get("id") == remove_id), None)
    base_pos = (old_node or {}).get("position") or {"x": 100, "y": 100}

    # Fail-closed: a generated copy id must not collide with a SURVIVING skill (an
    # existing spec or graph node other than the one being replaced) — that would
    # break the skill_id==node.id==card.id invariant (dedup would drop the second
    # node, leaving an orphan spec/card). _build_decomposed_specs already makes the
    # N ids unique among themselves; this guards against the rest of the team.
    survivors = {s.get("skill_id") for s in (sess.get("skill_specs") or []) if s.get("skill_id") != remove_id}
    survivors |= {n.get("id") for n in graph.get("nodes", []) if n.get("id") != remove_id}
    clashes = sorted({s["skill_id"] for s in new_specs if s["skill_id"] in survivors})
    if clashes:
        msg = f"Trùng skill_id với skill đang có: {', '.join(clashes)}"
        return {"ok": True, "data": {
            "directive_id": None, "status": "error", "interpretation": result["change_summary"],
            "change_summary": result["change_summary"], "diff": _empty_diff(),
            "validation_errors": [msg], "not_applicable_reason": None,
            "suggestion": None, "clarification_question": None}}

    new_nodes: list[dict] = []
    for i, s in enumerate(new_specs):
        node = copy.deepcopy(old_node) if old_node else {"type": s.get("skill_type"), "data": {}}
        node["id"] = s["skill_id"]
        data = dict(node.get("data") or {})
        data["label"] = s["name"]
        data["title"] = s["name"]
        node["data"] = data
        node["position"] = {"x": base_pos.get("x", 100) + i * 48, "y": base_pos.get("y", 100) + i * 64}
        new_nodes.append(node)

    new_graph = decompose_node(graph, remove_id, new_nodes)
    verrs = validate_graph(new_graph)
    if verrs:
        return {"ok": True, "data": {
            "directive_id": None, "status": "error", "interpretation": result["change_summary"],
            "change_summary": result["change_summary"], "diff": _empty_diff(),
            "validation_errors": verrs, "suggestion": None, "clarification_question": None}}

    proposal = sess.get("team_proposal") or {}
    old_card = next((a for a in (proposal.get("skills") or []) if a.get("id") == remove_id), {})
    new_cards = [{
        "id": s["skill_id"], "name": s["name"],
        "skill_type": old_card.get("skill_type") or s.get("skill_type"),
        "mission": s.get("mission") or old_card.get("mission", ""),
        "config_draft": dict(old_card.get("config_draft") or {}), "is_new_type": False,
    } for s in new_specs]

    diff = {"added": [f"skill[{s['skill_id']}]" for s in new_specs],
            "removed": [f"skill[{remove_id}]"], "changed": []}

    pending = dict(sess.get("pending_team_directives") or {})
    pending[directive_id] = {
        "kind": "decompose", "remove_id": remove_id, "new_specs": new_specs,
        "new_graph": new_graph, "new_cards": new_cards, "diff": diff,
        "summary": result["change_summary"],
    }
    store.update(session_id, pending_team_directives=pending)
    _emit_sse(session_id, "phase_complete", {"phase": "directive", "session_id": session_id, "directive_id": directive_id})
    _record_audit(tenant_id, session_id, p, "directive_decompose", "orchestrate",
                  before_state={"skill_id": remove_id},
                  after_state={"into": [s["skill_id"] for s in new_specs]})

    return {"ok": True, "data": {
        "directive_id": directive_id, "status": "proposed",
        "interpretation": result["change_summary"], "change_summary": result["change_summary"],
        "diff": diff, "validation_errors": [], "not_applicable_reason": None,
        "suggestion": None, "clarification_question": None}}


def approve_team_directive(session_id, directive_id, sess, store, tenant_id, p) -> dict:
    """Commit a parked decompose: remove the original + add N skills across
    skill_specs + current_graph + team_proposal (fail-closed re-validation)."""
    from services.runtime.specs.validator import validate_skill_spec
    from services.runtime.ai.directive_engine import validate_graph

    pending = dict(sess.get("pending_team_directives") or {})
    entry = pending.get(directive_id)
    if not entry:
        raise HTTPException(404, "team directive not found or not pending")

    new_specs = entry["new_specs"]
    new_graph = entry["new_graph"]
    remove_id = entry["remove_id"]

    spec_errors: list[str] = []
    for s in new_specs:
        r = validate_skill_spec(s)
        if not r.ok:
            spec_errors.extend(str(e) for e in r.errors)
    graph_errors = validate_graph(new_graph)
    if spec_errors or graph_errors:
        pending.pop(directive_id, None)
        store.update(session_id, pending_team_directives=pending)
        _record_audit(tenant_id, session_id, p, "approve_decompose_rejected", "orchestrate",
                      after_state={"directive_id": directive_id,
                                   "validation_errors": spec_errors + graph_errors})
        raise HTTPException(422, {"error": "DECOMPOSE_INVALID",
                                  "validation_errors": spec_errors + graph_errors,
                                  "directive_id": directive_id})

    specs = [s for s in (sess.get("skill_specs") or []) if s.get("skill_id") != remove_id]
    specs.extend(new_specs)
    proposal = dict(sess.get("team_proposal") or {})
    skills = [a for a in (proposal.get("skills") or []) if a.get("id") != remove_id]
    skills.extend(entry["new_cards"])
    proposal["skills"] = skills

    pending.pop(directive_id, None)
    store.update(session_id, skill_specs=specs, current_graph=new_graph,
                 team_proposal=proposal, pending_team_directives=pending)
    _record_audit(tenant_id, session_id, p, "approve_decompose", "orchestrate",
                  after_state={"directive_id": directive_id, "removed": remove_id,
                               "into": [s["skill_id"] for s in new_specs]})

    return {"ok": True, "data": {"applied": True, "decomposed": remove_id,
                                 "into": [s["skill_id"] for s in new_specs],
                                 "current_graph": new_graph, "diff": entry["diff"]}}
