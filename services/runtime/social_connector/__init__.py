"""Marketing social-publish connector (W6 T-6.1).

Public surface:
  * ``SocialConnector``        — the connector INTERFACE every adapter implements.
  * ``MockSocialConnector``    — sandbox-page publish, deterministic fake post_id
                                 (DEFAULT, ``social_publish_live`` flag OFF).
  * ``LiveSocialConnector``    — real FB/Zalo adapter (interface only — token from
                                 SessionVault Fernet; OQ-2 stub call); lazy-imported.
  * ``get_social_connector``   — the factory selecting mock vs live by the
                                 ``social_publish_live`` flag (the only cutover).
  * ``SocialPost`` / ``PostResult`` / ``POST_RESULT_COLUMNS`` / ``SUPPORTED_PLATFORMS``
    — the shared contract value objects ({post_id, platform, page, permalink,
    status, published_at}).
  * ``SocialConnectorError`` / ``SocialNotConfiguredError`` / ``UnsupportedPlatformError``
    — connector error taxonomy.
  * ``put_token`` / ``load_token`` / ``token_key`` — store/load a page token through
    the existing SessionVault (Fernet at rest; no hand-rolled crypto).

``An Đăng Bài`` (publish.post — risky_action, 1 run = 1 post) is the worker entry
point; the publish step emits an ``worker.pre_action`` audit event and is gated by a
governance check BEFORE the connector is invoked.
"""
from __future__ import annotations

from .connector import (
    SocialConnector,
    SocialConnectorError,
    SocialNotConfiguredError,
    UnsupportedPlatformError,
)
from .factory import get_social_connector
from .mock_adapter import SANDBOX_PAGE, MockSocialConnector
from .models import (
    POST_RESULT_COLUMNS,
    SUPPORTED_PLATFORMS,
    PostResult,
    SocialPost,
)
from .token_vault import load_token, put_token, token_key

__all__ = [
    "SocialConnector",
    "SocialConnectorError",
    "SocialNotConfiguredError",
    "UnsupportedPlatformError",
    "MockSocialConnector",
    "SANDBOX_PAGE",
    "get_social_connector",
    "PostResult",
    "SocialPost",
    "POST_RESULT_COLUMNS",
    "SUPPORTED_PLATFORMS",
    "put_token",
    "load_token",
    "token_key",
]
