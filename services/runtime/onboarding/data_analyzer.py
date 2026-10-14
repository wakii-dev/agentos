"""Data analyzer — profiles incoming sample data for onboarding.

Supports CSV, JSON. Returns DataProfile with column statistics, entity hints,
PII candidates, and foreign-key candidates.

Two layers, by design:
  1. Parsing + statistics (``analyze_csv``/``analyze_json``/``_build_profile``) are
     fully DETERMINISTIC — no model is involved in counting rows, inferring dtypes,
     or computing uniqueness.
  2. Semantic enrichment (``enrich_profile``) is LLM-backed via ``LLMService``
     (gateway forced-tool call, ``analyze_data`` → light tier) with a heuristic
     FALLBACK. It only AUGMENTS the deterministic profile: it fills gaps the regex
     heuristics left (extra PII types / FK candidates / entity hints) and sets
     ``inferred_vertical`` (which the heuristics never set). It NEVER overrides a
     high-confidence regex hit (a column already typed email/phone/national_id by
     the regex keeps that type).

Determinism guarantee: ``LLM_MOCK=1`` — or no Anthropic key configured, or the
model being unavailable — yields output byte-identical to the pre-LLM heuristic.
Sample values are REDACTED (identity-masked) before reaching the model: the prompt
goes through ``gateway.call_tool`` which redacts the structured payload, so a
person's name / CCCD / MST never leaves the process raw.
"""
from __future__ import annotations

import csv
import io
import json
import logging
from dataclasses import dataclass, field
from typing import Any

from . import data_analyzer_mock as _mock

logger = logging.getLogger("agentops.onboarding.data_analyzer")

# Heuristic detectors live in data_analyzer_mock (the fallback/mock path). Re-export
# under the historical private names so existing imports/tests keep working.
_infer_dtype = _mock.infer_dtype
_detect_pii = _mock.detect_pii
_detect_fk = _mock.detect_fk

#: How many sample values per column are sent (redacted) to the model for the
#: semantic pass. Kept small — names/types carry most of the signal and a smaller
#: payload is cheaper + leaks less surface even after redaction.
_ENRICH_SAMPLES_PER_COLUMN = 3


@dataclass
class ColumnProfile:
    name: str
    dtype: str  # string, integer, float, date, boolean, unknown
    null_count: int = 0
    unique_count: int = 0
    sample_values: list[str] = field(default_factory=list)
    min_val: Any = None
    max_val: Any = None
    pii_type: str | None = None  # email, phone, national_id, tax_id, credit_card, name
    is_fk_candidate: bool = False


@dataclass
class DataProfile:
    columns: list[ColumnProfile] = field(default_factory=list)
    row_count: int = 0
    entity_hints: list[str] = field(default_factory=list)
    pii_candidates: list[dict[str, str]] = field(default_factory=list)
    fk_candidates: list[dict[str, str]] = field(default_factory=list)
    inferred_vertical: str = ""
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "columns": [
                {
                    "name": c.name, "dtype": c.dtype, "null_count": c.null_count,
                    "unique_count": c.unique_count, "sample_values": c.sample_values[:5],
                    "min_val": c.min_val, "max_val": c.max_val,
                    "pii_type": c.pii_type, "is_fk_candidate": c.is_fk_candidate,
                }
                for c in self.columns
            ],
            "row_count": self.row_count,
            "entity_hints": self.entity_hints,
            "pii_candidates": self.pii_candidates,
            "fk_candidates": self.fk_candidates,
            "inferred_vertical": self.inferred_vertical,
            "summary": self.summary,
        }


def analyze_csv(content: str | bytes, *, tenant_id: str = "", mock: bool | None = None) -> DataProfile:
    """Analyze CSV content and return DataProfile.

    Parsing + stats are deterministic; semantic enrichment is LLM-backed with a
    heuristic fallback (see ``enrich_profile``). ``tenant_id`` scopes the redaction
    token map; ``mock`` forces the deterministic path (None ⇒ auto: mock when
    ``LLM_MOCK=1`` or no API key).
    """
    if isinstance(content, bytes):
        content = content.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(content))
    rows = list(reader)
    if not rows:
        return DataProfile(summary="Empty dataset")
    headers = rows[0]
    data_rows = rows[1:]
    return _build_profile(headers, data_rows, tenant_id=tenant_id, mock=mock)


def analyze_json(content: str | bytes, *, tenant_id: str = "", mock: bool | None = None) -> DataProfile:
    """Analyze JSON array content and return DataProfile."""
    if isinstance(content, bytes):
        content = content.decode("utf-8-sig", errors="replace")
    data = json.loads(content)
    if isinstance(data, dict):
        # Try common wrapper keys
        for key in ("data", "records", "items", "rows", "results"):
            if key in data and isinstance(data[key], list):
                data = data[key]
                break
        else:
            data = [data]
    if not data or not isinstance(data, list):
        return DataProfile(summary="No tabular data found")
    headers = list(data[0].keys()) if isinstance(data[0], dict) else []
    data_rows = [[str(row.get(h, "")) for h in headers] for row in data if isinstance(row, dict)]
    return _build_profile(headers, data_rows, tenant_id=tenant_id, mock=mock)


def _build_profile(
    headers: list[str], data_rows: list[list[str]],
    *, tenant_id: str = "", mock: bool | None = None,
) -> DataProfile:
    """Build DataProfile from headers and data rows.

    Steps 1-2 (parse + heuristic detect) are deterministic; the tail
    ``enrich_profile`` adds the LLM semantic pass (augment-only, redacted).
    """
    columns: list[ColumnProfile] = []
    pii_candidates: list[dict[str, str]] = []
    fk_candidates: list[dict[str, str]] = []

    for i, header in enumerate(headers):
        values = [row[i] if i < len(row) else "" for row in data_rows]
        null_count = sum(1 for v in values if not v or not v.strip())
        unique_vals = set(v.strip() for v in values if v and v.strip())
        unique_count = len(unique_vals)
        dtype = _mock.infer_dtype(values)
        sample_values = list(unique_vals)[:5]
        unique_ratio = unique_count / max(len(values), 1)

        pii_type = _mock.detect_pii(header, values)
        is_fk = _mock.detect_fk(header, dtype, unique_ratio)

        col = ColumnProfile(
            name=header, dtype=dtype, null_count=null_count,
            unique_count=unique_count, sample_values=sample_values,
            pii_type=pii_type, is_fk_candidate=is_fk,
        )
        columns.append(col)

        if pii_type:
            pii_candidates.append({"column": header, "pii_type": pii_type})
        if is_fk:
            fk_candidates.append({"column": header, "dtype": dtype})

    entity_hints = _mock.infer_entity_hints(headers)

    profile = DataProfile(
        columns=columns,
        row_count=len(data_rows),
        entity_hints=entity_hints,
        pii_candidates=pii_candidates,
        fk_candidates=fk_candidates,
        summary=f"{len(data_rows)} rows, {len(headers)} columns, "
                f"{len(pii_candidates)} PII fields, {len(fk_candidates)} FK candidates",
    )

    # Tail: LLM semantic enrichment (augment-only). Deterministic/keyless/fallback
    # ⇒ no-op (profile already equals the heuristic output).
    enrich_profile(profile, tenant_id=tenant_id, mock=mock)
    return profile


# ── Semantic enrichment (LLM-backed, augment-only, redacted) ─────────────────

ENRICH_TOOL_SCHEMA: dict[str, Any] = {
    "name": "submit_data_semantics",
    "description": "Submit the semantic interpretation of a tabular dataset: per-column "
    "PII type + FK-candidate flag, entity hints, and the inferred business vertical.",
    "input_schema": {
        "type": "object",
        "required": ["columns", "entity_hints", "inferred_vertical"],
        "properties": {
            "columns": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "name": {"type": "string", "description": "Column name (must match an input column)"},
                        "pii_type": {
                            "type": "string",
                            "enum": ["email", "phone", "national_id", "tax_id", "credit_card", "name", "none"],
                            "description": "PII classification, or 'none'.",
                        },
                        "is_fk_candidate": {"type": "boolean"},
                    },
                },
            },
            "entity_hints": {
                "type": "array", "items": {"type": "string"},
                "description": "Business entities the dataset represents, e.g. employee, invoice, order.",
            },
            "inferred_vertical": {
                "type": "string",
                "enum": ["finance", "hr", "retail", "manufacturing", "cskh", "unknown"],
                "description": "The business vertical this dataset most likely belongs to.",
            },
        },
    },
}

_SYSTEM_PROMPT_ENRICH = (
    "You are a data-onboarding analyst. You receive a profile of a tabular dataset: "
    "each column's name, inferred dtype, and a FEW (already de-identified) sample values, "
    "plus the entity hints a regex heuristic already detected.\n\n"
    "Your job is to ADD semantic signal the heuristic may have missed:\n"
    "- For each column, set pii_type when the column clearly holds PII the name/regex "
    "missed (e.g. a 'contact' column holding emails). Use 'none' when not PII.\n"
    "- Set is_fk_candidate when a column is likely a foreign key (references another entity).\n"
    "- Propose entity_hints for the business entities represented.\n"
    "- Set inferred_vertical: the single business vertical this dataset belongs to.\n"
    "Sample values are de-identified; do NOT try to guess masked identities. Classify by "
    "column name + dtype + value shape only."
)


def enrich_profile(
    profile: DataProfile,
    *,
    tenant_id: str = "",
    mock: bool | None = None,
    llm: Any = None,
) -> DataProfile:
    """Augment ``profile`` in place with an LLM semantic pass; return it.

    AUGMENT, never overwrite:
      - A column whose ``pii_type`` was already set by the high-confidence regex
        heuristic KEEPS that type; the LLM may only fill a column the heuristic left
        ``None``.
      - ``is_fk_candidate`` is OR-ed (the LLM can promote, never demote).
      - ``entity_hints`` are unioned (heuristic order preserved, new ones appended).
      - ``inferred_vertical`` is set ONLY from the LLM (heuristics never set it); a
        heuristic-only / fallback profile keeps it "".

    Determinism: when mock mode is active (``LLM_MOCK=1``, no Anthropic key, or the
    model is unavailable) this is a NO-OP — the profile already equals the heuristic
    output, so existing tests stay byte-identical.
    """
    from services.api.config import llm_mock_enabled

    # Auto-mock when nothing real is available — same rule as Item A (§4.2): no
    # explicit override AND no real key AND no injected llm ⇒ deterministic no-op.
    if mock is None and llm is None and not _anthropic_key_configured():
        return profile
    if llm_mock_enabled(mock):
        return profile

    from ..ai.gateway import call_tool, capture_spec_policy
    from ..ai.llm_service import LLMService, LLMUnavailableError

    if llm is None:
        llm = LLMService()

    payload = _enrich_payload(profile)
    try:
        outcome = call_tool(
            llm, feature="analyze_data", system_prompt=_SYSTEM_PROMPT_ENRICH,
            payload=payload, tool=ENRICH_TOOL_SCHEMA, policy=capture_spec_policy(),
            tenant_id=tenant_id,
        )
    except LLMUnavailableError:
        # Fail-soft: a transient model outage leaves the deterministic heuristic
        # profile untouched (== fallback == today's output).
        logger.warning("data_analyzer enrich LLM unavailable; keeping heuristic profile")
        return profile

    data = outcome.data
    if not isinstance(data, dict):
        return profile
    # Fail-closed sentinel gate (mirrors skeleton_generator + Item A): if the model
    # paraphrased a redaction sentinel («NAME_n») into a pii_type / entity_hint /
    # inferred_vertical, unredact could not restore it. Persisting it would leak a
    # masked identity into the profile (and onward to the UI / session). Drop the
    # enrichment entirely → keep the PII-free deterministic heuristic profile.
    leftover = outcome.leftover_tokens()
    if leftover:
        logger.warning(
            "data_analyzer enrich: %d unrestored redaction tokens; keeping heuristic profile",
            len(leftover),
        )
        return profile
    _merge_enrichment(profile, data)
    return profile


def _enrich_payload(profile: DataProfile) -> dict[str, Any]:
    """Build the structured payload sent (redacted by the gateway) to the model.

    Only column names + dtypes + a FEW sample values are included. The sample values
    are de-identified by the gateway's ``Redactor`` (mask_identity) BEFORE the model
    sees them — a person's name/CCCD/MST is replaced by a «NAME_n»/«CCCD_n» sentinel.
    """
    return {
        "columns": [
            {
                "name": c.name,
                "dtype": c.dtype,
                "samples": list(c.sample_values[:_ENRICH_SAMPLES_PER_COLUMN]),
            }
            for c in profile.columns
        ],
        "entity_hints": list(profile.entity_hints),
    }


def _merge_enrichment(profile: DataProfile, data: dict[str, Any]) -> None:
    """Merge the model's semantics onto the profile — augment-only (see enrich_profile)."""
    by_name = {c.name: c for c in profile.columns}
    existing_pii = {p["column"] for p in profile.pii_candidates}
    existing_fk = {f["column"] for f in profile.fk_candidates}

    for col_out in data.get("columns") or []:
        if not isinstance(col_out, dict):
            continue
        col = by_name.get(col_out.get("name"))
        if col is None:
            continue
        # PII: fill only when the high-confidence regex left it None.
        pii = col_out.get("pii_type")
        if col.pii_type is None and pii and pii != "none":
            col.pii_type = pii
            if col.name not in existing_pii:
                profile.pii_candidates.append({"column": col.name, "pii_type": pii})
                existing_pii.add(col.name)
        # FK: OR (promote only).
        if col_out.get("is_fk_candidate") and not col.is_fk_candidate:
            col.is_fk_candidate = True
            if col.name not in existing_fk:
                profile.fk_candidates.append({"column": col.name, "dtype": col.dtype})
                existing_fk.add(col.name)

    # Entity hints: union, heuristic order first.
    for hint in data.get("entity_hints") or []:
        if isinstance(hint, str) and hint and hint not in profile.entity_hints:
            profile.entity_hints.append(hint)

    # inferred_vertical: LLM-only field (heuristics never set it).
    vertical = data.get("inferred_vertical")
    if isinstance(vertical, str) and vertical and vertical != "unknown":
        profile.inferred_vertical = vertical


def _anthropic_key_configured() -> bool:
    """Whether a real Anthropic API key is configured (same attr LLMService reads).

    Empty ⇒ no real model ⇒ auto-mock so keyless tests stay on the deterministic path.
    """
    from services.api.config import settings
    return bool(getattr(settings, "anthropic_api_key", "") or "")
