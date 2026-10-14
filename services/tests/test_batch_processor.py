"""Tests for batch processing — WS 3.5 Deliverable 4."""
from __future__ import annotations

import time

import pytest

from services.runtime.cost_optimization.batch_processor import (
    BackpressureError,
    BatchItem,
    BatchProcessor,
)


class TestBatchProcessorQueue:
    """Queue and flush mechanics."""

    def setup_method(self):
        self.processed: list[list[BatchItem]] = []
        self.processor = BatchProcessor(
            batch_size=3,
            flush_interval_seconds=60.0,
            max_queue_size=10,
            processor=lambda batch: self.processed.append(batch),
        )

    def test_enqueue_below_threshold(self):
        item = BatchItem(item_id="1", payload={"data": "x"}, tenant_id="t1")
        triggered = self.processor.enqueue(item)
        assert triggered is False
        assert self.processor.queue_size == 1

    def test_flush_on_batch_size(self):
        for i in range(3):
            self.processor.enqueue(
                BatchItem(item_id=str(i), payload={}, tenant_id="t1")
            )
        assert len(self.processed) == 1
        assert len(self.processed[0]) == 3
        assert self.processor.queue_size == 0

    def test_manual_flush(self):
        self.processor.enqueue(BatchItem(item_id="1", payload={}, tenant_id="t1"))
        flushed = self.processor.flush()
        assert len(flushed) == 1
        assert self.processor.queue_size == 0

    def test_flush_empty_queue(self):
        flushed = self.processor.flush()
        assert flushed == []


class TestBatchProcessorInterval:
    """Interval-based flush."""

    def test_interval_flush(self):
        processed = []
        proc = BatchProcessor(
            batch_size=100,
            flush_interval_seconds=5.0,
            processor=lambda b: processed.append(b),
        )
        proc.enqueue(BatchItem(item_id="1", payload={}, tenant_id="t1"))
        now = time.time()
        # Not yet
        assert proc.check_interval(now + 3) is False
        # After interval
        assert proc.check_interval(now + 6) is True
        assert len(processed) == 1


class TestBatchProcessorBackpressure:
    """Backpressure when queue full."""

    def test_backpressure_raises(self):
        proc = BatchProcessor(batch_size=100, max_queue_size=3)
        for i in range(3):
            proc.enqueue(BatchItem(item_id=str(i), payload={}, tenant_id="t1"))
        with pytest.raises(BackpressureError) as exc_info:
            proc.enqueue(BatchItem(item_id="overflow", payload={}, tenant_id="t1"))
        assert exc_info.value.queue_size == 3
        assert exc_info.value.max_size == 3

    def test_after_flush_can_enqueue_again(self):
        proc = BatchProcessor(batch_size=100, max_queue_size=2)
        proc.enqueue(BatchItem(item_id="1", payload={}, tenant_id="t1"))
        proc.enqueue(BatchItem(item_id="2", payload={}, tenant_id="t1"))
        proc.flush()
        # Should work now
        proc.enqueue(BatchItem(item_id="3", payload={}, tenant_id="t1"))
        assert proc.queue_size == 1


class TestBatchProcessorStats:
    """Statistics tracking."""

    def test_stats_after_flushes(self):
        proc = BatchProcessor(batch_size=2)
        proc.enqueue(BatchItem(item_id="1", payload={}, tenant_id="t1"))
        proc.enqueue(BatchItem(item_id="2", payload={}, tenant_id="t1"))
        # Auto-flush at batch_size=2
        proc.enqueue(BatchItem(item_id="3", payload={}, tenant_id="t1"))
        stats = proc.stats()
        assert stats["total_flushed"] == 2
        assert stats["total_batches"] == 1
        assert stats["queue_size"] == 1


class TestBatchProcessorMultiTenant:
    """Multi-tenant items in same queue."""

    def test_mixed_tenants(self):
        processed = []
        proc = BatchProcessor(
            batch_size=3,
            processor=lambda b: processed.append(b),
        )
        proc.enqueue(BatchItem(item_id="1", payload={}, tenant_id="t1"))
        proc.enqueue(BatchItem(item_id="2", payload={}, tenant_id="t2"))
        proc.enqueue(BatchItem(item_id="3", payload={}, tenant_id="t1"))
        assert len(processed) == 1
        tenants = {item.tenant_id for item in processed[0]}
        assert tenants == {"t1", "t2"}
