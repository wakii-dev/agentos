"""Lazy tenant flag overrides + a lazy ``settings`` handle shared by config resolvers.

Leaf module: it imports nothing from ``services.api`` at module load, so every
``config_*`` sub-module can depend on it without re-entering ``config.py``.
"""
from __future__ import annotations

from typing import Any


class _LazySettings:
    """Attribute-forwarding handle to ``services.api.config.settings``.

    ``config.py`` re-exports ``config_flags`` / ``config_flags_extra`` /
    ``config_tunables`` through late imports at its END, and those modules used to do
    ``from .config import settings`` at THEIR top. That was only safe when ``config``
    was imported first: a caller importing a sub-module directly (``worker.py``,
    ``db_pool.py``, ``knowledge/*`` import ``config_flags_extra``) re-entered
    ``config`` → its late import → the still half-initialised sub-module →
    ``ImportError: cannot import name …``. Resolving ``settings`` at attribute
    ACCESS (call time) removes the import-time edge, so the import order no longer
    matters. ``getattr(settings, name, default)`` keeps working (a missing field
    raises ``AttributeError`` from the real object).
    """

    __slots__ = ()

    def __getattr__(self, name: str) -> Any:
        from .config import settings as _settings

        return getattr(_settings, name)


settings: Any = _LazySettings()

def _tenant_str_override(key: str, tenant_id: str) -> str | None:
    """Return a per-tenant STRING override for ``key`` from ``tenant_config``, or
    ``None`` when the tenant has no override set (fall through to env/default).

    The string sibling of :func:`_tenant_flag_override` for enum-valued settings
    (e.g. ``analyzer.mode``). Lazy-imports the store so config.py pulls in no DB layer
    at import; any error resolving the store / reading the value is treated as "no
    override" (fail-open to env/default — a flag must never fail a deploy because the
    config table is briefly unreachable)."""
    try:
        from services.api.app import get_store
        from services.runtime.tenant_config_store import get_value

        raw = get_value(get_store(), tenant_id, key)
    except Exception:  # noqa: BLE001 - fail-open to env/default; flag is best-effort
        return None
    return raw if isinstance(raw, str) and raw.strip() else None


def _tenant_flag_override(key: str, tenant_id: str) -> bool | None:
    """Return a per-tenant boolean override for ``key`` from ``tenant_config``, or
    ``None`` when the tenant has no override set (fall through to env/default).

    Lazy-imports the store + tenant_config_store so config.py imports no DB layer
    at module load (auth.py → config.py must stay DB-free). Any error resolving the
    store or reading the value is treated as "no override" — the flag must never
    fail a deploy because the config table is briefly unreachable."""
    try:
        from services.api.app import get_store
        from services.runtime.tenant_config_store import get_value
        from services.runtime.admin_flags import parse_bool

        raw = get_value(get_store(), tenant_id, key)
    except Exception:  # noqa: BLE001 - fail-open to env/default; flag is best-effort
        return None
    if raw is None:
        return None
    return parse_bool(raw)


def _legacy_flag_override(legacy_key: str, key: str, tenant_id: str) -> bool | None:
    """The override stored under a RENAMED flag's old ``legacy_key``, read only when the
    registry ``key`` has none. Logged, so a tenant still relying on the old row is
    visible until it is re-saved under ``key`` from the admin page (TD-0619)."""
    value = _tenant_flag_override(legacy_key, tenant_id)
    if value is not None:
        import logging

        logging.getLogger("agentos.config").warning(
            "flag override read from legacy key %s (registry key %s) tenant=%s",
            legacy_key, key, tenant_id)
    return value
