"""Editable display labels for the skill_type CATEGORY (the "Phòng"/Department level).

Spec ``intake-opchain-ux`` R-7: the org hierarchy is **Phòng (Department / category)
→ Tổ (Team / skill_type) → Nhân viên (Employee / persona)**. The skill_type (Tổ)
label is already editable metadata (``skill_type_store.py`` SoT + admin PUT); the
CATEGORY (Phòng) level had only the bare ``id`` tuple (``CATEGORIES`` in
``skill_types/__init__.py``) with NO display label. This module closes that gap by
making the category a first-class label SoT, mirroring the skill_type label:

  * The STRUCTURE — which category ids exist — stays code (``CATEGORIES``), validated.
  * The DISPLAY LABEL (``label_vi`` / ``label_en``) is editable metadata so the wording
    can be renamed without a code build (the FE reads it; an admin SoT/i18n edit
    re-words it).

This module is the in-code SEED + fail-safe SoT (id → {label_vi, label_en}). The
getter :func:`get_category_label` resolves a localized label and is FAIL-SAFE: an
unknown category id, or a locale with no translation, falls back gracefully (to the
id itself in the worst case) so a missing label NEVER crashes a build or a render.
"""
from __future__ import annotations

from . import CATEGORIES

# ── Category label SoT: category_id -> {label_vi, label_en} ───────────────────
# Keys MUST be a subset of ``CATEGORIES`` (validated below at import — a new
# category with no label crashes import rather than drifting in unlabelled, the
# same fail-closed discipline as the R-9/R-10 facet completeness check).
_CATEGORY_LABELS: dict[str, dict[str, str]] = {
    "ingest":    {"label_vi": "Thu thập",      "label_en": "Ingest"},
    "transform": {"label_vi": "Chuẩn hoá",     "label_en": "Transform"},
    "assess":    {"label_vi": "Đánh giá",      "label_en": "Assess"},
    "decide":    {"label_vi": "Quyết định",    "label_en": "Decide"},
    "output":    {"label_vi": "Kết xuất",      "label_en": "Output"},
    "govern":    {"label_vi": "Kiểm soát",     "label_en": "Govern"},
    "monitor":   {"label_vi": "Giám sát",      "label_en": "Monitor"},
}

#: locale -> the label key in a category-label row. Unknown locale → English.
_LOCALE_KEY: dict[str, str] = {"vi": "label_vi", "en": "label_en"}
_DEFAULT_LOCALE = "en"


def get_category_label(category_id: str, locale: str = "vi") -> str:
    """Return the display label for a skill_type category in ``locale``.

    FAIL-SAFE — a label is a display affordance, never a hard contract:
      * unknown ``category_id``                → the id itself (never raises).
      * known id but missing the locale label  → the EN label, then the id.
      * unknown ``locale``                     → the EN label.

    ``locale`` defaults to ``"vi"`` (the product's primary UI language). Pass
    ``"en"`` for the English label.
    """
    row = _CATEGORY_LABELS.get(category_id)
    if row is None:
        # Unknown category — degrade to the id so a render never breaks.
        return category_id
    key = _LOCALE_KEY.get(locale, _LOCALE_KEY[_DEFAULT_LOCALE])
    return row.get(key) or row.get(_LOCALE_KEY[_DEFAULT_LOCALE]) or category_id


def get_category_meta(category_id: str) -> dict[str, str] | None:
    """Return the full ``{label_vi, label_en}`` row for a category, or None."""
    row = _CATEGORY_LABELS.get(category_id)
    return dict(row) if row is not None else None


def list_category_labels() -> list[dict[str, str]]:
    """List every category with its labels: ``[{id, label_vi, label_en}, …]``.

    Order follows the canonical ``CATEGORIES`` tuple (pipeline-stage order), so the
    FE palette / org-chart can render the Phòng list in a stable, meaningful order.
    """
    return [
        {"id": cid, **_CATEGORY_LABELS[cid]}
        for cid in CATEGORIES
        if cid in _CATEGORY_LABELS
    ]


def _assert_complete() -> None:
    """Fail-closed: every code-declared category MUST carry a label (no silent gap).

    A new category added to ``CATEGORIES`` without a label crashes import here —
    the same discipline as the R-9/R-10 facet completeness check in ``__init__``.
    """
    missing = [
        cid for cid in CATEGORIES
        if cid not in _CATEGORY_LABELS
        or not _CATEGORY_LABELS[cid].get("label_vi")
        or not _CATEGORY_LABELS[cid].get("label_en")
    ]
    if missing:
        raise RuntimeError(
            f"skill_type categories missing display labels (label_vi/label_en): {sorted(missing)}")
    unknown = [cid for cid in _CATEGORY_LABELS if cid not in CATEGORIES]
    if unknown:
        raise RuntimeError(
            f"category labels for unknown category ids (not in CATEGORIES): {sorted(unknown)}")


_assert_complete()
