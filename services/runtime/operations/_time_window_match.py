"""Time-window pairing for ``reconcile`` (optional ``time_fields`` + ``time_window_seconds``).

A plain key join pairs EVERY left row with EVERY right row of the same key, so a key that
repeats (the same action logged twice, two events of one record) inflates the matched rows.
With a window, two rows pair only when their keys are equal AND
``|left.time - right.time| <= time_window_seconds``, and each row is used AT MOST ONCE:
candidate pairs are taken nearest-time first, ties broken by input order (left row, then
right row) — deterministic, no model.

The pairing is expressed as a per-row PAIR ID the caller adds to the join key: a matched
pair shares one id, every unpaired row gets its own — so the ordinary outer join keeps
producing the same columns and ``_merge`` buckets (unpaired ⇒ ``missing_left`` /
``missing_right``).

Time values: ISO-8601 text (or datetimes); an explicit offset is honoured, a value WITHOUT
an offset is read as UTC. A non-empty side whose time column is absent, or any value that is
empty / does not parse, fails loud naming the side and column (a row that cannot be placed in
time cannot be paired correctly — never silently bucket it as missing).
"""

from __future__ import annotations

import pandas as pd

from .base import OperationError
from services.runtime.datetime_util import parse_iso8601_utc

#: Output column carrying ``|left.time - right.time|`` in seconds for a matched pair.
TIME_DELTA_COLUMN = "_time_delta_seconds"


def window_params(params: dict) -> tuple[dict, float] | None:
    """``(time_fields, window_seconds)`` when the window is configured, else ``None``.

    Both params must come together; ``time_fields`` is ``{"left": col, "right": col}``."""
    fields, window = params.get("time_fields"), params.get("time_window_seconds")
    if fields in (None, {}) and window is None:
        return None
    if not isinstance(fields, dict) or not fields.get("left") or not fields.get("right"):
        raise OperationError(
            "reconcile time window needs time_fields {left: <column>, right: <column>}",
            kind="reconcile",
        )
    try:
        seconds = float(window)
    except (TypeError, ValueError):
        raise OperationError(
            f"reconcile time_window_seconds must be a number >= 0, got {window!r}",
            kind="reconcile",
        ) from None
    if seconds < 0 or seconds != seconds:
        raise OperationError(
            f"reconcile time_window_seconds must be a number >= 0, got {window!r}",
            kind="reconcile",
        )
    return {"left": str(fields["left"]), "right": str(fields["right"])}, seconds


def with_time_column(df: pd.DataFrame, column: str) -> pd.DataFrame:
    """An EMPTY side gets its declared time column (as reconcile does for keys)."""
    if df.empty and column not in df.columns:
        return df.reindex(columns=[*df.columns, column])
    return df


def _parse_times(df: pd.DataFrame, column: str, side: str) -> pd.Series:
    if column not in df.columns:
        raise OperationError(f"{side} missing time column {column!r}", kind="reconcile")
    raw = df[column]
    parsed = parse_iso8601_utc(raw)  # offset-less values never inherit a neighbour's offset
    bad = parsed.isna()
    if bool(bad.any()):
        sample = [str(v) for v in raw[bad].head(3).tolist()]
        raise OperationError(
            f"{side} time column {column!r}: {int(bad.sum())} value(s) empty or not ISO-8601 "
            f"(e.g. {sample})",
            kind="reconcile",
        )
    return parsed.reset_index(drop=True)


def pair_ids(
    left: pd.DataFrame, right: pd.DataFrame, key: list[str], fields: dict, window: float,
) -> tuple[list[int], list[int], dict[int, float]]:
    """Pair ids for each left / right row (positional) + ``{pair id: delta seconds}``.

    A matched pair takes the left row's position as its id; an unpaired left row keeps its
    own position, an unpaired right row gets ``len(left) + position`` (never shared)."""
    lt = _parse_times(left, fields["left"], "left")
    rt = _parse_times(right, fields["right"], "right")
    lk = left[key].reset_index(drop=True).assign(__li=range(len(left)), __lt=lt)
    rk = right[key].reset_index(drop=True).assign(__ri=range(len(right)), __rt=rt)
    cand = lk.merge(rk, on=key, how="inner")
    cand["__d"] = (cand["__lt"] - cand["__rt"]).abs().dt.total_seconds()
    cand = cand[cand["__d"] <= window].sort_values(["__d", "__li", "__ri"], kind="stable")

    left_ids = list(range(len(left)))
    right_ids = [len(left) + i for i in range(len(right))]
    deltas: dict[int, float] = {}
    used_l: set[int] = set()
    used_r: set[int] = set()
    for li, ri, d in cand[["__li", "__ri", "__d"]].itertuples(index=False, name=None):
        if li in used_l or ri in used_r:
            continue
        used_l.add(li)
        used_r.add(ri)
        right_ids[ri] = li
        deltas[li] = float(d)
    return left_ids, right_ids, deltas
