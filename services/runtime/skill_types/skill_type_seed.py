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
single code source / fail-safe). A skill_type with no explicit EN label falls back
to its VN ``display_name`` so a label is NEVER empty.
"""
from __future__ import annotations

# English (Tổ/Team) display labels per skill_type type_id — R-7 bilingual label.
# The registry's ``display_name`` is VN; this is its English counterpart. Any
# skill_type absent here falls back to its VN label (never empty).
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
}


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
