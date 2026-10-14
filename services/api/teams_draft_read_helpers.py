"""Supplementary read projections for the Teams draft detail endpoint."""
from __future__ import annotations

import logging

logger = logging.getLogger("agentops.api.routes_teams")


def compute_agent_input_columns(sess: dict) -> dict:
    """Return picker provenance without allowing enrichment errors to break resume."""
    try:
        from services.runtime.ai.intake_column_provenance import agent_input_columns
        from services.api._intake_column_gate import known_sample_columns
        from services.api._intake_routes_helpers import _INTAKE_SPEC_KEY

        agent_specs = sess.get("agent_specs") or []
        graph = sess.get("current_graph")
        intake_spec = sess.get(_INTAKE_SPEC_KEY)
        sample_cols = known_sample_columns(intake_spec if isinstance(intake_spec, dict) else None)
        return agent_input_columns(agent_specs, graph, known_sample_columns=sample_cols or None)
    except Exception:  # noqa: BLE001 - supplementary data must never break resume
        logger.warning(
            "agent_input_columns computation failed for session %s",
            sess.get("session_id", "?"),
            exc_info=True,
        )
        return {}
