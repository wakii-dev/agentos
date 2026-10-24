"""HTTP surface of the registry + card review (T-4, T-4b): paths, gates, shapes.

Two layers: (1) the REAL app with dev tokens — the gates are the registered
permissions (401 without a token, 403 for a non-admin on review, the legacy global
``GET /capabilities`` catalog untouched); (2) the router alone on the test DB — the
registry response is the ``allowed_labels``-filtered projection in the cursor
envelope, and the card endpoints drive the lifecycle end to end.
"""
from __future__ import annotations

import contextlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import routes_capabilities
from services.api.auth import make_dev_token
from services.tests._capability_support import (
    TENANT, WF_PRIVATE, WF_SHARED, WF_WORKER, Caller, fake_embed, seed_registry,
)


def _paths() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for route in routes_capabilities.router.routes:
        out.setdefault(route.path, set()).update(route.methods)
    return out


def test_paths_and_no_api_prefix_and_no_clash_with_the_global_catalog():
    paths = _paths()
    assert paths == {
        "/capabilities/registry": {"GET"}, "/capabilities/cards": {"GET"},
        "/capabilities/cards/generate": {"POST"},
        "/capabilities/cards/{card_id}/approve": {"POST"},
        "/capabilities/cards/{card_id}/retire": {"POST"},
        "/capabilities/coverage": {"GET"},
        # review screen (R1-UI): edit a card, curate suggested examples
        "/capabilities/cards/{card_id}": {"PUT"},
        "/capabilities/curation": {"GET"},
        "/capabilities/curation/{event_id}/approve": {"POST"},
        "/capabilities/curation/{event_id}/reject": {"POST"},
    }
    assert not any(p.startswith("/api/") for p in paths)
    assert "/capabilities" not in paths   # owned by routes_workers (global catalog)


def test_every_route_is_behind_a_registered_permission():
    from services.api.permissions import PERMISSIONS

    assert routes_capabilities.READ_PERMISSION in PERMISSIONS
    assert routes_capabilities.REVIEW_PERMISSION in PERMISSIONS
    for route in routes_capabilities.router.routes:
        rendered = " ".join(str(sub.call) for sub in route.dependant.dependencies)
        assert "permission" in rendered.lower(), route.path


# ── 1. the real app: gates ───────────────────────────────────────────────────

@pytest.fixture
def app_client():
    from services.api.app import app

    return TestClient(app, raise_server_exceptions=False)


def _bearer(user: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(user)}"}


def test_the_real_app_gates(app_client):
    assert app_client.get("/capabilities/registry").status_code == 401
    assert app_client.get("/capabilities/cards").status_code == 401
    for path, method in (("/capabilities/cards", "get"), ("/capabilities/coverage", "get"),
                         ("/capabilities/cards/generate", "post"),
                         ("/capabilities/cards/x/approve", "post")):
        resp = getattr(app_client, method)(path, headers=_bearer("finance.lead"),
                                           **({"json": {}} if method == "post" else {}))
        assert resp.status_code == 403, (path, resp.status_code)
    reg = app_client.get("/capabilities/registry", headers=_bearer("finance.lead"))
    assert reg.status_code == 200 and set(reg.json()) == {"items", "has_more", "next_cursor"}
    legacy = app_client.get("/capabilities", headers=_bearer("finance.lead"))
    assert legacy.status_code == 200 and isinstance(legacy.json(), list)


# ── 2. the router on the test DB ─────────────────────────────────────────────

@pytest.fixture
def client(pg_conn, monkeypatch):
    seed_registry(pg_conn)
    monkeypatch.setattr(routes_capabilities, "_connection",
                        lambda: lambda: contextlib.nullcontext(pg_conn))
    monkeypatch.setattr("services.runtime.intent.router.embed", fake_embed)
    state = {"principal": Caller()}
    app = FastAPI()
    app.include_router(routes_capabilities.router)
    for route in routes_capabilities.router.routes:
        for dep in route.dependant.dependencies:
            app.dependency_overrides[dep.call] = lambda: state["principal"]
    with TestClient(app) as c:
        c.state = state
        yield c


def test_the_registry_response_is_filtered_and_paged(client):
    first = client.get("/capabilities/registry", params={"kind": "workflow", "limit": 1})
    assert first.status_code == 200
    body = first.json()
    assert body["has_more"] is True and len(body["items"]) == 1
    second = client.get("/capabilities/registry",
                        params={"kind": "workflow", "limit": 1, "cursor": body["next_cursor"]})
    ids = [body["items"][0]["id"], *[i["id"] for i in second.json()["items"]]]
    assert ids == sorted([WF_SHARED, WF_WORKER]) and second.json()["has_more"] is False
    assert WF_PRIVATE not in ids
    item = body["items"][0]
    assert {"kind", "id", "label", "ref", "version_hash", "tenant_id", "name", "purpose",
            "inputs", "owner_sub", "status", "instances"} <= set(item)
    assert client.get("/capabilities/registry", params={"kind": "agent"}).status_code == 422  # naming-ignore: the v2 kind must be refused
    assert client.get("/capabilities/registry", params={"cursor": "%%%"}).status_code == 422


def test_the_card_lifecycle_over_http(client):
    client.state["principal"] = Caller(roles=("platform.admin",))
    gen = client.post("/capabilities/cards/generate", json={"system": True})
    assert gen.status_code == 200
    assert len(gen.json()["workflows"]["created"]) == 3
    assert len(gen.json()["system"]["created"]) == 5
    cov = client.get("/capabilities/coverage").json()
    assert cov["missing_examples"] == sorted([WF_PRIVATE, WF_SHARED, WF_WORKER])
    assert len(cov["uncovered_cards"]) == 3
    drafts = client.get("/capabilities/cards", params={"status": "draft",
                                                       "label": f"workflow:{WF_SHARED}"})
    card_id = drafts.json()["items"][0]["id"]
    ok = client.post(f"/capabilities/cards/{card_id}/approve")
    assert ok.status_code == 200 and ok.json()["indexed"] is True
    assert WF_SHARED not in client.get("/capabilities/coverage").json()["uncovered_cards"]
    assert client.post("/capabilities/cards/nope/approve").status_code == 404
    gone = client.post(f"/capabilities/cards/{card_id}/retire", json={"reason": "rejected"})
    assert gone.json()["status"] == "retired"
    assert client.post(f"/capabilities/cards/{card_id}/approve").status_code == 409
    paged = client.get("/capabilities/cards", params={"limit": 2})
    assert paged.json()["has_more"] is True
    rest = client.get("/capabilities/cards",
                      params={"limit": 200, "cursor": paged.json()["next_cursor"]})
    assert len(paged.json()["items"]) + len(rest.json()["items"]) == 8
    with pytest.raises(Exception):
        routes_capabilities.GenerateBody(system=True, approve_all=True)
