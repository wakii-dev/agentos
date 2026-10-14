"""Shared persistence bridge for portal-v2 deterministic team-build responses."""
from __future__ import annotations

from typing import Any

from ._intake_activate_bridge import session_blobs_from_definition
from ._intake_routes_helpers import _INTAKE_SPEC_KEY
from .routes_teams import _analysis_input_hash


def invalidate_stale_full_validation(v2_setup: dict[str, Any]) -> None:
    """Drop a prior full-data validation result IN PLACE — it was computed against the
    OLD calculation. Any definition change (rebuild, apply-fix, clear-built) makes it
    stale, so the UI must force a fresh run instead of showing a result that no longer
    matches the current cách tính. Generic across every column, not per-case."""
    v2_setup.pop("full_validation", None)


def persist_built_team(
    result: dict[str, Any], *, session_id: str, sess: dict[str, Any], store: Any,
    confirmed_columns: list[dict[str, Any]], input_slots: list[str] | None = None,
    expected_slot: str | None = None, output_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist a successful §g.2 definition and return the same mutated engine envelope."""
    data = result.get("data") if isinstance(result, dict) else None
    definition = data.pop("definition", None) if isinstance(data, dict) else None
    if not result.get("ok") or not isinstance(definition, dict):
        return result

    prior_spec = sess.get(_INTAKE_SPEC_KEY)
    prior_spec = prior_spec if isinstance(prior_spec, dict) else {}
    intake_spec = {
        **prior_spec,
        "intake": data["intake"],
        "mapped": data["mapped"],
        "definition": definition,
        "readiness": data["readiness"],
    }
    activate_blobs = session_blobs_from_definition(
        definition, analysis_hash=_analysis_input_hash(sess.get("analysis")),
    )
    built_projection = {
        "intake": data.get("intake") or {}, "mapped": data.get("mapped") or {},
        "columns": data.get("columns") or [], "readiness": data.get("readiness") or {},
        "verify": data.get("verify") or {}, "team": {"persisted": True},
    }
    v2_setup = dict(sess.get("v2_setup") or {})
    v2_setup.update({"step": 3, "columns": confirmed_columns, "built": built_projection})
    # A new definition was just built → a prior full-validation is stale (spec §k).
    invalidate_stale_full_validation(v2_setup)
    if input_slots is not None:
        v2_setup["input_slots"] = list(input_slots)
    if expected_slot is not None:
        v2_setup["expected_slot"] = expected_slot
    output = (data.get("intake") or {}).get("output") or []
    if isinstance(output, list) and output and isinstance(output[0], dict):
        v2_setup["output_config"] = {key: output[0][key] for key in ("format", "filename")
                                     if output[0].get(key) is not None}
    store.update(
        session_id, **{_INTAKE_SPEC_KEY: intake_spec}, **activate_blobs, v2_setup=v2_setup,
    )
    data["team"] = {"persisted": True}
    return result


__all__ = ["invalidate_stale_full_validation", "persist_built_team"]
