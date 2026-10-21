"""Route-level integration for ZIP auto-extraction of intake sample uploads.

Spec: ``docs/specs/teams-new-zip-sample-upload.html`` (RZ-01/RZ-05).

Drives the REAL FastAPI app: a ``.zip`` wrapping a single tabular file is accepted by
``POST /intake/sample-columns`` (zip-of-one, RZ-05) and its inner columns are detected;
a zip of many / a zip with no tabular member is rejected with a clear 4xx. The
multi-file dry-run expansion is unit-tested at the function seam in
``test_intake_archive.py`` (it needs no built definition).
"""
from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient

_CSV_BYTES = (
    b"So hoa don\tNgay lap\tTong tien thanh toan\n"
    b"INV-001\t2026-01-02\t1500000\n"
    b"INV-002\t2026-01-03\t2750000\n"
)


def _zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SKILL_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_directive_history, _reset_rate_limits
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
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def flag_on(monkeypatch):
    import services.api.routes_intake as ri

    monkeypatch.setattr(ri, "_intake_structured_enabled", lambda tenant_id: True)


def _new_session(client: TestClient, headers: dict) -> str:
    resp = client.post(
        "/teach/from-requirement",
        data={"description": "Đối soát hóa đơn từ cổng BI với file CQT. Join theo Số hóa đơn.",
              "name": "Đội intake zip test"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["session_id"]


@pytest.mark.usefixtures("object_store")  # in-memory MinIO seam for put_source_sample
def test_sample_columns_accepts_zip_of_one(client, auth_headers, flag_on):
    session_id = _new_session(client, auth_headers)
    zb = _zip({"bcbh.csv": _CSV_BYTES})
    resp = client.post(
        f"/teach/{session_id}/intake/sample-columns",
        files={"file": ("month.zip", zb, "application/zip")},
        data={"input_name": "bcbh"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    # The INNER file's basename + real columns are surfaced (not the .zip name).
    assert data["filename"] == "bcbh.csv"
    assert data["columns"] == ["So hoa don", "Ngay lap", "Tong tien thanh toan"]


def test_sample_columns_rejects_zip_of_many(client, auth_headers, flag_on):
    session_id = _new_session(client, auth_headers)
    zb = _zip({"a.csv": _CSV_BYTES, "b.csv": _CSV_BYTES})
    resp = client.post(
        f"/teach/{session_id}/intake/sample-columns",
        files={"file": ("two.zip", zb, "application/zip")},
        headers=auth_headers,
    )
    assert resp.status_code == 400, resp.text
    assert resp.json()["detail"]["error"] == "ZIP_MULTIPLE"


def test_sample_columns_rejects_zip_with_no_tabular(client, auth_headers, flag_on):
    session_id = _new_session(client, auth_headers)
    zb = _zip({"readme.pdf": b"%PDF-1.4 not tabular"})
    resp = client.post(
        f"/teach/{session_id}/intake/sample-columns",
        files={"file": ("docs.zip", zb, "application/zip")},
        headers=auth_headers,
    )
    assert resp.status_code == 400, resp.text
    assert resp.json()["detail"]["error"] == "ZIP_NO_TABULAR"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
