"""Rule ROWS → detect checks: a rule catalogue kept as a flat reference table (factory S2-H4).

A business owner's rule list ("danh mục thông tin cơ bản + rule") is masterdata that
changes without a code change, so a definition may take it as a TABLE input (a pack
table bound by ``${table.<name>}``, Portal-editable) instead of a const ``checks``
parameter. One row is one condition::

    {"check_id": "so_tien_am", "column": "amount", "op": "<", "value": "0",
     "ci": null, "reason": "Số tiền điều chỉnh âm", "severity": "error"}

Rows sharing a ``check_id`` are ONE check whose conditions all must hold (``match:
all``, in row order — "item ≠ A AND item ≠ B" is two rows); an "any" rule is two
check ids. The folded checks are the structured ``conditions[]`` form, so emptiness is
the ONE empty-cell rule of ``_conditions`` and every condition is vetted by
``condition_problem`` (the same check lint runs on a const ``checks``).

Fail loud (``RuleRowsError``), naming the row index, never a cell value: a missing
``check_id`` / ``column`` / ``op``, an unknown key, a condition the engines cannot
evaluate, a ``reason`` / ``severity`` that differs between rows of one check, an
unknown severity, an empty table. Pure: no pandas needed by callers beyond records.
"""
from __future__ import annotations

import math
from typing import Any

from ._conditions import condition_problem

#: Columns a rule row may carry (anything else is a typo, refused).
ROW_KEYS = frozenset({"check_id", "column", "op", "value", "ci", "reason", "severity"})
SEVERITIES = ("info", "warn", "error")
#: A row with no severity blocks the line (the partition default for a rule table).
DEFAULT_SEVERITY = "error"


class RuleRowsError(ValueError):
    """A rule table that cannot become checks."""


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value)) or (
        isinstance(value, str) and not value.strip())


def _clean(value: Any) -> Any:
    return None if _blank(value) else value


def fold_rule_rows(rows: list[dict]) -> list[dict]:
    """The structured checks ``[{id, conditions[], match: all, reason, severity}]`` of
    ``rows`` (first-appearance order of ``check_id``)."""
    if not isinstance(rows, list) or not rows:
        raise RuleRowsError("bảng luật rỗng — không có luật nào để áp")
    checks: dict[str, dict] = {}
    for i, row in enumerate(rows):
        where = f"dòng luật {i + 1}"
        if not isinstance(row, dict):
            raise RuleRowsError(f"{where}: phải là một đối tượng")
        extra = sorted(set(row) - ROW_KEYS)
        if extra:
            raise RuleRowsError(f"{where}: cột {extra} không thuộc bảng luật ({sorted(ROW_KEYS)})")
        cid = _clean(row.get("check_id"))
        if cid is None:
            raise RuleRowsError(f"{where}: thiếu check_id")
        cond = {"column": _clean(row.get("column")), "op": _clean(row.get("op")),
                "value": _clean(row.get("value"))}
        if _clean(row.get("ci")) is not None:
            cond["ci"] = row["ci"]
        problem = condition_problem(cond)
        if problem:
            raise RuleRowsError(f"{where} ({cid}): {problem}")
        severity = str(_clean(row.get("severity")) or DEFAULT_SEVERITY)
        if severity not in SEVERITIES:
            raise RuleRowsError(f"{where} ({cid}): severity phải là một trong {list(SEVERITIES)}")
        reason = str(_clean(row.get("reason")) or "")
        check = checks.setdefault(str(cid), {"id": str(cid), "conditions": [], "match": "all",
                                             "reason": reason, "severity": severity})
        if (reason and check["reason"] and reason != check["reason"]) or \
                severity != check["severity"]:
            raise RuleRowsError(f"{where} ({cid}): reason/severity khác các dòng trước của "
                                "cùng check_id")
        check["reason"] = check["reason"] or reason
        check["conditions"].append({k: v for k, v in cond.items() if v is not None})
    return list(checks.values())


def table_records(value: Any) -> list[dict] | None:
    """Records of a table input value (a DataFrame or a list of dicts); ``None`` = absent."""
    if value is None:
        return None
    if isinstance(value, list):
        return value
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict) and hasattr(value, "columns"):
        return to_dict(orient="records")
    raise RuleRowsError(f"bảng luật phải là một bảng, không phải {type(value).__name__}")


__all__ = ["DEFAULT_SEVERITY", "ROW_KEYS", "RuleRowsError", "SEVERITIES", "fold_rule_rows",
           "table_records"]
