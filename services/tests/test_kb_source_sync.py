"""T-15 (spec kb-policy-chatbot R-19, ADR-0055 §2): incremental multisource sync.

Real PostgreSQL (``pg_store``), the REAL declarative connector against a mock QMS
(``httpx.MockTransport``), the REAL ingest activity, and an in-memory MinIO. The
only thing stubbed out is Temporal itself: :func:`_run_sync` executes exactly what
``KbSyncSourceWorkflow.run`` executes, in the same order — and
``test_workflow_names_match_registry`` pins the names so the stand-in cannot drift
from the workflow.

Scenario (one source, four runs over the same fake QMS):

1. **first sync** — 2 pages, 3 records ⇒ 3 ``new`` documents, each retrievable,
   each carrying ``(source_id, external_id)`` lineage;
2. **re-run with no upstream change** ⇒ every record ``unchanged``, zero writes
   (the idempotency requirement: "chạy sync 2 lần liên tiếp ⇒ lần 2 không đổi gì");
3. **one record edited at the source** ⇒ exactly that one re-ingests, the previous
   version flips to ``superseded`` (ADR-0054 §2 explicit grounds), the other two
   stay untouched;
4. **one record deleted at the source** ⇒ its document is ``archived`` (soft) and a
   repeat of the same deletion changes nothing.

Plus: a content change the source does NOT advertise (same version field) is still
caught by the content hash; a full listing that loses a record archives it; an
incremental listing that merely omits a record does NOT.
"""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from services.runtime.activities import kb_ingest, kb_sync
from services.runtime.knowledge import source_store, sync_runner

TENANT = "fptshop"
HOST = "qms.example.com"
BASE = f"https://{HOST}/api"

DOC_BODIES = {
    "QMS-1": "Điều 1. Nghỉ phép\nNhân viên được nghỉ 12 ngày phép mỗi năm.",
    "QMS-2": "Điều 2. Công tác\nNhân viên đi công tác được khoán 450.000 đồng mỗi ngày.",
    "QMS-3": "Điều 3. Thủ tục\nNhân viên gửi đơn trước 3 ngày làm việc.",
}

CONFIG = {
    "base_url": BASE,
    "list": {"path": "/documents", "items_path": "data.items"},
    "pagination": {"kind": "page", "page_param": "page", "size_param": "size",
                   "page_size": 2, "start_page": 1},
    "updated_since": {"param": "updatedSince", "format": "iso8601"},
    "mapping": {"external_id": "id", "title": "name", "content": "body",
                "external_version": "rev", "updated_at": "modifiedAt",
                "deleted": "deleted", "doc_code": "code"},
    "defaults": {"scope_ids": [], "audience": [{"kind": "all"}],
                 "collection_name": "policy"},
}


class FakeQms:
    """A paging REST source whose records the test mutates between runs."""

    def __init__(self) -> None:
        self.records = {
            key: {"id": key, "name": f"Quy định {key}", "rev": "1",
                  "modifiedAt": "2026-10-01T00:00:00+00:00", "body": body,
                  "deleted": False, "code": f"QD-{key}"}
            for key, body in DOC_BODIES.items()
        }
        self.page_size = 2
        self.list_calls = 0

    def edit(self, key: str, *, body: str, bump_version: bool = True) -> None:
        self.records[key]["body"] = body
        if bump_version:
            self.records[key]["rev"] = str(int(self.records[key]["rev"]) + 1)
            self.records[key]["modifiedAt"] = "2026-10-05T00:00:00+00:00"

    def mark_deleted(self, key: str) -> None:
        self.records[key]["deleted"] = True

    def drop(self, key: str) -> None:
        self.records.pop(key, None)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.list_calls += 1
        page = int(dict(request.url.params).get("page", 1))
        items = list(self.records.values())[(page - 1) * self.page_size:
                                            page * self.page_size]
        return httpx.Response(200, json={"data": {"items": items}})


@pytest.fixture()
def qms(monkeypatch):
    """Mock QMS + stubbed DNS so the real SSRF guard still vets a public host."""
    import services.runtime.activities.api_fetch as api_fetch

    server = FakeQms()
    real_getaddrinfo = api_fetch.socket.getaddrinfo

    def fake_getaddrinfo(host, port, *a, **kw):
        # ``api_fetch.socket`` IS the process-wide ``socket`` module, so the stub must answer
        # for the mock QMS host ONLY: psycopg resolves the test PG host through the same
        # function, and a catch-all stub sent every ``pg_store`` connect to this public IP
        # (ConnectionTimeout on the EKS test Job).
        if host == HOST:
            return [(2, 1, 6, "", ("93.184.216.34", port or 443))]
        return real_getaddrinfo(host, port, *a, **kw)

    monkeypatch.setattr(api_fetch.socket, "getaddrinfo", fake_getaddrinfo)
    real_init = httpx.AsyncClient.__init__

    def patched_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(server.handle)
        real_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", patched_init)
    return server


@pytest.fixture()
def minio(monkeypatch):
    """In-memory object store shared by the sync's upload and the ingest's read."""
    from services.runtime.activities import _s3

    stored: dict[str, bytes] = {}

    async def fake_upload(object_key: str, data: bytes) -> None:
        stored[object_key] = data

    monkeypatch.setattr(kb_sync, "_upload", fake_upload)
    monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: stored[key])
    return stored


@pytest.fixture()
def seeded(pg_store, qms, minio):
    """``(ctx, source_id, scope_id)`` with one connector source on real Postgres."""
    with pg_store._conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_scope (tenant_id, business_unit, label) "
                "VALUES (%s, NULL, %s) "
                "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
                "DO UPDATE SET label = EXCLUDED.label RETURNING id",
                (TENANT, "FPTShop"))
            scope_id = int(cur.fetchone()["id"])
        conn.commit()
        config = json.loads(json.dumps(CONFIG))
        config["defaults"]["scope_ids"] = [scope_id]
        source = source_store.create_source(
            conn, TENANT, name="QMS", kind="connector", config=config,
            created_by="finance.lead")
    return {"store": pg_store}, int(source["id"]), scope_id


def _run_sync(ctx: dict, source_id: int) -> dict:
    """Execute the sync exactly as ``KbSyncSourceWorkflow.run`` does."""
    store = ctx["store"]
    with store._conn() as conn:
        source_store.reap_stale_runs(conn, TENANT, source_id)
        run = source_store.start_run(conn, TENANT, source_id, trigger="manual",
                                     started_by="finance.lead")
    payload = {"tenant_id": TENANT, "source_id": source_id, "run_id": int(run["id"])}

    async def _go() -> dict:
        plan = await kb_sync.kb_sync_source(ctx, params=payload)
        results = []
        for item in plan["staged"]:
            base = {"external_id": item["external_id"],
                    "content_hash": item["content_hash"],
                    "verdict": item["verdict"], "restore": item.get("restore", False),
                    "record": item["record"]}
            try:
                ingested = await kb_ingest.kb_ingest_document(ctx, params=item["payload"])
            except Exception as exc:  # noqa: BLE001 — mirror the workflow's per-record catch
                results.append({**base, "status": "failed", "error": str(exc)})
                continue
            results.append({**base, "status": "ready",
                            "document_id": ingested.get("document_id")})
        return await kb_sync.kb_sync_commit(ctx, params={
            **payload, "results": results, "counts": plan["counts"],
            "errors": plan["errors"], "next_cursor": plan["next_cursor"],
            "pending_remaining": plan["pending_remaining"]})

    commit = asyncio.run(_go())
    return {"run_id": int(run["id"]), **commit}


def _documents(store, source_id: int) -> list[dict]:
    with store._conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT d.id, d.external_id, d.status, d.title, d.sync_run_id, "
                "       d.content, d.source_id "
                "FROM kb_document d JOIN kb_collection c ON c.id = d.collection_id "
                "WHERE c.tenant_id = %s AND d.source_id = %s "
                "ORDER BY d.external_id, d.id",
                (TENANT, source_id))
            return [dict(r) for r in cur.fetchall()]


def _state(store, source_id: int) -> dict[str, dict]:
    with store._conn() as conn:
        return source_store.load_state(conn, source_id, list(DOC_BODIES) + ["QMS-4"])


# ── the four runs ────────────────────────────────────────────────────────────


def test_first_sync_ingests_every_record(seeded):
    ctx, source_id, scope_id = seeded
    result = _run_sync(ctx, source_id)

    assert result["status"] == "ok"
    assert result["counts"]["new"] == 3
    assert result["counts"].get("updated", 0) == 0
    docs = _documents(ctx["store"], source_id)
    assert [d["external_id"] for d in docs] == ["QMS-1", "QMS-2", "QMS-3"]
    assert {d["status"] for d in docs} == {"ready"}
    # Lineage: source → run → document, and the content really came through Part A.
    assert all(d["sync_run_id"] == result["run_id"] for d in docs)
    assert "12 ngày phép" in docs[0]["content"]
    # Applicability came from the source defaults (deterministic, ADR-0055 §3.1).
    with ctx["store"]._conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) AS n FROM kb_applicability "
                "WHERE subject_kind = 'document' AND scope_id = %s "
                "AND subject_id = ANY(%s::bigint[])",
                (scope_id, [int(d["id"]) for d in docs]))
            assert int(cur.fetchone()["n"]) == 3
            # Lineage nguồn → văn bản → MỤC → chunk (R-19): the connector path writes
            # kb_section/kb_chunk because it goes through the SAME ingest activity as
            # an upload — not because the sync writes them itself.
            cur.execute(
                "SELECT count(*) AS sections FROM kb_section WHERE document_id = ANY(%s::bigint[])",
                ([int(d["id"]) for d in docs],))
            assert int(cur.fetchone()["sections"]) >= 3
            cur.execute(
                "SELECT count(*) AS chunks FROM kb_chunk WHERE document_id = ANY(%s::bigint[]) "
                "AND section_id IS NOT NULL",
                ([int(d["id"]) for d in docs],))
            assert int(cur.fetchone()["chunks"]) >= 3


def test_run_lineage_is_tenant_scoped(seeded):
    """TD-0303: linking a run to a document must not cross tenants."""
    ctx, source_id, _ = seeded
    result = _run_sync(ctx, source_id)
    doc_id = int(_documents(ctx["store"], source_id)[0]["id"])
    with ctx["store"]._conn() as conn:
        assert source_store.link_sync_run(conn, "long_chau", doc_id, result["run_id"]) is False
        assert source_store.link_sync_run(conn, TENANT, doc_id, result["run_id"]) is True


def test_second_sync_changes_nothing(seeded):
    """R-19 exit criterion: two consecutive runs ⇒ the second changes nothing."""
    ctx, source_id, _ = seeded
    _run_sync(ctx, source_id)
    before = _documents(ctx["store"], source_id)

    second = _run_sync(ctx, source_id)

    assert second["status"] == "ok"
    assert second["counts"]["unchanged"] == 3
    assert second["counts"].get("new", 0) == 0
    assert second["counts"].get("updated", 0) == 0
    assert second["counts"].get("archived", 0) == 0
    assert _documents(ctx["store"], source_id) == before


def test_edit_re_ingests_only_that_record_and_supersedes(seeded, qms):
    ctx, source_id, _ = seeded
    _run_sync(ctx, source_id)
    first_ids = {d["external_id"]: d["id"] for d in _documents(ctx["store"], source_id)}

    qms.edit("QMS-1", body="Điều 1. Nghỉ phép\nNhân viên được nghỉ 14 ngày phép mỗi năm.")
    third = _run_sync(ctx, source_id)

    assert third["counts"]["updated"] == 1
    assert third["counts"]["unchanged"] == 2
    docs = _documents(ctx["store"], source_id)
    by_ext: dict[str, list[dict]] = {}
    for doc in docs:
        by_ext.setdefault(doc["external_id"], []).append(doc)
    # The edited record now has two versions: old superseded, new ready.
    statuses = {d["id"]: d["status"] for d in by_ext["QMS-1"]}
    assert statuses[first_ids["QMS-1"]] == "superseded"
    live = [d for d in by_ext["QMS-1"] if d["status"] == "ready"]
    assert len(live) == 1 and "14 ngày phép" in live[0]["content"]
    # The untouched records were not re-ingested at all.
    assert [d["id"] for d in by_ext["QMS-2"]] == [first_ids["QMS-2"]]
    assert [d["id"] for d in by_ext["QMS-3"]] == [first_ids["QMS-3"]]


def test_delete_at_source_archives_and_is_idempotent(seeded, qms):
    ctx, source_id, _ = seeded
    _run_sync(ctx, source_id)

    qms.mark_deleted("QMS-2")
    fourth = _run_sync(ctx, source_id)

    assert fourth["counts"]["archived"] == 1
    archived = [d for d in _documents(ctx["store"], source_id)
                if d["external_id"] == "QMS-2"]
    assert [d["status"] for d in archived] == ["archived"]
    assert _state(ctx["store"], source_id)["QMS-2"]["deleted_at"] is not None

    fifth = _run_sync(ctx, source_id)
    assert fifth["counts"].get("archived", 0) == 0
    assert fifth["counts"]["unchanged"] == 3


def test_undeleted_record_comes_back(seeded, qms):
    ctx, source_id, _ = seeded
    _run_sync(ctx, source_id)
    qms.mark_deleted("QMS-2")
    _run_sync(ctx, source_id)
    qms.records["QMS-2"]["deleted"] = False

    again = _run_sync(ctx, source_id)

    assert again["counts"]["new"] == 1
    live = [d for d in _documents(ctx["store"], source_id)
            if d["external_id"] == "QMS-2" and d["status"] == "ready"]
    assert len(live) == 1
    assert _state(ctx["store"], source_id)["QMS-2"]["deleted_at"] is None


# ── hash is the authority, not the advertised version ───────────────────────


def test_unadvertised_change_needs_a_full_pass(seeded, qms):
    """A source that edits a document WITHOUT bumping its version.

    Documented contract: an INCREMENTAL pass trusts the advertised change signal
    (it has to — a record whose ``modifiedAt`` never moves would not even appear in
    an ``updated_since`` listing), so the edit is reported ``unchanged``. The
    operator's remedy is "sync lại từ đầu" (``reset_cursor``): a FULL pass ignores
    the signal, re-downloads and compares by CONTENT, and catches it.
    """
    ctx, source_id, _ = seeded
    _run_sync(ctx, source_id)

    qms.edit("QMS-3", body="Điều 3. Thủ tục\nGửi đơn trước 5 ngày làm việc.",
             bump_version=False)
    incremental = _run_sync(ctx, source_id)
    assert incremental["counts"]["unchanged"] == 3
    assert incremental["counts"].get("updated", 0) == 0

    with ctx["store"]._conn() as conn:
        source_store.update_source(conn, TENANT, source_id, clear_cursor=True)
    full = _run_sync(ctx, source_id)

    assert full["counts"]["updated"] == 1
    assert full["counts"]["unchanged"] == 2
    live = [d for d in _documents(ctx["store"], source_id)
            if d["external_id"] == "QMS-3" and d["status"] == "ready"]
    assert len(live) == 1 and "5 ngày làm việc" in live[0]["content"]


def test_unchanged_bytes_with_no_version_do_not_re_ingest(seeded, qms):
    ctx, source_id, _ = seeded
    for key in qms.records:
        qms.records[key].pop("rev")
        qms.records[key].pop("modifiedAt")
    _run_sync(ctx, source_id)
    before = _documents(ctx["store"], source_id)

    second = _run_sync(ctx, source_id)

    assert second["counts"]["unchanged"] == 3
    assert _documents(ctx["store"], source_id) == before


# ── vanished records: only a full listing may archive ───────────────────────


def test_vanished_record_is_archived_on_a_full_listing(seeded, qms):
    ctx, source_id, _ = seeded
    _run_sync(ctx, source_id)
    # Drop the watermark so the next listing is a FULL pass (what the admin screen's
    # "sync lại từ đầu" does via reset_cursor).
    with ctx["store"]._conn() as conn:
        source_store.update_source(conn, TENANT, source_id, clear_cursor=True)
    qms.drop("QMS-3")

    result = _run_sync(ctx, source_id)

    assert result["counts"]["archived"] == 1
    gone = [d for d in _documents(ctx["store"], source_id)
            if d["external_id"] == "QMS-3"]
    assert [d["status"] for d in gone] == ["archived"]


def test_incremental_listing_never_archives_an_omitted_record(seeded, qms):
    """On an incremental pass, absence means "did not change" — not "deleted"."""
    ctx, source_id, _ = seeded
    _run_sync(ctx, source_id)
    with ctx["store"]._conn() as conn:
        source = source_store.get_source(conn, TENANT, source_id)
    assert source["sync_cursor"], "the first run must leave a watermark"
    qms.drop("QMS-3")

    result = _run_sync(ctx, source_id)

    assert result["counts"].get("archived", 0) == 0
    assert all(d["status"] == "ready"
               for d in _documents(ctx["store"], source_id)
               if d["external_id"] == "QMS-3")


# ── run journal + concurrency guard ─────────────────────────────────────────


def test_run_journal_records_each_report(seeded, qms):
    ctx, source_id, _ = seeded
    _run_sync(ctx, source_id)
    qms.edit("QMS-1", body="Điều 1. Nghỉ phép\nNhân viên được nghỉ 15 ngày.")
    _run_sync(ctx, source_id)

    with ctx["store"]._conn() as conn:
        runs = source_store.list_runs(conn, TENANT, source_id)
    assert len(runs) == 2
    assert [r["status"] for r in runs] == ["ok", "ok"]
    assert runs[0]["counts"]["updated"] == 1          # newest first
    assert runs[1]["counts"]["new"] == 3
    assert runs[0]["finished_at"] is not None


def test_only_one_run_in_flight_per_source(seeded):
    ctx, source_id, _ = seeded
    with ctx["store"]._conn() as conn:
        source_store.start_run(conn, TENANT, source_id)
        with pytest.raises(ValueError):
            source_store.start_run(conn, TENANT, source_id)


def test_stale_run_is_reaped(seeded):
    ctx, source_id, _ = seeded
    with ctx["store"]._conn() as conn:
        run = source_store.start_run(conn, TENANT, source_id)
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_sync_run SET started_at = NOW() - interval '1 day' "
                        "WHERE id = %s", (int(run["id"]),))
        conn.commit()
        assert source_store.reap_stale_runs(conn, TENANT, source_id) == 1
        conn.commit()
        # The in-flight index is free again.
        source_store.start_run(conn, TENANT, source_id)


def test_failed_fetch_is_reported_not_fatal(seeded, qms, monkeypatch):
    """One broken record must not abort the whole sync (ADR-0055 §2 report)."""
    ctx, source_id, _ = seeded
    from services.runtime.knowledge.connectors.base import ConnectorError
    from services.runtime.knowledge.connectors.rest import RestConnector

    real_fetch = RestConnector.fetch

    async def flaky(self, record):
        if record.external_id == "QMS-2":
            raise ConnectorError("nguồn lỗi", reason="http")
        return await real_fetch(self, record)

    monkeypatch.setattr(RestConnector, "fetch", flaky)
    result = _run_sync(ctx, source_id)

    assert result["status"] == "partial"
    assert result["counts"]["failed"] == 1
    assert result["counts"]["new"] == 2
    assert any(e["external_id"] == "QMS-2" for e in result["errors"])
    # A failed record keeps no cursor advance for itself but leaves a diagnosis.
    assert "nguồn lỗi" in (_state(ctx["store"], source_id)["QMS-2"]["last_error"] or "")


def test_partial_run_does_not_advance_the_cursor(seeded, qms, monkeypatch):
    ctx, source_id, _ = seeded
    from services.runtime.knowledge.connectors.base import ConnectorError
    from services.runtime.knowledge.connectors.rest import RestConnector

    async def always_fails(self, record):
        raise ConnectorError("nguồn lỗi", reason="http")

    monkeypatch.setattr(RestConnector, "fetch", always_fails)
    _run_sync(ctx, source_id)

    with ctx["store"]._conn() as conn:
        assert source_store.get_source(conn, TENANT, source_id)["sync_cursor"] is None


# ── boundary: the stand-in must match the real workflow ─────────────────────


def test_workflow_names_match_registry():
    from services.runtime import kb_ingest_workflow, kb_sync_workflow
    from services.runtime.activities import REGISTRY

    assert kb_sync_workflow.KB_SYNC_ACTIVITY_NAME == kb_sync.KB_SYNC_ACTIVITY
    assert (kb_sync_workflow.KB_SYNC_COMMIT_ACTIVITY_NAME
            == kb_sync.KB_SYNC_COMMIT_ACTIVITY)
    assert (kb_sync_workflow.KB_INGEST_CHILD_WORKFLOW
            == kb_ingest_workflow.KB_INGEST_WORKFLOW)
    assert kb_sync.KB_SYNC_ACTIVITY in REGISTRY
    assert kb_sync.KB_SYNC_COMMIT_ACTIVITY in REGISTRY


def test_sync_workflow_is_registered_on_the_worker():
    from services.runtime.kb_sync_workflow import KB_SYNC_WORKFLOWS, KbSyncSourceWorkflow

    assert KbSyncSourceWorkflow in KB_SYNC_WORKFLOWS


def test_schema_version_covers_the_sync_tables(pg_store):
    """The v6 stamp must be in the DB, else ``schema_complete`` would skip the DDL."""
    from services.runtime.migrations.knowledge_policy_kb import (
        SCHEMA_VERSION, schema_complete,
    )

    with pg_store._conn() as conn:
        assert schema_complete(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT max(version) AS v FROM kb_schema_state")
            assert int(cur.fetchone()["v"]) >= SCHEMA_VERSION >= 6


def test_sync_report_outcome_keys_match_the_migration():
    from services.runtime.migrations.knowledge_policy_kb_sources import SYNC_OUTCOMES

    assert tuple(sync_runner.OUTCOMES) == SYNC_OUTCOMES
