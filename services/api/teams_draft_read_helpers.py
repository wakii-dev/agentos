"""Supplementary read projections for the Teams draft detail endpoint."""
from __future__ import annotations

import logging

logger = logging.getLogger("agentos.api.routes_teams")


def compute_skill_input_columns(sess: dict) -> dict:
    """Return picker provenance without allowing enrichment errors to break resume.

    AD-5: a source skill is rooted in the header of the file IT reads
    (``sample_source_binding.columns_by_skill``), not in the union of every uploaded
    header — a skill reading file A must never be told a column of file B is available.
    The union stays as the fallback for sources whose file could not be identified.
    """
    try:
        from services.runtime.ai.intake_column_provenance import skill_input_columns
        from services.runtime.ai.sample_source_binding import (
            columns_by_skill, read_uploaded_samples,
        )
        from services.api._intake_column_gate import known_sample_columns
        from services.api._intake_routes_helpers import _INTAKE_SPEC_KEY

        skill_specs = sess.get("skill_specs") or []
        graph = sess.get("current_graph")
        intake_spec = sess.get(_INTAKE_SPEC_KEY)
        sample_cols = known_sample_columns(intake_spec if isinstance(intake_spec, dict) else None)
        return skill_input_columns(
            skill_specs, graph, known_sample_columns=sample_cols or None,
            columns_by_source_skill=columns_by_skill(
                skill_specs, read_uploaded_samples(sess)) or None,
        )
    except Exception:  # noqa: BLE001 - supplementary data must never break resume
        logger.warning(
            "skill_input_columns computation failed for session %s",
            sess.get("session_id", "?"),
            exc_info=True,
        )
        return {}
