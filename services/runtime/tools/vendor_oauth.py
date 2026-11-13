"""Vendor OAuth "Kết nối" — the generic flow (spec mcp-external-gateway T-8, R-5/R-13).

Harness component (rules.md §0): **Security** (state + PKCE, tokens only in the vault,
never in a response/log/model context) + **Governance** (owner-bound consent, one
credential row per vendor account, refresh/rotate/revoke) + **Tool** (every vendor call
is a hidden admin tool of the ONE external adapter — this module has no vendor code and
no Internet egress).

Flow (no vendor name anywhere — what differs per vendor is the profile's ``auth.oauth``)::

    start_connect      state (only its SHA-256 stored) + PKCE verifier (vault, 10 min)
                       → hidden tool ``oauth_authorize_url`` → URL for the browser
    vendor consent     → GET /integrations/vendor-oauth/<key>/callback → the Portal
    complete_connect   the SAME owner (authenticated) posts code + state → single-use
                       state check → hidden tool ``oauth_exchange_code`` → one
                       ``mcp_credentials`` row per granted account (vendor_oauth_store)
    refresh_due        scheduled: ``oauth_refresh`` before expiry (rotating pairs kept)
    disconnect         ``oauth_revoke`` at the vendor (best effort) + local revoke
                       (credential + every binding + both vault keys)
    store_static_token a vendor with no OAuth for a direct developer (a system-user
                       token): entered once, same row shape, no refresh

The hidden tools are reached through an :class:`OAuthToolCaller` — the external gateway's
admin route. Wiring the concrete caller (endpoint + admin identity) is the client hub's
job (spec T-10); until then :func:`get_caller` refuses with ``gateway_not_wired``
(fail-closed, never a direct vendor call).
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Protocol
from urllib.parse import urlsplit

from prometheus_client import Counter

from . import vendor_oauth_store as vstore
from .mcp_credentials_ddl import ACCOUNT_KINDS, ACCOUNT_REF_PATTERN
from .mcp_credentials_resolve import STRATEGY
from .mcp_schema_ddl import TABLE_SERVERS
from .vendor_oauth_ddl import TABLE_STATES
from .vendor_profiles import get_profile

logger = logging.getLogger("agentos.runtime.tools.vendor_oauth")

#: Hidden admin tools target on the external gateway (adapter ``vr_oauth.OAUTH_SERVER_KEY``).
OAUTH_TARGET = "vendor-oauth"
STATE_TTL_S = 600
#: Refresh a token when it ends within this window (the job ticks every few minutes).
REFRESH_LEAD_S = 1800
CONSENT_TEXT_VERSION = "vendor-oauth-consent-v1"
CONSENT_TEXT = (
    "Tôi cho phép nhân viên số của tôi dùng kết nối {vendor} (các tài khoản tôi chọn ở "
    "bước cấp quyền của hãng) để gọi hãng thay tôi, chỉ trong các bước tôi gắn kết nối. "
    "Mọi bước đăng/nhắn ra ngoài vẫn cần người duyệt. Tôi có thể ngắt kết nối bất cứ lúc "
    "nào; mọi lượt dùng đều được ghi nhật ký.")
CALLBACK_PATH = "/integrations/vendor-oauth/{server_key}/callback"
_STATE_RE = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
_CALLBACK_NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_CALLBACK_VALUE = re.compile(r"^[A-Za-z0-9._:@~-]{1,256}$")

VENDOR_OAUTH_EVENTS = Counter("agentos_vendor_oauth_events_total",
                              "Vendor OAuth flow events", ["vendor", "event", "outcome"])


class VendorOAuthRefused(ValueError):
    """A flow step that must not happen. ``code`` is stable; the message never carries
    a secret (none is ever formatted into one)."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


class OAuthToolCaller(Protocol):
    """``tools/call`` of one hidden tool on the external gateway's admin route.

    ``secret`` (a refresh/access token) travels in the header ``secret_header`` — the
    vendor profile's ``auth.token_header``, the one the adapter reads — never in
    ``arguments``. Returns the tool's JSON object; raises on a tool error."""

    async def __call__(self, tool: str, arguments: dict[str, Any], *,
                       secret: str | None = None,
                       secret_header: str | None = None) -> dict[str, Any]: ...


_CALLER_FACTORY: Any = None


def set_caller_factory(factory: Any) -> None:
    """T-10 (hub wiring) registers the factory building the gateway-backed caller."""
    global _CALLER_FACTORY  # noqa: PLW0603 - one process-wide wiring point
    _CALLER_FACTORY = factory


def get_caller() -> OAuthToolCaller:
    if _CALLER_FACTORY is None:
        raise VendorOAuthRefused(
            "gateway_not_wired", "Cổng MCP ngoài chưa được nối cho bước kết nối hãng — "
            "nhờ quản trị nền tảng hoàn tất cấu hình cổng ngoài.")
    return _CALLER_FACTORY()


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode("ascii")).hexdigest()


def pkce_pair() -> tuple[str, str]:
    """``(code_verifier, S256 code_challenge)`` — RFC 7636 §4.1/§4.2."""
    verifier = secrets.token_urlsafe(48)  # 64 chars of [A-Za-z0-9_-]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def callback_uri(portal_base: str, server_key: str) -> str:
    """The redirect URI registered at the vendor (checklist "Ban công nghệ"):
    ``<portal>/api/integrations/vendor-oauth/<server_key>/callback`` (the ingress strips
    ``/api``)."""
    parts = urlsplit((portal_base or "").strip())
    if parts.scheme != "https" or not parts.netloc or parts.query or parts.fragment:
        raise VendorOAuthRefused("portal_url", "Địa chỉ public của Portal phải là https.")
    return (f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}/api"
            + CALLBACK_PATH.format(server_key=server_key))


def _verifier_key(tenant_id: str, state_hash: str) -> str:
    from ..api_credentials import api_secret_key, op_ref

    return api_secret_key(tenant_id, op_ref("mcp-ext", f"oauth-state.{state_hash[:32]}"),
                          "pkce_verifier")


def _oauth_profile(conn, server_key: str) -> dict[str, Any]:
    row = get_profile(conn, server_key)
    if row is None or row["status"] != "active":
        raise VendorOAuthRefused("unknown_vendor", f"Không có hãng {server_key!r} đang bật.")
    return row["profile"]


def _check_server(conn, *, tenant_id: str, server_key: str) -> None:
    with conn.cursor() as cur:
        cur.execute(f"SELECT token_strategy, zone, enabled FROM {TABLE_SERVERS} "
                    "WHERE tenant_id = %s AND server_key = %s", (tenant_id, server_key))
        row = cur.fetchone()
    if row is None or row["token_strategy"] != STRATEGY or row["zone"] != "external":
        raise VendorOAuthRefused(
            "server_not_registered",
            f"Hãng {server_key!r} chưa có trong danh mục hệ thống vùng ngoài của đơn vị — "
            "nhờ quản trị làm mới danh mục từ cổng ngoài.")


def vendor_options(conn, *, tenant_id: str) -> list[dict[str, Any]]:
    """Every active vendor profile the tenant can connect: ``{server_key, display_name,
    mode: oauth|static_token, account_kinds}`` (registered external servers only)."""
    from .vendor_profiles import active_profiles

    with conn.cursor() as cur:
        cur.execute(f"SELECT server_key FROM {TABLE_SERVERS} WHERE tenant_id = %s AND "
                    "zone = 'external' AND token_strategy = %s", (tenant_id, STRATEGY))
        registered = {r["server_key"] for r in cur.fetchall()}
    out = []
    for row in active_profiles(conn):
        doc = row["profile"]
        if row["server_key"] not in registered:
            continue
        out.append({"server_key": row["server_key"],
                    "display_name": doc.get("display_name") or row["server_key"],
                    "mode": "oauth" if (doc.get("auth") or {}).get("oauth") else "static_token",
                    "account_kinds": list(doc.get("account_kinds") or [])})
    return out


async def start_connect(
    conn, vault: Any, *, tenant_id: str, owner_sub: str, server_key: str, environment: str,
    portal_base: str, consent_text_version: str, label: str = "",
    acting_tenant: str | None = None, caller: OAuthToolCaller | None = None,
) -> dict[str, Any]:
    """Begin "Kết nối": returns ``{authorize_url, expires_in}`` for the browser."""
    if consent_text_version != CONSENT_TEXT_VERSION:
        raise VendorOAuthRefused("consent_required",
                                 "Chủ sở hữu phải đồng ý văn bản ủy quyền hiện hành.")
    profile = _oauth_profile(conn, server_key)
    oauth = (profile.get("auth") or {}).get("oauth")
    if not oauth:
        raise VendorOAuthRefused("no_oauth", f"Hãng {server_key} không kết nối bằng OAuth — "
                                 "dùng ô nhập token hệ thống.")
    _check_server(conn, tenant_id=tenant_id, server_key=server_key)
    redirect_uri = callback_uri(portal_base, server_key)
    state = secrets.token_urlsafe(32)
    state_hash = _hash(state)
    pkce = bool(oauth.get("pkce", True))
    verifier, challenge = pkce_pair() if pkce else (None, None)
    verifier_ref = None
    if verifier:
        verifier_ref = _verifier_key(tenant_id, state_hash)
        vault.put(verifier_ref, verifier.encode("ascii"), actor=owner_sub,
                  source_system=vstore.VAULT_SOURCE, tenant_id=tenant_id,
                  ttl_seconds=STATE_TTL_S)
        vault.bind_worker(verifier_ref, vstore.SERVICE_ID, bound_by=owner_sub)
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO {TABLE_STATES} (state_hash, tenant_id, owner_sub, server_key, "
            " environment, redirect_uri, pkce, verifier_ref, label, consent_text_version, "
            " acting_tenant, expires_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
            " NOW() + make_interval(secs => %s))",
            (state_hash, tenant_id, owner_sub, server_key, environment, redirect_uri, pkce,
             verifier_ref, (label or "").strip()[:120], consent_text_version, acting_tenant,
             STATE_TTL_S))
    conn.commit()
    args = {"server_key": server_key, "redirect_uri": redirect_uri, "state": state}
    if challenge:
        args["code_challenge"] = challenge
    out = await (caller or get_caller())("oauth_authorize_url", args)
    VENDOR_OAUTH_EVENTS.labels(server_key, "start", "ok").inc()
    return {"authorize_url": out["authorize_url"], "expires_in": STATE_TTL_S}


def clean_callback(params: dict[str, Any]) -> dict[str, str]:
    """The extra vendor redirect parameters worth forwarding (an account id): safe names
    and one-segment values only, at most five; ``code``/``state`` are carried apart."""
    out: dict[str, str] = {}
    for name, value in params.items():
        if name in ("code", "auth_code", "state", "error") or \
                not _CALLBACK_NAME.match(str(name)):
            continue
        if isinstance(value, str) and _CALLBACK_VALUE.match(value) and len(out) < 5:
            out[name] = value
    return out


def _consume_state(conn, *, state: str, owner_sub: str, server_key: str) -> dict[str, Any]:
    if not isinstance(state, str) or not _STATE_RE.match(state):
        raise VendorOAuthRefused("invalid_state", "Phiên kết nối không hợp lệ.")
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE {TABLE_STATES} SET consumed_at = NOW(), outcome = CASE WHEN "
            "expires_at > NOW() THEN outcome ELSE 'expired' END WHERE state_hash = %s AND "
            # only the owner who started it can spend (or burn) a state
            "consumed_at IS NULL AND owner_sub = %s AND server_key = %s "
            "RETURNING *, (expires_at > NOW()) AS live", (_hash(state), owner_sub, server_key))
        row = cur.fetchone()
    conn.commit()
    # one sentence for every refusal: an attacker learns nothing about other people's flows
    if row is None or not row["live"]:
        raise VendorOAuthRefused("invalid_state", "Phiên kết nối không hợp lệ hoặc đã hết hạn "
                                 "— hãy bấm \"Kết nối\" lại.")
    return dict(row)


def _finish_state(conn, state_hash: str, outcome: str) -> None:
    with conn.cursor() as cur:
        cur.execute(f"UPDATE {TABLE_STATES} SET outcome = %s WHERE state_hash = %s",
                    (outcome, state_hash))
    conn.commit()


def _stash_key(tenant_id: str, state_hash: str) -> str:
    from ..api_credentials import api_secret_key, op_ref

    return api_secret_key(tenant_id, op_ref("mcp-ext", f"oauth-state.{state_hash[:32]}"),
                          "oauth_code")


def stash_callback(conn, vault: Any, *, server_key: str, state: str, code: str | None,
                   callback: dict[str, Any], error: str | None = None) -> str:
    """The vendor's redirect (an UNAUTHENTICATED browser hop): keep the code server-side
    (vault, TTL = the state's) and answer only with an outcome for the Portal — the code
    never reaches the Portal URL or the browser history beyond the vendor's own hop.
    Returns ``"pending"`` (the owner finishes in the Portal) or a refusal code.

    ONE-SHOT: the state row is locked (``FOR UPDATE``) for the whole stash, so callbacks
    of one state are serialised; a state that already holds a stashed code refuses every
    later callback (``invalid_state``) and the first code stays as it was — a leaked state
    cannot swap in another vendor account's code (T-13 B2)."""
    if not isinstance(state, str) or not _STATE_RE.match(state):
        return "invalid_state"
    state_hash = _hash(state)
    with conn.cursor() as cur:
        cur.execute(f"SELECT tenant_id, owner_sub, server_key, (expires_at > NOW()) AS live "
                    f"FROM {TABLE_STATES} WHERE state_hash = %s AND consumed_at IS NULL "
                    "FOR UPDATE", (state_hash,))
        row = cur.fetchone()
    if row is None or not row["live"] or row["server_key"] != server_key:
        conn.rollback()  # release the row lock
        return "invalid_state"
    key = _stash_key(row["tenant_id"], state_hash)
    if _stashed(vault, tenant_id=row["tenant_id"], key=key):
        conn.rollback()
        VENDOR_OAUTH_EVENTS.labels(server_key, "callback", "replayed").inc()
        return "invalid_state"
    if error or not isinstance(code, str) or not code.strip() or len(code) > 2048:
        _consume_state(conn, state=state, owner_sub=row["owner_sub"], server_key=server_key)
        _finish_state(conn, state_hash, "refused")
        VENDOR_OAUTH_EVENTS.labels(server_key, "callback", "denied").inc()
        return "denied"
    blob = json.dumps({"code": code.strip(), "callback": clean_callback(callback)})
    try:
        vault.put(key, blob.encode("utf-8"), actor=row["owner_sub"],
                  source_system=vstore.VAULT_SOURCE, tenant_id=row["tenant_id"],
                  ttl_seconds=STATE_TTL_S)
        vault.bind_worker(key, vstore.SERVICE_ID, bound_by=row["owner_sub"])
    finally:
        conn.commit()  # release the row lock only once the stash is (or is not) written
    VENDOR_OAUTH_EVENTS.labels(server_key, "callback", "ok").inc()
    return "pending"


def _stashed(vault: Any, *, tenant_id: str, key: str) -> bool:
    """Does the state already hold a stashed code? A row the service cannot read counts
    as present (fail-closed: never overwrite what is there)."""
    try:
        return vstore.load_token(vault, tenant_id=tenant_id, key=key) is not None
    except PermissionError:
        return True


def _take(vault: Any, *, tenant_id: str, key: str, actor: str) -> str | None:
    """Read a single-use vault value once, then revoke it."""
    try:
        value = vstore.load_token(vault, tenant_id=tenant_id, key=key)
    except PermissionError:
        value = None
    vault.revoke(key, actor=actor, tenant_id=tenant_id)
    return value


async def complete_connect(
    conn, vault: Any, *, server_key: str, owner_sub: str, state: str,
    caller: OAuthToolCaller | None = None,
) -> list[dict[str, Any]]:
    """Finish "Kết nối" for the owner who STARTED it (authenticated Portal request):
    single-use state → the stashed code → ``oauth_exchange_code`` → one credential row
    per granted account. Returns the connections' METADATA."""
    row = _consume_state(conn, state=state, owner_sub=owner_sub, server_key=server_key)
    stashed = _take(vault, tenant_id=row["tenant_id"],
                    key=_stash_key(row["tenant_id"], row["state_hash"]), actor=owner_sub)
    verifier = _take(vault, tenant_id=row["tenant_id"], key=row["verifier_ref"],
                     actor=owner_sub) if row["verifier_ref"] else None
    if not stashed or (row["pkce"] and not verifier):
        _finish_state(conn, row["state_hash"], "expired")
        raise VendorOAuthRefused("invalid_state", "Phiên kết nối đã hết hạn — hãy bấm "
                                 "\"Kết nối\" lại.")
    grant = json.loads(stashed)
    args: dict[str, Any] = {"server_key": server_key, "code": grant["code"],
                            "redirect_uri": row["redirect_uri"],
                            "callback": grant.get("callback") or {}}
    if verifier:
        args["code_verifier"] = verifier
    try:
        out = await (caller or get_caller())("oauth_exchange_code", args)
    except Exception as exc:  # guardrail-ignore: recorded + re-raised as a refusal
        _finish_state(conn, row["state_hash"], "refused")
        VENDOR_OAUTH_EVENTS.labels(server_key, "exchange", "refused").inc()
        raise VendorOAuthRefused("vendor_refused", "Hãng từ chối cấp quyền — hãy thử kết nối "
                                 "lại; nếu vẫn lỗi, nhờ Ban công nghệ kiểm tra ứng dụng của "
                                 "hãng.") from exc
    ids: list[str] = []
    created: list[str] = []  # NEW rows: their vault keys die with a rolled-back connect
    try:
        for account in out.get("accounts") or []:
            cred_id, new = vstore.upsert_connection(
                conn, vault, tenant_id=row["tenant_id"], owner_sub=owner_sub,
                server_key=server_key, account=account, label=row["label"],
                consent_text_version=row["consent_text_version"], actor=owner_sub,
                acting_tenant=row["acting_tenant"])
            ids.append(cred_id)
            if new:
                created.append(cred_id)
        if not ids:
            raise VendorOAuthRefused("no_account", "Hãng không cấp quyền tài khoản nào.")
        conn.commit()
    except Exception as exc:  # guardrail-ignore: rollback + vault cleanup, then re-raised
        conn.rollback()
        vstore.discard_tokens(vault, tenant_id=row["tenant_id"], credential_ids=created,
                              actor=owner_sub)
        _finish_state(conn, row["state_hash"], "refused")
        if isinstance(exc, VendorOAuthRefused):
            raise
        if isinstance(exc, (ValueError, KeyError)):
            raise VendorOAuthRefused("vendor_bad_answer", "Hãng trả thông tin tài khoản "
                                     "không hợp lệ.") from exc
        raise
    _finish_state(conn, row["state_hash"], "connected")
    VENDOR_OAUTH_EVENTS.labels(server_key, "exchange", "ok").inc()
    rows = vstore.list_vendor_credentials(conn, tenant_id=row["tenant_id"], owner_sub=owner_sub)
    return [r for r in rows if r["id"] in ids]


def store_static_token(
    conn, vault: Any, *, tenant_id: str, owner_sub: str, server_key: str, account_ref: str,
    account_kind: str | None, secret: str, expires_at: datetime, label: str,
    consent_text_version: str, acting_tenant: str | None = None,
) -> dict[str, Any]:
    """A vendor without OAuth for a direct developer (e.g. a system-user token entered by
    Ban công nghệ): same row shape as an OAuth connection, no refresh."""
    if consent_text_version != CONSENT_TEXT_VERSION:
        raise VendorOAuthRefused("consent_required",
                                 "Chủ sở hữu phải đồng ý văn bản ủy quyền hiện hành.")
    profile = _oauth_profile(conn, server_key)
    if (profile.get("auth") or {}).get("oauth"):
        raise VendorOAuthRefused("use_oauth", f"Hãng {server_key} kết nối bằng OAuth.")
    _check_server(conn, tenant_id=tenant_id, server_key=server_key)
    kinds = list(profile.get("account_kinds") or [])
    kind = account_kind or (kinds[0] if kinds else None)
    if kind not in kinds or kind not in ACCOUNT_KINDS:
        raise VendorOAuthRefused("account_kind", "Loại tài khoản không thuộc hãng này.")
    if not re.match(ACCOUNT_REF_PATTERN, account_ref or ""):
        raise VendorOAuthRefused("account_ref", "Mã tài khoản của hãng không hợp lệ (chỉ là "
                                 "id của hãng, không phải tên hay số điện thoại).")
    now = datetime.now(timezone.utc)
    if expires_at.tzinfo is None or expires_at <= now:
        raise VendorOAuthRefused("invalid_expiry", "Hạn dùng phải ở tương lai (có múi giờ).")
    seconds = int((expires_at - now).total_seconds())
    try:
        cred_id, new = vstore.upsert_connection(
            conn, vault, tenant_id=tenant_id, owner_sub=owner_sub, server_key=server_key,
            account={"account_ref": account_ref, "account_kind": kind, "access_token": secret,
                     "refresh_token": None, "expires_in": seconds, "scopes": []},
            label=label, consent_text_version=consent_text_version, actor=owner_sub,
            acting_tenant=acting_tenant)
    except ValueError as exc:
        conn.rollback()
        raise VendorOAuthRefused("invalid_secret", "Token trống hoặc không hợp lệ.") from exc
    try:
        conn.commit()
    except Exception:  # guardrail-ignore: vault cleanup of a row that never landed, re-raised
        conn.rollback()
        if new:
            vstore.discard_tokens(vault, tenant_id=tenant_id, credential_ids=[cred_id],
                                  actor=owner_sub)
        raise
    VENDOR_OAUTH_EVENTS.labels(server_key, "static_token", "ok").inc()
    return vstore.get_vendor_credential(conn, tenant_id=tenant_id, credential_id=cred_id)


__all__ = ["CALLBACK_PATH", "CONSENT_TEXT", "CONSENT_TEXT_VERSION", "OAUTH_TARGET",
           "REFRESH_LEAD_S", "STATE_TTL_S", "OAuthToolCaller", "VendorOAuthRefused",
           "callback_uri", "clean_callback", "complete_connect", "get_caller", "pkce_pair",
           "set_caller_factory", "stash_callback", "start_connect", "store_static_token",
           "vendor_options"]
