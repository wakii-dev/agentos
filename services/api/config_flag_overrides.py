"""Lazy tenant flag overrides shared by config resolvers."""
from __future__ import annotations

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
