"""stamp_chunk and stamp_chunks: a chunk that cannot be scanned gets no stamp, and the batch goes on safely."""

from __future__ import annotations

import logging

from services.runtime.knowledge import guard_plane_scan
from services.tests._guard_plane_data_support import flag_payloads, install

FILL = "Thời gian nghỉ phép năm là mười hai ngày làm việc. " * 30


def test_lone_surrogate_chunk_gets_no_stamp(monkeypatch):
    install(monkeypatch, flag_payloads, mode="monitor")
    texts = [f"đầu chương {FILL}", f"chunk lỗi \ud800 ở giữa {FILL}", f"đuôi chương {FILL}"]
    assert guard_plane_scan.stamp_chunk(texts, 1, "kb:1") is None


def _engine_down(segments):
    raise RuntimeError("engine down")


def test_stamp_chunks_stops_scanning_after_the_first_failed_scan(monkeypatch):
    engine = install(monkeypatch, _engine_down, mode="monitor")
    stamps = guard_plane_scan.stamp_chunks([f"chunk {i} {FILL}" for i in range(5)], "kb:1")
    assert stamps == [None] * 5
    assert len(engine.calls) == 1


def test_a_bug_in_stamping_is_logged(monkeypatch, caplog):
    install(monkeypatch, flag_payloads, mode="monitor")

    def broken(texts, index, source):
        raise IndexError("bug")

    monkeypatch.setattr(guard_plane_scan, "_stamp", broken)
    caplog.set_level(logging.WARNING)

    assert guard_plane_scan.stamp_chunk(["a"], 0, "kb:1") is None

    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1
    assert "IndexError" in warnings[0].getMessage()
