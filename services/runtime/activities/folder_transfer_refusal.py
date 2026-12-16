"""Why one file of a ``folder_transfer`` step was not sent, and what that says about the
others (spec ``cowork-folder-transfer`` D-12, D-19, D-24…D-28). Split from ``folder_transfer``.

Harness mapping (rules G0): **Validation**. The codes are the host's
(``apps/cowork/src-tauri/src/folder_jobs.rs``) and the tool door's (``run_faults``).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable
from urllib.parse import urlsplit

from ..devices.features import covers
from ..refs import walk_path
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
#: Limits of the contract (`EdgeJobExternalUpload`).
_FORM_NAME = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_MAX_FORM_FIELDS = 30
#: S3 answers such a form with a redirect AFTER storing the file, and the host reads a
#: redirect as "may have arrived". `${filename}` is refused with them: the host sends every
#: file under one name, so each would replace the last.
_REDIRECT_FIELDS = frozenset({"success_action_redirect", "redirect"})


class Refused(Exception):
    """This file was not sent. ``outside``: the reason is not about the file. ``stop``: it
    holds for every other file too. ``final``: the destination answered that it will never
    take what it was sent, so the file may be sent anew. ``said``: the system's own words about
    this file (``clean_words``), only ever shown. ``sent``: they answer a confirmation that may
    have gone through, so the file may be there."""

    def __init__(self, code: str, *, outside: bool = False, stop: bool = False,
                 final: bool = False, said: str = "") -> None:
        self.code, self.outside, self.stop, self.final = code, outside, stop, final
        self.said, self.sent = said, False
        super().__init__(code)


#: The destination never got the file / did not say whether it has it.
NOT_RECEIVED, NOT_CONFIRMED = "not_received", "not_confirmed"
#: ``refused:<CODE>``: the system named why it refuses THIS file (``note_for`` shows it).
REFUSED_PREFIX = "refused:"
_SYSTEM_CODE = re.compile(r"([1-5][0-9]{2}):([A-Z][A-Z0-9_]{2,63})?")
#: Read differently by different URL parsers.
_UNCLEAR_URL = re.compile(r"[\s\\\x00-\x1f\x7f]")


def system_answer(exc: McpCallActivityError) -> tuple[int | None, str]:
    """``(status, code)`` when the system answered with an error code
    (``mcp_aegis_result.system_code``; a 429 may have none), else ``(None, "")``."""
    match = _SYSTEM_CODE.fullmatch(exc.upstream_code or "")
    return (int(match[1]), match[2] or "") if match else (None, "")



#: Longest message of the receiving system shown for one file, and read of it at all.
SAID_CHARS, _SAID_READ_CHARS = 200, 2000
#: A word that is, or may be part of, a link: a scheme, a host with a path, a signed query.
_SAID_LINK = re.compile(
    r"[/\\]{2}|%2f|www\.|[a-z0-9-]\.(?:[a-z]{2,24}|[0-9]{1,3})(?::[0-9]+)?[/\\]"
    r"|[a-z0-9]:[0-9]{2,5}[/\\]|\?\S+=|x-(?:amz|goog)-|(?:sig|signature|policy|credential|token)=",
    re.I)


def clean_words(text: Any, redact: Callable[[str], Any]) -> str:
    """Outside words as one short line of plain text: no control or invisible character, no
    personal data (``redact``), no link, nothing that looks like a credential. The invisible
    ones go FIRST: they would hide a phone number or a link from the checks after them."""
    from ..tools.secret_patterns import mask_secret_patterns

    if not isinstance(text, str):
        return ""
    plain = "".join(" " if c.isspace() else c for c in text[:_SAID_READ_CHARS]
                    if c.isspace() or unicodedata.category(c)[0] != "C")
    plain = redact(" ".join(plain.split()))
    if not isinstance(plain, str):  # the redaction failed: nothing is shown
        return ""
    plain = " ".join("…" if _SAID_LINK.search(word) else word
                     for word in mask_secret_patterns(plain, "…").split())
    if not any(c.isalnum() for c in plain):  # nothing but what was taken out
        return ""
    return plain if len(plain) <= SAID_CHARS else plain[:SAID_CHARS - 1].rstrip() + "…"


def _about_the_file(status: int | None) -> bool:
    """A 4xx answer is about this request; 408, 429 and 5xx say nothing about the file."""
    return status is not None and 400 <= status < 500 and status not in (408, 429)


#: Said about the caller or an earlier confirmation, not about the file that was sent.
_NOT_THE_FILE = frozenset({401, 403, 409})
#: Said about one confirmation: the next file's may go through.
_ONE_CONFIRMATION = frozenset({"not_found", "conflict"})


def link_refusal(exc: McpCallActivityError) -> Refused:
    status, name = system_answer(exc)
    if _about_the_file(status):
        return Refused(f"{REFUSED_PREFIX}{name}")
    code = f"link_{exc.code or exc.reason}"
    if classify(exc.reason, exc.code) == BUSINESS:
        return Refused(code)
    transient = exc.reason in ("http", "timeout") and not exc.non_retryable
    return Refused(code, outside=transient, stop=not transient)


def confirm_refusal(exc: McpCallActivityError, not_received: frozenset[str]) -> Refused:
    """Why a confirmation failed. Only the system's own named answer about the file ends it:
    anything else may follow a confirmation that went through and lost its answer, so the
    receipt is kept and asked about again. ``stop`` here needs a second file in a row
    (``folder_transfer.DENIED_STREAK``): a right may be missing for one person only."""
    status, name = system_answer(exc)
    if {name, exc.code} & not_received:
        return Refused(NOT_RECEIVED)
    if _about_the_file(status) and status not in _NOT_THE_FILE:
        return Refused(f"{REFUSED_PREFIX}{name}", final=True)
    transient = (exc.reason in ("http", "timeout") and not exc.non_retryable
                 and status not in _NOT_THE_FILE
                 and classify(exc.reason, exc.code) != BUSINESS)
    one = status == 409 or exc.code in _ONE_CONFIRMATION
    return Refused(NOT_CONFIRMED, outside=transient, stop=not transient and not one)


def refused_answer(output: Any, not_received: frozenset[str]) -> Refused | None:
    """A tool may hand an error body back as a plain answer (200, ``success: false``). Read as
    "taken", it would mark the file done: so it is a refusal here. It has no status to say
    whose fault it is, so it is never ``final``."""
    body = output if isinstance(output, dict) else {}
    name = body.get("errorCode")
    if not name and body.get("success") is not False:
        return None
    if name in not_received:
        return Refused(NOT_RECEIVED)
    if isinstance(name, str) and _SYSTEM_CODE.fullmatch(f"400:{name}"):
        return Refused(f"{REFUSED_PREFIX}{name}")
    return Refused(NOT_CONFIRMED, outside=True)


def checked_link(output: Any, plan: Any, *, hosts: list[str], forms: bool) -> dict[str, Any]:
    """``external_upload`` from the tool's answer, or :class:`Refused`. Its text never
    carries the link. ``plan``: where the answer has each part. ``forms``: the machine
    announced ``folder_transfer_form``, so it may get a form and a host with a path (D-29)."""

    def at(path: str) -> Any:
        return walk_path(output, path.split("."))

    url, headers = at(plan.url_field), at(plan.headers_field) or {}
    try:
        parts = urlsplit(url if isinstance(url, str) else "")
        host = (parts.hostname or "") + (f":{parts.port}" if parts.port not in (None, 443)
                                         else "")
    except ValueError:
        raise Refused("link_invalid") from None
    if parts.scheme != "https" or not host or len(url) > 8192 or parts.username is not None \
            or _UNCLEAR_URL.search(url):
        raise Refused("link_invalid")
    if not covers(hosts, host.lower(), parts.path):
        raise Refused("upload_host_miss", stop=True)
    if not _texts(headers, 1024):
        raise Refused("link_invalid")
    if not all(_LINK_HEADERS.fullmatch(name) for name in headers):
        raise Refused("link_invalid", stop=True)  # the tool signs every link this way
    link: dict[str, Any] = {"url": url, **({"headers": headers} if headers else {})}
    method = at(plan.method_field)
    method = "PUT" if method is None else str(method).upper()
    if method == "POST":
        fields, file_field = at(plan.form_field) or {}, at(plan.form_file_field)
        if (not _texts(fields, 8192) or len(fields) > _MAX_FORM_FIELDS
                or not all(_FORM_NAME.fullmatch(name) for name in fields)
                or not isinstance(file_field, str) or not _FORM_NAME.fullmatch(file_field)
                or file_field.lower() in {name.lower() for name in fields}
                or "content-type" in {name.lower() for name in headers}):
            raise Refused("link_invalid")
        if (_REDIRECT_FIELDS & {name.lower() for name in fields}
                or any("${filename}" in value for value in fields.values())):
            raise Refused("link_invalid", stop=True)
        link.update(method="POST", fields=fields, file_field=file_field)
    elif method != "PUT":
        raise Refused("link_invalid", stop=True)
    plain = [entry for entry in hosts if "/" not in entry]
    if not forms and (method == "POST" or not covers(plain, host.lower(), parts.path)):
        raise Refused("client_outdated", stop=True)
    return link


def _texts(value: Any, limit: int) -> bool:
    return isinstance(value, dict) and all(
        isinstance(k, str) and isinstance(v, str) and len(v) <= limit for k, v in value.items())


__all__ = ["NOT_CONFIRMED", "NOT_RECEIVED", "REFUSED_PREFIX", "RETRY_CODES", "Refused",
           "STOP_CODES", "checked_link", "confirm_refusal", "link_refusal", "refused_answer",
           "system_answer"]
