"""R-17 — a KB document whose source is a QMS LINK, in two honest branches.

Runs on the per-test PostgreSQL clone (``AGENTOS_DB_URL`` points at it), so the
rows, the retrieval probe and the ingest job are all real.

Red-when-removed map (each group fails if its fix is reverted):

* ``TestGateway``   — the fetch goes through ``tools.http_gateway`` with the SSRF
                      guard and ``redirect='reject'``. Call ``httpx`` directly, or
                      relax the policy, and ``…blocks_internal_address`` /
                      ``…rejects_redirects`` go red (this is the spec's named R-17
                      red-when-removed test).
* ``TestLinkOnly``  — an unfetchable link becomes ``status='link_only'`` with the
                      REASON stored, and never becomes evidence: drop the status (or
                      make it ``ready``) and ``…is_never_retrieved`` fails even
                      though the row has a chunk.
* ``TestIngest``    — a fetchable link takes the ORDINARY upload path (object key,
                      job row, workflow payload). Mint a second pipeline and the
                      key/job/payload assertions fail.
* ``TestRoutes``    — auth default-deny + no ``/api`` prefix (§5.6).

WIRING NOTE (read before "why a local app?"): ``routes_kb_doc_link.router`` is
mounted with ONE ``include_router`` line in ``routes_kb_admin``. That line LANDED
(``docs/_handoff/kb-quality-wave-2-fix-wiring.md``); until it did, every test here
passed while the endpoint answered 404 in the running API, which is why the suite
now pins the registration itself — ``test_the_router_is_registered_on_the_real_app``
and ``test_the_real_app_answers_the_auth_gate_not_404`` go through
``services.api.app``. The rest keep mounting the SAME router object on a local app:
faster, and independent of unrelated app-boot state.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from types import SimpleNamespace

from services.api import _kb_upload as kbup
from services.api import routes_kb_doc_link
from services.api._kb_db import kb_connection
from services.runtime.activities.api_fetch import ApiFetchError
from services.runtime.tools import http_gateway

from ._kb_doc_fixtures import ADMIN, READER, TENANT, doc, hdr, scope

QMS_URL = "https://qms.example.invalid/documents/QD-2026-015.pdf"
PDF_BYTES = b"%PDF-1.4 noi dung quy dinh nghi phep"


@pytest.fixture()
def client():
    """The router on its own app — see the WIRING NOTE in the module docstring."""
    app = FastAPI()
    app.include_router(routes_kb_doc_link.router)
    return TestClient(app, raise_server_exceptions=False)


class FakeTemporal:
    def __init__(self) -> None:
        self.started: list[dict] = []

    async def start_workflow(self, name, payload, *, id, task_queue):  # noqa: A002
        self.started.append({"name": name, "payload": payload, "id": id})
        return SimpleNamespace(id=id)


@pytest.fixture()
def ingest_env(monkeypatch):
    """Fake MinIO + Temporal at the seams production imports (same as the upload
    tests), so the ingest branch is exercised without an object store."""
    from services.runtime.activities import _s3

    stored: dict[str, bytes] = {}
    monkeypatch.setattr(_s3, "upload_to_s3",
                        lambda key, data: stored.__setitem__(key, data))
    monkeypatch.setattr(_s3, "_s3_object_exists", lambda key: key in stored)
    temporal = FakeTemporal()

    async def fake_client():
        return temporal

    monkeypatch.setattr(routes_kb_doc_link, "_temporal_client", fake_client)
    return SimpleNamespace(stored=stored, temporal=temporal)


class GatewaySpy:
    """Stands in for ``http_gateway.fetch`` and records how it was called.

    Patched at the gateway function itself (not at ``httpx``) so a caller that
    stopped using the gateway would record NOTHING — which is what
    ``test_link_only_mode_never_fetches`` and the policy assertions rely on.
    """

    def __init__(self, *, result=None, error: Exception | None = None) -> None:
        self.result, self.error, self.calls = result, error, []

    async def __call__(self, client, method, raw_url, *, cap, policy=None, **kw):
        self.calls.append({"method": method, "url": raw_url, "cap": cap,
                           "policy": policy})
        if self.error is not None:
            raise self.error
        return self.result


def _spy(monkeypatch, *, status=200, body=PDF_BYTES,
         content_type="application/pdf", error=None) -> GatewaySpy:
    spy = GatewaySpy(
        result=http_gateway.HttpFetchResult(
            status_code=status, body=body, content_type=content_type,
            final_url=QMS_URL),
        error=error)
    monkeypatch.setattr(http_gateway, "fetch", spy)
    return spy


def _post(client, **body):
    payload = {"url": QMS_URL, **body}
    return client.post("/kb/documents/link", json=payload, headers=hdr(ADMIN))


def _documents(status: str | None = None) -> list[dict]:
    where = "AND d.status = %s" if status else ""
    params = (TENANT, status) if status else (TENANT,)
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT d.id, d.status, d.external_url, d.error_code, d.title, d.hash, "
            "       d.source_uri, d.object_key "
            "FROM kb_document d JOIN kb_collection col ON col.id = d.collection_id "
            f"WHERE col.tenant_id = %s {where} ORDER BY d.id",
            params)
        return [dict(r) for r in cur.fetchall()]


# ── the gateway is the only outbound door ────────────────────────────────────


class TestGateway:
    def test_link_ingest_blocks_internal_address(self, client):
        """R-17's named red-when-removed test: the SSRF guard is REAL here — no
        gateway stub — so a link-local/metadata address is refused before a byte is
        read, and the refusal is NOT quietly stored as a link-only document."""
        res = client.post("/kb/documents/link", headers=hdr(ADMIN),
                          json={"url": "https://169.254.169.254/latest/doc.pdf"})
        assert res.status_code == 422, res.text
        assert res.json()["detail"]["error"] == "LINK_ADDRESS_BLOCKED"
        assert _documents() == [], "a blocked address must not leave a row behind"

    @pytest.mark.parametrize("url", ["https://127.0.0.1/doc.pdf",
                                     "https://10.1.2.3/qms/doc.pdf"])
    def test_private_and_loopback_are_blocked_too(self, client, url):
        res = client.post("/kb/documents/link", headers=hdr(ADMIN), json={"url": url})
        assert res.status_code == 422
        assert res.json()["detail"]["error"] == "LINK_ADDRESS_BLOCKED"

    def test_the_policy_rejects_redirects(self, client, monkeypatch):
        """A QMS behind SSO answers 302 to a login page; following it would ingest
        that page as policy text. The policy must stay ``reject``."""
        spy = _spy(monkeypatch)
        _post(client, mode="auto", scope_ids=[scope()])
        assert spy.calls, "the gateway must be the thing that fetches"
        policy = spy.calls[0]["policy"]
        assert policy.redirect == "reject"
        assert spy.calls[0]["cap"] > 0, "the body must be byte-bounded"

    def test_link_only_mode_never_fetches(self, client, monkeypatch):
        spy = _spy(monkeypatch)
        res = _post(client, mode="link_only", scope_ids=[scope()])
        assert res.status_code == 200, res.text
        assert spy.calls == [], "mode=link_only must not touch the network"

    def test_an_unknown_mode_is_refused(self, client):
        res = _post(client, mode="guess")
        assert res.status_code == 422

    @pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x",
                                     "ftp://qms.example/doc.pdf", "",
                                     "https://qms.example/a b.pdf"])
    def test_only_http_links_are_accepted(self, client, url):
        res = client.post("/kb/documents/link", headers=hdr(ADMIN), json={"url": url})
        assert res.status_code == 422, url
        assert _documents() == []


# ── branch (b): metadata + link, never an answer ─────────────────────────────


class TestLinkOnly:
    def test_requested_link_only_stores_the_link_and_the_reason(self, client):
        scope_id = scope()
        res = _post(client, mode="link_only", title="Quy định nghỉ phép",
                    doc_code="QĐ-2026-015", scope_ids=[scope_id],
                    owner_contact="nhansu@example.com")
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["mode"] == "link_only" and body["status"] == "link_only"
        assert body["job_id"] is None and body["document_id"]
        assert body["external_url"] == QMS_URL
        assert body["reason"] == kbup.LINK_REASON_CHOSEN
        assert "chưa có nội dung" in body["reason_text"]
        rows = _documents()
        assert len(rows) == 1
        assert rows[0]["status"] == "link_only"
        assert rows[0]["external_url"] == QMS_URL
        assert rows[0]["source_uri"] == QMS_URL
        assert rows[0]["object_key"] is None, "there is no original file to store"
        assert rows[0]["error_code"] == kbup.LINK_REASON_CHOSEN

    def test_the_title_defaults_to_the_link(self, client):
        res = _post(client, mode="link_only", scope_ids=[scope()])
        assert res.json()["document"]["title"] == "QD 2026 015"

    def test_audience_and_scope_land_so_it_is_manageable(self, client):
        scope_id = scope()
        document = _post(client, mode="link_only",
                         scope_ids=[scope_id]).json()["document"]
        assert document["audience"] == [{"kind": "all", "value": ""}]
        assert [s["id"] for s in document["scopes"]] == [scope_id]
        assert document["chunk_count"] == 0

    def test_it_shows_up_on_the_admin_screen(self, client):
        """"không bao giờ là căn cứ, nhưng tìm thấy ở màn quản trị" — the admin list
        read is the EXISTING endpoint + the existing ``?status=`` filter, so the row
        is findable with no new query (and the held-work index covers it)."""
        _post(client, mode="link_only", scope_ids=[scope()])
        from services.api import _kb_db as kbdb

        with kb_connection() as conn:
            listed = kbdb.list_documents(conn, TENANT, status="link_only")
            total = kbdb.count_documents(conn, TENANT, status="link_only")
        assert total == len(listed) == 1
        assert listed[0]["external_url"] == QMS_URL

    def test_a_link_only_document_is_never_retrieved(self, client):
        """The guarantee that matters: even WITH a chunk, a ``link_only`` row cannot
        become evidence, because ``status='ready'`` is the retrieval predicate.

        The chunk is copied from a real ingested document (same text, same
        embedding), and audience/scope/effective-window are all open — so status is
        the ONLY thing holding it out. Flip it to ``ready`` and this test fails,
        which is exactly the silent-wrong R-17 must not allow."""
        from services.runtime.knowledge.retrieve import KnowledgeRetriever

        scope_id = scope()
        ready_id = doc(scope_id=scope_id, title="Quy định gốc")
        link_id = _post(client, mode="link_only", title="Bản trên QMS",
                        scope_ids=[scope_id]).json()["document_id"]
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO kb_chunk (document_id, ord, text, embedding, "
                    "metadata, section_path) "
                    "SELECT %s, 0, c.text, c.embedding, c.metadata, c.section_path "
                    "FROM kb_chunk c WHERE c.document_id = %s ORDER BY c.ord LIMIT 1",
                    (link_id, ready_id))
            conn.commit()
            hits = KnowledgeRetriever(conn, TENANT).search(
                "nghỉ phép hằng năm", groups=[], roles=[], top_n=10)
        assert hits, "the ready document must still answer"
        found = {h["document_id"] for h in hits}
        assert ready_id in found
        assert link_id not in found, "a link-only document must never be evidence"

    @pytest.mark.parametrize("status,expected_reason", [
        (401, kbup.LINK_REASON_AUTH),
        (403, kbup.LINK_REASON_AUTH),
        (404, kbup.LINK_REASON_UNREACHABLE),
        (500, kbup.LINK_REASON_UNREACHABLE),
    ])
    def test_an_unreachable_link_degrades_with_an_honest_reason(
            self, client, monkeypatch, status, expected_reason):
        _spy(monkeypatch, status=status, body=b"nope")
        body = _post(client, scope_ids=[scope()]).json()
        assert body["mode"] == "link_only"
        assert body["reason"] == expected_reason
        assert _documents()[0]["error_code"] == expected_reason

    def test_a_redirect_becomes_link_only_not_a_login_page(self, client, monkeypatch):
        _spy(monkeypatch, error=ApiFetchError("redirect bị chặn", reason="redirect"))
        body = _post(client, scope_ids=[scope()]).json()
        assert body["reason"] == kbup.LINK_REASON_REDIRECT
        assert "đăng nhập" in body["reason_text"]
        assert _documents()[0]["status"] == "link_only"

    def test_an_oversize_link_becomes_link_only(self, client, monkeypatch):
        _spy(monkeypatch, error=ApiFetchError("quá lớn", reason="oversize"))
        assert _post(client, scope_ids=[scope()]).json()["reason"] == \
            kbup.LINK_REASON_OVERSIZE

    def test_content_kb_cannot_read_becomes_link_only(self, client, monkeypatch):
        """An extensionless URL serving an image is reached but is not a readable
        document — the row says so instead of ingesting bytes nothing can parse.

        Extensionless on purpose: classification order is (đuôi → content-type →
        sniff), the same order the multipart upload uses, so a URL that DOES end in
        ``.pdf`` is taken at its word and a wrong body fails loudly in ingest
        (``status='failed'``) rather than being renamed behind the admin's back —
        renaming by content-type is how an SSO login page served at ``/doc.pdf``
        would get ingested as a readable HTML policy."""
        _spy(monkeypatch, body=b"\x89PNG\r\n\x1a\n", content_type="image/png")
        res = client.post("/kb/documents/link", headers=hdr(ADMIN), json={
            "url": "https://qms.example.invalid/qms/open", "scope_ids": [scope()]})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["reason"] == kbup.LINK_REASON_NOT_DOCUMENT
        assert "không phải văn bản đọc được" in body["reason_text"]
        assert _documents()[0]["status"] == "link_only"

    def test_an_empty_body_is_not_an_ingest(self, client, monkeypatch):
        _spy(monkeypatch, body=b"")
        assert _post(client, scope_ids=[scope()]).json()["reason"] == \
            kbup.LINK_REASON_UNREACHABLE

    def test_the_same_link_twice_is_detectable(self, client):
        """``hash`` is the hash OF THE URL, so re-adding the same link is findable by
        the existing duplicate check instead of silently stacking rows."""
        from services.runtime.knowledge import doc_ingest

        scope_id = scope()
        first = _post(client, mode="link_only", scope_ids=[scope_id]).json()
        rows = _documents()
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT collection_id FROM kb_document WHERE id = %s",
                        (first["document_id"],))
            collection_id = int(cur.fetchone()["collection_id"])
        with kb_connection() as conn:
            # ``find_duplicate`` returns ``{"id", "status", "title"}`` since v2 R-29.
            dup = doc_ingest.find_duplicate(conn, collection_id, rows[0]["hash"])
        assert dup is not None and dup["id"] == first["document_id"]
        assert dup["status"] == "link_only"

    def test_a_category_from_another_tenant_is_refused(self, client):
        res = _post(client, mode="link_only", scope_ids=[scope()],
                    category_id=987654)
        assert res.status_code == 422
        assert _documents() == []

    def test_a_backwards_effective_window_is_refused(self, client):
        res = _post(client, mode="link_only", scope_ids=[scope()],
                    effective_from="2026-05-01", effective_to="2026-01-01")
        assert res.status_code == 422
        assert _documents() == []


# ── branch (a): the ordinary ingest path ─────────────────────────────────────


class TestIngest:
    def test_a_fetchable_link_is_ingested_like_an_upload(
            self, client, monkeypatch, ingest_env):
        _spy(monkeypatch)
        scope_id = scope()
        res = _post(client, title="Quy định nghỉ phép", doc_code="QĐ-2026-015",
                    scope_ids=[scope_id], effective_from="2026-01-01")
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["mode"] == "ingest" and body["status"] == "processing"
        assert body["document_id"] is None and body["job_id"]
        assert body["reason"] is None
        # the object key is the SAME shape the multipart upload produces
        assert len(ingest_env.stored) == 1
        key = next(iter(ingest_env.stored))
        assert key.startswith(f"kb/{TENANT}/") and key.endswith(".pdf")
        assert ingest_env.stored[key] == PDF_BYTES
        # the job row exists, so the admin can poll GET /kb/jobs/{id}
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT id, tenant_id, object_key, title FROM kb_ingest_job "
                        "WHERE id = %s", (body["job_id"],))
            job = dict(cur.fetchone())
        assert job["tenant_id"] == TENANT and job["object_key"] == key
        # …and the workflow payload carries the link as the source
        payload = ingest_env.temporal.started[0]["payload"]
        assert payload["external_url"] == QMS_URL
        assert payload["source_uri"] == QMS_URL
        assert payload["scope_ids"] == [scope_id]
        assert payload["audience"] == [{"kind": "all", "value": ""}]
        assert payload["doc_code"] == "QĐ-2026-015"

    def test_an_extensionless_url_uses_the_served_content_type(
            self, client, monkeypatch, ingest_env):
        """"/qms/doc?id=15" has no extension; the server's Content-Type decides, so
        the object key still gets a suffix the ingest pipeline can read."""
        _spy(monkeypatch)
        res = client.post("/kb/documents/link", headers=hdr(ADMIN), json={
            "url": "https://qms.example.invalid/qms/doc", "scope_ids": [scope()]})
        assert res.status_code == 200, res.text
        assert res.json()["mode"] == "ingest"
        assert next(iter(ingest_env.stored)).endswith(".pdf")

    def test_an_oversize_body_is_refused_by_the_shared_cap(
            self, client, monkeypatch, ingest_env):
        """The byte cap is the SAME ``validate_size`` the upload uses — a link must
        not be a way around it."""
        _spy(monkeypatch, body=b"%PDF-1.4 " + b"x" * (26 * 1024 * 1024))
        res = _post(client, scope_ids=[scope()])
        assert res.status_code == 413
        assert ingest_env.stored == {}

    def test_no_temporal_means_no_accepted_upload(self, client, monkeypatch):
        """There is no non-durable KB ingest path: refuse rather than accept a job
        that would never run (the upload route's contract, reused)."""
        _spy(monkeypatch)
        from services.runtime.activities import _s3

        monkeypatch.setattr(_s3, "upload_to_s3", lambda key, data: None)
        monkeypatch.setattr(_s3, "_s3_object_exists", lambda key: True)

        async def no_client():
            return None

        monkeypatch.setattr(routes_kb_doc_link, "_temporal_client", no_client)
        res = _post(client, scope_ids=[scope()])
        assert res.status_code == 503
        assert res.json()["detail"]["error"] == "TEMPORAL_UNAVAILABLE"


# ── the HTTP surface ─────────────────────────────────────────────────────────


class TestRoutes:
    def test_requires_a_token(self, client):
        assert client.post("/kb/documents/link",
                           json={"url": QMS_URL}).status_code == 401

    def test_requires_kb_admin(self, client):
        res = client.post("/kb/documents/link", headers=hdr(READER),
                          json={"url": QMS_URL, "mode": "link_only"})
        assert res.status_code == 403
        assert _documents() == []

    def test_the_path_carries_no_api_prefix(self):
        """§5.6 — the ingress strips ``/api``, so a route registered WITH it is
        unreachable. Pins the shape the ``include_router`` line must keep."""
        paths = [r.path for r in routes_kb_doc_link.router.routes]
        assert paths == ["/kb/documents/link"]
        assert not any(p.startswith("/api") for p in paths)

    def test_the_router_is_registered_on_the_real_app(self):
        """The endpoint EXISTS for a caller — the wiring, not the handler.

        Every other test in this file mounts the router on a local app, so all 34
        passed while ``POST /kb/documents/link`` answered 404 in the running API
        (handoff 2-H §6.1: the one-line registration was owed by another slice).
        Red when that line is removed from ``routes_kb_admin``.
        """
        from services.api import routes_kb_admin

        admin_paths = {r.path for r in routes_kb_admin.router.routes}
        assert "/kb/documents/link" in admin_paths, \
            "R-17 router not included in routes_kb_admin → the endpoint does not exist"
        assert not [p for p in admin_paths if p.startswith("/api/")]

    def test_the_real_app_answers_the_auth_gate_not_404(self):
        """404 is what an unregistered path gives; 401 proves it resolves."""
        from services.api.app import app as real_app

        with TestClient(real_app, raise_server_exceptions=False) as real:
            assert real.post("/kb/documents/link", json={"url": QMS_URL}).status_code == 401
            res = real.post("/kb/documents/link", headers=hdr(READER),
                            json={"url": QMS_URL, "mode": "link_only"})
            assert res.status_code == 403
