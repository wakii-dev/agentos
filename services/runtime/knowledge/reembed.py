"""Re-embed every KB vector with the currently configured embedding model.

Run after switching ``AGENTOS_EMBEDDING_BACKEND`` / ``_MODEL`` / revision / dim, or
after the query/passage prefix contract changes. Ported from v2 ``frt-aix-bo`` @
``a51e47ba`` (vector pairs, breadcrumb context) and extended by spec ``kb-v2-port``
T-8 (R-6, R-28): ``--check`` is a read-only model/dimension drift report and
``--target`` rebuilds into a NEW column for a dimension change (spec §Design-3 path B).

Each vector home has its OWN prefix contract and must be rebuilt with the same
``kind`` and the same text the live write path uses, or every similarity score is
silently depressed:

    table              text column  → vector column     kind     written by
    kb_chunk           doc_title + section_path + text → embedding  passage  ingest.py
    kb_faq             question     → embedding         query    faq_store.embed_question
    kb_intent_example  text         → embedding         query    intent_seed.bootstrap
    kb_intent_example  text_folded  → embedding_folded  query    intent_seed.bootstrap
    kb_faq_variant     text         → embedding         query    FAQ variant backfill

The pairs live in :data:`TABLES` and nowhere else. ``kb_chunk`` is embedded as
``section_path`` + newline + body through the ONE composer
``chunk_pack.chunk_embedding_text`` (never a second concatenation rule here).

Every eligible (= served) row is rebuilt — including rows whose vector is NULL, because
a dim change resizes a column ``USING NULL``. ``kb_faq`` rows REJECTED by the publish
gate are excluded: they carry ``embedding = NULL`` on purpose (``find_faq`` requires
``embedding IS NOT NULL``) and a vector here would make them servable. Rows the ETL
soft-retired (``status = 'archived'``) are never served, so they are neither sampled
nor counted as missing nor rebuilt.

Usage (inside the api/worker pod, with the embedding backend configured)::

    python -m services.runtime.knowledge.reembed --check                 # read-only
    python -m services.runtime.knowledge.reembed                         # rebuild in place
    python -m services.runtime.knowledge.reembed --table kb_faq --after-id 5000
    python -m services.runtime.knowledge.reembed --target embedding_v2   # new column
    python -m services.runtime.knowledge.reembed --check --target embedding_v2

``--check`` reports, per vector column: its declared width vs ``AGENTOS_EMBEDDING_DIM``,
the eligible rows still NULL, and the min cosine between stored vectors and a fresh
re-embed of a random sample (≥ 0.999 = the store matches the configured model +
prefix). It writes nothing and exits 1 on any drift.

``--target <col>`` writes ``<col>`` instead of ``embedding`` (``embedding_folded`` →
``<col>_folded``). The target columns must already exist (an idempotent migration adds
them) and be exactly ``vector(AGENTOS_EMBEDDING_DIM)``, checked before any write.

Idempotent and resumable: each batch commits on its own; ``--target`` rebuilds only
rows whose target vector is still NULL (a re-run resumes where it stopped, a finished
run writes 0); an in-place rebuild resumes with ``--after-id`` (the last committed id
is logged per batch and printed in the report).
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from dataclasses import dataclass
from typing import Any

from .embedding import EmbedKind
from .kb_acl_predicates import row_active

logger = logging.getLogger(__name__)

#: Cosine at or above which a stored vector "matches" a fresh one (R-6 / R-28).
DRIFT_MIN_COS = 0.999
#: The live vector column every :class:`VectorPair` is named after.
LIVE_COLUMN = "embedding"
_TARGET_RE = re.compile(r"^embedding(_[a-z0-9]+)+$")
_VECTOR_TYPE_RE = re.compile(r"^vector\((\d+)\)$")


@dataclass(frozen=True)
class VectorPair:
    """ONE ``text column → vector column`` binding inside a table."""

    text_col: str
    vector_col: str
    #: Column holding the row's retrieval context, prepended to the text before
    #: embedding (``kb_chunk`` is embedded as ``section_path`` + body). Empty ⇒ the
    #: text column IS the embedded text.
    context_col: str = ""
    #: Column holding the row's document title, leading the context (#2967 B10:
    #: ``kb_chunk.doc_title``). Empty ⇒ no title in the embedded text.
    title_col: str = ""


@dataclass(frozen=True)
class VectorTable:
    name: str
    kind: EmbedKind
    pairs: tuple[VectorPair, ...]
    eligible: str = "TRUE"  # SQL predicate of rows that should carry a vector

    @property
    def text_col(self) -> str:
        """The PRIMARY pair's text column."""
        return self.pairs[0].text_col

    @property
    def context_col(self) -> str:
        """The PRIMARY pair's context column (v2 port, T-12)."""
        return self.pairs[0].context_col


# Table/column names are module constants (never user input) — safe to format into SQL.
# ``eligible`` = the rows that are SERVED and therefore must carry a matching vector: a
# rejected FAQ is NULL on purpose, and a row the ETL soft-retired (``archived``,
# AD-S4-3/AD-S4-5) is never served — its vector is neither checked nor rebuilt. The
# verifier (``etl_v2.verify.check_vectors``) counts NULLs through this same rule.
TABLES: tuple[VectorTable, ...] = (
    VectorTable("kb_chunk", "passage",
                (VectorPair("text", "embedding", context_col="section_path",
                            title_col="doc_title"),),
                eligible=row_active("kb_chunk")),
    VectorTable("kb_faq", "query", (VectorPair("question", "embedding"),),
                eligible="status NOT IN ('rejected', 'archived')"),
    VectorTable("kb_intent_example", "query",
                (VectorPair("text", "embedding"),
                 VectorPair("text_folded", "embedding_folded")),
                eligible=row_active("kb_intent_example")),
    VectorTable("kb_faq_variant", "query", (VectorPair("text", "embedding"),),
                eligible=row_active("kb_faq_variant")),
)
_BY_NAME = {t.name: t for t in TABLES}


class ReembedTargetError(ValueError):
    """``--target`` names a column that is malformed, missing or of the wrong width."""


def target_column(pair: VectorPair, target: str | None) -> str:
    """The column ``pair`` is written to: its live column, or the ``--target`` twin
    (``embedding`` → ``<target>``, ``embedding_folded`` → ``<target>_folded``)."""
    if not target or target == LIVE_COLUMN:
        return pair.vector_col
    if not _TARGET_RE.match(target):
        raise ReembedTargetError(
            f"--target {target!r} must look like 'embedding_<suffix>' ([a-z0-9_])")
    return target + pair.vector_col[len(LIVE_COLUMN):]


def column_dims(conn: Any, table: str) -> dict[str, int | None]:
    """``{column: declared vector width}`` for every ``vector`` column of ``table``
    (``None`` for an unsized ``vector``)."""
    rows = conn.execute(
        "SELECT a.attname AS col, format_type(a.atttypid, a.atttypmod) AS typ "
        "FROM pg_attribute a WHERE a.attrelid = to_regclass(%s) AND a.attnum > 0 "
        "AND NOT a.attisdropped AND format_type(a.atttypid, a.atttypmod) LIKE 'vector%%'",
        (table,),
    ).fetchall()
    out: dict[str, int | None] = {}
    for r in rows:
        m = _VECTOR_TYPE_RE.match(str(_get(r, "typ", 1)))
        out[str(_get(r, "col", 0))] = int(m.group(1)) if m else None
    return out


def validate_target(conn: Any, tables: list[VectorTable], target: str | None,
                    dim: int) -> None:
    """Fail loud BEFORE any write when a target column is absent or not ``vector(dim)``."""
    problems: list[str] = []
    for table in tables:
        dims = column_dims(conn, table.name)
        for pair in table.pairs:
            col = target_column(pair, target)
            if col not in dims:
                problems.append(f"{table.name}.{col} does not exist")
            elif dims[col] != dim:
                problems.append(f"{table.name}.{col} is vector({dims[col]}), "
                                f"AGENTOS_EMBEDDING_DIM={dim}")
    if problems:
        raise ReembedTargetError("; ".join(problems))


def _select_text(table: VectorTable) -> str:
    """The ``t<i>``/``ctx<i>`` select list for every pair of ``table``."""
    parts: list[str] = []
    for i, pair in enumerate(table.pairs):
        parts.append(f"{pair.text_col} AS t{i}")
        if pair.context_col:
            parts.append(f"{pair.context_col} AS ctx{i}")
        if pair.title_col:
            parts.append(f"{pair.title_col} AS ti{i}")
    return ", ".join(parts)


def _embed_source(pair: VectorPair, row: Any, idx: int = 0) -> str:
    """The text ``pair`` must be embedded as — breadcrumb included, through the ONE
    composer the ingest path uses."""
    from .chunk_pack import chunk_embedding_text

    body = str(_get(row, f"t{idx}", 1 + idx) or "")
    if not pair.context_col:
        return body
    title = str(_get(row, f"ti{idx}", 3 + idx) or "") if pair.title_col else ""
    return chunk_embedding_text(str(_get(row, f"ctx{idx}", 2 + idx) or ""), body, title)


def _cos(a: list[float], b: list[float]) -> float:
    # Both sides are L2-normalised by the provider ⇒ dot product == cosine.
    return sum(x * y for x, y in zip(a, b))


def check_drift(conn: Any, table: VectorTable, sample: int = 20, *,
                target: str | None = None) -> dict[str, Any]:
    """Read-only drift report for every vector column of ``table``.

    Per column: ``column_dim`` vs the configured ``dim`` (a mismatch is drift and
    skips the sample — vectors of two widths have no cosine), ``missing`` (eligible
    rows still NULL), and ``min_cos`` over a random sample re-embedded with the
    configured model. Top-level ``drift`` is True when ANY column drifted."""
    from .embedding import get_embedding_provider
    from .ingest import _embed_batch

    dim = get_embedding_provider().dim
    dims = column_dims(conn, table.name)
    reports: list[dict[str, Any]] = []
    for idx, pair in enumerate(table.pairs):
        col = target_column(pair, target)
        rep: dict[str, Any] = {"vector_col": col, "column_dim": dims.get(col),
                               "sampled": 0, "min_cos": None, "missing": None,
                               "reason": None}
        if col not in dims:
            rep.update(drift=True, reason="no_column")
            reports.append(rep)
            continue
        rep["missing"] = int(_get(conn.execute(
            f"SELECT count(*) AS n FROM {table.name} "
            f"WHERE {table.eligible} AND {col} IS NULL").fetchone(), "n", 0))
        if dims[col] != dim:
            rep.update(drift=True, reason="dim")
            reports.append(rep)
            continue
        rows = conn.execute(
            f"SELECT {col}::text AS v, {_select_text(table)} FROM {table.name} "
            f"WHERE {table.eligible} AND {col} IS NOT NULL ORDER BY random() LIMIT %s",
            (sample,),
        ).fetchall()
        if rows:
            fresh = _embed_batch([_embed_source(pair, r, idx) for r in rows],
                                 kind=table.kind)
            sims = [_cos(json.loads(_get(r, "v", 0)), f) for r, f in zip(rows, fresh)]
            rep["sampled"], rep["min_cos"] = len(rows), round(min(sims), 4)
        cos_drift = rep["min_cos"] is not None and rep["min_cos"] < DRIFT_MIN_COS
        rep["drift"] = bool(cos_drift or rep["missing"])
        rep["reason"] = "cosine" if cos_drift else ("missing" if rep["missing"] else None)
        reports.append(rep)
    seen = [r["min_cos"] for r in reports if r["min_cos"] is not None]
    return {"table": table.name, "sampled": sum(r["sampled"] for r in reports),
            "min_cos": min(seen) if seen else None,
            "drift": any(r["drift"] for r in reports), "columns": reports}


def reembed_table(conn: Any, table: VectorTable, batch_size: int = 128, *,
                  target: str | None = None, after_id: int = 0) -> dict[str, Any]:
    """Rebuild every vector column of ``table`` (into ``target`` when given).

    All of a row's pairs are written in one UPDATE. Commits per batch. With a
    ``target`` only rows whose target vector is still NULL are rebuilt, so a re-run
    resumes and a finished run writes 0. Returns ``{"rows", "last_id"}``."""
    from .ingest import _embed_batch

    cols = [target_column(p, target) for p in table.pairs]
    pending = (" AND (" + " OR ".join(f"{c} IS NULL" for c in cols) + ")"
               if target and target != LIVE_COLUMN else "")
    ids = [_get(r, "id", 0) for r in conn.execute(
        f"SELECT id FROM {table.name} WHERE {table.eligible}{pending} AND id > %s "
        "ORDER BY id", (after_id,)).fetchall()]
    assignments = ", ".join(f"{c} = %s" for c in cols)
    total, last_id = 0, after_id
    for start in range(0, len(ids), batch_size):
        window = ids[start:start + batch_size]
        rows = conn.execute(
            f"SELECT id, {_select_text(table)} FROM {table.name} "
            f"WHERE id = ANY(%s) AND {table.eligible} ORDER BY id", (window,),
        ).fetchall()
        vectors = [_embed_batch([_embed_source(pair, r, idx) for r in rows],
                                kind=table.kind)
                   for idx, pair in enumerate(table.pairs)]
        with conn.cursor() as cur:
            for pos, r in enumerate(rows):
                cur.execute(
                    f"UPDATE {table.name} SET {assignments} WHERE id = %s",
                    (*(json.dumps(vectors[i][pos]) for i in range(len(cols))),
                     _get(r, "id", 0)))
        conn.commit()
        total += len(rows)
        last_id = window[-1]
        logger.info("reembed: %s committed through id=%s (%d rows)", table.name,
                    last_id, total)
    logger.info("reembed: %s rebuilt %d rows × %s (kind=%s)",
                table.name, total, cols, table.kind)
    return {"rows": total, "last_id": last_id}


def _get(row: Any, key: str, idx: int) -> Any:
    return row[key] if isinstance(row, dict) else row[idx]


#: Documents a re-chunk pass cannot re-run: the real ingest path re-parses the STORED
#: ORIGINAL, so a row without ``object_key`` (seeded/connector text) has nothing to
#: re-parse. Counted and reported rather than silently left out of the totals.
_NO_ORIGINAL_SQL = """
SELECT count(*) AS n
  FROM kb_document d JOIN kb_collection c ON c.id = d.collection_id
 WHERE d.object_key IS NULL
   AND d.status = ANY(%(statuses)s)
   AND (%(tenant)s::text IS NULL OR c.tenant_id = %(tenant)s)
"""


def rechunk(
    conn: Any, *, apply: bool = False, tenant_id: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Re-split + re-embed stored documents through the real ingest path (R-8, v2 port).

    Dry-run by default. Delegates to :mod:`~services.runtime.knowledge.kb_reingest` —
    the ONE re-ingest implementation — which runs the production ingest activity and
    re-binds ``kb_faq.section_id`` afterwards (``faq_rebind``). The FAQ numbers are
    ``faq_rebind.OUTCOMES``; ``faq_unbound`` (published FAQ that left T1) non-empty is
    a failure, not a note.
    """
    from . import kb_reingest

    report = kb_reingest.reingest(
        conn, tenant_id=tenant_id, formats=tuple(kb_reingest.FORMATS),
        limit=limit if limit is not None else kb_reingest.DEFAULT_LIMIT,
        dry_run=not apply)
    with conn.cursor() as cur:
        cur.execute(_NO_ORIGINAL_SQL, {
            "statuses": list(kb_reingest.REINGESTABLE_STATUSES), "tenant": tenant_id})
        no_original = int(_get(cur.fetchone(), "n", 0) or 0)
    planned = [p for p in report["plans"] if p.get("planned")]
    rebind = report.get("faq_rebind") or {}
    return {
        "apply": bool(apply), "scanned": int(report["scanned"]),
        "would_change": len(report["would_change"]),
        "applied": len(report.get("applied") or []),
        "sections_before": sum(p["current"]["sections"] for p in planned),
        "sections_after": sum(p["planned"]["sections"] for p in planned),
        "chunks_before": sum(p["current"]["chunks"] for p in planned),
        "chunks_after": sum(p["planned"]["chunks"] for p in planned),
        "refused": len(report["refused"]),
        "unreadable": len(report.get("unreadable") or []),
        "no_original": no_original,
        "faq_rebind_same": int(rebind.get("same") or 0),
        "faq_rebind_moved": int(rebind.get("moved") or 0),
        "faq_needs_review": int(rebind.get("needs_review") or 0),
        "faq_rebind_unverified": int(rebind.get("unverified") or 0),
        "faq_at_risk": int(report["faq_at_risk"]),
        "faq_unbound": list(report.get("faq_unbound") or []),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--table", choices=sorted(_BY_NAME), action="append",
                        help="limit to one table (repeatable); default: all")
    parser.add_argument("--check", action="store_true",
                        help="read-only drift report (model/dim/NULL); exit 1 on drift")
    parser.add_argument("--target", default=None,
                        help="write into this column (e.g. embedding_v2) instead of "
                             "'embedding'; it must exist as vector(AGENTOS_EMBEDDING_DIM)")
    parser.add_argument("--after-id", type=int, default=0,
                        help="resume: only rows with id > N (single-table runs)")
    parser.add_argument("--sample", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--rechunk", action="store_true",
                        help="re-split + re-embed EXISTING documents through the real "
                             "ingest path (kb_reingest); dry-run unless --apply")
    parser.add_argument("--apply", action="store_true", help="with --rechunk: write")
    parser.add_argument("--tenant", help="with --rechunk: one tenant slug")
    parser.add_argument("--limit", type=int, default=None,
                        help="with --rechunk: max documents scanned")
    args = parser.parse_args(argv)

    import psycopg
    from psycopg.rows import dict_row
    from services.api.config import get_db_url, get_embedding_model

    from .embedding import get_embedding_provider

    dsn = get_db_url()
    if not dsn.startswith(("postgresql://", "postgres://")):
        print("ERROR: AGENTOS_DB_URL is not a postgresql:// DSN", file=sys.stderr)
        return 2
    tables = [_BY_NAME[n] for n in args.table] if args.table else list(TABLES)
    if args.after_id and len(tables) != 1:
        print("ERROR: --after-id needs exactly one --table", file=sys.stderr)
        return 2
    provider = get_embedding_provider()
    head = {"model": get_embedding_model(), "dim": provider.dim,
            "target": args.target or LIVE_COLUMN}
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        if args.rechunk:  # R-8: re-split through kb_reingest; exit 1 if a FAQ lost T1
            summary = rechunk(conn, apply=args.apply, tenant_id=args.tenant or None,
                              limit=args.limit)
            print(json.dumps(summary, ensure_ascii=False))
            return 1 if summary["faq_unbound"] else 0
        if args.check:
            report = [check_drift(conn, t, args.sample, target=args.target)
                      for t in tables]
            print(json.dumps({**head, "tables": report}, ensure_ascii=False, indent=2))
            return 1 if any(r["drift"] for r in report) else 0
        try:
            validate_target(conn, tables, args.target, provider.dim)
        except ReembedTargetError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        done = {t.name: reembed_table(conn, t, args.batch_size, target=args.target,
                                      after_id=args.after_id) for t in tables}
    print(json.dumps({**head, "rebuilt": done}, ensure_ascii=False))
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
