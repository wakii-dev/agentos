"""Localized display names for skill types (EN + VI).

Part of AI-native workflow creation (G9). Provides i18n display names
for all registered skill types, with Vietnamese translations for
finance-domain skill_types.
"""
from __future__ import annotations

from services.runtime.skill_types import _SKILL_TYPES

# ── i18n store: type_id -> {locale: display_name} ────────────────────────────

_LOCALE_NAMES: dict[str, dict[str, str]] = {}

# Vietnamese translations for PRD skill_types
_VI_NAMES: dict[str, str] = {
    "fetch": "Nhân viên Lấy dữ liệu",
    "transform": "Nhân viên Chuẩn hoá dữ liệu",
    "reconcile": "Nhân viên Đối soát",
    "detect": "Nhân viên Phát hiện bất thường",
    "report": "Nhân viên Xuất báo cáo",
    "approval": "Nhân viên Phê duyệt",
    "action": "Nhân viên Hành động",
    "mapping": "Nhân viên Ánh xạ cột",
    "notify": "Nhân viên Thông báo",
    "narrative": "Nhân viên Tường thuật AI",
    "sentinel": "Nhân viên Giám sát",
    "evaluator": "Nhân viên Đánh giá",
}


def _ensure_populated() -> None:
    """Auto-populate locale names from registry if not yet done."""
    if _LOCALE_NAMES:
        return
    for type_id, info in _SKILL_TYPES.items():
        en_name = info["display_name"]
        vi_name = _VI_NAMES.get(type_id, en_name)
        _LOCALE_NAMES[type_id] = {"en": en_name, "vi": vi_name}


def get_localized_name(type_id: str, locale: str = "en") -> str:
    """Get display name for a type in the given locale. Falls back to 'en'."""
    _ensure_populated()
    names = _LOCALE_NAMES.get(type_id)
    if names is None:
        raise KeyError(f"Skill type '{type_id}' not registered for locale lookup")
    return names.get(locale, names["en"])


def set_locale_names(type_id: str, names: dict[str, str]) -> None:
    """Set/override locale display names for a type."""
    _ensure_populated()
    if type_id not in _LOCALE_NAMES:
        _LOCALE_NAMES[type_id] = {}
    _LOCALE_NAMES[type_id].update(names)


def list_localized(locale: str = "en") -> dict[str, str]:
    """Return {type_id: display_name} for all types in given locale."""
    _ensure_populated()
    return {tid: get_localized_name(tid, locale) for tid in _LOCALE_NAMES}
