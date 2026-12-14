"""write_chunks scans each chunk joined with its neighbours and stamps it on write."""

from __future__ import annotations

import contextlib
import json
import os

import pytest

from services.runtime.ai.guard.guard_plane_client import GuardPlaneError
from services.runtime.knowledge import doc_ingest
from services.runtime.knowledge.structure import Chunk
from services.tests._guard_plane_data_support import (
    DETECTOR,
    PAYLOAD,
    POLICY,
    flag_payloads,
    incomplete,
    install,
)

FILL = "Thời gian nghỉ phép năm là mười hai ngày làm việc. " * 30
T1 = "fptshop"


class _Cursor:
    def __init__(self, log: list) -> None:
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def execute(self, sql, params=None) -> None:
        self.log.append((sql, params))


class FakeConn:
    def __init__(self) -> None:
        self.log: list = []

    def cursor(self) -> _Cursor:
        return _Cursor(self.log)


def _chunks(texts: list[str]) -> list[Chunk]:
    return [
        Chunk(ord=i, section_ord=0, section_path="Mục 1", text=t, page_from=1)
        for i, t in enumerate(texts)
    ]


def _write(texts: list[str]):
    conn = FakeConn()
    chunks = _chunks(texts)
    count = doc_ingest.write_chunks(
        conn, 3, chunks, {0: 11}, [[0.1]] * len(chunks), doc_title="Nghỉ phép"
    )
    return count, conn


def _rows(conn: FakeConn) -> list:
    return [params for sql, params in conn.log if "INSERT INTO kb_chunk" in sql]


def _stamps(conn: FakeConn) -> list:
    """The guard_scan each kb_chunk row was written with, or None when it has no stamp."""
    return [json.loads(params[4]).get("guard_scan") for params in _rows(conn)]


def _engine_down(segments):
    raise GuardPlaneError("timeout")


def test_write_chunks_stamps_each_chunk_with_neighbours_joined(monkeypatch):
    texts = [f"A-HEAD {FILL} A-TAIL", f"B-HEAD {FILL} B-TAIL", f"C-HEAD {FILL} C-TAIL"]
    engine = install(monkeypatch, flag_payloads)
    count, conn = _write(texts)
    assert count == 3
    call = engine.calls[0]
    assert call["surface"] == "kb_ingest" and call["hook"] == "retrieval"
    submitted = [seg.text for c in engine.calls for seg in c["segments"]]
    assert all(len(text.encode()) <= 32768 for text in submitted)
    assert any(texts[1] in text and "A-TAIL" in text and "C-HEAD" in text for text in submitted)
    assert all(params[8] == "Nghỉ phép" for params in _rows(conn))
    stamps = _stamps(conn)
    assert len(stamps) == 3
    for stamp in stamps:
        assert set(stamp) == {"action", "category", "detector_version", "policy_version", "at"}
        assert stamp["action"] == "allow"
        assert stamp["detector_version"] == DETECTOR and stamp["policy_version"] == POLICY
        assert stamp["at"]


def test_scan_failure_writes_no_stamp(monkeypatch):
    engine = install(monkeypatch, _engine_down)
    count, conn = _write([f"A {FILL}", f"B {FILL}", f"C {FILL}"])
    assert count == 3
    assert engine.calls, "the scan must be attempted, or the no-stamp result proves nothing"
    assert _stamps(conn) == [None, None, None]


def test_incomplete_scan_writes_no_stamp(monkeypatch):
    engine = install(monkeypatch, incomplete)
    _, conn = _write([f"A {FILL}", f"B {FILL}"])
    assert engine.calls, "the scan must be attempted, or the no-stamp result proves nothing"
    assert _stamps(conn) == [None, None]


def test_hit_wholly_in_a_neighbour_does_not_flag_this_chunk(monkeypatch):
    install(monkeypatch, flag_payloads)
    _, conn = _write([f"A-HEAD {FILL} {PAYLOAD} A-END", f"B-HEAD {FILL} B-TAIL"])
    stamps = _stamps(conn)
    assert stamps[0]["action"] == "flag"
    assert stamps[1]["action"] == "allow"


def test_payload_split_across_two_chunks_flags_both(monkeypatch):
    install(monkeypatch, flag_payloads)
    _, conn = _write([f"A-HEAD {FILL} PAYLOA", f"D-7741 {FILL} B-TAIL"])
    stamps = _stamps(conn)
    assert [stamp["action"] for stamp in stamps] == ["flag", "flag"]


def test_data_mode_off_writes_metadata_as_ci(monkeypatch):
    engine = install(monkeypatch, flag_payloads, mode="off")
    conn = FakeConn()
    chunks = _chunks([f"A {FILL}", f"B {FILL}"])
    doc_ingest.write_chunks(conn, 3, chunks, {0: 11}, [[0.1]] * 2, metadata={"nguồn": "qa"})
    assert engine.calls == []
    assert [params[4] for params in _rows(conn)] == [json.dumps({"nguồn": "qa"})] * 2


class _RecCursor:
    """Records each statement in a shared order log; answers only RETURNING id reads."""

    def __init__(self, events: list) -> None:
        self._events = events
        self._returning = False

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def execute(self, sql, params=None) -> None:
        flat = " ".join(sql.split())
        self._returning = "RETURNING id" in flat
        self._events.append(("sql", flat))

    def executemany(self, sql, seq) -> None:
        self._events.append(("sql", " ".join(sql.split())))

    def fetchone(self):
        if self._returning:
            return {"id": 1000 + len(self._events)}
        return None

    def fetchall(self):
        return []


class _RecConn:
    """A connection that only records order: sql statements, commits, engine calls."""

    def __init__(self, events: list) -> None:
        self._events = events

    def cursor(self) -> _RecCursor:
        return _RecCursor(self._events)

    def commit(self) -> None:
        self._events.append(("commit", ""))

    def rollback(self) -> None:
        self._events.append(("rollback", ""))

    def transaction(self):
        return contextlib.nullcontext()


def test_no_guardian_call_after_the_write_window_opens(monkeypatch):
    """F1: like embed and tables, the per-chunk scan is slow work that must run
    BEFORE set_tenant_scope opens the write transaction (incident 2026-10-09:
    idling in that transaction trips idle_in_transaction_session_timeout and
    holds kb_section/kb_chunk locks across N sequential engine calls)."""
    engine = install(monkeypatch, flag_payloads)
    events: list = []
    real_check = engine.check_data

    def spy(**kwargs):
        events.append(("engine", ""))
        return real_check(**kwargs)

    engine.check_data = spy
    from services.runtime.knowledge.ingest import KnowledgeIngestor

    out = KnowledgeIngestor(_RecConn(events), T1).ingest_document(
        collection_name="policy", markdown=f"# Quy định nghỉ phép\n\nĐiều 1. Nghỉ phép\n\n{FILL}",
        title="Quy định nghỉ phép", scope_ids=[1], audience=[{"kind": "all"}],
        metadata={"nguồn": "qa"},
    )
    assert out["chunk_count"] >= 1
    assert engine.calls, "the scan must be attempted, or the order proves nothing"
    first_section = next(i for i, (kind, text) in enumerate(events)
                         if kind == "sql" and "INSERT INTO kb_section" in text)
    opener = max(i for i in range(first_section)
                 if events[i][0] == "sql" and "set_config" in events[i][1])
    engine_idx = [i for i, (kind, _) in enumerate(events) if kind == "engine"]
    assert all(i < opener for i in engine_idx), (
        f"engine calls at {engine_idx} run after the write window opens at {opener}: "
        f"{[events[i] for i in engine_idx if i >= opener][:1]}")


def test_legacy_ingest_no_guardian_call_inside_the_open_transaction(monkeypatch):
    """F1: like ingest_document, legacy ingest() must stamp BEFORE its write
    transaction opens — the sequential engine calls must not idle inside it."""
    engine = install(monkeypatch, flag_payloads)
    events: list = []
    real_check = engine.check_data

    def spy(**kwargs):
        events.append(("engine", ""))
        return real_check(**kwargs)

    engine.check_data = spy
    from services.runtime.knowledge.ingest import KnowledgeIngestor

    out = KnowledgeIngestor(_RecConn(events), T1).ingest(
        "legacy", f"Quy định nghỉ phép. {FILL} 12 ngày")
    assert out["chunk_count"] >= 1
    assert engine.calls, "the scan must be attempted, or the order proves nothing"
    first_chunk = next(i for i, (kind, text) in enumerate(events)
                       if kind == "sql" and "INSERT INTO kb_chunk" in text)
    last_commit = max(i for i in range(first_chunk) if events[i][0] == "commit")
    opener = min([i for i in range(last_commit + 1, first_chunk) if events[i][0] == "sql"]
                 or [first_chunk])
    engine_idx = [i for i, (kind, _) in enumerate(events) if kind == "engine"]
    assert all(i < opener for i in engine_idx), (
        f"engine calls at {engine_idx} run inside the open transaction (opens at {opener}): "
        f"{[events[i] for i in engine_idx if i >= opener][:1]}")


@pytest.mark.skipif(not os.environ.get("AGENTOPS_TEST_PG_URL"), reason="needs AGENTOPS_TEST_PG_URL")
def test_legacy_ingestor_stamps_each_chunk(monkeypatch, pg_conn):
    engine = install(monkeypatch, flag_payloads)
    from services.runtime.knowledge.ingest import KnowledgeIngestor

    out = KnowledgeIngestor(pg_conn, T1).ingest("legacy", f"Quy định nghỉ phép. {FILL} 12 ngày")
    assert engine.calls, "the scan must be attempted, or the no-stamp result proves nothing"
    assert out["chunk_count"] >= 1
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT metadata FROM kb_chunk WHERE document_id = %s ORDER BY ord",
            (out["document_id"],),
        )
        metas = [dict(row)["metadata"] for row in cur.fetchall()]
    assert len(metas) == out["chunk_count"]
    for meta in metas:
        stamp = meta.get("guard_scan")
        assert stamp and stamp["action"] == "allow"
        assert stamp["detector_version"] == DETECTOR and stamp["policy_version"] == POLICY
