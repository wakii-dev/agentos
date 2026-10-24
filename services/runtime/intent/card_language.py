"""``intent.card_language_mode`` as an admin-editable, audited tenant setting (T-19b).

Harness component: **Context** — which reviewed text of a capability card the decision
tier (Stage B) reads. Per the platform rule "every configurable value has a Portal admin
UI backed by the DB + audit; env only seeds", the value is a per-tenant ``tenant_config``
row written ONLY through :func:`set_setting` (typed :class:`SettingDef`, enum, validated
before any write) — the same contract and row shape as ``teach_lesson_settings``, so the
admin panel reuses ``KbSettingRow``. There is no env seed: the code default
(:data:`.config.DEFAULT_CARD_LANGUAGE_MODE`) applies until an admin sets a value.

The READ side used per turn is :func:`.config.load` (``IntentSettings.card_language_mode``,
the one reader of intent tunables); a stored value that is not a mode is refused loudly
there. This module is the WRITE side + the admin view.
"""
from __future__ import annotations

from typing import Any

from ..admin_settings import (
    SettingDef, SettingValueError, coerce_setting, parse_setting, serialize_setting,
)
from ..tenant_config_store import get_value, set_value
from .config import DEFAULT_CARD_LANGUAGE_MODE, KEY_CARD_LANGUAGE_MODE, card_language_modes

CARD_LANGUAGE_SETTING = SettingDef(
    key=KEY_CARD_LANGUAGE_MODE, env_key="", kind="enum", group="intent",
    seed_resolver=lambda: DEFAULT_CARD_LANGUAGE_MODE, choices=card_language_modes())
INTENT_SETTINGS: tuple[SettingDef, ...] = (CARD_LANGUAGE_SETTING,)
_BY_KEY: dict[str, SettingDef] = {d.key: d for d in INTENT_SETTINGS}


def describe(store: Any, tenant_id: str, defn: SettingDef) -> dict[str, Any]:
    """One admin row (same shape as ``teach_lesson_settings.describe``)."""
    seed_value = defn.seed_resolver()
    raw = get_value(store, tenant_id, defn.key)
    value, source, stored_raw, error = seed_value, "default", None, None
    if raw is not None:
        try:
            value, source = parse_setting(defn, raw), "db"
        except SettingValueError as exc:
            source, stored_raw, error = "invalid", raw, str(exc)
    return {"key": defn.key, "env_key": defn.env_key, "group": defn.group, "kind": defn.kind,
            "value": value, "source": source, "seed_value": seed_value,
            "seed_source": "default", "read_only": False, "minimum": None, "maximum": None,
            "min_exclusive": False, "choices": list(defn.choices), "max_len": None,
            "unit": defn.unit, "stored_raw": stored_raw, "error": error}


def list_settings(store: Any, tenant_id: str) -> list[dict[str, Any]]:
    return [describe(store, tenant_id, d) for d in INTENT_SETTINGS]


def set_setting(store: Any, tenant_id: str, key: str, value: object) -> tuple[dict, dict]:
    """Validate + store one tenant override; ``value=None`` removes it (default applies).
    Returns ``(before, after)`` for the audit event. ``KeyError`` (unknown key) or
    :class:`SettingValueError` (not a mode) — nothing is written then."""
    defn = _BY_KEY.get(key)
    if defn is None:
        raise KeyError(key)
    text = "" if value is None else serialize_setting(defn, coerce_setting(defn, value))
    before = describe(store, tenant_id, defn)
    set_value(store, tenant_id, defn.key, text)
    return before, describe(store, tenant_id, defn)


__all__ = ["CARD_LANGUAGE_SETTING", "INTENT_SETTINGS", "describe", "list_settings",
           "set_setting"]
