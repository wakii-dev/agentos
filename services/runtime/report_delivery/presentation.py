"""Locale-aware deterministic presentation for extraction validation states."""

from __future__ import annotations

from typing import Any

from .contracts import CanonicalReport


_COPY = {
    "vi": {
        "heading": "Dữ liệu xác định được từ thông tin bạn cung cấp:",
        "empty": "Chưa tìm thấy giá trị phù hợp",
        "none": "Chưa trích xuất được thông tin đáng tin cậy nào từ thông tin bạn cung cấp.",
        "warning": "Các trường {fields} chưa trích xuất được thông tin đáng tin cậy.",
    },
    "en": {
        "heading": "Data identified from the information you provided:",
        "empty": "No suitable value was found",
        "none": "No reliable information could be extracted from the information you provided.",
        "warning": "The fields {fields} could not be extracted as reliable information.",
    },
}


def _state(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return str(value.get("status", ""))
    return ""


def render_extraction_text(report: CanonicalReport, language: str = "vi") -> str:
    copy = _COPY["en" if language == "en" else "vi"]
    visible: list[str] = []
    unverified: list[str] = []
    for field in report.fields:
        state = _state(report.validation.get(field.name))
        if state == "verified":
            visible.append(f"{field.label}: {_display(report.data.get(field.name))}")
        elif state == "empty":
            visible.append(f"{field.label}: {copy['empty']}")
        elif state == "unverified":
            unverified.append(field.label)
        else:
            raise ValueError(f"field {field.name!r} has unsupported validation status {state!r}")
    if not visible:
        return copy["none"]
    parts = [copy["heading"], *visible]
    if unverified:
        parts.extend(("", copy["warning"].format(fields=", ".join(unverified))))
    return "\n".join(parts)


def _display(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def render_markdown(report: CanonicalReport, language: str) -> str:
    if report.kind == "extraction":
        lines = render_extraction_text(report, language).splitlines()
        return "\n".join(f"# {line}" if index == 0 else line for index, line in enumerate(lines))
    headers = [str(value).replace("|", "\\|") for value in report.frame.columns]
    lines = [f"| {' | '.join(headers)} |", f"| {' | '.join('---' for _ in headers)} |"]
    for row in report.frame.itertuples(index=False, name=None):
        values = [str(value).replace("|", "\\|") if value is not None else "" for value in row]
        lines.append(f"| {' | '.join(values)} |")
    return "\n".join(lines)
