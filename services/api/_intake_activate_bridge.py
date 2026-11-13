"""Bridge a built intake ``WorkflowDefinition`` into the team-session blobs the existing
analyze→propose→activate path consumes — so an intake-built team is DIRECTLY activatable
(and runnable on Temporal) WITHOUT re-running the LLM ``propose`` that would discard the
deterministically-built definition.

Root cause this fixes: ``POST /intake/confirm`` persisted only ``intake_spec.definition``,
but ``POST /activate`` reads ``current_graph`` + ``skill_specs`` + ``team_proposal`` (none
of which the intake flow set). An intake team could be dry-run (logic proven on a sample)
but never activated AS BUILT — ``activate`` 409'd ``NO_GRAPH``, and the FE ``onBuilt`` fell
through to ``propose`` which re-ran the LLM and threw away the carefully-built definition.

``definition_to_proposal_and_graph`` already shapes the ``(proposal, graph)`` pair the trial
runner consumes; here we extend it to ALSO persist the three activate inputs:

  * ``current_graph``    — nodes (id + type + label) + edges, matched to specs by id;
  * ``skill_specs``      — the flat SoT list ``activate`` pairs with graph nodes;
  * ``team_proposal``    — skills carrying ``config_draft.recording_id`` so a taught
                           browser recording propagates into the published workflow;

plus ``proposal_input_hash`` (so the cached-propose short-circuit returns THIS graph
instead of regenerating — see routes_teams.propose) and a reset ``trial_status`` (a
freshly built team has no trial verdict yet — an old green must never satisfy the gate).

Pure data transforms (no I/O) — safe to import anywhere.
"""
from __future__ import annotations

from typing import Any

from ._intake_dry_run import definition_to_proposal_and_graph


def _recording_id_of(skill_spec: dict) -> str | None:
    """The ``recording_id`` of a skill's browser-recording fetch op, if any.

    Carried onto ``team_proposal.skills[].config_draft.recording_id`` so ``activate``
    (which reads config_draft, not the spec op) propagates a taught recording — and so a
    later teach that rewrites config_draft is the single place the real id lives."""
    for op in skill_spec.get("operations") or []:
        if isinstance(op, dict) and op.get("kind") == "fetch":
            rid = (op.get("params") or {}).get("recording_id")
            if rid:
                return rid
    return None


#: Definition step field → graph node ``data`` key that ``spec_workflow.build_workflow_definition``
#: reads back when it recompiles an approval / governance_gate node at activate.
_GATE_FIELDS = {
    "approver_role": "approverRole", "guard": "guard", "amount_expr": "amountExpr",
    "policy": "policy", "action": "action",
}


def _gate_node_data(step: dict) -> dict[str, Any] | None:
    """Node ``data`` that keeps an approval / governance_gate step a gate through activate."""
    kind = step.get("type")
    if kind not in ("approval", "governance_gate"):
        return None
    data: dict[str, Any] = {"stepType": kind}
    for field, key in _GATE_FIELDS.items():
        if step.get(field) not in (None, ""):
            data[key] = step[field]
    return data


def session_blobs_from_definition(
    definition: dict, *, analysis_hash: str | None
) -> dict[str, Any]:
    """Return the ``store.update`` kwargs that make ``definition`` directly activatable.

    Only spec-backed steps (``config.skill_spec`` with an ``skill_id``) become skills —
    a ``noop``/``approval`` step has no op-chain to run. The graph is rebuilt from each
    step's ``depends_on`` (done inside ``definition_to_proposal_and_graph``)."""
    proposal, graph = definition_to_proposal_and_graph(definition)
    activity_skill_type = {"dataset_store": "dataset_sink", "dataset_read": "dataset_source"}

    skill_specs: list[dict] = []
    proposal_skills: list[dict] = []
    for a in proposal.get("skills") or []:
        spec = a.get("skill_spec")
        if not isinstance(spec, dict) or not spec.get("skill_id"):
            continue
        skill_specs.append(spec)
        config_draft: dict[str, Any] = {}
        rid = _recording_id_of(spec)
        if rid:
            config_draft["recording_id"] = rid
        proposal_skills.append({
            "id": a.get("id"),
            "name": a.get("name") or a.get("id"),
            "skill_type": spec.get("skill_type") or "transform",
            "skill_spec": spec,
            "config_draft": config_draft,
        })

    # Activity-backed personas have no interpreter operation spec. Preserve them as
    # explicit configurable cards/nodes instead of letting the spec-only bridge erase
    # the retention round-trip before activation.
    for step in definition.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "activity":
            continue
        skill_type = activity_skill_type.get(str(step.get("activity") or ""))
        if not skill_type:
            continue
        sid = step.get("id")
        proposal_skills.append({
            "id": sid, "name": step.get("title") or sid, "skill_type": skill_type,
            "activity_backed": True, "activity": step.get("activity"),
            "config_draft": dict(step.get("config") or {}),
        })
    step_order = {
        step.get("id"): index
        for index, step in enumerate(definition.get("steps") or [])
        if isinstance(step, dict)
    }
    proposal_skills.sort(key=lambda skill: step_order.get(skill.get("id"), len(step_order)))

    # FE graph render wants a label + type per node; activate matches nodes→specs by id,
    # so the node only NEEDS an id — type/label are additive for the canvas + relabel.
    spec_by_id = {s.get("skill_id"): s for s in skill_specs}
    name_by_id = {a["id"]: a.get("name") or a["id"] for a in proposal_skills}
    activity_cards = {a.get("id"): a for a in proposal_skills if a.get("activity_backed")}
    nodes = []
    edges: list[dict[str, Any]] = []
    for step in definition.get("steps") or []:
        if not isinstance(step, dict) or not step.get("id"):
            continue
        nid = step["id"]
        spec = spec_by_id.get(nid) or {}
        card = activity_cards.get(nid) or {}
        skill_type = card.get("skill_type") or spec.get("skill_type") or "transform"
        label = card.get("name") or name_by_id.get(nid, step.get("title") or nid)
        data: dict[str, Any] = {"label": label, "title": label, "stepType": skill_type}
        gate = _gate_node_data(step)
        if gate:
            # A HITL/policy gate has no skill spec: without its own kind it would fall back
            # to "transform" and activate would compile it to a NOOP — silently dropping the
            # approval (and its guard) from the published workflow.
            data.update(gate)
            skill_type = gate["stepType"]
        if card:
            data.update({
                "config": dict(step.get("config") or {}),
                "_activity": step.get("activity"),
                "_inputs": dict(step.get("inputs") or {}),
                "activity_backed": True,
            })
            if isinstance(step.get("provenance"), dict):
                data["provenance"] = dict(step["provenance"])
        nodes.append({"id": nid, "type": skill_type, "data": data})
        edges.extend({"source": dep, "target": nid} for dep in (step.get("depends_on") or []))
    current_graph = {"nodes": nodes, "edges": edges, "parallel_groups": []}
    team_proposal = {
        "skills": proposal_skills,
        "new_types_needed": [],
        "orchestration": {"edges": edges, "parallel_groups": []},
        # Convergence flag (teams-wizard-coherence P2a): an intake-built team is
        # deterministically composed from the user's CONFIRMED canonical op-chain
        # (op→skill, role-named via resolve_persona), so it is AUTHORITATIVE. /propose
        # reads this to return the team AS-BUILT and NEVER overwrite it with an LLM
        # propose_team result — regardless of proposal_input_hash drift (the reported
        # overwrite bug). See services.api.routes_teams.propose.
        "source": "intake",
    }
    return {
        "current_graph": current_graph,
        "skill_specs": skill_specs,
        "team_proposal": team_proposal,
        # A freshly built team has NO trial verdict yet — reset it so an old green can never
        # satisfy the publish gate. TD-0030: the store's trial-verdict invariant
        # (``teams_session_store._apply_trial_verdict_invariant``) auto-clears the sibling
        # ``trial_results`` half in the SAME persist, so this reset alone keeps both halves
        # in sync — no need to set ``trial_results`` here.
        "trial_status": {},
        "proposal_input_hash": analysis_hash,
    }


def preserve_trial_status_if_unchanged(
    activate_blobs: dict[str, Any],
    prior_definition: dict | None,
    new_definition: dict | None,
    prior_trial_status: dict | None,
) -> dict[str, Any]:
    """Re-apply a prior dry-run trial verdict onto the freshly-built ``activate_blobs`` when
    the rebuilt definition is BYTE-IDENTICAL to the persisted one — counteracting
    :func:`session_blobs_from_definition`'s unconditional ``trial_status={}`` reset for the
    IDEMPOTENT re-confirm case.

    A CHANGED definition still resets (the prior green belonged to a different chain — no
    stale-green); only an identical re-confirm (the deterministic reconciliation composer
    re-emits the SAME chain, e.g. the wizard's intake-build step after a green dry-run)
    keeps the verdict so the publish gate is not falsely re-armed. Mutates + returns
    ``activate_blobs``. Pure (a dict compare)."""
    if prior_definition == new_definition and prior_trial_status:
        activate_blobs["trial_status"] = prior_trial_status
    return activate_blobs


__all__ = ["session_blobs_from_definition", "preserve_trial_status_if_unchanged"]
