"""API fetch source — the first GENERIC auth-aware HTTP fetcher (spec
``docs/specs/teams-new-api-fetch-source.html``).

A ``fetch`` op with ``params.source=="api"`` pulls rows from an HTTP API. This module
is the runtime side: an SSRF-guarded ``httpx`` request with auth injected from the vault
(bearer / api_key / basic / oauth2_client_credentials / login_exchange), the response
parsed into a DataFrame, threaded into ``fetch_data[op_id]`` by ``resolve_api_fetch_data``
(mirrors ``resolve_price_fetch_data`` / ``resolve_browser_recording_fetch_data``).

Security (see spec RA-03/04/05):
  * NOT a new op/tool — a source variant of the existing ``fetch`` op. Reuses the shared
    ``SessionVault`` (via :mod:`services.runtime.api_credentials`) for secrets; the spec
    carries only ``auth.secret_ref``, never a raw token.
  * SSRF guard with **IP pinning** (no DNS-rebinding TOCTOU): ``ssrf_check_url`` resolves +
    validates the host ONCE and returns the vetted IP; every request connects to THAT IP
    (``Host`` header + TLS ``sni_hostname`` preserved), so httpx never re-resolves the
    hostname to a different (internal) address between check and connect. https-only (http
    only for an in-cluster mock host); private/loopback/link-local/reserved/metadata IPs
    blocked. Redirects are NOT followed; the token/login URLs are pinned + bounded too.
  * Response bytes are bounded (streamed with a cap) on EVERY request path — the data
    fetch AND the oauth2/login token POSTs — so a hostile endpoint cannot OOM the worker.
  * Tokens for oauth2/login_exchange are minted at run time + cached in the vault with a
    TTL, keyed by a hash of the token-determining config so a re-config forces a re-mint;
    a 401/403 busts the cache + re-mints once.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import socket
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger("agentos.runtime.api_fetch")

API_FETCH_TIMEOUT_DEFAULT = 30          # seconds (schema caps 1..120)
API_FETCH_MAX_BYTES = 64 * 1024 * 1024  # 64 MB data-response cap (== sample upload cap)
API_TOKEN_MAX_BYTES = 4 * 1024 * 1024   # 4 MB cap for oauth2/login token responses
API_FETCH_ROW_CAP = 100_000            # max rows materialized from one response
_OAUTH_REFRESH_BUFFER = 60             # re-acquire this many seconds before expiry
# http (not https) is allowed ONLY for these in-cluster mock hosts (deterministic e2e).
_ALLOWED_HTTP_HOSTS = {"mock-portal", "mock-api"}


class ApiFetchError(Exception):
    """A user-renderable API-fetch failure (bad url/auth/response). Non-retryable
    (⊂ Exception, not a transient) — surfaces as the op's honest error, never a 500.

    ``reason`` is a bounded, by-construct category (``ssrf``/``oversize``/``redirect``/
    ``error``) set at the raise site so callers (e.g. document metrics) classify a
    failure WITHOUT brittle substring matching on the message text."""

    def __init__(self, message: str, *, reason: str = "error") -> None:
        self.reason = reason
        super().__init__(message)


def _safe_url(raw_url: str) -> str:
    """A URL with the query string stripped — for user-facing errors/logs (a credential a
    user mistakenly put in ``?api_key=…`` must not echo into the op's run output)."""
    return (raw_url or "").split("?", 1)[0]


# ── SSRF guard with IP pinning (RA-05) ────────────────────────────────────────


def ssrf_check_url(raw_url: str, *, allow_public_http: bool = False) -> str:
    """Validate ``raw_url`` and RETURN the vetted public IP to pin the connection to.

    https-only (http only for an explicit in-cluster mock host); every resolved IP must be
    public (block private/loopback/link-local/reserved/multicast — covers cloud-metadata
    ``169.254.169.254`` + IPv6 ULA/link-local). Returns the FIRST vetted IP so the caller
    connects to it directly (no DNS re-resolution → no rebinding TOCTOU). Raises
    :class:`ApiFetchError` on any violation."""
    if not raw_url or not isinstance(raw_url, str):
        raise ApiFetchError("URL trống.")
    parsed = urlparse(raw_url.strip())
    host = parsed.hostname
    if parsed.scheme not in ("https", "http") or not host:
        raise ApiFetchError(f"URL không hợp lệ (cần http/https + host): {_safe_url(raw_url)!r}")
    if parsed.scheme == "http" and host not in _ALLOWED_HTTP_HOSTS and not allow_public_http:
        raise ApiFetchError("Chỉ chấp nhận https (http chỉ cho mock nội bộ).")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except OSError as exc:
        raise ApiFetchError(f"Không phân giải được host {host!r}: {exc}") from exc
    vetted: str | None = None
    for info in infos:
        ip_str = info[4][0]
        if _ip_is_blocked(ip_str, host, allow_private=False):
            raise ApiFetchError(
                f"URL trỏ tới địa chỉ nội bộ/không cho phép ({ip_str}) — bị chặn (SSRF).",
                reason="ssrf",
            )
        if vetted is None:
            vetted = ip_str
    if vetted is None:
        raise ApiFetchError(f"Không phân giải được host {host!r}.")
    return vetted


def _ip_is_blocked(ip_str: str, host: str, *, allow_private: bool) -> bool:
    """Classify one resolved address. ``True`` ⇒ refuse the connection.

    ONE place decides what "internal" means, shared by the public check
    (:func:`ssrf_check_url`) and the operator-allowlisted in-cluster check
    (:func:`ssrf_check_internal_url`). ``allow_private`` only ever relaxes the
    RFC1918 / ULA classes: loopback, link-local (incl. cloud metadata
    ``169.254.169.254``), reserved, multicast and the unspecified address stay
    blocked for EVERY caller — a host allowlist is permission to reach a private
    network, never permission to reach this pod or the instance-metadata service.
    """
    try:
        ip = ipaddress.ip_address(ip_str.split("%", 1)[0])  # strip fe80::1%eth0 scope
    except ValueError:
        raise ApiFetchError(f"Địa chỉ IP không hợp lệ cho {host!r}.")
    mapped = getattr(ip, "ipv4_mapped", None)
    always = (ip.is_loopback or ip.is_link_local or ip.is_reserved
              or ip.is_multicast or ip.is_unspecified)
    if mapped is not None:
        always = always or (mapped.is_loopback or mapped.is_link_local
                            or mapped.is_reserved)
    if always:
        return True
    private = ip.is_private or (mapped is not None and mapped.is_private)
    return bool(private and not allow_private)


def ssrf_check_internal_url(raw_url: str) -> str:
    """Vetted, pinned IP for an **operator-allowlisted** internal endpoint.

    Same contract as :func:`ssrf_check_url` (resolve once, return the IP the caller
    must connect to, no DNS-rebinding window) with exactly ONE relaxation: a
    private/ULA address is permitted, and plain ``http`` is permitted. That is the
    minimum needed to reach an in-cluster or on-prem system (a Kong route, the QMS
    service) which by definition does not resolve to a public address.

    This is NOT reachable from user input: the caller must have matched the host
    against an explicit env allowlist (``AGENTOS_KB_CONNECTOR_TRUSTED_HOSTS``)
    first, and that allowlist is empty by default — fail-closed.
    """
    if not raw_url or not isinstance(raw_url, str):
        raise ApiFetchError("URL trống.")
    parsed = urlparse(raw_url.strip())
    host = parsed.hostname
    if parsed.scheme not in ("https", "http") or not host:
        raise ApiFetchError(f"URL không hợp lệ (cần http/https + host): {_safe_url(raw_url)!r}")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except OSError as exc:
        raise ApiFetchError(f"Không phân giải được host {host!r}: {exc}") from exc
    vetted: str | None = None
    for info in infos:
        ip_str = info[4][0]
        if _ip_is_blocked(ip_str, host, allow_private=True):
            raise ApiFetchError(
                f"URL trỏ tới địa chỉ không cho phép ({ip_str}) — bị chặn (SSRF).",
                reason="ssrf",
            )
        if vetted is None:
            vetted = ip_str
    if vetted is None:
        raise ApiFetchError(f"Không phân giải được host {host!r}.")
    return vetted


async def _pinned_request(
    client: Any, method: str, raw_url: str, *, cap: int,
    headers: dict[str, str] | None = None, params: Any = None,
    json_body: Any = None, data: Any = None, auth: Any = None,
) -> tuple[int, bytes]:
    """SSRF-pinned, byte-bounded request → ``(status_code, content)``.

    Pins the connection to the vetted IP (``ssrf_check_url``) while preserving the original
    ``Host`` header + TLS SNI (no DNS rebinding); streams the body with a hard ``cap`` so a
    hostile endpoint can't OOM the worker; refuses to follow a redirect. Does NOT raise on
    an HTTP status (the caller decides — needed for the 401-retry); raises only on
    SSRF/oversize/redirect/transport."""
    from services.runtime.tools.http_gateway import HttpFetchPolicy, fetch
    result = await fetch(
        client, method, raw_url, cap=cap, policy=HttpFetchPolicy(redirect="reject"),
        headers=headers, params=params, json_body=json_body, data=data, auth=auth,
    )
    # The api path rejects redirects (final url == request url) and never needs the
    # server content-type, so keep its (status, bytes) contract unchanged.
    return result.status_code, result.body


# ── auth (RA-03/RA-04) ────────────────────────────────────────────────────────


def _config_variant(auth: dict) -> str:
    """A short hash of the token-DETERMINING config so a cached minted token is invalidated
    when the user repoints token_url / narrows scope / changes login user (RA-04 hazard)."""
    atype = auth.get("type")
    if atype == "oauth2_client_credentials":
        keys = ("token_url", "client_id", "scope")
    else:  # login_exchange
        keys = ("login_url", "username", "token_json_path")
    payload = json.dumps({k: auth.get(k) for k in keys}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


async def _acquire_oauth2_token(
    auth: dict, *, tenant_id: str, op_ref: str, worker_id: str, vault: Any,
    force_refresh: bool = False,
) -> str:
    """OAuth2 client-credentials: reuse a cached token (keyed by config variant) unless
    ``force_refresh``, else POST the token endpoint (SSRF-pinned + bounded) and cache it."""
    import httpx

    from ..api_credentials import cache_access_token, load_api_secret, load_cached_token

    access = {"caller_kind": "service", "caller_worker_id": worker_id}
    variant = _config_variant(auth)
    if not force_refresh:
        cached = load_cached_token(vault, tenant_id=tenant_id, op_ref=op_ref, variant=variant, **access)
        if cached:
            return cached
    client_secret = load_api_secret(
        vault, tenant_id=tenant_id, op_ref=op_ref, kind="client_secret", **access)
    if not client_secret:
        raise ApiFetchError("Thiếu client_secret cho OAuth2 (chưa lưu vào vault).")
    form = {"grant_type": "client_credentials", "client_id": auth.get("client_id") or "",
            "client_secret": client_secret}
    if auth.get("scope"):
        form["scope"] = auth["scope"]
    async with httpx.AsyncClient(timeout=API_FETCH_TIMEOUT_DEFAULT, follow_redirects=False) as client:
        status, content = await _pinned_request(
            client, "POST", auth.get("token_url") or "", cap=API_TOKEN_MAX_BYTES, data=form)
    if status >= 400:
        raise ApiFetchError(f"OAuth2 token endpoint trả {status}.")
    token = (json.loads(content.decode("utf-8")) or {}).get("access_token")
    if not token:
        raise ApiFetchError("OAuth2 response thiếu access_token.")
    payload = json.loads(content.decode("utf-8"))
    ttl = int(payload.get("expires_in") or 3600) - _OAUTH_REFRESH_BUFFER
    cache_access_token(vault, tenant_id=tenant_id, op_ref=op_ref, token=token,
                       ttl_seconds=max(1, ttl), worker_id=worker_id, variant=variant)
    return token


async def _acquire_login_token(
    auth: dict, *, tenant_id: str, op_ref: str, worker_id: str, vault: Any,
    force_refresh: bool = False,
) -> str:
    """login_exchange: reuse a cached token unless ``force_refresh``, else POST
    {username,password} to the login endpoint (SSRF-pinned + bounded) and extract the token
    via ``token_json_path``, then cache it."""
    import httpx

    from ..api_credentials import cache_access_token, load_api_secret, load_cached_token

    access = {"caller_kind": "service", "caller_worker_id": worker_id}
    variant = _config_variant(auth)
    if not force_refresh:
        cached = load_cached_token(vault, tenant_id=tenant_id, op_ref=op_ref, variant=variant, **access)
        if cached:
            return cached
    password = load_api_secret(
        vault, tenant_id=tenant_id, op_ref=op_ref, kind="login_password", **access)
    if not password:
        raise ApiFetchError("Thiếu mật khẩu đăng nhập (chưa lưu vào vault).")
    async with httpx.AsyncClient(timeout=API_FETCH_TIMEOUT_DEFAULT, follow_redirects=False) as client:
        status, content = await _pinned_request(
            client, "POST", auth.get("login_url") or "", cap=API_TOKEN_MAX_BYTES,
            json_body={"username": auth.get("username") or "", "password": password})
    if status >= 400:
        raise ApiFetchError(f"Login endpoint trả {status}.")
    token = _dig(json.loads(content.decode("utf-8")), auth.get("token_json_path") or "token")
    if not token or not isinstance(token, str):
        raise ApiFetchError(
            f"Không tìm thấy token tại '{auth.get('token_json_path')}' trong response đăng nhập.")
    cache_access_token(vault, tenant_id=tenant_id, op_ref=op_ref, token=token,
                       ttl_seconds=3600 - _OAUTH_REFRESH_BUFFER, worker_id=worker_id, variant=variant)
    return token


async def _build_auth(
    auth: dict | None, *, tenant_id: str, op_ref: str, worker_id: str, vault: Any,
    force_refresh: bool = False,
) -> tuple[dict[str, str], Any]:
    """Return ``(extra_headers, httpx_auth)`` for the configured auth type. The raw secret
    is loaded from the vault here and injected — it is never in the spec. ``force_refresh``
    re-mints an oauth2/login token (used on a 401 retry)."""
    auth = auth or {}
    atype = auth.get("type") or "none"
    if atype == "none":
        return {}, None
    if vault is None:
        raise ApiFetchError("Không có vault để đọc thông tin xác thực.")
    from ..api_credentials import load_api_secret
    access = {"caller_kind": "service", "caller_worker_id": worker_id}

    if atype == "bearer":
        token = load_api_secret(vault, tenant_id=tenant_id, op_ref=op_ref, kind="token", **access)
        if not token:
            raise ApiFetchError("Thiếu bearer token (chưa lưu vào vault).")
        return {"Authorization": f"Bearer {token}"}, None
    if atype == "api_key":
        secret = load_api_secret(vault, tenant_id=tenant_id, op_ref=op_ref, kind="token", **access)
        header_name = (auth.get("header_name") or "").strip()
        if not header_name:
            raise ApiFetchError("Thiếu tên header cho API key.")
        if not secret:
            raise ApiFetchError("Thiếu giá trị API key (chưa lưu vào vault).")
        return {header_name: secret}, None
    if atype == "basic":
        import httpx
        password = load_api_secret(vault, tenant_id=tenant_id, op_ref=op_ref, kind="basic_password", **access)
        if not password:
            raise ApiFetchError("Thiếu mật khẩu Basic auth (chưa lưu vào vault).")
        return {}, httpx.BasicAuth(auth.get("username") or "", password)
    if atype == "oauth2_client_credentials":
        token = await _acquire_oauth2_token(
            auth, tenant_id=tenant_id, op_ref=op_ref, worker_id=worker_id, vault=vault, force_refresh=force_refresh)
        return {"Authorization": f"Bearer {token}"}, None
    if atype == "login_exchange":
        token = await _acquire_login_token(
            auth, tenant_id=tenant_id, op_ref=op_ref, worker_id=worker_id, vault=vault, force_refresh=force_refresh)
        return {"Authorization": f"Bearer {token}"}, None
    raise ApiFetchError(f"Kiểu xác thực không hỗ trợ: {atype!r}")


# ── response → DataFrame ──────────────────────────────────────────────────────


def _dig(obj: Any, path: str) -> Any:
    """Walk a dot-path (``data.rates``) into a nested dict; empty path → obj itself."""
    cur = obj
    for part in (p for p in (path or "").split(".") if p):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _parse_to_frame(content: bytes, *, response_format: str, record_path: str | None):
    """Parse raw response bytes into a row-capped DataFrame. json → ``record_path`` →
    list-of-dicts (or a single dict → one row); csv/tsv/xlsx → the ONE robust shared
    reader (encoding+delimiter detection), consistent with the picker/join/dry-run/run."""
    import pandas as pd

    from services.runtime.csv_io import read_csv_robust, read_excel_robust

    fmt = (response_format or "json").lower()
    if fmt == "json":
        try:
            obj = json.loads(content.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ApiFetchError(f"Response không phải JSON hợp lệ: {exc}") from exc
        node = _dig(obj, record_path or "")
        if node is None:
            raise ApiFetchError(f"Không tìm thấy dữ liệu tại record_path '{record_path}'.")
        if isinstance(node, list):
            frame = pd.DataFrame(node)
        elif isinstance(node, dict):
            frame = pd.DataFrame([node])  # a single object → one row
        else:
            raise ApiFetchError("record_path không trỏ tới mảng/đối tượng JSON.")
    elif fmt in ("csv", "tsv"):
        # ONE robust reader: detect encoding+delimiter instead of assuming comma. The old
        # bare ``pd.read_csv`` mis-parsed a TSV response (tabs kept inside a single comma
        # 'column') AND diverged from the picker/join/dry-run/run readers. ``max_rows``
        # caps the read at the row budget up front.
        frame = read_csv_robust(content, max_rows=API_FETCH_ROW_CAP)
    elif fmt == "xlsx":
        frame = read_excel_robust(content, max_rows=API_FETCH_ROW_CAP)
    else:
        raise ApiFetchError(f"response_format không hỗ trợ: {response_format!r}")
    if len(frame) > API_FETCH_ROW_CAP:
        frame = frame.head(API_FETCH_ROW_CAP)
    return frame


# ── public fetch ──────────────────────────────────────────────────────────────


async def fetch_api_to_frame(
    params: dict, *, tenant_id: str, worker_id: str, op_id: str, vault: Any = None,
):
    """Execute the api fetch described by a fetch op's ``params`` → a DataFrame.

    SSRF-pins the url, injects auth from the vault, makes ONE bounded request; for a minted
    token (oauth2/login) a 401/403 busts the cache + re-mints once. Raises
    :class:`ApiFetchError` on any user-facing failure."""
    import httpx

    from ..api_credentials import op_ref as _op_ref

    url = (params.get("url") or "").strip()
    method = (params.get("method") or "GET").upper()
    timeout = int(params.get("timeout_seconds") or API_FETCH_TIMEOUT_DEFAULT)
    op_ref = _op_ref(worker_id, op_id)
    auth_cfg = params.get("auth") or {}
    base_headers = params.get("headers") or {}
    query = params.get("query") or None
    body = params.get("body") if method in ("POST", "PUT") else None
    minted = auth_cfg.get("type") in ("oauth2_client_credentials", "login_exchange")

    async def _attempt(force_refresh: bool) -> tuple[int, bytes]:
        extra_headers, httpx_auth = await _build_auth(
            auth_cfg, tenant_id=tenant_id, op_ref=op_ref, worker_id=worker_id,
            vault=vault, force_refresh=force_refresh)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            return await _pinned_request(
                client, method, url, cap=API_FETCH_MAX_BYTES,
                headers={**base_headers, **extra_headers}, params=query, json_body=body,
                auth=httpx_auth)

    status, content = await _attempt(force_refresh=False)
    if status in (401, 403) and minted:
        status, content = await _attempt(force_refresh=True)  # token expired early → re-mint once
    if status >= 400:
        raise ApiFetchError(f"API trả mã lỗi {status} cho {_safe_url(url)}.")

    return _parse_to_frame(
        content, response_format=params.get("response_format") or "json",
        record_path=params.get("record_path"))


# ── resolver (wired in workflow.py, mirrors resolve_price_fetch_data) ──────────


async def resolve_api_fetch_data(
    skill_spec: dict, fetch: dict | None, *, run_id, task_id, inputs: dict, store,
    tenant_id: str | None = None,
) -> dict:
    """Run every ``source=="api"`` fetch op in ``skill_spec`` and inject the fetched rows
    as the op's ``fetch_data[op_id]`` frame. No-op unless the spec carries such an op; an
    op already supplied (a trial fixture) is left untouched (fail-closed mock at trial)."""
    ops = (skill_spec or {}).get("operations") or []
    api_ops = [
        op for op in ops
        if op.get("kind") == "fetch" and (op.get("params") or {}).get("source") == "api"
    ]
    if not api_ops:
        return dict(fetch or {})

    worker_id = (skill_spec or {}).get("skill_id") or "skill"
    tid = tenant_id
    if not tid and run_id:
        try:
            run = store.get_run(run_id)
            tid = run.get("tenant_id") if isinstance(run, dict) else None
        except Exception:  # noqa: BLE001 - tenant lookup is best-effort
            tid = None
    vault = None
    if any((op.get("params") or {}).get("auth", {}).get("type", "none") != "none" for op in api_ops):
        from ..session_vault import SessionVault
        vault = SessionVault()

    out = dict(fetch or {})
    fetch_data = dict(out.get("fetch_data") or {})
    for op in api_ops:
        op_id = op.get("id")
        if op_id in fetch_data:
            continue  # already supplied (fixture snapshot in a trial)
        frame = await fetch_api_to_frame(
            dict(op.get("params") or {}), tenant_id=tid or "__legacy__",
            worker_id=worker_id, op_id=op_id, vault=vault)
        if frame is None or len(frame) == 0:
            raise ApiFetchError(
                f"API fetch {op_id!r} không trả dòng nào — từ chối tạo bảng rỗng.")
        fetch_data[op_id] = frame
    out["fetch_data"] = fetch_data
    return out


__all__ = ["ApiFetchError", "ssrf_check_url", "ssrf_check_internal_url",
           "fetch_api_to_frame", "resolve_api_fetch_data"]
