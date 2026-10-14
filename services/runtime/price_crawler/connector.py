"""Price connector INTERFACE (W5 T-5.1).

The single seam every price-source adapter implements. Two adapters ship:

  * ``MockPriceConnector`` — deterministic sample prices, the DEFAULT used while
    the ``price_crawler_live`` flag is OFF (trial / tests / no legal exposure).
  * ``HttpPriceConnector`` — the real HTTP crawler (robots.txt, per-host
    rate-limit, retry w/ backoff+jitter, optional proxy, ToS allowlist).

Both return ``list[PriceRecord]`` with the EXACT contract columns. The factory
(``factory.get_price_connector``) selects which one runs; callers depend only on
this interface, never on a concrete adapter.
"""
from __future__ import annotations

import abc
from typing import Iterable

from .models import PriceRecord, PriceTarget


class PriceConnectorError(RuntimeError):
    """Base class for connector-level failures (kept distinct from ValueError so a
    transient crawl failure is retryable while a bad-target ValueError is not)."""


class TargetNotAllowedError(ValueError):
    """A target host is NOT on the ToS/legal allowlist — rejected, never fetched.

    A ``ValueError`` (not a transient error) so the Temporal retry policy treats it
    as non-retryable: re-crawling an un-approved host would never become allowed."""


class PriceConnector(abc.ABC):
    """Async interface: fetch competitor prices for a list of targets."""

    #: stable adapter label for metrics ("mock" | "live").
    adapter_name: str = "base"

    @abc.abstractmethod
    async def fetch(self, targets: Iterable[PriceTarget]) -> list[PriceRecord]:
        """Fetch a :class:`PriceRecord` for each resolvable target.

        Implementations MUST:
          * return records with the exact contract columns,
          * skip (NOT raise) a single un-resolvable target so one bad page does
            not sink the whole batch — unless the failure is a hard contract /
            policy violation (allowlist) which is surfaced per the adapter's docs.
        """
        raise NotImplementedError

    async def aclose(self) -> None:
        """Release any held resources (HTTP client). No-op by default."""
        return None

    async def __aenter__(self) -> "PriceConnector":
        return self

    async def __aexit__(self, *_exc) -> None:
        await self.aclose()
