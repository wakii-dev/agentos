"""Raw report input resolvers; input shape is independent of output format."""

from __future__ import annotations

from typing import Any

import pandas as pd

from .contracts import CanonicalReport, ReportField


def _resolve_extraction(value: dict[str, Any]) -> CanonicalReport:
    raw_fields = value.get("fields")
    data = value.get("data")
    evidence = value.get("evidence")
    validation = value.get("validation")
    if (not isinstance(raw_fields, list) or not isinstance(data, dict)
            or not isinstance(evidence, dict) or not isinstance(validation, dict)):
        raise ValueError("extraction report requires fields, data, evidence, and validation")
    fields: list[ReportField] = []
    seen: set[str] = set()
    for item in raw_fields:
        if not isinstance(item, dict) or not str(item.get("name", "")).strip():
            raise ValueError("each extraction field requires a name")
        name = str(item["name"])
        if name in seen:
            raise ValueError(f"duplicate extraction field {name!r}")
        seen.add(name)
        label = str(item.get("label", "")).strip()
        if not label:
            raise ValueError(f"extraction field {name!r} requires a display label")
        fields.append(ReportField(name, label, item.get("type")))
    rows = [{field.label: data.get(field.name) for field in fields}]
    # Phase C owns field verdicts in evidence; aggregate validation only describes
    # the overall outcome. Keeping the field-state map isolated also prevents a
    # renderer from serializing offered values/quotes/reasons by accident.
    states = {field.name: evidence.get(field.name) for field in fields}
    return CanonicalReport("extraction", tuple(fields), data, states, pd.DataFrame(rows))


def resolve_report_input(value: Any) -> CanonicalReport:
    if isinstance(value, pd.DataFrame):
        fields = tuple(ReportField(str(name), str(name)) for name in value.columns)
        return CanonicalReport("table", fields, {}, {}, value)
    if not isinstance(value, (dict, list)):
        raise ValueError(f"report input must be a DataFrame or JSON value, got {type(value).__name__}")
    if isinstance(value, dict) and value.get("content_kind") == "structured_data" and "validation" in value:
        return _resolve_extraction(value)
    try:
        frame = pd.json_normalize(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("report JSON input cannot be normalized") from exc
    fields = tuple(ReportField(str(name), str(name)) for name in frame.columns)
    return CanonicalReport("json", fields, value, {}, frame)
