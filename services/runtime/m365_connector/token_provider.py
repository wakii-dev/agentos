"""Token providers (spec R-4).

:class:`StaticTokenProvider` — the caller already holds a token (the probe script
obtained it by device-code sign-in; a test passes a literal).
:class:`RefreshTokenProvider` — OAuth2 ``refresh_token`` grant (spec mail-worker R-5).
Graph rotates the refresh token on every refresh; the new one is handed to an injected
``persist`` callable BEFORE the access token is used, and a persist failure is fatal.

The token is a secret: it is never part of ``repr``/``str``, so it cannot leak through a
log line, an exception message or a debugger's pretty-printer.
"""
from __future__ import annotations

import inspect
import json as _json
import time
from typing import Any, Awaitable, Callable, Sequence
from urllib.parse import quote, urlencode

from .connector import M365Error, Transport
from .metrics import M365_TOKEN_REFRESH

_MODES = ("delegated", "app_only")


class StaticTokenProvider:
    """Hands out one fixed bearer token."""

    __slots__ = ("_token", "mode")

    def __init__(self, token: str, *, mode: str = "delegated") -> None:
        token = (token or "").strip()
        if not token:
            raise ValueError("token must be a non-empty string")
        if mode not in _MODES:
            raise ValueError(f"mode must be one of {_MODES}")
        self._token = token
        self.mode = mode

    async def get_token(self, scopes: Sequence[str]) -> str:  # noqa: ARG002 - fixed token
        return self._token

    def __repr__(self) -> str:
        return f"StaticTokenProvider(mode={self.mode!r}, token=<redacted>)"

    __str__ = __repr__


TOKEN_HOST = "login.microsoftonline.com"
#: Refresh this many seconds before the access token's stated expiry.
REFRESH_SKEW_S = 300
_TOKEN_CAP = 64 * 1024
PersistFn = Callable[[str], "Awaitable[None] | None"]


class RefreshTokenProvider:
    """Delegated token via the refresh-token grant, cached until shortly before expiry.

    ``persist(new_refresh_token)`` (sync or async) must durably store the rotated token;
    if it raises, this provider raises ``M365Error(reason="config")`` and keeps NO
    access token, so nothing is sent on a token whose successor was lost.
    """

    mode = "delegated"

    def __init__(
        self, *, transport: Transport, tenant: str, client_id: str, client_secret: str,
        refresh_token: str, persist: PersistFn, scopes: Sequence[str] = (),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        for name, value in (("tenant", tenant), ("client_id", client_id),
                            ("client_secret", client_secret),
                            ("refresh_token", refresh_token)):
            if not str(value or "").strip():
                raise ValueError(f"{name} must be a non-empty string")
        if not callable(persist):
            raise ValueError("persist must be callable")
        self._transport = transport
        self._url = (f"https://{TOKEN_HOST}/{quote(tenant.strip(), safe='')}"
                     "/oauth2/v2.0/token")
        self._client_id = client_id.strip()
        self._secret = client_secret
        self._refresh = refresh_token.strip()
        self._persist = persist
        self._scopes = tuple(scopes)
        self._clock = clock
        self._access: str | None = None
        self._expires_at = 0.0
        self._broken = False

    async def get_token(self, scopes: Sequence[str]) -> str:
        if self._broken:
            raise M365Error("token refresh failed earlier; provider is disabled",
                            reason="config")
        if self._access is not None and self._clock() < self._expires_at:
            return self._access
        return await self._do_refresh(scopes)

    async def _do_refresh(self, scopes: Sequence[str]) -> str:
        self._access = None
        wanted = " ".join(dict.fromkeys([*self._scopes, *scopes, "offline_access"]))
        form = urlencode({"grant_type": "refresh_token", "client_id": self._client_id,
                          "client_secret": self._secret, "refresh_token": self._refresh,
                          "scope": wanted})
        try:
            result = await self._transport.request(
                "POST", self._url,
                headers={"Content-Type": "application/x-www-form-urlencoded",
                         "Accept": "application/json"},
                json=None, params=None, cap=_TOKEN_CAP, retry=False, data=form)
        except TypeError:
            M365_TOKEN_REFRESH.labels(outcome="error").inc()
            raise M365Error("transport does not accept a form body ('data')",
                            reason="config") from None
        data = self._parse(result.body)
        if result.status_code != 200:
            M365_TOKEN_REFRESH.labels(outcome="rejected").inc()
            code = "".join(c for c in str(data.get("error") or "") if c.isalnum() or c == "_")
            raise M365Error(f"token refresh rejected ({result.status_code})"
                            f"{f' [{code[:64]}]' if code else ''}",
                            reason="auth", status=result.status_code, code=code[:64])
        access, new_refresh = data.get("access_token"), data.get("refresh_token")
        if not isinstance(access, str) or not access or \
                not isinstance(new_refresh, str) or not new_refresh:
            M365_TOKEN_REFRESH.labels(outcome="error").inc()
            raise M365Error("token response lacks access_token or refresh_token",
                            reason="payload", status=result.status_code)
        try:
            outcome = self._persist(new_refresh)
            if inspect.isawaitable(outcome):
                await outcome
        except Exception as exc:  # noqa: BLE001 - re-raised as a bounded error
            self._broken = True
            M365_TOKEN_REFRESH.labels(outcome="persist_failed").inc()
            # ``from None``: the writer's exception text could echo the token.
            raise M365Error(f"could not persist the rotated refresh token "
                            f"({type(exc).__name__})", reason="config") from None
        self._refresh = new_refresh
        try:
            ttl = max(0, int(data.get("expires_in") or 0))
        except (TypeError, ValueError):
            ttl = 0
        self._access = access
        self._expires_at = self._clock() + max(0, ttl - REFRESH_SKEW_S)
        M365_TOKEN_REFRESH.labels(outcome="ok").inc()
        return access

    @staticmethod
    def _parse(body: bytes) -> dict[str, Any]:
        try:
            data = _json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def __repr__(self) -> str:
        return f"RefreshTokenProvider(mode={self.mode!r}, tokens=<redacted>)"

    __str__ = __repr__
