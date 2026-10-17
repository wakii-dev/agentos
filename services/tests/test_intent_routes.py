"""The HTTP surface of the gateway: paths, bodies, auth gate, response shape.

Boundary check (§8.5): the route returns ``GatewayOutcome.to_dict()``, so the
keys asserted here are the same ones the FE and the eval read. If the outcome
shape changes, this test and the contract request in the handoff both move.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import routes_intent
from services.runtime.intent import gateway as intent_gateway


def _paths() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for route in routes_intent.router.routes:
        out.setdefault(route.path, set()).update(route.methods)
    return out


# ── paths ────────────────────────────────────────────────────────────────────

def test_the_two_documented_paths_exist():
    paths = _paths()
    assert "/intent/route" in paths and "POST" in paths["/intent/route"]
    assert "/intent/confirm" in paths and "POST" in paths["/intent/confirm"]


def test_no_route_carries_the_api_prefix():
    """The ingress rewrites ``/api(/|$)(.*)`` → ``/$2`` (rules.md §5.6), so a
    prefixed decorator would register a path nothing can reach."""
    assert all(not path.startswith("/api/") for path in _paths())


def test_every_route_is_behind_a_permission_gate():
    """Auth default DENY: a conversational surface that can start work must not
    be reachable with only "is this a logged-in human"."""
    for route in routes_intent.router.routes:
        rendered = [str(dependency) for dependency in route.dependencies] + [
            str(param.default) for param in
            route.dependant.query_params + route.dependant.path_params
        ] + [str(sub.call) for sub in route.dependant.dependencies]
        assert any("permission" in text.lower() for text in rendered), route.path


def test_the_permission_key_is_a_real_registered_permission():
    """``require_permission`` validates at import time, so importing the module
    already proves it — this pins WHICH key, so a silent widening is visible."""
    from services.api.permissions import PERMISSIONS

    assert routes_intent._PERMISSION in PERMISSIONS
    assert routes_intent._PERMISSION == "kb.read"


# ── bodies ───────────────────────────────────────────────────────────────────

def test_an_unknown_body_field_is_rejected_not_silently_dropped():
    with pytest.raises(Exception):
        routes_intent.RouteBody(text="x", surface="cowork", admin_override=True)


def test_an_empty_turn_is_rejected():
    with pytest.raises(Exception):
        routes_intent.RouteBody(text="", surface="cowork")


def test_an_oversized_turn_is_rejected_before_it_reaches_a_model():
    with pytest.raises(Exception):
        routes_intent.RouteBody(
            text="x" * (routes_intent.MAX_TEXT_CHARS + 1), surface="cowork")


def test_a_minimal_body_is_accepted():
    body = routes_intent.RouteBody(text="đối soát mbbank", surface="cowork")
    assert body.turn_id is None and body.chosen_label is None


# ── the surface check happens before any work ───────────────────────────────

def test_an_unknown_surface_is_a_422_and_never_touches_the_database(monkeypatch):
    app = FastAPI()
    app.include_router(routes_intent.router)

    class _Principal:
        username = "finance.lead"
        tenant_id = "fptshop"
        roles = ["finance.operator"]
        groups: list[str] = []
        departments: list[str] = []
        kind = "human"
        is_admin = False

    def _boom():
        raise AssertionError("the DB must not be touched for a bad surface")

    monkeypatch.setattr(routes_intent, "_connection", lambda: _boom)
    for route in routes_intent.router.routes:
        for dependency in route.dependant.dependencies:
            app.dependency_overrides[dependency.call] = lambda: _Principal()

    with TestClient(app) as client:
        response = client.post("/intent/route",
                               json={"text": "x", "surface": "telegram"})
    assert response.status_code == 422
    assert "telegram" in response.text


def test_the_route_accepts_exactly_the_gateways_surface_list():
    """One list, not two: a surface the gateway knows must be postable."""
    for surface in intent_gateway.INTENT_SURFACES:
        assert routes_intent.RouteBody(text="x", surface=surface).surface \
            == surface
