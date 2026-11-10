"""SSO identity-provider list — platform-level config as DATA (spec v3-sso-login R-8).

The login page shows one "Đăng nhập …" button per ENABLED provider; the BFF only
forwards an ``idp`` that is in this list as ``kc_idp_hint`` (R-3). One list, one owner:
the API (spec OQ-3) — BFF and Cowork read it through ``GET /auth/providers``.

STORAGE (canonical path, no new table): the shared ``tenant_config`` key-value SoT under
the platform sentinel tenant, exactly like ``governance_policy_store`` — one JSON row at
key :data:`_KEY`. ``tenant_config_store`` already gives parameterised SQL, the unified
``sot_cache`` and invalidate-on-write, so an admin change is live on every replica
without a redeploy.

SEED: while no row exists, the effective list is ``AGENTOS_KEYCLOAK_IDP_ALIASES``
(``config_infra.get_keycloak_idp_aliases``, all enabled, ordered as written). The first
admin write materialises that seed plus the change into the row; from then on the env
var is ignored (``source == "db"``).

Entry shape (stored and returned to the admin API)::

    {"alias": str, "label": str, "enabled": bool, "order": int, "tenant_hint": str | None,
     "updated_by": str | None, "updated_at": str | None}

``tenant_hint`` (spec v3-sso-login R-9, #1885) is the company IdP's own tenant code for
that button; the BFF sends it to the IdP as the ``tenantId`` cookie. It is NOT a secret
(anyone pressing the button receives it). Rows saved before R-9 have no such key and
read as ``None`` — backward compatible, no migration.

FAIL-LOUD: a stored row that does not parse into that shape raises
:class:`SsoProviderStoreCorrupt` — never a silently empty or partial login page.
Writes are read-modify-write of one row; two admins saving within the same instant can
lose one edit (last write wins). The audit trail records both.
"""
from __future__ import annotations

import json
import re
from typing import Any

from ._store_base import now_iso
from .governance_policy_store import PLATFORM_TENANT
from .tenant_config_store import get_value, set_value

_KEY = "auth.sso_providers"
_FIELDS = ("alias", "label", "enabled", "order", "tenant_hint", "updated_by", "updated_at")
#: Keys a row written before R-9 may lack; read as ``None``.
_OPTIONAL_FIELDS = frozenset({"tenant_hint"})
#: Bounds shared with the admin API body validation.
LABEL_MAX = 80
ORDER_MAX = 1000
#: A tenant code becomes a cookie VALUE on the BFF: no ``;`` ``=`` ``,`` or whitespace may
#: get in (cookie-attribute injection). GUIDs and plain codes fit. Mirrored by the BFF
#: (``authProviders.ts``) and the contract (``TenantHint``).
TENANT_HINT_PATTERN = r"^[A-Za-z0-9-]{1,64}$"
_TENANT_HINT_RE = re.compile(TENANT_HINT_PATTERN)


class SsoProviderStoreCorrupt(RuntimeError):
    """The stored provider row is not a list of well-formed entries."""


class SsoProviderExists(ValueError):
    """Create of an alias that is already in the list."""


class SsoProviderNotFound(LookupError):
    """Update of an alias that is not in the list."""


def _alias_re() -> re.Pattern[str]:
    from services.api.config_infra import IDP_ALIAS_PATTERN
    return re.compile(IDP_ALIAS_PATTERN)


def _seed() -> list[dict[str, Any]]:
    from services.api.config_infra import get_keycloak_idp_aliases
    return [
        {"alias": p["alias"], "label": p["label"], "enabled": True, "order": i,
         "tenant_hint": None, "updated_by": None, "updated_at": None}
        for i, p in enumerate(get_keycloak_idp_aliases())
    ]


def valid_tenant_hint(value: Any) -> bool:
    """``None`` (no cookie) or a code matching :data:`TENANT_HINT_PATTERN`."""
    return value is None or (isinstance(value, str) and bool(_TENANT_HINT_RE.fullmatch(value)))


def _valid_entry(e: Any) -> bool:
    return (
        isinstance(e, dict) and set(_FIELDS) - _OPTIONAL_FIELDS <= set(e) <= set(_FIELDS)
        and valid_tenant_hint(e.get("tenant_hint"))
        and isinstance(e["alias"], str) and bool(_alias_re().match(e["alias"]))
        and isinstance(e["label"], str) and 0 < len(e["label"].strip()) <= LABEL_MAX
        and isinstance(e["enabled"], bool)
        and isinstance(e["order"], int) and not isinstance(e["order"], bool)
        and 0 <= e["order"] <= ORDER_MAX
        and (e["updated_by"] is None or isinstance(e["updated_by"], str))
        and (e["updated_at"] is None or isinstance(e["updated_at"], str))
    )


def _parse_row(raw: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise SsoProviderStoreCorrupt(f"{_KEY} is not valid JSON: {exc}") from None
    if not isinstance(data, list) or not all(_valid_entry(e) for e in data):
        raise SsoProviderStoreCorrupt(f"{_KEY} holds a malformed provider entry")
    aliases = [e["alias"] for e in data]
    if len(aliases) != len(set(aliases)):
        raise SsoProviderStoreCorrupt(f"{_KEY} holds a duplicate alias")
    return [{**e, "tenant_hint": e.get("tenant_hint")} for e in data]


def _sorted(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(entries, key=lambda e: (e["order"], e["alias"]))


def list_providers(store: Any) -> tuple[list[dict[str, Any]], str]:
    """Every provider (enabled or not), ordered, plus where the list came from:
    ``"db"`` (an admin saved it) or ``"env"`` (seed, nothing saved yet)."""
    raw = get_value(store, PLATFORM_TENANT, _KEY)
    if raw is None:
        return _sorted(_seed()), "env"
    return _sorted(_parse_row(raw)), "db"


def enabled_providers(store: Any) -> list[dict[str, str]]:
    """The PUBLIC projection for ``GET /auth/providers``: enabled entries only, ordered,
    reduced to ``{alias, label}``. The ``is True`` check is the guard that a disabled
    (or not-strictly-boolean) entry can never reach the login page."""
    entries, _ = list_providers(store)
    return [{"alias": e["alias"], "label": e["label"]}
            for e in entries if e.get("enabled") is True]


def enabled_tenant_hints(store: Any) -> dict[str, str]:
    """``{alias: tenant_hint}`` for ENABLED providers that carry one (R-9) — the public
    ``GET /auth/providers.tenant_hints`` the BFF turns into the ``tenantId`` cookie."""
    entries, _ = list_providers(store)
    return {e["alias"]: e["tenant_hint"] for e in entries
            if e.get("enabled") is True and e.get("tenant_hint") is not None}


def _save(store: Any, entries: list[dict[str, Any]]) -> None:
    set_value(store, PLATFORM_TENANT, _KEY,
              json.dumps(_sorted(entries), ensure_ascii=False, separators=(",", ":")))


def create_provider(store: Any, *, alias: str, label: str, enabled: bool, order: int | None,
                    actor: str, tenant_hint: str | None = None) -> dict[str, Any]:
    """Append one provider (``order`` defaults to after the last one). Raises
    :class:`SsoProviderExists` when the alias is already listed."""
    entries, _ = list_providers(store)
    if any(e["alias"] == alias for e in entries):
        raise SsoProviderExists(alias)
    if order is None:
        order = min(ORDER_MAX, max((e["order"] for e in entries), default=-1) + 1)
    if not valid_tenant_hint(tenant_hint):
        raise ValueError("tenant_hint does not match TENANT_HINT_PATTERN")
    entry = {"alias": alias, "label": label.strip(), "enabled": bool(enabled),
             "order": int(order), "tenant_hint": tenant_hint,
             "updated_by": actor, "updated_at": now_iso()}
    _save(store, [*entries, entry])
    return entry


def get_provider(store: Any, alias: str) -> dict[str, Any] | None:
    entries, _ = list_providers(store)
    return next((e for e in entries if e["alias"] == alias), None)


#: ``update_provider(tenant_hint=KEEP)`` — leave the code as is (``None`` CLEARS it).
KEEP: Any = object()


def update_provider(store: Any, alias: str, *, actor: str, label: str | None = None,
                    enabled: bool | None = None, order: int | None = None,
                    tenant_hint: Any = KEEP) -> dict[str, Any]:
    """Patch ``label`` / ``enabled`` / ``order`` of one provider (``None`` = keep) and
    ``tenant_hint`` (:data:`KEEP` = keep, ``None`` = clear). The alias itself is
    immutable. Raises :class:`SsoProviderNotFound`."""
    if tenant_hint is not KEEP and not valid_tenant_hint(tenant_hint):
        raise ValueError("tenant_hint does not match TENANT_HINT_PATTERN")
    entries, _ = list_providers(store)
    current = next((e for e in entries if e["alias"] == alias), None)
    if current is None:
        raise SsoProviderNotFound(alias)
    updated = dict(current)
    if label is not None:
        updated["label"] = label.strip()
    if enabled is not None:
        updated["enabled"] = bool(enabled)
    if order is not None:
        updated["order"] = int(order)
    if tenant_hint is not KEEP:
        updated["tenant_hint"] = tenant_hint
    updated["updated_by"] = actor
    updated["updated_at"] = now_iso()
    _save(store, [updated if e["alias"] == alias else e for e in entries])
    return updated
