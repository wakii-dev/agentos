"""M365 connector factory (spec R-9).

The SINGLE door that decides whether a caller gets the deterministic MOCK adapter
(default) or the real Microsoft Graph adapter — gated by the ``m365_live`` feature flag
(OFF by default), exactly like ``social_publish_live`` / ``price_crawler_live``. Callers
depend only on this factory and the :class:`~.connector.M365Connector` interface, so
flipping the flag is the entire cutover.

Fail-closed: flag ON without a token provider is a configuration ERROR, never a silent
fallback to the mock (a run that thinks it read a real mailbox but read the sandbox
would be silent-wrong).

The agentos imports are deferred into the function so importing the package stays free
of ``services.api`` (embeddability, R-11).
"""
from __future__ import annotations

import logging

from .connector import M365Connector, M365Error, TokenProvider, Transport
from .graph_adapter import GraphM365Connector
from .mock_adapter import MockM365Connector

logger = logging.getLogger("agentos.m365_connector")


def get_m365_connector(
    *, tenant_id: str | None = None, tokens: TokenProvider | None = None,
    transport: Transport | None = None,
) -> M365Connector:
    """Return the connector for this call.

    MOCK unless ``m365_live`` is ON for ``tenant_id``. When ON, ``tokens`` is required;
    ``transport`` defaults to the agentos ``http_gateway`` binding configured from the
    central config module.
    """
    # Imported from the flags module directly (like knowledge/connectors/__init__.py) so
    # the connector adds nothing to the already over-budget ``services.api.config``.
    from services.api import config_integrations as config

    if not config.m365_live(tenant_id=tenant_id):
        return MockM365Connector()
    if tokens is None:
        raise M365Error(
            "m365_live is ON but no TokenProvider was supplied — refusing to fall back "
            "to the sandbox mailbox", reason="config")
    if transport is None:
        from .http_transport import HttpGatewayTransport

        transport = HttpGatewayTransport(
            timeout_s=config.m365_timeout_s(),
            retry_attempts=config.m365_retry_attempts(),
        )
    logger.info("m365_live is ON for tenant %s — using the Microsoft Graph adapter", tenant_id)
    return GraphM365Connector(
        transport=transport, tokens=tokens,
        max_response_bytes=config.m365_max_response_bytes())
