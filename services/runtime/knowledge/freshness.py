"""Knowledge freshness monitoring.

Cron-style check; emit metric kb_doc_stale_count per collection.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class FreshnessMonitor:
    """Monitors knowledge base document freshness against TTL."""

    def __init__(self, conn: Any, tenant_id: str):
        self.conn = conn
        self.tenant_id = tenant_id

    def check_freshness(self) -> list[dict]:
        """Check all collections for stale documents.

        Returns list of dicts: {collection_name, total_docs, stale_count, freshness_ttl}.
        """
        results = []
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, freshness_ttl FROM kb_collection WHERE tenant_id=%s",
                (self.tenant_id,),
            )
            collections = cur.fetchall()
            for col in collections:
                col_id, col_name, ttl = col["id"], col["name"], col["freshness_ttl"]
                try:
                    cur.execute(
                        "SELECT COUNT(*) as total, "
                        "COUNT(*) FILTER (WHERE EXTRACT(EPOCH FROM (NOW() - created_at)) > %s) as stale "
                        "FROM kb_document WHERE collection_id=%s",
                        (ttl, col_id),
                    )
                    row = cur.fetchone()
                    results.append({
                        "collection_name": col_name,
                        "total_docs": row["total"],
                        "stale_count": row["stale"],
                        "freshness_ttl": ttl,
                    })
                except Exception:
                    # Fallback: compute in Python (for environments without EXTRACT)
                    from datetime import datetime, timezone
                    now = datetime.now(timezone.utc)
                    cur.execute(
                        "SELECT id, created_at FROM kb_document WHERE collection_id=%s",
                        (col_id,),
                    )
                    docs = cur.fetchall()
                    total = len(docs)
                    stale = 0
                    for doc in docs:
                        created_str = doc["created_at"] if isinstance(doc, dict) else doc[1]
                        if created_str:
                            created = datetime.fromisoformat(str(created_str)).replace(tzinfo=timezone.utc)
                            if (now - created).total_seconds() > ttl:
                                stale += 1
                    results.append({
                        "collection_name": col_name,
                        "total_docs": total,
                        "stale_count": stale,
                        "freshness_ttl": ttl,
                    })

        for r in results:
            logger.info(
                "kb_doc_stale_count{collection=%r,tenant=%r} %d",
                r["collection_name"], self.tenant_id, r["stale_count"],
            )
        return results
