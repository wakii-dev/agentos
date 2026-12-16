"""Scan the KB hit pool at compose with the Guard Plane; in enforce, isolate hits and drop blocked ones."""
from __future__ import annotations

from typing import Any


def scan_hits(turn: Any, hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Scan each hit with its stored stamp; in enforce, isolate each and drop the blocked."""
    from services.api.config import settings

    from .. import kb_answer_prompt as copy
    from .. import kb_chunk_fit
    from . import guard_plane_data
    from .guard_plane_client import DataSegment, ScanStamp

    if settings.guard_plane_data_mode == "off" or not hits:
        return hits
    segments = []
    for hit in hits:
        try:
            stored = hit["metadata"]["guard_scan"]
            stamp = ScanStamp(stored["detector_version"], stored["policy_version"], stored["action"])
        except (KeyError, TypeError):
            stamp = None
        text = kb_chunk_fit.fit_chunk(
            str(hit.get("text") or ""), question=turn.redacted_search_question,
            head_cap=copy.MAX_CHUNK_CHARS, table_cap=copy.MAX_TABLE_CHUNK_CHARS).text
        segments.append(DataSegment(
            str(hit["chunk_id"]), text, f"kb:{hit.get('document_id')}", stamp))
    # TD-0315: the scan is an HTTP call, so the turn holds no DB slot while it waits; the
    # reads before it are done and the connection re-leases on the next query.
    turn.conn.commit()
    result = guard_plane_data.isolate(segments, "retrieval", "kb_retrieval", turn.tainted)
    if settings.guard_plane_data_mode != "enforce":
        return hits
    turn.tainted = turn.tainted or result.tainted
    kept = []
    for hit, text in zip(hits, result.texts):
        if str(hit["chunk_id"]) not in result.blocked:
            kept.append({**hit, "isolated": text, "isolation_line": result.system_line})
    return kept
