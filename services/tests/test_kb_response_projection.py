"""R-21 / TD-0710 — no ``tenant_id`` in any KB response body.

The projection lives in ONE place (:mod:`services.api._kb_response`): every KB
``APIRouter`` renders through ``KbJSONResponse``, which drops ``tenant_id`` at any
depth and keeps the only fact the screens need from it as ``shared``.

Red when reverted:

* drop ``default_response_class=KbJSONResponse`` from any KB router ⇒
  ``test_every_kb_route_renders_through_the_projection`` names the route, and the
  HTTP tests below see ``tenant_id`` again;
* drop the projection inside ``render`` ⇒ the HTTP tests fail;
* re-add ``tenant_id`` to a ``Kb*`` contract schema ⇒ the contract test fails.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from services.api._kb_response import KbJSONResponse, project_tenant
from services.api.app import app

from . import _kb_shorthand_fixtures as dictionary
from ._kb_doc_fixtures import ADMIN, category, hdr

CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "openapi" / "agentos-core.yaml"
KB_PREFIXES = ("/kb",)


def _keys(value) -> set[str]:
    """Every dict key at any depth of a decoded JSON body."""
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


# ── the projection itself ────────────────────────────────────────────────────


def test_projection_drops_tenant_id_at_any_depth_and_keeps_shared():
    body = {"tenant_id": "fptshop", "rows": [
        {"id": 1, "tenant_id": None}, {"id": 2, "tenant_id": "fptshop"},
        {"id": 3, "tenant_id": ""}, {"id": 4, "tenant_id": None, "shared": False},
        {"id": 5, "nested": {"tenant_id": None}}]}

    out = project_tenant(body)

    assert "tenant_id" not in _keys(out)
    assert out["shared"] is False
    assert [r.get("shared") for r in out["rows"][:4]] == [True, False, True, False], (
        "NULL and the flattened '' mean shared; an explicit `shared` is kept")
    assert out["rows"][4]["nested"] == {"shared": True}


def test_projection_never_mutates_the_callers_objects():
    row = {"id": 1, "tenant_id": None}
    project_tenant({"rows": [row]})
    assert row == {"id": 1, "tenant_id": None}


def test_the_response_class_renders_through_the_projection():
    rendered = json.loads(KbJSONResponse({"id": 1, "tenant_id": "x"}).body)
    assert rendered == {"id": 1, "shared": False}


# ── every KB route uses it ───────────────────────────────────────────────────


def test_every_kb_route_renders_through_the_projection():
    kb_routes = [r for r in app.routes
                 if isinstance(r, APIRoute) and r.path.startswith(KB_PREFIXES)]
    assert len(kb_routes) >= 60, "the prefix filter must actually find the KB routes"
    missing = sorted({r.path for r in kb_routes
                      if not issubclass(r.response_class, KbJSONResponse)})
    assert not missing, (
        "KB routes rendering with a plain JSONResponse would leak `tenant_id` (R-21); "
        f"declare default_response_class=KbJSONResponse on their router: {missing}")


def test_no_kb_contract_schema_declares_tenant_id():
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    offenders = sorted(
        name for name, schema in spec["components"]["schemas"].items()
        if name.startswith("Kb") and "tenant_id" in _keys(schema.get("properties") or {}))
    assert not offenders, f"R-21: Kb* schemas must not carry tenant_id: {offenders}"


# ── over HTTP, on the real app ───────────────────────────────────────────────


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def test_category_list_and_create_carry_shared_not_tenant_id(client):
    mine = category(client, slug="tax-filing", label="Khai thuế")
    assert "tenant_id" not in mine and mine["shared"] is False

    res = client.get("/kb/categories", headers=hdr(ADMIN))
    assert res.status_code == 200, res.text
    body = res.json()
    assert "tenant_id" not in _keys(body)
    rows = {r["slug"]: r for r in body["categories"]}
    assert rows["tax-filing"]["shared"] is False
    assert any(r["shared"] for r in rows.values()), "the seeded shared rows stay flagged"


def test_scopes_and_approval_stages_carry_no_tenant_id(client):
    # The dictionary needs a KB level in a department (v2 R-47): its Cấp 2 identity reads it.
    for path, headers in (("/kb/scopes", hdr(ADMIN)), ("/kb/approval/stages", hdr(ADMIN)),
                          ("/kb/shorthand", dictionary._hdr(dictionary.ADMIN))):
        res = client.get(path, headers=headers)
        assert res.status_code == 200, f"{path}: {res.text}"
        assert "tenant_id" not in _keys(res.json()), path
