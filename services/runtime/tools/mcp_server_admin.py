"""Admin writes on the MCP SERVER rows (spec mcp-enablement R-12: add / edit / disable).

``mcp_catalog_sync`` owns the TOOL source rows (refresh, label override, allow-list);
this module owns the operator-provisioned SERVER row of a tenant (``mcp_servers``):
create one, edit its display name / endpoint / token strategy / timeout, and turn it
on or off. Kept apart so neither file outgrows its size budget (rules §6.2).

Why it matters for governance: ``mcp_policy`` refuses every call to a server whose
row is ``enabled = FALSE`` for that tenant, so "disable" here is the kill-switch the
admin needs — soft (rules §5.3), reversible, audited by the route.

``base_url`` is the egress allow-list of the ``legacy_http`` transport (a workflow
step names a ``server_key``, never a URL). An admin may write it ONLY on the
``gateway`` transport, where the endpoint is the gateway's and this value is
informational (``_check_url``); on ``legacy_http`` it is operator-seeded only, because
that host receives every caller's bearer. Only an absolute ``http(s)`` URL without
credentials is accepted.

An admin-created row carries ``source = 'seed'`` (operator-provisioned): a gateway
refresh never disables it.

ONE post-write hook (spec R-7, IR-1): every admin catalog write — server add / edit /
disable here, refresh / label override / allow-list in ``mcp_catalog_sync`` — runs through
:func:`admin_write`, which commits the write in its own transaction and THEN calls
:func:`after_admin_write`. That hook rewrites the tenant's ``action:mcp:*`` intent examples
(``ai.mcp_tool_examples.refresh_tool_examples_safely``) so chat can route to exactly the
tools the tenant may now use. The hook opens its own connection and never raises: a miss
is a metric + an ERROR log, never a rollback of the admin write it follows.
"""
from __future__ import annotations

import asyncio
import inspect
from typing import Any, Callable
from urllib.parse import urlsplit

from psycopg.types.json import Jsonb

from .mcp_catalog_sync import _SERVER_RE, CatalogError, invalidate_catalog, list_servers
from .mcp_schema_ddl import TABLE_SERVERS, TOKEN_STRATEGIES

_MAX_URL = 500
_MAX_NAME = 120
#: Columns an admin may edit (the route passes only the keys it received).
EDITABLE = ("display_name", "base_url", "token_strategy", "timeout_s", "enabled",
            "credential_headers")
#: The strategy whose servers receive an owner credential in ``credential_headers``.
OWNER_SECRET = "skill_owner_secret"


def _check_url(url: str, *, server_transport: str | None = None) -> str:
    """An admin-entered endpoint. On the ``legacy_http`` transport this host becomes the
    egress allow-list AND receives every caller's bearer (BYOT), so a Portal form must not
    be able to aim it anywhere (SSRF / token exfiltration — review Pass 2): there the
    endpoint is operator-seeded only. The same holds for a server whose own
    ``transport='aegis'`` (spec mcp-aegis-inside R-8): its ``base_url`` IS the dialled
    endpoint and receives the caller's bearer. On the ``gateway`` transport (spec R-3:
    AgentOS knows ONE endpoint) the value is informational and never dialled."""
    from services.api.config_integrations import get_mcp_transport

    if server_transport == "aegis":
        raise CatalogError(
            "base_url_locked",
            "Địa chỉ của máy chủ đi qua aegis do người vận hành khai qua seed, không sửa ở đây.")
    if get_mcp_transport() != "gateway":
        raise CatalogError(
            "base_url_locked",
            "Địa chỉ máy chủ chỉ sửa được khi gọi MCP qua cổng (AGENTOS_MCP_TRANSPORT=gateway); "
            "ở chế độ cũ, địa chỉ do người vận hành khai qua seed.")
    url = (url or "").strip()
    parts = urlsplit(url)
    if (parts.scheme not in ("http", "https") or not parts.hostname
            or parts.username or parts.password or len(url) > _MAX_URL):
        raise CatalogError("invalid_base_url",
                           "Địa chỉ phải là URL http(s) đầy đủ, không kèm tài khoản/mật khẩu.")
    # R-12 (mcp-enabler): no private/loopback/link-local/metadata/IPv4-mapped target,
    # https outside the cluster.
    from .mcp_credentials_url import UnsafeMcpUrl, assert_safe_mcp_base_url

    try:
        return assert_safe_mcp_base_url(url)
    except UnsafeMcpUrl as exc:
        raise CatalogError(exc.code, str(exc)) from exc


def _check(field: str, value: Any, *, server_transport: str | None = None) -> Any:
    if field == "display_name":
        name = str(value or "").strip()
        if not name or len(name) > _MAX_NAME:
            raise CatalogError("invalid_display_name", "Tên hiển thị không được trống (≤120 ký tự).")
        return name
    if field == "base_url":
        return _check_url(value, server_transport=server_transport)
    if field == "token_strategy":
        if value not in TOKEN_STRATEGIES:
            raise CatalogError("invalid_token_strategy", f"Cách xác thực {value!r} không hợp lệ.")
        return value
    if field == "timeout_s":
        if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 300:
            raise CatalogError("invalid_timeout", "Thời gian chờ phải từ 1 đến 300 giây.")
        return value
    if field == "enabled":
        return bool(value)
    if field == "credential_headers":
        return _check_headers(value)
    raise CatalogError("unknown_field", f"Trường {field!r} không sửa được.")


def _check_headers(names: Any) -> dict[str, str]:
    """Admin input = header NAMES; stored as ``{name: "secret"}`` and validated by THE rule
    the hub applies at call time (``mcp_credentials_resolve.check_credential_headers``).
    ``[]`` clears the list (allowed only off ``skill_owner_secret`` — see ``_check_pair``)."""
    from .mcp_credentials_resolve import (
        HEADER_VALUE_SECRET, CredentialUnavailable, check_credential_headers,
    )

    if not isinstance(names, (list, tuple)) or not all(isinstance(n, str) for n in names):
        raise CatalogError("invalid_credential_headers", "Danh sách header phải là tên chữ.")
    spec = {n.strip(): HEADER_VALUE_SECRET for n in names if n.strip()}
    if not spec:
        return {}
    try:
        return check_credential_headers(spec, server_key="")
    except CredentialUnavailable as exc:
        raise CatalogError("invalid_credential_headers", str(exc)) from exc


def _check_pair(strategy: str, headers: dict[str, str]) -> None:
    """A ``skill_owner_secret`` server must name where the owner credential goes."""
    if strategy == OWNER_SECRET and not headers:
        raise CatalogError(
            "credential_headers_required",
            "Máy chủ nhận mã truy cập cá nhân phải khai ít nhất một header nhận mã.")


def _server_view(conn, tenant_id: str, server_key: str) -> dict[str, Any]:
    for s in list_servers(conn, tenant_id=tenant_id):
        if s["server_key"] == server_key:
            return s
    raise CatalogError("unknown_server", f"Không có máy chủ {server_key!r}.")


def create_server(conn, *, tenant_id: str, server_key: str, display_name: str, base_url: str,
                  token_strategy: str, timeout_s: int, actor: str,
                  credential_headers: list[str] | None = None) -> dict[str, Any]:
    """Provision a server row for a tenant. An existing key is refused (never overwritten)."""
    if not _SERVER_RE.match(server_key or ""):
        raise CatalogError("invalid_server_key",
                           "Mã máy chủ: chữ thường, số, gạch ngang; bắt đầu bằng chữ (≤63 ký tự).")
    values = {f: _check(f, v) for f, v in (("display_name", display_name), ("base_url", base_url),
                                          ("token_strategy", token_strategy),
                                          ("timeout_s", timeout_s))}
    headers = _check_headers(credential_headers or [])
    _check_pair(values["token_strategy"], headers)
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO {TABLE_SERVERS} (id, tenant_id, server_key, display_name, base_url, "
            " token_strategy, timeout_s, delegation_level, enabled, source, updated_by, "
            " credential_headers) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, 'L3', TRUE, 'seed', %s, %s) "
            "ON CONFLICT (tenant_id, server_key) DO NOTHING RETURNING server_key",
            (f"mcps_{tenant_id}_{server_key}", tenant_id, server_key, values["display_name"],
             values["base_url"], values["token_strategy"], values["timeout_s"], actor,
             Jsonb(headers)))
        created = cur.fetchone()
    if created is None:
        conn.rollback()
        raise CatalogError("server_exists", f"Máy chủ {server_key!r} đã có cho đơn vị này.")
    conn.commit()
    invalidate_catalog()
    return _server_view(conn, tenant_id, server_key)


def update_server(conn, *, tenant_id: str, server_key: str, changes: dict[str, Any],
                  actor: str) -> dict[str, Any]:
    """Edit / enable / disable one server row. Only the keys in ``changes`` move."""
    if not changes:
        raise CatalogError("nothing_to_change", "Chưa có thay đổi nào.")
    with conn.cursor() as cur:
        cur.execute(f"SELECT transport FROM {TABLE_SERVERS} WHERE tenant_id = %s "
                    "AND server_key = %s", (tenant_id, server_key))
        row = cur.fetchone()
    try:
        values = {f: _check(f, v, server_transport=row["transport"] if row else None)
                  for f, v in changes.items()}
    except CatalogError:
        conn.rollback()  # close the read transaction before the route maps the refusal
        raise
    cols = ", ".join(f"{f} = %s" for f in values)  # f ∈ EDITABLE (checked) — not user text
    with conn.cursor() as cur:
        if "token_strategy" in values or "credential_headers" in values:
            cur.execute(f"SELECT token_strategy, credential_headers FROM {TABLE_SERVERS} "
                        "WHERE tenant_id = %s AND server_key = %s", (tenant_id, server_key))
            current = cur.fetchone() or {}
            _check_pair(values.get("token_strategy", current.get("token_strategy")),
                        values.get("credential_headers",
                                   current.get("credential_headers") or {}))
        params = [Jsonb(v) if f == "credential_headers" else v for f, v in values.items()]
        cur.execute(
            f"UPDATE {TABLE_SERVERS} SET {cols}, updated_at = NOW(), updated_by = %s "
            "WHERE tenant_id = %s AND server_key = %s RETURNING server_key",
            (*params, actor, tenant_id, server_key))
        updated = cur.fetchone()
    if updated is None:
        conn.rollback()
        raise CatalogError("unknown_server", f"Không có máy chủ {server_key!r}.")
    conn.commit()
    invalidate_catalog()
    return _server_view(conn, tenant_id, server_key)


def after_admin_write(*, tenant_id: str, connection: Callable[[], Any]) -> None:
    """Post-write hook of every admin catalog write (degrade-to-resolvable, never raises)."""
    from ..ai.mcp_tool_examples import refresh_tool_examples_safely

    refresh_tool_examples_safely(tenant_id=tenant_id, connection=connection)


async def admin_write(connection: Callable[[], Any], *, tenant_id: str,
                      write: Callable[[Any], Any]) -> Any:
    """Run ONE admin catalog write (``write(conn)``, sync or async) on its own connection,
    then the post-write hook. A refused write (it raises) fires no hook."""
    with connection() as conn:
        result = write(conn)
        if inspect.isawaitable(result):
            result = await result
    await asyncio.to_thread(after_admin_write, tenant_id=tenant_id, connection=connection)
    return result


__all__ = ["EDITABLE", "admin_write", "after_admin_write", "create_server", "update_server"]
