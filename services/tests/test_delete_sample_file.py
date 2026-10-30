"""Tests for DELETE /intake/sample-columns (TD-0006).

Covers:
* Removing one file from a slot → columns rebuilt as UNION of remaining files.
* Removing the last file → slot cleared entirely.
* Idempotent — deleting a non-existent file/slot succeeds silently.
* Clearing an entire slot (omit filename).
* Legacy slot shape (dict with ``columns`` but no ``files[]``) → clears slot (TD-0005).
* Response contains the remaining ``slot`` data (TD-0004).
* Non-existent slot → 200 ok.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SKILL_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_rate_limits, _reset_directive_history
    from services.api.teams_session_store import reset_store

    reset_store()
    _reset_rate_limits()
    _reset_directive_history()

    import services.api.app as app_mod

    c = TestClient(app_mod.app, raise_server_exceptions=False)
    yield c

    reset_store()
    _reset_rate_limits()
    _reset_directive_history()


@pytest.fixture
def auth_headers(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def flag_on(monkeypatch):
    """Force the per-tenant ``intake.structured`` flag ON."""
    import services.api.routes_intake as ri

    monkeypatch.setattr(ri, "_intake_structured_enabled", lambda tenant_id: True)


def _new_session(client: TestClient, headers: dict) -> str:
    """Create a team session and return its session_id."""
    resp = client.post(
        "/teach/from-requirement",
        data={"description": "Test delete sample file", "name": "Delete test"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["session_id"]


def _seed_slot(session_id: str, slot_id: str, files: list[dict], columns: list[str]):
    """Seed sample_columns data directly into the session store."""
    from services.api._intake_routes_helpers import _INTAKE_SPEC_KEY
    from services.api.teams_session_store import get_teams_session_store

    store = get_teams_session_store()
    sess = store.get(session_id)
    spec = sess.get(_INTAKE_SPEC_KEY) if sess else None
    if not isinstance(spec, dict):
        spec = {"intake": None, "mapped": None, "overrides": {}, "definition": None, "readiness": {}}
    sample_map = dict(spec.get("sample_columns") or {})
    sample_map[slot_id] = {
        "__slot__": slot_id,
        "files": files,
        "columns": columns,
    }
    spec["sample_columns"] = sample_map
    store.update(session_id, **{_INTAKE_SPEC_KEY: spec})


def _seed_legacy_slot(session_id: str, slot_id: str, columns: list[str]):
    """Seed a legacy-shape slot (dict with ``columns`` but no ``files[]``)."""
    from services.api._intake_routes_helpers import _INTAKE_SPEC_KEY
    from services.api.teams_session_store import get_teams_session_store

    store = get_teams_session_store()
    sess = store.get(session_id)
    spec = sess.get(_INTAKE_SPEC_KEY) if sess else None
    if not isinstance(spec, dict):
        spec = {"intake": None, "mapped": None, "overrides": {}, "definition": None, "readiness": {}}
    sample_map = dict(spec.get("sample_columns") or {})
    # Legacy shape: dict with columns but no __slot__ / files[]
    sample_map[slot_id] = {"columns": columns}
    spec["sample_columns"] = sample_map
    store.update(session_id, **{_INTAKE_SPEC_KEY: spec})


def _delete_sample(
    client: TestClient, headers: dict, session_id: str,
    slot_id: str, filename: str = "",
) -> dict:
    """Call DELETE /intake/sample-columns with query params."""
    params = {"slot_id": slot_id}
    if filename:
        params["filename"] = filename
    resp = client.delete(
        f"/teach/{session_id}/intake/sample-columns",
        params=params,
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# ── Test: remove one file from a slot ──────────────────────────────────────────


class TestDeleteSampleFileRemovesOneFile:
    """Upload 2 files → delete 1 → slot has 1 file, columns = UNION remaining."""

    def test_removes_file_and_rebuilds_columns(self, client, auth_headers, flag_on):
        sid = _new_session(client, auth_headers)
        _seed_slot(sid, "intake:data", [
            {"filename": "a.csv", "columns": ["col_a", "col_shared"]},
            {"filename": "b.csv", "columns": ["col_b", "col_shared"]},
        ], ["col_a", "col_shared", "col_b"])

        result = _delete_sample(client, auth_headers, sid, "intake:data", "a.csv")

        assert result["ok"] is True
        slot = result["slot"]
        assert slot is not None
        # Only b.csv remains
        assert len(slot["files"]) == 1
        assert slot["files"][0]["filename"] == "b.csv"
        # Columns rebuilt from remaining files only
        assert set(slot["columns"]) == {"col_b", "col_shared"}


# ── Test: remove last file clears slot ─────────────────────────────────────────


class TestDeleteSampleFileRemovesLastFile:
    """Upload 1 → delete → slot disappears entirely."""

    def test_last_file_clears_slot(self, client, auth_headers, flag_on):
        sid = _new_session(client, auth_headers)
        _seed_slot(sid, "intake:data", [
            {"filename": "only.csv", "columns": ["col_x"]},
        ], ["col_x"])

        result = _delete_sample(client, auth_headers, sid, "intake:data", "only.csv")

        assert result["ok"] is True
        assert result["slot"] is None  # slot removed

        # Verify via GET /intake that the slot is really gone
        resp = client.get(f"/teach/{sid}/intake", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()["data"]
        sample_cols = data.get("sample_columns") or {}
        assert "intake:data" not in sample_cols


# ── Test: idempotent — delete non-existent file ───────────────────────────────


class TestDeleteSampleFileIdempotent:
    """Delete a file that doesn't exist → 200 ok, slot unchanged."""

    def test_deleting_nonexistent_file_succeeds(self, client, auth_headers, flag_on):
        sid = _new_session(client, auth_headers)
        _seed_slot(sid, "intake:data", [
            {"filename": "real.csv", "columns": ["col_a"]},
        ], ["col_a"])

        result = _delete_sample(client, auth_headers, sid, "intake:data", "ghost.csv")

        assert result["ok"] is True
        slot = result["slot"]
        assert slot is not None
        # real.csv still there
        assert len(slot["files"]) == 1
        assert slot["files"][0]["filename"] == "real.csv"


# ── Test: clear entire slot (no filename) ──────────────────────────────────────


class TestDeleteSampleFileClearEntireSlot:
    """DELETE without filename → remove the entire slot."""

    def test_clears_entire_slot(self, client, auth_headers, flag_on):
        sid = _new_session(client, auth_headers)
        _seed_slot(sid, "intake:data", [
            {"filename": "a.csv", "columns": ["col_a"]},
            {"filename": "b.csv", "columns": ["col_b"]},
        ], ["col_a", "col_b"])

        # Omit filename → clear all
        result = _delete_sample(client, auth_headers, sid, "intake:data")

        assert result["ok"] is True
        assert result["slot"] is None


# ── Test: legacy shape — dict with columns but no files[] (TD-0005) ───────────


class TestDeleteSampleFileLegacyShape:
    """Legacy slot (columns but no files[]) → clearing works instead of no-op."""

    def test_legacy_shape_clears_on_delete(self, client, auth_headers, flag_on):
        sid = _new_session(client, auth_headers)
        _seed_legacy_slot(sid, "intake:old", ["legacy_col_1", "legacy_col_2"])

        result = _delete_sample(client, auth_headers, sid, "intake:old", "anything.csv")

        assert result["ok"] is True
        assert result["slot"] is None  # legacy slot cleared

    def test_single_file_legacy_shape_keeps_on_other_filename(
        self, client, auth_headers, flag_on,
    ):
        # A legacy single-file slot names its file → only THAT filename clears it.
        from services.api._intake_routes_helpers import _INTAKE_SPEC_KEY
        from services.api.teams_session_store import get_teams_session_store

        sid = _new_session(client, auth_headers)
        _seed_legacy_slot(sid, "intake:old", ["c1"])
        store = get_teams_session_store()
        spec = store.get(sid)[_INTAKE_SPEC_KEY]
        spec["sample_columns"]["intake:old"]["filename"] = "kept.csv"
        store.update(sid, **{_INTAKE_SPEC_KEY: spec})

        other = _delete_sample(client, auth_headers, sid, "intake:old", "other.csv")
        assert other["slot"] == {"filename": "kept.csv", "columns": ["c1"]}
        own = _delete_sample(client, auth_headers, sid, "intake:old", "kept.csv")
        assert own["slot"] is None

    def test_legacy_shape_clears_on_clear_all(self, client, auth_headers, flag_on):
        sid = _new_session(client, auth_headers)
        _seed_legacy_slot(sid, "intake:old", ["legacy_col_1"])

        result = _delete_sample(client, auth_headers, sid, "intake:old")

        assert result["ok"] is True
        assert result["slot"] is None


# ── Test: response contains updated slot (TD-0004) ────────────────────────────


class TestDeleteSampleFileReturnsUpdatedSlot:
    """Response.slot reflects the state AFTER the delete."""

    def test_partial_delete_returns_remaining(self, client, auth_headers, flag_on):
        sid = _new_session(client, auth_headers)
        _seed_slot(sid, "intake:data", [
            {"filename": "keep.csv", "columns": ["c1", "c2"]},
            {"filename": "drop.csv", "columns": ["c3"]},
        ], ["c1", "c2", "c3"])

        result = _delete_sample(client, auth_headers, sid, "intake:data", "drop.csv")

        slot = result["slot"]
        assert slot is not None
        assert slot["__slot__"] == "intake:data"
        assert slot["files"] == [{"filename": "keep.csv", "columns": ["c1", "c2"]}]
        assert slot["columns"] == ["c1", "c2"]


# ── Test: non-existent slot → 200 ok ──────────────────────────────────────────


class TestDeleteSampleFileNonexistentSlot:
    """Delete a slot that doesn't exist → 200 ok, slot=null."""

    def test_nonexistent_slot(self, client, auth_headers, flag_on):
        sid = _new_session(client, auth_headers)
        # Don't seed any slot

        result = _delete_sample(client, auth_headers, sid, "intake:ghost", "x.csv")

        assert result["ok"] is True
        assert result["slot"] is None


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
