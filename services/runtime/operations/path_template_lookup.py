"""``path_template_lookup`` operation — map each row to a catalog row by (method, path TEMPLATE).

Context step (spec ams-log-trace-worker T-2b): the exact-key lookup (``merge`` join, the
``table_lookup`` definition) cannot match a concrete path (``/a/v1/item/123?x=1``) to a
catalog of path TEMPLATES (``/a/v1/item/{code}``). This op does that one thing,
deterministically, and joins the matched catalog row the SAME way ``table_lookup`` does
(pandas left merge, colliding names suffixed ``_x``/``_y``, ``_join_status``, row lineage).

Inputs (``input_ref`` = [rows, catalog]): exactly two tables.

Params:
- ``left_method`` / ``left_path``       — columns of the rows table;
- ``right_method`` / ``right_template`` — columns of the catalog table;
- ``strip_query`` (default ``true``)    — drop ``?…`` from the row path before matching;
- ``ignore_case`` (default ``false``)   — literals match case-insensitively, for a service whose
  router is case-insensitive (#1899: ``/api/paymentGateway/...`` is the catalog's
  ``/api/PaymentGateway/...``). Two templates differing only in case then tie ⇒ ``ambiguous``.

Matching rules:
- a ``{name}`` variable matches ONE path segment piece (``[^/]+``), at most one variable
  per segment; literals match case-sensitively; a trailing ``/`` on either side is ignored;
- method compared case-insensitively; catalog method ``*`` = any method;
- several templates match ⇒ the most specific wins: most literal segments, then an exact
  method over ``*``. A tie between two catalog rows ⇒ the row is ``ambiguous`` (never a
  silent pick).

Output: every input row once, in input order, plus the matched catalog columns,
``_join_status`` (``both`` | ``left_only`` | ``ambiguous``) and ``_path_vars`` (dict of the
template variables for a matched row, else ``None``).

Fail-loud (:class:`OperationError`): not two tables; a missing configured column; a catalog
row with an empty method/template, a template over :data:`MAX_TEMPLATE_LEN`, unbalanced
braces, an invalid or repeated variable name. The matcher is built by ``re.escape`` of every
literal + one named group per variable — data never becomes a raw regex.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

from .base import OpContext, OperationError, register
from .merge import (
    _LINEAGE_MARKER,
    _free_indicator_name,
    _joined_lineage,
    _keep_integer_columns,
    _with_marker,
)

KIND = "path_template_lookup"

#: Longest template accepted (characters) — bounds the compiled matcher.
MAX_TEMPLATE_LEN = 512
#: A template variable name (also a valid regex group name).
_VAR_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
#: Catalog method meaning "any method".
ANY_METHOD = "*"

MATCHED, UNMATCHED, AMBIGUOUS = "both", "left_only", "ambiguous"
_STATUS_BASE = "_join_status"
_VARS_BASE = "_path_vars"
_IDX = "__agentos_ptl_idx"


@dataclass(frozen=True)
class _Template:
    row: int            # position in the catalog table
    method: str         # upper-cased, or ANY_METHOD
    pattern: re.Pattern
    segments: int       # number of path segments
    literals: int       # segments without a variable


def _text(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


def _norm_path(path: str, *, strip_query: bool) -> str:
    if strip_query:
        path = path.split("?", 1)[0]
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    return path


def _compile(template: str, row: int, *, ignore_case: bool = False
             ) -> tuple[re.Pattern, int, int]:
    """Template → (anchored matcher, segment count, literal segment count)."""
    where = f"bảng mẫu dòng {row + 1} ({template[:80]!r})"
    if len(template) > MAX_TEMPLATE_LEN:
        raise OperationError(f"{KIND}: {where} dài quá {MAX_TEMPLATE_LEN} ký tự", kind=KIND)
    path = _norm_path(template, strip_query=False)
    if any(seg.count("{") > 1 for seg in path.split("/")):
        # Two variables in one segment (``{a}{b}``, ``{a}-{b}``) make the matcher
        # backtrack polynomially on a non-matching path: at most one per segment.
        raise OperationError(f"{KIND}: {where} có hơn một biến trong một đoạn path",
                             kind=KIND)
    parts: list[str] = []
    names: set[str] = set()
    pos = 0
    while pos < len(path):
        open_at, close_at = path.find("{", pos), path.find("}", pos)
        if close_at != -1 and (open_at == -1 or close_at < open_at):
            raise OperationError(f"{KIND}: {where} có '}}' thiếu '{{'", kind=KIND)
        if open_at == -1:
            parts.append(re.escape(path[pos:]))
            break
        if close_at == -1:
            raise OperationError(f"{KIND}: {where} có '{{' thiếu '}}'", kind=KIND)
        name = path[open_at + 1:close_at]
        if not _VAR_NAME.fullmatch(name):
            raise OperationError(f"{KIND}: {where} có tên biến không hợp lệ {name!r}",
                                 kind=KIND)
        if name in names:
            raise OperationError(f"{KIND}: {where} lặp biến {name!r}", kind=KIND)
        names.add(name)
        parts.append(re.escape(path[pos:open_at]))
        parts.append(f"(?P<{name}>[^/]+)")
        pos = close_at + 1
    segments = path.split("/")
    literals = sum(1 for s in segments if "{" not in s)
    flags = re.IGNORECASE if ignore_case else 0
    return re.compile("".join(parts), flags), len(segments), literals


def _catalog(frame: pd.DataFrame, method_col: str, template_col: str, *,
             ignore_case: bool = False) -> dict[int, list]:
    """Catalog → templates grouped by segment count (a variable never spans a ``/``)."""
    by_segments: dict[int, list[_Template]] = {}
    for row, (method, template) in enumerate(zip(frame[method_col], frame[template_col])):
        method_s, template_s = _text(method), _text(template)
        if not method_s or not template_s:
            raise OperationError(f"{KIND}: bảng mẫu dòng {row + 1} thiếu method hoặc mẫu path",
                                 kind=KIND)
        pattern, segments, literals = _compile(template_s, row, ignore_case=ignore_case)
        method_u = ANY_METHOD if method_s == ANY_METHOD else method_s.upper()
        by_segments.setdefault(segments, []).append(
            _Template(row, method_u, pattern, segments, literals))
    return by_segments


def _match(method: str, path: str, by_segments: dict[int, list]) -> tuple[str, int | None,
                                                                            dict | None]:
    best: list[tuple[tuple[int, int], _Template, dict]] = []
    for tpl in by_segments.get(len(path.split("/")), ()):
        if tpl.method != ANY_METHOD and tpl.method != method:
            continue
        found = tpl.pattern.fullmatch(path)
        if found is None:
            continue
        rank = (tpl.literals, int(tpl.method != ANY_METHOD))
        if not best or rank > best[0][0]:
            best = [(rank, tpl, found.groupdict())]
        elif rank == best[0][0]:
            best.append((rank, tpl, found.groupdict()))
    if not best:
        return UNMATCHED, None, None
    if len(best) > 1:
        return AMBIGUOUS, None, None
    _, tpl, variables = best[0]
    return MATCHED, tpl.row, variables


def _frames(data) -> tuple[pd.DataFrame, pd.DataFrame]:
    if (isinstance(data, (list, tuple)) and len(data) == 2
            and all(isinstance(f, pd.DataFrame) for f in data)):
        return data[0], data[1]
    raise OperationError(f"{KIND} cần đúng 2 bảng: [bảng dòng, bảng mẫu]", kind=KIND)


def _column(params: dict, name: str, frame: pd.DataFrame, side: str) -> str:
    col = params.get(name)
    if not isinstance(col, str) or not col.strip():
        raise OperationError(f"{KIND} cần '{name}' (tên cột của {side})", kind=KIND)
    if col not in frame.columns:
        raise OperationError(f"{KIND}: thiếu cột {col!r} ({name}) trong {side}", kind=KIND)
    return col


@register(KIND)
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    rows, catalog = _frames(data)
    if any(str(c).startswith(_LINEAGE_MARKER) for f in (rows, catalog) for c in f.columns):
        raise OperationError("input uses a reserved provenance marker column", kind=KIND)
    left_method = _column(params, "left_method", rows, "bảng dòng")
    left_path = _column(params, "left_path", rows, "bảng dòng")
    right_method = _column(params, "right_method", catalog, "bảng mẫu")
    right_template = _column(params, "right_template", catalog, "bảng mẫu")
    strip_query = params.get("strip_query", True)
    if not isinstance(strip_query, bool):
        raise OperationError(f"{KIND} 'strip_query' phải là true/false", kind=KIND)

    ignore_case = params.get("ignore_case", False)
    if not isinstance(ignore_case, bool):
        raise OperationError(f"{KIND} 'ignore_case' phải là true/false", kind=KIND)

    by_segments = _catalog(catalog, right_method, right_template, ignore_case=ignore_case)
    memo: dict[tuple[str, str], tuple[str, int | None, dict | None]] = {}
    statuses, indexes, variables = [], [], []
    for method, path in zip(rows[left_method], rows[left_path]):
        key = (_text(method).upper(), _norm_path(_text(path), strip_query=strip_query))
        if key not in memo:
            memo[key] = _match(key[0], key[1], by_segments)
        status, idx, found = memo[key]
        statuses.append(status)
        indexes.append(idx)
        variables.append(dict(found) if found is not None else None)

    status_col = _free_indicator_name([rows, catalog], _STATUS_BASE)
    vars_col = _free_indicator_name([rows, catalog], _VARS_BASE)
    left = _with_marker(rows, 0)
    left[_IDX] = pd.array(indexes, dtype="Int64")
    right = _with_marker(catalog, 1)
    right[_IDX] = pd.array(range(len(catalog)), dtype="Int64")
    result = left.merge(right, on=_IDX, how="left").drop(columns=[_IDX])
    result[status_col] = statuses
    result[vars_col] = variables
    return _joined_lineage(_keep_integer_columns(result, [rows, catalog]), [rows, catalog])
