"""Citation tracking for AI outputs that use retrieved knowledge.

Every AI output that uses retrieved knowledge logs citations to kb_citation.
"""
from __future__ import annotations

from typing import Any


class CitationTracker:
    """Logs and queries citations linking AI runs to knowledge chunks."""

    def __init__(self, conn: Any):
        self.conn = conn

    def log_citations(self, run_id: str, chunks: list[dict]) -> int:
        """Log citations for chunks used in an AI run. Returns count logged."""
        count = 0
        for chunk in chunks:
            chunk_id = chunk.get("chunk_id")
            score = chunk.get("rerank_score", chunk.get("score", 0.0))
            if chunk_id is None:
                continue
            with self.conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO kb_citation (run_id, chunk_id, score) VALUES (%s, %s, %s)",
                    (run_id, chunk_id, score),
                )
            count += 1
        self.conn.commit()
        return count

    def get_citations(self, run_id: str) -> list[dict]:
        """Get all citations for a run."""
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT c.run_id, c.chunk_id, c.score, k.text "
                "FROM kb_citation c JOIN kb_chunk k ON c.chunk_id = k.id "
                "WHERE c.run_id=%s ORDER BY c.score DESC",
                (run_id,),
            )
            return [dict(r) for r in cur.fetchall()]
