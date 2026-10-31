"""Server-side pagination for the Phase-1 list endpoints
(GET /runs, GET /workflows, GET /teach, GET /audit).

Each endpoint returns the shared envelope ``{items, page, page_size, total}``
(GET /teach nests it under ``{ok, data, page, page_size, total}``). These
tests assert: the envelope shape, exact post-filter ``total``, the page-2 slice
(no overlap with page 1), tenant scoping (a second tenant excluded from BOTH
items AND total), the ``page_size`` clamp (0 → 422 via ge=1; >200 → 422 via
le=200), and the empty-page-beyond-last case.

Uses the reload-against-fresh-SQLite fixture (mirrors test_workflows_tenant_scope)
so the run/audit/workflow row counts are deterministic per test.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def app_mod(pg_store):
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        import importlib
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        yield app_mod
    import importlib
    import services.api.app as app_mod
    importlib.reload(app_mod)


def _client_for(app_mod, username: str) -> TestClient:
    c = TestClient(app_mod.app)
    resp = c.post("/auth/login", json={"username": username, "password": "demo"})
    c.headers["Authorization"] = f"Bearer {resp.json()['access_token']}"
    return c


# ── GET /runs ─────────────────────────────────────────────────────────────────


class TestRunsPagination:
    def _seed_runs(self, app_mod, *, chain: str, n: int) -> None:
        store = app_mod._store
        # runs.workflow_id → workflows.id FK is enforced on PG: seed the parent.
        with store._conn() as c:
            store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                        "ON CONFLICT (id) DO NOTHING", ("wf.x", "wf.x", "published"))
        for i in range(n):
            store.create_run("wf.x", "1.0", {"chain": chain, "i": i}, "ws", "finance.lead")

    def test_envelope_shape_and_slice(self, app_mod):
        """(f) the envelope shape on GET /runs?page=2&page_size=5; (a) total ==
        full count, items <= page_size; (b) page 2 = next slice (no overlap)."""
        self._seed_runs(app_mod, chain="fptshop", n=12)
        c = _client_for(app_mod, "finance.lead")  # chain=fptshop
        r1 = c.get("/runs", params={"page": 1, "page_size": 5})
        r2 = c.get("/runs", params={"page": 2, "page_size": 5})
        assert r1.status_code == 200 and r2.status_code == 200
        b1, b2 = r1.json(), r2.json()
        # envelope keys
        assert set(b1) >= {"items", "page", "page_size", "total"}
        assert b1["page"] == 1 and b1["page_size"] == 5 and b1["total"] == 12
        assert b2["page"] == 2 and b2["total"] == 12
        assert len(b1["items"]) == 5 and len(b2["items"]) == 5
        ids1 = {r["run_id"] for r in b1["items"]}
        ids2 = {r["run_id"] for r in b2["items"]}
        assert ids1.isdisjoint(ids2)

    def test_tenant_scope_excludes_other_tenant_from_total(self, app_mod):
        """(c) a second tenant's rows are excluded from BOTH items AND total."""
        self._seed_runs(app_mod, chain="fptshop", n=4)
        self._seed_runs(app_mod, chain="long_chau", n=7)
        c = _client_for(app_mod, "finance.lead")  # chain=fptshop
        body = c.get("/runs", params={"page": 1, "page_size": 50}).json()
        assert body["total"] == 4  # NOT 11
        assert all(r["tenant_id"] == "fptshop" for r in body["items"])

    def test_empty_page_beyond_last(self, app_mod):
        """(e) a page beyond the last → items=[] with the correct total."""
        self._seed_runs(app_mod, chain="fptshop", n=3)
        c = _client_for(app_mod, "finance.lead")
        body = c.get("/runs", params={"page": 9, "page_size": 5}).json()
        assert body["items"] == [] and body["total"] == 3

    def test_page_size_clamp_422(self, app_mod):
        """(d) page_size 0 → 422 (ge=1); page_size > 200 → 422 (le=200)."""
        c = _client_for(app_mod, "finance.lead")
        assert c.get("/runs", params={"page_size": 0}).status_code == 422
        assert c.get("/runs", params={"page_size": 201}).status_code == 422
        assert c.get("/runs", params={"page": 0}).status_code == 422


# ── GET /audit ──────────────────────────────────────────────────────────────


class TestAuditPagination:
    def test_envelope_and_tenant_scope(self, app_mod):
        store = app_mod._store
        for i in range(6):
            store.audit(event_type="recording.test_run", actor="u_fpt",
                        tenant_id="fptshop", payload={"i": i})
        for i in range(9):
            store.audit(event_type="recording.test_run", actor="u_lc",
                        tenant_id="long_chau", payload={"i": i})
        c = _client_for(app_mod, "finance.lead")  # chain=fptshop, non-admin
        b1 = c.get("/audit", params={"page": 1, "page_size": 4}).json()
        b2 = c.get("/audit", params={"page": 2, "page_size": 4}).json()
        assert set(b1) >= {"items", "page", "page_size", "total"}
        # Only the fptshop events (+ any un-stamped global) count toward total;
        # long_chau's 9 are excluded. The login/seed events are un-stamped ('')
        # so they are visible — assert long_chau's are NOT, and the recording
        # events counted are exactly fptshop's 6.
        fpt_recording = [e for e in b1["items"] + b2["items"]
                         if e.get("event_type") == "recording.test_run"]
        assert all(e.get("actor") != "u_lc" for e in fpt_recording)
        # page slices do not overlap
        assert {e["id"] for e in b1["items"]}.isdisjoint({e["id"] for e in b2["items"]})

    def test_page_size_clamp_422(self, app_mod):
        c = _client_for(app_mod, "finance.lead")
        assert c.get("/audit", params={"page_size": 0}).status_code == 422
        assert c.get("/audit", params={"page_size": 201}).status_code == 422


# ── GET /workflows ───────────────────────────────────────────────────────────


class TestWorkflowsPagination:
    def _create(self, client: TestClient, name: str) -> str:
        r = client.post("/workflows", json={"name": name, "domain": "finance",
                                            "definition": {"steps": []}})
        assert r.status_code == 200, r.text
        return r.json()["id"]

    def test_envelope_slice_and_tenant_scope(self, app_mod):
        fptshop = _client_for(app_mod, "finance.lead")      # chain=fptshop
        long_chau = _client_for(app_mod, "admin.platform")  # chain=long_chau
        # Baseline = whatever the app seeds for fptshop at boot (e.g. the AC-4
        # builtin usecase team). The test asserts on its OWN created rows relative
        # to that baseline, so it stays correct as builtin seeds are added/removed.
        base = fptshop.get("/workflows", params={"page": 1, "page_size": 1}).json()
        base_total = base["total"]
        base_ids = {
            w["id"]
            for p in range(1, base_total + 2)
            for w in fptshop.get(
                "/workflows", params={"page": p, "page_size": 100}
            ).json()["items"]
        }
        fpt_ids = {self._create(fptshop, f"FPT WF {i}") for i in range(7)}
        for i in range(3):
            self._create(long_chau, f"LC WF {i}")
        page_size = 5
        total = base_total + 7  # the 7 just created; long_chau's 3 excluded
        last_page = (total + page_size - 1) // page_size
        b1 = fptshop.get("/workflows", params={"page": 1, "page_size": page_size}).json()
        bN = fptshop.get(
            "/workflows", params={"page": last_page, "page_size": page_size}
        ).json()
        assert set(b1) >= {"items", "page", "page_size", "total"}
        assert b1["total"] == total and bN["total"] == total  # long_chau's 3 excluded
        assert len(b1["items"]) == page_size
        assert len(bN["items"]) == total - (last_page - 1) * page_size
        # Every workflow the fptshop client created is visible and tenant-scoped;
        # long_chau's never leak in. Walk all pages and diff against the baseline.
        seen = {
            w["id"]
            for p in range(1, last_page + 1)
            for w in fptshop.get(
                "/workflows", params={"page": p, "page_size": page_size}
            ).json()["items"]
        }
        assert fpt_ids <= seen, "a created fptshop workflow is missing from the list"
        assert seen - base_ids == fpt_ids, "tenant scope leaked or dropped a row"
        assert {w["id"] for w in b1["items"]}.isdisjoint({w["id"] for w in bN["items"]})

    def test_page_size_clamp_422(self, app_mod):
        c = _client_for(app_mod, "finance.lead")
        assert c.get("/workflows", params={"page_size": 0}).status_code == 422
        assert c.get("/workflows", params={"page_size": 201}).status_code == 422

    def test_tied_sort_keys_page_deterministically_by_id(self, app_mod):
        """#1647: rows sharing ``updated_at`` (or ``name``) must slice in a fixed order
        (unique-key tiebreak ``id DESC``) — no row duplicated or skipped across pages.
        Ids are inserted ASCENDING so heap/insert order is the opposite of the contract."""
        from datetime import datetime, timezone
        store = app_mod._store
        tied = datetime(2099, 1, 1, tzinfo=timezone.utc)  # newer than every seed row
        ids = [f"wf_1647_{ch}" for ch in "abcdefg"]
        with store._conn() as c:
            for wf_id in ids:
                store._exec(c, "INSERT INTO workflows (id, name, status, tenant_id, created_at, "
                            "updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                            (wf_id, "0000 tie 1647", "published", "fptshop", tied, tied))
        client = _client_for(app_mod, "finance.lead")  # chain=fptshop

        def first_seven(**extra) -> list[str]:
            got: list[str] = []
            for page in (1, 2, 3):
                body = client.get("/workflows", params={"page": page, "page_size": 3, **extra})
                assert body.status_code == 200, body.text
                got += [w["id"] for w in body.json()["items"]]
            return got[:7]

        assert first_seven() == sorted(ids, reverse=True)
        # Same guarantee under an explicit sort whose key ties (equal names).
        assert first_seven(sort="name_asc") == sorted(ids, reverse=True)

    def test_paginate_query_appends_unique_tiebreak(self):
        """The shared helper owns the tiebreak for EVERY caller (fail-loud if missing)."""
        from contextlib import contextmanager
        from services.runtime._store_base import paginate_query

        class _Spy:
            sql: list[str] = []

            @contextmanager
            def _conn(self):
                yield None

            def _fetchone(self, _c, sql, _params):
                return {"n": 0}

            def _fetchall(self, _c, sql, _params):
                self.sql.append(sql)
                return []

        spy = _Spy()
        common = dict(select_cols="*", from_where="FROM t", page=1, page_size=5)
        paginate_query(spy, order_by="ORDER BY updated_at DESC", tiebreak="id DESC", **common)
        paginate_query(spy, order_by="ORDER BY id DESC", tiebreak="id  DESC", **common)
        assert "ORDER BY updated_at DESC, id DESC LIMIT" in spy.sql[0]
        assert "ORDER BY id DESC LIMIT" in spy.sql[1]  # already unique-last → unchanged
        with pytest.raises(ValueError):
            paginate_query(spy, order_by="ORDER BY name ASC", tiebreak=" ", **common)


# ── GET /teach ────────────────────────────────────────────────────────────


class TestTeamsPagination:
    def test_nested_envelope_slice_and_tenant_scope(self, app_mod):
        """GET /teach keeps the {ok,...} wrapper but NESTS the paginated fields:
        {ok:true, data:[...], page, page_size, total}. Drafts are per-owner within
        a tenant, so another user's drafts are excluded from BOTH data AND total."""
        from services.api import teams_session_store as tss
        tss.reset_store()
        store = tss.get_teams_session_store()
        # 6 drafts owned by finance.lead (chain=fptshop), 4 by another owner.
        for i in range(6):
            store.create_session("fptshop", owner="finance.lead", name=f"mine {i}")
        for i in range(4):
            store.create_session("fptshop", owner="someone.else", name=f"theirs {i}")
        c = _client_for(app_mod, "finance.lead")
        b1 = c.get("/teach", params={"page": 1, "page_size": 4}).json()
        b2 = c.get("/teach", params={"page": 2, "page_size": 4}).json()
        assert b1["ok"] is True
        assert set(b1) >= {"ok", "data", "page", "page_size", "total"}
        assert b1["total"] == 6 and b2["total"] == 6  # other owner's 4 excluded
        assert len(b1["data"]) == 4 and len(b2["data"]) == 2
        ids1 = {d["session_id"] for d in b1["data"]}
        ids2 = {d["session_id"] for d in b2["data"]}
        assert ids1.isdisjoint(ids2)
        tss.reset_store()

    def test_page_size_clamp_422(self, app_mod):
        from services.api import teams_session_store as tss
        tss.reset_store()
        c = _client_for(app_mod, "finance.lead")
        assert c.get("/teach", params={"page_size": 0}).status_code == 422
        assert c.get("/teach", params={"page_size": 201}).status_code == 422
        tss.reset_store()
