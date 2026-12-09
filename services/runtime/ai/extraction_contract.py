"""Deterministic contracts surrounding structured LLM field extraction."""
from __future__ import annotations

import json
import logging
import math
import re
from datetime import date
from typing import Any

from prometheus_client import Counter

from services.runtime.text_utils import slugify_vi

logger = logging.getLogger("agentos.runtime.ai.extraction_contract")

FIELD_TYPES = frozenset({"string", "number", "integer", "boolean", "date", "datetime", "enum",
                         "code"})
#: ``enum``: one label out of the field's ``options`` (a classification the document does
#: not write verbatim — checked by membership, not by quote). ``code``: an identifier
#: compared without spaces / line breaks / ``.`` / ``-`` (spec document-image-read R-2).
#: ``datetime``: one calendar date and a time of day — or a time of day alone (a phone
#: screen often shows only the time) — normalised to ISO ``YYYY-MM-DDTHH:MM[:SS]`` /
#: ``HH:MM[:SS]``; verified when every part it carries is in the source, the date and the
#: time possibly on two adjacent lines (spec ocr-core-quality R-6, T-13, ``grounding``).
ENUM_TYPE, CODE_TYPE, DATETIME_TYPE = "enum", "code", "datetime"
#: Longest ``pattern`` a ``code`` field may declare (spec ocr-core-quality R-11).
PATTERN_MAX_CHARS = 200
_FIELD_NAME = re.compile(r"^[^\W\s][\w]*$", re.UNICODE)


#: Extracted values dropped for lack of evidence (#1717), by reason. Never the value.
EXTRACTION_DEMOTED = Counter(
    "agentos_extraction_demoted_total", "Extracted fields demoted to null", ["reason"])


#: Evidence spans synthesised from the source for a value found verbatim there (R-6).
EXTRACTION_SPAN_RECOVERED = Counter(
    "agentos_extraction_span_recovered_total",
    "Extraction evidence spans grounded from the source text", ["reason"])


def _has_quote(span: Any) -> bool:
    return (isinstance(span, dict) and set(span) == {"quote"}
            and isinstance(span["quote"], str) and bool(span["quote"].strip()))


def _error(message: str):
    # Lazy import keeps this pure contract importable before the operations package
    # finishes its registration side effects (operations.__init__ imports extract).
    from services.runtime.operations.base import OperationError
    return OperationError(message, kind="extract")


def validate_field_config(fields: Any, *, limits: Any) -> list[dict[str, Any]]:
    if not isinstance(fields, list) or not fields:
        raise _error("Cần cấu hình ít nhất một trường cần trích xuất.")
    if len(fields) > int(limits.extract_max_fields):
        raise _error(f"Số trường trích xuất vượt giới hạn ({len(fields)}/{limits.extract_max_fields}).")
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(fields):
        if not isinstance(raw, dict):
            raise _error(f"Trường thứ {index + 1} không hợp lệ.")
        # ``label`` is presentation text and may contain spaces, accents or punctuation.
        # ``name`` is the machine JSON key.  Older callers only send ``name``; treat that
        # value as the label and canonicalize it through the shared Vietnamese slug SoT.
        label = str(raw.get("label") or raw.get("name") or "").strip()
        name = slugify_vi(label, fallback=f"field_{index + 1}")
        field_type = str(raw.get("type") or "").strip().lower()
        instruction = str(raw.get("instruction") or "").strip()
        if not label:
            raise _error(f"Trường thứ {index + 1} chưa có tên hiển thị.")
        if len(name) > int(limits.extract_max_field_name_chars) or not _FIELD_NAME.fullmatch(name):
            raise _error(f"Tên trường {label!r} sau khi chuyển slug không hợp lệ hoặc quá dài.")
        if name in seen:
            raise _error(f"Tên trường bị trùng sau khi chuyển slug: {name!r}.")
        if field_type not in FIELD_TYPES:
            raise _error(f"Kiểu của trường {name!r} không được hỗ trợ: {field_type!r}.")
        if len(instruction) > int(limits.extract_max_instruction_chars):
            raise _error(f"Hướng dẫn của trường {name!r} quá dài.")
        seen.add(name)
        field: dict[str, Any] = {"name": name, "label": label, "type": field_type,
                                 "instruction": instruction}
        field.update(_field_checks(name, field_type, raw))
        cleaned.append(field)
    return cleaned


def _field_checks(name: str, field_type: str, raw: dict) -> dict[str, Any]:
    """``options`` (an ``enum`` field, required there and only there), ``cross_check``
    (``True`` only) and ``pattern`` (a ``code`` field only, R-11) of one configured field — a key the field does not carry stays absent,
    so a field without them is byte-identical to before. A wrong value fails loud: a typo
    would silently disable the check it names."""
    out: dict[str, Any] = {}
    options = raw.get("options")
    if field_type == ENUM_TYPE:
        if (not isinstance(options, list) or not options
                or not all(isinstance(o, str) and o.strip() for o in options)):
            raise _error(f"Trường {name!r} kiểu enum cần options: danh sách chuỗi không rỗng.")
        if len(set(options)) != len(options):
            raise _error(f"Trường {name!r} có options bị trùng.")
        out["options"] = list(options)
    elif options is not None:
        raise _error(f"Trường {name!r}: options chỉ dùng cho kiểu enum.")
    cross_check = raw.get("cross_check")
    if cross_check is not None and not isinstance(cross_check, bool):
        raise _error(f"Trường {name!r}: cross_check phải là true/false.")
    if cross_check and field_type == ENUM_TYPE:
        # AD-2: a label is never written verbatim, so there is nothing to read twice.
        raise _error(f"Trường {name!r} kiểu enum không đọc kép (cross_check).")
    if cross_check:
        out["cross_check"] = True
    pattern = raw.get("pattern")
    if pattern is not None:
        out["pattern"] = _checked_pattern(name, field_type, pattern)
    return out


def _checked_pattern(name: str, field_type: str, pattern: Any) -> str:
    """R-11: the ``pattern`` of a ``code`` field — a Python regex the WHOLE normalised code
    must match (:func:`matches_pattern`). Any other type, a non-string, an over-long or an
    uncompilable pattern fails loud: a typo would silently pass every value."""
    if field_type != CODE_TYPE:
        raise _error(f"Trường {name!r}: pattern chỉ dùng cho kiểu code.")
    if not isinstance(pattern, str) or not pattern or len(pattern) > PATTERN_MAX_CHARS:
        raise _error(f"Trường {name!r}: pattern phải là chuỗi 1–{PATTERN_MAX_CHARS} ký tự.")
    try:
        re.compile(pattern)
    except re.error as exc:
        raise _error(f"Trường {name!r}: pattern không hợp lệ ({exc}).") from exc
    return pattern


def matches_pattern(field: dict[str, Any], value: Any) -> bool:
    """R-11: ``True`` when ``field`` declares no ``pattern`` or ``value``, normalised like
    every code (``grounding.normalize_code``), matches it whole (``re.fullmatch``). Checked
    after decode only — the pattern never enters the tool schema (:func:`build_tool`)."""
    pattern = field.get("pattern")
    if pattern is None:
        return True
    from services.runtime.ai.eval.grounding import normalize_code

    return isinstance(value, str) and re.fullmatch(pattern, normalize_code(value)) is not None


def build_tool(fields: list[dict[str, Any]]) -> dict[str, Any]:
    value_properties: dict[str, Any] = {}
    evidence_properties: dict[str, Any] = {}
    for field in fields:
        name, field_type = field["name"], field["type"]
        # ``datetime`` carries no JSON-schema ``format``: a decoder enforcing ``date-time``
        # (RFC 3339) would force a time zone the document never writes. ``pattern`` (R-11)
        # is never sent either: it is checked after decode (matches_pattern).
        json_type = ("string" if field_type in {"date", DATETIME_TYPE, ENUM_TYPE, CODE_TYPE}
                     else field_type)
        value_schema: dict[str, Any] = {"type": [json_type, "null"]}
        if field_type == "date":
            value_schema["format"] = "date"
        if field_type == ENUM_TYPE:
            value_schema["enum"] = [*field["options"], None]
        label = field.get("label") or name
        instruction = field["instruction"]
        value_schema["description"] = (
            f"{label}: {instruction}" if instruction else str(label)
        )
        value_properties[name] = value_schema
        evidence_properties[name] = {
            "type": "object",
            "required": ["source_span"],
            "properties": {
                "source_span": {
                    "anyOf": [
                        {"type": "null"},
                        {
                            "type": "object",
                            "required": ["quote"],
                            "properties": {
                                "quote": {"type": "string"},
                            },
                            "additionalProperties": False,
                        },
                    ]
                }
            },
            "additionalProperties": False,
        }
    names = [field["name"] for field in fields]
    return {
        "name": "submit_extracted_fields",
        "description": "Trả đúng các trường đã cấu hình và bằng chứng từ tài liệu.",
        "input_schema": {
            "type": "object",
            "required": ["data", "evidence"],
            "properties": {
                "data": {"type": "object", "required": names, "properties": value_properties, "additionalProperties": False},
                "evidence": {"type": "object", "required": names, "properties": evidence_properties, "additionalProperties": False},
            },
            "additionalProperties": False,
        },
    }


#: Coarse bytes→tokens divisor for the preflight guard. This is NOT a tokenizer and NOT
#: provider/model specific — it is a deliberately conservative byte-length heuristic whose
#: only job is a cheap fail-loud guard against oversized requests before the LLM call.
_APPROX_BYTES_PER_TOKEN = 3


def count_request_tokens(*, system_prompt: str, user_prompt: str, tools: list[dict[str, Any]]) -> int:
    """Coarse byte-length preflight estimate — a cheap over-limit guard, not accounting.

    Deliberately conservative (rounds up + fixed protocol overhead) so the ``preflight >
    limit`` fail-loud check (R-11) errs toward rejecting a borderline-large request rather
    than letting one through to a hard provider context-window error. It is NOT a tokenizer
    and is NEVER used as billed usage — the provider-reported tokens are the real usage."""
    serialized = json.dumps(tools, ensure_ascii=False, separators=(",", ":"))
    payload_bytes = len((system_prompt + user_prompt + serialized).encode("utf-8"))
    return max(1, math.ceil(payload_bytes / _APPROX_BYTES_PER_TOKEN) + 64)


def validate_raw_result(result: Any, fields: list[dict[str, Any]], *,
                        source_text: str | None = None,
                        image_input: bool = False) -> dict[str, Any]:
    """Validate the raw LLM extraction envelope without publishing it.

    This is the single structural source of truth shared by Phase B's public
    wrapper and Phase C's grounding verifier.  It deliberately does not inspect
    source text or claim correctness. ``image_input``: the values were read on an
    image, so a missing quote does not demote them (Phase C checks them against the
    independent text instead).
    """
    if not isinstance(result, dict) or set(result) != {"data", "evidence"}:
        raise _error("AI trả kết quả extraction sai cấu trúc data/evidence.")
    data, evidence = result.get("data"), result.get("evidence")
    names = [field["name"] for field in fields]
    if not isinstance(data, dict) or not isinstance(evidence, dict):
        raise _error("AI trả kết quả extraction sai cấu trúc data/evidence.")
    # #2137: the self-hosted tier randomly drops or invents a field key in ``data`` /
    # ``evidence`` (same family as #1993). A configured field with no entry is "no value,
    # no proof", and a key outside the configuration is noise: neither is a broken
    # envelope, so degrade per field instead of failing the run (#1717). The envelope
    # shape check above still fails loud.
    wanted = set(names)
    extra = (set(data) | set(evidence)) - wanted
    for _ in extra:
        EXTRACTION_SPAN_RECOVERED.labels("extra_field").inc()
    if extra:
        # Count only: the keys are model-controlled text and are never logged.
        logger.warning("extraction dropped %d key(s) outside the configured fields", len(extra))
    for name in names:
        if name not in data:
            data[name], evidence[name] = None, {"source_span": None}
            EXTRACTION_DEMOTED.labels("missing_field").inc()
            logger.warning("extraction field %s demoted: missing from model result", name)
        elif name not in evidence:
            # Value without a span entry: no proof yet. Phase below grounds it in the
            # source or demotes it.
            evidence[name] = {"source_span": None}
            logger.warning("extraction field %s has no evidence entry", name)
    by_name = {field["name"]: field for field in fields}
    for name in names:
        value = data[name]
        ev = evidence[name]
        if not isinstance(ev, dict) or set(ev) != {"source_span"}:
            # #1993: the self-hosted tier answers a per-field evidence of the wrong shape
            # at random (``null``, ``{}``, a bare quote, extra keys) — same ticket, same
            # version, passing one poll and failing the next. That is "no proof for this
            # field", not a broken envelope: keep only ``source_span`` (a bare string is
            # the quote) and let the demotion below decide (#1717). The envelope check
            # above still fails loud.
            span = ev.get("source_span") if isinstance(ev, dict) else ev
            ev = evidence[name] = {"source_span": span if isinstance(span, (str, dict)) else None}
            EXTRACTION_SPAN_RECOVERED.labels("bad_evidence_shape").inc()
        span = ev["source_span"]
        if isinstance(span, str) and span.strip():
            # The self-hosted tier does not enforce the nested tool schema and answers
            # ``"source_span": "<quote>"`` (E2E-3, gemma-4 on kind: every W1-01 run
            # failed). The SAME evidence, unambiguously: normalise to ``{"quote": …}``.
            # Phase C still grounds the quote verbatim in the source — nothing is trusted.
            span = ev["source_span"] = {"quote": span}
        if value is None:
            ev["source_span"] = None  # no value: a leftover span proves nothing (#1717)
            continue
        field_type = by_name[name]["type"]
        if field_type == CODE_TYPE and isinstance(value, int) and not isinstance(value, bool):
            # The self-hosted tier does not enforce the schema and answers a digit-only code
            # as a JSON number. Same characters, as text; the checks below still apply.
            value = data[name] = str(value)
        # A quote is the proof of a value read from TEXT. An ``enum`` label is proved by
        # membership in its options and a value read on an IMAGE by the independent text
        # (Phase C, document-image-read R-2/R-3): no quote does not demote them here.
        needs_quote = field_type != ENUM_TYPE and not image_input
        if needs_quote and not _has_quote(span) and source_text:
            # R-6 (ams-w1): no quote, but the value itself may sit verbatim in the source
            # (``User: 39668``). The span is taken from the SOURCE, never from the model,
            # and Phase C still verifies it; a value absent from the source stays demoted.
            from services.runtime.ai.eval.grounding import ground_value_in_source

            recovered = ground_value_in_source(source_text, value, by_name[name]["type"])
            if recovered is not None:
                span = ev["source_span"] = recovered
                EXTRACTION_SPAN_RECOVERED.labels("missing_span").inc()
        if not _has_quote(span) and not needs_quote:
            ev["source_span"] = None  # no usable quote; Phase C judges the value itself
        elif not _has_quote(span):
            # G0 inv. 4 / G8: a value with no evidence is unverified, so it is demoted to
            # null and the field reads as missing. One unproved field must not stop the
            # run: the ticket would lose its approval and nobody would be told (#1717).
            data[name], ev["source_span"] = None, None
            EXTRACTION_DEMOTED.labels("missing_span").inc()
            logger.warning("extraction field %s demoted: value without evidence", name)
            continue
        if field_type == ENUM_TYPE:
            # Any answer outside ``options`` (another label, a number) is Phase C's
            # "unverified", never a failed run — the value is not trusted either way.
            continue
        if field_type == "date":
            # The self-hosted tier does not enforce ``format: date`` and copies the
            # document's own writing (E2E-4b, gemma-4 on kind: ``"05/10/2026"`` failed
            # every HR-08 run). The SAME date, read by the platform's one document-date
            # reader, is normalised to ISO; anything else (two dates, prose, an impossible
            # day) still fails loud below. Phase C still grounds it against the quote.
            value = data[name] = _normalise_date(value)
        if field_type == DATETIME_TYPE:
            # Same rule as ``date``: the document's own writing (``14:35 05/10/2026``,
            # possibly composed from two lines, or ``9:05`` alone) normalised to ISO by the
            # one reader (``grounding.datetime_iso``). Any other text (a date alone, two
            # times) stays as written and Phase C holds it for a person (no typed relation) — one field
            # the model wrote oddly must not fail the whole read (#1717).
            value = data[name] = _normalise_datetime(value)
        _validate_value(name, value, field_type)
    return {
        "data": {name: data[name] for name in names},
        "evidence": {name: evidence[name] for name in names},
    }


def validate_result(result: Any, fields: list[dict[str, str]]) -> dict[str, Any]:
    """Validate and publish a raw Phase-B proposal envelope.

    Canonical offsets are intentionally not part of the model contract.  Phase C
    grounds the quote and the extract operation derives display provenance later.
    """
    return {"content_kind": "structured_data", **validate_raw_result(result, fields)}


def _normalise_date(value: Any) -> Any:
    """ISO text of the one date ``value`` writes (``grounding.document_date``), else
    ``value`` unchanged for :func:`_validate_value` to refuse."""
    from services.runtime.ai.eval.grounding import document_date

    if not isinstance(value, str):
        return value
    parsed = document_date(value.strip())
    return parsed.isoformat() if parsed is not None else value


def _normalise_datetime(value: Any) -> Any:
    """ISO ``YYYY-MM-DDTHH:MM[:SS]`` or ``HH:MM[:SS]`` of the date-time / time of day
    ``value`` writes (``grounding.datetime_iso``), else ``value`` unchanged."""
    from services.runtime.ai.eval.grounding import datetime_iso

    if not isinstance(value, str):
        return value
    iso = datetime_iso(value)
    return iso if iso is not None else value


def _validate_value(name: str, value: Any, field_type: str) -> None:
    ok = False
    if field_type in ("string", CODE_TYPE, DATETIME_TYPE):
        ok = isinstance(value, str)
    elif field_type == "date":
        try:
            ok = isinstance(value, str) and date.fromisoformat(value).isoformat() == value
        except ValueError:
            ok = False
    elif field_type == "boolean":
        ok = isinstance(value, bool)
    elif field_type == "integer":
        ok = isinstance(value, int) and not isinstance(value, bool)
    elif field_type == "number":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if not ok:
        raise _error(f"Giá trị trường {name!r} sai kiểu {field_type}.")
