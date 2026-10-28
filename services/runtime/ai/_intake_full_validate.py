"""Full-data DETERMINISTIC validation for the SETUP-from-data engine (spec §k, T-E11).

Spec: ``docs/specs/portal_v2/portal-v2-setup-from-data.html`` §(k) — "Full Validation".

WHY THIS EXISTS (§k problem): §g–§j verify the built workflow on a **5-row sample** only —
enough for the LLM to understand the derivation and catch blockers, NOT enough to trust the
workflow (a special row at row 7 / 1000 / the last line slips past a sample). This module is
the **Validation** component of the harness (rules.md §0): after the workflow is
built, the engine RUNS it DETERMINISTICALLY on the FULL input frames and golden-diffs against
the FULL expected frame — an OBJECTIVE verdict, NO LLM anywhere on this path (§k principle 2).

REUSE, DO NOT REINVENT (§k.2 · boundary-shape / DRY):
  * The terminal OUTPUT frame is produced by the SAME chained per-op engine the sample
    dry-run / ``verify_on_expected`` already use (``_intake_dry_run_exec.run_chained_preview``
    over ``build_sample_fixtures``) — here on the FULL frames, not a 5-row slice.
  * The diff is the SAME keyed-tolerant golden engine (``_intake_golden.compute_golden_diff``);
    its ``missing`` / ``extra`` / ``value_differs`` buckets become the summary counts. No second
    oracle is written (a new one could drift from the dry-run/publish gate).
  * The align key comes from the golden engine (definition/output keys). If it cannot derive a
    STABLE key (a key column absent from either frame) the golden reports ``key_error`` → we
    return ``key_columns=null`` + an issue, and NEVER order-align silently (fail-loud, §k.2).
  * PII in ``output_preview`` / ``mismatch_preview`` is masked through the SAME redactor +
    intake policy the extraction path uses, before the rows leave the engine (§k.2 PII).

BOUNDED + FAIL-LOUD (rules.md §0 · never a false pass): a broken chain, an empty terminal
frame, an import failure, or a redaction failure each surface as ``issues`` + zero/omitted
counts — never a fabricated "match". This function NEVER raises to the caller (it returns
``issues`` instead), so the BFF async job can persist the result verbatim.

BOUNDARY (pinned — the BFF passes in-process pandas frames, mirroring ``verify_on_expected``,
NOT a session dict): the returned dict is the §k.1 ``FullValidateResult`` MINUS
``status`` / ``progress`` / ``output_artifact`` (the BFF owns those)::

    {
      "summary": {input_rows, expected_rows, output_rows, matched_rows,
                  mismatched_rows, missing_rows, extra_rows,
                  match_pct},           # 0..1 FRACTION over expected rows
      "key_columns": [str] | None,      # null ⇒ caller must ask for a key (fail-loud)
      "output_preview": [{col: val}],   # ≤10 REAL output rows, JSON-safe + PII-redacted
      "mismatch_preview": [{bucket, key, col?, expected?, actual?}],  # ≤50, redacted
      "issues": [str],
    }
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.intake_full_validate")

# Literal constants, not env reads (config guardrail): the engine runs on in-memory frames.
_OUTPUT_PREVIEW_ROWS = 10          # §k.1: show ≤10 REAL output rows on a pass
_MISMATCH_PREVIEW_CAP = 50         # §k.1: mismatch_preview is paginated (~50 surfaced here)
# Fail-loud message when the golden engine cannot derive a stable align key (§k.2).
_NO_KEY_ISSUE = "cần chọn khóa để đối chiếu"


def full_validate(
    definition: dict[str, Any],
    input_frames: dict[str, "Any"],
    expected_frame: "Any",
    *,
    output_config: dict[str, Any] | None = None,
    key_columns: list[str] | None = None,
) -> dict[str, Any]:
    """Run the built workflow on the FULL input frames + golden-diff vs the FULL expected
    frame, returning the §k.1 ``FullValidateResult`` data (minus the BFF-owned job fields).

    ``output_config`` is accepted for boundary parity (the BFF forwards the §j delivery
    config) but does NOT affect the diff verdict — the artifact is the BFF's concern, so it
    is intentionally unused here. ``key_columns`` overrides the golden engine's inferred
    align key when the caller already knows it (else the engine infers from the definition).

    NEVER raises: every failure path appends to ``issues`` and returns zero/partial counts —
    a broken chain or empty output is reported, never reported as a false pass.
    """
    _ = output_config  # delivery-only (BFF owns the artifact); does not change the verdict.
    result = _base_result()
    issues: list[str] = result["issues"]
    summary: dict[str, Any] = result["summary"]

    summary["input_rows"] = sum(_row_count(f) for f in (input_frames or {}).values())
    expected_rows = 0 if _is_empty(expected_frame) else _row_count(expected_frame)
    summary["expected_rows"] = expected_rows

    # Fail-loud pre-conditions — cannot diff without both an expected frame and inputs.
    if _is_empty(expected_frame):
        issues.append("Chưa có bảng kết quả mong muốn để đối chiếu toàn bộ.")
        return result
    if not input_frames:
        issues.append("Chưa có dữ liệu đầu vào để chạy kiểm chứng toàn bộ.")
        return result

    engine = _load_engine()
    if engine is None:
        issues.append("Không nạp được bộ kiểm chứng toàn bộ (dry-run/golden).")
        return result
    build_sample_fixtures, run_chained_preview, compute_golden_diff = engine

    # TD-0207: a derive doing arithmetic on a column the REAL input holds as text would die
    # mid-chain — refuse it before running, naming the column + the convert step.
    from services.api._intake_derive_operand_types import (
        text_arithmetic_derives, text_arithmetic_issues,
    )

    text_math = text_arithmetic_derives(definition, input_frames)
    if text_math:
        issues.extend(text_arithmetic_issues(text_math))
        return result

    # Run the SAME chained per-op engine as the sample dry-run, but on the FULL frames.
    try:
        fixtures, _matched = build_sample_fixtures(definition, input_frames)
        preview = run_chained_preview(definition, fixtures, input_frames, resolution_hints=True)
    except Exception as exc:  # noqa: BLE001 - a chain that cannot run is an honest miss, not a 500
        logger.warning("full_validate: chained full run failed: %s", exc)
        issues.append(f"Không chạy được cách tính trên toàn bộ dữ liệu: {exc}")
        return result

    final_frame = preview.get("final_frame")
    if _is_empty(final_frame):
        # An empty terminal frame is NEVER a pass — report it (fail-loud), keep counts zero.
        issues.append("Cách tính chưa tạo ra bảng kết quả trên toàn bộ dữ liệu.")
        return result

    summary["output_rows"] = _row_count(final_frame)
    result["output_preview"], preview_issue = _build_output_preview(final_frame)
    if preview_issue:
        issues.append(preview_issue)

    golden = compute_golden_diff(
        final_frame, expected_frame, definition=definition, keys=key_columns,
    )
    if golden.get("key_error"):
        # No stable align key → fail-loud: null key + issue, NEVER order-align silently.
        issues.append(_NO_KEY_ISSUE)
        issues.append(str(golden["key_error"]))
        return result  # key_columns stays None

    result["key_columns"] = [str(k) for k in (golden.get("keys") or [])] or None
    _fill_counts(summary, golden, expected_rows, issues)
    result["mismatch_preview"], mismatch_issue = _build_mismatch_preview(golden)
    if mismatch_issue:
        issues.append(mismatch_issue)
    if golden.get("key_warning"):
        # A non-unique key is a WEAK oracle — surface it so the user picks a better key.
        issues.append(str(golden["key_warning"]))
    return result


# ── engine loading (lazy runtime→api import; a failure degrades honestly) ─────────────


def _load_engine() -> tuple[Any, Any, Any] | None:
    """Lazily import the reused dry-run + golden helpers (runtime→api convention). Returns
    ``(build_sample_fixtures, run_chained_preview, compute_golden_diff)`` or ``None`` on an
    import error (the caller then reports an honest 'engine unavailable' issue, never crashes)."""
    try:
        from services.api._intake_dry_run import build_sample_fixtures
        from services.api._intake_dry_run_exec import run_chained_preview
        from services.api._intake_golden import compute_golden_diff
    except Exception as exc:  # noqa: BLE001 - api-layer unavailable → honest unknown, never crash
        logger.warning("full_validate: dry-run/golden import failed: %s", exc)
        return None
    return build_sample_fixtures, run_chained_preview, compute_golden_diff


# ── summary counts (derived from the golden buckets — no second oracle) ───────────────


def _fill_counts(
    summary: dict[str, Any], golden: dict[str, Any], expected_rows: int, issues: list[str]
) -> None:
    """Project the golden buckets into the §k.1 summary counts.

    ``matched`` is the golden's accurate fully-equal row count. ``missing`` / ``extra`` are
    per-row buckets; ``value_differs`` holds one entry per differing CELL, so mismatched ROWS
    are its DISTINCT keys. ``match_pct`` is the §k FRACTION ``matched / expected_rows`` (0..1
    over the expected corpus — NOT the golden's own 0..100 percent over expected+extra)."""
    matched = int(golden.get("matched") or 0)
    missing_rows, extra_rows, mismatched_rows, truncated = _bucket_counts(golden)
    summary["matched_rows"] = matched
    summary["mismatched_rows"] = mismatched_rows
    summary["missing_rows"] = missing_rows
    summary["extra_rows"] = extra_rows
    summary["match_pct"] = round(matched / expected_rows, 4) if expected_rows > 0 else 0.0
    if expected_rows <= 0:  # defensive — the empty-expected path returns earlier
        issues.append("Bảng kết quả mong muốn rỗng — không thể tính tỉ lệ khớp.")
    if truncated:
        # The golden capped its buckets (a pathological all-mismatch) — counts are a floor.
        issues.append(
            "Quá nhiều dòng lệch — số liệu thống kê là mức tối thiểu (danh sách đã cắt bớt)."
        )


def _bucket_counts(golden: dict[str, Any]) -> tuple[int, int, int, bool]:
    """``(missing_rows, extra_rows, mismatched_rows, truncated)`` from the golden buckets."""
    truncated = bool(golden.get("truncated"))
    missing_rows = len(golden.get("missing") or [])
    extra_rows = len(golden.get("extra") or [])
    distinct_keys: set[Any] = set()
    for vd in golden.get("value_differs") or []:
        if isinstance(vd, dict):
            distinct_keys.add(_key_repr(vd.get("key")))
    return missing_rows, extra_rows, len(distinct_keys), truncated


def _key_repr(key: Any) -> Any:
    """A stable, hashable identity for a discrepancy row's key dict (for distinct-row count)."""
    if isinstance(key, dict):
        return tuple(sorted((str(k), str(v)) for k, v in key.items()))
    return (str(key),)


# ── previews (JSON-safe + PII-redacted before leaving the engine, §k.2) ───────────────


def _build_output_preview(frame: "Any") -> tuple[list[dict[str, Any]], str | None]:
    """The first ≤10 REAL output rows, coerced JSON-safe then PII-redacted. On a redaction
    failure return an EMPTY preview + an issue rather than leak un-redacted rows (fail-safe)."""
    from services.api._intake_golden import _jsonable

    head = frame.head(_OUTPUT_PREVIEW_ROWS)
    rows = [
        {str(k): _jsonable(v) for k, v in record.items()}
        for record in head.to_dict(orient="records")
    ]
    try:
        return _redact_rows(rows), None
    except Exception as exc:  # noqa: BLE001 - never leak raw PII on a redaction failure
        logger.warning("full_validate: output preview redaction failed: %s", exc)
        return [], "Không che được dữ liệu nhạy cảm trong preview — đã ẩn preview để an toàn."


def _build_mismatch_preview(golden: dict[str, Any]) -> tuple[list[dict[str, Any]], str | None]:
    """Merge the golden buckets into ≤50 ``{bucket, key, col?, expected?, actual?}`` rows,
    then PII-redact. Bucket cell values are already JSON-safe (the golden coerces via
    ``_jsonable``). On a redaction failure return EMPTY + an issue (fail-safe, no leak)."""
    entries: list[dict[str, Any]] = []
    for row in golden.get("missing") or []:
        entries.append({"bucket": "missing", "key": row})
    for row in golden.get("extra") or []:
        entries.append({"bucket": "extra", "key": row})
    for vd in golden.get("value_differs") or []:
        if not isinstance(vd, dict):
            continue
        entries.append({
            "bucket": "value_differs", "key": vd.get("key"), "col": vd.get("col"),
            "expected": vd.get("expected"), "actual": vd.get("actual"),
        })
    entries = entries[:_MISMATCH_PREVIEW_CAP]
    try:
        return _redact_rows(entries), None
    except Exception as exc:  # noqa: BLE001 - never leak raw PII on a redaction failure
        logger.warning("full_validate: mismatch preview redaction failed: %s", exc)
        return [], "Không che được dữ liệu nhạy cảm trong danh sách lệch — đã ẩn để an toàn."


def _redact_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mask PII in each structured row through the SAME redactor + intake policy the
    extraction path uses (``_resolve_intake_policy`` → ``generic/extract_intake``,
    ``mask_identity`` default ON). Identity strings (names, tax IDs, CCCD, invoice nos) are
    tokenised; numeric amounts are preserved (the intake policy does not mask sample values),
    so the summary/amounts stay readable while identities never reach the UI. The token map
    is intentionally discarded — these rows are display-only and are never un-redacted."""
    if not rows:
        return []
    from .intake_extractor import _resolve_intake_policy
    from .redactor import Redactor

    policy = _resolve_intake_policy()
    redactor = Redactor()
    return [redactor.redact(row, policy)[0] for row in rows]


# ── small frame helpers ───────────────────────────────────────────────────────────────


def _row_count(frame: "Any") -> int:
    """Row count of a DataFrame-like value, or 0 when it is None / not length-able."""
    try:
        return int(len(frame))
    except (TypeError, ValueError):
        return 0


def _is_empty(frame: "Any") -> bool:
    """True when ``frame`` is None or has no rows (a DataFrame's ``.empty``)."""
    return frame is None or bool(getattr(frame, "empty", True))


def _empty_summary() -> dict[str, Any]:
    """The zero-count summary (a fail-loud default: never a fabricated match)."""
    return {
        "input_rows": 0, "expected_rows": 0, "output_rows": 0,
        "matched_rows": 0, "mismatched_rows": 0, "missing_rows": 0, "extra_rows": 0,
        "match_pct": 0.0,
    }


def _base_result() -> dict[str, Any]:
    """The §k.1 FullValidateResult skeleton (minus the BFF-owned status/progress/artifact)."""
    return {
        "summary": _empty_summary(),
        "key_columns": None,
        "output_preview": [],
        "mismatch_preview": [],
        "issues": [],
    }


__all__ = ["full_validate"]
