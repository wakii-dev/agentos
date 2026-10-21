"""TD-0561: no core route is registered under ``/api/...`` (rules §5.6).

The ingress (and the BFF) strip ``/api`` before the request reaches FastAPI, so a
route declared as ``/api/x`` is unreachable at ``https://…/api/x`` and only answers
the double-prefixed ``/api/api/x`` — which is exactly the workaround the portal had
to hard-code for the marketplace. Pin the whole app, not just the two routers that
had drifted, so a third one cannot slip in.
"""
from __future__ import annotations


def test_no_route_is_registered_under_an_api_prefix():
    from services.api.app import app

    offenders = sorted(
        getattr(r, "path", "") for r in app.routes
        if getattr(r, "path", "").startswith("/api/") or getattr(r, "path", "") == "/api")
    assert not offenders, f"routes registered with an /api prefix: {offenders}"


def test_marketplace_and_builder_v3_answer_on_the_stripped_path():
    from services.api import routes_builder_v3, routes_marketplace

    assert routes_marketplace.router.prefix == "/marketplace"
    assert routes_builder_v3.router.prefix == "/ai"
