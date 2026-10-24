"""Row primitives shared by :mod:`.explain` and :mod:`.explain_fanin` (spec
teach-compose-v2 D-23): the hidden :data:`ROW`, the stream-tracking column, the row entry and
the result table. No LLM, no I/O."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from . import explain_copy as copy
from .enums import RowOutcome

#: Hidden column holding the 1-based sample row number (D-23).
ROW = "__row"
#: Table rows shown at most (samples are a few dozen rows, D-11); beyond ⇒ cut + stated.
EXPLAIN_MAX_ROWS = 100
_TRACK, _VALUE, _IN, _OUT = "__explain_id", "__explain_value", "__explain_in", "__explain_out"
#: Row-origin columns of a join chain, in input order (pandas' default merge suffixes).
_JOIN_ORIGINS = (f"{ROW}_x", f"{ROW}_y", ROW)
_KEPT, _DROPPED, _ADDED, _CHANGED = (RowOutcome.KEPT.value, RowOutcome.DROPPED.value,
                                     RowOutcome.ADDED.value, RowOutcome.CHANGED.value)
_cell, _reason = copy.cell, copy.reason


class ExplainError(ValueError):
    """A frame cannot carry the hidden row column (named, never silently renamed)."""


class _Mismatch(Exception):  # the reasons do not reproduce the executor's result
    pass


def _hidden(column: Any) -> bool:
    return (c := str(column)) == ROW or c.startswith(ROW + "_") or c in (_TRACK, _VALUE)


def attach_row_ids(frame: pd.DataFrame) -> pd.DataFrame:
    """A sample frame with :data:`ROW` = 1…n; a real column of that name is an error."""
    if any(_hidden(c) for c in frame.columns):
        raise ExplainError(f"cột {ROW!r} trùng tên một cột thật của file mẫu")
    return frame.assign(**{ROW: range(1, len(frame) + 1)})


def row_input(frame: pd.DataFrame) -> pd.DataFrame:
    """An upstream skill's output as this skill's input: keeps its :data:`ROW` (the teacher's
    numbers), drops stale per-side origins, numbers a created table 1…n.

    A table is CREATED (renumbered) when it has no :data:`ROW`, when it still carries
    per-side origins (a fan-in: with ≥ 3 inputs pandas leaves the last input's ``__row``
    unsuffixed next to ``__row_x`` / ``__row_y``, so that column numbers ONE input's rows,
    not the table's) or when a row number is missing / not a whole number (an outer join or
    reconcile row the numbered side did not have). Never a half-numbered stream (k9 G4)."""
    origins = [c for c in frame.columns if _hidden(c) and c != ROW]
    out = frame.drop(columns=origins)
    if ROW in out.columns and not origins and _numbered(out[ROW]):
        return out
    return out.assign(**{ROW: range(1, len(out) + 1)})


def _numbered(column: pd.Series) -> bool:
    """Every row has its own whole row number."""
    numbers = pd.to_numeric(column, errors="coerce")
    return bool(numbers.notna().all() and (numbers % 1 == 0).all()
                and not numbers.duplicated().any())


def _canon(v: Any) -> Any:  # a cell compared by value (int 7 == float 7.0)
    return int(c) if isinstance(c := _cell(v), float) and c.is_integer() else c


def _visible(frame: pd.DataFrame) -> list[str]:
    return [str(c) for c in frame.columns if not _hidden(c)]


def _tracks(frame: pd.DataFrame) -> list[int]:
    return [int(t) for t in frame[_TRACK]]


@dataclass
class _Entry:
    row: int
    outcome: str
    reasons: list[dict[str, Any]] = field(default_factory=list)
    cells: dict[str, Any] | None = None   # frozen when the row leaves the stream


@dataclass
class Explained:
    """The before/after table of one skill test (``TeachSkillLoopTestTable``)."""

    columns: list[str]
    rows: list[dict[str, Any]]
    truncated: bool
    mismatch: bool = False
    detail: str = ""

    def table(self) -> dict[str, Any]:
        return {"columns": list(self.columns), "rows": list(self.rows)}
