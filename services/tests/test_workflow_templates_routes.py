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
