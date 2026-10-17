"""Live catalogue facts about both databases — the ETL never assumes a shape.

Everything the engine needs to know about a table it is about to read or write is
read from ``information_schema`` / ``pg_catalog`` at run time:

* which source columns actually exist (v2 grew by ``ALTER TABLE`` over years, so an
  "optional" column is genuinely optional);
* which destination columns are NOT NULL, GENERATED, json-typed, or carry a default
  the ETL may use to fill a NULL the source allows but v3 does not;
* the CHECK vocabulary of a status column, so a value v3 would reject is reported
  **before** the write rather than as an opaque constraint violation mid-batch.

Why not hard-code it: the destination schema is owned by ``migrations/`` and changes
without this module. A hard-coded copy would drift silently and the first symptom
would be a failed cutover at 2 a.m.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from dataclasses import dataclass

from services.runtime.etl_v2.errors import EtlError

#: Sentinel for a default the ETL must evaluate itself (``now()``).
NOW_DEFAULT = object()

_CAST = re.compile(r"::[a-zA-Z_ \"\.]+(\[\])?$")
_NOW_FUNCS = {"now()", "current_timestamp", "transaction_timestamp()", "localtimestamp"}
_JSON_TYPES = {"json", "jsonb"}


class SchemaError(EtlError):
    """A table/column the plan needs is missing or unusable. Fail loud."""


@dataclass(frozen=True)
class Column:
    """One destination column, as the database describes it."""

    name: str
    data_type: str
    not_null: bool
    generated: bool
    default_sql: str | None

    @property
    def is_json(self) -> bool:
        return self.data_type in _JSON_TYPES

    @property
    def is_serial(self) -> bool:
        return bool(self.default_sql and self.default_sql.startswith("nextval("))

    def default_value(self):
        """The default as a Python value, or ``None`` when it cannot be evaluated.

        Returns :data:`NOW_DEFAULT` for ``now()``-style defaults; the caller
        substitutes a single timestamp per run so one batch is internally consistent.
        """
        raw = (self.default_sql or "").strip()
        if not raw or raw.startswith("nextval("):
            return None
        if raw.lower() in _NOW_FUNCS:
            return NOW_DEFAULT
        body = _CAST.sub("", raw).strip()
        if body.startswith("'") and body.endswith("'") and len(body) >= 2:
            text = body[1:-1].replace("''", "'")
            if self.is_json:
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    return None
            return text
        low = body.lower()
        if low in ("true", "false"):
            return low == "true"
        try:
            return int(body)
        except ValueError:
            pass
        try:
            return float(body)
        except ValueError:
            return None


def table_columns(conn, table: str) -> dict[str, Column]:
    """Every column of ``table`` in the connection's search path schema.

    Restricted to the ``public`` schema on purpose: ``information_schema`` also has
    tables named ``domains``/``columns``, and an unqualified lookup would describe
    the catalogue view instead of the application table.
    """
    rows = conn.execute(
        """
        SELECT column_name, data_type, is_nullable, column_default, is_generated
          FROM information_schema.columns
         WHERE table_schema = 'public' AND table_name = %s
         ORDER BY ordinal_position
        """,
        (table,),
    ).fetchall()
    out: dict[str, Column] = {}
    for name, data_type, is_nullable, default_sql, is_generated in rows:
        out[name] = Column(
            name=name,
            data_type=data_type,
            not_null=(is_nullable == "NO"),
            generated=(is_generated == "ALWAYS"),
            default_sql=default_sql,
        )
    return out


def require_table(conn, table: str, *, side: str) -> dict[str, Column]:
    """Columns of ``table``, raising a cutover-actionable error when absent."""
    cols = table_columns(conn, table)
    if not cols:
        raise SchemaError(
            f"{side} table {table!r} does not exist. The ETL reads the v2 schema and "
            f"writes the v3 schema; check the DSN points at the database you think "
            f"it does (source = v2, destination = v3)."
        )
    return cols


def primary_key_columns(conn, table: str) -> tuple[str, ...]:
    """PK columns of ``table``, in index order.

    Used to order the source stream. Ordering is not cosmetic: ``kb_document``
    has a self-referencing ``supersedes_id``, and ascending-id order guarantees the
    referenced (older) row is already inserted when the referencing row arrives.
    """
    rows = conn.execute(
        """
        SELECT a.attname
          FROM pg_index i
          JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
         WHERE i.indrelid = %s::regclass AND i.indisprimary
         ORDER BY array_position(i.indkey, a.attnum)
        """,
        (table,),
    ).fetchall()
    return tuple(r[0] for r in rows)


def check_vocabulary(conn, table: str, column: str) -> frozenset[str] | None:
    """Values a CHECK constraint allows for ``table.column``, or ``None`` if free.

    Parsed from ``pg_get_constraintdef`` because that is the only place the
    vocabulary actually lives — v3 writes these as ``col = ANY (ARRAY[...])``.
    """
    rows = conn.execute(
        """
        SELECT pg_get_constraintdef(oid) FROM pg_constraint
         WHERE conrelid = %s::regclass AND contype = 'c'
        """,
        (table,),
    ).fetchall()
    allowed: set[str] = set()
    for (definition,) in rows:
        if column not in definition or "ARRAY[" not in definition:
            continue
        # Only the constraint that constrains THIS column, e.g.
        #   CHECK ((status = ANY (ARRAY['draft'::text, 'published'::text])))
        if not re.search(rf"\b{re.escape(column)}\s*=\s*ANY", definition):
            continue
        allowed.update(re.findall(r"'((?:[^']|'')*)'", definition))
    return frozenset(v.replace("''", "'") for v in allowed) or None


def foreign_keys(conn, table: str) -> dict[str, tuple[str, str]]:
    """Single-column FKs of ``table``: ``column → (parent table, parent column)``.

    Composite FKs are skipped: the plan has none, and guessing how to validate a
    partial tuple would be worse than letting the database speak.
    """
    rows = conn.execute(
        """
        SELECT a.attname, cl.relname, af.attname
          FROM pg_constraint c
          JOIN pg_class cl ON cl.oid = c.confrelid
          JOIN pg_attribute a  ON a.attrelid  = c.conrelid  AND a.attnum  = c.conkey[1]
          JOIN pg_attribute af ON af.attrelid = c.confrelid AND af.attnum = c.confkey[1]
         WHERE c.conrelid = %s::regclass AND c.contype = 'f'
               AND array_length(c.conkey, 1) = 1
        """,
        (table,),
    ).fetchall()
    return {column: (parent, parent_column) for column, parent, parent_column in rows}


def advance_serial(conn, table: str, column: str) -> int | None:
    """Move ``table.column``'s sequence past the highest migrated id.

    Ids are carried verbatim for the ``kb_*`` tables, which are ``BIGSERIAL``. Without
    this the sequence still sits at 1 and the first application insert after cutover
    collides with a migrated row — a failure that would surface as a user-visible
    error days later, not during the migration.
    """
    seq = conn.execute(
        "SELECT pg_get_serial_sequence(%s, %s)", (table, column)
    ).fetchone()[0]
    if not seq:
        return None
    row = conn.execute(
        f'SELECT setval(%s, GREATEST(COALESCE((SELECT MAX("{column}") FROM "{table}"), 1), 1))',
        (seq,),
    ).fetchone()
    return int(row[0]) if row else None


def role_facts(conn) -> dict[str, object]:
    """Who the ETL is connected as, and whether RLS can filter it.

    Recorded in the reconciliation report header: the ``kb_*`` tables carry
    tenant RLS policies keyed on ``current_setting('app.tenant')``. A role that is
    neither the owner nor BYPASSRLS would have its writes/reads filtered, which the
    row-count comparison catches — but the report should say so in one line instead
    of leaving the reader to guess.
    """
    row = conn.execute(
        """
        SELECT current_user,
               (SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user)
        """
    ).fetchone()
    return {"role": row[0], "bypasses_rls": bool(row[1])}


def utc_now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


__all__ = [
    "NOW_DEFAULT",
    "Column",
    "SchemaError",
    "advance_serial",
    "check_vocabulary",
    "foreign_keys",
    "primary_key_columns",
    "require_table",
    "role_facts",
    "table_columns",
    "utc_now",
]
