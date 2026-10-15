"""Readiness checks for dataset-writer coverage mode versus recording shape."""
from __future__ import annotations

import json
from typing import Any

from services.runtime.activities.source_coverage import (
    recording_has_date_control,
    recording_param_keys,
    validate_coverage_mode,
)


def _steps(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return []


def _recording_ops(step: dict) -> list[dict]:
    spec = (step.get("config") or {}).get("skill_spec") or {}
    return [
        op for op in (spec.get("operations") or []) if op.get("kind") == "fetch"
        and (op.get("params") or {}).get("source") == "recording"
        and (op.get("params") or {}).get("recording_id")
    ]


def coverage_policy_issues(definition: dict, store: Any, tenant_id: str) -> list[dict]:
    """Return hard issues for each dataset sink, following its single upstream chain."""
    steps = {step.get("id"): step for step in (definition.get("steps") or []) if step.get("id")}
    issues: list[dict] = []
    for sink in steps.values():
        if sink.get("activity") != "dataset_store":
            continue
        config = sink.get("config") or {}
        frontier = list(sink.get("depends_on") or [])
        seen: set[str] = set()
        candidates: list[dict] = []
        while frontier:
            step_id = frontier.pop(0)
            if step_id in seen or step_id not in steps:
                continue
            seen.add(step_id)
            upstream = steps[step_id]
            candidates.extend(_recording_ops(upstream))
            frontier.extend(upstream.get("depends_on") or [])
        if len(candidates) != 1:
            issues.append({
                "code": "SOURCE_COVERAGE_UNDEFINED", "severity": "error",
                "where": f"steps.{sink.get('id')}.config.coverage_mode",
                "message": "Bước lưu dữ liệu cần đúng một nguồn recording để xác định coverage.",
            })
            continue
        params = candidates[0].get("params") or {}
        recording_id = params.get("recording_id")
        with store._conn() as connection:  # noqa: SLF001 - shared tenant-scoped store
            row = store._fetchone(  # noqa: SLF001
                connection,
                "SELECT recorded_steps FROM skill_recordings WHERE id=? AND tenant_id=?",
                (recording_id, tenant_id),
            )
        if not row:
            issues.append({
                "code": "SOURCE_COVERAGE_UNDEFINED", "severity": "error",
                "where": f"steps.{sink.get('id')}.config.coverage_mode",
                "message": "Không tìm thấy recording đang hoạt động để xác định coverage.",
            })
            continue
        raw_steps = _steps(dict(row).get("recorded_steps") if row else None)
        try:
            validate_coverage_mode(
                config, param_keys=recording_param_keys(raw_steps),
                has_date_control=recording_has_date_control(raw_steps),
            )
        except ValueError as exc:
            code = str(exc).split(":", 1)[0]
            issues.append({
                "code": code, "severity": "error",
                "where": f"steps.{sink.get('id')}.config.coverage_mode",
                "message": str(exc).split(":", 1)[-1].strip(),
            })
    return issues


__all__ = ["coverage_policy_issues"]
