"""Social-publish value objects (W6 T-6.1).

The SHARED CONTRACT for the whole marketing-social wave. A publish *request* names
the social page + the content to post; a publish *result* carries the platform's
``post_id`` (the durable handle the engagement tracker later measures). Both the
MOCK adapter and the live FB/Zalo adapter produce results of THIS exact shape, and
``An Đăng Bài`` (publish.post) emits a result with these keys so ``An Đo Tương
Tác`` (measure.engagement) can join engagement metrics back to the post.

Keep the field NAMES exact — they are a cross-lane contract.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from services.time_utils import utc_now_iso as _utc_now_iso

#: Canonical column order for a publish result (cross-lane contract). The
#: engagement tracker + any persisted post table key on these names.
POST_RESULT_COLUMNS: tuple[str, ...] = (
    "post_id",
    "platform",
    "page",
    "permalink",
    "status",
    "published_at",
)

#: Supported social platforms. ``zalo`` = Zalo Official Account; ``facebook`` =
#: a Facebook Page. The adapter validates ``page`` against the platform.
SUPPORTED_PLATFORMS: tuple[str, ...] = ("facebook", "zalo")


@dataclass(frozen=True)
class SocialPost:
    """One thing to publish: a piece of content to a social page.

    ``platform`` is one of :data:`SUPPORTED_PLATFORMS`; ``page`` is the platform
    page identifier (a Facebook Page id or a Zalo OA id). ``content`` is the
    composed post body (already brand-voiced by ``An Biên Tập``). ``link`` /
    ``image_url`` are OPTIONAL attachments. ``idempotency_key`` lets a retried
    publish de-duplicate (1 run = 1 post — the run id is the natural key).
    """

    platform: str
    page: str
    content: str
    link: str = ""
    image_url: str = ""
    idempotency_key: str = ""

    @staticmethod
    def from_obj(obj: Any) -> "SocialPost":
        """Coerce a loosely-typed request (dict from a spec / API) into a SocialPost.

        Accepts ``{"platform": ..., "page": ..., "content": ..., ...}``. Platform
        is lowercased; missing optional fields default to blank."""
        if isinstance(obj, SocialPost):
            return obj
        if isinstance(obj, dict):
            return SocialPost(
                platform=str(obj.get("platform") or "").strip().lower(),
                page=str(obj.get("page") or obj.get("page_id") or "").strip(),
                content=str(obj.get("content") or obj.get("message") or ""),
                link=str(obj.get("link") or obj.get("url") or "").strip(),
                image_url=str(obj.get("image_url") or obj.get("image") or "").strip(),
                idempotency_key=str(obj.get("idempotency_key") or "").strip(),
            )
        raise TypeError(f"cannot coerce {type(obj).__name__} to SocialPost")


@dataclass(frozen=True)
class PostResult:
    """The outcome of one publish.

    ``post_id`` is the platform-assigned id (the engagement tracker measures it).
    ``permalink`` is the public URL when the platform returns one. ``status`` is
    ``"published"`` (or ``"sandboxed"`` for the mock adapter, so a run's audit
    trail never mistakes a sandbox post for a real one). ``published_at`` is an
    ISO-8601 UTC timestamp string (JSON-safe for the Temporal activity result).
    """

    post_id: str
    platform: str
    page: str
    permalink: str = ""
    status: str = "published"
    published_at: str = field(default_factory=_utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        """Serialise to the contract column dict (stable key order)."""
        return {
            "post_id": self.post_id,
            "platform": self.platform,
            "page": self.page,
            "permalink": self.permalink,
            "status": self.status,
            "published_at": self.published_at,
        }
