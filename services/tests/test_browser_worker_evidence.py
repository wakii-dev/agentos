"""Mock portal integration tests for BrowserWorker / EvidenceBundle.

These tests do NOT require a real Playwright browser or MinIO instance.
All external dependencies are mocked/stubbed.

Run:
    pytest services/tests/test_browser_worker_evidence.py -v
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from services.runtime.browser_worker import (
    BrowserWorker,
    EvidenceBundle,
    FetchJob,
    _MinIOArtifactWriter,
)
from services.runtime.session_vault import SessionVault


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_vault(tmp_path: Path) -> SessionVault:
    """Create a SessionVault with a test session pre-seeded."""
    vault = SessionVault(tmp_path / "vault")
    payload = json.dumps({"cookies": [{"name": "session", "value": "test", "domain": "example.com"}]})
    vault.put("test_key", payload.encode(), actor="finance.lead")
    return vault


def _make_job(**overrides) -> FetchJob:
    defaults = dict(
        job_id="job_test_001",
        url="https://example.com/invoices",
        auth_key="test_key",
        extract={"invoice_no": "td.invoice-number", "amount": "td.amount"},
        actor="finance.lead",
        roles=["finance.tax_lead"],
        task_id="task_test_001",
        run_id="run_test_001",
    )
    defaults.update(overrides)
    return FetchJob(**defaults)


# ---------------------------------------------------------------------------
# Task 3.1 — EvidenceBundle instantiation and serialisation
# ---------------------------------------------------------------------------

def test_evidence_bundle_instantiation():
    """EvidenceBundle can be created with all required fields."""
    bundle = EvidenceBundle(
        correlation_id="corr_001",
        timestamp="2026-05-16T00:00:00+00:00",
    )
    assert bundle.correlation_id == "corr_001"
    assert bundle.timestamp == "2026-05-16T00:00:00+00:00"
    assert bundle.screenshot_artifact_id is None
    assert bundle.dom_artifact_id is None
    assert bundle.network_log_artifact_id is None
    assert bundle.screenshot is None
    assert bundle.dom_snapshot is None
    assert bundle.network_log == []
    assert bundle.action_log == []


def test_evidence_bundle_with_all_fields():
    """EvidenceBundle accepts all optional fields."""
    bundle = EvidenceBundle(
        correlation_id="corr_002",
        timestamp="2026-05-16T01:00:00+00:00",
        screenshot_artifact_id=42,
        dom_artifact_id=43,
        network_log_artifact_id=44,
        screenshot="<base64-data>",
        dom_snapshot="<html></html>",
        network_log=[{"method": "GET", "url": "https://example.com", "status": 200}],
        action_log=[{"action": "navigate", "url": "https://example.com"}],
    )
    assert bundle.screenshot_artifact_id == 42
    assert bundle.dom_artifact_id == 43
    assert bundle.network_log_artifact_id == 44
    assert len(bundle.network_log) == 1
    assert len(bundle.action_log) == 1


# ---------------------------------------------------------------------------
# Task 3.4 — EvidenceBundle.to_dict() includes all expected fields
# ---------------------------------------------------------------------------

def test_evidence_bundle_to_dict_includes_all_fields():
    """to_dict() returns a dict with all expected keys."""
    bundle = EvidenceBundle(
        correlation_id="corr_003",
        timestamp="2026-05-16T02:00:00+00:00",
        screenshot_artifact_id=10,
        dom_artifact_id=11,
        network_log_artifact_id=12,
        screenshot="data:image/png;base64,abc123",
        dom_snapshot="<html><body>test</body></html>",
        network_log=[{"method": "POST", "url": "https://example.com/api", "status": 201}],
        action_log=[{"action": "fetch", "extract": {"invoice_no": "INV-001"}}],
    )
    d = bundle.to_dict()

    # All fields must be present
    assert "correlation_id" in d
    assert "timestamp" in d
    assert "screenshot_artifact_id" in d
    assert "dom_artifact_id" in d
    assert "network_log_artifact_id" in d
    assert "screenshot" in d
    assert "dom_snapshot" in d
    assert "network_log" in d
    assert "action_log" in d

    # Values must match
    assert d["correlation_id"] == "corr_003"
    assert d["screenshot_artifact_id"] == 10
    assert d["dom_artifact_id"] == 11
    assert d["network_log_artifact_id"] == 12
    assert d["screenshot"] == "data:image/png;base64,abc123"
    assert d["dom_snapshot"] == "<html><body>test</body></html>"
    assert d["network_log"] == [{"method": "POST", "url": "https://example.com/api", "status": 201}]
    assert d["action_log"] == [{"action": "fetch", "extract": {"invoice_no": "INV-001"}}]


def test_evidence_bundle_to_dict_equals_asdict():
    """to_dict() result is equivalent to dataclasses.asdict()."""
    bundle = EvidenceBundle(
        correlation_id="corr_004",
        timestamp="2026-05-16T03:00:00+00:00",
        screenshot="<img>",
        dom_snapshot="<html/>",
        network_log=[{"url": "x"}],
    )
    assert bundle.to_dict() == asdict(bundle)


# ---------------------------------------------------------------------------
# Task 3.2 — _upload_evidence with mock store (patch ArtifactWriter)
# ---------------------------------------------------------------------------

def test_minio_artifact_writer_upload_with_mock_store():
    """_MinIOArtifactWriter.upload() calls store.add_artifact with correct args."""
    mock_store = MagicMock()
    mock_store.add_artifact.return_value = 99

    # Patch boto3 client to avoid real network calls
    mock_s3 = MagicMock()
    mock_s3.put_object.return_value = {}

    writer = _MinIOArtifactWriter(store=mock_store, run_id="run_test_001")
    writer._s3 = mock_s3
    # Force endpoint so client() doesn't return None
    writer.endpoint = "http://mock-minio:9000"

    artifact_id = writer.upload(
        name="browser_screenshot_corr_001",
        body=b"\x89PNG\r\ntest-image-data",
        content_type="image/png",
    )

    # s3.put_object must have been called
    mock_s3.put_object.assert_called_once()
    call_kwargs = mock_s3.put_object.call_args[1]
    assert call_kwargs["Bucket"] == "agentops-artifacts"
    assert "browser_screenshot_corr_001" in call_kwargs["Key"]
    assert call_kwargs["ContentType"] == "image/png"

    # store.add_artifact must have been called
    mock_store.add_artifact.assert_called_once()
    add_kwargs = mock_store.add_artifact.call_args[0]
    # positional: run_id, name, key
    assert add_kwargs[0] == "run_test_001"
    assert add_kwargs[1] == "browser_screenshot_corr_001"
    # artifact_id should be what the store returned
    assert artifact_id == 99


def test_minio_artifact_writer_no_endpoint_returns_none():
    """_MinIOArtifactWriter returns None when no S3 endpoint is configured."""
    writer = _MinIOArtifactWriter(store=None, run_id="run_test_002")
    # No endpoint set → _client() returns None → upload returns None
    writer.endpoint = None
    result = writer.upload(
        name="screenshot.png",
        body=b"data",
        content_type="image/png",
    )
    assert result is None


# ---------------------------------------------------------------------------
# Task 3.3 — Mock-mode BrowserWorker end-to-end
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_browser_worker_mock_mode_returns_evidence(tmp_path):
    """BrowserWorker in mock mode returns an evidence dict without a real browser."""
    vault = _make_vault(tmp_path)
    worker = BrowserWorker(vault)
    # Ensure mock mode (should be default, but be explicit)
    worker.mode = "mock"

    job = _make_job()
    result = await worker._handle(job)

    assert result["ok"] is True
    assert result["mode"] == "mock"
    assert "evidence" in result

    evidence = result["evidence"]
    assert evidence["correlation_id"] == "task_test_001"
    assert "timestamp" in evidence
    assert "screenshot" in evidence
    # dom_snapshot must be non-empty in mock mode
    assert evidence["dom_snapshot"] is not None
    assert "example.com" in evidence["dom_snapshot"]
    # network_log must include at least one entry
    assert len(evidence["network_log"]) >= 1
    assert evidence["network_log"][0]["status"] == 200


@pytest.mark.asyncio
async def test_browser_worker_mock_mode_evidence_has_all_keys(tmp_path):
    """Evidence dict from mock mode has all EvidenceBundle fields."""
    vault = _make_vault(tmp_path)
    worker = BrowserWorker(vault, store=None)
    worker.mode = "mock"

    result = await worker._handle(_make_job(task_id="cid_verify", job_id="job_verify"))
    evidence = result["evidence"]

    expected_keys = {
        "correlation_id", "timestamp",
        "screenshot_artifact_id", "dom_artifact_id", "network_log_artifact_id",
        "screenshot", "dom_snapshot", "network_log", "action_log",
    }
    assert expected_keys.issubset(evidence.keys()), (
        f"Missing keys: {expected_keys - evidence.keys()}"
    )


@pytest.mark.asyncio
async def test_browser_worker_mock_mode_env_var(tmp_path, monkeypatch):
    """AGENTOPS_BROWSER_LIVE=0 (via AGENTOPS_BROWSER_MODE=mock) keeps mock behaviour."""
    monkeypatch.setenv("AGENTOPS_BROWSER_MODE", "mock")
    vault = _make_vault(tmp_path)
    # Instantiate after env var is set so __init__ picks it up
    worker = BrowserWorker(vault)
    assert worker.mode == "mock"

    result = await worker._handle(_make_job())
    assert result["ok"] is True
    assert result["mode"] == "mock"
    assert "evidence" in result


@pytest.mark.asyncio
async def test_browser_worker_missing_vault_key(tmp_path):
    """Worker returns error dict when vault key is not found."""
    vault = _make_vault(tmp_path)
    worker = BrowserWorker(vault)
    worker.mode = "mock"

    job = _make_job(auth_key="nonexistent_key")
    result = await worker._handle(job)
    # Should return error, not raise
    assert result.get("ok") is False or "error" in result


# ---------------------------------------------------------------------------
# Real portal smoke — skipped by default (use -k real_portal to run in CI)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.real_portal
async def test_real_portal_evidence_upload(tmp_path):
    """
    Smoke test: fetches a real portal page and uploads evidence to MinIO.
    Requires:
      - AGENTOPS_BROWSER_LIVE=1 (or AGENTOPS_BROWSER_MODE=real)
      - FRTAI_PORTAL_USER / FRTAI_PORTAL_PASS env vars
      - Playwright chromium installed
      - MinIO reachable via AGENTOPS_S3_ENDPOINT
    Skip with: pytest -k "not real_portal"
    """
    import os
    if os.environ.get("AGENTOPS_BROWSER_LIVE", "0") != "1":
        pytest.skip("AGENTOPS_BROWSER_LIVE != 1 — skipping real portal test")
    pytest.importorskip("playwright.async_api")

    portal_user = os.environ.get("FRTAI_PORTAL_USER")
    portal_pass = os.environ.get("FRTAI_PORTAL_PASS")
    if not portal_user or not portal_pass:
        pytest.skip("FRTAI_PORTAL_USER / FRTAI_PORTAL_PASS not set")

    vault = _make_vault(tmp_path)
    vault.put(
        "portal_session",
        json.dumps({"cookies": []}).encode(),
        actor="finance.lead",
    )
    worker = BrowserWorker(vault)
    worker.mode = "real"

    result = await worker._handle(FetchJob(
        job_id="job_real_portal",
        url="https://portal.frt.ai/",
        auth_key="portal_session",
        extract={"title": "h1"},
        actor="finance.lead",
        roles=["finance.tax_lead"],
        task_id="task_real_portal",
        run_id="run_real_portal",
    ))

    assert result["ok"] is True, f"Real portal fetch failed: {result}"
    evidence = result["evidence"]
    assert evidence["correlation_id"] == "task_real_portal"
    assert evidence["action_log"]


# ---------------------------------------------------------------------------
# Tenant-isolated artifact keys + downloads-as-evidence (#2 / #3)
# ---------------------------------------------------------------------------

def test_minio_writer_tenant_prefixed_key():
    """With a tenant, the S3 key is namespaced tenants/<t>/runs/<run>/…"""
    mock_store = MagicMock()
    mock_store.add_artifact.return_value = 1
    mock_s3 = MagicMock()
    mock_s3.put_object.return_value = {}
    writer = _MinIOArtifactWriter(store=mock_store, run_id="run1", tenant_id="fptshop")
    writer._s3 = mock_s3
    writer.endpoint = "http://mock-minio:9000"
    writer.upload(name="DANH SACH.xlsx", body=b"x", content_type="application/octet-stream")
    key = mock_s3.put_object.call_args[1]["Key"]
    assert key.startswith("tenants/fptshop/runs/run1/browser/"), key


def test_minio_writer_legacy_key_without_tenant():
    """Without a tenant, the key falls back to the run-scoped form (back-compat)."""
    mock_store = MagicMock()
    mock_store.add_artifact.return_value = 1
    mock_s3 = MagicMock()
    mock_s3.put_object.return_value = {}
    writer = _MinIOArtifactWriter(store=mock_store, run_id="run1")
    writer._s3 = mock_s3
    writer.endpoint = "http://mock-minio:9000"
    writer.upload(name="f.xlsx", body=b"x", content_type="application/octet-stream")
    key = mock_s3.put_object.call_args[1]["Key"]
    assert key.startswith("runs/run1/browser/"), key
    assert not key.startswith("tenants/"), key


def test_evidence_bundle_carries_downloads():
    bundle = EvidenceBundle(
        correlation_id="c", timestamp="t",
        downloads=[{"filename": "r.xlsx", "artifact_id": 7, "size_bytes": 10}],
    )
    d = bundle.to_dict()
    assert d["downloads"] == [{"filename": "r.xlsx", "artifact_id": 7, "size_bytes": 10}]


def test_evidence_bundle_downloads_default_empty():
    bundle = EvidenceBundle(correlation_id="c", timestamp="t")
    assert bundle.to_dict()["downloads"] == []


@pytest.mark.asyncio
async def test_fetch_via_recording_filters_failed_download_uploads(tmp_path, monkeypatch):
    """downloads with a None minio_key (upload failed) are dropped, not emitted
    as artifact_id=None (which a downstream step could not resolve)."""
    from types import SimpleNamespace
    from services.runtime import browser_worker as bw

    # Stub replay() to return one good download and one failed-upload download.
    async def _fake_replay(page, steps, **kwargs):
        return SimpleNamespace(
            status="ok", steps_completed=2,
            downloads=[
                {"filename": "good.xlsx", "minio_key": 7, "size_bytes": 10},
                {"filename": "failed.xlsx", "minio_key": None, "size_bytes": 0},
            ],
        )

    monkeypatch.setattr(bw, "replay", _fake_replay, raising=False)
    # Stub the import inside _fetch_via_recording (it does `from .replay_engine import replay`).
    import services.runtime.replay_engine as re_mod
    monkeypatch.setattr(re_mod, "replay", _fake_replay, raising=False)

    # Stub Playwright so no real browser launches.
    class _Page:
        async def screenshot(self, **kw):
            return b"png"

    class _Ctx:
        async def new_page(self):
            return _Page()

    class _Browser:
        async def new_context(self, **kw):
            return _Ctx()

        async def close(self):
            pass

    class _Chromium:
        async def launch(self, **kw):
            return _Browser()

    class _PW:
        chromium = _Chromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr("playwright.async_api.async_playwright", lambda: _PW(), raising=False)

    # Stub store with a recording row + add_artifact returning an int id.
    class _RecStore:
        def add_artifact(self, *a, **kw):
            return 7

        def _conn(self):
            store = self

            class _C:
                def __enter__(self_):
                    return self_

                def __exit__(self_, *a):
                    return False
            return _C()

        def _fetchone(self, c, sql, params):
            return {"recorded_steps": "[]"}

    worker = BrowserWorker(_make_vault(tmp_path), store=_RecStore())
    job = _make_job(tenant_id="fptshop", recording_id="rec1", agent_id="ag1")
    evidence = await worker._fetch_via_recording(job, {"cookies": []}, "corr_dl")

    assert evidence.downloads == [
        {"filename": "good.xlsx", "artifact_id": 7, "size_bytes": 10}
    ]
