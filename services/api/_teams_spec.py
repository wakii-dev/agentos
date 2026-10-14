"""Agent-spec read/edit helpers for routes_teams.py.

Kept out of the router module so routes_teams.py stays under the LOC guardrail.
Pure functions over the session blob + validator — no FastAPI / request state.
"""
from __future__ import annotations

from typing import Any

from services.runtime.specs.ids import slug_agent_id
from services.runtime.specs.validator import validate_agent_spec


def _id_candidates(agent_id: str) -> set[str]:
    """Both forms a spec may be keyed by: the raw proposal id and its canonical
    slug. The dual-id convention (raw on cards/graph, slugged on specs) means a
    lookup by the UI's raw id must also match the slugged spec id."""
    return {agent_id, slug_agent_id(agent_id, "agent")}


def find_agent_spec(sess: dict, agent_id: str) -> dict | None:
    """Resolve the current spec for one agent within a session.

    Source of truth is ``session.agent_specs`` (the flat list the interpreter
    runs), with a fallback to the proposal card's embedded ``agent_spec`` so a
    session that only has proposal-attached specs still resolves.

    Slug-tolerant: a spec's ``agent_id`` MUST match the schema pattern
    ``^[a-z][a-z0-9_]*$``, so the generator slugs the proposal id (an LLM composer
    may emit ``agent-01`` with a hyphen → the spec becomes ``agent_01``). The UI
    looks specs up by the RAW proposal id, so we match either the raw id or its
    slug — otherwise every agent on such a team reports "Spec not found".
    """
    candidates = _id_candidates(agent_id)
    for spec in sess.get("agent_specs") or []:
        if isinstance(spec, dict) and spec.get("agent_id") in candidates:
            return spec
    for agent in (sess.get("team_proposal") or {}).get("agents") or []:
        spec = agent.get("agent_spec")
        if isinstance(spec, dict) and spec.get("agent_id") in candidates:
            return spec
    return None


def _prior_version(prior: dict) -> int:
    """Prior persisted version, fail-closed to 1 on a missing/garbage value."""
    try:
        return int(prior.get("version") or 1)
    except (TypeError, ValueError):
        return 1


def prepare_spec_edit(sess: dict, agent_id: str, raw_spec: dict | None) -> dict[str, Any]:
    """Validate + assemble the replacement spec for one agent.

    Returns a dict describing the outcome:
      - {"status": "not_found"}                       — no existing spec to replace
      - {"status": "invalid", "errors": [...]}        — validation failed (fail-closed)
      - {"status": "ok", "spec": <new>, "version": N,
         "prior_version": M, "agent_specs": [...],
         "team_proposal": {...}}                       — ready to persist

    The caller (router) owns auth, persistence, and audit; this function never
    mutates the store, only computes the new in-memory state.
    """
    new_spec = dict(raw_spec or {})

    prior = find_agent_spec(sess, agent_id)
    if prior is None:
        return {"status": "not_found"}

    # B0: the edit surface writes ${name} into a filter/detect comparison value when the
    # user toggles "hỏi lúc chạy". Declare the matching source:"user" run-input (type
    # inferred) BEFORE validation so it persists + flows through the build rail
    # (_wire_inputs → derive_run_inputs → interpreter substitution). Adds only; honors any
    # manually-declared input. No-op when the spec references no ${param}.
    from services.runtime.ai.spec_inputs import sync_user_param_inputs
    new_spec = sync_user_param_inputs(new_spec)

    # The spec agent_id is the CANONICAL slug (schema ^[a-z][a-z0-9_]*$), not the
    # raw path id — assigning the raw "agent-01" would fail validation and, even if
    # it passed, never match the stored spec on replace. Reuse the prior spec's id
    # (already canonical); never trust a client-supplied agent_id.
    canonical_id = prior.get("agent_id") or slug_agent_id(agent_id, "agent")
    new_spec["agent_id"] = canonical_id

    prior_version = _prior_version(prior)
    new_spec["version"] = prior_version + 1

    result = validate_agent_spec(new_spec)
    if not result.ok:
        errors = [{"code": e.code, "path": e.path, "message": e.message} for e in result.errors]
        return {"status": "invalid", "errors": errors}

    # Replace in the flat agent_specs list (create the list if absent).
    specs = list(sess.get("agent_specs") or [])
    replaced = False
    for i, s in enumerate(specs):
        if isinstance(s, dict) and s.get("agent_id") == canonical_id:
            specs[i] = new_spec
            replaced = True
            break
    if not replaced:
        specs.append(new_spec)

    # Replace the proposal card's embedded spec so the Đề xuất view stays in sync.
    # Cards are keyed by the RAW proposal id (the dual-id convention), so match the
    # raw id here, not the slug.
    team_proposal = dict(sess.get("team_proposal") or {})
    agents = list(team_proposal.get("agents") or [])
    for agent in agents:
        if isinstance(agent, dict) and agent.get("id") in (agent_id, canonical_id):
            agent["agent_spec"] = new_spec
    if agents:
        team_proposal["agents"] = agents

    return {
        "status": "ok",
        "spec": new_spec,
        "version": new_spec["version"],
        "prior_version": prior_version,
        "agent_specs": specs,
        "team_proposal": team_proposal,
    }
