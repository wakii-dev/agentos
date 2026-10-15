"""Ownership and response-header helpers for recording artifacts."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import HTTPException

def _resolve_owner_key(store, *, key: str, recording_id: str, tid: str,
                       allow_provisional: bool) -> str:
    """Resolve a v2 source key to its reconciled skill; v1 never enters this path."""
    if allow_provisional is not True:
        return key
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT skill_id, source_key FROM skill_recordings WHERE id=%s "
               "AND tenant_id=%s AND (skill_id=%s OR source_key=%s)",
            (recording_id, tid, key, key),
        )
    if not row:
        raise HTTPException(404, "recording not found")
    return dict(row).get("skill_id") or key


def _content_disposition(filename: str) -> str:
    """Build an RFC 6266 Content-Disposition value safe against header injection.

    ``filename`` derives from the (attacker-influenced) S3 key, so a raw
    ``filename="..."`` would let a ``"`` break out of the quoted-string or a
    ``\\r\\n`` split the response. We emit an ASCII-sanitised quoted fallback
    (control chars / quotes / backslashes stripped) plus a percent-encoded
    ``filename*`` (RFC 5987) that also carries the real non-ASCII name (e.g.
    Vietnamese ``DANH SÁCH HÓA ĐƠN.xlsx``)."""
    ascii_fallback = "".join(
        ch for ch in filename if 0x20 <= ord(ch) < 0x7F and ch not in '"\\'
    ) or "download"
    encoded = quote(filename, safe="")
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded}"
