"""Non-unique join-key detection — the silent-wrong a reconciliation join cannot survive.

WHY: a reconciliation written as ``join(outer) → derive(difference) → filter(≠0)`` is only
correct when the join key is UNIQUE on both sides. When one side repeats a key, the outer
join CARTESIANS those rows and every pairing becomes a fabricated discrepancy — silently,
with no error anywhere.

Seen on the real đối-soát sổ phụ ngân hàng data: Bravo splits ONE bank entry into several
accounting lines, so 21 keys repeated. Bút toán ``FT26239942700917`` is 4.641.000 on the
statement and 1.000.000 + 3.641.000 in Bravo — a PERFECT match — yet the join emitted two
rows reporting 3.641.000 and 1.000.000 of "difference". Across the file that inflated the
report by 77.036.800 and ~42 phantom rows, and the discrepancy total (+73.476.534) no longer
reconciled to the two systems' own totals (−3.560.266). The correct chain groups each side
by the key BEFORE joining; with that, the report is 69 rows totalling exactly −3.560.266.

This module only DETECTS + quantifies, fail-loud. It deliberately does NOT rewrite the
chain: intake ``from_ref``/``left_ref``/``right_ref`` are positional (``T{i+1}`` indexes
``intake.transforms``), so inserting a step mid-chain requires renumbering every downstream
ref — a mis-wire there would be the very class of silent bug this guards against.

Pure: no I/O, no LLM. Takes the already-read dry-run frames.
"""
from __future__ import annotations

from typing import Any

#: Cap the named examples so an issue stays readable (and never dumps customer data:
#: only the KEY value is named, never a row).
_MAX_EXAMPLES = 3


def _join_key_columns(definition: Any) -> list[str]:
    """Every column name used as a join key by a ``merge{mode:'join'}`` op in the built
    definition (both sides, order-stable, deduped). Pure; malformed shapes → ``[]``."""
    out: list[str] = []
    if not isinstance(definition, dict):
        return out
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("skill_spec") or {}
        for op in spec.get("operations") or []:
            if not isinstance(op, dict):
                continue
            params = op.get("params") if isinstance(op.get("params"), dict) else {}
            if str(params.get("mode") or "").strip().lower() != "join":
                continue
            for side in ("left_on", "right_on"):
                for col in params.get(side) or []:
                    if isinstance(col, str) and col.strip() and col not in out:
                        out.append(col)
    return out


def _keys_already_grouped(definition: Any) -> set[str]:
    """Columns an ``aggregate`` op GROUPS BY somewhere in the chain.

    Such a column is UNIQUE by the time the join sees it (that is what the aggregate does),
    so it must not be reported from the raw upload — otherwise the very repair this module
    recommends would keep tripping the check that recommended it. Pure."""
    out: set[str] = set()
    if not isinstance(definition, dict):
        return out
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("skill_spec") or {}
        for op in spec.get("operations") or []:
            if not isinstance(op, dict):
                continue
            params = op.get("params") if isinstance(op.get("params"), dict) else {}
            for col in params.get("group_by") or []:
                if isinstance(col, str) and col.strip():
                    out.add(col)
    return out


def _duplicates_in(frame: Any, column: str) -> tuple[int, int, list[str]]:
    """``(repeated_key_count, extra_rows, examples)`` for ``column`` in ``frame``.

    ``extra_rows`` is how many rows a join would FABRICATE for this side (the count above
    one per key) — the number that quantifies the inflation. Nulls are ignored (a blank key
    is a separate problem, reported by the summary-row gate). Pure.

    A missing column (``KeyError``), unhashable cell values (``TypeError``) or a non-frame
    (``AttributeError``) is simply "no finding"; anything else is a bug and propagates
    (TD-0209 — a broad ``except`` would hide it as "keys are unique")."""
    try:
        counts = frame[column].dropna().value_counts()
    except (KeyError, TypeError, AttributeError):
        return 0, 0, []
    repeated = counts[counts > 1]
    if repeated.empty:
        return 0, 0, []
    examples = [str(k) for k in list(repeated.index[:_MAX_EXAMPLES])]
    return int(len(repeated)), int((repeated - 1).sum()), examples


def _numeric_columns(frame: Any) -> list[str]:
    """Names of the frame's NUMERIC columns, order-stable. Pure. A non-frame / odd column
    access is "no numeric columns"; any other error propagates (TD-0209)."""
    import pandas as pd

    try:
        return [str(c) for c in frame.columns
                if pd.api.types.is_numeric_dtype(frame[c])]
    except (KeyError, TypeError, AttributeError):
        return []


def non_unique_join_keys(
    definition: Any, frames: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Findings for every join key that REPEATS in an uploaded sample — the condition that
    makes an outer-join reconciliation fabricate discrepancies.

    Each finding: ``{sample, key, repeated_keys, extra_rows, examples}``. Checked against the
    UPLOADED frames (not the mid-chain frame): the key column keeps its name through the
    normalize/cast steps a reconciliation chain applies, so this is the same column the join
    will use — and checking the upload means the finding is available without re-running the
    chain. A key some upstream ``aggregate`` already GROUPS BY is skipped, since that step
    is what makes it unique. Returns ``[]`` when nothing repeats. Pure; never raises."""
    findings: list[dict[str, Any]] = []
    if not frames:
        return findings
    grouped = _keys_already_grouped(definition)
    for key in _join_key_columns(definition):
        if key in grouped:
            continue  # an upstream aggregate already made this key unique
        for sample, frame in frames.items():
            if frame is None or key not in getattr(frame, "columns", []):
                continue
            repeated, extra, examples = _duplicates_in(frame, key)
            if repeated:
                findings.append({
                    "sample": sample, "key": key, "repeated_keys": repeated,
                    "extra_rows": extra, "examples": examples,
                    # The REAL dtypes, so the repair knows which columns are amounts to SUM
                    # instead of guessing from a name or a few sample cells.
                    "numeric_columns": _numeric_columns(frame),
                    # This side's OWN columns — the repair must not aggregate a column that
                    # belongs to the other source or is produced downstream.
                    "columns": [str(c) for c in getattr(frame, "columns", [])],
                })
    return findings


def non_unique_join_key_issues(findings: list[dict[str, Any]]) -> list[str]:
    """One BLOCKING, user-facing VI issue per finding, NAMING the sample, the key, how many
    keys repeat, how many rows the join would fabricate, and the concrete remedy."""
    issues: list[str] = []
    for f in findings or []:
        examples = ", ".join(f.get("examples") or [])
        issues.append(
            f"❌ Khóa nối '{f['key']}' bị TRÙNG trong '{f['sample']}': {f['repeated_keys']} "
            f"khóa xuất hiện nhiều lần (vd: {examples}), làm bước nối sinh thêm "
            f"{f['extra_rows']} dòng đối chiếu SAI — mỗi dòng một bên bị so với từng dòng "
            f"của bên kia, nên các bút toán thực ra KHỚP vẫn bị báo lệch. Hãy thêm một bước "
            f"Gộp (group) theo '{f['key']}' — cộng tổng số tiền — TRƯỚC bước nối."
        )
    return issues


__all__ = [
    "non_unique_join_keys",
    "non_unique_join_key_issues",
]
