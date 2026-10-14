from contextlib import contextmanager

from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token
from services.api import routes_dataset


class _CatalogStore:
    def __init__(self):
        self.query = None
        self.params = None

    @contextmanager
    def _conn(self):
        yield object()

    def _fetchall(self, _conn, query, params):
        self.query, self.params = query, params
        return [{
            "dataset_id": "fptshop:portal-a:abc",
            "portal": "portal-a",
            "columns_raw": ["invoice_id", "amount"],
        }]

    def _fetchone(self, _conn, query, params):
        assert "pg_roles" in query
        assert params == ("domain_reader",)
        return {"ok": 1}

    def _exec(self, _conn, query, params=()):
        assert query in {"SET LOCAL ROLE domain_reader", "RESET ROLE"}


def _headers(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def test_catalog_is_permission_and_tenant_scoped(monkeypatch):
    store = _CatalogStore()
    monkeypatch.setattr(routes_dataset, "_get_store", lambda: store)
    client = TestClient(app)

    response = client.get("/v1/datasets/catalog", headers=_headers("finance.lead"))

    assert response.status_code == 200
    assert response.json() == {"datasets": [{
        "dataset_id": "fptshop:portal-a:abc",
        "portal": "portal-a",
        "columns_raw": ["invoice_id", "amount"],
    }]}
    assert store.params == ("fptshop",)
    assert "WHERE tenant = ?" in store.query
    assert "pii_policy" not in store.query


def test_platform_admin_has_no_default_raw_dataset_access(monkeypatch):
    store = _CatalogStore()
    monkeypatch.setattr(routes_dataset, "_get_store", lambda: store)
    response = TestClient(app).get(
        "/v1/datasets/catalog", headers=_headers("admin.platform"),
    )
    assert response.status_code == 403
    assert store.query is None


def test_catalog_requires_tenant_claim():
    from services.api.auth import Principal
    import asyncio

    # Exercise the handler directly: the permission dependency has already accepted
    # the finance auditor, then tenant_of must independently reject a missing claim.
    principal = Principal("auditor", "", "", ["finance.auditor"], [])
    try:
        asyncio.run(routes_dataset.list_dataset_catalog(principal))
        assert False, "missing tenant must be denied"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 403
