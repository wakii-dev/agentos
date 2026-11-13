"""Whole-table primitives of the expression language: order, drop duplicates, count against a
reported total, collapse repeats (#1897, #1899, #1881). A nested comprehension over a table is O(n²) and hits the
engine's safety ceiling (``simpleeval.MAX_COMPREHENSION_LENGTH``) at about 70 rows; these do
the same work in O(n log n) outside that count, so the ceiling is not raised. Split out of
``expr_engine`` (size budget); the engine still registers them so the audited surface is one list.

Pure + deterministic: no I/O, no clock, no randomness. A row is a dict; anything else fails loud.
"""

from __future__ import annotations

import bisect
from typing import Any

import simpleeval

from .expr_language import CallShape, VocabEntry
from .expr_text import _cell_text, _expr_errors, _pick_stable, _regex_findall


def limit_message(exc: Exception) -> str:
    """The engine's limit error, naming the cause: which ceiling a large input reached."""
    return (f"{exc} — biểu thức vượt trần an toàn "
            f"({simpleeval.MAX_COMPREHENSION_LENGTH} phần tử vòng lặp mỗi lần tính, "
            f"{simpleeval.MAX_STRING_LENGTH} ký tự mỗi chuỗi): dữ liệu vào quá lớn cho biểu "
            "thức này; dùng sort_rows / dedupe_rows / coverage_by thay cho vòng lồng, "
            "hoặc giảm số dòng đọc")


def _rows_of(rows: Any, name: str) -> list[dict]:
    """The rows of a table cell. ``None`` → no rows; a non-table value fails loud."""
    syntax_error, _limit = _expr_errors()
    if rows is None:
        return []
    if not isinstance(rows, (list, tuple)):
        raise syntax_error(f"{name} needs a list of rows, got {type(rows).__name__}")
    for row in rows:
        if not isinstance(row, dict):
            raise syntax_error(f"{name} needs rows as dicts, got {type(row).__name__}")
    return list(rows)


def _number(value: Any, name: str) -> float | None:
    """A numeric cell; blank (``None`` / NaN / ``""``) → ``None``; other text fails loud."""
    if value is None or isinstance(value, bool) or (isinstance(value, float) and value != value):
        return None
    if str(value).strip() == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        syntax_error, _limit = _expr_errors()
        raise syntax_error(f"{name} cannot read {value!r} as a number") from None


def _sort_rows(rows: Any, column: Any) -> list[dict]:
    """Rows ordered by the cell text of ``column`` (`sort_rows(col['rows'], 'ts')`), stable: rows
    with the same text keep their order; a row without the column sorts first."""
    return sorted(_rows_of(rows, "sort_rows"), key=lambda r: _cell_text(r.get(column)))


def _dedupe_rows(rows: Any, columns: Any, time_column: Any = None, seconds: Any = None,
                 prefer_column: Any = None) -> list[dict]:
    """Rows without duplicates, in input order. Two rows are the same when the cell text of
    every one of ``columns`` is equal. With no ``time_column``: only the first of each stays.
    With ``time_column`` + ``seconds``: a row is dropped when an earlier row of the same key
    (kept or dropped) is at most ``seconds`` older; a row without a positive time always stays.
    With ``prefer_column``: a kept row blank in that column takes the value of a row dropped as its
    duplicate, so the detail of a later duplicate is not lost with it (#1879).
    (`dedupe_rows(col['rows'], ['method', 'path'], 'ts_sec', 10)`)"""
    syntax_error, _limit = _expr_errors()
    if not isinstance(columns, (list, tuple)) or not columns:
        raise syntax_error("dedupe_rows needs a non-empty list of column names")
    if (time_column is None) != (seconds is None):
        raise syntax_error("dedupe_rows needs time_column and seconds together")
    window = None if seconds is None else _number(seconds, "dedupe_rows")
    if time_column is not None and (window is None or window < 0):
        raise syntax_error(f"dedupe_rows seconds must be a number >= 0, got {seconds!r}")
    seen: dict[tuple, list[float]] = {}
    last_kept: dict[tuple, int] = {}
    out: list[dict] = []

    def keep(key: tuple, row: dict) -> None:
        last_kept[key] = len(out)
        out.append(row)

    def drop(key: tuple, row: dict) -> None:
        if prefer_column is None or key not in last_kept:
            return
        at_kept = last_kept[key]
        if _cell_text(row.get(prefer_column)) and not _cell_text(out[at_kept].get(prefer_column)):
            out[at_kept] = {**out[at_kept], prefer_column: row[prefer_column]}

    for row in _rows_of(rows, "dedupe_rows"):
        key = tuple(_cell_text(row.get(c)) for c in columns)
        if time_column is None:
            if key not in seen:
                seen[key] = []
                keep(key, row)
            else:
                drop(key, row)
            continue
        moment = _number(row.get(time_column), "dedupe_rows") or 0.0
        earlier = seen.setdefault(key, [])
        at = bisect.bisect_right(earlier, moment)
        if not (moment > 0 and at > 0 and moment - earlier[at - 1] <= window):
            keep(key, row)
        else:
            drop(key, row)
        earlier.insert(at, moment)
    return out


def _coverage_by(rows: Any, group_column: Any, total_column: Any) -> list[dict]:
    """Per value of ``group_column``: rows read vs the total the row reports, ordered by value:
    ``[{'source', 'read', 'total', 'unread'}]``. ``total`` / ``unread`` are ``None`` when no row
    of the group reports a total (unknown, never 0). A blank group value is not a source.
    (`coverage_by(col['rows'], 'log_source', 'source_total')`)"""
    read: dict[str, int] = {}
    totals: dict[str, float] = {}
    for row in _rows_of(rows, "coverage_by"):
        source = _cell_text(row.get(group_column))
        if source == "":
            continue
        read[source] = read.get(source, 0) + 1
        total = _number(row.get(total_column), "coverage_by")
        if total is not None:
            totals.setdefault(source, total)
    out = []
    for source in sorted(read):
        total = totals.get(source)
        out.append({"source": source, "read": read[source],
                    "total": None if total is None else int(total),
                    "unread": None if total is None else max(0, int(total) - read[source])})
    return out


def _collapse_runs(rows: Any, columns: Any, time_column: Any, id_column: Any,
                   text_column: Any = None) -> list[dict]:
    """Consecutive rows with equal cell text in every one of ``columns`` become ONE row, in input
    order (#1881): a copy of the first row of the run plus ``run_count``, ``run_first`` /
    ``run_last`` (cell text of ``time_column`` on the first / last row) and ``run_ids`` (cell
    text of ``id_column``, every row of the run, the evidence). The same key later, after another
    key, is a new run. A row without a key column fails loud: blank keys would merge unrelated
    rows into one silently. With ``text_column`` (not a key): the run's row holds the LAST non-blank
    text of that column and ``run_text_count``, the number of different texts in the run (#1879).
    (`collapse_runs(col['rows'], ['action', 'employee'], 'ts_vn', 'id')`)"""
    syntax_error, _limit = _expr_errors()
    if not isinstance(columns, (list, tuple)) or not columns:
        raise syntax_error("collapse_runs needs a non-empty list of column names")
    out: list[dict] = []
    texts: dict[int, set[str]] = {}
    last_key: tuple | None = None
    for row in _rows_of(rows, "collapse_runs"):
        missing = [c for c in columns if c not in row]
        if missing:
            raise syntax_error(f"collapse_runs: a row has no column {missing[0]!r}")
        key = tuple(_cell_text(row.get(c)) for c in columns)
        moment, row_id = _cell_text(row.get(time_column)), _cell_text(row.get(id_column))
        if out and key == last_key:
            run = out[-1]
            run["run_count"] += 1
            run["run_last"] = moment
            run["run_ids"].append(row_id)
        else:
            run = {**row, "run_count": 1, "run_first": moment, "run_last": moment,
                   "run_ids": [row_id]}
            if text_column is not None:
                run["run_text_count"], texts[id(run)] = 0, set()
            out.append(run)
            last_key = key
        text = _cell_text(row.get(text_column)) if text_column is not None else ""
        if text:
            run[text_column] = text
            texts[id(run)].add(text)
            run["run_text_count"] = len(texts[id(run)])
    return out


ROW_FUNCTIONS = {"sort_rows": _sort_rows, "dedupe_rows": _dedupe_rows,
                 "coverage_by": _coverage_by, "collapse_runs": _collapse_runs,
                 "pick_stable": _pick_stable,  # #1845: list pick, lives here for engine size
                 "regex_findall": _regex_findall}  # AD-54 list of matches, same reason
ROW_CALL_SHAPES: dict[str, tuple[CallShape, ...]] = {
    "sort_rows": (CallShape(2, 2),),
    "dedupe_rows": (CallShape(2, 5, allowed_keywords=("time_column", "seconds", "prefer_column")),),
    "coverage_by": (CallShape(3, 3),),
    "collapse_runs": (CallShape(4, 5),),
    "pick_stable": (CallShape(2, 2),),
    "regex_findall": (CallShape(2, 2),),
}
ROW_VOCAB = {
    "regex_findall": VocabEntry(
        "regex_findall(text, pattern)", "text", "empty-on-missing",
        "Mọi đoạn khớp biểu thức chính quy (khác nhau, theo thứ tự xuất hiện); ô rỗng → []; "
        "mẫu sai, chữ quá dài hoặc quá 100 đoạn khớp ⇒ lỗi.",
        "Every distinct regex match, in order; blank → []; a bad pattern, text too long or "
        "over 100 matches ⇒ error.",
        "regex_findall(col['Mô tả'], '[0-9]{20,25}')", ROW_CALL_SHAPES["regex_findall"]),
    "pick_stable": VocabEntry(
        "pick_stable(items, seed)", "text", "null-on-missing",
        "Chọn ổn định 1 phần tử theo băm sha256 của seed (không ngẫu nhiên); danh sách rỗng → null.",
        "Stable pick of one item by sha256 of the seed (no randomness); empty list → null.",
        "pick_stable([r['username'] for r in col['monitors']], col['key'])",
        ROW_CALL_SHAPES["pick_stable"]),
    "sort_rows": VocabEntry("sort_rows(rows, column)", "general", "empty-on-missing",
                            "Sắp các dòng theo chữ của một cột, giữ thứ tự các dòng bằng nhau.",
                            "Rows ordered by a column's text, stable.",
                            "sort_rows(col['rows'], 'ts')", ROW_CALL_SHAPES["sort_rows"]),
    "dedupe_rows": VocabEntry("dedupe_rows(rows, columns, time_column, seconds)", "general",
                              "empty-on-missing",
                              "Bỏ dòng trùng theo các cột; có cột giờ thì chỉ bỏ dòng trùng "
                              "cách dòng trước tối đa số giây đã cho.",
                              "Rows without duplicates by columns; with a time column, only a "
                              "duplicate within the given seconds is dropped.",
                              "dedupe_rows(col['rows'], ['method', 'path'], 'ts_sec', 10)",
                              ROW_CALL_SHAPES["dedupe_rows"]),
    "coverage_by": VocabEntry("coverage_by(rows, group_column, total_column)", "general",
                              "empty-on-missing",
                              "Mỗi nhóm: số dòng đã đọc so với tổng do dòng ghi lại; không có "
                              "tổng ⇒ không rõ, không phải 0.",
                              "Per group: rows read vs the total the rows report; no total is "
                              "unknown, never 0.",
                              "coverage_by(col['rows'], 'log_source', 'source_total')",
                              ROW_CALL_SHAPES["coverage_by"]),
    "collapse_runs": VocabEntry("collapse_runs(rows, columns, time_column, id_column)", "general",
                                "empty-on-missing",
                                "Gộp các dòng liền nhau trùng các cột thành một dòng: số lần, "
                                "giờ đầu, giờ cuối và mã của từng dòng.",
                                "Merges consecutive rows equal on the columns into one: count, "
                                "first and last time, and the id of every row.",
                                "collapse_runs(col['rows'], ['action', 'employee'], 'ts_vn', 'id')",
                                ROW_CALL_SHAPES["collapse_runs"]),
}
