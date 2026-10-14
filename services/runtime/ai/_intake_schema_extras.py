"""IntakeSchema fragments for the deliverable's own columns and the human-confirmed checks.

Split out of ``intake_schema_defs`` (size budget); that module embeds them by name.
"""

from __future__ import annotations

from typing import Any

#: ``output[].columns`` item: a plain column name, or an output column BUILT at the report —
#: renamed from a real column / a constant / a running number (``_report_projection``).
OUTPUT_COLUMN_ITEM_SCHEMA: dict[str, Any] = {"anyOf": [
    {"type": "string", "minLength": 1},
    {
        "type": "object",
        "required": ["name"],
        "additionalProperties": False,
        "properties": {
            "name": {"type": "string", "minLength": 1},
            "from": {"type": "string", "minLength": 1},
            "value": {"type": ["string", "number", "boolean"]},
            "row_number": {"type": "integer"},
        },
    },
]}

OUTPUT_COLUMNS_DESCRIPTION = (
    "Exact final columns, in the requested output order. When the "
    "user names an output schema (for example three columns: Mã nhân "
    "viên, Mã ca, Ngày), include it here so the report projects away "
    "intermediate working columns. A plain string keeps a column as "
    "is. When the output name differs from the data or is purely "
    "presentational, use an object: {name, from:'<real column>'} to "
    "rename (Mã nhân viên ← Inside Thuốc), {name, value:'<text>'} for "
    "a constant (a default note), {name, row_number:1} for a running "
    "number (STT) — never a derive for these."
)

#: Top-level ``checks``: rules whose violating rows a PERSON confirms (``_intake_build_checks``).
CHECKS_SCHEMA: dict[str, Any] = {
    "type": "array",
    "description": (
        "OPTIONAL. Rules whose violating rows a PERSON must confirm (the doc's "
        "validations / exceptions: an unknown key, an unreadable value, a value "
        "above a limit, an inactive record). NEVER express these as a filter that "
        "drops rows: each check lists the flagged rows in an exceptions file and "
        "holds the deliverable behind an approval when any row is flagged. Each "
        "check reads the FINAL table (after every transform): {id, reason, "
        "conditions:[{column, op, value}], match:'all'|'any', severity:'error' "
        "(withhold the row, default) | 'warn' (keep it, still list it)}. Use "
        "value:'null' for a missing value; a join with mark_unmatched:true adds "
        "_join_status ('left_only' = no match found)."
    ),
    "items": {
        "type": "object",
        "required": ["id", "reason", "conditions"],
        "additionalProperties": True,
        "properties": {
            "id": {"type": "string", "minLength": 1},
            "reason": {"type": "string", "minLength": 1},
            "conditions": {"type": "array", "minItems": 1, "items": {"type": "object"}},
            "match": {"type": "string", "enum": ["all", "any"]},
            "severity": {"type": "string", "enum": ["error", "warn"]},
        },
    },
}

CHECKS_APPROVER_SCHEMA: dict[str, Any] = {
    "type": "string",
    "description": "OPTIONAL. Role that confirms the flagged rows (e.g. 'Leader').",
}

__all__ = ["CHECKS_APPROVER_SCHEMA", "CHECKS_SCHEMA", "OUTPUT_COLUMNS_DESCRIPTION",
           "OUTPUT_COLUMN_ITEM_SCHEMA"]
