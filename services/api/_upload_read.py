"""Bounded read of an uploaded file — the ONE way an API route reads upload bytes.

A bare ``await file.read()`` pulls the whole body into the API pod's memory before
any size check runs, so a single oversize upload can exhaust the pod (TD-0721).
``read_bounded`` reads in chunks and stops as soon as the running total passes the
caller's cap: at most ``limit + 1`` bytes are ever held. The cap itself is owned by
the caller's module (``SAMPLE_MAX_FILE_SIZE``, ``_kb_upload.FALLBACK_MAX_BYTES``,
``_kb_shorthand_import.MAX_IMPORT_BYTES``) — this module defines no limit of its own.

Oversize fails loud with the API's existing 413 envelope
``{"error": "FILE_TOO_LARGE", "detail": ...}`` (same shape as
``_kb_upload.validate_size`` and ``routes_uploads`` sample upload).
``services/tests/test_upload_bounded_read.py`` bans an unbounded read in
``services/api`` so a new route cannot bypass this.
"""
from __future__ import annotations

import math
from typing import Protocol

from fastapi import HTTPException

#: Chunk size for one ``read`` call — small enough to bound the overshoot, large
#: enough that a normal upload is a handful of calls.
READ_CHUNK_BYTES = 1024 * 1024

_KB = 1024
_MB = 1024 * 1024


def size_text(n: int, *, up: bool = False) -> str:
    """Bytes → the size a user reads: ``"25 MB"`` / ``"12,3 MB"`` / ``"512 KB"``.

    One decimal with a Vietnamese comma (``,0`` dropped); below 1 MB in whole KB
    (at least 1 KB). ``up`` rounds UP (a file's size), default DOWN (a limit), so
    a file just over its limit never reads "25 MB vượt giới hạn 25 MB". The ONE
    formatter for upload-size messages (``_kb_upload.too_large_text`` reuses it).
    """
    rnd = math.ceil if up else math.floor
    if n < _MB:
        return f"{max(1, int(rnd(n / _KB)))} KB"
    whole, frac = divmod(int(rnd(n * 10 / _MB)), 10)
    return f"{whole} MB" if frac == 0 else f"{whole},{frac} MB"


class _AsyncReadable(Protocol):
    async def read(self, size: int = -1) -> bytes: ...


async def read_bounded(file: _AsyncReadable, limit: int) -> bytes:
    """Return the upload's bytes, or raise 413 ``FILE_TOO_LARGE`` past ``limit``.

    Never reads more than ``limit + 1`` bytes from ``file``.
    """
    if limit < 0:
        raise ValueError(f"read_bounded: limit must be >= 0, got {limit}")
    buf = bytearray()
    while True:
        want = min(READ_CHUNK_BYTES, limit + 1 - len(buf))
        chunk = await file.read(want)
        if not chunk:
            return bytes(buf)
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, {
                "error": "FILE_TOO_LARGE",
                # Shown verbatim by the Portal (MR !1089): a size the user reads, not bytes.
                "detail": f"Tệp vượt giới hạn {size_text(limit)}.",
            })
