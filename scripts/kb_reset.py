#!/usr/bin/env python3
"""kb_reset.py — the controlled KB wipe of spec kb-doc-faq-lifecycle R-23 (B 2026-10-27).

A DEPLOY-TIME RESET TOOL, not a runtime path: it HARD-deletes (B's decision — the
documents are re-uploaded through the new lifecycle) every KB document, every FAQ and
every row derived from them, for every category except ``eval-faq-golden``, in both
tenants (or the ``--tenant`` ones), plus the MinIO originals of the deleted documents.
Runtime code keeps the soft-delete rule (rules §5.3); nothing imports this module.

What is deleted is DISCOVERED, never listed by hand:

* roots = ``kb_document`` rows of the selected tenants whose category is not golden,
  and ``kb_faq`` rows of those tenants whose source document is not golden;
* closure over the database's FOREIGN KEY graph (``information_schema``): every row
  that references a deleted row is deleted too (sections, chunks, citations, facts,
  tables, variants, revisions, feedback, audiences, sync state, …);
* the few links that carry NO foreign key are declared in :data:`SOFT_REFERENCES`
  (journal, applicability, conflicts, ingest jobs, display counters, shorthand
  provenance); ``test_kb_reset.py`` fails when a new ``*document_id`` / ``faq_id`` /
  ``subject_id`` column appears without an FK and without a declaration here.

A KEPT golden row that points at a deleted row through a nullable column is detached
(``NULL``), through a NOT NULL one the run refuses (nothing written). ``--apply`` runs
everything in ONE transaction: deletes in FK-safe order, a post-check that no soft
reference is left dangling, one ``audit_events`` row per tenant (``kb.reset.apply``),
COMMIT — then the MinIO objects are deleted; failures there are listed and exit 3.
A second run finds nothing and writes nothing.

USAGE
    .venv/bin/python scripts/kb_reset.py                      # dry run: counts only
    .venv/bin/python scripts/kb_reset.py --tenant fptshop     # one tenant (--department hr)
    .venv/bin/python scripts/kb_reset.py --apply --actor <who>  # wipe (one transaction)

The database is the app's (``services.api.config.get_db_url``, ``AGENTOS_DB_URL``).
Exit: 0 done / nothing to do · 1 config or DB error · 2 refused (target or conflict) ·
3 committed but some MinIO objects could not be deleted (listed).
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

GOLDEN_CATEGORY = "eval-faq-golden"
#: ``config_environments.classify_environment`` tiers where ``--apply`` may run (R-23:
#: local + CI at the deploy of this release); staging / production / unknown refuse.
RESET_ENVIRONMENTS = ("development", "ci")
UNCATEGORIZED = "(none)"  # --department (B 2026-10-28): owner departments + uncategorized
_DEPARTMENT_SCOPE = ("AND (%(deps)s::text[] IS NULL OR k.owner_department_slug = ANY(%(deps)s) "
                     f"OR ('{UNCATEGORIZED}' = ANY(%(deps)s) AND d.category_id IS NULL))")
ROOT_TABLES = ("kb_document", "kb_faq")
AUDIT_EVENT = "kb.reset.apply"
_IDS = "kb_reset_ids"
_MAX_ROUNDS = 25


@dataclass(frozen=True)
class SoftRef:
    """A link WITHOUT a foreign key. ``match``: ``id`` (bigint = parent id), ``text``
    (text = parent id), or a prefix such as ``document:`` (text = prefix || id).
    ``action``: ``delete`` the child row, or ``detach`` (set the column NULL)."""

    table: str
    column: str
    parent: str
    where: str = ""
    match: str = "id"
    action: str = "delete"


SOFT_REFERENCES: tuple[SoftRef, ...] = (
    SoftRef("kb_gate_log", "document_id", "kb_document"),
    *(SoftRef("kb_gate_log", "subject_id", parent, f"subject_kind = '{kind}'")
      for kind, parent in (("document", "kb_document"), ("faq", "kb_faq"),
                           ("fact", "kb_fact"))),
    *(SoftRef("kb_applicability", "subject_id", parent, f"subject_kind = '{kind}'")
      for kind, parent in (("document", "kb_document"), ("faq", "kb_faq"),
                           ("fact", "kb_fact"), ("table", "kb_table"))),
    *(SoftRef("kb_conflict", column, parent, match=f"{kind}:")
      for column in ("subject_a", "subject_b")
      for kind, parent in (("document", "kb_document"), ("faq", "kb_faq"),
                           ("fact", "kb_fact"))),
    SoftRef("kb_ingest_job", "document_id", "kb_document"),
    SoftRef("kb_category_suggestion", "document_id", "kb_document"),
    SoftRef("kb_display_seq", "scope_key", "kb_document", "scope = 'faq'", match="text"),
    # Shorthand is curated by HR: the document is only where it was first seen.
    SoftRef("kb_shorthand", "source_document_id", "kb_document", action="detach"),
)


class ResetRefused(RuntimeError):
    """A kept row cannot be separated from a deleted one, or the target is forbidden."""


@dataclass
class Plan:
    tenants: list[str]
    departments: list[str] = field(default_factory=lambda: ["(all)"])
    roots: list[dict[str, Any]] = field(default_factory=list)
    counts: dict[str, dict[str, int]] = field(default_factory=dict)
    detach: dict[str, int] = field(default_factory=dict)
    object_keys: list[str] = field(default_factory=list)
    golden: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(sum(v.values()) for v in self.counts.values())

    def as_dict(self) -> dict[str, Any]:
        return {"tenants": self.tenants, "departments": self.departments, "roots": self.roots,
                "counts": self.counts, "detach": self.detach, "objects": len(self.object_keys),
                "golden_kept": self.golden, "total_rows": self.total}


# ── schema discovery ─────────────────────────────────────────────────────────


def fk_edges(conn: Any) -> list[dict[str, Any]]:
    """Every single-column FOREIGN KEY between ``kb_*`` tables onto a parent's ``id``
    (child → parent). Keys onto a vocabulary column (``kb_attribute_registry.key``,
    ``kb_entity_type.type``) point at catalogues this tool never deletes."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT cl.relname AS child, ca.attname AS col, pl.relname AS parent, "
            "       NOT ca.attnotnull AS nullable "
            "FROM pg_constraint co JOIN pg_class cl ON cl.oid = co.conrelid "
            "JOIN pg_class pl ON pl.oid = co.confrelid "
            "JOIN pg_namespace n ON n.oid = cl.relnamespace "
            "JOIN pg_attribute ca ON ca.attrelid = co.conrelid AND ca.attnum = co.conkey[1] "
            "JOIN pg_attribute pa ON pa.attrelid = co.confrelid AND pa.attnum = co.confkey[1] "
            "WHERE co.contype = 'f' AND n.nspname = current_schema() AND pa.attname = 'id' "
            "  AND array_length(co.conkey, 1) = 1 "
            "  AND cl.relname LIKE 'kb\\_%%' AND pl.relname LIKE 'kb\\_%%' "
            "ORDER BY 3, 1, 2")
        return [dict(r) for r in cur.fetchall()]


def table_columns(conn: Any) -> dict[str, dict[str, str]]:
    """``{table: {column: data_type}}`` for every ``kb_*`` table; a NOT NULL column's
    type carries a trailing ``!``."""
    with conn.cursor() as cur:
        cur.execute("SELECT table_name, column_name, data_type, is_nullable FROM "
                    "information_schema.columns WHERE table_schema = current_schema() "
                    "AND table_name LIKE 'kb\\_%%'")
        out: dict[str, dict[str, str]] = {}
        for r in cur.fetchall():
            out.setdefault(r["table_name"], {})[r["column_name"]] = (
                r["data_type"] + ("" if r["is_nullable"] == "YES" else "!"))
    return out


def _tracked(columns: dict[str, dict[str, str]], table: str) -> bool:
    """Rows of ``table`` are tracked by id (``bigint``/``integer`` ``id``)."""
    return columns.get(table, {}).get("id") in ("bigint!", "integer!")


# ── SQL pieces (identifiers quoted by psycopg.sql, values parameterised) ──────


def _sql():
    from psycopg import sql

    return sql


def _match(ref: SoftRef):
    sql = _sql()
    ids = sql.SQL("SELECT id FROM {} WHERE tbl = {}").format(
        sql.Identifier(_IDS), sql.Literal(ref.parent))
    col = sql.Identifier(ref.column)
    if ref.match == "id":
        cond = sql.SQL("{} IN ({})").format(col, ids)
    elif ref.match == "text":
        cond = sql.SQL("{} IN (SELECT id::text FROM {} WHERE tbl = {})").format(
            col, sql.Identifier(_IDS), sql.Literal(ref.parent))
    else:
        cond = sql.SQL("{} IN (SELECT {} || id::text FROM {} WHERE tbl = {})").format(
            col, sql.Literal(ref.match), sql.Identifier(_IDS), sql.Literal(ref.parent))
    return cond if not ref.where else sql.SQL("({}) AND ({})").format(cond, sql.SQL(ref.where))


def _links(edges: list[dict[str, Any]], columns: dict[str, dict[str, str]]) -> list[SoftRef]:
    """FK edges + soft references, as one list — only links onto a TRACKED parent (an
    untracked one, e.g. a text-keyed conversation, never has a row in the plan)."""
    return [link for link in [SoftRef(e["child"], e["col"], e["parent"]) for e in edges]
            + list(SOFT_REFERENCES)
            if link.table in columns and _tracked(columns, link.parent)]


def _exec(conn: Any, query: Any, params: Any = None) -> int:
    with conn.cursor() as cur:
        cur.execute(query, params)
        return int(cur.rowcount or 0)


def _seed_roots(conn: Any, tenants: list[str] | None, departments: list[str] | None) -> None:
    _exec(conn, f"CREATE TEMP TABLE {_IDS} (tbl TEXT NOT NULL, id BIGINT NOT NULL, "
                "PRIMARY KEY (tbl, id)) ON COMMIT DROP")
    params = {"tenants": tenants, "golden": GOLDEN_CATEGORY, "deps": departments}
    _exec(conn, f"INSERT INTO {_IDS} SELECT 'kb_document', d.id FROM kb_document d "
                "JOIN kb_collection c ON c.id = d.collection_id "
                "LEFT JOIN kb_category k ON k.id = d.category_id "
                "WHERE (%(tenants)s::text[] IS NULL OR c.tenant_id = ANY(%(tenants)s)) "
                "AND coalesce(k.slug, '') <> %(golden)s " + _DEPARTMENT_SCOPE, params)
    _exec(conn, f"INSERT INTO {_IDS} SELECT 'kb_faq', f.id FROM kb_faq f "
                "LEFT JOIN kb_document d ON d.id = f.source_document_id "
                "LEFT JOIN kb_category k ON k.id = d.category_id "
                "WHERE (%(tenants)s::text[] IS NULL OR f.tenant_id = ANY(%(tenants)s)) "
                "AND coalesce(k.slug, '') <> %(golden)s " + _DEPARTMENT_SCOPE, params)


def _close(conn: Any, links: list[SoftRef], columns: dict[str, dict[str, str]]) -> None:
    """Add every tracked row that references a planned row, until nothing changes."""
    sql = _sql()
    for _round in range(_MAX_ROUNDS):
        added = 0
        for link in links:
            if link.action != "delete" or link.table in ROOT_TABLES \
                    or not _tracked(columns, link.table):
                continue
            added += _exec(conn, sql.SQL(
                "INSERT INTO {ids} SELECT {tbl}, c.id FROM {table} c WHERE {cond} "
                "ON CONFLICT DO NOTHING").format(
                    ids=sql.Identifier(_IDS), tbl=sql.Literal(link.table),
                    table=sql.Identifier(link.table), cond=_match(link)))
        if not added:
            return
    raise ResetRefused(f"the reference closure did not settle in {_MAX_ROUNDS} rounds")


def _kept_refs(link: SoftRef):
    sql = _sql()
    return sql.SQL("{cond} AND {table}.id NOT IN (SELECT id FROM {ids} WHERE tbl = {tbl})"
                   ).format(cond=_match(link), table=sql.Identifier(link.table),
                            ids=sql.Identifier(_IDS), tbl=sql.Literal(link.table))


def _count(conn: Any, table: str, where: Any, columns: dict[str, dict[str, str]]) -> dict:
    sql = _sql()
    tenant = (sql.SQL("coalesce(tenant_id, '(shared)')") if "tenant_id" in columns[table]
              else sql.SQL("'(n/a)'"))
    with conn.cursor() as cur:
        cur.execute(sql.SQL("SELECT {t} AS tenant, count(*) AS n FROM {table} WHERE {w} "
                            "GROUP BY 1").format(t=tenant, table=sql.Identifier(table),
                                                 w=where))
        return {str(r["tenant"]): int(r["n"]) for r in cur.fetchall()}


def _leaf_where(table: str, links: list[SoftRef], columns: dict[str, dict[str, str]]):
    """Rows of an UNTRACKED table (no integer id) to delete: any delete-link matches."""
    sql = _sql()
    conds = [_match(link) for link in links if link.table == table and link.action == "delete"]
    return sql.SQL(" OR ").join(sql.SQL("({})").format(c) for c in conds) if conds else None


def build(conn: Any, tenants: list[str] | None = None,
          departments: list[str] | None = None) -> Plan:
    """Plan the reset inside the caller's transaction (creates a temp table)."""
    sql = _sql()
    columns = table_columns(conn)
    links = _links(fk_edges(conn), columns)
    _seed_roots(conn, tenants, departments)
    _close(conn, links, columns)
    plan = Plan(tenants=sorted(tenants) if tenants else ["(all)"],
                departments=sorted(departments) if departments else ["(all)"])
    for table in sorted({link.table for link in links} | set(ROOT_TABLES)):
        if _tracked(columns, table):
            where = sql.SQL("id IN (SELECT id FROM {} WHERE tbl = {})").format(
                sql.Identifier(_IDS), sql.Literal(table))
        else:
            where = _leaf_where(table, links, columns)
        found = _count(conn, table, where, columns) if where is not None else {}
        if found:
            plan.counts[table] = found
    # Rows that STAY but point at a deleted row: the root tables' own links (a golden
    # document superseding a deleted one) and the ``detach`` soft references. The
    # closure already took every other referencing row of a tracked table.
    for link in links:
        if link.table not in ROOT_TABLES and link.action != "detach":
            continue
        n = sum(_count(conn, link.table, _kept_refs(link), columns).values())
        if not n:
            continue
        if columns[link.table][link.column].endswith("!"):
            raise ResetRefused(f"{n} kept {link.table} row(s) need {link.column} → a "
                               f"deleted {link.parent}; refusing (nothing written)")
        key = f"{link.table}.{link.column}"
        plan.detach[key] = plan.detach.get(key, 0) + n
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.tenant_id, coalesce(k.slug, '(none)') AS category, "
            "       count(DISTINCT d.id) AS documents, count(f.id) AS faqs "
            f"FROM {_IDS} r JOIN kb_document d ON r.tbl = 'kb_document' AND d.id = r.id "
            "JOIN kb_collection c ON c.id = d.collection_id "
            "LEFT JOIN kb_category k ON k.id = d.category_id "
            "LEFT JOIN kb_faq f ON f.source_document_id = d.id GROUP BY 1, 2 ORDER BY 1, 2")
        plan.roots = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT DISTINCT key FROM (SELECT d.object_key AS key FROM kb_document d "
            f"JOIN {_IDS} r ON r.tbl = 'kb_document' AND r.id = d.id "
            "UNION SELECT j.object_key FROM kb_ingest_job j "
            f"JOIN {_IDS} r ON r.tbl = 'kb_document' AND r.id = j.document_id) k "
            "WHERE coalesce(key, '') <> '' ORDER BY 1")
        plan.object_keys = [str(r["key"]) for r in cur.fetchall()]
        cur.execute("SELECT count(DISTINCT d.id) AS documents, count(f.id) AS faqs "
                    "FROM kb_document d JOIN kb_category k ON k.id = d.category_id "
                    "LEFT JOIN kb_faq f ON f.source_document_id = d.id "
                    "WHERE k.slug = %s", (GOLDEN_CATEGORY,))
        plan.golden = {k: int(v) for k, v in dict(cur.fetchone()).items()}
    return plan


def _delete_order(tables: Iterable[str], edges: list[dict[str, Any]]) -> list[str]:
    """Children before parents (Kahn on the FK graph; self references ignored)."""
    pending = set(tables)
    parents = {t: {e["parent"] for e in edges if e["child"] == t and e["parent"] in pending
                   and e["parent"] != t} for t in pending}
    order: list[str] = []
    while pending:
        ready = sorted(t for t in pending
                       if not any(t in parents[c] for c in pending if c != t))
        if not ready:
            raise ResetRefused(f"FK cycle between {sorted(pending)}")
        order += ready
        pending -= set(ready)
    return order


def orphans(conn: Any) -> dict[str, int]:
    """Soft references left pointing at a row that no longer exists (post-check)."""
    sql = _sql()
    columns = table_columns(conn)
    found: dict[str, int] = {}
    for ref in SOFT_REFERENCES:
        if ref.table not in columns or ref.parent not in columns:
            continue
        column = sql.Identifier(ref.column)
        if ref.match == "id":
            target = sql.SQL("{}").format(column)
        elif ref.match == "text":
            target = sql.SQL("CASE WHEN {c} ~ '^[0-9]+$' THEN {c}::bigint END").format(c=column)
        else:
            target = sql.SQL("CASE WHEN {c} LIKE {p} THEN substr({c}, {n})::bigint END").format(
                c=column, p=sql.Literal(ref.match + "%"), n=sql.Literal(len(ref.match) + 1))
        where = sql.SQL(" AND ({})").format(sql.SQL(ref.where)) if ref.where else sql.SQL("")
        with conn.cursor() as cur:
            cur.execute(sql.SQL(
                "SELECT count(*) AS n FROM {t} c WHERE {x} IS NOT NULL{w} AND NOT EXISTS "
                "(SELECT 1 FROM {p} WHERE id = {x})").format(
                    t=sql.Identifier(ref.table), x=target, w=where,
                    p=sql.Identifier(ref.parent)))
            n = int(cur.fetchone()["n"])
        if n:
            found[f"{ref.table}.{ref.column}→{ref.parent}"] = n
    return found


def apply(conn: Any, plan: Plan, *, actor: str) -> None:
    """Delete the planned rows (same transaction as :func:`build`), check, audit."""
    from psycopg.types.json import Jsonb

    sql = _sql()
    columns = table_columns(conn)
    edges = fk_edges(conn)
    links = _links(edges, columns)
    before = orphans(conn)
    for name in plan.detach:
        table, column = name.split(".")
        for link in (x for x in links if (x.table, x.column) == (table, column)):
            _exec(conn, sql.SQL("UPDATE {t} SET {c} = NULL WHERE {w}").format(
                t=sql.Identifier(table), c=sql.Identifier(column), w=_kept_refs(link)))
    for table in _delete_order(plan.counts, edges):
        where = (sql.SQL("id IN (SELECT id FROM {} WHERE tbl = {})").format(
            sql.Identifier(_IDS), sql.Literal(table)) if _tracked(columns, table)
                 else _leaf_where(table, links, columns))
        _exec(conn, sql.SQL("DELETE FROM {} WHERE {}").format(sql.Identifier(table), where))
    # Fail loud: the reset must not leave ONE new dangling soft reference (FK links are
    # the database's own guarantee). Pre-existing ones are not this run's to judge.
    left = {k: n for k, n in orphans(conn).items() if n > before.get(k, 0)}
    if left:
        raise ResetRefused(f"dangling references after the reset: {left} (rolled back)")
    tenants = sorted({str(r["tenant_id"]) for r in plan.roots} | {
        t for counts in plan.counts.values() for t in counts if not t.startswith("(")})
    for tenant in tenants:
        _exec(conn, "INSERT INTO audit_events (run_id, actor, event_type, payload_json, "
                    "created_at, tenant_id) VALUES (NULL, %s, %s, %s, NOW(), %s)",
              (actor, AUDIT_EVENT, Jsonb({**plan.as_dict(), "tenant": tenant}), tenant))


def delete_objects(keys: list[str], *, deleter: Callable[[str], None] | None = None
                   ) -> list[tuple[str, str]]:
    """Delete the originals AFTER the commit; returns ``(key, error)`` per failure."""
    if deleter is None:
        from services.api.config import settings
        from services.infra.s3_client import get_s3_client

        client = get_s3_client()

        def deleter(key: str) -> None:
            client.delete_object(Bucket=settings.s3_bucket, Key=key)
    failed: list[tuple[str, str]] = []
    for key in keys:
        try:
            deleter(key)
        except Exception as exc:  # noqa: BLE001 - every failure is reported, none hidden
            failed.append((key, f"{type(exc).__name__}: {exc}"))
    return failed


def run(conn: Any, *, tenants: list[str] | None, do_apply: bool, actor: str,
        deleter: Callable[[str], None] | None = None,
        departments: list[str] | None = None) -> tuple[Plan, list[tuple[str, str]]]:
    """Plan (and with ``do_apply`` execute) one reset on ``conn``. Dry run rolls back."""
    try:
        plan = build(conn, tenants, departments)
        if not do_apply or plan.total == 0:
            conn.rollback()
            return plan, []
        apply(conn, plan, actor=actor)
        conn.commit()
    except Exception:  # guardrail-ignore: undo the half-done reset, then re-raise as-is
        conn.rollback()
        raise
    return plan, delete_objects(plan.object_keys, deleter=deleter)


def _print(plan: Plan, *, applied: bool, failed: list[tuple[str, str]]) -> None:
    mode = "ĐÃ XOÁ" if applied else "CHẠY THỬ (chưa xoá gì)"
    print(f"[kb_reset] {mode} · tenant: {', '.join(plan.tenants)} · phòng ban: "
          f"{', '.join(plan.departments)} · giữ {GOLDEN_CATEGORY}: {plan.golden}")
    for root in plan.roots:
        print(f"  văn bản  {root['tenant_id']:<12} {root['category']:<28} "
              f"{root['documents']:>6} văn bản · {root['faqs']:>6} FAQ")
    for table, counts in sorted(plan.counts.items()):
        print(f"  bảng     {table:<28} " + " · ".join(f"{t}={n}" for t, n in counts.items()))
    for name, n in plan.detach.items():
        print(f"  tách     {name:<28} {n} dòng giữ lại (đặt NULL)")
    print(f"  MinIO    {len(plan.object_keys)} object · tổng {plan.total} dòng")
    for key, error in failed:
        print(f"  ✗ không xoá được object {key}: {error}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kb_reset", description=__doc__.splitlines()[0])
    parser.add_argument("--tenant", action="append", default=[],
                        help="giới hạn theo tenant (lặp lại được); mặc định mọi tenant")
    parser.add_argument("--department", action="append", default=[], help="chỉ phòng ban này")
    parser.add_argument("--uncategorized", action="append_const", dest="department",
                        const=UNCATEGORIZED, help="+ văn bản chưa có danh mục")
    parser.add_argument("--apply", action="store_true",
                        help="XOÁ thật trong một transaction (mặc định chỉ chạy thử)")
    parser.add_argument("--actor", default="kb_reset", help="tên người chạy, ghi vào audit")
    parser.add_argument("--json", action="store_true", help="in kế hoạch dạng JSON")
    args = parser.parse_args(argv)

    from services.api.config import get_db_url

    url = get_db_url()
    if not url or not url.startswith(("postgresql://", "postgres://")):
        print("[kb_reset] AGENTOS_DB_URL phải là postgresql:// (PG-only)", file=sys.stderr)
        return 1
    if "agentops" in url:
        print("[kb_reset] từ chối: đích là hệ v2 (agentops)", file=sys.stderr)
        return 2
    from services.api.config_environments import classify_environment

    tier = classify_environment()   # AGENTOS_ENVIRONMENT (unset = local development)
    if args.apply and tier not in RESET_ENVIRONMENTS:
        print(f"[kb_reset] từ chối --apply: môi trường {tier!r} — chỉ local / ci "
              "(R-23); chạy thử vẫn được", file=sys.stderr)
        return 2
    import psycopg
    from psycopg.rows import dict_row

    try:
        with psycopg.connect(url, row_factory=dict_row) as conn:
            plan, failed = run(conn, tenants=args.tenant or None, do_apply=args.apply,
                               actor=args.actor, departments=args.department or None)
    except ResetRefused as exc:
        print(f"[kb_reset] từ chối: {exc}", file=sys.stderr)
        return 2
    except psycopg.Error as exc:
        print(f"[kb_reset] lỗi DB: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({**plan.as_dict(), "applied": args.apply,
                          "object_failures": failed}, ensure_ascii=False, default=str))
    else:
        _print(plan, applied=args.apply and plan.total > 0, failed=failed)
    return 3 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
