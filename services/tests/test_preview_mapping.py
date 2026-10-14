"""AC3 upload preview and column mapping tests."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.preview import build_upload_preview
from services.tests.fixtures.generate_mock_data import generate_mock_data


ROOT = Path(__file__).resolve().parents[2]


def _headers(username: str = "finance.lead") -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture(scope="module")
def sample_files(tmp_path_factory):
    """Generate fresh mock files in a temp directory for this test module."""
    d = tmp_path_factory.mktemp("sample")
    return generate_mock_data(output_dir=str(d))


def _sample_inputs(files: dict) -> dict:
    return {
        "cqt_files": [str(files["cqt1"]), str(files["cqt2"])],
        "bi_file": str(files["bi"]),
    }


def test_build_upload_preview_returns_detected_columns_and_50_row_samples(sample_files):
    preview = build_upload_preview(**_sample_inputs(sample_files))
    assert "Ký hiệu hóa đơn" in preview["suggested_mapping"]["cqt"]
    assert "Ký hiệu HĐ" in preview["suggested_mapping"]["bi"]
    assert preview["transformed"]["cqt"]["row_count"] > 0
    assert preview["transformed"]["bi"]["row_count"] > 0
    assert len(preview["transformed"]["cqt"]["sample"]) <= 50
    assert len(preview["transformed"]["bi"]["sample"]) <= 50


def test_upload_preview_api_is_role_protected_and_returns_preview(sample_files):
    client = TestClient(app)
    res = client.post(
        "/uploads/preview",
        json=_sample_inputs(sample_files),
        headers=_headers(),
    )
    assert res.status_code == 200
    body = res.json()
    assert body["targets"]["cqt"]
    assert body["targets"]["bi"]
    assert body["transformed"]["cqt"]["sample"]


def test_upload_preview_rejects_auditor_role(sample_files):
    client = TestClient(app)
    res = client.post(
        "/uploads/preview",
        json=_sample_inputs(sample_files),
        headers=_headers("finance.auditor"),
    )
    assert res.status_code == 403
