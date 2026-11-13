"""V2 (Stage-4 vision) — SSRF-guarded image fetch + base64 for multimodal LLM calls.

The multimodal path needs to hand a VL model the actual image bytes. Local ollama
cannot fetch a remote url itself, so a public url must be inlined as a
``data:<mime>;base64,...`` URI (the proven path). This module is the ONE place that
downloads an image, so the security controls live in a single, testable spot:

    SECURITY (SSRF): a conversation is UNTRUSTED input, so a url it carries must
    never make the server fetch an arbitrary internal address. ``fetch_image_bytes``
    therefore only downloads a url that (a) uses ``https`` (no ``http``/``ftp``/
    ``file``/``data``) and (b) whose host matches an allowlisted suffix at a DNS-label
    boundary (config ``AGENTOS_IMAGE_HOST_ALLOWLIST``, default ``.fptcloud.com`` —
    the public FRT S3). Redirects are NOT followed (a 3xx to an internal host cannot
    bypass the allowlist), the body is STREAMED with a byte cap
    (``AGENTOS_IMAGE_MAX_BYTES``) so an oversize image is aborted mid-download, and a
    timeout bounds the fetch. Everything is BEST-EFFORT: any failure (disallowed host,
    timeout, oversize, transport error) returns ``None`` so the caller simply skips
    that image rather than aborting the whole judgement.

Two content builders (kept here so both providers share the fetch + guard):
    * :func:`build_openai_image_parts` → OpenAI-compat ``image_url`` parts
      (inline data-URI or url passthrough per ``image_mode``).
    * :func:`build_anthropic_image_blocks` → Anthropic ``image`` blocks (base64).
"""
from __future__ import annotations

import base64
import logging
from urllib.parse import urlparse

import httpx

logger = logging.getLogger("agentos.ai.image_fetch")

# Map a Content-Type / url suffix → the media type both providers expect.
_MIME_BY_EXT = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
    "gif": "image/gif", "webp": "image/webp",
}
_DEFAULT_MIME = "image/jpeg"
_DATA_URI_MIMES = frozenset(_MIME_BY_EXT.values())


def decode_image_data_uri(url: str) -> tuple[bytes, str] | None:
    """``data:image/<jpeg|png|gif|webp>;base64,<…>`` → ``(bytes, media_type)``, else ``None``.

    Local decode, NO network — so it is not an SSRF surface and needs no host allowlist.
    Only the four image types both providers accept, only base64, capped at
    ``AGENTOS_IMAGE_MAX_BYTES`` (checked on the encoded length first, so a huge
    string is refused before it is decoded). The path for an image the server already
    holds (OCR page renders): handing the model the bytes instead of a presigned url
    keeps a backend→backend call off the public object-store host (#1120)."""
    if not url.startswith("data:"):
        return None
    head, sep, payload = url.partition(",")
    if not sep:
        return None
    meta = head[len("data:"):].split(";")
    mime = meta[0].strip().lower()
    if mime == "image/jpg":
        mime = "image/jpeg"
    if mime not in _DATA_URI_MIMES or "base64" not in (m.strip().lower() for m in meta[1:]):
        return None
    from services.api.config import get_image_max_bytes

    max_bytes = get_image_max_bytes()
    if len(payload) > (max_bytes * 4) // 3 + 4:
        return None
    try:
        data = base64.b64decode(payload, validate=True)
    except (ValueError, TypeError):
        return None
    if not data or len(data) > max_bytes:
        return None
    return data, mime


def _host_allowed(url: str) -> bool:
    """True iff ``url`` is ``https`` AND its host matches an allowlisted suffix at a
    DNS-label boundary (SSRF guard). Everything else is rejected:

      * non-``https`` scheme (``http`` cleartext, ``ftp``, ``file``, ``data``, blank) —
        the public FRT S3 is https, so a downgrade/other scheme is never fetched;
      * a blank host, an IP literal, or a cluster/internal host (they don't match an
        allowlisted public suffix);
      * a look-alike host that merely *ends with* the suffix text without a label
        boundary (e.g. ``evilfptcloud.com`` for suffix ``fptcloud.com``) — matching is
        anchored to a ``.`` boundary, so it is ROBUST whether or not the configured
        suffix carries a leading dot.
    """
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "https":  # https ONLY — no http/ftp/file/data/etc.
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    from services.api.config import get_image_host_allowlist

    for suf in get_image_host_allowlist():
        apex = suf.strip().lstrip(".").lower()  # normalise: apex domain, dot-independent
        if not apex:
            continue
        if host == apex or host.endswith("." + apex):  # label-boundary match
            return True
    return False


def can_deliver_image(url: str, *, size_bytes: int | None = None) -> bool:
    """Whether the builders below can actually deliver this image to a model.

    The builders are best-effort BY DESIGN: a url that fails the guard or the fetch
    is skipped so one bad image cannot abort a whole judgement. That is wrong for a
    caller whose entire output IS the image — OCR, where a text-only call makes the
    model invent the page (measured 2026-10-17: ``tokens_in=242``,
    ``tokens_out=3000`` for a page the model never saw, TD-0451). Such a caller asks
    FIRST and fails loud instead of shipping fabricated text.

    Pure: ``urlparse`` + config, NO network. It reports the two deterministic
    reasons a delivery is dropped downstream: the SSRF guard's verdict (``https`` +
    allowlisted host — exactly what silently dropped every page image on a deploy
    whose object store is not in ``AGENTOS_IMAGE_HOST_ALLOWLIST``), and, when the
    caller already knows the image size, the ``AGENTOS_IMAGE_MAX_BYTES`` cap
    :func:`fetch_image_bytes` aborts on. Deliberately conservative for
    ``url``-passthrough mode (a remote VL server fetches it itself, so our allowlist
    would not apply): a loud refusal naming the env var beats a silent text-only
    call, and the fix is the same one that makes inline mode work.
    """
    if url.startswith("data:"):  # an inline image: deliverable iff it decodes within the cap
        return decode_image_data_uri(url) is not None
    if not _host_allowed(url):
        return False
    if size_bytes is None:
        return True
    from services.api.config import get_image_max_bytes

    return int(size_bytes) <= get_image_max_bytes()


def _guess_mime(url: str, content_type: str | None) -> str:
    """Resolve the image media type from the response Content-Type, falling back to
    the url extension, then a jpeg default."""
    if content_type:
        ct = content_type.split(";")[0].strip().lower()
        if ct.startswith("image/") and ct != "image/jpg":  # normalise the non-standard image/jpg
            return ct
        if ct == "image/jpg":
            return "image/jpeg"
    ext = url.rsplit(".", 1)[-1].lower() if "." in url.rsplit("/", 1)[-1] else ""
    return _MIME_BY_EXT.get(ext, _DEFAULT_MIME)


def fetch_image_bytes(url: str) -> tuple[bytes, str] | None:
    """Best-effort download of ``url`` → ``(bytes, media_type)`` or ``None``.

    SSRF-guarded (host allowlist + https only, redirects NOT followed), size-capped
    (streamed, aborted mid-download on overflow) and timed. Returns ``None`` on ANY
    problem (disallowed host, oversize, timeout, non-2xx, transport error) so the
    caller skips the image without failing the whole call. A ``data:`` image is decoded
    locally (:func:`decode_image_data_uri`), never fetched."""
    if url.startswith("data:"):
        return decode_image_data_uri(url)
    if not _host_allowed(url):
        logger.warning("image fetch skipped (host not allowlisted): %s", url[:120])
        return None
    from services.api.config import get_image_fetch_timeout_s, get_image_max_bytes

    max_bytes = get_image_max_bytes()
    try:
        # follow_redirects=False: a 3xx to an internal host is NEVER followed, so a
        # redirect cannot bypass the host allowlist (SSRF). stream(): the body is read
        # in chunks so an oversize image is aborted MID-DOWNLOAD (peak memory bounded to
        # ~max_bytes) instead of being fully buffered before the size check.
        with httpx.Client(timeout=get_image_fetch_timeout_s(), follow_redirects=False) as client:
            with client.stream("GET", url) as resp:
                resp.raise_for_status()
                declared = resp.headers.get("content-length")
                if declared is not None:
                    try:
                        if int(declared) > max_bytes:
                            logger.warning("image fetch skipped (content-length %s > %d bytes): %s",
                                           declared, max_bytes, url[:120])
                            return None
                    except ValueError:
                        pass  # unparseable header → fall through to the streamed cap
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    total += len(chunk)
                    if total > max_bytes:  # a lying/chunked oversize body is cut off here
                        logger.warning("image fetch skipped (%d > %d bytes): %s",
                                       total, max_bytes, url[:120])
                        return None
                    chunks.append(chunk)
            return b"".join(chunks), _guess_mime(url, resp.headers.get("content-type"))
    except (httpx.HTTPError, ValueError) as exc:  # transport / status / bad url → skip
        logger.warning("image fetch failed (%s): %s", type(exc).__name__, url[:120])
        return None


def fetch_image_as_data_uri(url: str) -> str | None:
    """Best-effort ``url`` → ``data:<mime>;base64,<...>`` URI, or ``None`` on failure
    (see :func:`fetch_image_bytes`)."""
    got = fetch_image_bytes(url)
    if got is None:
        return None
    data, mime = got
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def build_openai_image_parts(urls: list[str], *, image_mode: str, base_url: str) -> list[dict]:
    """OpenAI-compat ``image_url`` content parts for ``urls``.

    ``image_mode`` (from the tier config): ``inline`` always base64-inlines;
    ``url`` always passes the raw url through; ``auto`` inlines for a local ollama
    endpoint (which can't fetch remote urls) and passes the url through otherwise
    (a deployed vLLM VL fetches it). An already-``data:`` url passes through as-is.
    A url that fails to fetch (inline mode) is SKIPPED (best-effort)."""
    inline = image_mode == "inline" or (image_mode == "auto" and _is_local_endpoint(base_url))
    parts: list[dict] = []
    for url in urls:
        if url.startswith("data:") or not inline:
            parts.append({"type": "image_url", "image_url": {"url": url}})
            continue
        data_uri = fetch_image_as_data_uri(url)
        if data_uri:
            parts.append({"type": "image_url", "image_url": {"url": data_uri}})
    return parts


def build_anthropic_image_blocks(urls: list[str]) -> list[dict]:
    """Anthropic ``image`` content blocks (base64) for ``urls`` — each fetched +
    encoded via the shared guard. A url that fails to fetch is SKIPPED."""
    blocks: list[dict] = []
    for url in urls:
        got = fetch_image_bytes(url)
        if got is None:
            continue
        data, mime = got
        blocks.append({
            "type": "image",
            "source": {"type": "base64", "media_type": mime,
                       "data": base64.b64encode(data).decode("ascii")},
        })
    return blocks


def _is_local_endpoint(base_url: str) -> bool:
    """Heuristic for an ollama-style local endpoint that must receive inlined base64
    (it does not fetch remote urls itself): localhost / 127.0.0.1 / an ``ollama`` host
    / the default ollama port. A deployed vLLM url is treated as remote (url passthrough)."""
    host = (urlparse(base_url).hostname or "").lower() if base_url else ""
    return (
        host in ("localhost", "127.0.0.1", "::1")
        or "ollama" in host
        or ":11434" in (base_url or "")
    )


__all__ = [
    "can_deliver_image", "fetch_image_bytes", "fetch_image_as_data_uri",
    "build_openai_image_parts", "build_anthropic_image_blocks",
]
