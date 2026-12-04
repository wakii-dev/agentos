"""Schema parts of the ``run_result`` chat card — split out of :mod:`chat_card_schema`.

Harness component: **Validation**. Schema TEXT only (no I/O, no model): the nested
objects of ``run_result`` (numbers, files, sheet diff, row summary) and its ``results``
tables (spec chat-run-result-tables §3). :mod:`chat_card_schema` imports them into
``_CARDS`` — still the ONE table of the union; nothing here is a second registry.

Stdlib only, and no import of :mod:`chat_card_schema`: ``scripts/contracts/dump-owned.py``
loads the owner by FILE PATH with the stdlib alone, and the owner loads this sibling the
same way.

``results`` (≤ :data:`CHAT_RESULT_MAX_TABLES` tables) is the chat projection of the run
page's tables: an item has EXACTLY the fields of the OpenAPI ``RunSummaryResultTable``
(``run_result_tables.result_tables`` builds both; a boundary test pins the two field
sets), with chat caps — ≤ :data:`CHAT_RESULT_MAX_COLUMNS` columns, ≤
:data:`CHAT_RESULT_MAX_ROWS` rows. A table that does not fit (too many columns, a cell
over :data:`CHAT_CELL_MAX_CHARS` characters, or the whole ``results`` over
:data:`CHAT_RESULTS_MAX_BYTES` of UTF-8 JSON) is sent with ``status`` :data:`TOO_LARGE`,
no columns/rows, ``row_count`` kept — the client says "see the run page"; a cell is never
cut (AD-2). The cell/byte caps are NOT expressible to the hand validator (no
``maxLength``, no ``additionalProperties: {schema}``): the builder guarantees them and the
tests re-check with ``jsonschema``.
"""
from __future__ import annotations

from typing import Any

#: Chat caps of ``run_result.results`` (spec chat-run-result-tables R-7, AD-7). The run
#: page serves up to ``run_result_tables.RESULT_MAX_ROWS`` rows; chat shows fewer.
CHAT_RESULT_MAX_TABLES = 8
CHAT_RESULT_MAX_COLUMNS = 40
CHAT_RESULT_MAX_ROWS = 20
CHAT_CELL_MAX_CHARS = 500
#: Whole ``results`` as UTF-8 JSON: 200 transcript messages × 16 KiB stays under Cowork's
#: 4 MiB HTTP response cap (AD-7).
CHAT_RESULTS_MAX_BYTES = 16 * 1024
#: ``status`` of a table too large for a chat message (no columns / rows).
TOO_LARGE = "too_large_for_chat"
#: Most key fields of the conclusion table (= ``run_result_tables.RESULT_KEY_COLUMNS_MAX``).
KEY_COLUMNS_MAX = 8

_STR = {"type": "string"}
_STR_OR_NULL = {"type": ["string", "null"]}
_NON_NEG = {"type": "integer", "minimum": 0}
_NUM_STR_OR_NULL = {"type": ["number", "string", "null"]}


def _obj(properties: dict[str, Any], required: tuple[str, ...]) -> dict[str, Any]:
    # Same shape as ``chat_card_schema._obj`` (that module may not be imported here).
    return {"type": "object", "additionalProperties": False,
            "properties": properties, "required": list(required)}


#: ``run_result.numbers`` mirrors the OpenAPI ``RunSummary.numbers``: counts by name
#: (``match`` / ``mismatch`` / ``missing_left`` …) + the per-rule row impact.
RULE_IMPACT = _obj({"rule_id": _STR, "label": _STR, "rows_before": _NON_NEG,
                    "rows_after": _NON_NEG}, ("rule_id", "label", "rows_before", "rows_after"))
RUN_NUMBERS = _obj({"counts": {"type": "object", "additionalProperties": _NON_NEG},
                    "rules": {"type": "array", "items": RULE_IMPACT}}, ("counts",))
#: A result file: ``artifact_id`` is opened through the permission-checked download route
#: ``GET /artifacts/{artifact_id}/download-url`` (never a public URL — spec D-12; the
#: storage key never reaches a client, review UI-9), as in ``RunSummary.artifacts``.
RUN_ARTIFACT = _obj({"artifact_id": {"type": "integer", "minimum": 1}, "name": _STR},
                    ("artifact_id", "name"))
#: ``run_result.diff[]`` — one cell the run changed (or chose not to) in the COPY of the
#: person's sheet (H7 ``update_cells_by_key``): ``old`` is what the cell held (a number,
#: or the text that was there), ``new`` the verified value written — a number, or the
#: text of a ``kind: "text"`` field (H11 §7) — (``null`` = left as it was), ``approx`` =
#: the page showed a rounded figure (always ``False`` for text), ``note`` the row's
#: ✅/⚠/❌ explanation in Vietnamese.
RUN_DIFF = _obj({"row_key": _STR, "label": _STR, "field": _STR,
                 "old": _NUM_STR_OR_NULL, "new": _NUM_STR_OR_NULL,
                 "approx": {"type": "boolean"}, "note": _STR},
                ("row_key", "label", "field", "old", "new", "approx", "note"))
#: ``run_result.summary`` — rows by outcome (a ``partially_failed`` run's headline).
RUN_ROW_SUMMARY = _obj({"ok": _NON_NEG, "partial": _NON_NEG, "failed": _NON_NEG,
                        "total": _NON_NEG}, ("ok", "partial", "failed", "total"))
#: ``tsType`` (a json-schema-to-typescript keyword; every other reader ignores it): a cap
#: ≤ 20 would otherwise be generated as a union of every tuple length (``[] | [x] | …``).
#: ``run_result.results[]`` — one declared result table (OpenAPI ``RunSummaryResultTable``
#: fields, chat caps). Cells are the step's RAW JSON values; ``value_labels`` is looked up
#: by the client when it draws (rows are never rewritten).
RUN_RESULT_TABLE = _obj({
    "step_id": _STR, "title": _STR, "status": _STR,
    "columns": {"type": "array", "maxItems": CHAT_RESULT_MAX_COLUMNS, "items": _STR},
    "rows": {"type": "array", "maxItems": CHAT_RESULT_MAX_ROWS, "tsType": "unknown[][]",
             "items": {"type": "array", "maxItems": CHAT_RESULT_MAX_COLUMNS, "items": {}}},
    "row_count": _NON_NEG, "truncated": {"type": "boolean"},
    "column_labels": {"type": "array", "maxItems": CHAT_RESULT_MAX_COLUMNS,
                      "items": _STR_OR_NULL,
                      "description": "Aligned with columns; null = no declared label."},
    "column_sources": {"type": "array", "maxItems": CHAT_RESULT_MAX_COLUMNS,
                       "items": _STR_OR_NULL,
                       "description": ("Aligned with columns, set by the server: \"page\" = "
                                       "read from a web page on the person's machine, "
                                       "null = other source. Absent = unknown.")},
    "value_labels": {"type": "object",
                     "description": "column -> {raw cell value -> label}.",
                     "additionalProperties": {"type": "object",
                                              "additionalProperties": _STR}},
    "headline_column": {**_STR, "description": "The conclusion column (first table)."},
    "key_columns": {"type": "array", "maxItems": KEY_COLUMNS_MAX, "items": _STR,
                    "tsType": "string[]"},
}, ("step_id", "title", "status", "columns", "rows", "row_count", "truncated"))
# A named type in every generated client (TS interface / Rust struct / pydantic model).
RUN_RESULT_TABLE["title"] = "RunResultTable"
RUN_RESULTS = {"type": "array", "maxItems": CHAT_RESULT_MAX_TABLES, "items": RUN_RESULT_TABLE}

__all__ = [
    "CHAT_CELL_MAX_CHARS", "CHAT_RESULTS_MAX_BYTES", "CHAT_RESULT_MAX_COLUMNS",
    "CHAT_RESULT_MAX_ROWS", "CHAT_RESULT_MAX_TABLES", "KEY_COLUMNS_MAX", "RULE_IMPACT",
    "RUN_ARTIFACT", "RUN_DIFF", "RUN_NUMBERS", "RUN_RESULTS", "RUN_RESULT_TABLE",
    "RUN_ROW_SUMMARY", "TOO_LARGE",
]
