"""Vendor profiles of the external MCP gateway — validate, store, version, retire, read.

Harness component (rules.md §0): **Tool** (a vendor = one profile + catalog + mock, read by
the ONE generic adapter — R-13, no vendor code) + **Validation** (JSON Schema + semantic
rules, fail-loud, nothing half-written) + **Security** (no secret in a profile; URLs pass
the R-12 guard; one app per environment, R-11) + **Governance** (append-only version
history, soft lifecycle). DDL: ``vendor_profiles_ddl``.

THE RULES (one place — Portal "Kết nối hệ thống" door, seed and render all call these)
=====================================================================================
* Shape = ``contracts/schemas/vendor-profile.schema.json`` (Draft 2020-12).
* Every ``*_by_env`` URL passes ``assert_safe_mcp_base_url`` and is ``https`` (an
  in-zone ``*.agentos-external.svc.cluster.local`` service, e.g. the mock, may be http).
* ``auth.app_ref_by_env.<env>`` is exactly ``vault:mcp-ext/<server_key>/app/<env>``: the
  app secret lives in vault scope :data:`VAULT_SCOPE`, and ci/uat can never name prod's.
* ``oauth2_*`` schemes carry ``auth.oauth``; ``vendor_rest`` carries ``tools`` and no
  ``mcp_url_by_env``; ``vendor_mcp`` the reverse.
* A tool path is a template on the vendor API base: ``{name}`` placeholders only, no
  ``..``, no ``//``. A tool with audience ``public``/``direct`` or a PUT/PATCH/DELETE
  needs ``idempotency: required`` (read vs write itself = the catalog ``readOnlyHint``).
* ``vendor_rest`` needs ``base_url_by_env`` + ``tools``; ``vendor_mcp`` needs
  ``mcp_url_by_env``. Every URL host must be in that environment's
  ``mcp_endpoints.allowed_hosts`` (:func:`profile_host_gaps`, reported at render).
* ``egress_classes`` follow the egress policy (``data_classes``): never a sensitive
  class; ``public``/``none`` audience ⇒ only ``external_public`` classes; ``direct`` ⇒
  ``external_public`` or the recipient's own ``personal`` data.
* No value anywhere in the document is shaped like a credential (``secret_patterns``).
* Same document again ⇒ no new version (idempotent seed); any change ⇒ version + 1 and
  one ``vendor_profile_versions`` row (the audit trail; append-only by trigger).
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .vendor_profiles_ddl import TABLE_PROFILE_VERSIONS, TABLE_PROFILES

#: Vault namespace of every vendor secret (app secret, access/refresh tokens) — R-5.
#: Token keys are ``api_credentials.op_ref(VAULT_SCOPE, server_key)`` with kinds
#: :data:`VAULT_KINDS`; only ``caller_kind="mcp_external"`` may load them (T-10).
VAULT_SCOPE = "mcp-ext"
VAULT_KINDS: tuple[str, ...] = ("vendor_access", "vendor_refresh")
VAULT_CALLER_KIND = "mcp_external"

SCHEMA_PATH = (Path(__file__).resolve().parents[3] / "contracts" / "schemas"
               / "vendor-profile.schema.json")
#: The platform seed (shipped profiles; ``synthetic/`` below it is test-only).
SHIPPED_DIR = Path(__file__).resolve().parents[1] / "workforce_seed" / "vendor_profiles"
_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
_PLACEHOLDER_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,63}$")
_OAUTH_SCHEMES = frozenset({"oauth2_bearer", "oauth2_query_token"})
_MUTATING_METHODS = frozenset({"PUT", "PATCH", "DELETE"})
_REASON_MAX = 500


class VendorProfileRefused(ValueError):
    """A profile the store must not keep. ``code`` is stable; ``path`` locates the cell."""

    def __init__(self, code: str, message: str, *, path: str = "") -> None:
        self.code, self.path = code, path
        super().__init__(message)


def app_vault_ref(server_key: str, environment: str) -> str:
    """The ONE vault reference of a vendor app in an environment."""
    return f"vault:{VAULT_SCOPE}/{server_key}/app/{environment}"


def profile_hash(profile: dict) -> str:
    """sha256 of the canonical JSON (sorted keys, no whitespace)."""
    text = json.dumps(profile, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ── validation ───────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _validator():
    from jsonschema import Draft202012Validator

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _path(parts) -> str:
    return "/".join(str(p) for p in parts)


def _check_url(url: str, path: str) -> None:
    from .mcp_credentials_url import UnsafeMcpUrl, assert_safe_mcp_base_url
    from .mcp_endpoints import EXTERNAL_ZONE_SERVICE_SUFFIX

    try:
        text = assert_safe_mcp_base_url(url)
    except UnsafeMcpUrl as exc:
        raise VendorProfileRefused(exc.code, str(exc), path=path) from exc
    parts = urlsplit(text)
    host = (parts.hostname or "").lower()
    in_zone = host.endswith(EXTERNAL_ZONE_SERVICE_SUFFIX)
    if host.endswith(".svc.cluster.local") and not in_zone:
        raise VendorProfileRefused("internal_host",
                                   "URL của hãng không được trỏ vào dịch vụ nội bộ.", path=path)
    if parts.scheme != "https" and not in_zone:
        raise VendorProfileRefused("insecure_scheme", "URL của hãng phải dùng https.",
                                   path=path)


def _urls(profile: dict) -> list[tuple[str, str, str]]:
    """(path, environment, url) of every URL in the document."""
    out: list[tuple[str, str, str]] = []
    oauth = (profile.get("auth") or {}).get("oauth") or {}
    for key in ("authorize_url_by_env", "token_url_by_env"):
        out += [(f"auth/oauth/{key}/{env}", env, url) for env, url in
                (oauth.get(key) or {}).items()]
    for key in ("base_url_by_env", "mcp_url_by_env"):
        out += [(f"{key}/{env}", env, url) for env, url in (profile.get(key) or {}).items()]
    return out


def _dialed_urls(profile: dict) -> list[tuple[str, str, str]]:
    """The URLs the platform/adapter itself DIALS (token/refresh/revoke/exchange via the
    token URL host, tools/accounts via the base URL, MCP). The authorize URL is opened by
    the person's browser only, so it is validated but never an egress host (C4)."""
    return [u for u in _urls(profile) if "/authorize_url_by_env/" not in u[0]]


def _tool_args(tool: dict, variables: dict) -> set[str]:
    """Input argument names a tool's request templates read: path ``{name}`` placeholders
    that are not profile ``vars`` + top-level ``$.name`` references in query/body."""
    names = {p for p in _PLACEHOLDER.findall(tool["path"]) if p not in variables}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, str) and node.startswith("$."):
            names.add(re.split(r"[.\[]", node[2:], maxsplit=1)[0])

    walk([tool.get("query") or {}, tool.get("body") or {}])
    return names - {"account_ref"}


def _check_tool(name: str, tool: dict, variables: dict) -> None:
    from ..data_classes import (
        CLASS_CATEGORY, EXTERNAL_PUBLIC, PERSONAL, SENSITIVE, category_of_class,
        egress_tier_of_class,
    )

    base = f"tools/{name}"
    path = tool["path"]
    if ".." in path or "//" in path:
        raise VendorProfileRefused("invalid_path", "Path không được chứa '..' hoặc '//'.",
                                   path=f"{base}/path")
    stripped = _PLACEHOLDER.sub("", path)
    if "{" in stripped or "}" in stripped or any(
            not _PLACEHOLDER_NAME.match(p) for p in _PLACEHOLDER.findall(path)):
        raise VendorProfileRefused("invalid_path", "Tham số path phải dạng {ten_tham_so}.",
                                   path=f"{base}/path")
    audience = tool["audience"]
    # read/write is the catalog's readOnlyHint (a POST search is a read); what the
    # profile alone proves a write: it reaches an audience, or mutates by HTTP verb
    write = audience != "none" or tool["method"] in _MUTATING_METHODS
    if write and tool.get("idempotency", "none") != "required":
        raise VendorProfileRefused("write_needs_idempotency",
                                   "Tool ghi bắt buộc idempotency: required.",
                                   path=f"{base}/idempotency")
    for cls in tool.get("egress_classes", []):
        category, tier = category_of_class(cls), egress_tier_of_class(cls)
        # direct: only a REVIEWED personal class (an unknown name is personal by
        # fail-closed default, but must not thereby become sendable)
        allowed = tier == EXTERNAL_PUBLIC or (audience == "direct" and category == PERSONAL
                                              and cls in CLASS_CATEGORY)
        if category == SENSITIVE or not allowed:
            raise VendorProfileRefused(
                "egress_class_forbidden",
                f"Lớp dữ liệu {cls!r} không được phép ra Internet với audience {audience!r}.",
                path=f"{base}/egress_classes")
    if write and audience != "none" and not tool.get("egress_classes"):
        raise VendorProfileRefused("egress_classes_required",
                                   "Tool ghi ra công khai/tới khách phải khai egress_classes.",
                                   path=f"{base}/egress_classes")
    # direct ⇒ the guard must know WHO receives it (the recipient's own personal data only)
    recipient = tool.get("recipient_arg")
    if audience == "direct" and recipient not in _tool_args(tool, variables):
        raise VendorProfileRefused(
            "recipient_arg_required",
            "Tool gửi trực tiếp phải khai recipient_arg là một tham số đầu vào của tool.",
            path=f"{base}/recipient_arg")


def _no_secret(profile: dict) -> None:
    from .secret_patterns import secret_pattern_name

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, f"{path}/{key}" if path else str(key))
        elif isinstance(node, list):
            for i, value in enumerate(node):
                walk(value, f"{path}/{i}")
        elif isinstance(node, str) and secret_pattern_name(node):
            raise VendorProfileRefused("looks_like_secret",
                                       "Profile không được chứa thông tin bí mật — dùng "
                                       "tham chiếu vault.", path=path)

    walk(profile, "")


def validate_profile(profile: Any) -> dict:
    """Return the profile (a deep copy) or raise :class:`VendorProfileRefused`."""
    if not isinstance(profile, dict):
        raise VendorProfileRefused("schema", "Profile phải là một object JSON.")
    doc = json.loads(json.dumps(profile))
    errors = sorted(_validator().iter_errors(doc), key=lambda e: list(e.absolute_path))
    if errors:
        first = errors[0]
        raise VendorProfileRefused("schema", first.message, path=_path(first.absolute_path))
    _no_secret(doc)
    server_key, kind, auth = doc["server_key"], doc["kind"], doc["auth"]
    for env, ref in auth["app_ref_by_env"].items():
        if ref != app_vault_ref(server_key, env):
            raise VendorProfileRefused(
                "app_ref_mismatch",
                f"app_ref_by_env.{env} phải là {app_vault_ref(server_key, env)!r} "
                "(mỗi môi trường đúng app của nó).", path=f"auth/app_ref_by_env/{env}")
    if auth["scheme"] in _OAUTH_SCHEMES and "oauth" not in auth:
        raise VendorProfileRefused("oauth_required", "Kiểu xác thực OAuth cần khối auth.oauth.",
                                   path="auth/oauth")
    if kind == "vendor_rest":
        if "tools" not in doc or "base_url_by_env" not in doc or "mcp_url_by_env" in doc:
            raise VendorProfileRefused(
                "kind_shape", "vendor_rest cần 'tools' + 'base_url_by_env', không có "
                "'mcp_url_by_env'.", path="tools")
        for name, tool in doc["tools"].items():
            _check_tool(name, tool, doc.get("vars") or {})
    elif "mcp_url_by_env" not in doc or "tools" in doc or "base_url_by_env" in doc:
        raise VendorProfileRefused("kind_shape",
                                   "vendor_mcp cần 'mcp_url_by_env', không có 'tools'/"
                                   "'base_url_by_env'.", path="mcp_url_by_env")
    for path, _env, url in _urls(doc):
        _check_url(url, path)
    return doc


# ── read ─────────────────────────────────────────────────────────────────────

_COLS = ("server_key, kind, profile, profile_hash, version, status, source, updated_by, "
         "created_at, updated_at, retired_at, retired_by")


def _view(row: dict | None) -> dict | None:
    if row is None:
        return None
    out = dict(row)
    for key in ("created_at", "updated_at", "retired_at"):
        if out.get(key) is not None and not isinstance(out[key], str):
            out[key] = out[key].isoformat()
    return out


def get_profile(conn, server_key: str) -> dict | None:
    """The row (any status) or ``None``."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT {_COLS} FROM {TABLE_PROFILES} WHERE server_key = %s",
                    (server_key,))
        return _view(cur.fetchone())


def list_profiles(conn, *, status: str | None = None) -> list[dict]:
    with conn.cursor() as cur:
        if status is None:
            cur.execute(f"SELECT {_COLS} FROM {TABLE_PROFILES} ORDER BY server_key")
        else:
            cur.execute(f"SELECT {_COLS} FROM {TABLE_PROFILES} WHERE status = %s "
                        "ORDER BY server_key", (status,))
        return [_view(r) for r in cur.fetchall()]


def active_profiles(conn) -> list[dict]:
    """What the adapter ConfigMap render and the Portal 'Kết nối' buttons read."""
    return list_profiles(conn, status="active")


def list_versions(conn, server_key: str) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(f"SELECT server_key, version, action, status, profile, profile_hash, "
                    f"actor, reason, created_at FROM {TABLE_PROFILE_VERSIONS} "
                    "WHERE server_key = %s ORDER BY version", (server_key,))
        rows = cur.fetchall()
    return [{**r, "created_at": r["created_at"].isoformat()} for r in rows]


# ── write ────────────────────────────────────────────────────────────────────

def _actor(actor: str) -> str:
    text = (actor or "").strip()
    if not text:
        raise VendorProfileRefused("actor_required", "Thiếu người thực hiện.", path="actor")
    return text


def _record(cur, row: dict, *, action: str, actor: str, reason: str) -> None:
    from psycopg.types.json import Jsonb

    cur.execute(
        f"INSERT INTO {TABLE_PROFILE_VERSIONS} (server_key, version, action, status, "
        "profile, profile_hash, actor, reason) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (row["server_key"], row["version"], action, row["status"], Jsonb(row["profile"]),
         row["profile_hash"], actor, (reason or "")[:_REASON_MAX]))


def upsert_profile(conn, profile: Any, *, actor: str, reason: str = "",
                   source: str = "admin", commit: bool = True) -> dict:
    """Create or replace ONE profile. Returns ``{"row", "before", "changed"}``. An
    identical document is a no-op (no version); a retired profile must be restored
    first (``restore_profile``) — a re-seed never silently revives it."""
    from psycopg.types.json import Jsonb

    who = _actor(actor)
    doc = validate_profile(profile)
    digest = profile_hash(doc)
    before = get_profile(conn, doc["server_key"])
    if before is not None and before["status"] == "retired":
        raise VendorProfileRefused("retired", "Hãng đã ngừng — khôi phục trước khi sửa.",
                                   path="server_key")
    if before is not None and before["profile_hash"] == digest:
        return {"row": before, "before": before, "changed": False}
    version = 1 if before is None else before["version"] + 1
    with conn.cursor() as cur:
        if before is None:
            cur.execute(
                f"INSERT INTO {TABLE_PROFILES} (server_key, kind, profile, profile_hash, "
                "version, status, source, updated_by) VALUES (%s, %s, %s, %s, 1, 'active', "
                "%s, %s)", (doc["server_key"], doc["kind"], Jsonb(doc), digest, source, who))
        else:
            cur.execute(
                f"UPDATE {TABLE_PROFILES} SET kind = %s, profile = %s, profile_hash = %s, "
                "version = %s, source = %s, updated_by = %s, updated_at = NOW() "
                "WHERE server_key = %s",
                (doc["kind"], Jsonb(doc), digest, version, source, who, doc["server_key"]))
        row = {"server_key": doc["server_key"], "version": version, "status": "active",
               "profile": doc, "profile_hash": digest}
        _record(cur, row, action="create" if before is None else "update", actor=who,
                reason=reason)
    if commit:
        conn.commit()
    return {"row": get_profile(conn, doc["server_key"]), "before": before, "changed": True}


def _set_status(conn, server_key: str, *, to: str, actor: str, reason: str) -> dict:
    who = _actor(actor)
    before = get_profile(conn, server_key)
    if before is None:
        raise VendorProfileRefused("not_found", f"Không có hãng {server_key!r}.",
                                   path="server_key")
    if before["status"] == to:
        return before
    version = before["version"] + 1
    with conn.cursor() as cur:
        if to == "retired":
            cur.execute(f"UPDATE {TABLE_PROFILES} SET status = 'retired', version = %s, "
                        "retired_at = NOW(), retired_by = %s, updated_by = %s, "
                        "updated_at = NOW() WHERE server_key = %s",
                        (version, who, who, server_key))
        else:
            cur.execute(f"UPDATE {TABLE_PROFILES} SET status = 'active', version = %s, "
                        "retired_at = NULL, retired_by = NULL, updated_by = %s, "
                        "updated_at = NOW() WHERE server_key = %s", (version, who, server_key))
        _record(cur, {**before, "version": version, "status": to},
                action="retire" if to == "retired" else "restore", actor=who, reason=reason)
    conn.commit()
    return get_profile(conn, server_key)


def retire_profile(conn, server_key: str, *, actor: str, reason: str) -> dict:
    """Soft-delete: the vendor leaves the render + the 'Kết nối' list; history stays."""
    if not (reason or "").strip():
        raise VendorProfileRefused("reason_required", "Cần lý do ngừng hãng.", path="reason")
    return _set_status(conn, server_key, to="retired", actor=actor, reason=reason)


def restore_profile(conn, server_key: str, *, actor: str, reason: str = "") -> dict:
    """Bring a retired profile back (re-validated against today's rules first)."""
    row = get_profile(conn, server_key)
    if row is not None:
        validate_profile(row["profile"])
    return _set_status(conn, server_key, to="active", actor=actor, reason=reason)


def seed_profiles(conn, directory: Path, *, actor: str = "seed") -> list[dict]:
    """Load every ``<server_key>.json`` directly in ``directory`` (non-recursive: the
    ``synthetic/`` fake vendor is never seeded). All files are validated BEFORE any write —
    one bad file ⇒ raise, nothing written. Ownership (one rule, generic):

    * row absent ⇒ insert (``source='seed'``); ``source='seed'`` + other hash ⇒ update
      (a shipped upgrade: version + 1);
    * ``source='admin'`` (edited on the Portal) ⇒ never overwritten — reported as
      ``outcome='admin_drift'`` when the shipped document differs;
    * retired ⇒ never revived (``outcome='retired'``).

    Each item: ``{"row", "before", "changed", "outcome"}``; a second run changes nothing."""
    docs = []
    for path in sorted(Path(directory).glob("*.json")):
        try:
            doc = validate_profile(json.loads(path.read_text(encoding="utf-8")))
        except (VendorProfileRefused, json.JSONDecodeError) as exc:
            raise VendorProfileRefused("seed_invalid", f"{path.name}: {exc}",
                                       path=getattr(exc, "path", "")) from exc
        if doc["server_key"] != path.stem:
            raise VendorProfileRefused("seed_name_mismatch",
                                       f"{path.name}: server_key {doc['server_key']!r}.")
        docs.append(doc)
    with conn.cursor() as cur:  # one seeder at a time (several api replicas boot together)
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('vendor_profiles.seed'))")
    out = []
    for doc in docs:
        before = get_profile(conn, doc["server_key"])
        held = None if before is None else (
            "retired" if before["status"] == "retired" else
            "admin_drift" if before["source"] != "seed" else None)
        if held is not None:
            same = before["profile_hash"] == profile_hash(doc)
            out.append({"row": before, "before": before, "changed": False,
                        "outcome": "unchanged" if same and held != "retired" else held})
            continue
        res = upsert_profile(conn, doc, actor=actor, source="seed", commit=False)
        out.append({**res, "outcome": ("inserted" if before is None else "updated")
                    if res["changed"] else "unchanged"})
    conn.commit()
    return out


def profile_host_gaps(conn, environment: str) -> list[dict]:
    """Active-profile URLs of ``environment`` the adapter DIALS whose host is NOT in that
    environment's ``mcp_endpoints.allowed_hosts`` row (or has no external row) — the render
    step reports these instead of deploying a proxy that would refuse the OAuth/MCP call."""
    from .mcp_endpoints import EXTERNAL_ZONE_SERVICE_SUFFIX, get_endpoint

    gaps = []
    for row in active_profiles(conn):
        ep = get_endpoint(conn, row["server_key"], environment)
        hosts = set(ep["allowed_hosts"]) if ep and ep["zone"] == "external" else set()
        for path, env, url in _dialed_urls(row["profile"]):
            host = (urlsplit(url).hostname or "").lower()
            if env == environment and host not in hosts and not host.endswith(
                    EXTERNAL_ZONE_SERVICE_SUFFIX):
                gaps.append({"server_key": row["server_key"], "path": path, "host": host})
    return gaps


#: RFC 2606 reserved TLD: never resolves, so a row that dials nothing outside the cluster
#: (ci on the mock) names one such placeholder to satisfy "≥1 allowed host" (R-11).
RESERVED_PLACEHOLDER_SUFFIX = ".test"


def allowed_host_surplus(conn, environment: str) -> list[dict]:
    """The reverse of :func:`profile_host_gaps` (R-11: allow-list = what is dialed): an
    external ``allowed_hosts`` entry of ``environment`` that no URL the active profile of
    that server dials in that environment uses (no active profile ⇒ every host). Reserved
    ``.test`` placeholders are exempt. The render refuses on any."""
    from .mcp_endpoints import list_endpoints

    profiles = {r["server_key"]: r["profile"] for r in active_profiles(conn)}
    out = []
    for ep in list_endpoints(conn):
        if ep["environment"] != environment or ep["zone"] != "external":
            continue
        dialed = {(urlsplit(url).hostname or "").lower() for _p, env, url in
                  _dialed_urls(profiles.get(ep["server_key"]) or {}) if env == environment}
        out += [{"server_key": ep["server_key"], "host": h} for h in ep["allowed_hosts"]
                if h not in dialed and not h.endswith(RESERVED_PLACEHOLDER_SUFFIX)]
    return out


__all__ = ["RESERVED_PLACEHOLDER_SUFFIX", "SCHEMA_PATH", "SHIPPED_DIR", "VAULT_CALLER_KIND",
           "VAULT_KINDS", "VAULT_SCOPE", "VendorProfileRefused", "active_profiles",
           "allowed_host_surplus", "app_vault_ref", "get_profile",
           "list_profiles", "list_versions", "profile_hash", "profile_host_gaps",
           "restore_profile", "retire_profile", "seed_profiles", "upsert_profile",
           "validate_profile"]
