"""The four GENERIC table tools (spec ``kb-harness-wave-3`` R-6, T-14).

======================  ====  ===========  ==========================================
``tbl_describe``        read  ``low``/L0   axes + valid values of one table
``tbl_lookup``          read  ``low``/L0   one row by coordinate → verbatim value + citation
``tbl_date_span``       pure  ``low``/L0   inclusive day count + threshold bucket
``tbl_rate_total``      pure  ``low``/L0   rate × quantity (rate must be PASSED IN)
``kb_calc``             pure  ``low``/L0   bounded expression over provenanced operands
======================  ====  ===========  ==========================================

``kb_calc`` (#2835) lives in :mod:`.kb_calc` (this module is at its LOC budget) and
is registered, listed and dispatched HERE — one family, one registration path.

**Generic, never per-case (§0, G4).** Nothing here knows what a travel allowance is.
These four verbs are the whole vocabulary of *every* rate table: what are the axes,
what sits at this coordinate, how long is this span, multiply. A new table needs no
new code — it needs a ``kb_table`` row.

**The key contract — ``tbl_rate_total`` cannot look a rate up.** Its ``rate`` is a
*required input* and the handler takes no ``conn`` (:data:`DB_FREE_TOOLS`, pinned by
a test), so the only way a total reaches a user is ``tbl_lookup`` → ``rate`` →
``tbl_rate_total``: every number traces to one ``kb_table_row.value_text`` with its
``evidence_span``. That is a property of the call graph, not an instruction in a
prompt.

**Read-only through ONE reader** — :func:`..knowledge.table_verify.served_rows`. No
SQL is minted here, so the tenant/scope/``published`` predicate exists once in the
codebase. Identity is server-side (the ``knowledge.search`` pattern, ADR-0047 D-6):
``conn`` / ``tenant_id`` / ``scope_ids`` are keyword arguments from the *invoker*;
the model-filled input carries only coordinates, and identity-looking keys in it
land in ``**ignored``, are dropped and logged.

**Degrade-to-resolvable.** An ambiguous coordinate returns ``ambiguous=true`` +
``candidates`` instead of electing a row, and a scan that hit
:data:`SERVED_ROW_LIMIT` says ``truncated`` rather than claiming "not found".

Registered through the single built-in path
(``builtin_tools.register_builtin_tools``), so all four appear in ``GET /tools``
/ ``POST /mcp`` and are seeded into ``tool_catalog`` by
``tool_catalog_seed.tool_seed_rows`` — which reads the live registrations, so the
catalogue can never drift from this module.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any, Sequence

import jsonschema
from ..knowledge.metrics_extra import KB_TOOL_CALLS, KB_TOOL_PLANNER  # declared once (T-3)
from .kb_calc import calc_descriptor, kb_calc
from .registry import ToolDescriptor, ToolRegistry

logger = logging.getLogger(__name__)

TOOL_VERSION = "1.0.0"

#: Rows one lookup/describe may read. ``served_rows`` hard-caps at 500, so this is
#: a ceiling, not a preference — a bigger table is reported ``truncated``.
SERVED_ROW_LIMIT = 500
#: How many coordinates an ask-back list may name (a bounded prompt, not a dump).
AMBIGUOUS_CANDIDATES = 8
#: Tools that take NO ``conn`` — pure arithmetic over values the caller grounded.
#: ``tbl_rate_total`` is here BY CONTRACT (R-6); ``kb_calc`` too (#2835).
DB_FREE_TOOLS = ("tbl_date_span", "tbl_rate_total", "kb_calc")
#: Keys an untrusted caller (or a model filling a tool call) must never set.
FORBIDDEN_INPUT_KEYS = ("tenant_id", "tenant", "conn", "scope_ids", "principal",
                        "groups", "roles")
#: ``folded`` (default) compares through ``kb_table_row.keys_folded`` — the column
#: ingest wrote with the retrieval layer's own ``fold`` — so "nhom 3" finds "Nhóm 3"
#: without a second folding rule.
MATCH_MODES = ("exact", "folded", "contains")
MATCH_DEFAULT = "folded"

OUTCOME_OK = "ok"
OUTCOME_NOT_FOUND = "not_found"
OUTCOME_AMBIGUOUS = "ambiguous"
OUTCOME_INVALID = "invalid_input"


def _count(tool: str, outcome: str) -> None:
    """Count one execution. Best-effort: observability never breaks a tool."""
    try:
        KB_TOOL_CALLS.labels(tool=tool, outcome=outcome).inc()
    except Exception:  # noqa: BLE001 — metrics are best-effort, never fatal
        logger.debug("kb tool metric emit failed", exc_info=True)


def _drop_smuggled(tool: str, ignored: dict[str, Any]) -> None:
    """Log (and thereby drop) caller-supplied identity keys."""
    smuggled = sorted(k for k in ignored if k in FORBIDDEN_INPUT_KEYS)
    if smuggled:
        logger.warning(
            "%s ignored caller-supplied key(s) %s — identity/DB handle come from the "
            "invoker only (ADR-0047 D-6)", tool, smuggled)


# ── schemas (spec §Design "2 · Tool") ───────────────────────────────────────

DESCRIBE_INPUT: dict[str, Any] = {
    "type": "object", "required": ["table_key"], "additionalProperties": False,
    "properties": {"table_key": {
        "type": "string",
        "description": "Mã bảng (kb_table.table_key), dạng 'tbl-<doc>-p<trang>-<i>'."}},
}
DESCRIBE_OUTPUT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"}, "measure": {"type": "string"},
        "unit": {"type": "string"},
        "axes": {"type": "array", "items": {"type": "object"}},
        "row_count": {"type": "integer"}, "truncated": {"type": "boolean"},
    },
}
LOOKUP_INPUT: dict[str, Any] = {
    "type": "object", "required": ["table_key", "keys"], "additionalProperties": False,
    "properties": {
        "table_key": {"type": "string"},
        "keys": {"type": "object", "additionalProperties": {"type": "string"},
                 "description": "Toạ độ hàng {trục: giá trị}; tên trục lấy từ tbl_describe."},
        "match": {"type": "string", "enum": list(MATCH_MODES), "default": MATCH_DEFAULT},
    },
}
LOOKUP_OUTPUT: dict[str, Any] = {
    "type": "object", "required": ["found"],
    "properties": {
        "found": {"type": "boolean"}, "value_text": {"type": ["string", "null"]},
        "value_num": {"type": ["number", "null"]}, "unit": {"type": ["string", "null"]},
        "citation": {"type": ["object", "null"]},
        "candidates": {"type": "array", "items": {"type": "string"}},
        "ambiguous": {"type": "boolean"}, "truncated": {"type": "boolean"},
    },
}
DATE_SPAN_INPUT: dict[str, Any] = {
    "type": "object", "required": ["from_date", "to_date"], "additionalProperties": False,
    "properties": {
        "from_date": {"type": "string", "format": "date"},
        "to_date": {"type": "string", "format": "date"},
        "thresholds": {"type": "array", "items": {
            "type": "object", "required": ["label", "min_days"],
            "properties": {"label": {"type": "string"},
                           "min_days": {"type": "integer", "minimum": 0},
                           "max_days": {"type": "integer"}}}},
    },
}
DATE_SPAN_OUTPUT: dict[str, Any] = {
    "type": "object", "required": ["days"],
    "properties": {"days": {"type": "integer"}, "bucket": {"type": ["string", "null"]},
                   "explain": {"type": "string"}},
}
RATE_TOTAL_INPUT: dict[str, Any] = {
    "type": "object", "required": ["rate", "quantity"], "additionalProperties": False,
    "properties": {
        "rate": {"type": "number", "minimum": 0,
                 "description": "Đơn giá LẤY TỪ tbl_lookup. Tool này KHÔNG tự tra."},
        "quantity": {"type": "number", "minimum": 0}, "unit": {"type": "string"},
        "cap": {"type": ["number", "null"]},
    },
}
RATE_TOTAL_OUTPUT: dict[str, Any] = {
    "type": "object", "required": ["total", "formula"],
    "properties": {"total": {"type": "number"}, "formula": {"type": "string"},
                   "capped": {"type": "boolean"}},
}


# ── reading kb_table (one reader: table_verify.served_rows) ─────────────────

def _served(conn: Any, tenant_id: str, table_key: str,
            scope_ids: Sequence[int] | None) -> list[dict[str, Any]]:
    from services.runtime.knowledge import table_verify

    if conn is None:
        raise TypeError("a kb_table tool needs the invoker's `conn` (identity is server-side)")
    if not str(tenant_id or ""):
        raise ValueError("a kb_table tool needs a non-empty tenant_id (fail-closed)")
    return table_verify.served_rows(
        conn, str(tenant_id), table_key=str(table_key or ""),
        scope_ids=list(scope_ids) if scope_ids else None, limit=SERVED_ROW_LIMIT)


def _fold(value: Any) -> str:
    """The retrieval layer's folding — the SAME function that wrote ``keys_folded``."""
    from services.runtime.ai.kb_scope import fold

    return fold(str(value if value is not None else ""))


def _axes_from_rows(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Axes derived from the rows actually SERVED to this reader.

    Deliberately not ``kb_table.axes``: a coordinate the reader may NOT see (another
    scope, a quarantined table) must not be offered to the planner as valid, which an
    axes column copied from ingest time would do. Insertion order is preserved so an
    ordinal axis keeps the document's order.
    """
    axes: dict[str, list[str]] = {}
    for row in rows:
        for key, value in (row.get("keys") or {}).items():
            bucket = axes.setdefault(str(key), [])
            text = str(value)
            if text and text not in bucket:
                bucket.append(text)
    return [{"key": key, "values": values} for key, values in axes.items()]


def _matches(row: dict[str, Any], keys: dict[str, str], mode: str) -> bool:
    """Does ``row`` sit at coordinate ``keys``? EVERY requested axis must match.

    A coordinate naming fewer axes than the table has therefore selects a *family* of
    rows, which :func:`tbl_lookup` reports as ambiguous rather than resolving to
    whichever row happened to come first.
    """
    raw = {str(k): str(v) for k, v in (row.get("keys") or {}).items()}
    folded = {str(k): str(v) for k, v in (row.get("keys_folded") or {}).items()}
    for axis, wanted in keys.items():
        if mode == "exact":
            if raw.get(axis) != wanted:
                return False
            continue
        have, want = folded.get(axis, _fold(raw.get(axis))), _fold(wanted)
        if mode == "contains":
            if not want or want not in have:
                return False
        elif have != want:
            return False
    return True


def _citation(row: dict[str, Any]) -> dict[str, Any]:
    """Where this value came from — the half that makes a number quotable."""
    return {
        "table_key": row.get("table_key") or "", "title": row.get("title") or "",
        "section_id": row.get("section_id"), "row_id": row.get("id"),
        "row_ord": row.get("row_ord"),
        "keys": {str(k): str(v) for k, v in (row.get("keys") or {}).items()},
        "evidence_span": row.get("evidence_span") or "",
    }


def _candidate_label(row: dict[str, Any]) -> str:
    """A human-readable coordinate, for an ask-back list."""
    coord = " · ".join(f"{k}={v}" for k, v in (row.get("keys") or {}).items())
    return f"{coord} ⇒ {row.get('value_text') or ''}".strip()


# ── handlers ─────────────────────────────────────────────────────────────────

def tbl_describe(
    *, conn: Any = None, tenant_id: str = "", scope_ids: Sequence[int] | None = None,
    table_key: str = "", **ignored: Any,
) -> dict[str, Any]:
    """Axes + valid values of one table, so the planner knows which keys exist."""
    _drop_smuggled("tbl_describe", ignored)
    rows = _served(conn, tenant_id, table_key, scope_ids)
    if not rows:
        _count("tbl_describe", OUTCOME_NOT_FOUND)
        return {"title": "", "measure": "", "unit": "", "axes": [], "row_count": 0,
                "truncated": False}
    head = rows[0]
    _count("tbl_describe", OUTCOME_OK)
    return {
        "title": str(head.get("title") or ""), "measure": str(head.get("measure") or ""),
        "unit": str(head.get("unit") or ""), "axes": _axes_from_rows(rows),
        "row_count": len(rows), "truncated": len(rows) >= SERVED_ROW_LIMIT,
    }


def tbl_lookup(
    *, conn: Any = None, tenant_id: str = "", scope_ids: Sequence[int] | None = None,
    table_key: str = "", keys: dict[str, Any] | None = None,
    match: str = MATCH_DEFAULT, **ignored: Any,
) -> dict[str, Any]:
    """One row by coordinate → its VERBATIM value + citation.

    ``found=False`` when nothing matches; ``ambiguous=True`` (+ up to
    :data:`AMBIGUOUS_CANDIDATES` ``candidates``) when the coordinate selects more than
    one row — a tool must never elect one of several rows on a user's behalf.
    """
    _drop_smuggled("tbl_lookup", ignored)
    mode = str(match or MATCH_DEFAULT)
    if mode not in MATCH_MODES:
        _count("tbl_lookup", OUTCOME_INVALID)
        raise ValueError(f"match phải là một trong {MATCH_MODES}, nhận {match!r}")
    wanted = {str(k): str(v) for k, v in (keys or {}).items()}
    if not wanted:
        _count("tbl_lookup", OUTCOME_INVALID)
        raise ValueError("tbl_lookup cần ít nhất một khoá trong `keys`")
    rows = _served(conn, tenant_id, table_key, scope_ids)
    truncated = len(rows) >= SERVED_ROW_LIMIT
    hits = [r for r in rows if _matches(r, wanted, mode)]
    if not hits:
        # A truncated scan cannot say "not found" — only "not in what I was allowed to
        # read". Reported ambiguous so the planner asks back instead of answering
        # "không có" (degrade-to-resolvable).
        _count("tbl_lookup", OUTCOME_AMBIGUOUS if truncated else OUTCOME_NOT_FOUND)
        return {"found": False, "value_text": None, "value_num": None, "unit": None,
                "citation": None, "candidates": [], "ambiguous": truncated,
                "truncated": truncated}
    if len(hits) > 1:
        _count("tbl_lookup", OUTCOME_AMBIGUOUS)
        return {"found": False, "value_text": None, "value_num": None,
                "unit": str(hits[0].get("unit") or "") or None, "citation": None,
                "candidates": [_candidate_label(r) for r in hits[:AMBIGUOUS_CANDIDATES]],
                "ambiguous": True, "truncated": truncated}
    row = hits[0]
    num = row.get("value_num")
    _count("tbl_lookup", OUTCOME_OK)
    return {
        "found": True, "value_text": str(row.get("value_text") or ""),
        "value_num": float(num) if num is not None else None,
        "unit": str(row.get("unit") or "") or None, "citation": _citation(row),
        "candidates": [], "ambiguous": False, "truncated": truncated,
    }


def _parse_date(value: Any, field: str) -> date:
    try:
        return date.fromisoformat(str(value or "").strip())
    except ValueError as exc:
        raise ValueError(f"{field} phải là ngày dạng YYYY-MM-DD, nhận {value!r}") from exc


def tbl_date_span(
    *, from_date: str = "", to_date: str = "",
    thresholds: Sequence[dict[str, Any]] | None = None, **ignored: Any,
) -> dict[str, Any]:
    """Inclusive day count between two dates + which threshold bucket it falls in.

    Inclusive on BOTH ends (01/09 → 02/09 = 2 ngày), which is how a Vietnamese policy
    counts a trip; the rule is spelled out in ``explain`` so a reader can check it
    instead of trusting it. Thresholds are DATA from the caller (read off a table
    axis), never a list hardcoded here, and are scanned by descending ``min_days`` so
    overlapping buckets resolve to the most specific one.
    """
    _drop_smuggled("tbl_date_span", ignored)
    try:
        start, end = _parse_date(from_date, "from_date"), _parse_date(to_date, "to_date")
        if end < start:
            raise ValueError(
                f"to_date ({to_date}) phải không nhỏ hơn from_date ({from_date})")
    except ValueError:
        _count("tbl_date_span", OUTCOME_INVALID)
        raise
    days = (end - start).days + 1
    bucket: str | None = None
    for spec in sorted((t for t in (thresholds or []) if isinstance(t, dict)),
                       key=lambda t: int(t.get("min_days") or 0), reverse=True):
        high = spec.get("max_days")
        if days >= int(spec.get("min_days") or 0) and (high is None or days <= int(high)):
            bucket = str(spec.get("label") or "") or None
            break
    _count("tbl_date_span", OUTCOME_OK)
    return {"days": days, "bucket": bucket,
            "explain": f"{start.isoformat()} → {end.isoformat()} tính cả hai đầu = "
                       f"{days} ngày" + (f" ⇒ {bucket}" if bucket else "")}


def _num(value: float) -> str:
    """A number as a human writes it (no trailing ``.0`` on a whole figure)."""
    return str(int(value)) if float(value).is_integer() else str(value)


def tbl_rate_total(
    *, rate: Any = None, quantity: Any = None, unit: str = "", cap: Any = None,
    **ignored: Any,
) -> dict[str, Any]:
    """``rate × quantity`` (optionally capped). **Cannot look a rate up** (no ``conn``).

    ``rate`` is required input, so the only rate this can multiply is one a previous
    ``tbl_lookup`` returned — see the module docstring's key contract.
    """
    _drop_smuggled("tbl_rate_total", ignored)
    try:
        rate_f, qty_f = float(rate), float(quantity)
    except (TypeError, ValueError) as exc:
        _count("tbl_rate_total", OUTCOME_INVALID)
        raise ValueError(
            f"rate/quantity phải là số (rate={rate!r}, quantity={quantity!r}) — rate "
            "phải lấy từ tbl_lookup trước") from exc
    if rate_f < 0 or qty_f < 0:
        _count("tbl_rate_total", OUTCOME_INVALID)
        raise ValueError(f"rate/quantity không được âm (rate={rate_f}, quantity={qty_f})")
    total = rate_f * qty_f
    formula = f"{_num(rate_f)} × {_num(qty_f)}" + (f" {unit}" if unit else "")
    capped = False
    if cap is not None:
        try:
            cap_f = float(cap)
        except (TypeError, ValueError) as exc:
            _count("tbl_rate_total", OUTCOME_INVALID)
            raise ValueError(f"cap phải là số hoặc null, nhận {cap!r}") from exc
        if total > cap_f:
            total, capped = cap_f, True
            formula = f"min({formula}, {_num(cap_f)})"
    _count("tbl_rate_total", OUTCOME_OK)
    return {"total": total, "formula": f"{formula} = {_num(total)}", "capped": capped}


# ── descriptors + registration ───────────────────────────────────────────────

def table_tool_descriptors() -> list[ToolDescriptor]:
    """The four descriptors, handlers bound. One list, one registration path."""
    return [
        ToolDescriptor(
            name="tbl_describe",
            description="Liệt kê trục + giá trị hợp lệ của một bảng, để planner biết "
                        "cần khoá nào. Read-only.",
            display_name="Mô tả bảng định mức", category="knowledge",
            version=TOOL_VERSION, input_schema=DESCRIBE_INPUT,
            output_schema=DESCRIBE_OUTPUT, risk_level="low", delegation_level="L0",
            handler=tbl_describe),
        ToolDescriptor(
            name="tbl_lookup",
            description="Tra một hàng bảng định mức theo bộ khoá. Trả giá trị nguyên "
                        "văn + trích dẫn. Khoá mơ hồ ⇒ trả candidates để hỏi lại, "
                        "không tự chọn. Read-only.",
            display_name="Tra hàng bảng định mức", category="knowledge",
            version=TOOL_VERSION, input_schema=LOOKUP_INPUT, output_schema=LOOKUP_OUTPUT,
            risk_level="low", delegation_level="L0", handler=tbl_lookup),
        ToolDescriptor(
            name="tbl_date_span",
            description="Đếm số ngày giữa hai mốc (gồm cả hai đầu) và phân loại theo "
                        "ngưỡng do người gọi truyền vào.",
            display_name="Đếm ngày theo ngưỡng", category="knowledge",
            version=TOOL_VERSION, input_schema=DATE_SPAN_INPUT,
            output_schema=DATE_SPAN_OUTPUT, risk_level="low", delegation_level="L0",
            handler=tbl_date_span),
        ToolDescriptor(
            name="tbl_rate_total",
            description="Nhân đơn giá với số lượng (ngày/đêm/lượt). KHÔNG tự lấy đơn "
                        "giá — phải tbl_lookup trước rồi truyền số vào.",
            display_name="Tính tổng theo đơn giá", category="knowledge",
            version=TOOL_VERSION, input_schema=RATE_TOTAL_INPUT,
            output_schema=RATE_TOTAL_OUTPUT, risk_level="low", delegation_level="L0",
            handler=tbl_rate_total),
        calc_descriptor(TOOL_VERSION),
    ]


def register_table_tools(registry: ToolRegistry | None = None) -> None:
    """Register the four table tools (called by ``builtin_tools``)."""
    reg = registry or ToolRegistry.get_instance()
    for descriptor in table_tool_descriptors():
        reg.register(descriptor)


def _descriptor(name: str, registry: ToolRegistry | None = None) -> ToolDescriptor:
    reg = registry or ToolRegistry.get_instance()
    descriptor = reg.lookup(name)
    if descriptor is None:
        raise KeyError(f"tool {name!r} is not registered")
    return descriptor


def validate_arguments(name: str, arguments: dict[str, Any],
                       registry: ToolRegistry | None = None) -> None:
    """Validate model-filled ``arguments`` against the REGISTERED input schema.

    The registry is the single source of the schema (its ``jsonschema`` already),
    so the gate validates against the very descriptor the model was shown — a schema
    cannot drift between prompt and gate. Raises ``jsonschema.ValidationError``.
    """
    jsonschema.validate(arguments, _descriptor(name, registry).input_schema)


def validate_result(name: str, result: Any,
                    registry: ToolRegistry | None = None) -> None:
    """Validate a handler's result against its REGISTERED output schema (fail-loud
    outbound too: a handler that drifts would feed the model a field it never
    promised)."""
    jsonschema.validate(result, _descriptor(name, registry).output_schema)


#: name → handler, for the planner's executor (one mapping, no getattr by string).
HANDLERS = {"tbl_describe": tbl_describe, "tbl_lookup": tbl_lookup,
            "tbl_date_span": tbl_date_span, "tbl_rate_total": tbl_rate_total,
            "kb_calc": kb_calc}
TOOL_NAMES = tuple(HANDLERS)


__all__ = [
    "AMBIGUOUS_CANDIDATES", "DATE_SPAN_INPUT", "DATE_SPAN_OUTPUT", "DB_FREE_TOOLS",
    "DESCRIBE_INPUT", "DESCRIBE_OUTPUT", "FORBIDDEN_INPUT_KEYS", "HANDLERS",
    "KB_TOOL_CALLS", "KB_TOOL_PLANNER", "LOOKUP_INPUT", "LOOKUP_OUTPUT",
    "MATCH_DEFAULT", "MATCH_MODES", "OUTCOME_AMBIGUOUS", "OUTCOME_INVALID",
    "OUTCOME_NOT_FOUND", "OUTCOME_OK", "RATE_TOTAL_INPUT", "RATE_TOTAL_OUTPUT",
    "SERVED_ROW_LIMIT", "TOOL_NAMES", "TOOL_VERSION", "register_table_tools",
    "table_tool_descriptors", "tbl_date_span", "tbl_describe", "tbl_lookup",
    "tbl_rate_total", "validate_arguments", "validate_result",
]
