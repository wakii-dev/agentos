"""Object-store refs in a relay bundle (spec prod-devops-alignment R-4).

Rows carry ``minio://<bucket>/<key>`` / ``s3://<bucket>/<key>`` refs and the app reads
only ``AGENTOS_S3_BUCKET``. The export counts, per text-like column, the rows holding a
ref to the source bucket (``manifest.db.refs``); an import into another bucket rewrites
exactly those columns and must change exactly that many rows (see ``relay_import``).

Stdlib + ``psycopg.sql`` + the bundled modules only: this module runs inside the
extracted bundle on the prod jump too.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from psycopg import sql

import _mirror_catalog as cat
import _relay_bundle as rb
from mirror_config import ConfigError

#: S3 bucket naming rule: 3–63 chars, lowercase letters / digits / dot / hyphen.
BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
REF_SCHEMES = ("minio", "s3")


def check_bucket(name: str, what: str) -> str:
    if not isinstance(name, str) or not BUCKET_RE.match(name):
        raise rb.BundleError(f"{what} {name!r} is not a valid bucket name")
    return name


def ref_prefixes(bucket: str) -> tuple[str, ...]:
    """``("minio://<bucket>/", "s3://<bucket>/")`` — what a ref to ``bucket`` starts with."""
    return tuple(f"{scheme}://{bucket}/" for scheme in REF_SCHEMES)


def has_ref_sql(column: str, cast: str = "text") -> sql.Composed:
    """``<column>::<cast>`` contains one of :func:`ref_prefixes` — params: the prefixes.
    ``cast="jsonb::text"`` reads a ``json`` value normalised (``\\/`` is ``/``)."""
    text = sql.SQL("{}::" + cast).format(sql.Identifier(column))
    return sql.SQL("({})").format(sql.SQL(" OR ").join(
        sql.SQL("strpos({}, %s) > 0").format(text) for _ in REF_SCHEMES))


def bundle_bucket(manifest: dict) -> str | None:
    """The source bucket the bundle records (objects part and/or db ref counts)."""
    names = {b for b in ((manifest.get("objects") or {}).get("bucket"),
                         ((manifest.get("db") or {}).get("refs") or {}).get("bucket")) if b}
    if len(names) > 1:
        raise rb.BundleError(f"the bundle names two source buckets: {', '.join(sorted(names))}")
    return names.pop() if names else None


# ── export ───────────────────────────────────────────────────────────────────

def count_refs(conn, key, columns, bucket: str) -> dict[str, tuple[int, int]]:
    """``{column: (rows with a ref to bucket, rows naming bucket in another form)}`` for
    the text-like ``columns`` of one table — one scan, values never leave the server."""
    prefixes = ref_prefixes(bucket)
    parts, params = [], []
    for column, _ in columns:
        stripped = sql.SQL("{}::text").format(sql.Identifier(column))
        for _ in prefixes:
            stripped = sql.SQL("replace({}, %s, '')").format(stripped)
        parts += [sql.SQL("count(*) FILTER (WHERE {})").format(has_ref_sql(column)),
                  sql.SQL("count(*) FILTER (WHERE strpos({}, %s) > 0)").format(stripped)]
        params += [*prefixes, *prefixes, bucket]
    row = conn.execute(sql.SQL("SELECT {} FROM ONLY {}").format(
        sql.SQL(", ").join(parts), cat.ident(*key)), params).fetchone()
    return {c: (int(row[2 * i]), int(row[2 * i + 1])) for i, (c, _) in enumerate(columns)}


# ── import ───────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Rewrite:
    """Refs ``minio://<source>/`` / ``s3://<source>/`` become ``…://<target>/`` on the
    manifest-listed columns: ``{"schema.table": [{"column", "type", "rows"}, …]}``."""

    source: str
    target: str
    columns: dict[str, list[dict]] = field(default_factory=dict)

    @property
    def rows(self) -> int:
        return sum(r["rows"] for refs in self.columns.values() for r in refs)


def rewrite_columns(db: dict) -> dict[str, list[dict]]:
    """``db.refs.columns`` grouped per table — every entry must name a text-like column of
    a bundled table with its bundled type and a positive count (else the bundle is bad)."""
    tables = {t["table"]: {c: typ for c, typ in t["columns"]} for t in db["tables"]}
    out: dict[str, list[dict]] = {}
    for ref in (db.get("refs") or {}).get("columns") or []:
        name, column, typ, rows = (ref.get(k) for k in ("table", "column", "type", "rows"))
        if (tables.get(name, {}).get(column) != typ or not cat.is_text_like(str(typ))
                or type(rows) is not int or rows < 1):
            raise rb.BundleError(f"manifest refs entry {name}.{column} does not match a "
                                 "text-like column of the bundle")
        out.setdefault(name, []).append({"column": column, "type": typ, "rows": rows})
    return out


def _cast(typ: str) -> sql.SQL:
    """Back from ``text`` after the replace: JSON and arrays explicitly (no assignment
    cast); scalar strings by assignment, so a too-long ``varchar(n)`` fails loud."""
    if typ in ("json", "jsonb"):
        return sql.SQL("::" + typ)
    return sql.SQL("::text[]") if typ.endswith("[]") else sql.SQL("")


def rewrite_refs(conn, key, column: str, typ: str, source: str, target: str) -> int:
    """UPDATE the refs of one column from ``source`` to ``target``; the rows changed."""
    expr, params = sql.SQL("{}::text").format(sql.Identifier(column)), []
    for old, new in zip(ref_prefixes(source), ref_prefixes(target)):
        expr = sql.SQL("replace({}, %s, %s)").format(expr)
        params += [old, new]
    query = sql.SQL("UPDATE ONLY {} SET {} = ({}){} WHERE {}").format(
        cat.ident(*key), sql.Identifier(column), expr, _cast(typ), has_ref_sql(column))
    return int(conn.execute(query, [*params, *ref_prefixes(source)]).rowcount)


def remaining_refs(conn, key, column: str, bucket: str) -> int:
    query = sql.SQL("SELECT count(*) FROM ONLY {} WHERE {}").format(
        cat.ident(*key), has_ref_sql(column))
    return int(conn.execute(query, list(ref_prefixes(bucket))).fetchone()[0])


def scan_refs(conn, db: dict, rewrite: Rewrite | None) -> list[str]:
    """After an import into another bucket: EVERY column of every imported table, cast to
    text (not only the text-like ones the export counted — a domain, ``json[]``, a
    composite … can carry a ref too; ``json`` through ``jsonb``, so an escaped ``\\/``
    is seen), must hold no ref to the bundle's bucket. One scan
    per table; the problems name ``table.column`` and the rows. ``bytea`` cannot be read
    as text: those columns are not scanned and are listed in a NOTE when they hold rows."""
    if rewrite is None:
        print("refs scan: skipped (no --target-bucket, or it is the bundle's bucket — the "
              "refs the rows carry stay valid)")
        return []
    prefixes, problems, skipped = ref_prefixes(rewrite.source), [], []
    catalog = {cat.label(k): t for k, t in cat.load_tables(conn).items()}
    for name in sorted(t["table"] for t in db["tables"]):
        columns = list(catalog[name].columns.values()) if name in catalog else []
        binary = [c.name for c in columns if c.type in ("bytea", "bytea[]")]
        scanned = [c.name for c in columns if c.name not in binary]
        if not columns:
            continue
        json_cols = {c.name for c in columns if c.type == "json"}
        parts = [sql.SQL("count(*) FILTER (WHERE {})").format(
            has_ref_sql(c, "jsonb::text" if c in json_cols else "text")) for c in scanned]
        parts += [sql.SQL("count({})").format(sql.Identifier(c)) for c in binary]
        row = conn.execute(sql.SQL("SELECT {} FROM ONLY {}").format(
            sql.SQL(", ").join(parts), cat.ident(*name.split(".", 1))),
            [p for _ in scanned for p in prefixes]).fetchone()
        problems += [f"{name}.{c}: {n} row(s) still reference bucket {rewrite.source}"
                     for c, n in zip(scanned, row) if n]
        skipped += [f"{name}.{c}" for c, n in zip(binary, row[len(scanned):]) if n]
    print(f"refs scan: every non-bytea column of {len(db['tables'])} table(s) for "
          f"{' '.join(prefixes)} — {len(problems)} column(s) with refs left")
    if skipped:
        print(f"  NOTE bytea is not scanned ({len(skipped)} column(s) holding rows): "
              f"{', '.join(skipped)}")
    return problems


def scan_hosts(conn, db: dict, hosts: dict[str, str]) -> list[str]:
    """After the import: EVERY non-bytea column (cast to text) of every imported table that
    still names a source host (``{host: whole-token regex}``) — one scan per table, case
    insensitive. Report only (``NOTE``): history may legitimately name the source; the
    rows the transform rewrites are proven by its own checks. Returns the NOTE lines."""
    if not hosts:
        print("hosts scan: skipped (no --map-host / --source-only-host)")
        return []
    likes, regexes, notes = [f"%{h}%" for h in hosts], list(hosts.values()), []
    catalog = {cat.label(k): t for k, t in cat.load_tables(conn).items()}
    for name in sorted(t["table"] for t in db["tables"]):
        cols = [c.name for c in (catalog[name].columns.values() if name in catalog else ())
                if c.type not in ("bytea", "bytea[]")]
        if not cols:
            continue
        parts = [sql.SQL("count(*) FILTER (WHERE {c}::text ILIKE ANY(%s) AND {c}::text "
                         "~* ANY(%s))").format(c=sql.Identifier(c)) for c in cols]
        row = conn.execute(sql.SQL("SELECT {} FROM ONLY {}").format(
            sql.SQL(", ").join(parts), cat.ident(*name.split(".", 1))),
            [p for _ in cols for p in (likes, regexes)]).fetchone()
        notes += [f"{name}.{c}: {n} row(s)" for c, n in zip(cols, row) if n]
    print(f"hosts scan: every non-bytea column of {len(db['tables'])} table(s) for "
          f"{', '.join(hosts)} — {len(notes)} column(s) still name one (not rewritten: "
          "review each, history may name the source)")
    for line in notes:
        print(f"  NOTE host {line}")
    return notes


def check_target_bucket(args, manifest: dict) -> Rewrite | None:
    """``--target-bucket`` (the prod AGENTOS_S3_BUCKET) other than the bundle's bucket ⇒ a
    :class:`Rewrite` of the refs the export counted; same name or none given ⇒ ``None``.

    Rows carry ``minio://<bucket>/<key>`` refs and the app reads AGENTOS_S3_BUCKET only,
    so the rows imported in this run must name the target. Refused before any write: an
    invalid name, a bundle naming two buckets, a malformed refs entry, and a db import
    into another bucket from a bundle that carries no ref counts (exported without
    ``--source-bucket-env``)."""
    if not args.target_bucket:
        return None
    target = check_bucket(args.target_bucket, "--target-bucket")
    source = bundle_bucket(manifest)
    if source == target:
        return None
    db_here = args.db and "db" in set(manifest.get("parts") or [])
    if not db_here:
        return None if source is None else Rewrite(source, target)
    refs = (manifest.get("db") or {}).get("refs")
    if source is None or refs is None:
        raise ConfigError(f"--target-bucket {target!r}: the bundle carries no ref counts "
                          "(exported without --source-bucket-env), so its rows cannot be "
                          "pointed at another bucket — re-export with --source-bucket-env")
    return Rewrite(source, target, rewrite_columns(manifest["db"]))


def check_progress_bucket(progress: dict, tables: list[dict], bucket: str | None) -> None:
    """--skip-done: a table done earlier must point at the bucket this run points at."""
    for t in tables:
        entry = progress["tables"].get(t["table"], {})
        if entry.get("done") and entry.get("bucket") != bucket:
            raise ConfigError(f"{t['table']} was imported earlier with refs to "
                              f"{entry.get('bucket') or 'the bundle bucket'}, this run "
                              f"points them at {bucket or 'the bundle bucket'} — use the "
                              "same --target-bucket, or drop --skip-done")


def print_refs(db: dict, rewrite: Rewrite | None) -> None:
    """The rewrite this run does and the bundle's notes (visible, never blocking)."""
    refs = db.get("refs") or {}
    if rewrite:
        prefixes = " ".join(ref_prefixes(rewrite.source))
        print(f"refs: rewrite {prefixes} → bucket {rewrite.target} on "
              f"{sum(map(len, rewrite.columns.values()))} column(s), {rewrite.rows} row(s)")
        for name, cols in sorted(rewrite.columns.items()):
            for ref in cols:
                print(f"  REWRITE {name}.{ref['column']} ({ref['type']}): {ref['rows']} row(s)")
    for note in refs.get("notes") or []:
        print(f"  NOTE {note['table']}.{note['column']}: {note['rows']} row(s) name "
              f"{refs.get('bucket')!r} outside a minio:// / s3:// ref — not rewritten, review")
