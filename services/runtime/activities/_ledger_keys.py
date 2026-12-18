"""Ledger-copy helper for ``mcp_call._redact`` (#2560).

Kept out of ``mcp_call.py`` only to respect the file-size budget; ``_redact`` is the single
caller.
"""
from __future__ import annotations

import re
from typing import Any

_TRACKER_KEY = re.compile(r"^[A-Z][A-Z0-9]{1,15}-[0-9]{1,9}$")
#: #3143: the id a tool returns for what it wrote (Jira comment / attachment). The phone rule
#: masked ids from 1680000 on, so ``_platform_writes`` lost the bot's own comments.
_ID_KEYS = frozenset({"id", "comment_id"})
_BARE_ID = re.compile(r"^[0-9]{1,19}$")


def restore_whole_value_keys(original: Any, redacted: Any, key: str | None = None) -> Any:
    """Put back a string leaf whose WHOLE original value is a bare tracker key, or a bare
    numeric id under an id key (``id`` / ``comment_id``, #3143).

    Both are lookup keys of the ledger (read by ``_platform_writes`` to tell what the platform
    wrote, #2375/#2560/#3143), but the redactor sometimes masks them (a key as a person name,
    a 7-digit id as a phone number), so the lookup silently finds nothing. Neither carries
    personal data. Only a whole-value match is restored; a string that merely contains one
    stays as the redactor produced it, and a bare number under any other key stays masked.
    Walks both trees in parallel and keeps the redacted node wherever the shapes differ.
    """
    if isinstance(original, str):
        if isinstance(redacted, str) and (
                _TRACKER_KEY.fullmatch(original)
                or (key in _ID_KEYS and _BARE_ID.fullmatch(original))):
            return original
        return redacted
    if isinstance(original, dict) and isinstance(redacted, dict):
        return {k: (restore_whole_value_keys(original[k], v, k) if k in original else v)
                for k, v in redacted.items()}
    if (isinstance(original, list) and isinstance(redacted, list)
            and len(original) == len(redacted)):
        return [restore_whole_value_keys(o, r) for o, r in zip(original, redacted)]
    return redacted


#: What the ledger and the audit event hold for an answer that must not be stored.
NOT_STORED = {"stored": False}


def ledger_output(inputs: dict, output: Any) -> dict[str, Any] | None:
    """The stored form of an answer the caller declared a secret (``store_output=False``): the
    names of its fields and nothing else. ``None`` ⇒ store it redacted, as usual.

    For an answer that IS a capability, e.g. a presigned upload link: the redactor masks
    personal data, not a signed URL, so it would sit readable in ``tool_invocations`` and
    ``audit_events`` (spec cowork-folder-transfer R-9)."""
    if inputs.get("store_output") is not False:
        return None
    fields = sorted(str(k) for k in output) if isinstance(output, dict) else []
    return {**NOT_STORED, "fields": fields}
