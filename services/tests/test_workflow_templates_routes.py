"""``GET/POST /workflows/{id}/stored-templates`` (spec ``hr-12-bhxh-decrease-resigned`` R-11,
T-16) — production router on real PostgreSQL; MinIO replaced by the in-memory ``objects``
fixture of ``test_template_store``. Synthetic workbooks only.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.tests._de_support import OWNER
from services.tests.test_template_store import (  # noqa: F401 — ``objects`` is a fixture
    INPUT, WF, objects, seed_workflow, workbook,
)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
OTHER_TENANT_USER = "builder.longchau"
NON_OWNER = "builder.finance"


@pytest.fixture
def api(pg_store, objects):  # noqa: F811
    from services.api import routes_workflow_templates
    from services.api.auth import make_dev_token

    app = FastAPI()
    app.include_router(routes_workflow_templates.router)

    def headers(user: str = OWNER) -> dict:
        return {"Authorization": f"Bearer {make_dev_token(user)}"}

    with patch("services.api.app._store", pg_store):
        yield TestClient(app), headers, pg_store


def _post(api, content: bytes, *, name: str = "mau.xlsx", user: str = OWNER,
          input_name: str = INPUT):
    client, headers, _ = api
    return client.post(f"/workflows/{WF}/stored-templates/{input_name}",
                       files={"file": (name, content, XLSX)}, headers=headers(user))


def test_save_then_list_shows_the_newest_version_and_history(api):
    client, headers, store = api
    seed_workflow(store)
    listed = client.get(f"/workflows/{WF}/stored-templates", headers=headers()).json()
    assert listed == {"workflow_id": WF, "inputs": [
        {"input_name": INPUT, "label": "File mẫu", "required": True, "latest": None,
         "versions": []}]}
    assert _post(api, workbook()).json()["version"] == 1
    second = _post(api, workbook("BẢN 2"), name="mau-v2.xlsx").json()
    assert second["version"] == 2 and second["filename"] == "mau-v2.xlsx"
    entry = client.get(f"/workflows/{WF}/stored-templates", headers=headers()).json()["inputs"][0]
    assert entry["latest"]["version"] == 2
    assert [v["version"] for v in entry["versions"]] == [2, 1]
    assert "object_key" not in entry["latest"]


@pytest.mark.parametrize("name,content", [("mau.xls", b"x"), ("mau.xlsx", b"not a zip"),
                                          (".hidden.xlsx", b"x")])
def test_bad_upload_is_422_and_nothing_saved(api, name, content):
    client, headers, store = api
    seed_workflow(store)
    response = _post(api, content, name=name)
    assert response.status_code == 422 and "Chưa lưu" in response.json()["detail"]
    entry = client.get(f"/workflows/{WF}/stored-templates", headers=headers()).json()["inputs"][0]
    assert entry["latest"] is None


def test_input_not_declared_stored_is_404(api):
    _client, _headers, store = api
    seed_workflow(store)
    assert _post(api, workbook(), input_name="phu_luc").status_code == 404
    assert _post(api, workbook(), input_name="khong_co").status_code == 404


def test_tenant_isolation_and_owner_write(api):
    client, headers, store = api
    seed_workflow(store)
    assert client.get(f"/workflows/{WF}/stored-templates",
                      headers=headers(OTHER_TENANT_USER)).status_code == 404
    assert _post(api, workbook(), user=OTHER_TENANT_USER).status_code == 404
    assert _post(api, workbook(), user=NON_OWNER).status_code == 403


def test_unauthenticated_is_refused(api):
    client, _headers, store = api
    seed_workflow(store)
    assert client.get(f"/workflows/{WF}/stored-templates").status_code in (401, 403)


# ── download-url (spec ``hr-bhxh-worker-consolidation`` R-10, T-5) ─────────────────────────


@pytest.fixture
def presign(monkeypatch) -> list[dict]:
    """The ONE presign factory replaced by a recorder; the bucket is configured."""
    calls: list[dict] = []

    class _Presign:
        def generate_presigned_url(self, op, Params, ExpiresIn):  # noqa: N803 — boto3 names
            calls.append({"op": op, "ttl": ExpiresIn, **Params})
            return f"https://files.test/{Params['Key']}?sig=1"

    monkeypatch.setenv("AGENTOS_S3_BUCKET", "bucket-test")
    monkeypatch.setattr("services.infra.s3_client.get_s3_presign_client", _Presign)
    return calls


def _url(version: int = 1, input_name: str = INPUT, wf_id: str = WF) -> str:
    return f"/workflows/{wf_id}/stored-templates/{input_name}/versions/{version}/download-url"


def test_download_url_presigns_that_version_and_audits(api, presign):
    from services.tests.test_template_store import audits

    client, headers, store = api
    seed_workflow(store)
    _post(api, workbook())
    _post(api, workbook("BẢN 2"), name="mau-v2.xlsx")
    response = client.get(_url(1), headers=headers())
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"url", "filename"} and body["filename"] == "mau.xlsx"
    (call,) = presign
    assert call["op"] == "get_object" and call["Bucket"] == "bucket-test" and call["ttl"] == 3600
    assert call["Key"].startswith("tenants/") and call["Key"].endswith(f"/{INPUT}/v1/template.xlsx")
    assert body["url"] == f"https://files.test/{call['Key']}?sig=1"
    assert call["ResponseContentDisposition"].startswith("attachment;")
    assert "mau.xlsx" in call["ResponseContentDisposition"]
    assert call["ResponseContentType"] == XLSX
    (event,) = audits(store, "workflow_template.downloaded")
    latest = client.get(f"/workflows/{WF}/stored-templates", headers=headers()).json()
    assert latest["inputs"][0]["latest"]["workflow_id"] == WF  # the FE source needs no route id
    assert (event["workflow_id"], event["input_name"], event["version"]) == (WF, INPUT, 1)


def test_download_url_wrong_version_or_input_is_404_and_issues_nothing(api, presign):
    from services.tests.test_template_store import audits

    client, headers, store = api
    seed_workflow(store)
    _post(api, workbook())
    assert client.get(_url(2), headers=headers()).status_code == 404
    assert client.get(_url(1, input_name="phu_luc"), headers=headers()).status_code == 404
    assert client.get(_url(1, input_name="khong_co"), headers=headers()).status_code == 404
    assert client.get(_url(1, wf_id="wf_khong_co"), headers=headers()).status_code == 404
    assert presign == [] and audits(store, "workflow_template.downloaded") == []


def test_download_url_access_matches_the_list(api, presign):
    client, headers, store = api
    seed_workflow(store)
    _post(api, workbook())
    assert client.get(_url(1), headers=headers(OTHER_TENANT_USER)).status_code == 404
    assert client.get(_url(1)).status_code in (401, 403)
    listed = client.get(f"/workflows/{WF}/stored-templates", headers=headers(NON_OWNER))
    assert client.get(_url(1), headers=headers(NON_OWNER)).status_code == listed.status_code
    assert len(presign) == (1 if listed.status_code == 200 else 0)


def test_download_url_refuses_a_key_outside_the_tenant_scope(api, presign):
    client, headers, store = api
    seed_workflow(store)
    _post(api, workbook())
    with store._conn() as conn:
        store._exec(conn, "UPDATE workflow_stored_templates SET object_key = %s "
                          "WHERE workflow_id = %s",
                    (f"tenants/other/workflow-templates/{WF}/{INPUT}/v1/template.xlsx", WF))
    response = client.get(_url(1), headers=headers())
    assert response.status_code == 403 and presign == []


def test_download_url_without_storage_is_503(api, presign, monkeypatch):
    client, headers, store = api
    seed_workflow(store)
    _post(api, workbook())
    monkeypatch.delenv("AGENTOS_S3_BUCKET")
    response = client.get(_url(1), headers=headers())
    assert response.status_code == 503 and "Chưa tạo được link tải" in response.json()["detail"]
