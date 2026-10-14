"""Project structured per-op failures into deterministic, actionable blockers."""
from __future__ import annotations

from typing import Any

from services.runtime.datetime_util import parse_series


_DATE_FORMATS = (
    "dd/MM/yyyy HH:mm:ss", "MM/dd/yyyy HH:mm:ss", "yyyy-MM-dd HH:mm:ss",
    "dd/MM/yyyy HH:mm", "MM/dd/yyyy HH:mm", "yyyy-MM-dd HH:mm",
    "dd/MM/yyyy", "MM/dd/yyyy", "yyyy-MM-dd",
)


def _output_columns(agent_id: str, intake: dict[str, Any]) -> list[str]:
    transforms = intake.get("transforms") or []
    for index, transform in enumerate(transforms):
        if not isinstance(transform, dict) or agent_id != f"transform_{index}_{transform.get('op')}":
            continue
        params = transform.get("params") or {}
        nested = params.get("derivations") or params.get("rules") or [params]
        return [str(item.get("as") or item.get("field")) for item in nested
                if isinstance(item, dict) and (item.get("as") or item.get("field"))]
    return []


def raw_blockers(per_op: Any, intake: dict[str, Any]) -> list[dict[str, Any]]:
    """Group downstream unresolved refs into their preceding root failure."""
    roots: list[dict[str, Any]] = []
    owner_by_output: dict[str, dict[str, Any]] = {}
    for row in per_op if isinstance(per_op, list) else []:
        if not isinstance(row, dict) or row.get("status") != "error":
            continue
        meta = row.get("error_meta") if isinstance(row.get("error_meta"), dict) else {}
        columns = _output_columns(str(row.get("agent_id") or ""), intake)
        code = meta.get("error_code")
        parent = owner_by_output.get(str(meta.get("input_ref") or ""))
        if code == "UNRESOLVED_INPUT" and parent is not None:
            for col in columns:
                if col not in parent["affected_columns"]:
                    parent["affected_columns"].append(col)
            owner_by_output[f"{row.get('agent_id')}_out"] = parent
            continue
        reason = "date_format_needed" if code == "DATE_FORMAT_NEEDED" else "op_error"
        source = str(meta.get("column") or "") if reason == "date_format_needed" else ""
        affected = [source] if source else []
        affected.extend(col for col in columns if col not in affected)
        roots.append({"reason_code": reason, "affected_columns": affected,
                      "message": str(row.get("error") or "Không chạy được bước xử lý."),
                      "evidence": {"agent_id": row.get("agent_id"), "op_id": row.get("op_id"),
                                   **({"column": source} if source else {})}})
        owner_by_output[f"{row.get('agent_id')}_out"] = roots[-1]
    return roots


def _date_options(column: str, frames: dict[str, Any]) -> list[dict[str, Any]]:
    for frame in frames.values():
        if column not in frame.columns:
            continue
        samples = frame[column].dropna()
        if samples.empty:
            return []
        sample = str(samples.iloc[0])
        options = []
        for fmt in _DATE_FORMATS:
            parsed = parse_series(samples, fmt)
            if not parsed.all_failed and parsed.series.notna().all():
                options.append({"label": f"{sample} → {fmt}", "params": {"format": fmt}})
        return options
    return []


def project_blockers(raw: list[dict[str, Any]], frames: dict[str, Any]) -> list[dict[str, Any]]:
    counters: dict[str, int] = {}
    projected = []
    for item in raw:
        reason = item["reason_code"]
        index = counters.get(reason, 0)
        counters[reason] = index + 1
        column = str(item["evidence"].get("column") or "")
        fix: dict[str, Any] = {"op": "", "params": {}, "requires_user_input": False}
        if reason == "date_format_needed":
            fix = {"op": "set_date_format", "params": {"column": column, "format": ""},
                   "requires_user_input": True,
                   "input_hint": "Chọn định dạng ngày của cột",
                   "options": _date_options(column, frames)}
        projected.append({"cluster_id": f"{reason}:{index:03d}", "kind": "blocker",
                          "reason_code": reason, "affected_columns": item["affected_columns"],
                          "message": item["message"], "evidence": item["evidence"],
                          "rows": [], "suggested_fix": fix})
    return projected
