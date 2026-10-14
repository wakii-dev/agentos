"""Privacy-safe URL rendering for session-probe logs.

Probe targets and final browser URLs can contain OAuth codes, signed query parameters,
fragments, or accidental URL userinfo.  Operational logs need the route shape for portal
policy curation, never those credentials.  Keep this helper dependency-free so both the
session-side and anonymous differential paths use one redaction contract.
"""
from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

_MAX_LOG_URL = 2048
_INVALID_URL = "<invalid-url>"


def safe_log_url(url: str | None) -> str | None:
    """Return bounded ``scheme://host[:port]/path`` for logging.

    Userinfo, query, and fragment are always removed.  Invalid/non-absolute values are
    replaced rather than echoed, because malformed input is the least trustworthy value
    to copy into logs.
    """
    if url is None:
        return None
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if parsed.scheme not in ("http", "https") or not host:
            return _INVALID_URL
        display_host = f"[{host}]" if ":" in host else host
        port = parsed.port
        netloc = f"{display_host}:{port}" if port is not None else display_host
        rendered = urlunsplit((parsed.scheme, netloc, parsed.path or "", "", ""))
    except (TypeError, ValueError):
        return _INVALID_URL
    if len(rendered) > _MAX_LOG_URL:
        return rendered[:_MAX_LOG_URL] + "…[truncated]"
    return rendered


__all__ = ["safe_log_url"]
