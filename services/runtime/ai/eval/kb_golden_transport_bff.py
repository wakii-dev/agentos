"""BFF OIDC transport for the KB golden runner (TD-1201).

The ROPC client (:class:`.kb_golden_transport.KbChatClient`) logs in with
``POST /api/auth/login``, i.e. Keycloak's direct grant. A realm whose test client has
that grant disabled answers 503 ``login_misconfigured`` — the CI realm does — so a
golden run there had to use a driver outside the repo. This client logs in the way
the Portal does, through the BFF (``services/bff``, ADR-0068):

1. ``GET /bff/auth/oidc/start?next=/`` → 302 to Keycloak (sets the signed OIDC tx
   cookie, ``oidcRoutes.ts``);
2. the Keycloak login page → its ``kc-form-login`` form, posted with the username
   and password (form-encoded, exactly what a browser submits);
3. Keycloak → 302 ``/bff/auth/callback?code=…`` → the BFF exchanges the code and
   sets the session + CSRF cookies (``cookies.ts``: ``[__Host-]agentos_session``
   HttpOnly/signed, ``[__Host-]agentos_csrf`` readable);
4. every turn: ``POST /bff/api/kb/chat`` with the cookies, ``X-CSRF-Token`` = the CSRF
   cookie (double-submit, ``csrf.ts::CSRF_HEADER``) and ``Origin`` = the ingress
   origin (``verifyRequestOrigin`` fails a cookie write without it).

The BFF relays the core's SSE stream byte for byte (``proxy.ts``), so the frames, the
``done`` payload and therefore the recorded turn are identical to the ROPC lane; only
the four hooks of :class:`KbChatClient` differ. ``--base-url`` stays the ``…/api`` URL
of the ingress: the BFF lives at the same origin under ``/bff``.

**Cookies are kept per user, by host, and sent explicitly.** The runner shares one
``httpx.AsyncClient`` across concurrent users; its cookie jar would hand user A's
session cookie to user B's ``/oidc/start`` — and the BFF ends the IdP session of
whatever session cookie that request carries (``endBrowserIdpSessions``), i.e. would
log A out mid-run. An explicit ``Cookie`` header always wins over the jar (the jar
only fills a request that has none), so every request here carries one.

**Hosts are pinned.** A login may only visit the BFF's own host and the ONE IdP host
the BFF's ``/oidc/start`` redirect names; a hop to any other host, or a login form
whose ``action`` points elsewhere, fails loud before the password is sent.

Fail loud: a login that does not end with both cookies raises with the step and the
HTTP status it stopped at (never the password, never a cookie value, never a ``code``).
"""
from __future__ import annotations

import asyncio
import html
import random
import re
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

from .kb_golden_transport import KbChatClient

#: The BFF's public prefix (``config.ts`` ``publicBasePath``) on the ingress origin.
BFF_PREFIX = "/bff"
#: Base names of the BFF cookies (``cookies.ts``); ``__Host-`` is prepended when
#: ``cookieHostPrefix`` is on, so they are matched on the base name.
SESSION_COOKIE = "agentos_session"
CSRF_COOKIE = "agentos_csrf"
#: ``csrf.ts::CSRF_HEADER`` — the double-submit header.
CSRF_HEADER = "X-CSRF-Token"
#: Redirect hops one login may take (start → authorize → … → callback → next).
MAX_HOPS = 8
#: Whole-login attempts on a gateway error / transport fault (busy Keycloak).
LOGIN_ATTEMPTS = 3
_RETRYABLE = frozenset({502, 503, 504})
_FORM_RE = re.compile(r'<form\b[^>]*\bid="kc-form-login"[^>]*>', re.IGNORECASE)
_ACTION_RE = re.compile(r'\baction="([^"]+)"', re.IGNORECASE)


class BffLoginError(RuntimeError):
    """The OIDC login did not end with a BFF session. ``retryable`` ⇒ gateway fault."""

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def _host(url: str) -> str:
    return (urlparse(url).netloc or "").lower()


class _CookieBag:
    """name → value per host, fed from ``Set-Cookie``. Enough for the BFF + Keycloak
    pair: both are served on fixed paths, and a cleared cookie (``Max-Age=0`` or an
    empty value, which is how ``clearCookie`` writes it) is dropped."""

    def __init__(self) -> None:
        self._by_host: dict[str, dict[str, str]] = {}

    def absorb(self, url: str, response: httpx.Response) -> None:
        jar = self._by_host.setdefault(_host(url), {})
        for raw in response.headers.get_list("set-cookie"):
            pair, *attrs = raw.split(";")
            name, _, value = pair.strip().partition("=")
            cleared = any(a.strip().lower() in ("max-age=0", "max-age=-1") for a in attrs)
            if cleared or not value:
                jar.pop(name, None)
            elif name:
                jar[name] = value

    def header(self, url: str) -> str:
        jar = self._by_host.get(_host(url), {})
        return "; ".join(f"{k}={v}" for k, v in jar.items())

    def find(self, url: str, base_name: str) -> str | None:
        for name, value in self._by_host.get(_host(url), {}).items():
            if name == base_name or name.endswith(f"-{base_name}"):
                return value
        return None


def login_form_action(page: str) -> str | None:
    """The ``action`` of Keycloak's ``kc-form-login`` (HTML-unescaped), else ``None``."""
    form = _FORM_RE.search(page)
    if form is None:
        return None
    action = _ACTION_RE.search(form.group(0))
    return html.unescape(action.group(1)) if action else None


class BffKbChatClient(KbChatClient):
    """:class:`KbChatClient` over the BFF: OIDC login, session cookie + CSRF per turn."""

    def __init__(self, client: httpx.AsyncClient, base_url: str, password: str,
                 *, min_interval_s: float = 0.0):
        super().__init__(client, base_url, password, min_interval_s=min_interval_s)
        parsed = urlparse(self._base)
        self._origin = f"{parsed.scheme}://{parsed.netloc}"
        self._bff = f"{self._origin}{BFF_PREFIX}"
        self._bags: dict[str, _CookieBag] = {}

    # ── the transport hooks ──

    async def token(self, username: str) -> str:
        """Ensure a BFF session for ``username``; returns the CSRF token. Cached."""
        async with self._lock:
            bag = self._bags.get(username)
            if bag is None:
                bag = await self._login_with_retry(username)
                self._bags[username] = bag
            return bag.find(self._bff, CSRF_COOKIE) or ""

    async def _auth_headers(self, username: str) -> dict[str, str]:
        csrf = await self.token(username)
        return {"Cookie": self._bags[username].header(self._bff),
                CSRF_HEADER: csrf, "Origin": self._origin}

    def _chat_url(self) -> str:
        return f"{self._bff}/api/kb/chat"

    def _forget(self, username: str) -> None:
        self._bags.pop(username, None)

    def preflight(self) -> tuple[Any, str, Any]:
        """The pre-flight GETs ``{base}/kb/chat-switch/notice`` with a Bearer header;
        here ``base`` is the BFF proxy and :meth:`get` swaps that header for the
        session cookie of the user whose "token" (the CSRF value) it carries."""
        return self, f"{self._bff}/api", self.token

    async def get(self, url: str, *, headers: dict[str, str] | None = None
                  ) -> httpx.Response:
        csrf = (headers or {}).get("Authorization", "").removeprefix("Bearer ")
        bag = next((b for b in self._bags.values()
                    if csrf and b.find(self._bff, CSRF_COOKIE) == csrf), None)
        return await self._client.get(
            url, headers={"Cookie": bag.header(url) if bag else ""})

    # ── login ──

    async def _login_with_retry(self, username: str) -> _CookieBag:
        for attempt in range(1, LOGIN_ATTEMPTS + 1):
            try:
                return await self._login(username)
            except (BffLoginError, httpx.TransportError) as exc:
                retryable = isinstance(exc, httpx.TransportError) or exc.retryable
                if not retryable or attempt == LOGIN_ATTEMPTS:
                    raise
                await asyncio.sleep(2 ** (attempt - 1) * (1 + random.random()))
        raise AssertionError("unreachable")  # pragma: no cover

    async def _send(self, bag: _CookieBag, method: str, url: str,
                    **kwargs: Any) -> httpx.Response:
        headers = {"Cookie": bag.header(url), **kwargs.pop("headers", {})}
        response = await self._client.request(method, url, headers=headers,
                                              follow_redirects=False, **kwargs)
        bag.absorb(url, response)
        return response

    async def _follow(self, bag: _CookieBag, response: httpx.Response, url: str,
                      step: str, hosts: set[str]) -> tuple[httpx.Response, str]:
        """Follow 30x hops (GET) until a non-redirect; returns it and its URL.

        ``hosts`` is the pin set: the BFF host, plus the IdP host learned from the
        FIRST hop off the BFF (the BFF chose it). Any other host raises."""
        for _ in range(MAX_HOPS):
            if response.status_code not in (301, 302, 303, 307, 308):
                return response, url
            url = urljoin(url, response.headers.get("location", ""))
            host = _host(url)
            if host not in hosts:
                if len(hosts) > 1:
                    raise BffLoginError(f"BFF login {step}: redirect to a host outside "
                                        f"the BFF + IdP pair ({host})")
                hosts.add(host)
            response = await self._send(bag, "GET", url)
        raise BffLoginError(f"BFF login {step}: more than {MAX_HOPS} redirects")

    async def _login(self, username: str) -> _CookieBag:
        bag = _CookieBag()
        hosts = {_host(self._bff)}
        start = f"{self._bff}/auth/oidc/start?next=/"
        response, url = await self._follow(
            bag, await self._send(bag, "GET", start), start, "start", hosts)
        action = login_form_action(response.text) if response.status_code == 200 else None
        if action is None:
            raise BffLoginError(
                f"BFF login start: no Keycloak login form (HTTP {response.status_code} "
                f"at {urlparse(url).path})", retryable=response.status_code in _RETRYABLE)
        action = urljoin(url, action)
        if _host(action) != _host(url) or urlparse(action).scheme != urlparse(url).scheme:
            raise BffLoginError(f"BFF login for {username}: the login form posts to "
                                f"another origin ({_host(action)}) — password not sent")
        response = await self._send(bag, "POST", action, data={
            "username": username, "password": self._password, "credentialId": ""})
        if response.status_code == 200:
            # Keycloak re-renders the form on bad credentials / a locked account.
            raise BffLoginError(f"BFF login for {username}: Keycloak refused the "
                                "credentials (login form shown again)")
        response, url = await self._follow(bag, response, action, "callback", hosts)
        if bag.find(self._bff, SESSION_COOKIE) is None \
                or bag.find(self._bff, CSRF_COOKIE) is None:
            error = (parse_qs(urlparse(url).query).get("error") or [""])[0]
            raise BffLoginError(
                f"BFF login for {username}: no session cookie after the callback "
                f"(HTTP {response.status_code} at {urlparse(url).path}"
                f"{f' error={error}' if error else ''})",
                retryable=response.status_code in _RETRYABLE)
        return bag


#: ``--transport`` → client class (``kb_golden_run``).
TRANSPORTS: dict[str, type[KbChatClient]] = {"ropc": KbChatClient, "bff": BffKbChatClient}

__all__ = ["BffKbChatClient", "BffLoginError", "TRANSPORTS", "login_form_action"]
