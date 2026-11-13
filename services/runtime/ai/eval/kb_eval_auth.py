"""Credentials + host trust for the KB eval runners — ONE rule, ONE home (R-11).

Three CLIs log into a KB deployment: ``kb_golden_run`` (golden replay),
``kb_release_check`` (release verdict) and ``kb_load_test``. The rule cannot live
inside any one of them, because the second copy is exactly how "TLS off" and "a
password may be defaulted" start disagreeing about what counts as *local* — so it
lives here and every runner imports it.

Two facts, one allowlist:

* :func:`tls_verify_for` — verification is disabled ONLY for the local
  self-signed kind ingress. Any other host keeps it on, so pointing a runner at a
  shared environment can never silently downgrade.
* :func:`resolve_password` — ``--password`` → :data:`PASSWORD_ENV` → ``demo``
  **for a local dev host only**. A non-local host with no password raises:
  inventing a credential against a shared environment either locks a real
  account out or "verifies" nothing at all. Prefer the env var over
  ``--password``: ``argv`` is readable by every user on the box via ``ps``.

``env`` is injected into :func:`resolve_password` rather than read inside, so the
rule stays a pure function and the refusal is testable without mutating the
process environment.
"""
from __future__ import annotations

import json
import stat
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlparse

#: Hosts whose certificate is the local self-signed kind ingress cert. The ONE
#: allowlist behind both "TLS verification off" and "a password may default".
#: ``agentos.test`` is the v3 kind ingress (``https://agentos.test:8443``); the
#: host is matched without its port. ``agentops.test`` stays so a v3 runner can
#: still be pointed at the v2 cluster for a side-by-side compare (read-only).
_SELF_SIGNED_HOSTS = frozenset({"agentos.test", "agentops.test", "localhost", "127.0.0.1"})

#: Env var carrying the login password. Preferred over ``--password`` on a shared
#: host: ``argv`` is readable by every user on the box via ``ps``.
PASSWORD_ENV = "KB_CHECK_PASSWORD"

#: Defaulted ONLY for a local dev host — the seeded demo realm password.
LOCAL_DEV_PASSWORD = "demo"  # noqa: S105 - seeded local demo realm, local only


def tls_verify_for(base_url: str) -> bool:
    """``False`` only for the local self-signed ingress (see above)."""
    host = (urlparse(base_url).hostname or "").lower()
    return host not in _SELF_SIGNED_HOSTS


def is_local_dev_host(base_url: str) -> bool:
    """Is this the local self-signed ingress? Same allowlist as the TLS switch."""
    return not tls_verify_for(base_url)


def resolve_password(base_url: str, cli_password: str | None,
                     env: Mapping[str, str]) -> str:
    """``--password`` → :data:`PASSWORD_ENV` → ``demo`` (local dev host only).

    ``env`` is injected rather than read inside, so this stays a pure function
    and the refusal is testable without mutating the process environment. Raises
    ``ValueError`` for a non-local host with no password: inventing a credential
    against a shared environment either locks an account out or "verifies"
    nothing at all.
    """
    if cli_password:
        return cli_password
    from_env = (env.get(PASSWORD_ENV) or "").strip()
    if from_env:
        return from_env
    if is_local_dev_host(base_url):
        return LOCAL_DEV_PASSWORD
    raise ValueError(
        f"no password for non-local host {base_url!r}: pass --password, or set "
        f"{PASSWORD_ENV} (preferred — argv is readable via ps). The 'demo' "
        f"default applies to local dev hosts only.")


def load_password_file(path: Path) -> dict[str, str]:
    """``{username: password}`` from an owner-only accounts file — the shared-sandbox
    counterpart of :data:`PASSWORD_ENV`, where every realm account has its OWN password
    (dev EKS: ``E2E_PASSWORD_FILE``). Accepted shapes (the E2E account file's):
    ``{"<username>": "<password>"}`` or
    ``{"users": {"<persona>": {"username": "...", "password": "..."}}}`` (``username``
    defaults to the persona key). Group/other-readable, unparsable or any other shape
    raises ``ValueError``; no value is ever put in a message."""
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        raise ValueError(f"password file {path} is readable by group/other — chmod 600 it")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise ValueError(f"password file {path} is not valid JSON") from None
    out: dict[str, str] = {}
    if isinstance(data, dict) and isinstance(data.get("users"), dict):
        for name, entry in data["users"].items():
            user = entry.get("username", name) if isinstance(entry, dict) else None
            secret = entry.get("password") if isinstance(entry, dict) else None
            if not (isinstance(user, str) and user.strip()
                    and isinstance(secret, str) and secret):
                raise ValueError(f"password file users[{name!r}] needs username + password")
            out[user.strip()] = secret
        return out
    if isinstance(data, dict) and data and all(
            isinstance(k, str) and isinstance(v, str) and v for k, v in data.items()):
        return dict(data)
    raise ValueError(f"password file {path}: expected {{user: password}} or "
                     "{users: {name: {username, password}}}")


#: Login attempts against the ingress before a run gives up. One 502/503/504 from a
#: busy local Keycloak used to abort a whole multi-hour golden run (kb-v2-port S4).
LOGIN_ATTEMPTS = 4
_RETRYABLE_STATUS = frozenset({502, 503, 504})


async def login_with_retry(post, url: str, payload: Mapping[str, str], *,
                           attempts: int = LOGIN_ATTEMPTS, base_delay_s: float = 1.0,
                           sleep=None):
    """``await post(url, json=payload)`` with exponential backoff + jitter on a gateway
    error or a transport failure; any other status is returned at once (a 401 stays a
    401). The last failure is re-raised, so a dead endpoint still fails loud."""
    import asyncio
    import random

    import httpx

    import logging

    log = logging.getLogger(__name__)
    sleep = sleep or asyncio.sleep
    for attempt in range(1, attempts + 1):
        try:
            response = await post(url, json=dict(payload))
        except httpx.TransportError as exc:
            if attempt == attempts:
                raise
            fault = type(exc).__name__
        else:
            if response.status_code not in _RETRYABLE_STATUS or attempt == attempts:
                return response
            fault = f"HTTP {response.status_code}"
        # Visible, so a flaky Keycloak shows up; never the payload (it holds a password).
        log.warning("kb eval login: %s — retry %d/%d", fault, attempt, attempts - 1)
        await sleep(base_delay_s * 2 ** (attempt - 1) * (1 + random.random()))
    raise AssertionError("unreachable")  # pragma: no cover


#: Local ingress hosts that are NOT loopback names themselves. ``agentos.test`` has
#: deliberately NO hosts entry (the kind bootstrap needs no ``sudo``), so a runner
#: pointed at it must dial loopback itself — the ``curl --resolve
#: agentos.test:8443:127.0.0.1`` equivalent (same as ``scripts/e2e/device_e2e_lib``).
_LOOPBACK_DIAL_HOSTS = _SELF_SIGNED_HOSTS - {"localhost", "127.0.0.1"}


def local_ingress_transport():
    """An ``httpx`` async transport that connects a local self-signed ingress host to
    ``127.0.0.1`` while the URL keeps its name — so the ``Host`` header and TLS SNI
    still say ``agentos.test`` and the ingress routes exactly as for a browser. Any
    other host passes through untouched (a shared environment is never re-pointed)."""
    import httpx

    class _LoopbackDial(httpx.AsyncBaseTransport):
        def __init__(self) -> None:
            # Verification is decided by the ONE rule (:func:`tls_verify_for`), never a
            # literal here: it stays ON if any loopback-dial host is not self-signed.
            self._inner = httpx.AsyncHTTPTransport(
                verify=any(tls_verify_for(f"https://{h}") for h in _LOOPBACK_DIAL_HOSTS))
            self._plain = httpx.AsyncHTTPTransport()

        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            host = (request.url.host or "").lower()
            if host not in _LOOPBACK_DIAL_HOSTS:
                return await self._plain.handle_async_request(request)
            request.extensions = {**request.extensions, "sni_hostname": host}
            request.url = request.url.copy_with(host="127.0.0.1")
            return await self._inner.handle_async_request(request)

        async def aclose(self) -> None:
            await self._inner.aclose()
            await self._plain.aclose()

    return _LoopbackDial()
