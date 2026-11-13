"""Tests for worker type locale/i18n (G9 — AI-native workflow creation)."""
import pytest

from services.runtime.skill_types import list_skill_types
from services.runtime.skill_types.locale import (
    get_localized_name,
    set_locale_names,
    list_localized,
    _LOCALE_NAMES,
)


class TestLocalePopulation:
    def test_all_registered_types_have_en_vi(self):
        """Every registered worker type must have both EN and VI display names."""
        all_types = list_skill_types()
        assert len(all_types) > 0, "No worker types registered"
        localized = list_localized("en")
        for t in all_types:
            tid = t["type_id"]
            assert tid in localized, f"Type '{tid}' missing from locale registry"
            en = get_localized_name(tid, "en")
            vi = get_localized_name(tid, "vi")
            assert en, f"Type '{tid}' has empty EN name"
            assert vi, f"Type '{tid}' has empty VI name"


class TestGetLocalizedName:
    def test_vi_returns_vietnamese_for_skill_types(self):
        """At least 5 types return distinct Vietnamese names."""
        vn_types = ["fetch", "reconcile", "approval", "transform", "detect"]
        for tid in vn_types:
            name = get_localized_name(tid, "vi")
            assert name, f"Empty VI name for {tid}"
            # Vietnamese names should contain Vietnamese chars or "Nhân viên"
            assert "Nhân viên" in name or any(
                c in name for c in "ạảãàáăắằẳẵặâấầẩẫậ"
            ), f"'{name}' doesn't look Vietnamese for {tid}"

    def test_unknown_locale_falls_back_to_en(self):
        """Unknown locale should fall back to English."""
        en_name = get_localized_name("fetch", "en")
        fallback = get_localized_name("fetch", "ja")
        assert fallback == en_name

    def test_unknown_type_raises(self):
        with pytest.raises(KeyError):
            get_localized_name("nonexistent_type_xyz", "en")


class TestSetLocaleNames:
    def test_override_existing(self):
        set_locale_names("fetch", {"fr": "Worker de récupération"})
        assert get_localized_name("fetch", "fr") == "Worker de récupération"

    def test_set_new_locale(self):
        set_locale_names("reconcile", {"ja": "照合エージェント"})
        assert get_localized_name("reconcile", "ja") == "照合エージェント"
