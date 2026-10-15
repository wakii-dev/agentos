"""Resolve capture-bound browser sessions for the real team trial."""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.api.routes_teams")


def _build_session_worker_map(
    store: Any, team: dict, skill_specs: list[dict], tenant_id: str,
) -> dict[str, str]:
    """Return capture-bound session keys → ROSTER worker id for recording-fetch skills.

    The values come from ``session_worker_binding`` (``browser_recording_bindings``),
    so this is the ``_session_worker_map`` the run/replay path reads — same key the
    production run start injects (``_run_start_service`` / ``runtime/workflow``).

    Missing or unavailable bindings remain absent so the trial runner cannot
    mistake an unbound replay for a real fetch.
    """
    specs = list(skill_specs or [])
    if not specs:
        for skill in team.get("skills") or []:
            spec = skill.get("skill_spec")
            if isinstance(spec, dict):
                specs.append(spec)
    if not specs:
        return {}
    definition = {"steps": [
        {"id": spec.get("skill_id"), "config": {"skill_spec": spec}}
        for spec in specs
    ]}
    try:
        from services.runtime.session_preflight import browser_recording_bindings

        return browser_recording_bindings(store, definition, tenant_id)
    except Exception:  # noqa: BLE001 - no binding means simulated, never real green
        logger.info("Mode B session-bind lookup failed for tenant %s", tenant_id)
        return {}
