"""Verify-on-expected for the SETUP-from-data engine (spec portal-v2-setup-from-data, T-E2).

Split out of ``intake_from_example.py`` to hold both modules under the 500-LOC code
guardrail (CLAUDE.md §4.1 / working-model §4.1). This is the **Validation** component of
the harness (rules.md §0): the inferred IntakeSchema's op-chain is RUN on the real
input samples and its terminal frame is diffed against the EXPECTED sample — an OBJECTIVE,
deterministic verdict, NOT "the LLM says it is right" (R-4). Reliability comes from this
verify, not from perfecting the LLM (north-star).

REUSE, DO NOT REINVENT (spec §d): the actual terminal frame is produced by the SAME chained
per-op dry-run the intake wizard already runs (``services.api._intake_dry_run`` /
``_intake_dry_run_exec.run_chained_preview``) and the diff is the SAME keyed-tolerant golden
engine (``services.api._intake_golden.compute_golden_diff``). No golden is written here — a
NEW golden would be a second oracle that could drift from the one the dry-run/publish gate
uses (boundary-shape / DRY). The api-layer helpers are imported LAZILY at call time, matching
the established runtime→api convention (e.g. ``services.runtime.specs.artifact_data`` importing
``services.api._intake_archive``); a config-import failure never crashes the caller.

BOUNDED + fail-loud: with no input/expected sample rows the op-chain cannot be exercised, so
every output column is honestly reported ``unknown`` (never a false "match") — mirroring the
golden engine's ``key_error`` honesty (R-4 / OQ-3).
"""
from __future__ import annotations

import logging
from typing import Any

from ._intake_build_parts import slugify

logger = logging.getLogger("agentops.runtime.intake_from_example")


def frames_from_input_samples(
    input_columns_samples: list[dict[str, Any]],
    portal_sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build ``{source_slug: DataFrame}`` from the input (+ portal) column/sample payloads.

    The frame is keyed by ``slugify(source name)`` so ``build_sample_fixtures``'s forgiving
    stem↔run-input matcher binds it to the ingest agent's ``<slug>_upload`` input (the
    ingest agent id == the source slug — see ``_intake_build_parts.build_ingest_agent``).
    A source with no ``sample_rows`` contributes no frame (it cannot be exercised); the
    verify then reports its downstream columns ``unknown`` rather than fabricating a pass.
    Pure (no I/O); pandas is imported lazily so the module stays import-light.
    """
    import pandas as pd

    frames: dict[str, Any] = {}
    for src in [*(input_columns_samples or []), *(portal_sources or [])]:
        if not isinstance(src, dict):
            continue
        rows = src.get("sample_rows")
        if not isinstance(rows, list) or not rows:
            continue
        cols = [str(c) for c in (src.get("columns") or [])] or None
        name = str(src.get("name") or "")
        if not name:
            continue
        slug = slugify(name, fallback=f"src_{len(frames)}")
        # dtype=str is NOT forced — the golden engine normalizes numeric vs text per cell;
        # keeping native dtypes lets a numeric tolerance compare work as in the real dry-run.
        frames[slug] = pd.DataFrame([r for r in rows if isinstance(r, dict)], columns=cols)
    return frames


def expected_frame_from_samples(expected_columns_samples: dict[str, Any] | None) -> Any:
    """Build the EXPECTED-output DataFrame from its column/sample payload (or ``None``).

    ``None`` when no expected sample rows are supplied — the verify then cannot run and
    reports every column ``unknown`` (fail-loud, never a silent pass). Pure; lazy pandas.
    """
    import pandas as pd

    if not isinstance(expected_columns_samples, dict):
        return None
    rows = expected_columns_samples.get("sample_rows")
    if not isinstance(rows, list) or not rows:
        return None
    cols = [str(c) for c in (expected_columns_samples.get("columns") or [])] or None
    return pd.DataFrame([r for r in rows if isinstance(r, dict)], columns=cols)


def _first_row(frame: Any) -> dict[str, Any]:
    """The first row of a frame as a JSON-safe ``{col: value}`` dict (empty when no rows).

    Used to surface ONE representative ``sample_expected`` / ``sample_actual`` per column in
    the understanding table (Contract-1 §b). Delegates cell coercion to the golden engine's
    ``_jsonable`` so NaN/NaT/numpy scalars never break the JSON payload (the recurring gotcha).
    """
    if frame is None or getattr(frame, "empty", True):
        return {}
    from services.api._intake_golden import _jsonable

    records = frame.to_dict(orient="records")
    if not records:
        return {}
    return {str(k): _jsonable(v) for k, v in records[0].items()}


def verify_on_expected(
    definition: dict[str, Any],
    input_frames: dict[str, Any],
    expected_frame: Any,
    intake: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the inferred op-chain on the input samples + golden-diff vs expected (T-E2).

    Returns a deterministic verdict the caller projects per-column::

        {
          "ran": bool,                     # the chained op-chain actually produced a frame
          "match_pct": float | None,       # golden match% (None on a key_error / no run)
          "checked_columns": int,          # shared columns that WERE compared
          "mismatch_columns": int,         # shared columns with ≥1 value_differs
          "mismatch_cols": set[str],       # the expected column names that mismatched
          "actual_columns": [str],         # the terminal frame's columns (for match/unknown)
          "actual_sample": {col: value},   # first actual row (sample_actual per column)
          "expected_sample": {col: value}, # first expected row (sample_expected per column)
          "key_error": str | absent,       # golden's honest key-mismatch message
          "issues": [str],                 # human-facing verify blockers (R-4/OQ-3)
        }

    Never raises for a build/diff failure — a broken chain / unreadable expected surfaces as
    ``ran=False`` + an issue (fail-loud, not a 500). The api-layer dry-run/golden are imported
    lazily (runtime→api convention); an import error degrades to an unknown verdict.
    """
    expected_sample = _first_row(expected_frame)
    base: dict[str, Any] = {
        "ran": False,
        "match_pct": None,
        "checked_columns": 0,
        "mismatch_columns": 0,
        "mismatch_cols": set(),
        "actual_columns": [],
        "actual_sample": {},
        "expected_sample": expected_sample,
        "clusters": [],
        "blockers": [],
        "issues": [],
    }

    if expected_frame is None or getattr(expected_frame, "empty", True):
        base["issues"].append(
            "Chưa có mẫu kết quả mong muốn để kiểm chứng — chưa thể xác nhận cách tính từng cột."
        )
        return base
    if not input_frames:
        base["issues"].append(
            "Chưa có mẫu dữ liệu đầu vào để chạy thử — chưa thể kiểm chứng trên kết quả mong muốn."
        )
        return base

    try:
        from services.api._intake_dry_run import build_sample_fixtures
        from services.api._intake_dry_run_exec import run_chained_preview
        from services.api._intake_golden import compute_golden_diff
    except Exception as exc:  # noqa: BLE001 - api-layer unavailable → honest unknown, never crash
        logger.warning("verify_on_expected: dry-run/golden import failed: %s", exc)
        base["issues"].append("Không nạp được bộ kiểm chứng (dry-run/golden).")
        return base

    try:
        fixtures, _matched = build_sample_fixtures(definition, input_frames)
        preview = run_chained_preview(definition, fixtures, input_frames, resolution_hints=True)
    except Exception as exc:  # noqa: BLE001 - a chain that cannot run is an honest verify miss
        logger.warning("verify_on_expected: chained preview failed: %s", exc)
        base["issues"].append(f"Không chạy thử được cách tính trên mẫu: {exc}")
        return base

    final_frame = preview.get("final_frame")
    from ._intake_verify_blockers import project_blockers, raw_blockers

    base["blockers"] = project_blockers(
        raw_blockers(preview.get("per_op"), intake or {}), input_frames,
    )
    if final_frame is None or getattr(final_frame, "empty", True):
        base["issues"].append("Cách tính đề xuất chưa tạo ra bảng kết quả trên mẫu.")
        return base

    base["ran"] = True
    base["actual_columns"] = [str(c) for c in final_frame.columns]
    base["actual_sample"] = _first_row(final_frame)

    golden = compute_golden_diff(final_frame, expected_frame, definition=definition)
    try:
        # Lazy runtime→api import follows the existing dry-run/golden convention above.
        # Classification consumes this exact golden result: no second preview/diff run.
        from services.api.discrepancy_clusters import classify_discrepancies

        classified = classify_discrepancies(golden)
        clusters = classified.get("clusters") if isinstance(classified, dict) else None
        if not isinstance(clusters, list):
            raise TypeError("classifier clusters must be a list")
        base["clusters"] = clusters
    except Exception as exc:  # noqa: BLE001 - optional explanation must not hide verify truth
        logger.warning("verify_on_expected: discrepancy classification failed: %s", exc)
        base["issues"].append("Không phân nhóm được các sai lệch của lần kiểm chứng này.")
    if golden.get("key_error"):
        base["key_error"] = golden["key_error"]
        base["issues"].append(str(golden["key_error"]))
        return base

    base["match_pct"] = golden.get("match_pct")
    mismatch_cols = {
        str(vd.get("col")) for vd in (golden.get("value_differs") or [])
        if isinstance(vd, dict) and vd.get("col")
    }
    base["mismatch_cols"] = mismatch_cols
    base["mismatch_columns"] = len(mismatch_cols)
    # Shared comparable columns = expected columns also produced on the actual frame (the
    # golden engine diffs exactly these). checked = shared count (the honest verify denominator).
    actual_norm = {str(c).strip().lower() for c in base["actual_columns"]}
    checked = sum(
        1 for c in (expected_frame.columns)
        if str(c).strip().lower() in actual_norm
    )
    base["checked_columns"] = checked
    return base


__all__ = [
    "frames_from_input_samples",
    "expected_frame_from_samples",
    "verify_on_expected",
]
