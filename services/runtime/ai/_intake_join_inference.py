"""Value-based join-key inference for the intake mapping layer.

The #1 real-BRD gap (validated 2026-06-13 against 7 customer đối-soát BRDs): the join
key between two sources is NON-OBVIOUS — column NAMES differ (Số RSA↔OrderCode, Mã đối
soát↔PaymentRequestCode) and values often need normalization before they match (a leading
Excel-TEXT apostrophe drops the raw overlap to 0; 0→10108 after a strip). The LLM extracts
a schema but CANNOT infer a join from VALUES, so the user was left to figure it out.

This module discovers the join DETERMINISTICALLY by scanning column-value overlaps (raw +
a few cheap normalizations) on the uploaded SAMPLE frames, so the OpChainEditor can
PRE-FILL the join key + a normalize-derive + a pre-join aggregate as confirmable
suggestions — turning "user must figure it out" into "user confirms". Pure pandas:
deterministic, explainable (returns overlap counts), no LLM, no PII leaves the process.

Scope: SINGLE-column keys (covers 5/7 validated BRDs). A composite/derived key (MAP =
ký_hiệu ⊕ số_HĐ) still needs a user-confirmed derive-then-join — flagged, not inferred here.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

# Cap the sample rows scanned per side — inference runs on a SAMPLE; the real run uses the
# full file. Bounds the O(lcols × rcols × norms) set-intersection cost on large exports
# (a 134k×49 Bravo export would otherwise be slow) without changing which key wins.
#: A candidate needs a real number of matched distinct values — a couple of coincidental
#: cross-column matches must not register as a join key.
_MIN_OVERLAP = 20
#: When a file is huge, RANDOM-sample rows for the value-set build (head-sampling MISSES a
#: high-cardinality key — its values are spread across the whole file, not the first N rows;
#: a random sample preserves the cross-file key overlap so the ranking still holds).
_SAMPLE_OVER = 120_000
_SAMPLE_TO = 80_000
#: A join-key column is near-unique per row; pre-filtering by this ratio drops pure
#: DIMENSIONS (Mã shop 0.03, DeptCode 0.005) from the expensive overlap scan while keeping
#: line-level keys (a 5-line invoice ≈ 0.2). Amounts (≈0.26–0.45) survive the filter but
#: lose on the key SCORE (overlap × ratio) to the real high-ratio key.
_MIN_KEY_RATIO = 0.15


def _norm_counts(series: pd.Series, kind: str) -> dict[str, int]:
    """``{normalized value: row count}`` for a column under one normalization — the counts
    let the ranker measure JOIN FAN-OUT (rows per matched value), the sample-robust signal
    that separates a 1:1 key from an exploding amount/dimension.

    Normalizations are the cheap, reversible value-format fixes the real BRDs needed:
    ``none`` (raw — catches a pure name mismatch like Số RSA↔OrderCode), ``strip``
    (whitespace), ``strip_apostrophe`` (the Excel TEXT() escape), ``upper`` (case),
    ``alnum`` (drop separators/punctuation), ``lstrip_zeros`` (leading-zero codes)."""
    s = series.dropna().astype(str).str.strip()
    s = s[(s != "") & (s.str.lower() != "nan") & (s != "\\N")]
    if kind == "strip":
        s = s.str.strip()
    elif kind == "strip_apostrophe":
        s = s.str.lstrip("'").str.strip()
    elif kind == "upper":
        s = s.str.upper()
    elif kind == "alnum":
        s = s.str.replace(r"[^A-Za-z0-9]", "", regex=True)
    elif kind == "lstrip_zeros":
        s = s.str.lstrip("0")
    s = s[s != ""]
    return s.value_counts().to_dict()


_NORMALIZATIONS = ("none", "strip", "strip_apostrophe", "upper", "alnum", "lstrip_zeros")
# Columns whose values are too uniform to be a key (booleans, a handful of codes) or that
# are obviously amounts add noise; we still scan them but the coverage gate filters them.
_MIN_DISTINCT = 10


def _candidate_columns(df: pd.DataFrame) -> tuple[list[str], dict[str, float]]:
    """Key-side candidate columns + their cardinality ratios. A column qualifies when it has
    enough distinct values AND a high-enough cardinality ratio (drops dimensions before the
    expensive overlap scan). Returns ``(columns, {col: ratio})``."""
    out: list[str] = []
    ratios: dict[str, float] = {}
    for col in df.columns:
        ser = df[col].dropna().astype(str)
        nun = ser.nunique()
        ratios[col] = (nun / len(ser)) if len(ser) else 0.0
        if nun >= _MIN_DISTINCT and ratios[col] >= _MIN_KEY_RATIO:
            out.append(col)
    return out, ratios


def infer_join_candidates(
    left: pd.DataFrame, right: pd.DataFrame, *, top: int = 5
) -> list[dict[str, Any]]:
    """Rank (left_col, right_col, normalize) join-key candidates by value overlap.

    Returns up to ``top`` candidates, best first, each::

        {"left_col", "right_col", "normalize", "overlap",
         "coverage",         # overlap / min(distinct left, distinct right) — 0..1
         "left_unique",      # is the key 1-per-row on the left? (else aggregate first)
         "right_unique"}

    ``coverage`` near 1.0 + a real ``overlap`` is a strong key. ``left_unique`` /
    ``right_unique`` False → that side has many rows per key → a pre-join group-by-sum is
    needed (see :func:`suggest_pre_join_aggregate`). Empty list when nothing clears the
    overlap/coverage gates (an honest "no obvious key — ask the user")."""
    # Candidate KEY columns + cardinality ratios from the FULL frame (a key's overlap lives
    # across the whole file — head-sampling would miss it). Only huge files get a RANDOM
    # sample for the value-set build (preserves cross-file key overlap, unlike head()).
    lcols, _ = _candidate_columns(left)
    rcols, _ = _candidate_columns(right)
    lsrc = left.sample(_SAMPLE_TO, random_state=0) if len(left) > _SAMPLE_OVER else left
    rsrc = right.sample(_SAMPLE_TO, random_state=0) if len(right) > _SAMPLE_OVER else right

    # Pre-compute normalized value→row-count maps ONCE per (key-candidate col, norm) per side
    # — the cardinality pre-filter keeps this to a handful of columns, cheap on the full file.
    lcnt: dict[tuple[str, str], dict[str, int]] = {}
    rcnt: dict[tuple[str, str], dict[str, int]] = {}
    for c in lcols:
        for n in _NORMALIZATIONS:
            lcnt[(c, n)] = _norm_counts(lsrc[c], n)
    for c in rcols:
        for n in _NORMALIZATIONS:
            rcnt[(c, n)] = _norm_counts(rsrc[c], n)

    def _is_unique(df: pd.DataFrame, col: str) -> bool:
        ser = df[col].dropna().astype(str)
        return len(ser) > 0 and ser.nunique() == len(ser)

    cands: list[dict[str, Any]] = []
    for lc in lcols:
        for rc in rcols:
            best = None
            for n in _NORMALIZATIONS:
                lm, rm = lcnt[(lc, n)], rcnt[(rc, n)]
                if not lm or not rm:
                    continue
                overlap_keys = lm.keys() & rm.keys()
                ov = len(overlap_keys)
                if ov < _MIN_OVERLAP:
                    continue
                # FAN-OUT score (sample-robust): how many rows on each side carry an
                # overlapping value. A 1:1 KEY → match_rows ≈ overlap → score ≈ overlap. An
                # AMOUNT/DIMENSION → the same few values fill MANY rows (match_rows ≫ overlap)
                # → the join would explode many-to-many → score collapses. This separates a
                # key from a coincidentally high amount-overlap even on a small SAMPLE (where
                # a cardinality-ratio alone fails because the key's distinct overlap shrinks
                # faster than the amount's). score = overlap² / max(left_match, right_match).
                lmatch = sum(lm[v] for v in overlap_keys)
                rmatch = sum(rm[v] for v in overlap_keys)
                score = (ov * ov) / max(1, lmatch, rmatch)
                if best is None or score > best[1] or (score == best[1] and n == "none"):
                    best = (n, score, ov, lmatch, rmatch)
            if best is not None:
                n, score, ov, lmatch, rmatch = best
                cands.append({
                    "left_col": lc, "right_col": rc, "normalize": n,
                    "overlap": ov,
                    "left_fanout": round(lmatch / ov, 2), "right_fanout": round(rmatch / ov, 2),
                    "score": round(score, 2),
                    "left_unique": _is_unique(left, lc),
                    "right_unique": _is_unique(right, rc),
                })
    # Best = highest fan-out score, then raw (no-normalize) preferred on a tie.
    cands.sort(key=lambda c: (c["score"], c["normalize"] == "none"), reverse=True)
    return cands[:top]


def suggest_pre_join_aggregate(df: pd.DataFrame, key_col: str) -> dict[str, Any] | None:
    """When ``key_col`` repeats on this side (line-level rows, order-level key), a
    group-by-sum on the numeric columns is MANDATORY before the join (else a many-to-many
    join inflates amounts — the validated ALEPAY/CQT failure mode). Returns the suggested
    aggregate (``{group_by, sum_columns}``) or None when the key is already 1-per-row."""
    ser = df[key_col].dropna().astype(str)
    if len(ser) == 0 or ser.nunique() == len(ser):
        return None  # already unique — no aggregate needed
    # Numeric-looking columns (coerce a sample; >70% parseable → numeric amount).
    sum_cols: list[str] = []
    for col in df.columns:
        if col == key_col:
            continue
        sample = df[col].dropna().astype(str).head(2000)
        if len(sample) == 0:
            continue
        parsed = pd.to_numeric(sample.str.replace(",", "", regex=False), errors="coerce")
        if parsed.notna().mean() > 0.7:
            sum_cols.append(col)
    if not sum_cols:
        return None
    return {"group_by": key_col, "sum_columns": sum_cols}


__all__ = ["infer_join_candidates", "suggest_pre_join_aggregate"]
