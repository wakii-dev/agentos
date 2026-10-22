"""A ``team_proposal`` skill CARD from a built skill spec — split from ``team_compose`` (at its
500-LOC budget; no behaviour change). Pure; nothing here names a business process."""
from __future__ import annotations

from typing import Any

from ._device_source import device_card_config
from ._mcp_compose import mcp_card_config
from ._source_adapter import recording_id_of


def card_from_spec(spec: dict[str, Any], *, sources: list[str] | None = None,
                   extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """A team_proposal skill CARD from a built skill_spec (id/name/skill_type/mission +
    embedded spec + config_draft carrying a recording_id when the spec has one, plus the
    branch's proposals — map list, typed parameters — when it has any)."""
    config_draft: dict[str, Any] = {**device_card_config(spec), **mcp_card_config(spec),
                                    **(extra or {})}
    rid = recording_id_of(spec)
    if rid:
        config_draft["recording_id"] = rid
    if spec.get("skill_type") == "report":
        report_op = next((op for op in (spec.get("operations") or [])
                          if isinstance(op, dict) and op.get("kind") == "report"), {})
        config_draft["language"] = (report_op.get("params") or {}).get("language", "vi")
    card = {
        "id": spec["skill_id"],
        "name": spec.get("name") or spec["skill_id"],
        "skill_type": spec.get("skill_type") or "transform",
        "mission": spec.get("mission") or "",
        "config_draft": config_draft,
        "is_new_type": False,
        "skill_spec": spec,
    }
    if sources:
        card["sources"] = list(sources)
    return card


__all__ = ["card_from_spec"]
