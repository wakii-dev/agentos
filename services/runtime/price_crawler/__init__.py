"""Price-intelligence crawler service (W5 T-5.1).

Public surface:
  * ``PriceConnector``          — the connector INTERFACE every adapter implements.
  * ``MockPriceConnector``      — deterministic sample prices (DEFAULT, flag OFF).
  * ``HttpPriceConnector``      — real HTTP crawler (robots/allowlist/rate-limit/
                                  retry+jitter/proxy); lazy-imported on use.
  * ``get_price_connector``     — the factory selecting mock vs live by the
                                  ``price_crawler_live`` flag (the only cutover).
  * ``PriceRecord`` / ``PriceTarget`` / ``PRICE_RECORD_COLUMNS`` — the shared
    contract value objects ({sku, competitor, price, currency, url, fetched_at}).
  * ``TargetNotAllowedError``   — raised when a host is off the ToS allowlist.

The ``fetch_competitor_prices`` Temporal activity (services.runtime.activities.
price) is the worker entry point; it runs on its OWN task-queue.
"""
from __future__ import annotations

from .connector import (
    PriceConnector,
    PriceConnectorError,
    TargetNotAllowedError,
)
from .factory import get_price_connector
from .mock_adapter import MockPriceConnector
from .models import (
    PRICE_RECORD_COLUMNS,
    PriceRecord,
    PriceTarget,
)

__all__ = [
    "PriceConnector",
    "PriceConnectorError",
    "TargetNotAllowedError",
    "MockPriceConnector",
    "get_price_connector",
    "PriceRecord",
    "PriceTarget",
    "PRICE_RECORD_COLUMNS",
]
