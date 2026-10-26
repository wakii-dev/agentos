"""Profile side of the hidden OAuth tools (``vr_oauth``): the ``auth.oauth`` rules checked
at start-up, the RFC 6749 defaults, the vendor-answer normaliser and the two transports
the OAuth requests ride (form re-encoding under the allow-list, host-routed egress).

Generic — no vendor name; split from ``vr_oauth`` (code-health §6.2).
"""
from __future__ import annotations

import json
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx2
from agentos_mcp_sdk.contract import ToolFailure
from vr_egress import IN_CLUSTER_SUFFIX, proxied_transport
from vr_mapping import check_template, lookup, query_value
from vr_profile import Profile, ProfileError

_SAFE_PATH = re.compile(r"^(/[A-Za-z0-9_~{}-][A-Za-z0-9_.~{}-]*)+/?$")
#: Marker header: re-encode this request's JSON body as a form (stripped before sending).
FORM_MARKER = "x-agentos-encode-form"
_FORM_MARKER = FORM_MARKER

STANDARD_RETURNS = {"access_token": "$.access_token", "refresh_token": "$.refresh_token",
                    "expires_in": "$.expires_in", "scope": "$.scope"}
STANDARD_AUTHORIZE = {"response_type": {"$const": "code"}, "client_id": "$.client_id",
                      "redirect_uri": "$.redirect_uri", "scope": "$.scope", "state": "$.state",
                      "code_challenge": "$.code_challenge",
                      "code_challenge_method": "$.code_challenge_method"}
STANDARD_EXCHANGE = {"method": "POST", "encoding": "form", "returns": STANDARD_RETURNS,
                     "params": {"grant_type": {"$const": "authorization_code"},
                                "code": "$.code", "redirect_uri": "$.redirect_uri",
                                "client_id": "$.client_id", "client_secret": "$.client_secret",
                                "code_verifier": "$.code_verifier"}}
STANDARD_REFRESH = {"method": "POST", "encoding": "form", "returns": STANDARD_RETURNS,
                    "params": {"grant_type": {"$const": "refresh_token"},
                               "refresh_token": "$.refresh_token", "client_id": "$.client_id",
                               "client_secret": "$.client_secret"}}

class FormEncodingTransport(httpx2.AsyncBaseTransport):
    """``Upstream`` sends JSON bodies only; a request carrying :data:`_FORM_MARKER` has its
    JSON object body re-encoded as ``application/x-www-form-urlencoded`` (OAuth token
    endpoints, RFC 6749 §4.1.3). Sits UNDER :class:`GuardedTransport`, so the allow-list
    check and the response capture are unchanged."""

    def __init__(self, inner: httpx2.AsyncBaseTransport) -> None:
        self._inner = inner

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if _FORM_MARKER not in request.headers:
            return await self._inner.handle_async_request(request)
        fields = json.loads(request.content or b"{}")
        body = urlencode({k: query_value(v) for k, v in fields.items()}).encode("ascii")
        headers = [(k, v) for k, v in request.headers.multi_items()
                   if k.lower() not in (_FORM_MARKER, "content-type", "content-length")]
        headers.append(("content-type", "application/x-www-form-urlencoded"))
        rebuilt = httpx2.Request(request.method, request.url, headers=headers, content=body,
                                 extensions=request.extensions)
        return await self._inner.handle_async_request(rebuilt)

    async def aclose(self) -> None:
        await self._inner.aclose()


class HostRoutedTransport(httpx2.AsyncBaseTransport):
    """Token hosts differ from the API host: in-zone (``*.svc.cluster.local``) requests go
    direct, every other host through the egress proxy — and without a proxy they are
    refused (no direct Internet egress, fail-closed)."""

    def __init__(self, egress_proxy: str | None) -> None:
        self._direct = proxied_transport(None)
        self._proxied = proxied_transport(egress_proxy) if egress_proxy else None

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.host.lower().endswith(IN_CLUSTER_SUFFIX):
            return await self._direct.handle_async_request(request)
        if self._proxied is None:
            raise ToolFailure("internal", "Máy chủ công cụ chưa có egress proxy cho máy chủ "
                                          "OAuth của hãng.")
        return await self._proxied.handle_async_request(request)

    async def aclose(self) -> None:
        await self._direct.aclose()
        if self._proxied is not None:
            await self._proxied.aclose()


@dataclass(frozen=True)
class OAuthSpec:
    """``auth.oauth`` of one profile, checked once at start-up."""
    raw: dict[str, Any]
    authorize: dict[str, Any]
    exchange: dict[str, Any]
    upgrade: dict[str, Any] | None
    refresh: dict[str, Any] | None
    revoke: dict[str, Any] | None
    accounts: dict[str, Any] | None
    callback_params: tuple[str, ...]


def _check_request(key: str, name: str, req: Any) -> dict[str, Any]:
    where = f"{key}.auth.oauth.{name}"
    if not isinstance(req, dict) or req.get("method") not in ("GET", "POST", "DELETE"):
        raise ProfileError(f"{where}: method must be GET, POST or DELETE")
    if req.get("path") is not None and not _SAFE_PATH.match(str(req["path"])):
        raise ProfileError(f"{where}: path must be an absolute template without '..'")
    if req.get("url_from", "token_url") not in ("token_url", "base_url"):
        raise ProfileError(f"{where}: url_from must be token_url or base_url")
    try:
        check_template(req.get("params") or {}, f"{where}.params")
        check_template(req.get("returns") or {}, f"{where}.returns")
        for header, ref in (req.get("headers") or {}).items():
            check_template(ref, f"{where}.headers.{header}")
    except ValueError as exc:
        raise ProfileError(str(exc)) from exc
    return req


def oauth_spec(profile: Profile) -> OAuthSpec | None:
    """The profile's OAuth rules, or ``None`` when it has no ``auth.oauth`` (a vendor
    whose token is entered through the vault, e.g. a system-user token)."""
    raw = profile.auth.get("oauth")
    if raw is None:
        return None
    key = profile.server_key
    refresh = None
    if raw.get("refresh", "none") != "none":
        refresh = _check_request(key, "refresh_request",
                                 raw.get("refresh_request") or STANDARD_REFRESH)
    accounts = raw.get("accounts")
    if accounts is not None:
        try:
            check_template(accounts.get("list"), f"{key}.auth.oauth.accounts.list")
            check_template(accounts.get("map"), f"{key}.auth.oauth.accounts.map")
            check_template((accounts.get("request") or {}).get("query") or {},
                           f"{key}.auth.oauth.accounts.request.query")
        except ValueError as exc:
            raise ProfileError(str(exc)) from exc
        if accounts.get("from") == "request" and not _SAFE_PATH.match(
                str((accounts.get("request") or {}).get("path") or "")):
            raise ProfileError(f"{key}.auth.oauth.accounts.request.path is required")
    try:
        check_template(raw.get("authorize_params") or STANDARD_AUTHORIZE,
                       f"{key}.auth.oauth.authorize_params")
    except ValueError as exc:
        raise ProfileError(str(exc)) from exc
    return OAuthSpec(
        raw=raw, authorize=raw.get("authorize_params") or STANDARD_AUTHORIZE,
        exchange=_check_request(key, "exchange", raw.get("exchange") or STANDARD_EXCHANGE),
        upgrade=_check_request(key, "upgrade", raw["upgrade"]) if raw.get("upgrade") else None,
        refresh=refresh,
        revoke=_check_request(key, "revoke", raw["revoke"]) if raw.get("revoke") else None,
        accounts=accounts, callback_params=tuple(raw.get("callback_params") or ()))


def _seconds(value: Any) -> int | None:
    """A vendor duration (int, float or digit string) → whole seconds, else ``None``."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value.isdigit():
            return None
    try:
        out = int(float(value))
    except (TypeError, ValueError):
        return None
    return out if out > 0 else None


def token_value(value: Any, what: str, key: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 4096 or \
            any(c in value for c in "\r\n\t "):
        raise ToolFailure("upstream_bad_response",
                          f"Hãng {key} không trả {what} hợp lệ.")
    return value.strip()


def _scopes(value: Any) -> list[str]:
    if isinstance(value, str):
        items = re.split(r"[\s,]+", value)
    elif isinstance(value, list):
        items = [str(v) for v in value if isinstance(v, (str, int))]
    else:
        items = []
    return sorted({s for s in (i.strip() for i in items) if s})[:64]


def normalise_tokens(answer: Any, returns: Mapping[str, Any], key: str) -> dict[str, Any]:
    """The normalised token fields of one vendor answer (``expires_*`` → seconds)."""
    doc = answer if isinstance(answer, dict) else {}

    def get(name: str) -> Any:
        ref = returns.get(name)
        return lookup(doc, ref) if ref else None

    now = int(time.time())

    def ttl(in_name: str, at_name: str) -> int | None:
        seconds = _seconds(get(in_name))
        if seconds is None:
            at = _seconds(get(at_name))
            seconds = (at - now) if at is not None and at > now else None
        return seconds

    refresh = get("refresh_token")
    return {
        "access_token": token_value(get("access_token"), "access token", key),
        "refresh_token": token_value(refresh, "refresh token", key) if refresh else None,
        "expires_in": ttl("expires_in", "expires_at"),
        "refresh_expires_in": ttl("refresh_expires_in", "refresh_expires_at"),
        "scopes": _scopes(get("scope")),
        "_account_ref": get("account_ref"),
        "_display_name": get("display_name"),
    }


__all__ = ["FORM_MARKER", "STANDARD_AUTHORIZE", "STANDARD_EXCHANGE", "STANDARD_REFRESH",
           "STANDARD_RETURNS", "FormEncodingTransport", "HostRoutedTransport", "OAuthSpec",
           "normalise_tokens", "oauth_spec", "token_value"]
