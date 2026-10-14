"""Real HTTP price crawler (W5 T-5.1).

Switched on by the ``price_crawler_live`` flag (OFF by default → the MOCK adapter
runs instead). Production-grade external crawl with the guardrails legal/SRE
require before any real competitor crawl:

  * **ToS/legal allowlist** — ONLY hosts on ``get_price_crawler_allowlist`` are
    ever requested; an un-approved host is rejected (``TargetNotAllowedError``)
    and NEVER fetched. Empty allowlist ⇒ reject everything (fail-closed).
  * **robots.txt** — fetched + parsed once per host (cached) and the crawler's
    User-Agent is checked with ``can_fetch`` before each URL; a disallowed path is
    skipped (never fetched). Toggle via ``price_crawler_respect_robots``.
  * **Per-host rate-limit** — a minimum interval between two requests to the SAME
    host (token-bucket-ish), so we stay polite and avoid bans.
  * **Retry with exponential backoff + FULL JITTER** — transient HTTP errors
    (timeouts, connection errors, 5xx, 429) retry up to ``max_retries`` with
    ``sleep = random.uniform(0, min(base × 2**attempt, cap))``.
  * **Optional proxy** — ``get_price_crawler_proxy`` (httpx 0.28 ``proxy=`` arg).
  * **Metrics** — latency histogram + error counter per host/adapter.

The HTTP client + robots fetch live ENTIRELY inside this module's connector — no
raw httpx client is instantiated outside it (the crawler is the gateway for its
own egress). Price extraction from a page is intentionally pluggable: a default
heuristic reads JSON-LD / common price meta tags; a deploy can subclass to add
per-site parsing without touching the crawl machinery.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from typing import Awaitable, Callable, Iterable
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from services.api import config
from .connector import (
    PriceConnector,
    PriceConnectorError,
    TargetNotAllowedError,
)
from .metrics import count_rejected, measure_fetch
from .models import PriceRecord, PriceTarget

logger = logging.getLogger("agentops.price_crawler")

# Transient HTTP statuses worth retrying (server-side / throttling).
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}

# Price extraction heuristics (default; a site adapter can override extract_price).
_JSONLD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_META_PRICE_RE = re.compile(
    r'<meta[^>]+(?:itemprop|property)=["\'](?:product:price:amount|price)["\']'
    r'[^>]+content=["\']([0-9][0-9.,]*)["\']',
    re.IGNORECASE,
)


def _host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return ""


def _parse_price_number(raw: str) -> float | None:
    """Coerce a price string (``"1.299.000"`` / ``"1,299,000"`` / ``"1299000.50"``)
    to a float. Returns None when it cannot be parsed."""
    s = (raw or "").strip()
    if not s:
        return None
    # Strip currency symbols / spaces, keep digits + separators.
    s = re.sub(r"[^0-9.,]", "", s)
    if not s:
        return None
    # Heuristic: if both '.' and ',' present, the LAST one is the decimal sep.
    if "." in s and "," in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif s.count(",") == 1 and len(s.split(",")[-1]) == 2:
        s = s.replace(",", ".")  # "1299,50" decimal comma
    else:
        s = s.replace(",", "").replace(".", "") if s.count(".") > 1 else s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


class HttpPriceConnector(PriceConnector):
    """Real HTTP crawler with robots/allowlist/rate-limit/retry+jitter."""

    adapter_name = "live"

    def __init__(
        self,
        *,
        allowlist: list[str] | None = None,
        proxy: str | None = None,
        rate_limit_per_host_s: float | None = None,
        request_timeout_s: float | None = None,
        max_retries: int | None = None,
        backoff_base_s: float | None = None,
        backoff_max_s: float | None = None,
        respect_robots: bool | None = None,
        user_agent: str | None = None,
        currency: str = "VND",
        # Test seams: injectable sleep + clock so backoff / rate-limit are
        # verifiable without real wall-clock waits. ``transport`` lets a test build
        # the OWNED client (with the SSRF/redirect guard hook installed) over an
        # httpx.MockTransport; ``client`` replaces the client entirely (fakes).
        sleep: Callable[[float], Awaitable[None]] | None = None,
        clock: Callable[[], float] | None = None,
        client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        # All config flows through services.api.config (no scattered os.environ).
        self._allowlist = (
            allowlist if allowlist is not None
            else config.get_price_crawler_allowlist()
        )
        self._proxy = proxy if proxy is not None else config.get_price_crawler_proxy()
        self._rate_limit_s = (
            rate_limit_per_host_s if rate_limit_per_host_s is not None
            else config.get_price_crawler_rate_limit_per_host_s()
        )
        self._timeout_s = (
            request_timeout_s if request_timeout_s is not None
            else config.get_price_crawler_request_timeout_s()
        )
        self._max_retries = (
            max_retries if max_retries is not None
            else config.get_price_crawler_max_retries()
        )
        self._backoff_base_s = (
            backoff_base_s if backoff_base_s is not None
            else config.get_price_crawler_backoff_base_s()
        )
        self._backoff_max_s = (
            backoff_max_s if backoff_max_s is not None
            else config.get_price_crawler_backoff_max_s()
        )
        self._respect_robots = (
            respect_robots if respect_robots is not None
            else config.get_price_crawler_respect_robots()
        )
        self._user_agent = (
            user_agent if user_agent is not None
            else config.get_price_crawler_user_agent()
        )
        self._currency = currency
        self._sleep = sleep or asyncio.sleep
        self._clock = clock or time.monotonic

        self._client = client
        self._owns_client = client is None
        self._transport = transport
        # Per-host last-request monotonic timestamp (rate-limit state).
        self._last_request_at: dict[str, float] = {}
        # Per-host parsed robots (None = fetched-but-absent → allow-all).
        self._robots: dict[str, RobotFileParser | None] = {}
        self._robots_lock = asyncio.Lock()

    # ── allowlist (ToS/legal gate) ───────────────────────────────────────────
    def _is_allowed_host(self, host: str) -> bool:
        """A host is approved when it (or a parent domain) is on the allowlist.

        ``shop.tiki.vn`` matches an allowlisted ``tiki.vn`` (sub-domain of an
        approved domain); an empty allowlist approves nothing (fail-closed)."""
        host = (host or "").lower()
        if not host or not self._allowlist:
            return False
        for approved in self._allowlist:
            if host == approved or host.endswith("." + approved):
                return True
        return False

    # ── HTTP client (single gateway for crawler egress) ──────────────────────
    async def _assert_request_allowed(self, request: httpx.Request) -> None:
        """SSRF/redirect guard — runs on EVERY request the owned client sends,
        INCLUDING each redirect hop (httpx fires request event hooks per hop).

        ``follow_redirects=True`` would otherwise let an open-redirect on an
        approved host escape the ToS allowlist (e.g. onto an internal IP / cloud
        metadata endpoint). Enforce scheme ∈ {http, https} + host-on-allowlist for
        every hop; a violation raises ``TargetNotAllowedError`` (never fetched)."""
        host = (request.url.host or "").lower()
        scheme = (request.url.scheme or "").lower()
        if scheme not in ("http", "https") or not self._is_allowed_host(host):
            # Label with a SENTINEL host: an off-allowlist redirect target is
            # site/attacker-controlled, so a per-host label would be unbounded
            # cardinality (the metrics contract keys hosts to the curated
            # allowlist). The real host goes to the log + the raised error.
            count_rejected("offsite", "redirect_or_scheme")
            logger.warning(
                "SSRF/redirect guard blocked %s://%s (allowlist: %s)",
                scheme, host, sorted(self._allowlist) or "none")
            raise TargetNotAllowedError(
                f"request to {scheme}://{host} blocked by the SSRF/redirect guard "
                f"(allowlist: {sorted(self._allowlist) or 'none'})"
            )

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            kwargs: dict = {
                "headers": {"User-Agent": self._user_agent},
                "timeout": httpx.Timeout(self._timeout_s),
                "follow_redirects": True,
                # Per-hop allowlist enforcement (incl. redirects) — see
                # _assert_request_allowed. Only the OWNED client carries the hook;
                # an injected ``client`` (test fake) bypasses it by design.
                "event_hooks": {"request": [self._assert_request_allowed]},
            }
            if self._proxy:
                # httpx 0.28: singular ``proxy=`` (the legacy ``proxies=`` was removed).
                kwargs["proxy"] = self._proxy
            if self._transport is not None:
                kwargs["transport"] = self._transport
            self._client = httpx.AsyncClient(**kwargs)
        return self._client

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    # ── robots.txt ───────────────────────────────────────────────────────────
    async def _can_fetch(self, url: str, host: str) -> bool:
        """True when robots.txt permits our UA to fetch ``url`` (or robots checking
        is disabled). A robots fetch failure FAILS OPEN per the robots spec
        (a missing/unreachable robots.txt means "allow")."""
        if not self._respect_robots:
            return True
        scheme = urlparse(url).scheme or "https"
        async with self._robots_lock:
            if host not in self._robots:
                self._robots[host] = await self._load_robots(scheme, host)
        rp = self._robots[host]
        if rp is None:
            return True  # no robots.txt → allow
        try:
            return rp.can_fetch(self._user_agent, url)
        except Exception:  # noqa: BLE001 - defensive: bad robots → allow (spec)
            return True

    async def _load_robots(self, scheme: str, host: str) -> RobotFileParser | None:
        """Fetch + parse a host's robots.txt. Returns a parser, or None when robots
        is absent/unreachable (caller treats None as allow-all)."""
        robots_url = f"{scheme}://{host}/robots.txt"
        try:
            client = self._ensure_client()
            resp = await client.get(robots_url)
            if resp.status_code != 200 or not resp.text.strip():
                return None
            rp = RobotFileParser()
            rp.parse(resp.text.splitlines())
            return rp
        except Exception as exc:  # noqa: BLE001 - robots is best-effort, fail-open
            logger.info("robots.txt unavailable for %s (%s) — allowing", host, exc)
            return None

    # ── per-host rate limit ──────────────────────────────────────────────────
    async def _respect_rate_limit(self, host: str) -> None:
        """Sleep just enough so two requests to the SAME host are at least
        ``rate_limit_s`` apart. Uses the injected clock/sleep so tests can assert
        the wait without real time passing."""
        if self._rate_limit_s <= 0:
            return
        last = self._last_request_at.get(host)
        now = self._clock()
        if last is not None:
            elapsed = now - last
            wait = self._rate_limit_s - elapsed
            if wait > 0:
                await self._sleep(wait)
                now = self._clock()
        self._last_request_at[host] = now

    # ── retry with exponential backoff + full jitter ─────────────────────────
    async def _get_with_retry(self, url: str, host: str) -> httpx.Response:
        client = self._ensure_client()
        attempt = 0
        last_exc: Exception | None = None
        while True:
            await self._respect_rate_limit(host)
            try:
                resp = await client.get(url)
                if resp.status_code in _RETRYABLE_STATUS:
                    raise PriceConnectorError(
                        f"transient HTTP {resp.status_code} for {url}")
                resp.raise_for_status()
                return resp
            except (httpx.TransportError, httpx.TimeoutException,
                    PriceConnectorError) as exc:
                last_exc = exc
                if attempt >= self._max_retries:
                    break
                # Full jitter: sleep ∈ [0, min(base·2^attempt, cap)].
                ceiling = min(
                    self._backoff_base_s * (2 ** attempt), self._backoff_max_s)
                delay = random.uniform(0, max(ceiling, 0.0))
                logger.info(
                    "retry %d/%d for %s after %.3fs (%s)",
                    attempt + 1, self._max_retries, url, delay, exc)
                await self._sleep(delay)
                attempt += 1
            except httpx.HTTPStatusError as exc:
                # A non-retryable 4xx (e.g. 404/410) — give up, no retry.
                raise PriceConnectorError(
                    f"HTTP {exc.response.status_code} for {url}") from exc
        raise PriceConnectorError(
            f"exhausted {self._max_retries} retries for {url}: {last_exc}"
        ) from last_exc

    # ── price extraction (override per-site as needed) ───────────────────────
    def extract_price(self, html: str, url: str) -> float | None:
        """Best-effort price extraction: JSON-LD ``offers.price`` → price meta tag.

        Returns None when no price is found (the target is then skipped, not fatal).
        Subclass + override for site-specific parsing."""
        for block in _JSONLD_RE.findall(html):
            try:
                data = json.loads(block)
            except (ValueError, TypeError):
                continue
            price = self._price_from_jsonld(data)
            if price is not None:
                return price
        m = _META_PRICE_RE.search(html)
        if m:
            return _parse_price_number(m.group(1))
        return None

    def _price_from_jsonld(self, data) -> float | None:
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            offers = item.get("offers")
            offer_list = offers if isinstance(offers, list) else [offers]
            for offer in offer_list:
                if isinstance(offer, dict) and offer.get("price") is not None:
                    val = _parse_price_number(str(offer.get("price")))
                    if val is not None:
                        return val
            if item.get("price") is not None:
                val = _parse_price_number(str(item.get("price")))
                if val is not None:
                    return val
        return None

    # ── public API ───────────────────────────────────────────────────────────
    async def fetch(self, targets: Iterable[PriceTarget]) -> list[PriceRecord]:
        records: list[PriceRecord] = []
        for t in (PriceTarget.from_obj(x) for x in targets):
            host = _host_of(t.url)
            if not host:
                logger.warning("skipping target with no host: %r", t.url)
                continue
            # ToS/legal gate — un-approved host is REJECTED, never fetched.
            if not self._is_allowed_host(host):
                count_rejected(host, "allowlist")
                raise TargetNotAllowedError(
                    f"host {host!r} is not on the price-crawler ToS allowlist "
                    f"(approved: {sorted(self._allowlist) or 'none'})"
                )
            # robots.txt — a disallowed path is SKIPPED (not fetched, not fatal).
            if not await self._can_fetch(t.url, host):
                count_rejected(host, "robots")
                logger.info("robots.txt disallows %s — skipping", t.url)
                continue
            competitor = t.competitor or host
            try:
                with measure_fetch(self.adapter_name, host):
                    resp = await self._get_with_retry(t.url, host)
                    price = self.extract_price(resp.text, t.url)
            except TargetNotAllowedError:
                raise
            except Exception as exc:  # noqa: BLE001 - one bad page must not sink the batch
                logger.warning("price fetch failed for %s: %s", t.url, exc)
                continue
            if price is None:
                logger.info("no price found on %s — skipping", t.url)
                continue
            records.append(
                PriceRecord(
                    sku=t.sku,
                    competitor=competitor,
                    price=price,
                    currency=self._currency,
                    url=t.url,
                )
            )
        return records
