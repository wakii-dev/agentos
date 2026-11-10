"""A stored-template input accepts only the file type it is used for (GitLab #1931, spec
``hr-16-work-assignment-decision`` G-4): a ``.docx`` into an input declared ``.xlsx`` (and the
reverse) is refused AT UPLOAD with a Vietnamese message, not at the first run. No PostgreSQL:
the route is driven with its permission / workflow / storage seams replaced.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import routes_workflow_templates as routes
from services.api.auth import Principal
from services.runtime.report_delivery import template_accept as ta
from services.runtime.report_delivery import template_store as ts

DOCX_INPUT = {"name": "qdpc_template", "type": "file", "stored": True, "accept": ".docx"}
XLSX_INPUT = {"name": "bhxh_template", "type": "file", "stored": True, "accept": ".xlsx"}
OPEN_INPUT = {"name": "any_template", "type": "file", "stored": True}


def test_a_file_of_the_other_type_is_refused_in_vietnamese():
    with pytest.raises(ts.StoredTemplateError, match=r"chỉ nhận.*\.docx.*mau\.xlsx"):
        ta.check_accepted("mau.xlsx", DOCX_INPUT["accept"])
    with pytest.raises(ts.StoredTemplateError, match=r"chỉ nhận.*\.xlsx.*mau\.docx"):
        ta.check_accepted("mau.docx", XLSX_INPUT["accept"])


def test_the_declared_type_is_accepted_case_insensitively():
    assert ta.check_accepted("Mau.DOCX", ".docx") == "Mau.DOCX"
    assert ta.check_accepted("mau.xlsx", ".xlsx") == "mau.xlsx"


def test_a_list_of_types_is_honoured_and_no_accept_keeps_both_types():
    assert ta.check_accepted("a.docx", ".xlsx, .docx") == "a.docx"
    assert ta.check_accepted("a.docx", None) == "a.docx"
    assert ta.check_accepted("a.xlsx", "") == "a.xlsx"
    assert ta.accepted_suffixes(" .XLSX ; .docx") == [".xlsx", ".docx"]


def test_the_global_refusals_of_safe_filename_still_apply():
    with pytest.raises(ts.StoredTemplateError, match="chỉ nhận tệp mẫu .xlsx hoặc .docx"):
        ts.safe_filename("mau.xlsm")


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(routes.router)
    principal = Principal(username="hr", email="", name="", roles=[], groups=[])
    for route in routes.router.routes:
        for dep in route.dependant.dependencies:
            app.dependency_overrides[dep.call] = lambda: principal
    row = {"tenant_id": "long_chau", "definition": {"inputs": [DOCX_INPUT, XLSX_INPUT, OPEN_INPUT]}}
    saved: list[dict] = []
    with patch.object(routes, "_store", lambda: object()), \
            patch.object(routes, "_workflow", lambda *a, **k: row), \
            patch.object(routes.template_store, "save_version",
                         lambda store, **kw: saved.append(kw) or {"version": 1}):
        yield TestClient(app), saved


def _post(client, input_name: str, filename: str):
    return client.post(f"/workflows/wf_x/stored-templates/{input_name}",
                       files={"file": (filename, b"x", "application/octet-stream")})


def test_the_upload_route_refuses_the_wrong_type_before_anything_is_stored(client):
    http, saved = client
    for input_name, filename in (("qdpc_template", "mau.xlsx"), ("bhxh_template", "mau.docx")):
        response = _post(http, input_name, filename)
        assert response.status_code == 422, response.text
        assert "Chưa lưu" in response.json()["detail"] and "chỉ nhận" in response.json()["detail"]
    assert saved == []


def test_the_upload_route_stores_the_declared_type(client):
    http, saved = client
    assert _post(http, "qdpc_template", "mau.docx").status_code == 200
    assert _post(http, "any_template", "mau.xlsx").status_code == 200
    assert [kw["filename"] for kw in saved] == ["mau.docx", "mau.xlsx"]
