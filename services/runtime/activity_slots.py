"""Per-process slots for the memory-heavy KB activities (v2 spec kb-harness-hardening R-4).

Split out of ``worker_activities`` (500-LOC budget, rules §6.2); ``worker_activities``
re-exports the names and wraps every registry activity listed in
:data:`MEMORY_BOUND_ACTIVITIES` with :func:`_memory_bounded`. The bound itself is
``config_tunables.get_kb_ingest_max_concurrency`` (``AGENTOS_KB_INGEST_MAX_CONCURRENCY``).
"""
from __future__ import annotations

import asyncio
import logging
import weakref
from typing import Any

logger = logging.getLogger("agentos.worker")

# ── Memory-bound activity slots (spec kb-harness-hardening R-4, TD-0452 (a)) ──
# Why a semaphore and not ``max_concurrent_activities`` (worker-WIDE over every
# activity type, mutually exclusive with ``tuner``) or a dedicated task queue (would
# change an in-flight workflow's ``task_queue``): spec §Design R-4.
#: Activity names sharing ONE per-process bound: each run holds a whole document in
#: memory (download → parse/OCR → chunk → embed, then derivation). Literals because
#: ``.activities`` is imported lazily below; tests assert parity with the modules' own
#: constants. DATA — one more heavy activity is one more entry.
MEMORY_BOUND_ACTIVITIES = frozenset({"kb_ingest_document", "kb_derive_knowledge"})

#: ``{loop: (semaphore, limit)}`` — per-loop (a Semaphore's waiters belong to the loop
#: they were awaited on), WEAK so an entry dies with its loop, limit carried so a
#: config change rebuilds instead of pinning the boot value.
_slots: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def _memory_slot() -> tuple[asyncio.Semaphore, int]:
    """The heavy-activity semaphore for the running loop, plus its limit."""
    from .kb_settings_store import effective  # DB override → env seed (R-23)

    loop = asyncio.get_running_loop()
    limit = int(effective("kb.ingest.max_concurrency"))
    held = _slots.get(loop)
    if held is None or held[1] != limit:
        held = _slots[loop] = (asyncio.Semaphore(limit), limit)
    return held


def _memory_bounded(name: str, fn: Any) -> Any:
    """Gate a registry activity on :data:`MEMORY_BOUND_ACTIVITIES`' shared slots.

    Queued INSIDE the activity, so a waiter stays a live activity and MUST keep
    heartbeating or the server declares it dead (``heartbeat_timeout``, 2 min for KB
    ingest) and retries it — a burst would re-parse instead of pacing. The wait needs
    no timeout of its own: ``start_to_close_timeout`` bounds it and an attempt that
    blows that budget is marked ``failed`` by ``KbIngestWorkflow``'s compensation. Only
    the worker path is gated; a direct call (``kb_reingest``, a test) is already
    sequential. Cancellation frees the slot while an uncancellable ``to_thread`` body
    can briefly overshoot — the caveat the graceful drain already accepts.
    """
    async def _gated(ctx: dict | None = None, **payload: Any) -> dict:
        from .activities._heartbeat import heartbeating

        sema, limit = _memory_slot()
        if sema.locked():
            logger.info("activity %s queued for a memory slot (limit=%d)", name, limit)
            async with heartbeating(name, detail={"phase": "queue"}):
                await sema.acquire()
        else:
            await sema.acquire()
        try:
            return await fn(ctx, **payload)
        finally:
            sema.release()

    return _gated
