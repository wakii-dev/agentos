"""Catalog side of the CI→EKS mirror and of the prod relay: tables, columns, sequences.

Relay (prod-data-relay): the export records the SOURCE catalog in the bundle and the
import demands strict equality with the target (:func:`schema_mismatches`) — the
column intersection below is for the non-prod mirror only.

Mirror: read-only on both databases. The TARGET schema is authoritative (it comes from the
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


# ── relay (prod-data-relay R-2/R-6): the bundle carries the SOURCE catalog ─────────

def export_plan(src_tables, only: set[str] | None = None) -> MirrorPlan:
    """What the relay exports: every source table against ITSELF (all non-generated
    columns, binary unless an OID-bound type) — the same pairing rules, no target."""
    return build_plan(src_tables, src_tables, only)


def table_columns(table: Table) -> list[list[str]]:
    """``[[name, type], …]`` of the copied columns (attnum order; generated excluded)."""
    return [[c.name, c.type] for c in table.columns.values() if not c.generated]


#: ``format_type`` spellings whose ``::text`` can carry an object-store ref (R-4 of spec
#: prod-devops-alignment); arrays only of the string types.
_TEXT_LIKE = ("text", "character varying", "character", "bpchar", "json", "jsonb")
_TEXT_LIKE_ARRAY = ("text", "character varying", "character", "bpchar")


def is_text_like(type_: str) -> bool:
    """``text`` / ``varchar(n)`` / ``char(n)`` / ``json`` / ``jsonb`` / their string arrays."""
    array = type_.endswith("[]")
    base = (type_[:-2] if array else type_).split("(", 1)[0]
    return base in (_TEXT_LIKE_ARRAY if array else _TEXT_LIKE)


def text_like_columns(columns: list[list[str]]) -> list[list[str]]:
    """The ``[name, type]`` entries of :func:`table_columns` that :func:`is_text_like`."""
    return [[name, typ] for name, typ in columns if is_text_like(typ)]


def schema_mismatches(bundle: dict[str, list[list[str]]], dst_tables,
                      full: bool) -> list[str]:
    """Strict equality of the bundle catalog and the target (NO column intersection).

    ``bundle`` = ``{"schema.table": [[column, type], …]}``. Every difference names the
    table and the column. ``full`` (an export without ``--only``): a target table the
    bundle does not carry is a difference too (excluded tables aside)."""
    problems: list[str] = []
    by_label = {label(k): t for k, t in dst_tables.items()}
    for name, cols in sorted(bundle.items()):
        table = by_label.get(name)
        if table is None:
            problems.append(f"{name}: table missing on the target")
            continue
        want = {c: t for c, t in cols}
        have = {c: t for c, t in table_columns(table)}
        for col in want.keys() - have.keys():
            problems.append(f"{name}: column {col} ({want[col]}) missing on the target")
        for col in have.keys() - want.keys():
            problems.append(f"{name}: column {col} ({have[col]}) exists on the target only")
        for col in sorted(want.keys() & have.keys()):
            if want[col] != have[col]:
                problems.append(f"{name}: column {col} type differs — bundle {want[col]}, "
                                f"target {have[col]}")
    if full:
        for key in sorted(dst_tables):
            if label(key) not in bundle and not exclusion_reason(key):
                problems.append(f"{label(key)}: table exists on the target only")
    return sorted(problems)


LEDGER = ("public", "schema_migrations")


def ledger_version(conn) -> str | None:
    """The image tag of the latest gated migrate (``schema_migrations``) or ``None``."""
    if conn.execute("SELECT to_regclass('public.schema_migrations')").fetchone()[0] is None:
        return None
    row = conn.execute("SELECT version FROM public.schema_migrations "
                       "ORDER BY id DESC LIMIT 1").fetchone()
    return None if row is None else str(row[0])
