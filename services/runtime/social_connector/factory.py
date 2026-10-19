"""Social-connector factory (W6 T-6.1).

The SINGLE door that decides whether ``An Đăng Bài`` (publish.post) uses the
deterministic MOCK adapter (default — publishes to a sandbox page) or the live
FB/Zalo adapter — gated by the ``social_publish_live`` feature flag (OFF by
default). Callers (the publish activity / persona) depend ONLY on this factory +
the ``SocialConnector`` interface, never on a concrete adapter, so flipping the
flag is the entire cutover.

The live adapter is interface-only until FRT provisions the app + token (OQ-2):
with the flag ON but no token in the vault, ``publish_post`` raises a clear
``SocialNotConfiguredError`` (fail-closed, never a silent fake success).
"""
from __future__ import annotations

import logging
from typing import Any

from services.api import config

from .connector import SocialConnector
from .mock_adapter import MockSocialConnector

logger = logging.getLogger("agentos.social_connector")


def get_social_connector(
    *,
    tenant_id: str | None = None,
    vault: Any | None = None,
    actor: str | None = None,
    caller_worker_id: str | None = None,
) -> SocialConnector:
    """Return the connector for this run.

    MOCK by default (``social_publish_live`` OFF) — publishes to a sandbox page and
    returns a deterministic fake ``post_id``. The live FB/Zalo adapter is selected
    ONLY when the flag is ON for the tenant; it loads the page token from the
    SessionVault (Fernet) and raises a clear not-configured error when no token is
    stored (OQ-2). The live import is deferred so the mock path (and every unit test
    / trial) never needs the vault/DB wired."""
    if not config.social_publish_live(tenant_id=tenant_id):
        return MockSocialConnector()

    # Live path — fail-closed: a missing token surfaces as SocialNotConfiguredError
    # at publish time (the token + app are FRT-owned, OQ-2).
    logger.info(
        "social_publish_live is ON for tenant %s — using the LIVE FB/Zalo adapter "
        "(publish requires a stored page token, OQ-2)",
        tenant_id,
    )
    from .live_adapter import LiveSocialConnector

    return LiveSocialConnector(
        tenant_id=tenant_id or "__legacy__",
        vault=vault,
        actor=actor,
        caller_worker_id=caller_worker_id,
    )
