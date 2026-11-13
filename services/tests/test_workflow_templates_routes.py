"""``GET/POST /workflows/{id}/stored-templates`` (spec ``hr-12-bhxh-decrease-resigned`` R-11,
T-16) — production router on real PostgreSQL; MinIO replaced by the in-memory ``objects``
fixture of ``test_template_store``. Synthetic workbooks only.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest
from ._isolated_app import isolated_app
from fastapi.testclient import TestClient

from services.tests._de_support import OWNER
from services.tests.test_template_store import (  # noqa: F401 — ``objects`` is a fixture
    INPUT, SAMPLE_DEFINITION, SAMPLE_INPUT, WF, objects, seed_workflow, workbook,
)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
OTHER_TENANT_USER = "builder.longchau"
NON_OWNER = "builder.finance"


@pytest.fixture
def api(pg_store, objects):  # noqa: F811
    from services.api import routes_workflow_templates
    from services.api.auth import make_dev_token

    app = isolated_app(routes_workflow_templates.router)

    def headers(user: str = OWNER) -> dict:
        return {"Authorization": f"Bearer {make_dev_token(user)}"}

    with patch("services.api.app._store", pg_store):
        yield TestClient(app), headers, pg_store


def _post(api, content: bytes, *, name: str = "mau.xlsx", user: str = OWNER,
          input_name: str = INPUT, role: str | None = None):
    client, headers, _ = api
    query = f"?role={role}" if role else ""
    return client.post(f"/workflows/{WF}/stored-templates/{input_name}{query}",
                       files={"file": (name, content, XLSX)}, headers=headers(user))


def test_save_then_list_shows_the_newest_version_and_history(api):
    client, headers, store = api
    seed_workflow(store)
    listed = client.get(f"/workflows/{WF}/stored-templates", headers=headers()).json()
    assert listed == {"workflow_id": WF, "role": "stored", "inputs": [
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


# ── ?role=sample (spec run-input-sample-file R-2 / AD-3) ─────────────────────────────────


def test_sample_save_list_download_is_its_own_series_and_audited(api, presign):
    from services.tests.test_template_store import audits

    client, headers, store = api
    seed_workflow(store, definition=SAMPLE_DEFINITION)
    saved = _post(api, workbook("MẪU"), name="mau-danh-sach.xlsx", input_name=SAMPLE_INPUT,
                  role="sample")
    assert saved.status_code == 200, saved.text
    assert (saved.json()["version"], saved.json()["role"]) == (1, "sample")
    listed = client.get(f"/workflows/{WF}/stored-templates?role=sample", headers=headers())
    assert listed.json()["role"] == "sample"
    (entry,) = listed.json()["inputs"]
    assert (entry["input_name"], entry["label"], entry["latest"]["version"]) == (
        SAMPLE_INPUT, "Danh sách ký", 1)
    stored = client.get(f"/workflows/{WF}/stored-templates", headers=headers()).json()
    assert [(e["input_name"], e["latest"]) for e in stored["inputs"]] == [(INPUT, None)]
    url = f"{_url(1, input_name=SAMPLE_INPUT)}?role=sample"
    body = client.get(url, headers=headers()).json()
    assert body["filename"] == "mau-danh-sach.xlsx"
    assert presign[0]["Key"].endswith(f"/{SAMPLE_INPUT}/sample/v1/template.xlsx")
    assert client.get(_url(1, input_name=SAMPLE_INPUT), headers=headers()).status_code == 404
    (event,) = [a for a in audits(store, "workflow_template.saved")]
    assert (event["input_name"], event["role"], event["version"]) == (SAMPLE_INPUT, "sample", 1)
    (download,) = audits(store, "workflow_template.downloaded")
    assert download["role"] == "sample"


def test_sample_access_and_declaration(api):
    client, headers, store = api
    seed_workflow(store, definition=SAMPLE_DEFINITION)
    assert _post(api, workbook(), input_name=SAMPLE_INPUT, role="sample",
                 user=NON_OWNER).status_code == 403
    assert _post(api, workbook(), input_name=SAMPLE_INPUT, role="sample",
                 user=OTHER_TENANT_USER).status_code == 404
    for input_name, role in ((INPUT, "sample"), ("phu_luc", "sample"),
                             (SAMPLE_INPUT, None), ("khong_co", "sample")):
        assert _post(api, workbook(), input_name=input_name, role=role).status_code == 404
    bad = _post(api, b"x", name="mau.csv", input_name=SAMPLE_INPUT, role="sample")
    assert bad.status_code == 422 and "Chưa lưu" in bad.json()["detail"]
    assert client.get(f"/workflows/{WF}/stored-templates?role=bogus",
                      headers=headers()).status_code == 422


# ── ?role= on the route layer, no PostgreSQL (seams replaced, like test_template_store_accept)


@pytest.fixture
def offline():
    from fastapi import FastAPI

    from services.api import routes_workflow_templates as routes
    from services.api.auth import Principal

    app = FastAPI()
    app.include_router(routes.router)
    principal = Principal(username="hr", email="", name="", roles=[], groups=[])
    for route in routes.router.routes:
        for dep in route.dependant.dependencies:
            app.dependency_overrides[dep.call] = lambda: principal
    row = {"tenant_id": "long_chau", "definition": SAMPLE_DEFINITION}
    calls: list[tuple[str, dict]] = []

    def recorder(name, answer):
        return lambda store, **kw: calls.append((name, kw)) or answer

    with patch.object(routes, "_store", lambda: object()), \
            patch.object(routes, "_workflow", lambda *a, **k: row), \
            patch.object(routes.template_store, "save_version",
                         recorder("save", {"version": 1, "role": "sample"})), \
            patch.object(routes.template_store, "summaries", recorder("summaries", [])), \
            patch.object(routes.template_store, "get_version", recorder("get", None)):
        yield TestClient(app), calls


def test_offline_role_reaches_the_store_and_defaults_to_stored(offline):
    http, calls = offline
    assert http.get(f"/workflows/{WF}/stored-templates?role=sample").json() == {
        "workflow_id": WF, "role": "sample", "inputs": []}
    assert http.get(f"/workflows/{WF}/stored-templates").json()["role"] == "stored"
    response = http.post(f"/workflows/{WF}/stored-templates/{SAMPLE_INPUT}?role=sample",
                         files={"file": ("mau.xlsx", b"x", XLSX)})
    assert response.status_code == 200, response.text
    assert http.get(f"{_url(1, input_name=SAMPLE_INPUT)}?role=sample").status_code == 404
    assert [(name, kw["role"]) for name, kw in calls] == [
        ("summaries", "sample"), ("summaries", "stored"), ("save", "sample"), ("get", "sample")]


def test_offline_input_not_declared_for_the_role_is_404_naming_it(offline):
    http, calls = offline
    response = http.post(f"/workflows/{WF}/stored-templates/{INPUT}?role=sample",
                         files={"file": ("mau.xlsx", b"x", XLSX)})
    assert response.status_code == 404
    assert response.json()["detail"] == (
        f"Quy trình {WF} không có ô dữ liệu '{INPUT}' có file mẫu")
    stored = http.post(f"/workflows/{WF}/stored-templates/{SAMPLE_INPUT}",
                       files={"file": ("mau.xlsx", b"x", XLSX)})
    assert stored.status_code == 404 and "dùng mẫu cố định" in stored.json()["detail"]
    assert http.get(f"{_url(1)}?role=sample").status_code == 404
    assert calls == []


@pytest.mark.parametrize("role", ["bogus", "STORED", ""])
def test_offline_unknown_role_is_422_on_every_route(offline, role):
    http, calls = offline
    assert http.get(f"/workflows/{WF}/stored-templates?role={role}").status_code == 422
    assert http.post(f"/workflows/{WF}/stored-templates/{SAMPLE_INPUT}?role={role}",
                     files={"file": ("mau.xlsx", b"x", XLSX)}).status_code == 422
    assert http.get(f"{_url(1, input_name=SAMPLE_INPUT)}?role={role}").status_code == 422
    assert calls == []
