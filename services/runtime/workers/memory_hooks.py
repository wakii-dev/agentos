"""Memory read/write hooks for domain-worker runs (Wave B2, R-08).

Before reasoning, a domain-worker run can *recall* relevant semantic + episodic
memory (scoped to its tenant+worker) and fold it into context. After the action
completes, it *records* an episode. PII is redacted on write by
:class:`TypedMemoryStore` (mask identity → token; amounts preserved).

These helpers are deliberately **best-effort**: if the memory tables are not
provisioned (e.g. before the B2 migration runs), they degrade to an empty recall
/ a skipped write rather than failing the run. Memory is an enrichment, never a
hard dependency of the worker contract.
"""
from __future__ import annotations

import logging
from typing import Any

from services.runtime.ai.guard.guard_plane_data import MemoryWriteBlocked
from services.runtime.memory.typed_store import TypedMemoryStore

logger = logging.getLogger("agentos.runtime.workers.memory_hooks")

# DB errors that mean "memory unavailable here" (missing table / closed conn).
# Caught narrowly so genuine logic bugs still surface.
try:  # psycopg is present in prod; optional in some test envs
    import psycopg  # type: ignore[import-untyped]

    _DB_ERRORS: tuple[type[Exception], ...] = (psycopg.Error,)
except ImportError:  # pragma: no cover - psycopg always installed in CI
    _DB_ERRORS = ()


def recall_context(
    mem: TypedMemoryStore, worker_id: str, query: str,
    run_id: str = "", *, k: int | None = None, episode_limit: int = 10,
) -> dict[str, Any]:
    """Recall semantic neighbours + recent episodes for a worker.

    Returns ``{"semantic": [...], "episodic": [...]}``. On any memory-store error
    (tables absent, etc.) returns empty lists — recall is enrichment, not a gate.
    """
    out: dict[str, Any] = {"semantic": [], "episodic": []}
    try:
        if query:
            out["semantic"] = mem.recall_semantic(worker_id, query, k=k)
        out["episodic"] = mem.recall_episodes(
            worker_id, run_id=run_id or None, limit=episode_limit,
        )
    except _DB_ERRORS as exc:
        logger.warning("memory recall skipped (store unavailable): %s", exc)
    return out


def record_episode(
    mem: TypedMemoryStore, worker_id: str, run_id: str,
    event_type: str, payload: Any,
) -> dict | None:
    """Record a run-episode (payload redacted by the store). Best-effort.

    Returns the insert result, or ``None`` if the memory store is unavailable.
    """
    try:
        return mem.remember_episode(worker_id, event_type, payload, run_id=run_id)
    except _DB_ERRORS as exc:
        logger.warning("memory episode write skipped (store unavailable): %s", exc)
        return None
    except MemoryWriteBlocked:
        logger.warning("memory episode write blocked: worker=%s event=%s", worker_id, event_type)
        return None
