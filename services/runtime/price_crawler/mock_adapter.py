"""Deterministic MOCK price connector (W5 T-5.1) — the DEFAULT adapter.

Used whenever the ``price_crawler_live`` feature flag is OFF (trial, CI, local
demos, and any tenant that has not opted into live crawling). Produces stable,
repeatable competitor prices DERIVED from the target (sku + host) via a hash, so:
  * the same target always yields the same price (deterministic — safe for trial
    replay + golden tests, no non-determinism leaking into a run), and
  * different SKUs / competitors yield plausibly-different prices (so a downstream
    comparator has signal to reconcile / detect undercuts).

NO network, NO clock-driven randomness (``fetched_at`` is the only time-derived
field, and it is an explicit observation timestamp the comparator expects).
"""
from __future__ import annotations

import hashlib
from typing import Iterable
from urllib.parse import urlparse

from .connector import PriceConnector
from .metrics import measure_fetch
from .models import PriceRecord, PriceTarget

# A small deterministic catalogue so a demo with NO explicit targets still returns
# sensible rows (FPT Shop / Long Châu retail SKUs across common VN competitors).
_DEFAULT_SAMPLE: tuple[tuple[str, str, str], ...] = (
    ("IPHONE15-128", "tiki", "https://tiki.vn/iphone-15-128gb"),
    ("IPHONE15-128", "shopee", "https://shopee.vn/iphone-15-128gb"),
    ("SAMSUNG-S24", "tiki", "https://tiki.vn/samsung-galaxy-s24"),
    ("VITAMIN-C-1000", "longchau-rival", "https://example-pharma.vn/vitamin-c-1000"),
)


def _host_of(url: str, fallback: str = "") -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:  # noqa: BLE001 - malformed URL → fall back
        host = ""
    return host or fallback


def _deterministic_price(sku: str, competitor: str) -> float:
    """A stable pseudo-price in VND derived from (sku, competitor).

    Range ~ 50k–5.05M VND, rounded to the nearest 1,000 — plausible retail prices,
    fully deterministic (same input ⇒ same output, no RNG, no clock)."""
    digest = hashlib.sha256(f"{sku}|{competitor}".encode("utf-8")).hexdigest()
    base = int(digest[:8], 16)  # 0 .. 2^32-1
    price = 50_000 + (base % 5_000_000)
    return float(round(price, -3))


class MockPriceConnector(PriceConnector):
    """Deterministic sample-price connector (flag OFF default)."""

    adapter_name = "mock"

    def __init__(self, currency: str = "VND", fetched_at: str | None = None) -> None:
        self._currency = currency
        # Allow an explicit timestamp for byte-stable golden tests; default is the
        # PriceRecord's own UTC-now (an observation time, not a randomness source).
        self._fetched_at = fetched_at

    async def fetch(self, targets: Iterable[PriceTarget]) -> list[PriceRecord]:
        target_list = [PriceTarget.from_obj(t) for t in targets]
        if not target_list:
            target_list = [
                PriceTarget(sku=sku, url=url, competitor=comp)
                for sku, comp, url in _DEFAULT_SAMPLE
            ]
        records: list[PriceRecord] = []
        for t in target_list:
            competitor = t.competitor or _host_of(t.url, "unknown")
            host = _host_of(t.url, competitor)
            # measure_fetch records the same latency histogram as the live path so
            # mock vs live are comparable on the dashboard (adapter label differs).
            with measure_fetch(self.adapter_name, host):
                price = _deterministic_price(t.sku, competitor)
                kwargs: dict = {}
                if self._fetched_at is not None:
                    kwargs["fetched_at"] = self._fetched_at
                records.append(
                    PriceRecord(
                        sku=t.sku,
                        competitor=competitor,
                        price=price,
                        currency=self._currency,
                        url=t.url,
                        **kwargs,
                    )
                )
        return records
