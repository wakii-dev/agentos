"""Ledger-copy helper for ``mcp_call._redact`` (#2560).

Kept out of ``mcp_call.py`` only to respect the file-size budget; ``_redact`` is the single
caller.
"""
from __future__ import annotations

import re
from typing import Any

_TRACKER_KEY = re.compile(r"^[A-Z][A-Z0-9]{1,15}-[0-9]{1,9}$")


def restore_whole_value_keys(original: Any, redacted: Any) -> Any:
    """Put back a string leaf whose WHOLE original value is a bare tracker key.

    The ledger's ``request_redacted.issue_key`` is a lookup key (read by
    ``_platform_writes`` to tell what the platform wrote, #2375/#2560), but the NER layer
    sometimes masks a key as a person name, so the lookup silently finds nothing. A bare
    key carries no personal data. Only a whole-value match is restored; a string that merely
    contains a key stays as the redactor produced it. Walks both trees in parallel and keeps
    the redacted node untouched wherever the shapes differ.
    """
    if isinstance(original, str):
        if isinstance(redacted, str) and _TRACKER_KEY.fullmatch(original):
            return original
        return redacted
    if isinstance(original, dict) and isinstance(redacted, dict):
        return {k: (restore_whole_value_keys(original[k], v) if k in original else v)
                for k, v in redacted.items()}
    if (isinstance(original, list) and isinstance(redacted, list)
            and len(original) == len(redacted)):
        return [restore_whole_value_keys(o, r) for o, r in zip(original, redacted)]
    return redacted
