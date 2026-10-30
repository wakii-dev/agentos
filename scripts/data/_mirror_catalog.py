"""Catalog side of the CI→EKS mirror: which tables, which columns, which sequences.

Read-only on both databases. The TARGET schema is authoritative (it comes from the
branch's own migrations on EKS); the source only contributes rows. A table is copied
with the column INTERSECTION; every difference is reported, never silently dropped:

* source-only column  → WARN (its data is NOT copied — the branch dropped/renamed it);
* target-only column  → WARN when nullable or defaulted (COPY fills NULL/default),
                        FAIL for that table when NOT NULL without a default;
* same name, other type / an OID-carrying type (composite, array of a user type)
                      → copied in TEXT format (binary COPY embeds type OIDs / layouts).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from psycopg import sql

#: Tables that are environment-local BY NATURE — the target keeps its own rows.
#: Everything else is a full clone (spec dev-env-eks R-10, B "option 2").
EXCLUDED: dict[tuple[str, str], str] = {
    ("public", "schema_migrations"): (
        "deploy ledger — which image migrated THIS database (services/runtime/migrations"
        "::record_version); copying CI's rows would make EKS claim CI's image history"
    ),
}
#: Leading-underscore tables are test-harness probes (_advlock_probe, _db_test).
EXCLUDED_PREFIX = "_"
EXCLUDED_PREFIX_REASON = "test-harness probe table (created by pytest, not by migrations)"

_COLUMNS_SQL = """
SELECT n.nspname, c.relname, a.attname, format_type(a.atttypid, a.atttypmod),
       a.attnotnull, a.atthasdef, a.attgenerated <> '' AS generated,
       (t.typtype = 'c' OR (t.typcategory = 'A' AND (et.oid >= 16384 OR et.typtype = 'c')))
         AS oid_bound
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
  JOIN pg_type t ON t.oid = a.atttypid
  LEFT JOIN pg_type et ON et.oid = t.typelem AND t.typcategory = 'A'
 WHERE c.relkind = 'r'
   AND n.nspname NOT IN ('pg_catalog', 'information_schema')
   AND n.nspname NOT LIKE 'pg\\_toast%' AND n.nspname NOT LIKE 'pg\\_temp%'
   AND NOT EXISTS (SELECT 1 FROM pg_depend d
                    WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid
                      AND d.deptype = 'e')
 ORDER BY 1, 2, a.attnum
"""

_INBOUND_FK_SQL = """
SELECT DISTINCT n.nspname, c.relname
  FROM pg_constraint k
  JOIN pg_class c ON c.oid = k.confrelid
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE k.contype = 'f' AND k.conrelid <> k.confrelid
"""

_SEQUENCES_SQL = """
SELECT n.nspname, s.relname, tn.nspname, t.relname, a.attname
  FROM pg_class s
  JOIN pg_namespace n ON n.oid = s.relnamespace
  LEFT JOIN pg_depend d ON d.classid = 'pg_class'::regclass AND d.objid = s.oid
       AND d.refclassid = 'pg_class'::regclass AND d.deptype IN ('a', 'i')
  LEFT JOIN pg_class t ON t.oid = d.refobjid
  LEFT JOIN pg_namespace tn ON tn.oid = t.relnamespace
  LEFT JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = d.refobjsubid
 WHERE s.relkind = 'S' AND n.nspname NOT IN ('pg_catalog', 'information_schema')
 ORDER BY 1, 2
"""

def ident(schema: str, name: str) -> sql.Composed:
    return sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier(name))

def label(key: tuple[str, str]) -> str:
    return f"{key[0]}.{key[1]}"

@dataclass(frozen=True)
class Column:
    name: str
    type: str
    notnull: bool
    has_default: bool
    generated: bool
    oid_bound: bool

@dataclass
class Table:
    schema: str
    name: str
    columns: dict[str, Column] = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str]:
        return (self.schema, self.name)

@dataclass
class TablePlan:
    """How one table is copied (or why it is not)."""

    key: tuple[str, str]
    columns: list[str] = field(default_factory=list)
    binary: bool = True
    warnings: list[str] = field(default_factory=list)
    error: str = ""

@dataclass(frozen=True)
class Sequence:
    schema: str
    name: str
    owner: tuple[str, str, str] | None  # (schema, table, column) when OWNED BY a column

    @property
    def key(self) -> tuple[str, str]:
        return (self.schema, self.name)

def load_tables(conn) -> dict[tuple[str, str], Table]:
    tables: dict[tuple[str, str], Table] = {}
    for schema, name, col, typ, notnull, hasdef, gen, oid_bound in conn.execute(
            _COLUMNS_SQL).fetchall():
        table = tables.setdefault((schema, name), Table(schema, name))
        table.columns[col] = Column(col, typ, notnull, hasdef, gen, oid_bound)
    return tables

def inbound_fk_tables(conn) -> set[tuple[str, str]]:
    """Tables referenced by a foreign key of ANOTHER table (cannot TRUNCATE ONLY)."""
    return {(s, t) for s, t in conn.execute(_INBOUND_FK_SQL).fetchall()}

def load_sequences(conn) -> dict[tuple[str, str], Sequence]:
    out: dict[tuple[str, str], Sequence] = {}
    for schema, name, tschema, tname, col in conn.execute(_SEQUENCES_SQL).fetchall():
        owner = (tschema, tname, col) if tname and col else None
        out[(schema, name)] = Sequence(schema, name, owner)
    return out

def exclusion_reason(key: tuple[str, str]) -> str:
    if key in EXCLUDED:
        return EXCLUDED[key]
    if key[1].startswith(EXCLUDED_PREFIX):
        return EXCLUDED_PREFIX_REASON
    return ""

def plan_table(src: Table, dst: Table) -> TablePlan:
    """Column intersection + every difference, in target column order."""
    plan = TablePlan(dst.key)
    for name, col in dst.columns.items():
        if col.generated:
            continue  # GENERATED ALWAYS AS (…) STORED — the target computes it
        if name in src.columns:
            plan.columns.append(name)
            s = src.columns[name]
            if s.type != col.type:
                plan.binary = False
                plan.warnings.append(f"type differs on {name}: source {s.type}, "
                                     f"target {col.type} (copied as TEXT)")
            elif col.oid_bound:
                plan.binary = False
        elif col.notnull and not col.has_default:
            plan.error = (f"NOT NULL target column {name} ({col.type}) has no default and "
                          "does not exist on the source — table NOT copied")
        else:
            plan.warnings.append(f"target-only column {name} filled with "
                                 f"{'its default' if col.has_default else 'NULL'}")
    for name in src.columns:
        if name not in dst.columns:
            plan.warnings.append(f"source-only column {name}: its data is NOT copied")
    if not plan.columns and not plan.error:
        plan.error = "no common column"
    return plan

@dataclass
class MirrorPlan:
    tables: list[TablePlan]
    excluded: dict[tuple[str, str], str]
    source_only: list[tuple[str, str]]
    target_only: list[tuple[str, str]]

def build_plan(src_tables, dst_tables, only: set[str] | None = None) -> MirrorPlan:
    """Pair source and target tables; ``only`` = ``schema.table`` labels to keep."""
    plans, excluded = [], {}
    for key in sorted(set(src_tables) & set(dst_tables)):
        if only is not None and label(key) not in only:
            continue
        reason = exclusion_reason(key)
        if reason:
            excluded[key] = reason
            continue
        plans.append(plan_table(src_tables[key], dst_tables[key]))
    source_only = sorted(k for k in set(src_tables) - set(dst_tables)
                         if only is None or label(k) in only)
    target_only = sorted(k for k in set(dst_tables) - set(src_tables)
                         if (only is None or label(k) in only) and not exclusion_reason(k))
    return MirrorPlan(plans, excluded, source_only, target_only)

def table_stats(conn, key: tuple[str, str]) -> tuple[int, int]:
    """(exact row count, total relation bytes incl. TOAST + indexes)."""
    rows = conn.execute(sql.SQL("SELECT count(*) FROM ONLY {}").format(ident(*key))).fetchone()[0]
    size = conn.execute("SELECT pg_total_relation_size(%s::regclass)",
                        (f'"{key[0]}"."{key[1]}"',)).fetchone()[0]
    return int(rows), int(size or 0)

def server_major(conn) -> int:
    return int(conn.execute("SHOW server_version_num").fetchone()[0]) // 10000
