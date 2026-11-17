"""Choices taken from a PACK TABLE — the ONE table-source module of the platform
(spec ams-w1-auto-access-monitor R-20, spec ams-inc-15-1-aegis R-24).

Harness components: **Context** (a picker lists the rows of a reference table a worker
pack shipped as DATA — ``workforce_seed.pack_tables``: role / group names, a roster;
never a person's contact data, enforced at install by ``pack_tables.person_like`` — so
the choice is grounded in the system's own masterdata instead of free text) and
**Validation** (a value outside the table's ``value`` column is refused by the doors
that enforce a list: chat slot filling, hand-off input check).

The source is ``x-agentos-options-from`` on a workflow input, an approval card's
``editable_inputs`` entry or a tool property::

    {"table": "<name>", "value": "<column>", "label": "<column>"}

Rows are read for a TENANT (tables are per tenant + name, so a workflow may read a
table another pack of that tenant installed — OQ-8), newest active version, through
the ONE reader ``workforce_seed.pack_tables.read_table`` (parameterised SQL, semver
ordering). Each row maps to ``Choice(str(row[value]), str(row[label] or row[value]))``;
duplicates, ``None`` and booleans are skipped.

Two entry points, one behaviour:

* :func:`table_choices` — LENIENT ``(choices, reason)``; never raises for a data
  problem (an approval card must still open).
* :func:`load_table_choices` — STRICT; raises :class:`OptionsSourceError` (malformed,
  ``reason="source_invalid"``) or :class:`TableSourceError` (not installed / rows of a bad
  shape, ``reason="table_unavailable"``) so the run form and chat handle it exactly like an
  MCP source failure; a DB / connection error propagates unchanged (transient — retried by
  the caller's own policy, never turned into a permanent refusal). Works with an
  already-open ``conn`` (no store needed).

Generic for every workflow; knows no use case (rules G0 / P1.2).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .mcp_options import OPTIONS_FROM_KEY, Choice, OptionsSourceError

#: The key that makes ``x-agentos-options-from`` a pack-table source (vs. a tool source).
TABLE_KEY = "table"
#: Machine reason of a malformed declaration (the same code an MCP source uses).
REASON_SOURCE_INVALID = "source_invalid"
#: Machine reason of a declared table that cannot be read (not installed, bad rows…).
REASON_TABLE_UNAVAILABLE = "table_unavailable"

_MALFORMED = "Nguồn danh sách chưa khai báo đủ (table, value, label)."


class TableSourceError(OptionsSourceError):
    """A well-formed table source whose rows cannot be read. ``reason`` is the machine
    code (:data:`REASON_TABLE_UNAVAILABLE`); the message is Vietnamese (shown)."""

    reason = REASON_TABLE_UNAVAILABLE


class _MalformedSource(OptionsSourceError):
    reason = REASON_SOURCE_INVALID


@dataclass(frozen=True)
class TableSource:
    """A parsed ``{"table", "value", "label"}`` declaration (hashable: a cache key)."""

    table: str
    value: str
    label: str


def is_table_source(raw: Any) -> bool:
    """``True`` when ``raw`` is a ``{"table": "<name>", ...}`` source (a pack table), as
    opposed to a tool source (``server``/``tool``) or a fixed list (``None``)."""
    return isinstance(raw, Mapping) and isinstance(raw.get(TABLE_KEY), str) and bool(
        raw.get(TABLE_KEY).strip())


def parse_table_source(raw: Any) -> TableSource:
    """The declared table source, or :class:`OptionsSourceError` (``reason`` =
    ``source_invalid``) naming what is missing: ``table``, ``value`` and ``label`` must
    each be a non-empty string."""
    if not isinstance(raw, Mapping):
        raise _MalformedSource(f"{OPTIONS_FROM_KEY} phải là một đối tượng.")
    missing = [k for k in (TABLE_KEY, "value", "label")
               if not isinstance(raw.get(k), str) or not raw.get(k).strip()]
    if missing:
        raise _MalformedSource(f"{OPTIONS_FROM_KEY} (bảng) thiếu {', '.join(missing)}.")
    return TableSource(table=raw[TABLE_KEY].strip(), value=raw["value"].strip(),
                       label=raw["label"].strip())


class _ConnReader:
    """The ``store._fetchall`` that ``read_table`` needs, over an already-open ``conn``
    (same body as ``Store._fetchall``) — so a caller holding only a connection reads
    through the ONE reader, not a second SQL path."""

    @staticmethod
    def _fetchall(conn: Any, sql: str, params: tuple = ()) -> list[Any]:
        cur = conn.cursor()
        cur.execute(sql, params)
        return cur.fetchall()


def _choices(rows: Iterable[Any], source: TableSource, query: str) -> list[Choice]:
    from services.runtime.intent.slot_values import fold

    needle = fold(query) if query else ""
    pairs: list[Choice] = []
    seen: set[str] = set()
    for row in rows or ():
        if not isinstance(row, Mapping) or source.value not in row:
            continue
        raw_value = row.get(source.value)
        if raw_value is None or isinstance(raw_value, bool):
            continue
        value = str(raw_value).strip()
        if not value or value in seen:
            continue
        raw_label = row.get(source.label)
        label = str(raw_label).strip() if raw_label not in (None, "") and not isinstance(
            raw_label, bool) else value
        if needle and needle not in fold(value) and needle not in fold(label):
            continue
        seen.add(value)
        pairs.append(Choice(value, label))
    return pairs


def _read_rows(store: Any, conn: Any, source: TableSource, tenant_id: str) -> list[Any]:
    """The rows of ``source.table`` for ``tenant_id`` — :class:`TableSourceError` when
    they cannot be read (same Vietnamese wording as the approval card)."""
    from services.runtime.workforce_seed.pack_tables import PackTableError, read_table

    try:
        table = read_table(store if store is not None else _ConnReader(), conn,
                           tenant_id, source.table)
    except PackTableError as exc:
        raise TableSourceError(f"Không tải được danh sách: {exc}") from exc
    except (KeyError, TypeError, ValueError) as exc:  # stored rows of a bad shape (data)
        raise TableSourceError(f"Không tải được danh sách: {type(exc).__name__}") from exc
    # A DB / connection error is NOT a data problem: it propagates, so a hand-off activity
    # retries it instead of refusing the value for good (non-retryable HandoffInputInvalid).
    rows = table.get("rows") if isinstance(table, Mapping) else None
    return list(rows or ())


def load_table_choices(conn: Any, raw: Any, *, tenant_id: str, query: str = "",
                       store: Any = None) -> list[Choice]:
    """STRICT choices of a table source over an open ``conn`` (``store`` optional: its
    ``_fetchall`` is used when given). Raises :class:`OptionsSourceError` subclasses
    carrying ``reason`` — never returns a silently empty list for a failure."""
    source = parse_table_source(raw)
    return _choices(_read_rows(store, conn, source, tenant_id), source, query)


def table_choices(store: Any, raw: Mapping[str, Any], *, tenant_id: str, query: str
                  ) -> tuple[list[Choice], str | None]:
    """LENIENT ``(choices, reason)`` for a pack-table source. ``reason`` is ``None`` on
    success; a Vietnamese sentence (no items) when the table cannot be read or the
    declaration is malformed. Never raises for a data problem — the card must still
    open."""
    try:
        source = parse_table_source(raw)
    except OptionsSourceError:
        return [], _MALFORMED
    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            rows = _read_rows(store, conn, source, tenant_id)
    except TableSourceError as exc:
        return [], str(exc)
    except Exception as exc:  # noqa: BLE001 - a connection problem is never a 500 here
        return [], f"Không tải được danh sách: {type(exc).__name__}"
    return _choices(rows, source, query), None


__all__ = ["REASON_SOURCE_INVALID", "REASON_TABLE_UNAVAILABLE", "TABLE_KEY", "TableSource",
           "TableSourceError", "is_table_source", "load_table_choices", "parse_table_source",
           "table_choices"]
