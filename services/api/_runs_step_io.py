"""run_steps IO summarizers — split out of _runs_helpers.py (TD-0058, P2).

VERBATIM extraction of the run_steps ``outputs_json`` / ``inputs_json`` /
``log_json`` payload summarizers. Re-exported from ``_runs_helpers`` so every
existing ``from services.api._runs_helpers import _summarize_step_inputs`` (etc.)
keeps working unchanged.
"""
from __future__ import annotations


def _summarize_step_outputs(outputs):
    """Derive a (summary_line, output_ref) pair from a run_steps ``outputs_json``
    payload so an ``ai_generated`` node — whose ``worker_invocations`` overlay is
    empty (its node id isn't a registered worker, so the FK rejects the row) —
    still surfaces its REAL output on the run-page WorkerDetailPanel instead of the
    misleading "Chưa có kết quả" (no result).

    ``outputs_json`` is the authoritative per-step output: a dict of named outputs
    (record lists, scalars, a report artifact, plus an optional ``_warnings``).
    This builds:
      * ``summary`` — one short human line (output keys + row counts), e.g.
        "reconciled: 128 dòng · report" — shown in the Overview tab;
      * ``output_ref`` — an ``WorkerRef``-shaped ``{"type": "payload", "ref": …}``
        whose ``ref`` is a COMPACT json string (capped) so the Output tab renders
        the real result without dumping megabytes.

    Returns ``(None, None)`` when there is nothing meaningful to show.
    """
    import json as _json

    # ``outputs_json`` comes back parsed on Postgres (JSONB → dict) but as a raw
    # JSON string on the SQLite test store (TEXT column) since this read uses the
    # raw cursor, not Store._row. Normalize a string to a dict so the fallback
    # behaves identically on both backends.
    if isinstance(outputs, str):
        try:
            outputs = _json.loads(outputs)
        except (ValueError, TypeError):
            return None, None
    if not isinstance(outputs, dict) or not outputs:
        return None, None

    # Per-key one-liners: "<key>: N dòng" for record-lists, "<key>" otherwise.
    # Skip the private ``_warnings`` channel from the headline summary.
    parts: list[str] = []
    for key, val in outputs.items():
        if key == "_warnings":
            continue
        if isinstance(val, list):
            parts.append(f"{key}: {len(val)} dòng")
        elif isinstance(val, dict):
            parts.append(key)
        elif val is None:
            continue
        else:
            # Short scalar inline; long/str fallbacks just name the key.
            sval = str(val)
            parts.append(f"{key}: {sval}" if len(sval) <= 40 else key)
    summary = " · ".join(parts) if parts else None

    # Compact, capped json payload for the Output tab. Truncate record lists to a
    # preview so we never serialize a megabyte frame into the response.
    _PREVIEW_ROWS = 20
    _MAX_REF_CHARS = 8000

    def _compact(v):
        if isinstance(v, list):
            head = [_compact(item) for item in v[:_PREVIEW_ROWS]]
            if len(v) > _PREVIEW_ROWS:
                head.append({"_truncated": len(v) - _PREVIEW_ROWS})
            return head
        if isinstance(v, dict):
            return {k: _compact(val) for k, val in v.items()}
        return v

    try:
        compact = {k: _compact(val) for k, val in outputs.items()}
        ref_str = _json.dumps(compact, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        ref_str = summary or ""
    if len(ref_str) > _MAX_REF_CHARS:
        ref_str = ref_str[:_MAX_REF_CHARS] + "…"

    output_ref = {"type": "payload", "ref": ref_str} if ref_str else None
    return summary, output_ref


# Internal wiring keys that are NOT user-facing inputs — never surface them in the
# Input tab (they're plumbing: the step config, the rehydration sidecars, the
# server-authoritative chain, the trace channel).
_PRIVATE_INPUT_KEYS = frozenset({
    "_step_config", "_inputs", "_trace", "_warnings", "_run_id", "_task_id",
    "_capability", "_session_worker_map", "_run_chain", "chain",
})


def _summarize_step_inputs(inputs):
    """Derive an ``input_ref`` ({"type":"payload","ref": compact-capped-json}) from a
    run_steps ``inputs_json`` payload — the RESOLVED inputs the step received (the
    ``${ref}`` values pulled from the blackboard = upstream workers' outputs).

    Symmetric to ``_summarize_step_outputs`` (same preview/cap so it never dumps a
    megabyte frame) but returns ONLY the ref, and drops internal wiring keys.
    Returns ``None`` when there's nothing user-facing to show."""
    import json as _json

    if isinstance(inputs, str):
        try:
            inputs = _json.loads(inputs)
        except (ValueError, TypeError):
            return None
    if not isinstance(inputs, dict):
        return None
    shown = {
        k: v for k, v in inputs.items()
        if k not in _PRIVATE_INPUT_KEYS and not str(k).startswith("_")
    }
    if not shown:
        return None

    _PREVIEW_ROWS = 20
    _MAX_REF_CHARS = 8000

    def _compact(v):
        if isinstance(v, list):
            head = [_compact(item) for item in v[:_PREVIEW_ROWS]]
            if len(v) > _PREVIEW_ROWS:
                head.append({"_truncated": len(v) - _PREVIEW_ROWS})
            return head
        if isinstance(v, dict):
            return {k: _compact(val) for k, val in v.items()}
        return v

    try:
        ref_str = _json.dumps(
            {k: _compact(val) for k, val in shown.items()}, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return None
    if len(ref_str) > _MAX_REF_CHARS:
        ref_str = ref_str[:_MAX_REF_CHARS] + "…"
    return {"type": "payload", "ref": ref_str} if ref_str else None


def _step_log_entries(log):
    """Parse a run_steps ``log_json`` payload into the per-op trace list for the
    WorkerDetailPanel Log tab. Returns ``None`` for a legacy/absent row."""
    import json as _json

    if isinstance(log, str):
        try:
            log = _json.loads(log)
        except (ValueError, TypeError):
            return None
    return log if isinstance(log, list) and log else None
