"""RC-6 — bind a TAUGHT recording into the Mode-B trial's proposal so it REPLAYS.

The Mode-B ("real") trial (``trial_runner.run_real_trial`` →
``trial_recording._replay_recording_fetch``) walks the team_proposal's EMBEDDED
``agent_spec`` operations. A recording taught AFTER propose is written to the
authoritative ``agents.config_json`` (and the session→agent login is bound at
capture), but it is NEVER re-written into the frozen proposal snapshot — whose op
still carries the ``rec_pending_*`` sentinel and whose ``config_draft.recording_id``
is ``None``. So the replay finds NO real recording (``_is_real_recording_id`` is
False for the sentinel) and the fetch fails-closed to ``FetchNotAvailable`` →
the trial reports "Mô phỏng" (simulated), never replaying the taught fetch.

BUILD / ACTIVATE / the published-workflow READ path already resolve this with ONE
mechanism. This module REUSES that exact mechanism for the trial — it adds NO
parallel resolver:

  1. ``routes_teams._hydrate_recording_bindings`` — stamp each proposal agent's
     ``config_draft.recording_id`` from the authoritative ``agents.config_json``
     (the read-time reconciliation the draft-resume + published-read paths do);
  2. ``spec_inputs.recording_bindings_from_proposal`` — build ``{agent → real
     recording id}`` (the SAME map ``build_workflow_definition`` consumes);
  3. ``spec_workflow._resolve_recording_id_for_spec`` — rewrite each embedded
     spec's pending recording-fetch op to the real id (the EXACT per-spec resolver
     ``build_workflow_definition`` calls per node).

Mutates the proposal IN PLACE at read-time (NOT persisted — same contract as
``_hydrate_recording_bindings``). Pure-ish + fail-open: a malformed proposal, or a
genuinely-untaught agent (no real binding), leaves the op on its sentinel so the
trial HONESTLY simulates that agent (fail-loud — never silent-green).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentops.api.teams_trial_binding")


def _recording_sources_by_agent(agents: list[Any]) -> tuple[set[str], dict[str, str]]:
    """Return recording-backed agents and their real recording ids, when taught."""
    from services.runtime.ai.spec_inputs import _is_real_recording_id, _is_recording_fetch_op

    recording_agents: set[str] = set()
    resolved: dict[str, str] = {}
    for agent in agents:
        if not isinstance(agent, dict) or not agent.get("id"):
            continue
        spec = agent.get("agent_spec")
        if not isinstance(spec, dict):
            continue
        for operation in spec.get("operations") or []:
            if not _is_recording_fetch_op(operation):
                continue
            agent_id = str(agent["id"])
            recording_agents.add(agent_id)
            params = operation.get("params") if isinstance(operation, dict) else None
            recording_id = params.get("recording_id") if isinstance(params, dict) else None
            if _is_real_recording_id(recording_id):
                resolved[agent_id] = str(recording_id)
            break
    return recording_agents, resolved


def bind_recording_sources_into_graph(
    team_proposal: dict | None,
    current_graph: dict | None,
    *,
    store: Any,
    tenant_id: str,
    require_complete: bool = False,
) -> None:
    """Bind a recording fetch's canonical portal to its downstream dataset sink.

    The browser session is the authority for ``source_system``.  User-facing source
    names and descriptions are deliberately ignored: they are labels, not stable portal
    identities.  Only an unambiguous recording fetch -> dataset-store binding is
    enriched.  Publish callers set ``require_complete`` so an unresolved source blocks
    publication instead of leaking a display label into the runtime definition.
    """
    if not isinstance(team_proposal, dict) or not isinstance(current_graph, dict):
        return
    agents = team_proposal.get("agents")
    nodes = current_graph.get("nodes")
    edges = current_graph.get("edges")
    if not isinstance(agents, list) or not isinstance(nodes, list) or not isinstance(edges, list):
        return

    recording_agents, recording_ids = _recording_sources_by_agent(agents)
    if not recording_agents:
        return
    source_by_agent: dict[str, str] = {}
    with store._conn() as connection:
        for agent_id, recording_id in recording_ids.items():
            row = store._fetchone(
                connection,
                "SELECT s.source_system FROM agent_recordings ar "
                "JOIN sessions s ON s.key = ar.session_ref "
                "WHERE ar.id = ? AND ar.tenant_id = ? AND s.tenant_id = ? "
                "AND COALESCE(s.revoked, FALSE) = FALSE LIMIT 1",
                (recording_id, tenant_id, tenant_id),
            )
            source_system = str((row or {}).get("source_system") or "").strip()
            if source_system:
                source_by_agent[agent_id] = source_system

    cards = {str(agent.get("id")): agent for agent in agents if isinstance(agent, dict)}
    incoming: dict[str, list[str]] = {}
    for edge in edges:
        if isinstance(edge, dict) and edge.get("source") and edge.get("target"):
            incoming.setdefault(str(edge["target"]), []).append(str(edge["source"]))
    from services.runtime.ai.activity_graph import bind_activity_node
    for node in nodes:
        if not isinstance(node, dict) or not node.get("id"):
            continue
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        normalized = bind_activity_node(node)
        normalized_data = normalized.get("data") if isinstance(normalized.get("data"), dict) else {}
        if normalized_data.get("_activity") != "dataset_store":
            continue
        # Ambiguity is about upstream fetches, not distinct portal values.  Two
        # fetches may legitimately use the same portal, and an unresolved second
        # fetch must not be hidden by the one source we happened to resolve.
        upstream_ids = set(incoming.get(str(node["id"]), []))
        recording_upstreams = upstream_ids.intersection(recording_agents)
        if len(recording_upstreams) > 1:
            if require_complete:
                raise ValueError(
                    "dataset source binding is ambiguous: a dataset sink has multiple "
                    "recording-backed upstream agents"
                )
            continue
        if not recording_upstreams:
            continue
        recording_agent_id = next(iter(recording_upstreams))
        source_system = source_by_agent.get(recording_agent_id)
        if not source_system:
            if require_complete:
                raise ValueError(
                    "dataset source binding is unresolved: the taught recording has no "
                    "active session with a canonical source_system"
                )
            continue
        config = dict(data.get("config") or {})
        config["portal"] = source_system
        data["config"] = config
        node["data"] = data
        card = cards.get(str(node["id"]))
        if card is not None:
            draft = dict(card.get("config_draft") or {})
            draft["portal"] = source_system
            card["config_draft"] = draft


def bind_recording_context(
    team_proposal: dict | None,
    current_graph: dict | None,
    *,
    store: Any,
    tenant_id: str,
    team_session_id: str | None = None,
    require_source_binding: bool = False,
) -> None:
    """Resolve taught recordings and canonical portal bindings for a workflow graph."""
    bind_recordings_into_proposal(team_proposal, team_session_id=team_session_id,
                                  tenant_id=tenant_id)
    bind_recording_sources_into_graph(
        team_proposal, current_graph, store=store, tenant_id=tenant_id,
        require_complete=require_source_binding,
    )


def bind_recordings_into_proposal(team_proposal: dict | None, *, team_session_id: str | None = None,
                                  tenant_id: str | None = None,
                                  reconcile_provisional: bool = True) -> None:
    """Resolve every proposal agent's embedded ``agent_spec`` recording-fetch op from
    the ``rec_pending_*`` sentinel to the agent's REAL taught recording, so the Mode-B
    trial replays it instead of falling back to simulation.

    Reuses the build/activate/read binding mechanism (see module docstring). Mutates
    ``team_proposal`` in place; safe to call on any proposal (no recording → no-op)."""
    if not isinstance(team_proposal, dict):
        return
    agents = team_proposal.get("agents")
    if not isinstance(agents, list) or not agents:
        return

    if team_session_id and reconcile_provisional:
        # Fail loud at this boundary: the write-side reconcile is tenant-scoped and
        # cannot run without a tenant. Surface the missing-contract here (with context)
        # instead of deep inside the provisional module. Callers that only hydrate
        # (read paths) must pass reconcile_provisional=False.
        if not tenant_id:
            raise ValueError(
                "bind_recordings_into_proposal: tenant_id is required when "
                "reconcile_provisional is enabled (team_session_id="
                f"{team_session_id!r})"
            )
        from ._provisional_recording_binding import reconcile_provisional_recordings
        from .app import get_store as _get_recording_store
        reconcile_provisional_recordings(
            _get_recording_store(), team_proposal,
            team_session_id=team_session_id, tenant_id=tenant_id,
        )

    # 1) Hydrate config_draft.recording_id from the authoritative source.
    #    D4: pass team_session_id so draft-scoped bindings are preferred over global.
    #    Lazy import avoids a routes_teams <-> helper import cycle (same deferred-import
    #    pattern routes_workflows._recording_bindings_for_session uses).
    from .routes_teams import _hydrate_recording_bindings
    _hydrate_recording_bindings(team_proposal, team_session_id=team_session_id,
                                tenant_id=tenant_id)

    # 2) Build {agent (id/slug/config_draft.agent_id) -> real recording id}. ONLY real
    #    (non-pending) ids survive, so a still-untaught agent yields no binding.
    from services.runtime.ai.spec_inputs import recording_bindings_from_proposal
    bindings = recording_bindings_from_proposal(agents)
    if not bindings:
        return  # nothing taught → leave the sentinel → the trial honestly simulates

    # 3) Rewrite each embedded spec's pending recording op to the real id — the EXACT
    #    per-spec resolver build_workflow_definition calls. Pure (returns a NEW spec
    #    when it rewrites, the SAME object otherwise); we assign it back onto the card.
    from services.runtime.ai.spec_workflow import _resolve_recording_id_for_spec
    resolved = 0
    for agent in agents:
        if not isinstance(agent, dict):
            continue
        spec = agent.get("agent_spec")
        if not isinstance(spec, dict):
            continue
        new_spec = _resolve_recording_id_for_spec(spec, agent.get("id"), bindings)
        if new_spec is not spec:
            agent["agent_spec"] = new_spec
            resolved += 1
    if resolved:
        logger.info(
            "RC-6: resolved %d pending recording op(s) into the trial proposal for replay",
            resolved,
        )


__all__ = [
    "bind_recordings_into_proposal",
    "bind_recording_sources_into_graph",
    "bind_recording_context",
]
