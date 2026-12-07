"""R-17 — a KB document whose source is a QMS LINK, read ONCE at upload (v2 R-33).

Runs on the per-test PostgreSQL clone (``AGENTOS_DB_URL`` points at it), so the
rows, the retrieval probe and the ingest job are all real.

Red-when-removed map (each group fails if its fix is reverted):

* ``TestGateway``   — the fetch goes through ``tools.http_gateway`` with the SSRF
                      guard and ``redirect='reject'``. Call ``httpx`` directly, or
                      relax the policy, and ``…blocks_internal_address`` /
                      ``…rejects_redirects`` go red (this is the spec's named R-17
                      red-when-removed test).
* ``TestUnreadable`` — spec kb-doc-faq-lifecycle v2 R-33 (B OQ-12): an unreadable
                      link is a 422 ``QMS_UNREADABLE`` with the REASON and the remedy,
                      and NO row is created (the old ``link_only`` branch is gone).
* ``TestIngest``    — a fetchable link takes the ORDINARY upload path (object key,
                      job row, workflow payload). Mint a second pipeline and the
                      key/job/payload assertions fail.
* ``TestRoutes``    — auth default-deny + no ``/api`` prefix (§5.6).
* ``TestTooLargeText`` — the 413 sentence is in MB + "nén hoặc tách" (MR !1089);
                      revert ``too_large_text`` to byte counts and it goes red.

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

import json

import pytest
from fastapi.testclient import TestClient
from types import SimpleNamespace

from services.api import _kb_upload as kbup
from services.api import routes_kb_doc_link
from services.api._kb_db import kb_connection
from services.runtime.activities.api_fetch import ApiFetchError
from services.runtime.tools import http_gateway

from ._isolated_app import isolated_app
from ._kb_doc_fixtures import ADMIN, READER, TENANT, UPLOADER, doc, hdr, scope, upload_category

QMS_URL = "https://qms.example.invalid/documents/QD-2026-015.pdf"
PDF_BYTES = b"%PDF-1.4 noi dung quy dinh nghi phep"


@pytest.fixture()
def client():
    """The router on its own app — see the WIRING NOTE in the module docstring."""
    return TestClient(isolated_app(routes_kb_doc_link.router), raise_server_exceptions=False)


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


#: v2 R-28: the effective date and the document code are required on every upload door.
REQUIRED = {"effective_from": "2026-01-01", "doc_code": "QĐ-2026-015"}


def _required() -> dict:
    """:data:`REQUIRED` + an ``hr`` category — where :data:`UPLOADER` may add (R-4)."""
    return {**REQUIRED, "category_id": upload_category()}


def _post(client, **body):
    """As a Cấp 1 of ``hr`` into an ``hr`` category (v2 R-4 / D-15)."""
    payload = {"url": QMS_URL, **_required(), **body}
    return client.post("/kb/documents/link", json=payload, headers=hdr(UPLOADER))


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
        res = client.post("/kb/documents/link", headers=hdr(UPLOADER),
                          json={"url": "https://169.254.169.254/latest/doc.pdf", **_required()})
        assert res.status_code == 422, res.text
        assert res.json()["detail"]["error"] == "LINK_ADDRESS_BLOCKED"
        assert _documents() == [], "a blocked address must not leave a row behind"

    @pytest.mark.parametrize("url", ["https://127.0.0.1/doc.pdf",
                                     "https://10.1.2.3/qms/doc.pdf"])
    def test_private_and_loopback_are_blocked_too(self, client, url):
        res = client.post("/kb/documents/link", headers=hdr(UPLOADER),
                          json={"url": url, **_required()})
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

    def test_link_only_mode_is_refused_and_never_fetches(self, client, monkeypatch):
        spy = _spy(monkeypatch)
        res = _post(client, mode="link_only", scope_ids=[scope()])
        assert res.status_code == 422, res.text
        assert spy.calls == [], "a refused mode must not touch the network"
        assert _documents() == []

    def test_an_unknown_mode_is_refused(self, client):
        res = _post(client, mode="guess")
        assert res.status_code == 422

    @pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x",
                                     "ftp://qms.example/doc.pdf", "",
                                     "https://qms.example/a b.pdf"])
    def test_only_http_links_are_accepted(self, client, url):
        res = client.post("/kb/documents/link", headers=hdr(UPLOADER),
                          json={"url": url, **_required()})
        assert res.status_code == 422, url
        assert _documents() == []


# ── unreadable ⇒ 422, nothing stored (v2 R-33) ───────────────────────────────


def _unreadable(res, reason: str) -> None:
    assert res.status_code == 422, res.text
    detail = res.json()["detail"]
    assert (detail["error"], detail["reason"]) == ("QMS_UNREADABLE", reason)
    assert detail["reason_text"] == kbup.LINK_REASON_TEXT[reason]
    assert "tải tệp" in detail["message_vi"], "the remedy (upload the file) is named"
    assert _documents() == [], "an unreadable link never leaves a row behind"


class TestUnreadable:
    @pytest.mark.parametrize("status,expected_reason", [
        (401, kbup.LINK_REASON_AUTH),
        (403, kbup.LINK_REASON_AUTH),
        (404, kbup.LINK_REASON_NOT_FOUND),
        (410, kbup.LINK_REASON_NOT_FOUND),
        (500, kbup.LINK_REASON_UNREACHABLE),
    ])
    def test_an_unreachable_link_is_422_with_an_honest_reason(
            self, client, monkeypatch, status, expected_reason):
        _spy(monkeypatch, status=status, body=b"nope")
        _unreadable(_post(client, scope_ids=[scope()]), expected_reason)

    def test_a_redirect_is_422_not_a_login_page(self, client, monkeypatch):
        _spy(monkeypatch, error=ApiFetchError("redirect bị chặn", reason="redirect"))
        res = _post(client, scope_ids=[scope()])
        _unreadable(res, kbup.LINK_REASON_REDIRECT)
        assert "đăng nhập" in res.json()["detail"]["reason_text"]

    def test_an_oversize_link_is_422(self, client, monkeypatch):
        _spy(monkeypatch, error=ApiFetchError("quá lớn", reason="oversize"))
        _unreadable(_post(client, scope_ids=[scope()]), kbup.LINK_REASON_OVERSIZE)

    def test_content_kb_cannot_read_is_422(self, client, monkeypatch):
        """An extensionless URL serving an image is reached but is not a readable
        document ("không có chữ"). Extensionless on purpose: classification order is
        (đuôi → content-type → sniff), the same order the multipart upload uses."""
        _spy(monkeypatch, body=b"\x89PNG\r\n\x1a\n", content_type="image/png")
        res = client.post("/kb/documents/link", headers=hdr(UPLOADER), json={
            "url": "https://qms.example.invalid/qms/open", "scope_ids": [scope()],
            **_required()})
        _unreadable(res, kbup.LINK_REASON_NOT_DOCUMENT)

    def test_an_empty_body_is_not_an_ingest(self, client, monkeypatch):
        _spy(monkeypatch, body=b"")
        _unreadable(_post(client, scope_ids=[scope()]), kbup.LINK_REASON_UNREACHABLE)

    @pytest.mark.parametrize("missing,code", [("effective_from", "EFFECTIVE_FROM_REQUIRED"),
                                              ("doc_code", "DOC_CODE_REQUIRED")])
    def test_date_and_code_are_required_before_any_fetch(
            self, client, monkeypatch, missing, code):
        spy = _spy(monkeypatch)
        res = _post(client, scope_ids=[scope()], **{missing: None})
        assert res.status_code == 422 and res.json()["detail"]["error"] == code
        assert spy.calls == [] and _documents() == []

    def test_a_category_from_another_tenant_is_refused(self, client, monkeypatch):
        _spy(monkeypatch)
        res = _post(client, scope_ids=[scope()], category_id=987654)
        assert res.status_code == 422
        assert _documents() == []

    def test_a_backwards_effective_window_is_refused(self, client):
        res = _post(client, scope_ids=[scope()],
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
        res = client.post("/kb/documents/link", headers=hdr(UPLOADER), json={
            "url": "https://qms.example.invalid/qms/doc", "scope_ids": [scope()],
            **_required()})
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
        # MR !1089 review: the sentence the uploader reads is in MB with what to do,
        # never raw byte counts (shown verbatim by the Portal, uploadProblem).
        text = json.dumps(res.json(), ensure_ascii=False)
        assert "FILE_TOO_LARGE" in text
        # 9-byte PDF header + 26 MB ⇒ the size rounds UP to 26,1 MB (never under-states it).
        assert "Tệp 26,1 MB vượt giới hạn 10 MB cho định dạng PDF" in text
        assert "nén tệp hoặc tách" in text
        assert "byte" not in text


class TestTooLargeText:
    """413 ``detail`` of ``_kb_upload.validate_size`` (MR !1089 review, HR feedback 1.1)."""

    MB = 1024 * 1024

    @pytest.mark.parametrize("size,limit,want", [
        (26 * MB, 10 * MB, "Tệp 26 MB vượt giới hạn 10 MB cho định dạng PDF"),
        (12 * MB + 300 * 1024, 10 * MB, "Tệp 12,3 MB vượt giới hạn 10 MB cho định dạng PDF"),
        # one byte over: the size rounds UP, the limit DOWN — never "10 MB vượt 10 MB"
        (10 * MB + 1, 10 * MB, "Tệp 10,1 MB vượt giới hạn 10 MB cho định dạng PDF"),
        (6 * MB, 5 * MB + 512 * 1024, "Tệp 6 MB vượt giới hạn 5,5 MB cho định dạng PDF"),
    ])
    def test_sizes_are_in_mb_with_what_to_do(self, size, limit, want):
        text = kbup.too_large_text(size, limit, "pdf")
        assert text.startswith(want), text
        assert text.endswith("hãy nén tệp hoặc tách thành nhiều tệp nhỏ hơn rồi tải lên lại."), text
        assert "byte" not in text

    def test_validate_size_raises_413_with_that_text(self):
        from fastapi import HTTPException
        data = b"%PDF-1.4 " + b"x" * (11 * self.MB)
        with pytest.raises(HTTPException) as exc:
            kbup.validate_size(data, "quy-dinh.pdf", "application/pdf")
        assert exc.value.status_code == 413
        assert exc.value.detail["error"] == "FILE_TOO_LARGE"
        # 9-byte header + 11 MB ⇒ 11,1 MB (rounded up).
        assert exc.value.detail["detail"].startswith(
            "Tệp 11,1 MB vượt giới hạn 10 MB cho định dạng PDF — hãy nén tệp")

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

    def test_kb_admin_without_a_level_in_the_department_is_403_before_any_fetch(
            self, client, monkeypatch):
        """v2 R-4: ``kb.admin`` by RBAC is not a KB level — adding a document is acting
        as Cấp 1 of the category's department (``department_access``), checked before
        the server fetches anything."""
        spy = _spy(monkeypatch)
        res = client.post("/kb/documents/link", headers=hdr(ADMIN),
                          json={"url": QMS_URL, **_required()})
        assert res.status_code == 403, res.text
        assert res.json()["detail"]["error"] == "FORBIDDEN_DEPARTMENT"
        assert spy.calls == [] and _documents() == []

    def test_requires_kb_admin(self, client):
        res = client.post("/kb/documents/link", headers=hdr(READER),
                          json={"url": QMS_URL, **_required()})
        assert res.status_code == 403
        assert _documents() == []

    def test_the_path_carries_no_api_prefix(self):
        """§5.6 — the ingress strips ``/api``, so a route registered WITH it is
        unreachable. Pins the shape the ``include_router`` line must keep."""
        paths = [r.path for r in routes_kb_doc_link.router.routes]
        # + ``GET /kb/audience-options`` (spec kb-audience-directory-picker R-1): its router is
        # mounted here because ``routes_kb_admin.py`` is at its line budget.
        assert sorted(paths) == ["/kb/audience-options", "/kb/documents/link"]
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
                            json={"url": QMS_URL, **_required()})
            assert res.status_code == 403
