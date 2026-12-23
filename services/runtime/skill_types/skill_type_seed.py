"""SkillType-metadata seed source (sot-closeout A1, §5 — aggressive migrate).

The base worker skill_types' editable METADATA (display label,
delegation_level, default_tools) is the single code source seeded into the
``skill_types`` table AND used as the fail-safe fallback. The skill_type
SEMANTICS (the ``config_schema`` used to validate / render a worker's config form,
the input/output schemas, the DelegationLevel enum itself) STAY in code — only the
admin-tunable metadata is DB-backed.

This module materialises the metadata from the live ``skill_types`` registry (the
base types registered at import in ``skill_types/__init__.py``) so the seed can
never drift from what the code registers (single source).

The registry's ``display_name`` is the VIETNAMESE label (the product's primary UI
language) → seeded as ``label`` (the VN SoT, already editable via admin PUT). Spec
``intake-opchain-ux`` R-7 adds a bilingual ``label_en`` so the skill_type (Tổ/Team)
has an English display label too; the EN labels live in ``_EN_LABELS`` here (the
single code source). Every code-registered skill_type MUST have one
(:func:`require_en_labels`, fail-closed at import, #1620); only a DB-persisted
(proposal-approved) type falls back to its VN label when it carries no ``label_en``.
"""
from __future__ import annotations

# English (Tổ/Team) display labels per skill_type type_id — R-7 bilingual label.
# The registry's ``display_name`` is VN; this is its English counterpart. EVERY
# code-registered skill_type MUST have an entry: ``skill_types._apply_en_labels``
# raises at import otherwise (#1620 — a missing entry used to fall back to the VN
# label silently, so the EN Portal showed Vietnamese). The VN fallback below only
# covers DB-persisted (proposal-approved) types, which carry their own ``label_en``.
_EN_LABELS: dict[str, str] = {
    "form_upload": "Receive file from user",
    "fetch": "Collect data",
    "detect": "Detect anomalies",
    "mapping": "Map columns",
    "narrative": "AI narrative",
    "extractor": "Structured extraction",
    "reconcile": "Reconcile",
    "approval": "Approval",
    "transform": "Normalize data",
    "report": "Export report",
    "action": "Action",
    "notify": "Notify",
    "sentinel": "Continuous monitoring",
    "evaluator": "Quality evaluation",
    "db_insert": "Save to database",
    "dataset_source": "Read period dataset",
    "dataset_sink": "Save to period dataset",
}


def require_en_labels(type_ids) -> dict[str, str]:
    """``{type_id: EN label}`` for every id in ``type_ids`` (the code registry at import).

    Raises ``RuntimeError`` naming every id without a non-empty ``_EN_LABELS`` entry:
    a silent VN fallback is exactly how ``dataset_source``/``dataset_sink``/``db_insert``
    reached the EN Portal in Vietnamese (#1620)."""
    missing = sorted(t for t in type_ids if not _EN_LABELS.get(t))
    if missing:
        raise RuntimeError(
            f"skill types missing an EN label in skill_type_seed._EN_LABELS: {missing}")
    return {t: _EN_LABELS[t] for t in type_ids}


def skill_type_seed_rows() -> list[dict]:
    """Return the base skill_types' metadata rows from the live registry.

    ``delegation_level`` is stored as its integer value (the ``DelegationLevel``
    IntEnum's numeric L0–L5). ``default_tools`` is the inherited MCP tool
    allow-list. ``label`` is the VN display name; ``label_en`` is the English
    counterpart (R-7), falling back to the VN label when no EN label is declared.
    Only the metadata columns are projected; ``config_schema`` / input/output
    schemas are NOT — they stay code."""
    from . import list_skill_types

    rows: list[dict] = []
    for t in list_skill_types():
        type_id = t["type_id"]
        label_vi = t.get("display_name", "")
        rows.append({
            "type_id": type_id,
            "label": label_vi,
            "label_en": _EN_LABELS.get(type_id) or label_vi,
            "delegation_level": int(t["delegation_level"]),
            "default_tools": list(t.get("default_tools") or []),
            "enabled": True,
        })
    return sorted(rows, key=lambda r: r["type_id"])
