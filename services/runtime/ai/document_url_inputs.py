"""Backward-compatible run-input healing for legacy document URL workflows."""
from __future__ import annotations

import copy

from services.runtime.specs.ids import slug_agent_id


def ensure_document_url_run_inputs(definition: dict) -> dict:
    """Return a healed copy when a document fetch stored neither URL nor run input."""
    healed = definition
    for index, step in enumerate(definition.get("steps") or []):
        spec = (step.get("config") or {}).get("agent_spec") if isinstance(step, dict) else None
        if not isinstance(spec, dict):
            continue
        input_name = f"{slug_agent_id(str(spec.get('agent_id') or step.get('id') or 'document'))}_url"
        for op_index, op in enumerate(spec.get("operations") or []):
            params = op.get("params") if isinstance(op, dict) else None
            if (not isinstance(params, dict) or op.get("kind") != "fetch"
                    or params.get("source") != "url" or str(params.get("url") or "").strip()):
                continue
            if healed is definition:
                healed = copy.deepcopy(definition)
            healed_step = healed["steps"][index]
            healed_spec = healed_step["config"]["agent_spec"]
            declaration = {
                "name": input_name, "type": "string", "source": "user", "required": True,
                "format": "uri", "description": "URL HTTPS công khai của tài liệu",
            }
            healed_spec["operations"][op_index]["params"]["url"] = f"${{{input_name}}}"
            if not any(item.get("name") == input_name for item in healed_spec.get("inputs") or []):
                healed_spec.setdefault("inputs", []).append(declaration)
            healed_step.setdefault("inputs", {})[input_name] = f"${{{input_name}}}"
            if not any(item.get("name") == input_name for item in healed.get("inputs") or []):
                healed.setdefault("inputs", []).append({k: v for k, v in declaration.items() if k != "source"})
    return healed


__all__ = ["ensure_document_url_run_inputs"]
