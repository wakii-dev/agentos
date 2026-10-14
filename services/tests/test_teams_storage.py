"""Tests for TeamsFileStorage — MinIO with local-FS fallback."""
import os
import pytest
from pathlib import Path


@pytest.fixture
def tmp_upload_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path))
    monkeypatch.delenv("AGENTOPS_S3_ENDPOINT", raising=False)
    return tmp_path


class TestTeamsFileStorageLocal:
    """Tests for local filesystem backend (default, no S3 env)."""

    def test_put_local_backend(self, tmp_upload_dir):
        from services.api.teams_storage import TeamsFileStorage
        storage = TeamsFileStorage()
        result = storage.put("tenant1", "sess1", "doc.pdf", b"hello")
        assert result["backend"] == "local"
        assert "tenant1" in result["path"]
        assert Path(result["path"]).exists()

    def test_get_roundtrip(self, tmp_upload_dir):
        from services.api.teams_storage import TeamsFileStorage
        storage = TeamsFileStorage()
        storage.put("tenant1", "sess1", "doc.pdf", b"roundtrip-data")
        data = storage.get("tenant1", "sess1", "doc.pdf")
        assert data == b"roundtrip-data"

    def test_get_missing_returns_none(self, tmp_upload_dir):
        from services.api.teams_storage import TeamsFileStorage
        storage = TeamsFileStorage()
        assert storage.get("tenant1", "sess1", "nope.pdf") is None

    def test_tenant_isolation(self, tmp_upload_dir):
        from services.api.teams_storage import TeamsFileStorage
        storage = TeamsFileStorage()
        storage.put("tenantA", "s1", "f.pdf", b"A-data")
        storage.put("tenantB", "s1", "f.pdf", b"B-data")
        assert storage.get("tenantA", "s1", "f.pdf") == b"A-data"
        assert storage.get("tenantB", "s1", "f.pdf") == b"B-data"


class TestTeamsFileStorageMinIOFallback:
    """Tests for graceful fallback when S3 endpoint is unreachable."""

    def test_unreachable_s3_falls_back_to_local(self, tmp_upload_dir, monkeypatch):
        monkeypatch.setenv("AGENTOPS_S3_ENDPOINT", "http://127.0.0.1:19999")
        from services.api.teams_storage import TeamsFileStorage
        storage = TeamsFileStorage()
        # put should not raise — falls back to local
        result = storage.put("tenant1", "sess1", "doc.pdf", b"fallback-data")
        assert result["backend"] == "local"
        assert Path(result["path"]).exists()

    def test_get_falls_back_to_local(self, tmp_upload_dir, monkeypatch):
        """If S3 fails, get still reads from local if file exists."""
        from services.api.teams_storage import TeamsFileStorage
        # First put locally (no S3)
        storage = TeamsFileStorage()
        storage.put("tenant1", "sess1", "doc.pdf", b"local-data")

        # Now set S3 to unreachable — get should still find local file
        monkeypatch.setenv("AGENTOPS_S3_ENDPOINT", "http://127.0.0.1:19999")
        storage2 = TeamsFileStorage()
        data = storage2.get("tenant1", "sess1", "doc.pdf")
        assert data == b"local-data"


# ── Session-store lifecycle helpers (delete-desync fix) ──────────────────────
# deactivate_if_exists / delete_if_deactivated on the in-memory DOUBLE (these must
# stay in parity with the PostgreSQL backend). MR394 Stage 18 / Package 3B moved the
# double out of ``services/api`` into the test tree: production is PostgreSQL-only
# and can no longer construct an in-memory store at all.

from services.tests._teams_session_double import InMemoryTeamsSessionStore  # noqa: E402


def _seed(store, tenant="t1", status="activated"):
    sid = store.create_session(tenant, owner="u1", name="team")
    store.update(sid, status=status, activation={"workflow_id": "wf_1"})
    return sid


def test_deactivate_if_exists_moves_to_deactivated():
    store = InMemoryTeamsSessionStore()
    sid = _seed(store)
    assert store.deactivate_if_exists(sid, "t1") is True
    sess = store.get(sid)
    assert sess["status"] == "deactivated"
    assert sess["activation"] is None


def test_deactivate_if_exists_missing_is_false_not_raise():
    store = InMemoryTeamsSessionStore()
    assert store.deactivate_if_exists("ts_nope", "t1") is False


def test_deactivate_if_exists_wrong_tenant_is_false():
    store = InMemoryTeamsSessionStore()
    sid = _seed(store, tenant="t1")
    assert store.deactivate_if_exists(sid, "other") is False
    assert store.get(sid)["status"] == "activated"


def test_delete_if_deactivated_only_when_deactivated():
    store = InMemoryTeamsSessionStore()
    sid = _seed(store, status="deactivated")
    assert store.delete_if_deactivated(sid, "t1") is True
    assert store.get(sid) is None


def test_delete_if_deactivated_refuses_activated():
    store = InMemoryTeamsSessionStore()
    sid = _seed(store, status="activated")
    assert store.delete_if_deactivated(sid, "t1") is False
    assert store.get(sid) is not None


def test_delete_if_deactivated_wrong_tenant_is_false():
    store = InMemoryTeamsSessionStore()
    sid = _seed(store, status="deactivated")
    assert store.delete_if_deactivated(sid, "other") is False
    assert store.get(sid) is not None
