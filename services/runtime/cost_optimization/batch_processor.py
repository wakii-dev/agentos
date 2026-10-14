"""Batch processing for non-realtime requests.

Queues low-urgency requests; flushes when batch threshold or interval reached.
Integrates with event_bus for lifecycle notifications.
Backpressure: rejects new items when queue exceeds max_queue_size.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger("agentops.cost_optimization.batch_processor")


@dataclass
class BatchItem:
    """A single queued request."""
    item_id: str
    payload: dict[str, Any]
    tenant_id: str
    enqueued_at: float = field(default_factory=time.time)
    urgency: str = "low"


class BackpressureError(Exception):
    """Raised when queue is full and cannot accept more items."""

    def __init__(self, queue_size: int, max_size: int):
        self.queue_size = queue_size
        self.max_size = max_size
        super().__init__(f"Backpressure: queue full ({queue_size}/{max_size})")


class BatchProcessor:
    """Queues non-urgent requests and flushes in batches.

    Flush triggers:
    - batch_size reached
    - flush_interval_seconds elapsed since last flush

    Backpressure: rejects enqueue when queue > max_queue_size.
    """

    def __init__(
        self,
        batch_size: int = 10,
        flush_interval_seconds: float = 60.0,
        max_queue_size: int = 1000,
        processor: Callable[[list[BatchItem]], Any] | None = None,
    ) -> None:
        self.batch_size = batch_size
        self.flush_interval_seconds = flush_interval_seconds
        self.max_queue_size = max_queue_size
        self._processor = processor or self._default_processor
        self._queue: list[BatchItem] = []
        self._last_flush: float = time.time()
        self._total_flushed: int = 0
        self._total_batches: int = 0

    def enqueue(self, item: BatchItem) -> bool:
        """Add item to queue. Raises BackpressureError if full.

        Returns True if batch flush was triggered.
        """
        if len(self._queue) >= self.max_queue_size:
            raise BackpressureError(len(self._queue), self.max_queue_size)

        self._queue.append(item)
        logger.debug("Enqueued item %s (queue=%d)", item.item_id, len(self._queue))

        if len(self._queue) >= self.batch_size:
            self.flush()
            return True
        return False

    def check_interval(self, now: float | None = None) -> bool:
        """Check if flush interval elapsed; flush if so. Returns True if flushed."""
        now = now or time.time()
        if self._queue and (now - self._last_flush) >= self.flush_interval_seconds:
            self.flush()
            return True
        return False

    def flush(self) -> list[BatchItem]:
        """Flush current queue to processor. Returns flushed items."""
        if not self._queue:
            return []

        batch = self._queue[:]
        self._queue.clear()
        self._last_flush = time.time()
        self._total_flushed += len(batch)
        self._total_batches += 1

        logger.info("Flushing batch: %d items (total_batches=%d)", len(batch), self._total_batches)
        self._processor(batch)
        return batch

    @property
    def queue_size(self) -> int:
        return len(self._queue)

    def stats(self) -> dict[str, Any]:
        """Batch processing statistics."""
        return {
            "queue_size": len(self._queue),
            "max_queue_size": self.max_queue_size,
            "total_flushed": self._total_flushed,
            "total_batches": self._total_batches,
            "batch_size_config": self.batch_size,
            "flush_interval_seconds": self.flush_interval_seconds,
        }

    @staticmethod
    def _default_processor(batch: list[BatchItem]) -> None:
        """Default no-op processor for testing."""
        logger.info("Default processor: processed %d items", len(batch))
