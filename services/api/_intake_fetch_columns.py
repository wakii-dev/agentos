"""Fetch-source column resolver (spec intake-fetch-column-sampling R-1).

The column-fidelity gate (``intake_column_check`` / ``_teams_contract``) validates every
op-referenced column against the KNOWN sampled header — historically ONLY uploaded-file
headers (``intake_spec.sample_columns``). A browser-recording FETCH source is never
uploaded/sampled, so its REAL columns (present in the recording's downloaded file) look
phantom → a false ``COLUMN_NOT_IN_SAMPLE`` on the whole fetch branch (the report_frt trial
block: replay OK, but the pre-activate gate rejects every fetched column).

This module resolves a fetch source's REAL columns from its recording's latest green
test-run download header, so the gate can GROUND its validation in the actual fetched
columns (rules.md §0) — NOT by exempting the fetch branch (which
would lose typo detection).

Store-backed (reads ``agent_recordings`` + a MinIO header fallback). FAIL-OPEN: any
resolution failure yields NO fetch columns, so the gate behaves exactly as before (never
crashes, never falsely UNBLOCKS a genuinely-phantom column).
"""
from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger("agentops.api.intake_fetch_columns")

#: Terminal test-run statuses that carry a usable download (mirror the trial fallback).
_GREEN = ("success", "succeeded")


def _as_result_dict(tr: Any) -> dict | None:
    """Parse a ``test_result`` value (dict or JSON string) into a green result dict, or
    ``None`` when it is not a green, download-bearing run."""
    if isinstance(tr, str):
        try:
            tr = json.loads(tr)
        except (ValueError, TypeError):
            return None
    if not isinstance(tr, dict) or tr.get("status") not in _GREEN:
        return None
    return tr


def _header_columns(store, download: dict) -> list[str]:
    """Read ONE download's HEADER columns via the shared bounded loader (``max_rows=1``).
    Returns ``[]`` when the entry is malformed / has no key / the read fails. BEST-EFFORT
    per download — never raises. This is the ONE place the header-extraction (incl. the
    pandas-Index truthiness guard) lives, shared by the A1 test-run capture (writer,
    ``routes_recording_library._capture_download_columns``) and the A2 MinIO fallback
    (reader, :func:`_columns_from_minio`) so the two halves never drift."""
    if not isinstance(download, dict):
        return []
    key = download.get("minio_key")
    if not key:
        return []
    try:
        from services.runtime.specs.artifact_data import load_download_frame

        df = load_download_frame(
            store, minio_key=key, filename=download.get("filename"), max_rows=1
        )
        # NB: ``df.columns`` is a pandas Index — ``Index or []`` raises "ambiguous truth
        # value", so test its presence explicitly (never coerce an Index to bool).
        raw = getattr(df, "columns", None)
        return [str(c) for c in raw] if raw is not None else []
    except Exception:  # noqa: BLE001 - header read is best-effort (per download)
        logger.debug("fetch-column: download header read failed for %s", key, exc_info=True)
        return []


def _columns_from_cache(tr: dict) -> list[str]:
    """Header columns cached on ``downloads[].columns`` (A1). Empty when never captured."""
    out: list[str] = []
    seen: set[str] = set()
    for d in tr.get("downloads") or []:
        if not isinstance(d, dict):
            continue
        for c in d.get("columns") or []:
            cs = str(c)
            if cs and cs not in seen:
                seen.add(cs)
                out.append(cs)
    return out


def _columns_from_minio(store, tr: dict) -> list[str]:
    """Fallback: read the header directly from the recording's downloaded file(s) in MinIO
    (a recording taught BEFORE A1 has no cached columns). Reads EVERY download and unions
    their headers — a fetch source may emit more than one file, so this mirrors
    ``_columns_from_cache`` (and the A1 capture) rather than assuming a single download.
    Bounded (``max_rows=1`` per download), best-effort per download — never raises."""
    out: list[str] = []
    seen: set[str] = set()
    for d in tr.get("downloads") or []:
        for c in _header_columns(store, d):
            if c and c not in seen:
                seen.add(c)
                out.append(c)
    return out


def recording_fetch_columns(store, recording_ids: list[str], tenant_id: str) -> list[str]:
    """UNION of REAL columns across the given browser-recording fetch sources, resolved
    from each recording's latest green test-run download header (cached ``columns`` first,
    MinIO header fallback). De-duped, order-stable (first appearance).

    ``recording_ids`` must be REAL, non-pending ids — a pending/untaught recording has no
    download yet and is skipped by the caller. FAIL-OPEN per recording: an unreadable one
    contributes nothing (the gate then behaves as before for that branch)."""
    if store is None or not recording_ids:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for rid in recording_ids:
        if not rid or not isinstance(rid, str):
            continue
        try:
            with store._conn() as c:  # noqa: SLF001 - same store door the gate already uses
                row = store._fetchone(
                    c,
                    "SELECT test_result FROM agent_recordings WHERE id=%s AND tenant_id=%s",
                    (rid, tenant_id),
                )
        except Exception:  # noqa: BLE001 - fail-open per recording
            logger.debug("fetch-column: test_result read failed for %s", rid, exc_info=True)
            continue
        if not row:
            continue
        tr = _as_result_dict(dict(row).get("test_result"))
        if tr is None:
            continue
        cols = _columns_from_cache(tr) or _columns_from_minio(store, tr)
        for c in cols:
            if c not in seen:
                seen.add(c)
                out.append(c)
    return out


__all__ = ["recording_fetch_columns"]
