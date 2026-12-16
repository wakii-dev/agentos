"""Why one file of a ``folder_transfer`` step was not sent, and what that says about the
others (spec ``cowork-folder-transfer`` D-12, D-19). Split from ``folder_transfer``.

Harness mapping (rules G0): **Validation**. The codes are the host's
(``apps/cowork/src-tauri/src/folder_jobs.rs``) and the tool door's (``run_faults``).
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from ..run_faults import BUSINESS, classify
from .mcp_call import McpCallActivityError

#: KNOWN not to have arrived (408 and every 5xx are not: ``folder_jobs.rs::answer_of``), for a
#: reason a new link or a moment may cure.
RETRY_CODES = frozenset({"upload_unreachable", "upload_client", "http_401", "http_403",
                          "http_410", "http_429"})
#: The same answer waits for every other file.
STOP_CODES = frozenset({"grant_miss", "upload_host_miss", "write_denied", "policy_invalid",
                         "level_exceeded", "payload_invalid", "unsupported_kind",
                         "sent_mark_unavailable", "device_revoked", "deadline"})
#: Names the host accepts in a signed link (``folder_jobs.rs::signed_headers``).
_LINK_HEADERS = re.compile(r"content-type|content-md5|x-(?:amz|goog)-[a-z0-9-]+", re.I)


class Refused(Exception):
    """This file was not sent. ``outside``: the reason is not about the file. ``stop``: it
    holds for every other file too."""

    def __init__(self, code: str, *, outside: bool = False, stop: bool = False) -> None:
        self.code, self.outside, self.stop = code, outside, stop
        super().__init__(code)


def link_refusal(exc: McpCallActivityError) -> Refused:
    code = f"link_{exc.code or exc.reason}"
    if classify(exc.reason, exc.code) == BUSINESS:
        return Refused(code)
    transient = exc.reason in ("http", "timeout") and not exc.non_retryable
    return Refused(code, outside=transient, stop=not transient)


def checked_link(output: Any, *, url_field: str, headers_field: str,
                 hosts: list[str]) -> dict[str, Any]:
    """``external_upload`` from the tool's answer, or :class:`Refused`. Its text never
    carries the link."""
    from ..refs import walk_path

    url = walk_path(output, url_field.split("."))
    headers = walk_path(output, headers_field.split(".")) or {}
    try:
        parts = urlsplit(url if isinstance(url, str) else "")
        host = (parts.hostname or "") + (f":{parts.port}" if parts.port not in (None, 443)
                                         else "")
    except ValueError:
        raise Refused("link_invalid") from None
    if parts.scheme != "https" or not host or len(url) > 8192 or parts.username:
        raise Refused("link_invalid")
    if host.lower() not in hosts:
        raise Refused("upload_host_miss", stop=True)
    if not isinstance(headers, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in headers.items()):
        raise Refused("link_invalid")
    if not all(_LINK_HEADERS.fullmatch(name) for name in headers):
        raise Refused("link_invalid", stop=True)  # the tool signs every link this way
    return {"url": url, **({"headers": headers} if headers else {})}


__all__ = ["RETRY_CODES", "Refused", "STOP_CODES", "checked_link", "link_refusal"]
