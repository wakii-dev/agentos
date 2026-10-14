"""Re-embed every KB vector with the currently configured embedding model (T-2).

Run after switching ``AGENTOPS_EMBEDDING_MODEL`` / revision / dim, or after the
query/passage prefix contract changes. Three tables carry KB vectors and each has
its OWN prefix contract — they must be rebuilt with the same ``kind`` the live
write path uses, or every similarity score is silently depressed:

    table               text column  kind      written by
    kb_chunk            text         passage   knowledge/ingest.py
    kb_faq              question     query     knowledge/faq_store.embed_question
    kb_intent_example   text         query     knowledge/intent_seed.bootstrap

Every row is rebuilt — including rows whose vector is NULL, because a dim change
(``knowledge_layer`` migration) resizes the column ``USING NULL``. The one exception
is ``kb_faq`` rows REJECTED by the publish gate: they are written with
``embedding = NULL`` on purpose (``find_faq`` requires ``embedding IS NOT NULL``), and
giving them a vector here would make them servable — so they are excluded.

Usage (inside the api/worker pod — the model is baked into the image)::

    python -m services.runtime.knowledge.reembed --check      # drift report, no writes
    python -m services.runtime.knowledge.reembed              # rebuild all three tables
    python -m services.runtime.knowledge.reembed --table kb_faq

``--check`` samples stored vectors, re-embeds their text and reports the cosine;
1.0 means the store already matches the configured model + prefix.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import dataclass
from typing import Any

from .embedding import EmbedKind

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VectorTable:
    name: str
    text_col: str
    kind: EmbedKind
    eligible: str = "TRUE"  # SQL predicate of rows that should carry a vector


# Table/column names are module constants (never user input) — safe to format into SQL.
TABLES: tuple[VectorTable, ...] = (
    VectorTable("kb_chunk", "text", "passage"),
    VectorTable("kb_faq", "question", "query", eligible="status <> 'rejected'"),
    VectorTable("kb_intent_example", "text", "query"),
)
_BY_NAME = {t.name: t for t in TABLES}


def _cos(a: list[float], b: list[float]) -> float:
    # Both sides are L2-normalised by the provider ⇒ dot product == cosine.
    return sum(x * y for x, y in zip(a, b))


def check_drift(conn: Any, table: VectorTable, sample: int = 20) -> dict[str, Any]:
    """Re-embed a random sample of stored rows and compare with what is stored."""
    from .ingest import _embed_batch

    rows = conn.execute(
        f"SELECT {table.text_col} AS t, embedding::text AS v FROM {table.name} "
        "WHERE embedding IS NOT NULL ORDER BY random() LIMIT %s", (sample,),
    ).fetchall()
    if not rows:
        return {"table": table.name, "sampled": 0, "min_cos": None, "drift": False}
    texts = [_get(r, "t", 0) for r in rows]
    fresh = _embed_batch(texts, kind=table.kind)
    sims = [_cos(json.loads(_get(r, "v", 1)), f) for r, f in zip(rows, fresh)]
    min_cos = round(min(sims), 4)
    return {"table": table.name, "sampled": len(rows), "min_cos": min_cos,
            "drift": min_cos < 0.999}


def reembed_table(conn: Any, table: VectorTable, batch_size: int = 128) -> int:
    """Rebuild every eligible vector of ``table``. Idempotent; commits per batch."""
    from .ingest import _embed_batch

    ids = [_get(r, "id", 0) for r in conn.execute(
        f"SELECT id FROM {table.name} WHERE {table.eligible} ORDER BY id").fetchall()]
    total = 0
    for start in range(0, len(ids), batch_size):
        window = ids[start:start + batch_size]
        rows = conn.execute(
            f"SELECT id, {table.text_col} AS t FROM {table.name} "
            f"WHERE id = ANY(%s) AND {table.eligible} ORDER BY id", (window,),
        ).fetchall()
        vectors = _embed_batch([_get(r, "t", 1) for r in rows], kind=table.kind)
        with conn.cursor() as cur:
            for r, vec in zip(rows, vectors):
                cur.execute(f"UPDATE {table.name} SET embedding = %s WHERE id = %s",
                            (json.dumps(vec), _get(r, "id", 0)))
        conn.commit()
        total += len(rows)
    logger.info("reembed: %s rebuilt %d vectors (kind=%s)", table.name, total, table.kind)
    return total


def _get(row: Any, key: str, idx: int) -> Any:
    return row[key] if isinstance(row, dict) else row[idx]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--table", choices=sorted(_BY_NAME), action="append",
                        help="limit to one table (repeatable); default: all three")
    parser.add_argument("--check", action="store_true",
                        help="report drift on a sample; write nothing")
    parser.add_argument("--sample", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=128)
    args = parser.parse_args(argv)

    import psycopg
    from psycopg.rows import dict_row
    from services.api.config import get_db_url

    dsn = get_db_url()
    if not dsn.startswith(("postgresql://", "postgres://")):
        print("ERROR: AGENTOPS_DB_URL is not a postgresql:// DSN", file=sys.stderr)
        return 2
    tables = [_BY_NAME[n] for n in args.table] if args.table else list(TABLES)
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        if args.check:
            report = [check_drift(conn, t, args.sample) for t in tables]
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 1 if any(r["drift"] for r in report) else 0
        counts = {t.name: reembed_table(conn, t, args.batch_size) for t in tables}
    print(json.dumps({"rebuilt": counts}, ensure_ascii=False))
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
