"""Materialize a portal recording's GREEN test-run download into the SAME durable slot
shape an UPLOAD uses — so the show-me wizard treats "data fetched from portal" as the
sample for BOTH formula-building (``sample_columns``) AND full-data validation
(``upload_bindings``) with NO forked reader (harness §Context: ground the data once).

Portal-as-sample decision (2026-09-22): a portal source does NOT get a separate uploaded
sample. Its latest green step-2 test-run download IS the sample. This bridge writes:

  * ``intake_spec.sample_columns[<source_key>]`` — columns + 5-row preview (describe/build);
  * ``upload_bindings[<source_key>]``            — the MinIO key of the full file
    (full-validate reads it through ``_read_one_ref``, exactly like an upload).

Pure: no store, no network — returns the ``store.update`` patch the caller persists.
"""
from __future__ import annotations

from typing import Any

from ._intake_routes_helpers import _INTAKE_SPEC_KEY
from ._intake_sampling import merge_sample_columns


def portal_slot_patch(
    sess: dict[str, Any], *, source_key: str,
    files: list[dict[str, Any]], download_refs: list[dict[str, str]],
) -> dict[str, Any]:
    """Build the ``store.update`` kwargs that materialize a portal test-run under
    ``source_key`` as an upload-shaped slot. ``files`` = per-download sampled payloads
    (from ``read_recording_columns``); ``download_refs`` = ``[{key, filename}]`` (from
    ``recording_download_refs``). Empty inputs → no patch (caller skips the persist)."""
    patch: dict[str, Any] = {}

    spec = sess.get(_INTAKE_SPEC_KEY)
    merged = False
    for payload in files:
        if isinstance(payload, dict) and payload.get("filename"):
            spec = merge_sample_columns(spec, source_key, payload)
            merged = True
    if merged:
        patch[_INTAKE_SPEC_KEY] = spec

    refs = [r for r in download_refs if isinstance(r, dict) and r.get("key")]
    if refs:
        bindings = dict(sess.get("upload_bindings") or {})
        for i, ref in enumerate(refs):
            binding = {
                "filename": ref.get("filename"), "key": ref["key"], "path": None,
                "backend": "minio", "content_kind": "table",
            }
            # First download owns the slot key; extra downloads bind by filename so the
            # full-read resolver (``_slot_full_refs`` fname_index) picks every file up.
            bindings[source_key if i == 0 else str(ref.get("filename") or ref["key"])] = binding
        patch["upload_bindings"] = bindings

    return patch


__all__ = ["portal_slot_patch"]
