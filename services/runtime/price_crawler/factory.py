"""Price-connector factory (W5 T-5.1).

The SINGLE door that decides whether a run uses the deterministic MOCK adapter
(default) or the live HTTP crawler — gated by the ``price_crawler_live`` feature
flag (OFF by default). Callers (the ``fetch_competitor_prices`` activity) depend
ONLY on this factory + the ``PriceConnector`` interface, never on a concrete
adapter, so flipping the flag is the entire cutover.

Live selection is also fail-closed on the ToS allowlist: when ``price_crawler_live``
is ON but the allowlist is EMPTY, the live crawler would reject every target, so
we log a loud warning (an operator flipped live without approving any host).
"""
from __future__ import annotations

import logging

from services.api import config
from .connector import PriceConnector
from .mock_adapter import MockPriceConnector

logger = logging.getLogger("agentops.price_crawler")


def get_price_connector(*, tenant_id: str | None = None) -> PriceConnector:
    """Return the connector for this run.

    MOCK by default (``price_crawler_live`` OFF). Live HTTP crawler only when the
    flag is ON for the tenant. The live import is deferred so the mock path (and
    every unit test / trial) does not need ``httpx`` wired through a real client.
    """
    if not config.price_crawler_live(tenant_id=tenant_id):
        return MockPriceConnector()

    # Live path — fail-closed visibility on an empty ToS allowlist.
    allowlist = config.get_price_crawler_allowlist()
    if not allowlist:
        logger.warning(
            "price_crawler_live is ON but the ToS allowlist is EMPTY — every target "
            "will be REJECTED. Set AGENTOPS_PRICE_CRAWLER_ALLOWLIST after legal review."
        )
    from .http_crawler import HttpPriceConnector

    return HttpPriceConnector(allowlist=allowlist)
