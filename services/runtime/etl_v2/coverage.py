"""No silent drops (R-25): every v2 column and KB table is handled or explained.

The engine copies only the columns the plan maps. Before this module, a column v2
gained after the plan was written (``kb_document.allow_download``, the six v2-only
tables, …) was simply not read — no error, no report line. That is the silent loss at
a boundary rules §0 forbids, and the diff report (§f.2) found exactly that.

Now, BEFORE anything is written (dry run included):

* every column of every source table the selected plan reads must be mapped
  (``column_map`` / ``optional_column_map``) or listed in ``dropped_columns`` with a
  reason, on SOME entity reading that table (``agents`` feeds two entities);
* when a group in :data:`~services.runtime.etl_v2.plan_knowledge_v2.TABLE_COVERED_GROUPS`
  is selected, every source table matching ``kb_%`` / ``guard_%`` must be planned or
  listed in :data:`~services.runtime.etl_v2.plan_knowledge_v2.NOT_MIGRATED` with a reason.

Anything else raises :class:`CoverageError` naming every offender at once. The
explained lists go into the report (:func:`summary`) so a reviewer signs them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from services.runtime.etl_v2 import schema as sch
from services.runtime.etl_v2.errors import EtlError
from services.runtime.etl_v2.plan_knowledge_v2 import (
    NOT_MIGRATED,
    TABLE_COVERED_GROUPS,
    TABLE_PREFIXES,
)


class CoverageError(EtlError):
    """A source column or table the plan neither moves nor explains. Fail loud."""


@dataclass
class Coverage:
    """What the plan explicitly does NOT move — printed in the report."""

    dropped_columns: dict[str, str] = field(default_factory=dict)  # "table.col" → reason
    not_migrated: dict[str, dict[str, object]] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {
            "dropped_columns": dict(sorted(self.dropped_columns.items())),
            "not_migrated": dict(sorted(self.not_migrated.items())),
        }


def _source_tables(src_conn) -> list[str]:
    patterns = [p.replace("_", r"\_") + "%" for p in TABLE_PREFIXES]
    rows = src_conn.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' "
        "AND table_name LIKE ANY(%s) ORDER BY table_name",
        (patterns,),
    ).fetchall()
    return [r[0] for r in rows]


def handled_columns(specs) -> dict[str, dict[str, str]]:
    """``src_table`` → {column: how it is handled}, unioned over every entity."""
    out: dict[str, dict[str, str]] = {}
    for spec in specs:
        seen = out.setdefault(spec.src_table, {})
        for col in (*spec.column_map, *spec.optional_column_map):
            seen[col] = "mapped"
        for col, reason in spec.dropped_columns.items():
            seen.setdefault(col, "dropped: " + reason)
    return out


def check_source_coverage(src_conn, specs) -> Coverage:
    """Raise :class:`CoverageError` unless every source column/table is handled."""
    problems: list[str] = []
    coverage = Coverage()
    # A column is "handled" when ANY entity of the whole plan moves or explains it,
    # not only the selected ones: one v2 table can feed entities of several groups
    # (``agents`` → workers + skills), and a column another group moves is not a
    # silent drop. The tables checked are still only the ones this selection reads.
    from services.runtime.etl_v2.plan import PLAN
    read = {s.src_table for s in specs}
    for table, handled in handled_columns(PLAN).items():
        if table not in read:
            continue
        present = sch.table_columns(src_conn, table)
        if not present:
            continue  # absence is reported by the engine's preflight, with context
        unknown = sorted(c for c in present if c not in handled)
        if unknown:
            problems.append(
                f"source table {table!r} has column(s) {unknown} that the plan neither "
                f"maps nor lists in dropped_columns"
            )
        for col, how in handled.items():
            if col in present and how.startswith("dropped: "):
                coverage.dropped_columns[f"{table}.{col}"] = how[len("dropped: "):]

    if any(s.group in TABLE_COVERED_GROUPS for s in specs):
        planned = {s.src_table for s in specs}
        for table in _source_tables(src_conn):
            if table in planned:
                continue
            reason = NOT_MIGRATED.get(table)
            if reason is None:
                problems.append(
                    f"source table {table!r} is neither in the ETL plan nor in "
                    f"NOT_MIGRATED (plan_knowledge_v2.py)"
                )
                continue
            rows = src_conn.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
            coverage.not_migrated[table] = {"reason": reason, "source_rows": int(rows)}
    src_conn.rollback()
    if problems:
        raise CoverageError(
            "the ETL would silently drop v2 data — refusing to start (R-25):\n  - "
            + "\n  - ".join(problems)
            + "\nMap each one in the plan, or declare it in dropped_columns / "
            "NOT_MIGRATED with the reason a reviewer can sign."
        )
    return coverage


__all__ = ["Coverage", "CoverageError", "check_source_coverage", "handled_columns"]
