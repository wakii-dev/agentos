"""Slot → engine-input adapter for the SETUP-from-data derive route (D↔E boundary = cách B).

Spec: ``docs/specs/portal_v2/portal-v2-setup-from-data.html`` §(c) Contract-2 + the D↔E
decision (2026-09-16, B=KhoiPD): the ``POST /v2/setup/teams/{id}/derive`` BFF NAMES the
already-uploaded slots; THIS adapter — living at the api layer, which OWNS the persisted
``intake_spec.sample_columns`` blob shape — resolves each named slot into the pure
``{name, kind, columns, sample_rows}`` payload the engine consumes. That keeps the ENGINE
(``services.runtime.ai.intake_from_example``) free of any api-persistence shape: it receives
plain data, never a session dict (cleaner generic boundary — infrastructure/architecture).

Persisted shape it reads (written by the ``/sample-columns`` route via
``_intake_sampling.merge_sample_columns``)::

    sess["intake_spec"]["sample_columns"][<slot>] = {
        "__slot__": <slot>,
        "files": [ {"filename", "columns":[...], "row_sample":[{col:val},...], ...}, ... ],
        "columns": [<union flat>], ...
    }

Pure read of the passed-in session dict — NO store, NO LLM, NO network. Mirrors the slot
row-sample reading already done by ``_teams_trial_fixtures._slot_frames_and_index`` (DRY:
same ``files[].row_sample`` convention), but shaped for the engine's example inputs.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ._intake_routes_helpers import _INTAKE_SPEC_KEY
from ._intake_sampling import SAMPLE_COLUMNS_KEY


def _slot_map(sess: dict[str, Any]) -> dict[str, Any]:
    """The persisted ``sample_columns`` map (under ``intake_spec``, else a legacy top-level
    fallback). ``{}`` when nothing has been sampled yet (the caller then yields empty inputs
    and the engine reports honest ``unknown`` — never a false pass)."""
    spec = sess.get(_INTAKE_SPEC_KEY) if isinstance(sess, dict) else None
    sample_map = spec.get(SAMPLE_COLUMNS_KEY) if isinstance(spec, dict) else None
    if not isinstance(sample_map, dict) or not sample_map:
        sample_map = sess.get(SAMPLE_COLUMNS_KEY) if isinstance(sess, dict) else None
    return sample_map if isinstance(sample_map, dict) else {}


def _slot_display_name(slot_key: str, files: list[dict[str, Any]]) -> str:
    """A human source name for the engine: strip the FE ``intake:<source>`` prefix, else the
    first file's stem, else the raw slot key. Entity names are preserved (not translated) so
    the grounded extractor keeps them verbatim."""
    key = str(slot_key)
    if key.startswith("intake:"):
        return key[len("intake:"):].strip() or key
    for f in files:
        filename = f.get("filename")
        if filename:
            return Path(str(filename)).stem or key
    return key


def _resolve_slot(slot_map: dict[str, Any], slot_key: str) -> dict[str, Any] | None:
    """One named slot → ``{name, kind, columns, sample_rows}`` (columns = slot union;
    sample_rows = union of every file's ``row_sample``). ``None`` when the slot is absent /
    malformed (caller skips it → the engine grounds on / verifies only what really exists)."""
    info = slot_map.get(slot_key)
    if not isinstance(info, dict):
        return None
    files = info.get("files")
    if not isinstance(files, list):
        files = [info]  # legacy slot IS the single file entry
    files = [f for f in files if isinstance(f, dict)]

    columns = [str(c) for c in (info.get("columns") or [])]
    if not columns:  # rebuild the union from files when the flat list is absent
        seen: set[str] = set()
        for f in files:
            for c in f.get("columns") or []:
                cs = str(c)
                if cs and cs not in seen:
                    seen.add(cs)
                    columns.append(cs)

    sample_rows: list[dict[str, Any]] = []
    for f in files:
        rows = f.get("row_sample")
        if isinstance(rows, list):
            sample_rows.extend(r for r in rows if isinstance(r, dict))

    return {
        "name": _slot_display_name(slot_key, files),
        "kind": "file",
        "columns": columns,
        "sample_rows": sample_rows,
    }


def build_engine_inputs_from_slots(
    sess: dict[str, Any], input_slots: list[str], expected_slot: str
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Resolve the named INPUT slots + the EXPECTED slot into the engine's example inputs.

    Returns ``(input_columns_samples, expected_columns_samples)`` ready for
    ``infer_intake_from_example(input_columns_samples, expected_columns_samples, [], ...)``.
    An unresolved slot is skipped (never fabricated); an absent expected slot yields an empty
    ``{columns, sample_rows}`` so the engine reports ``verify.ran=False`` honestly."""
    slot_map = _slot_map(sess)
    # Portal v2 can be resumed without the ephemeral ``File`` objects that were
    # carried in React Router state on the first navigation.  In that case the
    # client intentionally sends no slot names and this adapter restores them
    # from the durable sample map.  Keep an explicitly supplied (but invalid)
    # name fail-loud: only an omitted selection receives the resume fallback.
    resolved_expected_slot = expected_slot or ("expected" if "expected" in slot_map else "")
    resolved_input_slots = input_slots or [
        key for key in slot_map if key != resolved_expected_slot and key != "expected"
    ]
    input_columns_samples = [
        r for sk in resolved_input_slots if (r := _resolve_slot(slot_map, sk)) is not None
    ]
    expected = _resolve_slot(slot_map, resolved_expected_slot) or {}
    expected_columns_samples = {
        "name": expected.get("name") or "Kết quả",
        "columns": expected.get("columns", []),
        "sample_rows": expected.get("sample_rows", []),
    }
    return input_columns_samples, expected_columns_samples


__all__ = ["build_engine_inputs_from_slots"]
