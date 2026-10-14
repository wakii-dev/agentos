"""Resolve capture-bound browser sessions for the real team trial."""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentops.api.routes_teams")


def _build_session_agent_map(
    store: Any, team: dict, agent_specs: list[dict], tenant_id: str,
) -> dict[str, str]:
    """Return capture-bound session keys for recording-fetch agents.

    Missing or unavailable bindings remain absent so the trial runner cannot
    mistake an unbound replay for a real fetch.
    """
    specs = list(agent_specs or [])
    if not specs:
        for agent in team.get("agents") or []:
            spec = agent.get("agent_spec")
            if isinstance(spec, dict):
                specs.append(spec)
    if not specs:
        return {}
    definition = {"steps": [
        {"id": spec.get("agent_id"), "config": {"agent_spec": spec}}
        for spec in specs
    ]}
    try:
        from services.runtime.session_preflight import browser_recording_bindings

        return browser_recording_bindings(store, definition, tenant_id)
    except Exception:  # noqa: BLE001 - no binding means simulated, never real green
        logger.info("Mode B session-bind lookup failed for tenant %s", tenant_id)
        return {}
