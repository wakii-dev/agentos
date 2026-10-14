"""Deterministic semantic coverage for constrained intake extraction."""
from __future__ import annotations

import re
from typing import Any

_DATE_FORMAT = re.compile(r"\bdd\s*[/.-]\s*mm\s*[/.-]\s*yyyy\b", re.IGNORECASE)
_DATE_ACTION = re.compile(
    r"chuẩn\s*h[oó]a|b[oó]c\s*t[aá]ch|định\s*dạng|lấy\s+chuỗi|"
    r"normalize|extract|reformat|format", re.IGNORECASE,
)
_DATE_NOUN = re.compile(r"\bngày\b|\bdate\b|header", re.IGNORECASE)
_EMBEDDED_DATE = re.compile(r"header|b[oó]c\s*t[aá]ch|lấy\s+chuỗi|extract", re.IGNORECASE)


def _date_transform_coverage(intake: dict[str, Any]) -> tuple[bool, bool]:
    has_date, has_extract = False, False
    for transform in intake.get("transforms") or []:
        if not isinstance(transform, dict):
            continue
        params = transform.get("params") if isinstance(transform.get("params"), dict) else {}
        if transform.get("op") == "normalize":
            raw_ops = params.get("ops", params.get("op", []))
            ops = [raw_ops] if isinstance(raw_ops, str) else (raw_ops or [])
            accepted = {"date", "datetime", "ngày", "ngay", "normalize_date",
                        "chuẩn hóa ngày", "chuan hoa ngay"}
            if any(str(op).strip().lower() in accepted for op in ops):
                has_date = True
        if transform.get("op") == "derive":
            expressions = [params.get("expr")]
            expressions.extend(d.get("expr") for d in (params.get("derivations") or [])
                               if isinstance(d, dict))
            if any("regex_extract(" in str(expr) for expr in expressions if expr):
                has_date = has_extract = True
    return has_date, has_extract


def semantic_coverage_errors(requirement: str, intake: dict[str, Any]) -> list[str]:
    """Name explicit requirement intents omitted from the extracted transform chain."""
    text = requirement or ""
    requests_date_format = bool(
        _DATE_FORMAT.search(text) and (_DATE_ACTION.search(text) or _DATE_NOUN.search(text))
    )
    has_date, has_extract = _date_transform_coverage(intake)
    requires_extract = bool(_EMBEDDED_DATE.search(text))
    if requests_date_format and (not has_date or (requires_extract and not has_extract)):
        return [
            "transforms: requirement explicitly requests date extraction/normalization "
            "to DD/MM/YYYY, but no normalize(date) or regex-extract derive step was extracted"
        ]
    return []


__all__ = ["semantic_coverage_errors"]
