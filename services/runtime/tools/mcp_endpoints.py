"""MCP endpoint registry per FRT environment — read, write, resolve, render (B 2026-10-25).

Harness component (rules.md §0): **Tool** + **Security** + **Governance**. FRT runs three
environments (``ci`` / ``uat`` / ``prod``); kind calls the CI systems. Each registered
system (``server_key``) has one row per environment here (DDL: ``mcp_endpoints_ddl``).

THE RULES (one place, used by the admin route AND the workbook importer)
=======================================================================
* The deployment's environment comes from ONE setting,
  ``config_integrations.get_platform_environment()`` — missing ⇒ raise, no default.
* Active endpoint of a server = its row for that environment (:func:`resolve_active`);
  a row with ``cross_env_of`` borrows that environment's URL + auth (one hop, the target
  must have its own URL). ``planned`` rows are never active.
* A URL only ever comes from an operator (Portal ``mcp.admin``) or the B workbook
  (``scripts/import_mcp_endpoints.py``) — never from a pack — and passes the R-12 guard
  ``assert_safe_mcp_base_url`` on write AND again on resolve.
* Free-text cells (test account NAME, notes, rate limit) refuse anything shaped like a
  credential (``secret_patterns``); the test account is a name, never ``user:password``.
* ``credential_headers`` are header NAMES checked by the hub's ONE rule
  (``mcp_credentials_resolve.check_credential_headers``).
* Changing where/how a verified row calls (URL, auth, headers, borrow) demotes it to
  ``ready`` — verification is re-earned (swap checklist T-9 / OQ-1).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import urlsplit

from .mcp_endpoints_ddl import AUTH_METHODS, ENVIRONMENTS, STATUSES, TABLE_ENDPOINTS

#: Fields an operator/importer writes (everything else is derived).
EDITABLE: tuple[str, ...] = ("base_url", "auth_method", "credential_headers", "gateway_target",
                             "test_account", "rate_limit", "notes", "cross_env_of", "status")
#: A change of any of these on a ``verified`` row demotes it to ``ready``.
MATERIAL: frozenset[str] = frozenset({"base_url", "auth_method", "credential_headers",
                                      "cross_env_of"})
_FREE_TEXT_MAX = {"test_account": 120, "rate_limit": 120, "notes": 1000}
#: A test account is a login NAME (``svc.agentos``, ``agentos@frt.vn``) — no ``:``, no space.
_ACCOUNT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,119}$")
#: agentgateway target names: no ``_`` (its prefix separator), lowercase kebab.
_TARGET_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_SERVER_KEY = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


class EndpointRefused(ValueError):
    """A write the registry must not store. ``code`` is stable; ``field`` names the cell."""

    def __init__(self, code: str, message: str, *, field: str = "") -> None:
        self.code, self.field = code, field
        super().__init__(message)


class EndpointUnresolved(LookupError):
    """No usable endpoint for a server in an environment. ``reason`` is bounded."""

    def __init__(self, reason: str, message: str) -> None:
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True)
class ActiveEndpoint:
    server_key: str
    environment: str           #: the deployment's environment
    source_environment: str    #: whose URL is used (≠ environment ⇔ cross-environment)
    base_url: str
    auth_method: str
    credential_headers: list[str]
    gateway_target: str
    status: str                #: status of THIS environment's row

    @property
    def cross_env(self) -> bool:
        return self.source_environment != self.environment

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "cross_env": self.cross_env}


# ── validation ───────────────────────────────────────────────────────────────

def known_server_keys(conn) -> set[str]:
    """Server keys the platform knows: any tenant's ``mcp_servers`` row ∪ the contract
    fixtures shipped with the repo (``tools/mcp_mock/fixtures``, when present)."""
    from ..workforce_seed.pack_tools import CONTRACT_DIR
    from .mcp_schema_ddl import TABLE_SERVERS

    with conn.cursor() as cur:
        cur.execute(f"SELECT DISTINCT server_key FROM {TABLE_SERVERS}")
        keys = {str(r["server_key"]) for r in cur.fetchall()}
    if CONTRACT_DIR.is_dir():
        keys |= {p.stem for p in CONTRACT_DIR.glob("*.json")}
    return keys


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _check_free_text(field: str, value: str) -> None:
    from .secret_patterns import secret_pattern_name

    if len(value) > _FREE_TEXT_MAX[field]:
        raise EndpointRefused("too_long", f"Ô {field} quá dài.", field=field)
    if secret_pattern_name(value):
        raise EndpointRefused(
            "looks_like_secret",
            f"Ô {field} trông như một thông tin bí mật — chỉ ghi TÊN tài khoản, không ghi "
            "mật khẩu/mã truy cập.", field=field)
    if field == "test_account" and value and not _ACCOUNT_NAME.match(value):
        raise EndpointRefused(
            "invalid_test_account",
            "Tài khoản thử chỉ là tên đăng nhập (không dấu cách, không 'tên:mật khẩu').",
            field=field)


def _check_headers(value: Any, server_key: str) -> list[str]:
    from .mcp_credentials_resolve import CredentialUnavailable, check_credential_headers

    if value in (None, "", []):
        return []
    names = ([p.strip() for p in value.split(",") if p.strip()] if isinstance(value, str)
             else [str(v).strip() for v in value] if isinstance(value, list) else None)
    if names is None:
        raise EndpointRefused("invalid_credential_headers",
                              "Header xác thực phải là danh sách tên.", field="credential_headers")
    try:
        check_credential_headers({n: "secret" for n in names}, server_key=server_key)
    except CredentialUnavailable as exc:
        raise EndpointRefused("invalid_credential_headers", str(exc),
                              field="credential_headers") from exc
    if len(set(n.lower() for n in names)) != len(names):
        raise EndpointRefused("invalid_credential_headers", "Header bị trùng.",
                              field="credential_headers")
    return names


def normalize(fields: dict[str, Any], *, server_key: str, environment: str) -> dict[str, Any]:
    """Validate + normalise the editable fields of ONE row (absent keys stay absent)."""
    from .mcp_credentials_url import UnsafeMcpUrl, assert_safe_mcp_base_url

    if not _SERVER_KEY.match(server_key or ""):
        raise EndpointRefused("invalid_server_key", "server_key không hợp lệ.", field="server_key")
    if environment not in ENVIRONMENTS:
        raise EndpointRefused("invalid_environment",
                              f"Môi trường phải là một trong {ENVIRONMENTS}.", field="environment")
    unknown = set(fields) - set(EDITABLE)
    if unknown:
        raise EndpointRefused("unknown_field", f"Trường không hỗ trợ: {sorted(unknown)}.",
                              field=sorted(unknown)[0])
    out: dict[str, Any] = {}
    for field, raw in fields.items():
        if field == "credential_headers":
            out[field] = _check_headers(raw, server_key)
            continue
        value = _text(raw)
        if field == "base_url" and value:
            try:
                value = assert_safe_mcp_base_url(value)
            except UnsafeMcpUrl as exc:
                raise EndpointRefused(exc.code, str(exc), field="base_url") from exc
        elif field == "auth_method":
            value = value.lower()
            if value not in ("",) + AUTH_METHODS:
                raise EndpointRefused("invalid_auth_method",
                                      f"Cách xác thực phải là một trong {AUTH_METHODS}.",
                                      field=field)
        elif field == "gateway_target" and value and not _TARGET_NAME.match(value):
            raise EndpointRefused("invalid_gateway_target",
                                  "Tên target gateway: chữ thường, số, '-' (không '_').",
                                  field=field)
        elif field == "cross_env_of":
            value = value.lower()
            if value and (value not in ENVIRONMENTS or value == environment):
                raise EndpointRefused(
                    "invalid_cross_env",
                    "Dùng chung URL phải trỏ tới MỘT môi trường khác (ci/uat/prod).",
                    field=field)
            out[field] = value or None
            continue
        elif field == "status":
            value = value.lower()
            if value not in ("planned", "ready"):
                raise EndpointRefused("invalid_status",
                                      "Chỉ đặt 'planned' hoặc 'ready'; 'verified' qua nút Xác minh.",
                                      field=field)
        elif field in _FREE_TEXT_MAX:
            _check_free_text(field, value)
        out[field] = value
    return out


# ── read ─────────────────────────────────────────────────────────────────────

_COLS = ("server_key, environment, base_url, auth_method, credential_headers, gateway_target, "
         "test_account, rate_limit, notes, cross_env_of, status, source, verified_at, "
         "verified_by, updated_by, created_at, updated_at")


def _view(row: dict | None) -> dict | None:
    if row is None:
        return None
    out = dict(row)
    for key in ("verified_at", "created_at", "updated_at"):
        if out.get(key) is not None and not isinstance(out[key], str):
            out[key] = out[key].isoformat()
    out["credential_headers"] = list(out.get("credential_headers") or [])
    return out


def get_endpoint(conn, server_key: str, environment: str) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(f"SELECT {_COLS} FROM {TABLE_ENDPOINTS} "
                    "WHERE server_key = %s AND environment = %s", (server_key, environment))
        return _view(cur.fetchone())


def list_endpoints(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(f"SELECT {_COLS} FROM {TABLE_ENDPOINTS} ORDER BY server_key, environment")
        return [_view(r) for r in cur.fetchall()]


# ── write ────────────────────────────────────────────────────────────────────

def _ready_check(merged: dict, environment: str) -> None:
    if merged["status"] == "planned":
        return
    if not merged["base_url"] and not merged["cross_env_of"]:
        raise EndpointRefused("not_ready", "Chưa có URL hoặc môi trường dùng chung — để 'planned'.",
                              field="status")
    if not merged["cross_env_of"] and not merged["auth_method"]:
        raise EndpointRefused("not_ready", "Chưa khai cách xác thực — để 'planned'.",
                              field="auth_method")


def upsert_endpoint(conn, *, server_key: str, environment: str, fields: dict[str, Any],
                    actor: str, source: str = "admin", commit: bool = True) -> dict:
    """Create/patch ONE row. Returns ``{"row", "before", "changes"}`` (changes = field →
    [old, new]). Unknown server, unsafe URL, secret-shaped cell, invalid header ⇒
    :class:`EndpointRefused` and nothing is written."""
    from psycopg.types.json import Jsonb

    clean = normalize(fields, server_key=server_key, environment=environment)
    if server_key not in known_server_keys(conn):
        raise EndpointRefused("unknown_server_key",
                              f"Hệ thống {server_key!r} chưa được đăng ký trên nền tảng.",
                              field="server_key")
    before = get_endpoint(conn, server_key, environment)
    base = before or {"base_url": "", "auth_method": "", "credential_headers": [],
                      "gateway_target": "", "test_account": "", "rate_limit": "", "notes": "",
                      "cross_env_of": None, "status": "planned"}
    merged = {f: clean.get(f, base[f]) for f in EDITABLE}
    if merged["cross_env_of"]:
        if clean.get("base_url"):
            raise EndpointRefused("cross_env_has_url",
                                  "Môi trường dùng chung URL không được có URL riêng.",
                                  field="base_url")
        merged["base_url"] = ""
    if "status" not in clean and (before is None or before["status"] == "planned"):
        merged["status"] = "ready" if (merged["base_url"] or merged["cross_env_of"]) and (
            merged["cross_env_of"] or merged["auth_method"]) else "planned"
    changes = {f: [base[f], merged[f]] for f in EDITABLE if base[f] != merged[f]}
    if before is not None and before["status"] == "verified" and "status" not in clean:
        merged["status"] = "ready" if MATERIAL & set(changes) else "verified"
        if merged["status"] != "verified":
            changes["status"] = ["verified", "ready"]
    _ready_check(merged, environment)
    params = {**merged, "headers": Jsonb(merged["credential_headers"]), "sk": server_key,
              "env": environment, "source": source, "actor": actor}
    sets = ("base_url = %(base_url)s, auth_method = %(auth_method)s, "
            "credential_headers = %(headers)s, gateway_target = %(gateway_target)s, "
            "test_account = %(test_account)s, rate_limit = %(rate_limit)s, notes = %(notes)s, "
            "cross_env_of = %(cross_env_of)s, status = %(status)s, source = %(source)s, "
            "updated_by = %(actor)s, updated_at = NOW()")
    if merged["status"] != "verified":
        sets += ", verified_at = NULL, verified_by = NULL"
    with conn.cursor() as cur:
        if before is None:  # a new row is never verified (that is verify_endpoint's job)
            cur.execute(
                f"INSERT INTO {TABLE_ENDPOINTS} (server_key, environment, base_url, "
                "auth_method, credential_headers, gateway_target, test_account, rate_limit, "
                "notes, cross_env_of, status, source, updated_by) VALUES (%(sk)s, %(env)s, "
                "%(base_url)s, %(auth_method)s, %(headers)s, %(gateway_target)s, "
                "%(test_account)s, %(rate_limit)s, %(notes)s, %(cross_env_of)s, %(status)s, "
                "%(source)s, %(actor)s)", params)
        else:
            cur.execute(f"UPDATE {TABLE_ENDPOINTS} SET {sets} "
                        "WHERE server_key = %(sk)s AND environment = %(env)s", params)
    if commit:
        conn.commit()
    return {"row": get_endpoint(conn, server_key, environment), "before": before,
            "changes": changes}


def verify_endpoint(conn, *, server_key: str, environment: str, actor: str) -> dict:
    """``ready`` → ``verified`` (the swap checklist passed for THIS environment)."""
    row = get_endpoint(conn, server_key, environment)
    if row is None or row["status"] == "planned":
        raise EndpointRefused("not_ready", "Chỉ xác minh được dòng đã 'ready'.", field="status")
    with conn.cursor() as cur:
        cur.execute(f"UPDATE {TABLE_ENDPOINTS} SET status = 'verified', verified_at = NOW(), "
                    "verified_by = %s, updated_by = %s, updated_at = NOW() "
                    "WHERE server_key = %s AND environment = %s",
                    (actor, actor, server_key, environment))
    conn.commit()
    return get_endpoint(conn, server_key, environment)


# ── resolve / render ─────────────────────────────────────────────────────────

def resolve_active(conn, server_key: str, *, environment: str | None = None) -> ActiveEndpoint:
    """The endpoint ``server_key`` uses in ``environment`` (default: THIS deployment's,
    ``get_platform_environment()`` — raises when the setting is missing)."""
    from services.api.config_integrations import get_platform_environment

    from .mcp_credentials_url import UnsafeMcpUrl, assert_safe_mcp_base_url

    env = environment or get_platform_environment()
    row = get_endpoint(conn, server_key, env)
    if row is None:
        raise EndpointUnresolved("no_row", f"{server_key}: chưa khai môi trường {env}.")
    if row["status"] == "planned":
        raise EndpointUnresolved("planned", f"{server_key}: môi trường {env} còn 'planned'.")
    source = row
    if row["cross_env_of"]:
        source = get_endpoint(conn, server_key, row["cross_env_of"])
        if source is None or source["cross_env_of"] or not source["base_url"]:
            raise EndpointUnresolved(
                "cross_env_target_missing",
                f"{server_key}: {env} dùng chung URL của {row['cross_env_of']} nhưng môi "
                "trường đó chưa có URL riêng.")
        if source["status"] == "planned":
            raise EndpointUnresolved("cross_env_target_planned",
                                     f"{server_key}: {row['cross_env_of']} còn 'planned'.")
    try:  # defence in depth: a row written before a guard tightening is re-checked
        url = assert_safe_mcp_base_url(source["base_url"])
    except UnsafeMcpUrl as exc:
        raise EndpointUnresolved("unsafe_url", f"{server_key}: {exc}") from exc
    return ActiveEndpoint(server_key=server_key, environment=env,
                          source_environment=source["environment"], base_url=url,
                          auth_method=source["auth_method"],
                          credential_headers=list(source["credential_headers"]),
                          gateway_target=source["gateway_target"] or row["gateway_target"],
                          status=row["status"])


def render_gateway_values(conn, environment: str) -> dict:
    """The deploy-step document for ONE environment: per server, the upstream URL/host
    to put in the gateway target (type 1 ``openapi.host``) or the server port's
    ``--*-url`` / ``--allowed-hosts`` args (type 2). Unresolved servers are listed, not
    dropped (fail loud in the deploy review)."""
    if environment not in ENVIRONMENTS:
        raise EndpointRefused("invalid_environment", f"{environment!r}", field="environment")
    targets, unresolved = [], []
    for key in sorted({r["server_key"] for r in list_endpoints(conn)}):
        try:
            ep = resolve_active(conn, key, environment=environment)
        except EndpointUnresolved as exc:
            unresolved.append({"server_key": key, "reason": exc.reason})
            continue
        targets.append({**ep.as_dict(), "gateway_target": ep.gateway_target or key,
                        "allowed_host": urlsplit(ep.base_url).hostname or ""})
    return {"environment": environment, "targets": targets, "unresolved": unresolved}


__all__ = ["AUTH_METHODS", "ENVIRONMENTS", "EDITABLE", "MATERIAL", "STATUSES", "ActiveEndpoint",
           "EndpointRefused", "EndpointUnresolved", "get_endpoint", "known_server_keys",
           "list_endpoints", "normalize", "render_gateway_values", "resolve_active",
           "upsert_endpoint", "verify_endpoint"]
