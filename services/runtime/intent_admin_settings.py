"""Admin view of the per-tenant intent-routing settings ("Định tuyến ý định" panel on
``/admin/settings``, TD-1964 / IR-R2b-1).

Harness component: **Governance** (the human sets the router's thresholds as audited DATA)
over **Context** (which card text the decision tier reads). Settings, both per-tenant
``tenant_config`` rows read per turn by :func:`services.runtime.intent.config.load`:

* ``intent.card_language_mode`` — owned by :mod:`services.runtime.intent.card_language`
  (enum, validated there); this module DELEGATES its row and its write to that module, so
  the setting keeps one owner.
* ``intent.effectful_margin`` — how far a run-starting label must beat the best
  non-effectful candidate before the router runs it instead of asking. Typed float, range
  validated here (same :class:`SettingDef` contract as ``teach_lesson_settings``); there
  is no env seed — the code default :data:`.intent.config.DEFAULT_EFFECTFUL_MARGIN` applies
  until an admin sets a value.

Write = validate first, nothing stored on a bad value (``KeyError`` / ``SettingValueError``);
the API route adds auth + audit.
"""
from __future__ import annotations

from typing import Any

from .admin_settings import (
    SettingDef, SettingValueError, coerce_setting, parse_setting, serialize_setting,
)
from .intent import card_language
from .intent.config import (
    DEFAULT_DECISION_ENABLED, DEFAULT_EFFECTFUL_MARGIN, DEFAULT_SLOT_MODEL_FILL,
    KEY_DECISION_ENABLED, KEY_EFFECTFUL_MARGIN, KEY_SLOT_MODEL_FILL,
)
from .tenant_config_store import get_value, set_value

#: Bounds of ``intent.effectful_margin`` on the router's balanced score (0..1). ``0`` =
#: no extra margin (an effectful label routes whenever it is on top); 0.5 is already
#: "always ask" in practice, so anything above it is a typo, not a policy.
EFFECTFUL_MARGIN_MIN = 0.0
EFFECTFUL_MARGIN_MAX = 0.5

EFFECTFUL_MARGIN_SETTING = SettingDef(
    key=KEY_EFFECTFUL_MARGIN, env_key="", kind="float", group="intent",
    seed_resolver=lambda: DEFAULT_EFFECTFUL_MARGIN,
    minimum=EFFECTFUL_MARGIN_MIN, maximum=EFFECTFUL_MARGIN_MAX)

#: ``intent.decision_enabled`` (spec R-11 / T-21, ADR-0094): Stage B (the decision model)
#: is consulted for this tenant. Default off; turned on only after a candidate passed the
#: bake-off selection gate — the admin row is the switch, the bake-off report the evidence.
DECISION_ENABLED_SETTING = SettingDef(
    key=KEY_DECISION_ENABLED, env_key="", kind="bool", group="intent",
    seed_resolver=lambda: DEFAULT_DECISION_ENABLED)

#: ``intent.slot_model_fill`` (spec R-9 / T-11, IR-7): the light tier may propose a value
#: for a string/enum/number input the deterministic pass left empty (checked + grounded).
SLOT_MODEL_FILL_SETTING = SettingDef(
    key=KEY_SLOT_MODEL_FILL, env_key="", kind="bool", group="intent",
    seed_resolver=lambda: DEFAULT_SLOT_MODEL_FILL)

#: Settings this module owns itself (``card_language`` rows come from their owner).
_OWN: dict[str, SettingDef] = {d.key: d for d in (
    EFFECTFUL_MARGIN_SETTING, DECISION_ENABLED_SETTING, SLOT_MODEL_FILL_SETTING)}
_DELEGATED = frozenset(d.key for d in card_language.INTENT_SETTINGS)


def _describe(store: Any, tenant_id: str, defn: SettingDef) -> dict[str, Any]:
    """One admin row — the shape ``card_language.describe`` / ``teach_lesson_settings``
    return (``KbSetting`` on the Portal)."""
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
            "seed_source": "default", "read_only": False, "minimum": defn.minimum,
            "maximum": defn.maximum, "min_exclusive": defn.min_exclusive,
            "choices": list(defn.choices), "max_len": None, "unit": defn.unit,
            "stored_raw": stored_raw, "error": error}


def list_settings(store: Any, tenant_id: str) -> list[dict[str, Any]]:
    """Every intent-routing setting of ``tenant_id`` with value + source."""
    return [*card_language.list_settings(store, tenant_id),
            *(_describe(store, tenant_id, d) for d in _OWN.values())]


def set_setting(store: Any, tenant_id: str, key: str, value: object) -> tuple[dict, dict]:
    """Validate + store one override (``value=None`` removes it). Returns
    ``(before, after)`` rows for the audit. ``KeyError`` = unknown key;
    :class:`SettingValueError` = wrong type / out of range. Nothing is written then."""
    if key in _DELEGATED:
        return card_language.set_setting(store, tenant_id, key, value)
    defn = _OWN.get(key)
    if defn is None:
        raise KeyError(key)
    text = "" if value is None else serialize_setting(defn, coerce_setting(defn, value))
    before = _describe(store, tenant_id, defn)
    set_value(store, tenant_id, defn.key, text)
    return before, _describe(store, tenant_id, defn)


__all__ = ["DECISION_ENABLED_SETTING", "SLOT_MODEL_FILL_SETTING", "EFFECTFUL_MARGIN_MAX", "EFFECTFUL_MARGIN_MIN", "EFFECTFUL_MARGIN_SETTING",
           "list_settings", "set_setting"]
