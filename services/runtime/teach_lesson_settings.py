"""Per-tenant lesson budget settings (spec teach-compose-v2 OQ-RF1-1, B 2026-10-23).

Harness component: **Governance** — how much model work one teaching lesson may spend is
tenant DATA an admin sets on ``/admin/settings`` ("Ngân sách bài dạy"), audited on change;
env only SEEDS it (``config_tunables.get_teach_lesson_*``).

Why: a v3 lesson is not throttled by the 30-turns-per-hour chat quota (R-28 — a lesson has
no turn ceiling). Its abuse/cost guard is instead

* ``teach.lesson.token_budget`` — model tokens (input + output, counted at the gateway's one
  door, ``llm_metrics_obs.usage_scope``) one lesson session may spend in one SITTING;
* ``teach.lesson.idle_timeout_min`` — a sitting ends after this many minutes without a lesson
  turn; the next turn starts a new sitting with the whole budget (pause and resume, R-28).

Same contract as ``kb_settings_store`` (typed :class:`SettingDef`, value validated before
any write, a stored row that no longer parses is never served) but scoped per TENANT like
``notify_recipient_policy``: one ``tenant_config`` TEXT row per (tenant, key). An empty row
= no override (the seed applies).
"""
from __future__ import annotations

import logging
from typing import Any

from .admin_settings import SettingDef, SettingValueError, coerce_setting, parse_setting, serialize_setting
from .tenant_config_store import get_value, set_value

logger = logging.getLogger("agentos.runtime.teach_lesson_settings")

TOKEN_BUDGET = "teach.lesson.token_budget"
IDLE_TIMEOUT_MIN = "teach.lesson.idle_timeout_min"


def _seed(name: str):
    def _resolve() -> object:
        from services.api import config_tunables
        return getattr(config_tunables, name)()
    return _resolve


#: Order = the order the admin panel lists them.
LESSON_SETTINGS: tuple[SettingDef, ...] = (
    SettingDef(key=TOKEN_BUDGET, env_key="AGENTOS_TEACH_LESSON_TOKEN_BUDGET", kind="int",
               group="teach_lesson", seed_resolver=_seed("get_teach_lesson_token_budget"),
               minimum=10_000, maximum=1_000_000_000, unit="tokens"),
    SettingDef(key=IDLE_TIMEOUT_MIN, env_key="AGENTOS_TEACH_LESSON_IDLE_TIMEOUT_MIN", kind="int",
               group="teach_lesson", seed_resolver=_seed("get_teach_lesson_idle_timeout_min"),
               minimum=5, maximum=10_080, unit="min"),
)
_BY_KEY: dict[str, SettingDef] = {d.key: d for d in LESSON_SETTINGS}


def get_setting_def(key: str) -> SettingDef | None:
    """The registered definition, or ``None`` — callers MUST refuse an unknown key."""
    return _BY_KEY.get(key)


def _seed_of(defn: SettingDef) -> tuple[object, str]:
    from services.api.config_tunables import env_source
    return defn.seed_resolver(), env_source(defn.env_key)


def describe(store: Any, tenant_id: str, defn: SettingDef) -> dict[str, Any]:
    """One row for the admin API: effective value for ``tenant_id`` + where it came from."""
    seed_value, seed_source = _seed_of(defn)
    raw = get_value(store, tenant_id, defn.key)
    value, source, stored_raw, error = seed_value, seed_source, None, None
    if raw is not None:
        try:
            value, source = parse_setting(defn, raw), "db"
        except SettingValueError as exc:
            source, stored_raw, error = "invalid", raw, str(exc)
    return {"key": defn.key, "env_key": defn.env_key, "group": defn.group, "kind": defn.kind,
            "value": value, "source": source, "seed_value": seed_value, "seed_source": seed_source,
            "read_only": False, "minimum": defn.minimum, "maximum": defn.maximum,
            "min_exclusive": defn.min_exclusive, "choices": [], "max_len": None,
            "unit": defn.unit, "stored_raw": stored_raw, "error": error}


def list_settings(store: Any, tenant_id: str) -> list[dict[str, Any]]:
    return [describe(store, tenant_id, d) for d in LESSON_SETTINGS]


def set_setting(store: Any, tenant_id: str, key: str, value: object) -> tuple[dict, dict]:
    """Validate + store one tenant override; ``value=None`` removes it (the seed applies).
    Returns ``(before, after)`` rows for the audit. Raises ``KeyError`` (unknown key) or
    :class:`SettingValueError` (type/range) — nothing is written then."""
    defn = _BY_KEY.get(key)
    if defn is None:
        raise KeyError(key)
    text = "" if value is None else serialize_setting(defn, coerce_setting(defn, value))
    before = describe(store, tenant_id, defn)
    set_value(store, tenant_id, defn.key, text)
    return before, describe(store, tenant_id, defn)


def effective(store: Any, tenant_id: str, key: str) -> int:
    """The value the lesson guard uses: tenant override → env seed → code default.

    No store / unreadable table ⇒ the seed (a budget read must never fail a turn); a corrupt
    stored row is logged and the seed wins. ``KeyError`` for an unregistered key (code bug)."""
    defn = _BY_KEY[key]
    seed_value = int(defn.seed_resolver())  # type: ignore[call-overload]
    raw = get_value(store, tenant_id, defn.key) if store is not None else None
    if raw is None:
        return seed_value
    try:
        return int(parse_setting(defn, raw))  # type: ignore[call-overload]
    except SettingValueError as exc:
        logger.error("lesson setting %s of %s: stored %r is invalid (%s); using the seed",
                     key, tenant_id, raw, exc)
        return seed_value


__all__ = ["IDLE_TIMEOUT_MIN", "LESSON_SETTINGS", "TOKEN_BUDGET", "describe", "effective",
           "get_setting_def", "list_settings", "set_setting"]
