"""Deterministic MOCK social connector (W6 T-6.1) — the DEFAULT adapter.

Used whenever the ``social_publish_live`` feature flag is OFF (trial, CI, local
demos, and any tenant that has not opted into live publishing). Publishes to a
fake SANDBOX page and returns a deterministic fake ``post_id`` DERIVED from the
post (platform + page + content) via a hash, so:
  * the same post always yields the same ``post_id`` (deterministic — safe for
    trial replay + golden tests, no non-determinism leaking into a run), and
  * the result ``status`` is ``"sandboxed"`` (never ``"published"``) so a run's
    audit trail can NEVER mistake a sandbox post for a real one.

NO network, NO clock-driven randomness (``published_at`` is the only time-derived
field, and it is an explicit observation timestamp the tracker expects).
"""
from __future__ import annotations

import hashlib

from .connector import SocialConnector, UnsupportedPlatformError
from .metrics import measure_publish
from .models import SUPPORTED_PLATFORMS, PostResult, SocialPost

#: The fake page every mock publish targets when the caller gives no page (so a
#: demo with no configured page still produces a sensible, labelled sandbox post).
SANDBOX_PAGE = "sandbox-page"


def _deterministic_post_id(post: SocialPost) -> str:
    """A stable fake post id derived from (platform, page, content, idempotency).

    Same input ⇒ same id (no RNG, no clock). Prefixed ``sbx_`` so it is visibly a
    sandbox id, never confusable with a real FB/Zalo numeric post id."""
    page = post.page or SANDBOX_PAGE
    seed = f"{post.platform}|{page}|{post.idempotency_key}|{post.content}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    return f"sbx_{digest[:16]}"


class MockSocialConnector(SocialConnector):
    """Sandbox-page connector returning a deterministic fake post_id (flag OFF default)."""

    adapter_name = "mock"

    def __init__(self, published_at: str | None = None) -> None:
        # Allow an explicit timestamp for byte-stable golden tests; default is the
        # PostResult's own UTC-now (an observation time, not a randomness source).
        self._published_at = published_at

    async def publish_post(self, post: SocialPost) -> PostResult:
        post = SocialPost.from_obj(post)
        if post.platform not in SUPPORTED_PLATFORMS:
            raise UnsupportedPlatformError(
                f"unsupported platform {post.platform!r}; "
                f"expected one of {SUPPORTED_PLATFORMS}"
            )
        page = post.page or SANDBOX_PAGE
        with measure_publish(self.adapter_name, post.platform):
            post_id = _deterministic_post_id(post)
            kwargs: dict = {}
            if self._published_at is not None:
                kwargs["published_at"] = self._published_at
            return PostResult(
                post_id=post_id,
                platform=post.platform,
                page=page,
                permalink=f"https://sandbox.local/{post.platform}/{page}/{post_id}",
                status="sandboxed",
                **kwargs,
            )
