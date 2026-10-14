"""Social connector INTERFACE (W6 T-6.1).

The single seam every social-publish adapter implements. Two adapters ship:

  * ``MockSocialConnector`` — publishes to a fake SANDBOX page, returns a
    deterministic fake ``post_id``. The DEFAULT used while the
    ``social_publish_live`` flag is OFF (trial / tests / no real reach).
  * ``LiveSocialConnector`` — the real FB / Zalo adapter (interface only; OQ-2:
    the production app + OA token is owned by FRT, not built here). It loads the
    page token from :class:`SessionVault` (Fernet at rest) and raises a clear
    "not configured" error when the flag is ON but no token is stored.

Both return a :class:`PostResult` with the EXACT contract columns. The factory
(``factory.get_social_connector``) selects which one runs; callers (``An Đăng
Bài`` / the publish activity) depend only on THIS interface + the factory, never
on a concrete adapter, so flipping ``social_publish_live`` is the entire cutover.
"""
from __future__ import annotations

import abc

from .models import PostResult, SocialPost


class SocialConnectorError(RuntimeError):
    """Base class for connector-level publish failures.

    Kept distinct from ``ValueError`` so a transient publish failure is retryable
    while a bad-request ``ValueError`` (unsupported platform) is not."""


class SocialNotConfiguredError(SocialConnectorError):
    """The LIVE adapter was selected but it is not usable yet.

    Raised when ``social_publish_live`` is ON but there is no page access token in
    the vault (OQ-2 — FRT has not yet provisioned the FB/Zalo app + OA token), or
    the platform credentials are otherwise absent. Surfaced as a clear, actionable
    message so an operator knows to store a token before any real publish runs."""


class UnsupportedPlatformError(ValueError):
    """The requested ``platform`` is not one of :data:`SUPPORTED_PLATFORMS`.

    A ``ValueError`` (not a transient error) so the Temporal retry policy treats it
    as non-retryable: re-publishing to an unknown platform would never succeed."""


class SocialConnector(abc.ABC):
    """Async interface: publish ONE post to a social page (1 run = 1 post)."""

    #: stable adapter label for metrics ("mock" | "live").
    adapter_name: str = "base"

    @abc.abstractmethod
    async def publish_post(self, post: SocialPost) -> PostResult:
        """Publish ``post`` to its page and return a :class:`PostResult`.

        Implementations MUST:
          * validate ``post.platform`` is supported (raise
            :class:`UnsupportedPlatformError` otherwise),
          * return a result carrying the platform-assigned ``post_id`` and the
            exact contract columns,
          * raise :class:`SocialConnectorError` (or a subclass) on a publish
            failure — never return a fabricated success.
        """
        raise NotImplementedError

    async def aclose(self) -> None:
        """Release any held resources (HTTP client). No-op by default."""
        return None

    async def __aenter__(self) -> "SocialConnector":
        return self

    async def __aexit__(self, *_exc) -> None:
        await self.aclose()
