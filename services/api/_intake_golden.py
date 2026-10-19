"""Golden-fixture keyed-tolerant diff for the structured-intake dry-run (R-10).

The user uploads the SAMPLE INPUTS **and** the KNOWN-GOOD / EXPECTED OUTPUT (e.g.
last month's hand-made result, or AF's ``OP_ALP_Import*`` files). After the dry-run
computes the ACTUAL terminal frame (the op-chain's last produced table), this module
diffs actual-vs-expected and reports a match percentage + the precise discrepancy
rows — turning the dry-run into an OBJECTIVE golden test ("khớp 98% — 3 dòng lệch").

DIFF SEMANTICS (the crux — must NOT false-mismatch, R-10):

  * **Keyed**: rows are matched by the user's KEY columns (default = the def's join
    keys / the first column), so row ORDER is irrelevant. A key value is normalized
    via ``alnum_key_vi`` (accent-folded, lowercased, alphanumeric-only) so cosmetic
    formatting (``1C26MSA05614175`` vs ``1C26MSA5614175``, a leading zero, mixed
    case, a Vietnamese accent) never surfaces as a false missing/extra.
  * **Numeric tolerance**: a numeric cell matches when ``abs(a - b) <= tolerance``
    (default ``0.01`` — an amount rounded differently is NOT a discrepancy).
  * **Text/date normalize**: a non-numeric cell compares under ``alnum_key_vi`` so
    ``"2026-01-02"`` vs ``"2026/01/02"`` and ``"Hà Nội"`` vs ``"ha noi"`` match.

Three buckets (R-10): ``missing`` (a key in expected not in actual), ``extra`` (a key
in actual not in expected), ``value_differs`` (same key, a shared column differs beyond
tolerance). For a RECONCILIATION job the expected output IS "the discrepancy rows the
analyst found by hand", so a match means the skill found the SAME discrepancies — the
correct acceptance criterion.

HONEST (R-10): a WRONG key column (one absent from a frame, or one that does not
uniquely identify rows) is reported as ``key_error`` — NEVER a silent false "100%".
Bounded (OQ-3): the buckets are capped so a pathological all-mismatch never returns an
unbounded payload that could OOM the API pod; the cap is noted via ``truncated``.
"""
from __future__ import annotations

from typing import Any

from services.runtime.text_utils import alnum_key_vi

# ── Diff bounds (OQ-3 — protect the API pod). Literal constants, not env reads
#    (config guardrail): a golden diff runs on the in-memory dry-run frames only.
GOLDEN_BUCKET_CAP = 200            # max rows surfaced PER bucket (missing/extra/value_differs)
GOLDEN_DEFAULT_TOLERANCE = 0.01    # numeric amount tolerance (abs diff)


# ── Request-field parsers (shared by the thin route lane) ─────────────────────


async def read_expected_upload(expected: Any) -> tuple[str | None, bytes] | None:
    """Bounded read of the OPTIONAL R-10 expected-output ``UploadFile`` part. Returns
    ``None`` when not supplied (or an empty filename — FastAPI sends an empty part for a
    missing optional file in some clients). Read with the SAME ``cap + 1`` bound as the
    samples (OQ-3 — an oversized expected file is caught WITHOUT re-buffering a spooled
    part); the filename is sanitized + the size re-gated downstream (defense-in-depth)."""
    from ._intake_dry_run import DRY_RUN_MAX_FILE_SIZE

    if expected is None or not (getattr(expected, "filename", "") or "").strip():
        return None
    content = await expected.read(DRY_RUN_MAX_FILE_SIZE + 1)
    return (expected.filename, content)


def parse_golden_keys(raw: str) -> list[str] | None:
    """Parse the comma-separated ``golden_keys`` form field into a key-column list.
    Empty → ``None`` (the diff defaults to the def's join keys / first column)."""
    keys = [k.strip() for k in (raw or "").split(",") if k.strip()]
    return keys or None


def parse_golden_tolerance(raw: str) -> float | None:
    """Parse the ``golden_tolerance`` form field (a non-negative float). Empty/invalid →
    ``None`` (the diff defaults to 0.01). A negative value is clamped to 0 (an exact
    match) — never trust a client value to widen tolerance unboundedly."""
    s = (raw or "").strip()
    if not s:
        return None
    try:
        tol = float(s)
    except (TypeError, ValueError):
        return None
    return max(0.0, tol)


def _is_frame(value: Any) -> bool:
    import pandas as pd

    return isinstance(value, pd.DataFrame)


def _default_keys(frame: "Any", definition: dict[str, Any] | None) -> list[str]:
    """Pick the default key columns: the def's join keys when present + actually on the
    frame, else the frame's FIRST column. The join keys are the natural row identity for
    a reconcile/join output (the user can override)."""
    cols = [str(c) for c in frame.columns]
    if definition:
        for step in definition.get("steps") or []:
            spec = (step.get("config") or {}).get("skill_spec") or {}
            for op in spec.get("operations") or []:
                params = op.get("params") or {}
                # merge op carries join_key; reconcile op carries key.
                jk = params.get("join_key") or params.get("key")
                if isinstance(jk, str):
                    jk = [jk]
                if isinstance(jk, list):
                    present = [str(k) for k in jk if str(k) in cols]
                    if present:
                        return present
    return cols[:1]  # the first column (a single-column key) — never empty when cols exist


def _norm_cell(value: Any) -> Any:
    """Normalize ONE cell for comparison. A NULL/NaN → ``None``; a number stays numeric
    (compared with tolerance); everything else → its ``alnum_key_vi`` (accent-folded,
    lowercase, alnum-only) so cosmetic date/text formatting never false-mismatches."""
    import pandas as pd

    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, bool):
        return alnum_key_vi(str(value))
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    # An EMPTY/whitespace cell ≡ a missing (NaN) cell — both mean "no value". A
    # reconcile/đối-soát output emits "" for an absent field (e.g. the BI-only row's
    # empty MAP/Ký-hiệu/Số-hóa-đơn), while the hand-made golden Excel stores the same
    # absence as a blank cell pandas reads as NaN. Folding "" → None (as NaN already
    # is) keeps the two equal so a CORRECT composition is not false-FAIL'd on a blank-
    # vs-NaN cosmetic gap — while a real value vs "" still differs (None != value).
    if not s:
        return None
    # Numeric-looking string (an amount stored as text) → compare numerically.
    num = _try_float(s)
    if num is not None:
        return num
    return alnum_key_vi(s)


def _try_float(s: str) -> float | None:
    """Parse ``s`` as a float, tolerating a thousands separator / trailing percent —
    returns ``None`` when it is not a plain number (so it falls back to text compare)."""
    if not s:
        return None
    cleaned = s.replace(",", "").replace(" ", "").rstrip("%")
    try:
        return float(cleaned)
    except (TypeError, ValueError):
        return None


def _row_key(row: dict[str, Any], keys: list[str]) -> tuple:
    """The normalized join identity of a row over the key columns (order-independent
    match). A missing key column reads ``None`` (caught earlier as a key_error)."""
    return tuple(_norm_cell(row.get(k)) for k in keys)


def _cells_match(a: Any, b: Any, tolerance: float) -> bool:
    """Two normalized cells match: both numbers within ``tolerance``, else equal under
    the normalized (accent-folded) comparison. A number vs a non-number never matches."""
    na, nb = _norm_cell(a), _norm_cell(b)
    if na is None and nb is None:
        return True
    if isinstance(na, float) and isinstance(nb, float):
        return abs(na - nb) <= tolerance
    if isinstance(na, float) or isinstance(nb, float):
        return False  # one numeric, one not → a real difference
    return na == nb


def compute_golden_diff(
    actual: "Any",
    expected: "Any",
    *,
    definition: dict[str, Any] | None = None,
    keys: list[str] | None = None,
    tolerance: float | None = None,
) -> dict[str, Any]:
    """Keyed-tolerant diff of the ACTUAL terminal frame vs the EXPECTED frame (R-10).

    Returns ``{match_pct, total_expected, total_actual, matched, keys, tolerance,
    missing:[...], extra:[...], value_differs:[{key, col, actual, expected}],
    truncated, key_error?}`` — the FE renders match% + the 3 discrepancy buckets.

    HONEST: a key column absent from EITHER frame → ``key_error`` (a clear message) with
    ``match_pct: None`` — never a silent false "100%". Bounded by ``GOLDEN_BUCKET_CAP``
    per bucket (OQ-3): an all-mismatch pathological pair caps each list + sets
    ``truncated`` rather than returning an unbounded payload.
    """
    import math

    tol = GOLDEN_DEFAULT_TOLERANCE if tolerance is None else float(tolerance)
    if not _is_frame(actual):
        return _key_error("Chưa có kết quả thực tế để so khớp (op-chain chưa tạo bảng).", keys or [], tol)
    if not _is_frame(expected):
        return _key_error("Không đọc được file kết quả mong muốn.", keys or [], tol)

    actual_cols = [str(c) for c in actual.columns]
    expected_cols = [str(c) for c in expected.columns]
    key_cols = [str(k) for k in (keys or [])] or _default_keys(expected, definition)
    if not key_cols:
        return _key_error("Không xác định được cột khoá để so khớp.", key_cols, tol)

    # HONEST key check: every key column MUST exist on BOTH frames (folded match), else a
    # silent miss-match would report a false 0%/100%. Resolve each requested key to its
    # real column name on each side (accent/format tolerant), refuse if either side lacks it.
    a_keys = _resolve_keys(key_cols, actual_cols)
    e_keys = _resolve_keys(key_cols, expected_cols)
    bad = [k for k, (ra, re_) in zip(key_cols, zip(a_keys, e_keys)) if ra is None or re_ is None]
    if bad:
        sides = []
        for k, ra, re_ in zip(key_cols, a_keys, e_keys):
            if ra is None:
                sides.append(f"'{k}' không có trong kết quả thực tế")
            if re_ is None:
                sides.append(f"'{k}' không có trong file mong muốn")
        return _key_error(
            "Cột khoá không khớp giữa hai bảng: " + "; ".join(sides) + ".", key_cols, tol
        )

    actual_rows = [
        {str(c): v for c, v in r.items()} for r in actual.to_dict(orient="records")
    ]
    expected_rows = [
        {str(c): v for c, v in r.items()} for r in expected.to_dict(orient="records")
    ]

    # Index by the normalized key (using each side's resolved key columns). A duplicate
    # key keeps the FIRST occurrence + counts duplicates honestly (a non-unique key is a
    # weak oracle — surfaced as a key_warning, never silently collapsed).
    actual_idx, actual_dups = _index_by_key(actual_rows, a_keys)
    expected_idx, expected_dups = _index_by_key(expected_rows, e_keys)

    missing: list[dict[str, Any]] = []
    extra: list[dict[str, Any]] = []
    value_differs: list[dict[str, Any]] = []
    truncated = False

    # Shared comparable columns = expected columns also present on actual (folded), MINUS
    # the key columns (the key is the identity, not a value to diff).
    key_norm = {alnum_key_vi(k) for k in key_cols}
    col_map = _shared_columns(expected_cols, actual_cols, key_norm)

    matched = 0
    for key, exp_row in expected_idx.items():
        act_row = actual_idx.get(key)
        if act_row is None:
            if len(missing) < GOLDEN_BUCKET_CAP:
                missing.append(_present_key(exp_row, key_cols, e_keys))
            else:
                truncated = True
            continue
        # Same key on both sides → a per-column tolerant compare.
        row_ok = True
        for exp_col, act_col in col_map.items():
            if not _cells_match(act_row.get(act_col), exp_row.get(exp_col), tol):
                row_ok = False
                if len(value_differs) < GOLDEN_BUCKET_CAP:
                    value_differs.append({
                        "key": _present_key(exp_row, key_cols, e_keys),
                        "col": exp_col,
                        "actual": _jsonable(act_row.get(act_col)),
                        "expected": _jsonable(exp_row.get(exp_col)),
                    })
                else:
                    truncated = True
        if row_ok:
            matched += 1

    extra_total = 0  # the TRUE extra count (not the capped surfaced list) — honest denom.
    for key, act_row in actual_idx.items():
        if key not in expected_idx:
            extra_total += 1
            if len(extra) < GOLDEN_BUCKET_CAP:
                extra.append(_present_key(act_row, key_cols, a_keys))
            else:
                truncated = True

    total_expected = len(expected_idx)
    # Match% is over the EXPECTED corpus (the oracle): a fully-found, fully-equal expected
    # set is 100%; a missing/extra/value-differ row each pulls it down. Use the TRUE extra
    # count (``extra_total``), NOT the bucket-capped ``len(extra)`` — else a pathological
    # all-extra pair (>200 extras) would INFLATE the % above its honest value (R-10).
    denom = total_expected + extra_total
    match_pct = 100.0 if denom == 0 else round(100.0 * matched / denom, 2)
    if math.isnan(match_pct):
        match_pct = 0.0

    out: dict[str, Any] = {
        "match_pct": match_pct,
        "total_expected": total_expected,
        "total_actual": len(actual_idx),
        "matched": matched,
        "keys": key_cols,
        "tolerance": tol,
        "missing": missing,
        "extra": extra,
        "value_differs": value_differs,
        "truncated": truncated,
    }
    dup_notes = []
    if expected_dups:
        dup_notes.append(f"file mong muốn có {expected_dups} dòng trùng khoá")
    if actual_dups:
        dup_notes.append(f"kết quả thực tế có {actual_dups} dòng trùng khoá")
    if dup_notes:
        # A non-unique key is a WEAK oracle (the diff kept the first row per key) — surface
        # it honestly so the user picks a better key, never silently collapse rows.
        out["key_warning"] = (
            "Cột khoá không phân biệt được từng dòng (" + "; ".join(dup_notes)
            + "). Hãy chọn cột khoá khác để so khớp chính xác."
        )
    return out


def _resolve_keys(requested: list[str], columns: list[str]) -> list[str | None]:
    """Map each requested key column to the frame's REAL column name (exact first, then
    accent/format-folded). ``None`` when the frame has no such column (a key_error)."""
    by_norm = {alnum_key_vi(c): c for c in columns}
    resolved: list[str | None] = []
    for k in requested:
        if k in columns:
            resolved.append(k)
        else:
            resolved.append(by_norm.get(alnum_key_vi(k)))
    return resolved


def _shared_columns(
    expected_cols: list[str], actual_cols: list[str], key_norm: set[str]
) -> dict[str, str]:
    """Expected-col → actual-col map for the columns present on BOTH sides (folded),
    excluding the key columns. Only shared columns are diffed (a column unique to one
    side is not a per-cell discrepancy — it is a shape difference the user sees in the
    preview, not a value-differ on a matched row)."""
    actual_by_norm = {alnum_key_vi(c): c for c in actual_cols}
    out: dict[str, str] = {}
    for ec in expected_cols:
        n = alnum_key_vi(ec)
        if n in key_norm:
            continue
        act = actual_by_norm.get(n)
        if act is not None:
            out[ec] = act
    return out


def _index_by_key(
    rows: list[dict[str, Any]], resolved_keys: list[str]
) -> tuple[dict[tuple, dict[str, Any]], int]:
    """Index rows by their normalized key tuple (using the side's resolved key column
    names). Returns ``(index, duplicate_count)`` — first-writer-wins on a duplicate key,
    duplicates COUNTED (a non-unique key is surfaced as a key_warning, never hidden)."""
    index: dict[tuple, dict[str, Any]] = {}
    dups = 0
    for row in rows:
        key = tuple(_norm_cell(row.get(rk)) for rk in resolved_keys)
        if key in index:
            dups += 1
            continue
        index[key] = row
    return index, dups


def _present_key(row: dict[str, Any], display_keys: list[str], resolved_keys: list[str]) -> dict[str, Any]:
    """The RAW (un-normalized) key values of a row, keyed by the user's display key names —
    what the FE renders so the user recognises the discrepancy row."""
    out: dict[str, Any] = {}
    for disp, real in zip(display_keys, resolved_keys):
        out[disp] = _jsonable(row.get(real if real is not None else disp))
    return out


def _jsonable(value: Any) -> Any:
    """Coerce a cell JSON-safe (NaN/NaT → None, numpy scalar → python) so the payload never
    breaks json on the store/Postgres (the recurring NaN-rejects gotcha)."""
    import math

    import pandas as pd

    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            value = value.item()
        except (ValueError, TypeError):
            return str(value)
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _key_error(message: str, keys: list[str], tolerance: float) -> dict[str, Any]:
    """A HONEST key-mismatch result (NEVER a silent false 100%): ``match_pct=None`` +
    the clear ``key_error`` message the FE shows instead of a percentage."""
    return {
        "match_pct": None,
        "key_error": message,
        "keys": keys,
        "tolerance": tolerance,
        "missing": [],
        "extra": [],
        "value_differs": [],
        "truncated": False,
    }
