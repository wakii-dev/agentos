"""V1 (Stage-4 vision) — extract image URLs from a conversation transcript.

A conversation in the QA-scoring feature is a line-based transcript where an
uploaded image appears as an embedded JSON blob, e.g.::

    [01:19:23] Customer: {"type":"image","file_url":"https://.../photo.jpg","file_name":"photo.jpg"}

``extract_image_urls`` scans the free text for those ``{"type":"image", ...}`` blobs
and returns the ordered, de-duplicated list of ``http(s)`` urls (from the ``file_url``
or ``url`` field). It is PURE (no network) and GENERIC — nothing pharmacist-specific:
any transcript whose images use the same blob shape flows through identically.

Design choices (kept deliberately small + robust):
    * The blobs are FLAT JSON objects (no nested braces), so a non-greedy
      ``{...}`` regex reliably isolates each candidate; each candidate is parsed
      with :func:`json.loads` (tolerant — a non-object / malformed candidate is
      skipped, never raises).
    * Only ``type == "image"`` blobs contribute a url; only ``http``/``https``
      urls are kept (a ``data:``/``file:``/relative url is skipped — the fetch
      layer additionally SSRF-guards the host).
    * The result is capped at ``max_images`` (config ``AGENTOPS_SCORING_MAX_IMAGES``,
      default 6) so a pathological transcript can't fan out into hundreds of image
      fetches; order is first-seen (transcript order), duplicates removed.
"""
from __future__ import annotations

import json
import re

# Non-greedy flat-object matcher: an image blob is a single ``{...}`` with no nested
# object, so this isolates each candidate without over-matching across the line.
_OBJ_RE = re.compile(r"\{[^{}]*\}")


def _url_from_blob(blob: dict) -> str | None:
    """The image url a blob carries, if it is an image blob. Accepts ``file_url``
    (the FRT chat shape) or ``url`` (generic). Returns ``None`` for a non-image blob
    or a non-http(s) value."""
    if str(blob.get("type", "")).strip().lower() != "image":
        return None
    url = blob.get("file_url") or blob.get("url")
    if not isinstance(url, str):
        return None
    url = url.strip()
    return url if url.lower().startswith(("http://", "https://")) else None


def extract_image_urls(conversation_text: str, *, max_images: int | None = None) -> list[str]:
    """Return the ordered, de-duplicated ``http(s)`` image urls embedded in
    ``conversation_text`` as ``{"type":"image","file_url"|"url":"<https>"}`` blobs.

    ``max_images`` caps the count (default: config ``get_scoring_max_images()``);
    non-http urls and malformed blobs are skipped. Never raises on bad input —
    a text with no image blobs returns ``[]``."""
    if not conversation_text:
        return []
    if max_images is None:
        from services.api.config import get_scoring_max_images

        max_images = get_scoring_max_images()

    seen: set[str] = set()
    out: list[str] = []
    for m in _OBJ_RE.finditer(conversation_text):
        candidate = m.group(0)
        # Cheap pre-filter before the json parse (most braces aren't image blobs).
        if '"image"' not in candidate:
            continue
        try:
            blob = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(blob, dict):
            continue
        url = _url_from_blob(blob)
        if url and url not in seen:
            seen.add(url)
            out.append(url)
            if len(out) >= max_images:
                break
    return out


__all__ = ["extract_image_urls"]
