"""First-class period-retention intake primitives (schema, map, graph build)."""
from __future__ import annotations

import re
from typing import Any, Callable


RETENTIONS_SCHEMA: dict[str, Any] = {
    "type": "array",
    "description": (
        "Internal period-dataset intents. Use write_then_read when newly produced rows "
        "must be stored and the complete selected period, including those rows, feeds downstream."
    ),
    "items": {
        "type": "object", "required": ["name", "mode"], "additionalProperties": True,
        "properties": {
            "name": {"type": "string", "minLength": 1},
            "mode": {"type": "string", "enum": ["write", "read", "write_then_read"]},
            "source_ref": {"type": "string"},
            "period": {"type": "string", "enum": [
                "today", "week_prev", "wtd", "mtd", "month_prev", "ytd",
            ]},
            "natural_key": {"type": "array", "items": {"type": "string", "minLength": 1}, "uniqueItems": True},
            "business_date_field": {"type": "string", "minLength": 1},
            "business_date_param": {"type": "string", "minLength": 1},
            "business_date_mode": {"type": "string", "enum": ["field", "batch"]},
            "coverage_mode": {"type": "string", "enum": ["run_input_range", "previous_day"]},
            "date_format": {"type": "string", "minLength": 1},
            "source_br": {"type": "array", "items": {"type": "string", "minLength": 1}},
            "description": {"type": "string"},
        },
    },
}

_URL_PATTERN = re.compile(r"https?://[^\s,;]+", re.IGNORECASE)


def _source_portal_url(source: dict[str, Any]) -> str | None:
    explicit = str(source.get("url") or source.get("login_url") or "").strip()
    if explicit:
        return explicit
    match = _URL_PATTERN.search(str(source.get("description") or ""))
    return match.group(0).rstrip(".)]") if match else None


def map_retentions(
    retentions: list[Any], entry: Callable[..., dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Map activity intents without polluting the deterministic op taxonomy."""
    mapped: list[dict[str, Any]] = []
    issues: list[str] = []
    for index, retention in enumerate(retentions):
        if not isinstance(retention, dict):
            continue
        mode = str(retention.get("mode") or "")
        if mode in ("write", "write_then_read"):
            mapped.append(entry(
                element_ref=f"retentions[{index}].write", primitive_kind="skill_type",
                primitive="dataset_sink", confidence=0.9, unknown=False,
                rationale="Lưu dữ liệu mới vào kho dữ liệu kỳ → kỹ năng dataset_sink.",
            ))
            if not retention.get("natural_key"):
                issues.append(f"Kho dữ liệu kỳ '{retention.get('name') or index}' chưa chọn khóa định danh.")
            if sum(bool(retention.get(key)) for key in (
                "business_date_field", "business_date_param",
            )) != 1:
                issues.append(f"Kho dữ liệu kỳ '{retention.get('name') or index}' cần đúng một nguồn ngày nghiệp vụ.")
            elif retention.get("business_date_field") and not retention.get("date_format"):
                issues.append(f"Kho dữ liệu kỳ '{retention.get('name') or index}' chưa chọn kiểu dữ liệu ngày.")
            if not retention.get("coverage_mode"):
                issues.append(f"Kho dữ liệu kỳ '{retention.get('name') or index}' chưa chọn cách xác định khoảng ngày đã lấy.")
        if mode in ("read", "write_then_read"):
            mapped.append(entry(
                element_ref=f"retentions[{index}].read", primitive_kind="skill_type",
                primitive="dataset_source", confidence=0.9, unknown=False,
                rationale="Đọc toàn bộ dữ liệu trong kỳ đã chọn → kỹ năng dataset_source.",
            ))
            if not retention.get("period"):
                issues.append(f"Kho dữ liệu kỳ '{retention.get('name') or index}' chưa chọn kỳ đọc.")
    return mapped, issues


def map_outputs(
    outputs: list[Any], sources: list[Any], entry: Callable[..., dict[str, Any]],
) -> list[dict[str, Any]]:
    """Expose requested deliverables as report skills in the mapping assessment."""
    source_outputs = {
        str(source.get("name") or "").strip().casefold()
        for source in sources if isinstance(source, dict) and source.get("role") == "output"
    }
    return [entry(
        element_ref=f"output[{index}]", primitive_kind="skill_type", primitive="report",
        confidence=0.9, unknown=False,
        rationale=f"Đầu ra '{output.get('name') or index + 1}' → kỹ năng report.",
    ) for index, output in enumerate(outputs) if isinstance(output, dict)
       and str(output.get("name") or "").strip().casefold() not in source_outputs]


def order_mappings(mapped: list[dict[str, Any]]) -> None:
    """Present mappings in runnable flow order while preserving order within a lane."""
    lane = {"dataset_sink": 1, "dataset_source": 2, "report": 4}
    mapped.sort(key=lambda item: lane.get(str(item.get("primitive")),
                                         0 if item.get("primitive_kind") == "source" else 3))


def retention_source_br(retention: dict[str, Any], analysis: dict[str, Any] | None) -> list[str]:
    """Resolve rule provenance for a retention intent without matching user wording.

    A retention may already carry explicit provenance.  Older analyzer output represents
    the same capability as one structural ``merge`` operation.  Its ``append`` mode can
    describe the write side of a ``write_then_read`` retention, so attribute that rule to
    the first-class sink/source pair as well as the combined append/read modes.
    """
    explicit = [str(value) for value in (retention.get("source_br") or []) if value]
    if explicit or not isinstance(analysis, dict):
        return list(dict.fromkeys(explicit))
    retention_mode = str(retention.get("mode") or "")
    compatible_modes = {
        "write": {"write", "append"},
        "read": {"read"},
        "write_then_read": {"write_then_read", "append_then_fetch", "append"},
    }.get(retention_mode, set())
    attributed: list[str] = []
    for operation in analysis.get("detailed_operations") or []:
        if not isinstance(operation, dict):
            continue
        if str(operation.get("kind") or "") not in {"merge", "dataset_store", "dataset_read"}:
            continue
        params = operation.get("params_sketch") or {}
        if isinstance(params, dict) and str(params.get("mode") or "") in compatible_modes:
            attributed.extend(str(value) for value in (operation.get("source_br") or []) if value)
    return list(dict.fromkeys(attributed))


def append_retention_nodes(
    *, retentions: list[Any], confirmed: set[str], sources: list[Any],
    analysis: dict[str, Any] | None,
    legacy_step_refs: set[str],
    terminal_output: str | None, terminal_node: str | None,
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]],
    input_types: dict[str, str], output_to_node: dict[str, str],
    step_output: dict[str, str], source_name_to_output: dict[str, str], issues: list[str],
    source_columns: dict[str, list[str]] | None = None,
) -> tuple[str | None, str | None]:
    """Append activity nodes and return the terminal consumed by downstream reports."""
    for index, retention in enumerate(retentions):
        if not isinstance(retention, dict):
            continue
        mode = str(retention.get("mode") or "")
        source_br = retention_source_br(retention, analysis)
        provenance = {"source_br": source_br} if source_br else None
        sink_id = f"dataset_sink_{index}"
        sink_added = False
        retained_source_output: str | None = None
        if mode in ("write", "write_then_read") and f"retentions[{index}].write" in confirmed:
            if not retention.get("natural_key") or sum(bool(retention.get(key)) for key in (
                "business_date_field", "business_date_param",
            )) != 1 or not retention.get("coverage_mode"):
                issues.append(
                    "Cấu hình lưu dataset cần khóa định danh, đúng một nguồn ngày nghiệp vụ "
                    "và cách xác định khoảng ngày đã lấy."
                )
                continue
            if retention.get("business_date_field") and not retention.get("date_format"):
                issues.append("Cấu hình lưu dataset cần kiểu dữ liệu ngày khi dùng cột ngày.")
                continue
            store_output, store_node = terminal_output, terminal_node
            source_ref = str(retention.get("source_ref") or "").strip()
            if source_ref:
                resolved_output = (
                    source_name_to_output.get(source_ref)
                    or source_name_to_output.get(source_ref.casefold())
                    or (source_ref if source_ref in output_to_node else None)
                )
                if resolved_output:
                    store_output = resolved_output
                    store_node = output_to_node.get(resolved_output)
                elif not (store_output and store_node and source_ref in legacy_step_refs):
                    issues.append(f"Nguồn lưu retention '{source_ref}' không tồn tại trong luồng.")
                    continue
            if not store_output or not store_node:
                issues.append("Không có dữ liệu đầu vào để lưu vào kho dữ liệu kỳ.")
                continue
            config = {key: retention[key] for key in (
                "natural_key", "business_date_field", "business_date_param", "date_format",
                "timezone", "dedupe_in_batch", "pii_policy", "coverage_mode",
            ) if retention.get(key) is not None}
            if source_columns:
                aliases = {
                    alias for alias, output in source_name_to_output.items()
                    if output == store_output
                }
                candidates = {
                    tuple(columns) for name, columns in source_columns.items()
                    if (name in aliases or name.casefold() in aliases) and columns
                }
                if len(candidates) == 1:
                    config["schema_columns"] = list(next(iter(candidates)))
            portals = [source for source in sources if isinstance(source, dict)
                       and source.get("role") != "output" and source.get("kind") == "portal"]
            matching_portals = [source for source in portals if any(
                source_name_to_output.get(str(alias).strip()) == store_output
                for alias in (source.get("name"), source.get("source_system"), source.get("portal"))
                if alias
            )]
            selected_portal = matching_portals[0] if len(matching_portals) == 1 else (
                portals[0] if len(portals) == 1 else None
            )
            if retention.get("portal"):
                config["portal"] = retention["portal"]
            elif selected_portal:
                config["portal"] = (selected_portal.get("source_system")
                                    or selected_portal.get("portal") or selected_portal.get("name"))
            if selected_portal:
                portal_url = _source_portal_url(selected_portal)
                if portal_url:
                    config["portal_url"] = portal_url
            nodes.append({"id": sink_id, "type": "dataset_sink", "data": {
                "label": "Lưu kho dữ liệu kỳ", "stepType": "dataset_sink", "config": config,
                "_inputs": {"rows": "${" + store_output + "}",
                            "fetch_receipt": "${" + store_node + ".fetch_receipt}"},
                "activity_backed": True,
                **({"provenance": provenance} if provenance else {}),
            }})
            edges.append({"source": store_node, "target": sink_id})
            sink_added = True
            retained_source_output = store_output

        if mode in ("read", "write_then_read") and f"retentions[{index}].read" in confirmed:
            period = str(retention.get("period") or "")
            if not period:
                issues.append("Chưa chọn kỳ dữ liệu cần đọc.")
                continue
            source_id = f"dataset_source_{index}"
            if sink_added:
                dataset_ref, read_from = {"mode": "upstream", "from_step": sink_id}, sink_id
            else:
                dataset_id = str(retention.get("dataset_id") or "").strip()
                if not dataset_id:
                    issues.append("Chưa chọn dataset đã lưu để đọc theo kỳ.")
                    continue
                dataset_ref, read_from = {"mode": "catalog", "dataset_id": dataset_id}, None
            nodes.append({"id": source_id, "type": "dataset_source", "data": {
                "label": "Đọc kho dữ liệu kỳ", "stepType": "dataset_source",
                "config": {"dataset_ref": dataset_ref, "period": period}, "activity_backed": True,
                **({"provenance": provenance} if provenance else {}),
            }})
            if read_from:
                edges.append({"source": read_from, "target": source_id})
            terminal_output, terminal_node = "frame", source_id
            input_types["frame"] = "table"
            output_to_node["frame"] = source_id
            if retained_source_output:
                for alias, output in list(source_name_to_output.items()):
                    if output == retained_source_output:
                        source_name_to_output[alias] = "frame"
    return terminal_output, terminal_node


__all__ = [
    "RETENTIONS_SCHEMA", "append_retention_nodes", "map_outputs", "map_retentions",
    "order_mappings", "retention_source_br",
]
