"""``tenants.parent_slug`` write path (spec kb-v2-port T-16 / R-19).

The DB CHECK refuses only self-parent; a longer cycle or an over-deep chain would
silently truncate ``tenant_scope.visible_tenants``. The admin write path must refuse
them (422) and audit the edge. Each test is red when the graph check is reverted.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime import tenant_registry as reg
from services.runtime.knowledge.tenant_scope import MAX_DEPTH
from services.runtime.tenant_registry import TenantValidationError, check_parent_graph

_ADMIN = "admin.platform"


@pytest.fixture(autouse=True)
def _clean():
    reg.reset_store()
    yield
    reg.reset_store()


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr() -> dict:
    return {"Authorization": f"Bearer {make_dev_token(_ADMIN)}"}


def _put(client, slug: str, **body):
    return client.put(f"/admin/tenants/{slug}", json=body, headers=_hdr())


class TestGraphCheck:
    def test_ok_and_clear(self):
        check_parent_graph({"a": None, "b": None}, "b", "a")
        check_parent_graph({"a": None, "b": "a"}, "b", None)

    @pytest.mark.parametrize("graph,slug,parent,msg", [
        ({"a": None}, "a", "a", "own parent"),
        ({"a": None}, "a", "zz", "does not exist"),
        ({"a": "b", "b": None}, "b", "a", "cycle"),
        ({"a": "b", "b": "c", "c": None}, "c", "a", "cycle"),
    ])
    def test_refusals(self, graph, slug, parent, msg):
        with pytest.raises(TenantValidationError, match=msg):
            check_parent_graph(graph, slug, parent)

    def test_depth_bound(self):
        chain = {f"t{i}": (f"t{i + 1}" if i < MAX_DEPTH else None) for i in range(MAX_DEPTH + 1)}
        chain["new"] = None
        check_parent_graph(chain, "new", f"t{MAX_DEPTH}")  # top of chain: fine
        with pytest.raises(TenantValidationError, match="levels deep"):
            check_parent_graph(chain, f"t{MAX_DEPTH}", "new")


class TestAdminRoute:
    def test_seeded_children_point_at_frt(self, client):
        rows = {t["slug"]: t for t in client.get("/admin/tenants", headers=_hdr()).json()["tenants"]}
        assert rows["fptshop"]["parent_slug"] == "frt"
        assert rows["frt"]["parent_slug"] is None

    def test_set_and_clear_parent_audits_the_edge(self, client):
        r = _put(client, "long_chau", parent_slug="")
        assert r.status_code == 200, r.text
        assert r.json()["parent_slug"] is None
        r = _put(client, "long_chau", parent_slug="frt")
        assert r.json()["parent_slug"] == "frt"
        events = [e for e in get_store().list_audit(page_size=200)[0]
                  if e.get("event_type") == "admin.tenant.updated"
                  and e["payload"].get("slug") == "long_chau"]
        edges = [e["payload"]["parent_slug"] for e in events]
        assert {"before": "frt", "after": None} in edges
        assert {"before": None, "after": "frt"} in edges

    def test_two_step_cycle_is_422_and_not_saved(self, client):
        # fptshop → frt already; frt → fptshop would close a loop.
        r = _put(client, "frt", parent_slug="fptshop")
        assert r.status_code == 422, r.text
        assert reg.get_tenant("frt")["parent_slug"] is None

    @pytest.mark.parametrize("parent", ["frt-unknown", "fptshop"])
    def test_unknown_or_self_parent_is_422(self, client, parent):
        assert _put(client, "fptshop", parent_slug=parent).status_code == 422
        assert reg.get_tenant("fptshop")["parent_slug"] == "frt"
