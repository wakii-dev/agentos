"""Stamp ingested KB chunks that have no current Guard Plane scan (dry run by default).

    python -m services.runtime.knowledge.guard_plane_backfill            # dry run
    python -m services.runtime.knowledge.guard_plane_backfill --apply    # write stamps
    python -m services.runtime.knowledge.guard_plane_backfill --tenant fptshop --workers 2 --apply

A chunk whose stamp already carries the engine's present versions is skipped, so a rerun
resumes where a failed one stopped.
"""
from __future__ import annotations

import argparse
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from typing import Any

from services.runtime.ai.guard import guard_plane_data
from services.runtime.ai.guard.guard_plane_client import DataSegment

from .guard_plane_scan import stamp_chunk

logger = logging.getLogger("guard_plane.backfill")

DEFAULT_LIMIT = 5000
BATCH = 50

_SELECT_SQL = """
WITH pending AS (
    SELECT c.id, c.document_id, c.ord
      FROM kb_chunk c
      JOIN kb_document d ON d.id = c.document_id
      JOIN kb_collection col ON col.id = d.collection_id
     WHERE (%(tenant)s::text IS NULL OR col.tenant_id = %(tenant)s)
       AND (%(document_id)s::bigint IS NULL OR c.document_id = %(document_id)s)
       AND (c.metadata->'guard_scan'->>'detector_version' IS DISTINCT FROM %(detector)s
            OR c.metadata->'guard_scan'->>'policy_version' IS DISTINCT FROM %(policy)s::text)
     ORDER BY c.document_id, c.ord
     LIMIT %(limit)s
)
SELECT c.id, c.document_id, c.ord, c.text, c.metadata,
       c.id IN (SELECT id FROM pending) AS pending
  FROM kb_chunk c
 WHERE c.document_id IN (SELECT document_id FROM pending)
 ORDER BY c.document_id, c.ord
"""

_UPDATE_SQL = (
    "UPDATE kb_chunk SET metadata = jsonb_set(COALESCE(metadata, '{}'::jsonb), "
    "'{guard_scan}', %s::jsonb) WHERE id = %s")


def connection() -> AbstractContextManager[Any]:
    """A pooled ``dict_row`` connection — the repo's single door (``db_pool``)."""
    from services.api.config import get_db_url
    from services.runtime._store_base import is_postgres_dsn
    from services.runtime.db_pool import pooled_connection

    dsn = get_db_url()
    if not is_postgres_dsn(dsn):
        raise RuntimeError(f"guard_plane_backfill needs a postgresql:// DSN, got {dsn!r}")
    return pooled_connection(dsn)


def _present_versions() -> tuple[str, int]:
    """The engine's detector and policy versions, read off a one-word probe."""
    verdict = guard_plane_data.scan(
        "retrieval", "kb_ingest", [DataSegment("probe", "probe", "kb:probe")], False)
    if verdict is None:
        raise RuntimeError("the Guard Plane is unavailable or the data mode is off")
    return verdict.detector_version, verdict.policy_version


def backfill(
    conn: Any, *, tenant_id: str | None = None, document_id: int | None = None,
    limit: int = DEFAULT_LIMIT, dry_run: bool = True, workers: int = 2,
) -> dict[str, Any]:
    """Scan and stamp every chunk without a current stamp. Returns a report; the caller prints it."""
    versions = _present_versions()
    with conn.cursor() as cur:
        cur.execute(_SELECT_SQL, {"tenant": tenant_id, "document_id": document_id,
                                  "limit": max(1, int(limit)),
                                  "detector": versions[0], "policy": str(versions[1])})
        rows = [dict(r) for r in cur.fetchall()]
    texts: dict[Any, list[str]] = {}
    for row in rows:
        texts.setdefault(row["document_id"], []).append(str(row["text"] or ""))
    position: dict[Any, int] = {}
    index: dict[Any, int] = {}
    for row in rows:
        position[row["id"]] = index.get(row["document_id"], 0)
        index[row["document_id"]] = position[row["id"]] + 1
    todo = [row for row in rows if row["pending"]]
    stamped = failed = 0
    if not dry_run:
        with ThreadPoolExecutor(max_workers=max(1, int(workers))) as pool:
            for start in range(0, len(todo), BATCH):
                batch = todo[start:start + BATCH]
                stamps = pool.map(lambda r: stamp_chunk(
                    texts[r["document_id"]], position[r["id"]], f"kb:{r['document_id']}"), batch)
                batch_stamped = 0
                with conn.cursor() as cur:
                    for row, stamp in zip(batch, stamps):
                        if stamp is not None:
                            cur.execute(_UPDATE_SQL, (json.dumps(stamp), row["id"]))
                            batch_stamped += 1
                conn.commit()
                stamped += batch_stamped
                failed += len(batch) - batch_stamped
                logger.info(json.dumps({
                    "event": "guard_plane.backfill", "batch": start // BATCH,
                    "stamped": batch_stamped, "failed": len(batch) - batch_stamped}))
    current = sum(
        1 for r in rows if not r["pending"]
        and (r["metadata"] or {}).get("guard_scan", {}).get("detector_version") == versions[0]
        and str((r["metadata"] or {}).get("guard_scan", {}).get("policy_version")) == str(versions[1]))
    return {"scanned": len(rows), "current": current, "pending": len(todo),
            "stamped": stamped, "failed": failed, "dry_run": bool(dry_run)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m services.runtime.knowledge.guard_plane_backfill",
        description="Stamp KB chunks that have no current Guard Plane scan.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True,
                      help="count what would be scanned, write nothing (default)")
    mode.add_argument("--apply", action="store_true", help="scan and write the stamps")
    parser.add_argument("--tenant", default=None, help="limit to one tenant_id")
    parser.add_argument("--document-id", type=int, default=None, help="limit to one kb_document.id")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                        help=f"max chunks read (default {DEFAULT_LIMIT})")
    parser.add_argument("--workers", type=int, default=2, help="parallel scans (default 2)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with connection() as conn:
        report = backfill(conn, tenant_id=args.tenant, document_id=args.document_id,
                          limit=args.limit, dry_run=not args.apply, workers=args.workers)
    print(f"read {report['scanned']} · current {report['current']} · pending {report['pending']}"
          f" · stamped {report['stamped']} · failed {report['failed']}")
    if report["dry_run"]:
        print("dry-run: nothing was written — re-run with --apply to write")
    return 0


__all__ = ["DEFAULT_LIMIT", "backfill", "connection", "main"]


if __name__ == "__main__":
    raise SystemExit(main())
