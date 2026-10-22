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
      ``type`` is outside the vocabulary gets the type its ``access_method`` implies.

    Anything else stays for the validator (fail-loud)."""
    if not isinstance(analysis, dict):
        return analysis, []
    fixed: list[str] = []
    out = dict(analysis)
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
