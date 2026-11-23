"""Browser refresh of a saved portal login session (HR-07b G-1, R-3).

An SPA portal renews its own short-lived token when its app page loads with the
session's cookies/localStorage. This opens ``url`` in the browser pool with the saved
``storage_state``, samples the context cookies until the ``token_cookie`` JWT is fresh
(``portal_session_api.token_fresh``), and returns the captured ``storage_state``.

Bounded and passive: one navigation, NO click/typing, NO DOM read; a navigation timeout
or nothing found within ``timeout_s`` ⇒ ``None`` (the caller parks ``awaiting_login``);
any other navigation error (DNS/TLS/pool) raises ``RuntimeError`` — an infra fault, not
"log in again". Context creation goes through ``browser_context_opts.apply_tls_opts``
(the one TLS policy door). Cookie and token values are never logged.
"""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from .portal_session_helpers import (
    PortalSessionError, pick_token_cookie, token_claims, token_fresh,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _pool_browser() -> AsyncIterator[Any]:
    """A browser from the ONE acquisition door (pool, in-process fallback), closed after."""
    from playwright.async_api import async_playwright

    from ..browser_pool_client import acquire_browser

    async with async_playwright() as playwright:
        browser, _pooled = await acquire_browser(playwright)
        try:
            yield browser
        finally:
            await browser.close()


def _has_fresh_token(cookies: list[dict], *, token_cookie: str, host: str) -> bool:
    try:
        cookie = pick_token_cookie(cookies, name=token_cookie, host=host)
        return token_fresh(token_claims(cookie.get("value")), now=time.time())
    except PortalSessionError:  # not there (yet) / not a JWT ⇒ keep sampling
        return False


async def refresh_storage_state(
    storage_state: dict, *, url: str, token_cookie: str, host: str,
    timeout_s: float = 30.0, poll_s: float = 0.5, _open_browser: Any = None,
) -> dict | None:
    """The refreshed ``storage_state`` once ``token_cookie`` is fresh, else ``None``."""
    from playwright.async_api import Error as PlaywrightError
    from playwright.async_api import TimeoutError as PlaywrightTimeout

    from ..browser_context_opts import apply_tls_opts

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    async with (_open_browser or _pool_browser)() as browser:
        context = await browser.new_context(**apply_tls_opts({"storage_state": storage_state}))
        page = await context.new_page()
        try:
            await page.goto(url, wait_until="commit", timeout=int(timeout_s * 1000))
        except PlaywrightTimeout:  # degrade-to-resolvable: None ⇒ awaiting_login
            logger.warning("portal session refresh: navigation timed out after %.0fs",
                           timeout_s)
            return None
        except PlaywrightError as exc:
            # DNS/TLS/pool fault: an infra error a login cannot fix — fail loud (retryable).
            raise RuntimeError(f"portal session refresh: navigation failed "
                               f"({type(exc).__name__})") from exc
        while True:
            if _has_fresh_token(await context.cookies(), token_cookie=token_cookie, host=host):
                return await context.storage_state()
            if loop.time() >= deadline:
                logger.info("portal session refresh: no fresh %s token within %.0fs",
                            host, timeout_s)
                return None
            await asyncio.sleep(poll_s)


__all__ = ["refresh_storage_state"]
