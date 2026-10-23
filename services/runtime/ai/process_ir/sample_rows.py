"""The rows a lesson tests and examines (spec teach-compose-v2 R-18, R-23; AD-ORCH-4).

Harness mapping (rules §0): **Context** — ground every skill test and the final exam in the
teacher's REAL uploaded sample, not in the 5-row picker preview. k9 G1: the lesson ran on the
``row_sample`` preview (``_intake_sampling.SAMPLE_ROW_LIMIT`` = 5) while the uploaded file had
6–7 rows, reported ``truncated:false``, and no correction could ever add the missing rows
(silent-wrong at the sample boundary).

One read path: the slot's durable ``upload_bindings`` (``_v2_full_validate._slot_full_refs``,
the same slot → binding resolution the v2 full validate uses) read through the ONE upload
reader (``specs.upload_data._read_one_ref`` — MinIO key under the session's tenant, else a
local path under ``UPLOAD_DIR``), cells made JSON-safe exactly as the preview's
(``_intake_sampling._clean_row``), so the first rows are the preview's rows.

Bounded: sample files are small by design (D-11); at most :data:`SAMPLE_MAX_ROWS` rows are
kept. A longer file runs on its first :data:`SAMPLE_MAX_ROWS` rows and says so
(``truncated`` + ``total_rows``) — never ``truncated:false`` on a cut sample. When the full
file cannot be read (no binding, unreadable, other header) the preview is used and is called
truncated whenever it is as long as the preview cap (the file may hold more rows; the total
is unknown) — degrade-to-resolvable, logged, never silently "whole".

No model. I/O only through the canonical reader, memoised per (tenant, refs): an uploaded
object is immutable under its key, so a lesson's many doors read it once.
"""
from __future__ import annotations

import functools
import logging
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

logger = logging.getLogger("agentos.runtime.ai.process_ir.sample_rows")

#: Most rows of one uploaded sample a lesson tests / examines (AD-ORCH-4). Samples are a few
#: dozen rows by design (D-11); beyond this the test runs on the first rows, ``truncated``.
SAMPLE_MAX_ROWS = 500
#: The picker preview cap — mirrors ``services.api._intake_sampling.SAMPLE_ROW_LIMIT``
#: (restated: runtime must not import api at module level; a test pins the two equal).
PREVIEW_ROW_LIMIT = 5
_CACHE_SIZE = 64


@dataclass(frozen=True)
class SlotRows:
    """The rows of one uploaded sample: ``total`` = rows in the file (``None`` = unknown)."""

    rows: tuple[tuple[Any, ...], ...]
    total: int | None
    truncated: bool
    full: bool  # read from the uploaded file (else the preview)


def preview_rows(rows: Sequence[Sequence[Any]]) -> SlotRows:
    """The preview as the lesson's rows: whole only when shorter than the preview cap."""
    cut = len(rows) >= PREVIEW_ROW_LIMIT
    return SlotRows(tuple(tuple(r) for r in rows), None if cut else len(rows), cut, False)


def _refs(session: Mapping[str, Any], slot_id: str) -> tuple[str, ...]:
    from services.api._v2_full_validate import _slot_full_refs  # lazy runtime → api

    return tuple(ref for ref, _name in _slot_full_refs(dict(session), slot_id))


@functools.lru_cache(maxsize=_CACHE_SIZE)
def _read(tenant_id: str, slot_id: str, refs: tuple[str, ...], columns: tuple[str, ...]
          ) -> SlotRows | None:
    import pandas as pd

    from services.api._intake_sampling import _clean_row  # the preview's own cell cleaning
    from services.runtime.specs.upload_data import _read_one_ref

    frames = [_read_one_ref(ref, store=None, input_name=slot_id, tenant_id=tenant_id)
              for ref in refs]
    if not frames or not all(isinstance(f, pd.DataFrame) for f in frames):
        return None
    frame = frames[0] if len(frames) == 1 else pd.concat(frames, ignore_index=True)
    have = {str(c) for c in frame.columns}
    if not set(columns) <= have:  # another header than the one the slot recorded
        return None
    frame.columns = [str(c) for c in frame.columns]
    head = frame[list(columns)].head(SAMPLE_MAX_ROWS)
    rows = tuple(tuple(_clean_row(rec).get(c) for c in columns)
                 for rec in head.to_dict(orient="records"))
    return SlotRows(rows, len(frame), len(frame) > SAMPLE_MAX_ROWS, True)


def slot_rows(session: Mapping[str, Any], slot_id: str, columns: Sequence[str],
              preview: Sequence[Sequence[Any]]) -> SlotRows:
    """The rows of slot ``slot_id`` (header ``columns``) a lesson runs on."""
    try:
        refs = _refs(session, slot_id)
        tenant = str(session.get("tenant_id") or "")
        got = _read(tenant, slot_id, refs, tuple(map(str, columns))) if refs else None
    except Exception:  # noqa: BLE001 — any read failure degrades to the preview, stated
        logger.warning("lesson sample %s: full file unreadable — preview used", slot_id,
                       exc_info=True)
        got = None
    return got if got is not None else preview_rows(preview)


__all__ = ["PREVIEW_ROW_LIMIT", "SAMPLE_MAX_ROWS", "SlotRows", "preview_rows", "slot_rows"]
