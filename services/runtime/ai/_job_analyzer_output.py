"""Deterministic normalization at the requirement analyzer output boundary."""

from __future__ import annotations

from typing import Any

from .spec_inputs import _is_generated_source


_EMPTY_ARRAY_FIELDS = (
    "human_gates", "decision_points", "data_sources", "business_rules",
    "clarification_needed", "detailed_operations",
)


#: ``data_sources[].type`` from the access method the model DID state (schema vocab only).
_TYPE_BY_ACCESS = {"upload": "file", "device_recording": "file", "portal": "file",
                   "file_export": "file", "api": "api", "mcp": "api",
                   "sql_query": "database", "database": "database"}


#: The JSON literals a model writes for a ``boolean`` field when the endpoint does not enforce
#: the tool schema (openai_compat gets no ``response_format`` — rules §4.3). Only the two
#: JSON literals: no field of the analysis schema declares an enum of words, so ``"có"`` /
#: ``"yes"`` / ``1`` stay as written and the consumer asks (final-measure-2 group A1).
_JSON_BOOLEAN_TEXT = {"true": True, "false": False}


def _analysis_schema() -> dict[str, Any]:
    """The analysis tool's ``input_schema`` — the contract the model answered (imported
    lazily: ``job_analyzer`` imports this module)."""
    from .job_analyzer import ANALYSIS_TOOL_SCHEMA

    return ANALYSIS_TOOL_SCHEMA["input_schema"]


def _types(schema: Any) -> set[str]:
    declared = schema.get("type") if isinstance(schema, dict) else None
    return set(declared) if isinstance(declared, list) else {declared} if declared else set()


def coerce_booleans(value: Any, schema: dict[str, Any] | None = None, path: str = "",
                    fixed: list[str] | None = None) -> Any:
    """``value`` with every field the schema types ``boolean`` that holds a JSON boolean
    written as a string (``"true"`` / ``" FALSE "``) turned into the bool — walked by the
    schema itself (``properties`` / ``items``), never by field name. Any other value is
    left exactly as is (fail toward the person: the consumer that needs a bool asks).
    Each coercion is named in ``fixed`` (path only — no value)."""
    schema = _analysis_schema() if schema is None else schema
    kinds = _types(schema)
    if "boolean" in kinds and isinstance(value, str):
        parsed = _JSON_BOOLEAN_TEXT.get(value.strip().lower())
        if parsed is not None:
            if fixed is not None:
                fixed.append(f"{path.lstrip('/')}: boolean written as text — read as a boolean")
            return parsed
        return value
    if isinstance(value, dict) and isinstance(schema.get("properties"), dict):
        props = schema["properties"]
        return {k: coerce_booleans(v, props[k], f"{path}/{k}", fixed)
                if isinstance(props.get(k), dict) else v for k, v in value.items()}
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        return [coerce_booleans(v, schema["items"], f"{path}/{i}", fixed)
                for i, v in enumerate(value)]
    return value


def coerce_rule_evidence(item: Any) -> Any:
    """One rule evidence item (``rule``, or an item of the untyped ``params_sketch``) read by
    ``RULE_EVIDENCE_SCHEMA`` — the projection every reader of rule evidence goes through
    (``_op_grounding._from_mapping``), so a stored or chat-refined analysis reads alike."""
    from ._job_analyzer_schema_parts import RULE_EVIDENCE_SCHEMA

    return coerce_booleans(item, RULE_EVIDENCE_SCHEMA) if isinstance(item, dict) else item


def repair_shape(analysis: Any) -> tuple[Any, list[str]]:
    """Deterministic repair of the SHAPE slips a model makes that carry no meaning of their
    own — never a value the person must decide. Returns ``(analysis, what was repaired)``.

    * an optional ``params_sketch`` that is not an object is dropped (the composer derives
      params from the rules and the samples anyway); so is a ``rule`` that is not an object or
      a ``quote`` that is not a string — the op then has no evidence, and the op grounding
      gate drops or asks about it (``_op_grounding``), never a 503 for the analysis;
    * a ``detailed_operations`` entry that is not an object cannot be read as an op — it
      is dropped and named;
    * a source without ``name`` is named from its own ``description``; a source whose
      ``type`` is outside the vocabulary gets the type its ``access_method`` implies;
    * a ``boolean`` field written as the JSON text ``"true"`` / ``"false"`` becomes the bool
      (:func:`coerce_booleans` — schema-driven; any other word stays and is asked).

    Anything else stays for the validator (fail-loud)."""
    if not isinstance(analysis, dict):
        return analysis, []
    fixed: list[str] = []
    out = coerce_booleans(dict(analysis), fixed=fixed)
    ops = out.get("detailed_operations")
    if isinstance(ops, list):
        kept = []
        for i, op in enumerate(ops):
            if not isinstance(op, dict):
                fixed.append(f"detailed_operations/{i}: not an object — dropped")
                continue
            for key, ok in (("params_sketch", dict), ("rule", dict), ("quote", str)):
                if key in op and not isinstance(op[key], ok):
                    op = {k: v for k, v in op.items() if k != key}
                    fixed.append(f"detailed_operations/{i}/{key}: wrong type — dropped")
            kept.append(op)
        out["detailed_operations"] = kept
    sources = out.get("data_sources")
    if isinstance(sources, list):
        repaired = []
        for i, ds in enumerate(sources):
            if isinstance(ds, dict):
                ds = dict(ds)
                described = " ".join(str(ds.get("description") or "").split())
                if not str(ds.get("name") or "").strip() and described:
                    ds["name"] = described[:80]
                    fixed.append(f"data_sources/{i}/name: taken from its description")
                if ds.get("type") not in ("api", "file", "database"):
                    implied = _TYPE_BY_ACCESS.get(str(ds.get("access_method") or "").lower())
                    if implied:
                        ds["type"] = implied
                        fixed.append(f"data_sources/{i}/type: implied by its access_method")
            repaired.append(ds)
        out["data_sources"] = repaired
    return out, fixed


def normalize_analysis_output(analysis: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Drop output-only delivery metadata from inputs without guessing output intent.

    Only an unambiguously external input authorizes removing output-only
    metadata. A missing/invalid role or downstream generated-source marker may
    describe an output, so leave it for validation.
    """
    normalized = {**analysis}
    for key in _EMPTY_ARRAY_FIELDS:
        normalized.setdefault(key, [])

    sources = normalized.get("data_sources")
    if not isinstance(sources, list):
        return normalized, 0

    dropped = 0
    normalized_sources = []
    for source in sources:
        if (
            isinstance(source, dict)
            and source.get("role") == "input"
            and not _is_generated_source(source)
            and "channel" in source
        ):
            normalized_sources.append({key: value for key, value in source.items() if key != "channel"})
            dropped += 1
        else:
            normalized_sources.append(source)
    normalized["data_sources"] = normalized_sources
    return normalized, dropped
