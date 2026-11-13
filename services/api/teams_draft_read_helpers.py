"""Supplementary read projections for the Teams draft detail endpoint."""
from __future__ import annotations

import logging

logger = logging.getLogger("agentos.api.routes_teams")


def uploaded_samples_projection(sess: dict) -> list[dict]:
    """The session's uploaded sample files as the "File mẫu" panel shows them.

    O-5 (spec ``docs/specs/v3-stage3-unblock.html``): the draft projection carried no
    sample inventory, so reopening a teach session (F5, "Tiếp tục thiết lập") painted an
    EMPTY "File mẫu" frame while the session already held the files. Two costs: the
    grounding evidence the user is supposed to check (real filename, real header)
    disappears, and the Portal — having no slot to recognise — uploads into a slot that
    already exists server-side, where the writer MERGES the new file into it. One
    "source" then carries file A's name with columns A ∪ B: exactly the silent-wrong
    AD-5 exists to kill (see ``useTeachSession.sampleSlotId``).

    Reuses the ONE binder-grade reader, ``sample_source_binding.read_uploaded_samples``
    — the same function the trial fixtures (``_teams_trial_fixtures``), the real-run
    upload refs (``trial_fetch_inputs``) and :func:`compute_skill_input_columns` already
    read. No new table, nothing recomputed, no second inventory to drift.

    Projects ``{slot, filename, columns}`` only — the display identity. Deliberately NOT
    the storage locator (``_source_sample_manifest.public_source_samples`` strips it for
    the same reason) and NOT the row sample (the preview endpoint already serves rows
    per file; carrying them here would bloat every resume). ``filename``/``columns`` are
    the caller's own uploaded data and go no further than the owner of the session —
    ``get_draft`` has already enforced tenant + ownership via ``_require_session``, and
    nothing here reaches an LLM.

    Best-effort like every projection in this module: enrichment must never break resume.
    """
    try:
        from services.runtime.ai.sample_source_binding import read_uploaded_samples

        return [
            {"slot": sample.slot_id, "filename": sample.filename,
             "columns": list(sample.columns)}
            for sample in read_uploaded_samples(sess)
        ]
    except Exception:  # noqa: BLE001 - supplementary data must never break resume
        logger.warning(
            "uploaded_samples projection failed for session %s",
            sess.get("session_id", "?") if isinstance(sess, dict) else "?",
            exc_info=True,
        )
        return []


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
