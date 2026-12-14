"""The backfill is a dry run by default, skips current stamps, and resumes after a failure."""

from __future__ import annotations

import copy
import json
import os

import pytest

from services.runtime.ai.guard.guard_plane_client import GuardPlaneError
from services.tests._guard_plane_data_support import DETECTOR, POLICY, flag_payloads, install

FILL = "Thời gian nghỉ phép năm là mười hai ngày làm việc. " * 30
STALE = {
    "detector_version": "d-0",
    "policy_version": 6,
    "action": "allow",
    "category": "none",
    "at": "2026-11-01T00:00:00Z",
}
CURRENT = {
    "detector_version": DETECTOR,
    "policy_version": POLICY,
    "action": "allow",
    "category": "none",
    "at": "2026-12-01T00:00:00Z",
}


def _backfill_module():
    from services.runtime.knowledge import guard_plane_backfill

    return guard_plane_backfill


def _row(chunk_id: int, text: str, guard_scan: dict | None = None) -> dict:
    metadata = {"guard_scan": guard_scan} if guard_scan else {}
    return {
        "id": chunk_id,
        "chunk_id": chunk_id,
        "document_id": 3,
        "ord": chunk_id - 1,
        "text": text,
        "metadata": metadata,
    }


def _stamp_versions(row: dict) -> tuple:
    stamp = row["metadata"].get("guard_scan") or {}
    return stamp.get("detector_version"), str(stamp.get("policy_version"))


class _Cursor:
    def __init__(self, conn: "BackfillConn") -> None:
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def execute(self, sql, params=None) -> None:
        self.conn.log.append((sql, params))
        if params and "limit" in params:
            self.conn.limit = params["limit"]
            self.conn.versions = params

    def fetchall(self) -> list[dict]:
        versions = (self.conn.versions["detector"], self.conn.versions["policy"])
        rows = self.conn.rows
        stale = [r for r in rows if _stamp_versions(r) != versions]
        pending = {r["id"] for r in stale[: self.conn.limit]}
        docs = {r["document_id"] for r in rows if r["id"] in pending}
        return [
            {**copy.deepcopy(r), "pending": r["id"] in pending}
            for r in rows
            if r["document_id"] in docs
        ]

    def fetchone(self):
        return copy.deepcopy(self.conn.rows[0]) if self.conn.rows else None


class BackfillConn:
    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows
        self.log: list = []
        self.limit: int | None = None
        self.versions: dict = {}
        self.committed = False

    def cursor(self) -> _Cursor:
        return _Cursor(self)

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        pass


def _writes(conn: BackfillConn) -> list[str]:
    return [sql for sql, _ in conn.log if sql.lstrip().upper().startswith(("UPDATE", "INSERT"))]


def _scanned_texts(engine) -> list[str]:
    return [seg.text for call in engine.calls for seg in call["segments"]]


def _apply_updates(rows: list[dict], log: list) -> list[dict]:
    """Fold the stamps the run wrote back into the rows, so a second run reads what the first left."""
    by_id = {row["id"]: row for row in rows}
    for sql, params in log:
        if not sql.lstrip().upper().startswith("UPDATE"):
            continue
        ids = [p for p in params if isinstance(p, int) and p in by_id]
        parsed = [
            json.loads(p) if isinstance(p, str) else p for p in params if isinstance(p, (str, dict))
        ]
        parsed = [p for p in parsed if isinstance(p, dict)]
        if not ids or not parsed:
            continue
        row = by_id[ids[0]]
        value = parsed[0]
        if "guard_scan" in value:
            row["metadata"] = value
        else:
            row["metadata"] = {**row["metadata"], "guard_scan": value}
    return rows


def test_backfill_dry_run_writes_nothing(monkeypatch):
    install(monkeypatch, flag_payloads)
    conn = BackfillConn([_row(1, f"CHUNK-1 {FILL}"), _row(2, f"CHUNK-2 {FILL}")])
    report = _backfill_module().backfill(conn, tenant_id="t1")
    assert report["dry_run"] is True
    assert _writes(conn) == []
    assert conn.committed is False


def test_backfill_skips_current_stamps(monkeypatch):
    engine = install(monkeypatch, flag_payloads)
    conn = BackfillConn(
        [_row(1, f"CURRENT-CHUNK {FILL}", CURRENT), _row(2, f"STALE-CHUNK {FILL}", STALE)]
    )
    _backfill_module().backfill(conn, tenant_id="t1", dry_run=False)
    texts = _scanned_texts(engine)
    assert any("STALE-CHUNK" in text for text in texts)
    assert not any("CURRENT-CHUNK" in text for text in texts)


def _fail_on_segment(segment_id: str):
    """Fail the scan of one chunk by its own segment id (its position in the document)."""

    def responder(segments):
        if any(seg.id == segment_id for seg in segments):
            raise GuardPlaneError("timeout")
        return flag_payloads(segments)

    return responder


def _scanned_ids(engine, source: str) -> list[str]:
    return [seg.id for call in engine.calls for seg in call["segments"] if seg.source == source]


def test_backfill_is_resumable_after_failure(monkeypatch):
    rows = [_row(1, f"CHUNK-1 {FILL}"), _row(2, f"CHUNK-2 {FILL}"), _row(3, f"CHUNK-3 {FILL}")]
    install(monkeypatch, _fail_on_segment("1"))
    first = BackfillConn(copy.deepcopy(rows))
    _backfill_module().backfill(first, tenant_id="t1", dry_run=False)
    after_first = _apply_updates(copy.deepcopy(rows), first.log)
    stamped_first = {row["id"] for row in after_first if row["metadata"].get("guard_scan")}
    assert stamped_first == {1, 3}

    engine = install(monkeypatch, flag_payloads)
    second = BackfillConn(after_first)
    _backfill_module().backfill(second, tenant_id="t1", dry_run=False)
    assert _scanned_ids(engine, "kb:3") == ["1"]
    final = _apply_updates(copy.deepcopy(after_first), second.log)
    assert all(row["metadata"].get("guard_scan") for row in final)


def test_backfill_limit_still_reaches_a_stale_chunk_past_current_ones(monkeypatch):
    engine = install(monkeypatch, flag_payloads)
    conn = BackfillConn(
        [
            _row(1, f"CURRENT-1 {FILL}", CURRENT),
            _row(2, f"CURRENT-2 {FILL}", CURRENT),
            _row(3, f"CURRENT-3 {FILL}", CURRENT),
            _row(4, f"STALE-4 {FILL}", STALE),
        ]
    )
    _backfill_module().backfill(conn, tenant_id="t1", limit=3, dry_run=False)
    assert any("STALE-4" in text for text in _scanned_texts(engine))


def test_report_does_not_count_stale_rows_past_the_limit_as_current(monkeypatch):
    install(monkeypatch, flag_payloads)
    conn = BackfillConn([_row(1, f"STALE-1 {FILL}", STALE), _row(2, f"STALE-2 {FILL}", STALE)])
    report = _backfill_module().backfill(conn, tenant_id="t1", limit=1)
    assert report["current"] == 0
    assert report["pending"] == 1


def test_main_defaults_to_dry_run_and_writes_only_with_apply(monkeypatch):
    """F5: the CLI owns the dry-run default — main([]) reads, main(["--apply"]) writes."""
    from services.runtime.knowledge import guard_plane_backfill as mod

    calls: list[dict] = []

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc) -> bool:
            return False

    def fake_backfill(conn, **kwargs):
        calls.append(kwargs)
        return {"scanned": 0, "current": 0, "pending": 0, "stamped": 0,
                "failed": 0, "dry_run": kwargs["dry_run"]}

    monkeypatch.setattr(mod, "connection", lambda: _Conn())
    monkeypatch.setattr(mod, "backfill", fake_backfill)
    assert mod.main([]) == 0
    assert calls[-1]["dry_run"] is True
    assert mod.main(["--apply"]) == 0
    assert calls[-1]["dry_run"] is False


@pytest.mark.skipif(not os.environ.get("AGENTOPS_TEST_PG_URL"), reason="needs AGENTOPS_TEST_PG_URL")
def test_backfill_selects_unstamped_and_stale_rows_in_postgres(monkeypatch, pg_conn):
    install(monkeypatch, flag_payloads, mode="monitor")
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_collection (tenant_id, name) VALUES ('t1', 'policy') RETURNING id"
        )
        collection = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO kb_document (collection_id, content) VALUES (%s, 'x') RETURNING id",
            (collection,),
        )
        document = cur.fetchone()["id"]
        stamps = [None, STALE, CURRENT]
        ids = []
        for ord_, stamp in enumerate(stamps):
            metadata = json.dumps({"guard_scan": stamp} if stamp else {})
            cur.execute(
                "INSERT INTO kb_chunk (document_id, ord, text, metadata) "
                "VALUES (%s, %s, %s, %s::jsonb) RETURNING id",
                (document, ord_, f"CHUNK-{ord_} {FILL}", metadata),
            )
            ids.append(cur.fetchone()["id"])
    pg_conn.commit()

    _backfill_module().backfill(pg_conn, tenant_id="t1", dry_run=False)

    def stamp_of(chunk_id):
        row = pg_conn.execute("SELECT metadata FROM kb_chunk WHERE id = %s", (chunk_id,)).fetchone()
        return row["metadata"].get("guard_scan")

    for chunk_id in ids[:2]:
        stamp = stamp_of(chunk_id)
        assert (stamp["detector_version"], str(stamp["policy_version"])) == (DETECTOR, str(POLICY))
    assert stamp_of(ids[2]) == CURRENT
