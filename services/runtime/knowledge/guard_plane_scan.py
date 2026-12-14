"""Stamp each KB chunk with the Guard Plane's verdict on it, read with its neighbours."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Sequence

from services.runtime.ai.guard import guard_plane_data
from services.runtime.ai.guard.guard_plane_client import DataSegment

logger = logging.getLogger("agentos.runtime.knowledge.guard_plane_scan")

#: Characters of the previous and next chunk joined around the one scanned.
NEIGHBOUR_CHARS = 512
MAX_JOINED_BYTES = 32768


def stamp_chunk(texts: Sequence[str], index: int, source: str) -> dict | None:
    """The ``guard_scan`` stamp for ``texts[index]``, or None when it could not be scanned."""
    try:
        return _stamp(texts, index, source)
    except Exception as exc:
        logger.warning("guard plane stamp failed: %s", type(exc).__name__)
        return None


def _stamp(texts: Sequence[str], index: int, source: str) -> dict | None:
    own = texts[index]
    head = texts[index - 1][-NEIGHBOUR_CHARS:] if index else ""
    tail = texts[index + 1][:NEIGHBOUR_CHARS] if index + 1 < len(texts) else ""
    if len((head + own + tail).encode()) > MAX_JOINED_BYTES:
        head = tail = ""
    if len(own.encode()) > MAX_JOINED_BYTES:
        return None
    start = len(head.encode())
    end = start + len(own.encode())
    verdict = guard_plane_data.scan(
        "retrieval", "kb_ingest", [DataSegment(str(index), head + own + tail, source)], False)
    if verdict is None or not verdict.segments or verdict.segments[0].scan_state == "incomplete":
        return None
    result = verdict.segments[0]
    action = result.action
    if result.spans and not any(a < end and b > start for a, b in result.spans):
        action = "allow"
    return {
        "action": action, "category": verdict.category if action != "allow" else "none",
        "detector_version": verdict.detector_version, "policy_version": verdict.policy_version,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def stamp_chunks(texts: Sequence[str], source: str) -> list[dict | None]:
    from services.api.config import settings

    if settings.guard_plane_data_mode == "off":
        return [None] * len(texts)
    stamps: list[dict | None] = []
    for i in range(len(texts)):
        stamp = None if None in stamps else stamp_chunk(texts, i, source)
        stamps.append(stamp)
    return stamps


def stamped_metas(metadata: dict[str, Any] | None, chunks: Sequence[Any], document_id: int) -> list[str]:
    """One metadata JSON per chunk: ``metadata`` plus the chunk's ``guard_scan`` when stamped."""
    stamps = stamp_chunks([c.text for c in chunks], f"kb:{document_id}")
    return [json.dumps({**(metadata or {}), **({"guard_scan": s} if s else {})}) for s in stamps]
