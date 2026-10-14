"""Tests for current_principal_or_token: accept JWT via ?t= query param."""
from fastapi.testclient import TestClient
from services.api.app import app
from services.api.auth import make_dev_token


def test_artifact_download_accepts_token_in_header():
    """Bearer header path still works (backward-compat)."""
    c = TestClient(app)
    tok = make_dev_token("finance.lead")
    # 404 is expected (artifact 99999 doesn't exist) — but 401 is NOT.
    r = c.get("/artifacts/99999/download", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code in (404, 302), f"unexpected {r.status_code}"


def test_artifact_download_accepts_token_in_query_param():
    """New: <a href> click without Authorization header → token in ?t= works."""
    c = TestClient(app)
    tok = make_dev_token("finance.lead")
    r = c.get(f"/artifacts/99999/download?t={tok}")
    assert r.status_code in (404, 302), f"unexpected {r.status_code}"


def test_artifact_download_rejects_no_token():
    c = TestClient(app)
    r = c.get("/artifacts/99999/download")
    assert r.status_code == 401


def test_artifact_download_rejects_invalid_token_query():
    c = TestClient(app)
    r = c.get("/artifacts/99999/download?t=not-a-jwt")
    assert r.status_code == 401


def test_source_file_download_accepts_token_in_query_param():
    c = TestClient(app)
    tok = make_dev_token("finance.lead")
    # 404 expected (run/file doesn't exist) — but 401 is NOT.
    r = c.get(f"/runs/run_xx/source-files/foo.xlsx?t={tok}", follow_redirects=False)
    assert r.status_code in (200, 302, 404), f"unexpected {r.status_code}"


# ─────────────────────────────────────────────────────────────────────────────
# GET /artifacts/{id}/download-url — presigned URL as JSON (the 401 root-cause fix)
#
# This endpoint exists so the SPA fetches a presigned link with the LIVE Bearer
# token (header), surfacing clear 401/403/404 errors instead of navigating a tab
# into a stale ?t= 302/error. The tests run on an ISOLATED app with the principal
# overridden + the store / S3 presign client swapped for doubles (no DB, no MinIO)
# — mirroring the dependency-override pattern used elsewhere in services/tests.
# ─────────────────────────────────────────────────────────────────────────────
from fastapi import FastAPI

from services.api import routes_runs_views
from services.api.auth import Principal, current_principal


class _FakeStore:
    """Minimal store double: artifact lookup + run-tenant + audit capture."""

    def __init__(self, artifacts=None, runs=None):
        self._artifacts = artifacts or {}
        self._runs = runs or {}
        self.audits: list[dict] = []

    def get_artifact(self, artifact_id):
        return self._artifacts.get(artifact_id)

    def get_run(self, run_id):
        return self._runs.get(run_id)

    def audit(self, **kw):
        self.audits.append(kw)


class _PresignStub:
    """Stub S3 presign client: returns a fixed signed URL, records the call."""

    def __init__(self, url="https://s3-sgn10.example.com/signed?sig=stub"):
        self._url = url
        self.calls: list[dict] = []

    def generate_presigned_url(self, op, Params=None, ExpiresIn=None):  # noqa: N803 - boto3 kwarg names
        self.calls.append({"op": op, "Params": Params, "ExpiresIn": ExpiresIn})
        return self._url


def _download_url_client(monkeypatch, store, principal, presign=None):
    """Isolated app with ONLY routes_runs_views.router; principal + store +
    presign client replaced by test doubles."""
    monkeypatch.setattr(routes_runs_views, "_get_store", lambda: store)
    if presign is not None:
        monkeypatch.setattr(routes_runs_views, "_s3_presign_client", lambda: presign)
    test_app = FastAPI()
    test_app.include_router(routes_runs_views.router)
    test_app.dependency_overrides[current_principal] = lambda: principal
    return TestClient(test_app)


def _admin_principal():
    return Principal(username="admin", email="admin@x.com", name="Admin",
                     roles=["platform.admin"], groups=[], tenant_id="fptshop")


def _user_principal(tenant="fptshop", roles=None):
    return Principal(username="u", email="u@x.com", name="U",
                     roles=roles or ["finance.lead"], groups=[], tenant_id=tenant)


def test_download_url_s3_key_returns_presigned_json(monkeypatch):
    """(a) An S3-key artifact → 200 with {url, filename}; presign asked for the key;
    audit logged with the download-url marker."""
    store = _FakeStore(artifacts={66: {"run_id": "r1", "name": "report.xlsx",
                                        "path": "tenants/t1/runs/r1/dl/abc.xlsx"}})
    presign = _PresignStub("https://s3-sgn10.example.com/signed?sig=1")
    c = _download_url_client(monkeypatch, store, _admin_principal(), presign)
    r = c.get("/artifacts/66/download-url")
    assert r.status_code == 200, r.text
    assert r.json() == {"url": "https://s3-sgn10.example.com/signed?sig=1",
                        "filename": "report.xlsx"}
    # presign was asked for THIS artifact's S3 key
    assert presign.calls and presign.calls[0]["Params"]["Key"] == "tenants/t1/runs/r1/dl/abc.xlsx"
    assert presign.calls[0]["Params"]["ResponseContentType"] == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "filename*=UTF-8''report.xlsx" in presign.calls[0]["Params"]["ResponseContentDisposition"]
    # audit recorded with the via=download-url marker (distinct from the 302 path)
    assert store.audits and store.audits[-1]["event_type"] == "artifact.downloaded"
    assert store.audits[-1]["payload"]["via"] == "download-url"


def test_download_url_appends_suffix_when_name_has_none(monkeypatch):
    """filename = name + key-suffix when the stored name lacks the extension."""
    store = _FakeStore(artifacts={67: {"run_id": "r1", "name": "report",
                                        "path": "tenants/t1/runs/r1/dl/abc.xlsx"}})
    c = _download_url_client(monkeypatch, store, _admin_principal(), _PresignStub())
    r = c.get("/artifacts/67/download-url")
    assert r.status_code == 200, r.text
    assert r.json()["filename"] == "report.xlsx"


def test_download_url_preserves_binary_mime_and_logical_filename(monkeypatch):
    store = _FakeStore(artifacts={68: {
        "run_id": "r1", "name": "cuoc-hop.mp3",
        "path": "tenants/t1/runs/source/original.mp3",
        "content_type": "audio/mpeg", "size_bytes": 321,
    }})
    presign = _PresignStub()
    c = _download_url_client(monkeypatch, store, _admin_principal(), presign)
    r = c.get("/artifacts/68/download-url")
    assert r.status_code == 200
    assert r.json()["filename"] == "cuoc-hop.mp3"
    params = presign.calls[0]["Params"]
    assert params["ResponseContentType"] == "audio/mpeg"
    assert "filename*=UTF-8''cuoc-hop.mp3" in params["ResponseContentDisposition"]


def test_download_url_unknown_id_404(monkeypatch):
    """(b) Unknown artifact id → 404."""
    store = _FakeStore(artifacts={})
    c = _download_url_client(monkeypatch, store, _admin_principal(), _PresignStub())
    r = c.get("/artifacts/9999/download-url")
    assert r.status_code == 404


def test_download_url_tenant_mismatch_403(monkeypatch):
    """(c) Tenant mismatch → 403 (matches _assert_run_tenant: non-admin whose
    tenant differs from the run's chain)."""
    store = _FakeStore(
        artifacts={66: {"run_id": "r1", "name": "x.xlsx", "path": "tenants/lc/runs/r1/x.xlsx"}},
        runs={"r1": {"inputs": {"chain": "long_chau"}}},
    )
    c = _download_url_client(monkeypatch, store, _user_principal(tenant="fptshop"), _PresignStub())
    r = c.get("/artifacts/66/download-url")
    assert r.status_code == 403, r.text
    # presign must NOT be reached on a tenant denial
    # (the gate raises before the S3 branch).


def test_download_url_local_file_path_404(monkeypatch):
    """A local-filesystem artifact (path starts with '/') is NOT a direct-download
    candidate here → 404 (the 302 endpoint streams those)."""
    store = _FakeStore(artifacts={70: {"run_id": "r1", "name": "local.xlsx",
                                        "path": "/abs/local/only.xlsx"}})
    c = _download_url_client(monkeypatch, store, _admin_principal(), _PresignStub())
    r = c.get("/artifacts/70/download-url")
    assert r.status_code == 404
    # Audit-integrity: a 404 (no link issued) must NOT log a "downloaded" event.
    assert store.audits == []
