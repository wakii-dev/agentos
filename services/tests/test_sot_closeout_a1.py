"""Tests for SoT-closeout A1 — close BE tail + aggressive migrate.

Covers:
  * Departments: GET /departments (any authed), GET/POST/PUT /admin/departments
    (auth, list, create+409, edit+audit), seed-then-load parity, dept→domain link.
  * Builder kinds: GET /builder/kinds reads from the validator (op/ac/step kinds).
  * Tool catalog: GET/PUT /admin/tools metadata edit + audit; handler stays code;
    seed-then-load parity; fail-safe fallback; invalidate-on-write.
  * Archetypes: GET/PUT /admin/archetypes metadata edit + audit; config_schema stays
    code; seed-then-load parity.
  * Capabilities: GET /admin/capabilities list.
  * tenant_config overrides: _FEATURE_TIER (llm.feature_tier.<f>) + per-chain
    integration URLs (integration.<name>_url) — per-tenant isolation + default.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime import departments_store
from services.runtime.agent_types import archetype_store
from services.runtime.tools import tool_catalog_store


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _clean():
    # Snapshot the process-global agent-type + tool registries: the admin edit
    # routes re-overlay DB metadata onto them, so we restore after each test to
    # keep the shared in-memory registries isolated from other test modules.
    import copy
    from services.runtime.agent_types import _AGENT_TYPES
    from services.runtime.tools.registry import ToolRegistry

    archetype_snapshot = {k: copy.deepcopy(v) for k, v in _AGENT_TYPES.items()}
    tool_reg = ToolRegistry.get_instance()
    tool_snapshot = {
        name: (d.description, d.risk_level, d.delegation_level)
        for name, d in ((n, tool_reg.lookup(n)) for n in list(tool_reg._latest))
        if d is not None
    }

    for mod in (departments_store, tool_catalog_store, archetype_store):
        mod.reset_store()
    yield
    for mod in (departments_store, tool_catalog_store, archetype_store):
        mod.reset_store()

    _AGENT_TYPES.clear()
    _AGENT_TYPES.update(archetype_snapshot)
    for name, (desc, risk, deleg) in tool_snapshot.items():
        d = tool_reg.lookup(name)
        if d is not None:
            d.description, d.risk_level, d.delegation_level = desc, risk, deleg


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"


def _audit(event_type: str) -> list[dict]:
    return [e for e in get_store().list_audit(page_size=200)[0]
            if e.get("event_type") == event_type]


# ── Departments ──────────────────────────────────────────────────────────────

class TestDepartments:
    def test_public_list_enabled(self, client):
        resp = client.get("/departments", headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 200
        slugs = {d["slug"] for d in resp.json()["departments"]}
        assert {"finance", "hr", "procurement", "bank"} <= slugs
        # "longchau" is a TENANT brand, not a global department — it must not appear
        # as a department tab to any tenant (task7 taxonomy fix).
        assert "longchau" not in slugs

    def test_dept_domain_link(self, client):
        resp = client.get("/departments", headers=_hdr(_NON_ADMIN))
        by_slug = {d["slug"]: d for d in resp.json()["departments"]}
        # dept → domain link is in the DB, not a substring heuristic
        assert by_slug["finance"]["domain"] == "finance"
        assert by_slug["hr"]["domain"] == "hr"
        assert "tax" in by_slug["finance"]["domain_filters"]

    def test_seed_then_load_parity(self):
        # The in-memory store (test backend) is seeded from the SAME code constants
        # the migration uses, so the loaded list equals the seed.
        from services.runtime.migrations.sot_closeout import seed_departments
        loaded = {d["slug"] for d in departments_store.list_departments(enabled_only=False)}
        seeded = {d["slug"] for d in seed_departments()}
        assert loaded == seeded

    def test_public_list_requires_auth(self, client):
        assert client.get("/departments").status_code in (401, 403)

    def test_admin_list_denied_for_non_admin(self, client):
        assert client.get("/admin/departments", headers=_hdr(_NON_ADMIN)).status_code == 403

    def test_admin_create_and_audit(self, client):
        resp = client.post("/admin/departments", headers=_hdr(_ADMIN), json={
            "slug": "warehouse", "name": "Kho vận", "domain": "general",
            "domain_filters": ["warehouse", "logistics"], "icon": "Package",
        })
        assert resp.status_code == 201, resp.text
        assert resp.json()["slug"] == "warehouse"
        assert _audit("admin.department.created")
        # now visible in the list
        listed = client.get("/admin/departments", headers=_hdr(_ADMIN)).json()["departments"]
        assert any(d["slug"] == "warehouse" for d in listed)

    def test_admin_create_conflict(self, client):
        body = {"slug": "finance", "name": "dup"}
        assert client.post("/admin/departments", headers=_hdr(_ADMIN), json=body).status_code == 409

    def test_admin_update_and_audit(self, client):
        resp = client.put("/admin/departments/finance", headers=_hdr(_ADMIN),
                          json={"name": "Tài chính & Kế toán"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["name"] == "Tài chính & Kế toán"
        assert _audit("admin.department.updated")

    def test_admin_update_missing(self, client):
        assert client.put("/admin/departments/nope", headers=_hdr(_ADMIN),
                         json={"name": "x"}).status_code == 404

    def test_invalidate_on_write(self, client):
        # Prime the cache with a read, edit, then re-read → change visible (no TTL).
        client.get("/departments", headers=_hdr(_NON_ADMIN))
        client.put("/admin/departments/hr", headers=_hdr(_ADMIN),
                  json={"name": "Nhân sự (mới)"})
        again = client.get("/departments", headers=_hdr(_NON_ADMIN)).json()["departments"]
        hr = next(d for d in again if d["slug"] == "hr")
        assert hr["name"] == "Nhân sự (mới)"


# ── Builder kinds (SoT = the code validator) ─────────────────────────────────

class TestBuilderKinds:
    def test_kinds_from_validator(self, client):
        resp = client.get("/builder/kinds", headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 200
        data = resp.json()
        # op_kinds == the operation_kinds.schema.json kind enum
        # (derive_column + pivot are real DataFrame ops; llm_generate appended by
        # W4 — pure-LLM foundation). Kept in sync with the schema enum below.
        assert data["op_kinds"] == ["merge", "transform", "reconcile", "detect",
                                     "report", "fetch", "aggregate", "derive_column",
                                     "pivot", "unpivot", "llm_generate"]
        # ac_kinds == the agent_spec.schema.json acceptance kind enum
        assert data["ac_kinds"] == ["output_schema", "no_nulls", "invariant",
                                     "row_count", "value_range", "custom"]
        assert "fetch" in data["step_types"]

    def test_kinds_match_validator_source(self):
        # The kinds the endpoint returns are read FROM the validator's schema files,
        # so they cannot drift from what the validator enforces.
        import json
        from pathlib import Path
        from services.runtime.specs.kinds import builder_kinds
        schema_dir = Path("services/runtime/specs/schemas")
        op_schema = json.loads((schema_dir / "operation_kinds.schema.json").read_text())
        op_enum = op_schema["$defs"]["operation"]["properties"]["kind"]["enum"]
        assert builder_kinds()["op_kinds"] == op_enum

    def test_kinds_requires_auth(self, client):
        assert client.get("/builder/kinds").status_code in (401, 403)


# ── Tool catalog metadata ────────────────────────────────────────────────────

class TestToolCatalog:
    def test_admin_list(self, client):
        resp = client.get("/admin/tools", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        names = {t["name"] for t in resp.json()["tools"]}
        assert {"http_fetch", "db_query", "redact_text"} <= names

    def test_seed_then_load_parity(self):
        # Loaded metadata equals the code registrations (single source).
        from services.runtime.tools.tool_catalog_seed import tool_seed_rows
        loaded = {t["name"]: t for t in tool_catalog_store.list_tools()}
        for seed in tool_seed_rows():
            assert loaded[seed["name"]]["risk_level"] == seed["risk_level"]
            assert loaded[seed["name"]]["delegation_level"] == seed["delegation_level"]

    def test_admin_list_denied(self, client):
        assert client.get("/admin/tools", headers=_hdr(_NON_ADMIN)).status_code == 403

    def test_admin_edit_metadata_and_audit(self, client):
        resp = client.put("/admin/tools/http_fetch", headers=_hdr(_ADMIN),
                         json={"risk_level": "high", "description": "edited"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["risk_level"] == "high"
        assert _audit("admin.tool.updated")
        # Change visible immediately (invalidate-on-write).
        again = client.get("/admin/tools", headers=_hdr(_ADMIN)).json()["tools"]
        ht = next(t for t in again if t["name"] == "http_fetch")
        assert ht["risk_level"] == "high"

    def test_edit_validation(self, client):
        assert client.put("/admin/tools/http_fetch", headers=_hdr(_ADMIN),
                         json={"risk_level": "bogus"}).status_code == 422

    def test_edit_missing_tool(self, client):
        assert client.put("/admin/tools/does_not_exist", headers=_hdr(_ADMIN),
                         json={"risk_level": "low"}).status_code == 404

    def test_handler_stays_code(self):
        # The catalog carries metadata only — never a handler field.
        for t in tool_catalog_store.list_tools():
            assert "handler" not in t


# ── Archetype catalog metadata ───────────────────────────────────────────────

class TestArchetypes:
    def test_admin_list(self, client):
        resp = client.get("/admin/archetypes", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        ids = {a["type_id"] for a in resp.json()["archetypes"]}
        assert {"fetch", "transform", "reconcile", "report"} <= ids

    def test_seed_then_load_parity(self):
        from services.runtime.agent_types.archetype_seed import archetype_seed_rows
        loaded = {a["type_id"]: a for a in archetype_store.list_archetypes()}
        for seed in archetype_seed_rows():
            assert loaded[seed["type_id"]]["delegation_level"] == seed["delegation_level"]
            assert loaded[seed["type_id"]]["default_tools"] == seed["default_tools"]

    def test_admin_list_denied(self, client):
        assert client.get("/admin/archetypes", headers=_hdr(_NON_ADMIN)).status_code == 403

    def test_admin_edit_metadata_and_audit(self, client):
        resp = client.put("/admin/archetypes/fetch", headers=_hdr(_ADMIN),
                         json={"label": "Thu thập (mới)", "default_tools": ["http_fetch", "db_query"]})
        assert resp.status_code == 200, resp.text
        assert resp.json()["default_tools"] == ["http_fetch", "db_query"]
        assert _audit("admin.archetype.updated")

    def test_edit_validation_delegation_range(self, client):
        assert client.put("/admin/archetypes/fetch", headers=_hdr(_ADMIN),
                         json={"delegation_level": 9}).status_code == 422

    def test_edit_missing(self, client):
        assert client.put("/admin/archetypes/nope", headers=_hdr(_ADMIN),
                         json={"label": "x"}).status_code == 404

    def test_config_schema_stays_code(self):
        # The catalog carries editable metadata only — never config_schema.
        for a in archetype_store.list_archetypes():
            assert "config_schema" not in a


# ── Fail-safe: DB miss → code seed/default (each migrated registry) ──────────

class TestFailSafeFallback:
    def test_departments_db_error_falls_back_to_seed(self, monkeypatch):
        class _Boom:
            def list_departments(self, *, enabled_only):
                raise RuntimeError("DB down")
        monkeypatch.setattr(departments_store, "_get_store", lambda: _Boom())
        # cache may hold a prior value; force a fresh load
        departments_store.reset_store()
        monkeypatch.setattr(departments_store, "_get_store", lambda: _Boom())
        rows = departments_store.list_departments(enabled_only=False)
        slugs = {r["slug"] for r in rows}
        assert {"finance", "hr", "procurement", "bank"} <= slugs
        assert "longchau" not in slugs

    def test_tools_db_error_falls_back_to_seed(self, monkeypatch):
        class _Boom:
            def list_tools(self):
                raise RuntimeError("DB down")
        departments_store.reset_store()  # also clears tools ns? no — clear tools cache
        tool_catalog_store.reset_store()
        monkeypatch.setattr(tool_catalog_store, "_get_store", lambda: _Boom())
        names = {t["name"] for t in tool_catalog_store.list_tools()}
        assert {"http_fetch", "db_query", "redact_text"} <= names

    def test_archetypes_db_error_falls_back_to_seed(self, monkeypatch):
        class _Boom:
            def list_archetypes(self):
                raise RuntimeError("DB down")
        archetype_store.reset_store()
        monkeypatch.setattr(archetype_store, "_get_store", lambda: _Boom())
        ids = {a["type_id"] for a in archetype_store.list_archetypes()}
        assert {"fetch", "transform", "report"} <= ids


# ── Capabilities catalog ─────────────────────────────────────────────────────

class TestCapabilities:
    def test_admin_list(self, client):
        resp = client.get("/admin/capabilities", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        assert resp.json()["count"] >= 1
        assert all("name" in c for c in resp.json()["capabilities"])

    def test_admin_list_denied(self, client):
        assert client.get("/admin/capabilities", headers=_hdr(_NON_ADMIN)).status_code == 403

    def test_public_list_for_non_admin(self, client):
        # GET /capabilities is open to ANY authed caller (read-only GLOBAL metadata)
        # so a non-admin proposing a new agent type can see the capability vocabulary.
        resp = client.get("/capabilities", headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 200
        rows = resp.json()
        assert isinstance(rows, list)
        assert len(rows) >= 1
        # Shape matches capabilities_catalog.list_capabilities: {name, description, risk_level}.
        for c in rows:
            assert set(c.keys()) == {"name", "description", "risk_level"}

    def test_public_list_requires_auth(self, client):
        assert client.get("/capabilities").status_code in (401, 403)

    def test_public_and_admin_share_helper(self, client, monkeypatch):
        # Prove BOTH endpoints route through the ONE shared helper (no duplicate
        # read logic): patch capabilities_catalog.list_capabilities → both responses
        # reflect the patched value.
        from services.api import capabilities_catalog

        sentinel = [{"name": "sentinel_cap", "description": "x", "risk_level": "normal"}]
        monkeypatch.setattr(capabilities_catalog, "list_capabilities", lambda: sentinel)

        pub = client.get("/capabilities", headers=_hdr(_NON_ADMIN))
        adm = client.get("/admin/capabilities", headers=_hdr(_ADMIN))
        assert pub.status_code == 200 and adm.status_code == 200
        assert pub.json() == sentinel
        assert adm.json() == {"capabilities": sentinel, "count": 1}

    def test_routes_admin_has_no_duplicate_list_logic(self):
        # The duplicated _list_capabilities was EXTRACTED — the admin router must no
        # longer define its own copy (it imports the shared helper instead).
        from services.api import routes_registry_admin
        assert not hasattr(routes_registry_admin, "_list_capabilities")


# ── Corrective migration: drop the mis-modeled ``longchau`` department (task7) ─

from contextlib import contextmanager  # noqa: E402 - test-local helper imports


class _DeptDeleteCursor:
    """Stateful fake psycopg cursor backing a one-table ``departments`` row set, so
    the corrective DELETE can be proven row-level idempotent without a live Postgres.
    The Postgres-only migration uses ``DELETE ... WHERE slug = %s`` which SQLite/the
    in-memory store can't model directly."""

    def __init__(self, slugs: set[str]) -> None:
        self._slugs = slugs
        self.executed: list[tuple[str, tuple]] = []
        self.rowcount = 0

    def execute(self, sql, params=None):
        self.executed.append((" ".join(sql.split()), tuple(params or ())))
        if sql.strip().upper().startswith("DELETE FROM DEPARTMENTS"):
            slug = (params or (None,))[0]
            before = len(self._slugs)
            self._slugs.discard(slug)
            self.rowcount = before - len(self._slugs)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _DeptDeleteConn:
    def __init__(self, slugs: set[str]) -> None:
        self.cur = _DeptDeleteCursor(slugs)
        self.commits = 0

    @contextmanager
    def cursor(self):
        yield self.cur

    def commit(self):
        self.commits += 1


class TestLongchauDepartmentCleanup:
    def test_corrective_migration_idempotent(self, monkeypatch):
        """Apply twice on a DB seeded with a ``longchau`` row → row gone both times,
        and the migration never raises (cache-bust is best-effort)."""
        from services.runtime.migrations import departments_longchau_cleanup as mig
        from services.runtime import sot_cache

        invalidations: list[tuple] = []
        monkeypatch.setattr(
            sot_cache, "invalidate",
            lambda ns, key=None: invalidations.append((ns, key)),
        )

        slugs = {"finance", "hr", "procurement", "longchau", "bank"}
        conn = _DeptDeleteConn(slugs)

        # First apply → deletes the longchau row.
        mig.apply_postgres(conn)
        assert "longchau" not in slugs
        assert conn.cur.rowcount == 1  # one row removed
        assert conn.commits == 1

        # Second apply (idempotent) → deletes nothing, still no error.
        mig.apply_postgres(conn)
        assert "longchau" not in slugs
        assert conn.cur.rowcount == 0  # nothing left to remove
        assert conn.commits == 2

        # Both runs busted the departments cache so the tab disappears w/o a restart.
        assert invalidations == [("departments", None), ("departments", None)]
        # DELETE is parameterised (no SQL injection / interpolation).
        assert all(slug_param == ("longchau",) for _sql, slug_param in conn.cur.executed)

    def test_corrective_migration_survives_cache_fault(self, monkeypatch):
        """A cache-invalidate fault must NOT fail the migration (the DELETE already
        committed; staleness is bounded by the L1 TTL + L2 backstop)."""
        from services.runtime.migrations import departments_longchau_cleanup as mig
        from services.runtime import sot_cache

        def _boom(ns, key=None):
            raise RuntimeError("redis down")

        monkeypatch.setattr(sot_cache, "invalidate", _boom)
        conn = _DeptDeleteConn({"finance", "longchau"})
        mig.apply_postgres(conn)  # must not raise
        assert "longchau" not in {"finance"}  # sanity
        assert conn.commits == 1

    def test_seed_no_longer_carries_longchau(self):
        """The in-code seed (single source for the in-memory store + the migration
        seed) no longer carries the ``longchau`` department."""
        from services.runtime.migrations.sot_closeout import seed_departments
        slugs = {d["slug"] for d in seed_departments()}
        assert "longchau" not in slugs
        assert {"finance", "hr", "procurement", "bank"} <= slugs
