"""Fetch-owned input contracts used by readiness and trial execution."""
from __future__ import annotations

from typing import Any


def _skill_specs(definition: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(definition, dict):
        return []
    specs: list[dict[str, Any]] = []
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("skill_spec")
        if isinstance(spec, dict):
            specs.append(spec)
    return specs


def has_tabular_upload_source(definition: dict[str, Any] | None) -> bool:
    """Whether Fetch declares an upload whose runtime content is tabular.

    Fetch is the source of truth. Report projections and output formats never
    participate in this decision. A document upload is intentionally excluded
    from the CSV/Excel header preflight.
    """
    for spec in _skill_specs(definition):
        inputs = {
            str(item.get("name")): item
            for item in spec.get("inputs") or []
            if isinstance(item, dict) and item.get("name")
        }
        for op in spec.get("operations") or []:
            if not isinstance(op, dict) or op.get("kind") != "fetch":
                continue
            params = op.get("params") or {}
            if params.get("source") != "upload":
                continue
            if str(params.get("content_kind") or "").lower() == "document":
                continue
            name = str(params.get("name") or "")
            declaration = inputs.get(name) or {}
            if str(declaration.get("type") or "").lower() == "document":
                continue
            return True
        # Defensive contract fallback for legacy upload specs whose fetch op was
        # lowered away but whose input declaration remains authoritative.
        for item in inputs.values():
            if item.get("source") != "upload":
                continue
            if str(item.get("type") or "").lower() != "document":
                return True
    return False


__all__ = ["has_tabular_upload_source"]
