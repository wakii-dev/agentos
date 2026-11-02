"""GitLab #1703: ``GET /marketplace/listings/{id}`` with an id that names no listing is a
404 canonical problem (``LISTING_NOT_FOUND``), never a 500.

Root cause: ``marketplace_listing.id`` is a UUID column; binding a non-UUID id raised
``InvalidTextRepresentation``. Offline (no DB): the PG store is driven with a connection
that fails the test if it is ever opened, and the route runs behind the PRODUCTION error
handlers (``isolated_app``).
"""
from __future__ import annotations

import contextlib
import uuid

import pytest
from fastapi.testclient import TestClient

from services.api import marketplace_store, routes_marketplace
from services.api.auth import Principal, current_principal
from services.tests._isolated_app import isolated_app


def _pg_store_that_must_not_query():
    store = marketplace_store._PgMarketplaceStore("postgresql://unused")

    @contextlib.contextmanager
    def _conn():
        raise AssertionError("a non-UUID id must not reach the database")
        yield  # pragma: no cover

    store._conn = _conn
    return store


@pytest.mark.parametrize("bad", ["tpl_unknown", "", "nope", "123"])
def test_pg_store_returns_none_for_an_id_that_cannot_exist(bad):
    assert _pg_store_that_must_not_query().get_listing(bad) is None


def test_listing_uuid_normalises_a_real_uuid():
    raw = str(uuid.uuid4())
    assert marketplace_store._listing_uuid(raw.upper()) == raw
    assert marketplace_store._listing_uuid("tpl_unknown") is None


@pytest.fixture()
def client():
    store = _pg_store_that_must_not_query()
    app = isolated_app(routes_marketplace.router)
    app.dependency_overrides[marketplace_store.get_store] = lambda: store
    app.dependency_overrides[current_principal] = lambda: Principal(
        username="u", email="u@local", name="U", roles=["platform.admin"], groups=[],
        tenant_id="fptshop")
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("method, path", [
    ("GET", "/marketplace/listings/tpl_unknown"),
    ("POST", "/marketplace/listings/tpl_unknown/install"),
    ("POST", "/marketplace/listings/tpl_unknown/review"),
])
def test_unknown_listing_is_a_canonical_404(client, method, path):
    body = {"rating": 5} if path.endswith("/review") else {}
    res = client.request(method, path, json=body)
    assert res.status_code == 404, res.text
    problem = res.json()
    assert problem["code"] == "LISTING_NOT_FOUND"
    assert problem["detail"]
