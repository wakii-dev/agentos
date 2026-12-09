"""KB routes ↔ OpenAPI contract coverage (kb-v2-port T-15 / R-21).

``contracts/openapi/agentos-core.yaml`` is the source of truth for the HTTP
boundary (ADR-0067). Every KB route the FastAPI app registers must be described
there, and every KB operation described there must be served — in both
directions, by (path, method). A route added without its contract entry (or a
contract entry left behind after a route is removed) turns this test red, so the
generated TS / Python clients can never silently lag the server.

The KB prefixes are the ones the app actually serves: ``/kb*`` (user + KB-admin
routes alike) and ``/admin/kb*`` (platform-admin KB settings, ``/admin/kb-settings``).
Plain prefix match, so a new ``/admin/kb-…`` family is covered the day it appears.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.routing import APIRoute

CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "openapi" / "agentos-core.yaml"
KB_PREFIXES = ("/kb", "/admin/kb")
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def _is_kb(path: str) -> bool:
    return path.startswith(KB_PREFIXES)


def _contract_ops(spec: dict) -> set[tuple[str, str]]:
    return {
        (path, method.upper())
        for path, item in spec.get("paths", {}).items()
        if _is_kb(path)
        for method in item
        if method in HTTP_METHODS
    }


def _app_ops(app) -> set[tuple[str, str]]:
    return {
        (route.path, method)
        for route in app.routes
        if isinstance(route, APIRoute) and _is_kb(route.path)
        for method in route.methods - {"HEAD", "OPTIONS"}
    }


def _coverage_gaps(spec: dict, app) -> tuple[set, set]:
    """(served but not in the contract, in the contract but not served)."""
    served, declared = _app_ops(app), _contract_ops(spec)
    return served - declared, declared - served


@pytest.fixture(scope="module")
def spec() -> dict:
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def app():
    from services.api.app import app as fastapi_app
    return fastapi_app


def test_the_app_serves_kb_routes(app):
    # Guards the test itself: a broken prefix filter would make both sets empty
    # and every assertion below vacuously green.
    assert len(_app_ops(app)) >= 60


def test_every_registered_kb_route_is_in_the_contract(spec, app):
    missing, _ = _coverage_gaps(spec, app)
    assert not missing, (
        "KB routes served by the app but missing from agentos-core.yaml — describe "
        f"them, then `make contracts-gen`: {sorted(missing)}")


def test_every_kb_contract_operation_is_served(spec, app):
    _, stale = _coverage_gaps(spec, app)
    assert not stale, f"KB operations in agentos-core.yaml that no route serves: {sorted(stale)}"


def test_a_removed_contract_path_is_reported(spec, app):
    # Red-when-reverted for the comparator: drop one served path from a copy of
    # the contract and the gap must name exactly that path's operations.
    victim = "/kb/worklist/counts"
    trimmed = {**spec, "paths": {k: v for k, v in spec["paths"].items() if k != victim}}
    missing, stale = _coverage_gaps(trimmed, app)
    assert missing == {(victim, "GET")}
    assert not stale


def test_kb_operations_are_bare_paths_and_default_deny(spec):
    for path, item in spec["paths"].items():
        if not _is_kb(path):
            continue
        assert not path.startswith("/api/"), path
        for method, op in item.items():
            if method not in HTTP_METHODS:
                continue
            # No KB route is public: an empty `security` would mark it so.
            assert op.get("security", spec["security"]), (path, method)
            assert op["operationId"].startswith("kb_"), (path, method)
            assert "200" in op["responses"] and "401" in op["responses"], (path, method)

def test_worker_setup_and_capability_operations_match_the_app(spec, app):
    def in_scope(path):
        return (
            path.startswith(("/capabilities/", "/admin/pack-tables"))
            or path == "/capabilities"
            or path.endswith("/republish-latest-tables")
            or (path.startswith(("/teach/", "/v2/setup/teach/")) and path.endswith("/activate"))
            or (path.startswith("/v2/setup/teach/") and "/recordings/" in path and path.endswith("/params"))
            or path == "/v2/setup/workflows/{wf_id}/schedule/preview-dates"
        )

    served = {(route.path, method) for route in app.routes
              if isinstance(route, APIRoute) and in_scope(route.path)
              for method in route.methods - {"HEAD", "OPTIONS"}}
    declared = {(path, method.upper()) for path, item in spec["paths"].items()
                if in_scope(path) for method in item if method in HTTP_METHODS}
    assert len(served) >= 20
    assert declared == served
