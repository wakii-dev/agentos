"""Config editing for activity-backed teammates (no synthetic skill spec)."""
from __future__ import annotations

from copy import deepcopy

import jsonschema
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import Principal, current_principal
from ._teams_helpers import _emit_sse, _get_store, _get_tenant_id, _require_session

router = APIRouter(prefix="/teach", tags=["teach"])


class ActivityConfigBody(BaseModel):
    config: dict


def _validate_activity_config(skill_type: str, config: dict) -> None:
    from services.runtime.skill_types import get_config_schema

    try:
        jsonschema.validate(config, get_config_schema(skill_type))
    except (KeyError, jsonschema.ValidationError) as exc:
        raise HTTPException(422, {"error": "INVALID_ACTIVITY_CONFIG", "detail": str(exc)}) from exc
    if skill_type == "dataset_sink":
        date_sources = sum(bool(config.get(key)) for key in (
            "business_date_field", "business_date_param",
        ))
        if date_sources != 1:
            raise HTTPException(422, {
                "error": "INVALID_ACTIVITY_CONFIG",
                "detail": "Chọn đúng một nguồn ngày nghiệp vụ.",
            })
        if config.get("business_date_field") and not config.get("date_format"):
            raise HTTPException(422, {
                "error": "INVALID_ACTIVITY_CONFIG",
                "detail": "Chọn kiểu dữ liệu ngày khi dùng cột ngày.",
            })


@router.patch("/{session_id}/activities/{skill_id}/config")
async def edit_activity_config(
    session_id: str, skill_id: str, body: ActivityConfigBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """Validate and atomically project activity config to every draft representation."""
    tenant_id = _get_tenant_id(p)
    store = _get_store()
    _require_session(session_id, tenant_id, store, actor=p.username)
    with store.locked_session(session_id, tenant_id) as locked:
        fresh = locked.data
        graph = deepcopy(fresh.get("current_graph") or {})
        proposal = deepcopy(fresh.get("team_proposal") or {})
        intake_spec = deepcopy(fresh.get("intake_spec") or {})
        node = next((item for item in graph.get("nodes", [])
                     if isinstance(item, dict) and item.get("id") == skill_id), None)
        data = (node or {}).get("data") or {}
        if not data.get("activity_backed") and not data.get("_activity"):
            raise HTTPException(404, {"error": "ACTIVITY_WORKER_NOT_FOUND"})
        skill_type = str((node or {}).get("type") or data.get("stepType") or "")
        config = deepcopy(body.config)
        existing_config = data.get("config") if isinstance(data.get("config"), dict) else {}
        if skill_type == "dataset_sink":
            # Server-derived sample evidence is immutable through the user-edit door.
            config.pop("schema_columns", None)
            if existing_config.get("schema_columns"):
                config["schema_columns"] = deepcopy(existing_config["schema_columns"])
        _validate_activity_config(skill_type, config)
        data["config"] = deepcopy(config)
        data["activity_backed"] = True
        data.pop("needs_spec", None)
        node["data"] = data
        for skill in proposal.get("skills", []) or []:
            if isinstance(skill, dict) and skill.get("id") == skill_id:
                skill["config_draft"] = deepcopy(config)
                skill["activity_backed"] = True
                skill["activity"] = data.get("_activity")
                skill.pop("needs_spec", None)
        definition = intake_spec.get("definition") or {}
        for step in definition.get("steps", []) or []:
            if isinstance(step, dict) and step.get("id") == skill_id:
                step["config"] = deepcopy(config)
        intake = intake_spec.get("intake") or {}
        retentions = intake.get("retentions") or []
        try:
            retention_index = int(skill_id.rsplit("_", 1)[1])
            retention = retentions[retention_index]
        except (IndexError, TypeError, ValueError):
            retention = None
        if isinstance(retention, dict):
            if skill_type == "dataset_sink":
                for key in (
                    "natural_key", "business_date_field", "business_date_param",
                    "date_format", "timezone", "dedupe_in_batch", "pii_policy",
                    "coverage_mode",
                ):
                    if key in config:
                        retention[key] = deepcopy(config[key])
                    else:
                        retention.pop(key, None)
            elif skill_type == "dataset_source":
                retention["period"] = config.get("period")
        locked.merge({
            "current_graph": graph, "team_proposal": proposal,
            "intake_spec": intake_spec, "trial_status": {}, "trial_results": [],
        })
    _emit_sse(session_id, "draft_updated", {"fields": [
        "current_graph", "team_proposal", "intake_spec", "trial_status",
    ]})
    return {"ok": True, "data": {"skill_id": skill_id, "config": config}}


__all__ = ["router"]
