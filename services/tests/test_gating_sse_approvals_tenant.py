"""Gating-MR1 — cross-tenant SSE / approvals leaks + audit-chain FK gaps.

Covers the security fixes from the architecture-board gating review:

A. SSE tenant isolation
   * ``GET /runs/{id}/events`` enforces the run-scoped tenant gate (tenant-A
     cannot subscribe to tenant-B's run → 403; admin bypass; legacy chain-less
     run allowed).
   * The global firehose drain (``_drain_subscription``) hard-filters by the
     subscriber's tenant: subscriber=A sees only A-tagged + untagged envelopes,
     never B's; admin (tenant=None) sees all.

B. approvals tenant scoping
   * ``store.create_approval`` stamps ``approvals.tenant_id`` from the parent
     run's chain; a legacy run with no chain stamps NULL (visible to all).
   * ``GET /inbox`` returns A's approval to A, NOT to B; admin sees both; legacy
     NULL row visible to all.

C. audit-chain FK migration logic (DB-gated FakeCursor, mirrors
   test_phase2_integrity_tenant.py)
   * policy_decisions orphan-reconcile NULLs dangling refs (idempotent) so the
     FK LANDS after reconcile.
   * handoff_events FKs (run_id, invocation_id) add when zero orphans, skip
     (logged) on orphans, idempotent fast-path.
"""
from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api import routes_streams  # P7a: _drain_subscription moved here
from services.api.app import app
from services.api.auth import make_dev_token
from services.api.sse_bus import sse_bus, topic_run_events, TOPIC_RUNS_GLOBAL


# ── Helpers ─────────────────────────────────────────────────────────────────


def _bearer(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


class _FakeRequest:
    """Minimal ``Request`` stand-in for ``_drain_subscription``: never
    disconnected for the first N polls, then signals disconnect to end the gen."""

    def __init__(self, max_polls: int = 50):
        self._polls = 0
        self._max = max_polls

    async def is_disconnected(self) -> bool:
        self._polls += 1
        return self._polls > self._max

    @property
    def headers(self):  # pragma: no cover - not used by these tests
        return {}


async def _drain_collect(topic: str, tenant: str | None, *, timeout: float = 1.0):
    """Run the real ``_drain_subscription`` against the real bus and collect the
    events that pass the tenant filter, then end the generator."""
    req = _FakeRequest(max_polls=3)
    gen = routes_streams._drain_subscription(req, topic, tenant=tenant)
    out: list[dict] = []
    try:
        async with asyncio.timeout(timeout):
            async for ev in gen:
                out.append(json.loads(ev.data))
    except asyncio.TimeoutError:
        pass
    finally:
        await gen.aclose()
    return out


# ── A. Global-firehose drain tenant filter (unit) ────────────────────────────


@pytest.fixture(autouse=True)
def _reset_bus():
    sse_bus._reset_for_tests()
    yield
    sse_bus._reset_for_tests()


@pytest.mark.asyncio
async def test_drain_filters_other_tenant_for_non_admin_subscriber():
    """Subscriber bound to tenant A sees only A-tagged + untagged events; a
    B-tagged event is dropped (hard isolation, no leak)."""
    topic = TOPIC_RUNS_GLOBAL

    async def _publish():
        await asyncio.sleep(0.1)
        sse_bus.publish_sync(topic, "run.created", {"i": "A"}, tenant="fptshop")
        sse_bus.publish_sync(topic, "run.created", {"i": "B"}, tenant="long_chau")
        sse_bus.publish_sync(topic, "run.created", {"i": "sys"})  # untagged

    pub = asyncio.create_task(_publish())
    events = await _drain_collect(topic, tenant="fptshop", timeout=1.5)
    await pub

    seen = {e["data"]["i"] for e in events}
    assert "A" in seen, f"own-tenant event must pass; got {seen}"
    assert "sys" in seen, f"untagged legacy/system event must pass; got {seen}"
    assert "B" not in seen, f"other-tenant event MUST be dropped; got {seen}"


@pytest.mark.asyncio
async def test_drain_admin_sees_all_tenants():
    """Admin subscriber (tenant=None) sees every tenant's events."""
    topic = TOPIC_RUNS_GLOBAL

    async def _publish():
        await asyncio.sleep(0.1)
        sse_bus.publish_sync(topic, "run.created", {"i": "A"}, tenant="fptshop")
        sse_bus.publish_sync(topic, "run.created", {"i": "B"}, tenant="long_chau")

    pub = asyncio.create_task(_publish())
    events = await _drain_collect(topic, tenant=None, timeout=1.5)
    await pub

    seen = {e["data"]["i"] for e in events}
    assert {"A", "B"} <= seen, f"admin must see all tenants; got {seen}"


# ── A. Run-scoped SSE tenant gate (HTTP, 403 fast path) ──────────────────────


@pytest.fixture
def client_no_raise() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def _seed_run(store, tenant: str | None) -> str:
    # PG enforces runs.workflow_id → workflows.id (RESTRICT): ensure the workflow
    # row exists before create_run (the SQLite TestStore had no such FK).
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", ("wf_x", "n", "published"))
    inputs = {"chain": tenant} if tenant else {}
    return store.create_run("wf_x", "1", inputs, workspace="/tmp/ws", initiator="seed")


def test_run_events_403_cross_tenant(client_no_raise: TestClient, monkeypatch, pg_store):
    """A tenant-A run is NOT subscribable by a tenant-B user → 403."""
    from services.api import routes_runs

    store = pg_store
    monkeypatch.setattr(routes_runs, "_get_store", lambda: store)
    run_id = _seed_run(store, "long_chau")  # admin.platform's chain
    # finance.lead is chain=fptshop → cross-tenant → 403.
    r = client_no_raise.get(f"/runs/{run_id}/events", headers=_bearer("finance.lead"))
    assert r.status_code == 403, r.text


def test_run_events_404_unknown_run(client_no_raise: TestClient, monkeypatch, pg_store):
    from services.api import routes_runs

    store = pg_store
    monkeypatch.setattr(routes_runs, "_get_store", lambda: store)
    r = client_no_raise.get("/runs/run_missing/events", headers=_bearer("finance.lead"))
    assert r.status_code == 404, r.text


def test_run_events_legacy_chainless_run_allowed(pg_store):
    """A run with no recorded chain (legacy) is allowed for any tenant — the gate
    must not raise. Asserted directly on the gate the SSE handler invokes (opening
    the real 200 SSE stream via the in-process TestClient would block on the
    never-ending generator — see test_sse_streams.py's uvicorn note)."""
    from services.api.routes_runs_views import _assert_run_tenant
    from services.api.auth import Principal

    store = pg_store
    run_id = _seed_run(store, None)  # legacy, no chain
    p = Principal(username="seed", email="", name="", roles=["finance.tax_lead"],
                  groups=[], tenant_id="fptshop")
    # Owner of a legacy (chain-less) run may access it (per-user; not "visible to all").
    _assert_run_tenant(store, run_id, p)


def test_run_events_admin_bypasses_tenant_gate(pg_store):
    """An admin may subscribe to any tenant's run (gate bypass)."""
    from services.api.routes_runs_views import _assert_run_tenant
    from services.api.auth import Principal

    store = pg_store
    run_id = _seed_run(store, "long_chau")
    admin = Principal(username="admin.platform", email="", name="",
                      roles=["platform.admin"], groups=[], tenant_id="long_chau")
    _assert_run_tenant(store, run_id, admin)  # must not raise


# ── B. approvals tenant scoping ──────────────────────────────────────────────


def test_create_approval_stamps_tenant_from_run(pg_store):
    store = pg_store
    run_id = _seed_run(store, "fptshop")
    appr_id = store.create_approval(run_id, "step1", "finance.approver", {"summary": "s"})
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT tenant_id FROM approvals WHERE approval_id=?", (appr_id,))
    assert dict(row)["tenant_id"] == "fptshop"


def test_create_approval_legacy_run_stamps_null(pg_store):
    store = pg_store
    run_id = _seed_run(store, None)  # no chain
    appr_id = store.create_approval(run_id, "step1", "finance.approver", {})
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT tenant_id FROM approvals WHERE approval_id=?", (appr_id,))
    assert dict(row)["tenant_id"] is None


def test_inbox_tenant_isolation(client_no_raise: TestClient, monkeypatch, pg_store):
    """A's approval visible in A's /inbox, NOT B's; admin sees both; legacy NULL
    visible to everyone."""
    store = pg_store
    monkeypatch.setattr(app_module, "_store", store)

    run_a = _seed_run(store, "fptshop")
    run_b = _seed_run(store, "long_chau")
    run_legacy = _seed_run(store, None)
    appr_a = store.create_approval(run_a, "s", "finance.approver", {})
    appr_b = store.create_approval(run_b, "s", "finance.approver", {})
    appr_legacy = store.create_approval(run_legacy, "s", "finance.approver", {})

    # finance.lead → chain=fptshop (tax_lead role grants inbox access).
    r = client_no_raise.get("/inbox", headers=_bearer("finance.lead"))
    assert r.status_code == 200, r.text
    ids = {item["id"] for item in r.json()}
    assert appr_a in ids, "own-tenant approval must be visible"
    assert appr_legacy in ids, "legacy NULL approval must be visible to all"
    assert appr_b not in ids, "other-tenant approval MUST NOT leak"

    # admin.platform → sees all (no tenant filter).
    r2 = client_no_raise.get("/inbox", headers=_bearer("admin.platform"))
    assert r2.status_code == 200
    ids2 = {item["id"] for item in r2.json()}
    assert {appr_a, appr_b, appr_legacy} <= ids2, "admin must see all tenants"


def test_list_approvals_endpoint_tenant_isolation(client_no_raise: TestClient, monkeypatch, pg_store):
    """GET /approvals (same defect class as /inbox) must also tenant-scope:
    A sees own + legacy, NOT B's; admin sees all."""
    store = pg_store
    monkeypatch.setattr(app_module, "_store", store)

    run_a = _seed_run(store, "fptshop")
    run_b = _seed_run(store, "long_chau")
    run_legacy = _seed_run(store, None)
    appr_a = store.create_approval(run_a, "s", "finance.approver", {})
    appr_b = store.create_approval(run_b, "s", "finance.approver", {})
    appr_legacy = store.create_approval(run_legacy, "s", "finance.approver", {})

    r = client_no_raise.get("/approvals", headers=_bearer("finance.lead"))
    assert r.status_code == 200, r.text
    ids = {item["approval_id"] for item in r.json()}
    assert appr_a in ids and appr_legacy in ids
    assert appr_b not in ids, "other-tenant approval MUST NOT leak via /approvals"

    r2 = client_no_raise.get("/approvals", headers=_bearer("admin.platform"))
    ids2 = {item["approval_id"] for item in r2.json()}
    assert {appr_a, appr_b, appr_legacy} <= ids2


def test_decide_approval_403_cross_tenant(client_no_raise: TestClient, monkeypatch, pg_store):
    """MUTATION gate: a tenant-B approver MUST NOT approve/reject a tenant-A
    approval (guessing the id) → 403. Same-tenant approver passes the gate;
    admin bypasses. Closes the decide-side cross-tenant write leak."""
    from services.api import routes_runs

    store = pg_store
    monkeypatch.setattr(app_module, "_store", store)
    monkeypatch.setattr(routes_runs, "_get_store", lambda: store)

    # finance.approver is chain=fptshop. A long_chau approval must be off-limits.
    run_other = _seed_run(store, "long_chau")
    appr_other = store.create_approval(run_other, "s", "finance.approver", {})
    r = client_no_raise.post(f"/approvals/{appr_other}/decide",
                             json={"status": "approved"},
                             headers=_bearer("finance.approver"))
    assert r.status_code == 403, f"cross-tenant decide MUST be 403; got {r.status_code} {r.text}"

    # Same-tenant approval: the tenant gate must PASS (no 403). It may 200/409/5xx
    # downstream on Temporal/bus, but never 403/404 from the tenant gate.
    run_own = _seed_run(store, "fptshop")
    appr_own = store.create_approval(run_own, "s", "finance.approver", {})
    r2 = client_no_raise.post(f"/approvals/{appr_own}/decide",
                              json={"status": "approved"},
                              headers=_bearer("finance.approver"))
    assert r2.status_code != 403, f"same-tenant decide must pass the gate; got {r2.text}"

    # Admin (chain=long_chau) bypasses the gate even for an fptshop approval.
    run_admin = _seed_run(store, "fptshop")
    appr_admin = store.create_approval(run_admin, "s", "finance.approver", {})
    r3 = client_no_raise.post(f"/approvals/{appr_admin}/decide",
                              json={"status": "approved"},
                              headers=_bearer("admin.platform"))
    assert r3.status_code != 403, f"admin must bypass the tenant gate; got {r3.text}"


# ── C. audit-chain FK migration logic (DB-gated FakeCursor) ──────────────────


class _FakeCursor:
    """psycopg-cursor stand-in: scripts constraint-exists + orphan-count results
    and records executed SQL. Mirrors test_phase2_integrity_tenant._FakeCursor."""

    def __init__(self, *, constraint_present: bool, orphans_by_table: dict[str, int]):
        self._constraint_present = constraint_present
        self._orphans_by_table = orphans_by_table
        self.executed: list[str] = []
        self._next: object | None = None

    def execute(self, sql, params=None):
        self.executed.append(sql)
        norm = " ".join(sql.split())
        if "information_schema.table_constraints" in norm:
            self._next = (1,) if self._constraint_present else None
            return
        if "count(*)" in norm.lower():
            count = 0
            for tbl, n in self._orphans_by_table.items():
                if f"FROM {tbl} " in norm or f"from {tbl} " in norm.lower():
                    count = n
                    break
            self._next = (count,)
            return
        self._next = None

    def fetchone(self):
        return self._next


class _FakeConn:
    def __init__(self, cur: _FakeCursor):
        self._cur = cur
        self.committed = False

    def cursor(self):
        outer = self

        class _Ctx:
            def __enter__(self_inner):
                return outer._cur

            def __exit__(self_inner, *a):
                return False

        return _Ctx()

    def commit(self):
        self.committed = True


def test_pd_fk_lands_without_any_orphan_reconcile_update():
    """With 0 orphans the policy_decisions FK LANDS — and NO repair UPDATE is emitted.

    v2 shipped a ``_RECONCILE_PD_ORPHANS`` step that NULLed 5 dangling
    ``policy_decisions.invocation_id`` rows on the live v2 database before the FK could
    be added. T-33 deleted it: AgentOS v3 is a NEW database, so there is no orphan to
    repair and a repair UPDATE in the migration tree would be dead weight that also
    masks a real integrity bug. Assert the ABSENCE as the invariant, plus that the FK
    is still added with the non-destructive ``ON DELETE SET NULL``."""
    from services.runtime.migrations import audit_core_fk

    cur = _FakeCursor(constraint_present=False, orphans_by_table={
        "worker_invocations": 0, "contributions": 0,
        "policy_decisions": 0, "handoff_events": 0,
    })
    conn = _FakeConn(cur)
    audit_core_fk.apply_postgres(conn)
    joined = " ".join(" ".join(s.split()) for s in cur.executed)
    # No repair UPDATE, and nothing destructive.
    assert "UPDATE policy_decisions" not in joined
    assert "DELETE" not in joined.upper().replace("ON DELETE", "")
    # The FK lands, non-destructively.
    assert "ADD CONSTRAINT policy_decisions_invocation_id_fkey" in joined
    assert "ON DELETE SET NULL" in joined
    assert conn.committed


def test_handoff_events_fks_add_when_zero_orphans():
    from services.runtime.migrations import audit_core_fk

    cur = _FakeCursor(constraint_present=False, orphans_by_table={
        "worker_invocations": 0, "contributions": 0,
        "policy_decisions": 0, "handoff_events": 0,
    })
    conn = _FakeConn(cur)
    audit_core_fk.apply_postgres(conn)
    joined = " ".join(" ".join(s.split()) for s in cur.executed)
    assert "ADD CONSTRAINT handoff_events_run_id_fkey" in joined
    assert "ADD CONSTRAINT handoff_events_invocation_id_fkey" in joined
    # Both are SET NULL audit refs.
    assert joined.count("ON DELETE SET NULL") >= 2
    # Child-side indexes ensured.
    assert "CREATE INDEX IF NOT EXISTS idx_handoff_events_run" in joined
    assert "CREATE INDEX IF NOT EXISTS idx_handoff_events_invocation" in joined


def test_handoff_events_fk_skips_on_orphans(caplog):
    from services.runtime.migrations import audit_core_fk

    cur = _FakeCursor(constraint_present=False, orphans_by_table={
        "worker_invocations": 0, "contributions": 0,
        "policy_decisions": 0, "handoff_events": 3,
    })
    conn = _FakeConn(cur)
    with caplog.at_level("WARNING"):
        audit_core_fk.apply_postgres(conn)
    joined = " ".join(" ".join(s.split()) for s in cur.executed)
    # Orphaned handoff FKs NOT added…
    assert "ADD CONSTRAINT handoff_events_run_id_fkey" not in joined
    assert "ADD CONSTRAINT handoff_events_invocation_id_fkey" not in joined
    # …but no DELETE of the orphan rows.
    assert "DELETE" not in joined.upper().replace("ON DELETE", "")
    assert any("handoff_events_run_id_fkey NOT added" in r.message
               for r in caplog.records)


def test_handoff_events_fk_idempotent_fast_path():
    from services.runtime.migrations import audit_core_fk

    cur = _FakeCursor(constraint_present=True, orphans_by_table={})
    conn = _FakeConn(cur)
    audit_core_fk.apply_postgres(conn)
    joined = " ".join(" ".join(s.split()) for s in cur.executed)
    assert "ADD CONSTRAINT" not in joined  # all constraints already present
    # Indexes still ensured idempotently.
    assert "CREATE INDEX IF NOT EXISTS idx_handoff_events_run" in joined


def test_approvals_tenant_migration_idempotent_backfill():
    """The approvals_tenant migration emits ADD COLUMN IF NOT EXISTS + index +
    a guarded backfill from the parent run (idempotent — re-runnable)."""
    from services.runtime.migrations import approvals_tenant

    class _Cur:
        def __init__(self):
            self.executed: list[str] = []

        def execute(self, sql, params=None):
            self.executed.append(" ".join(sql.split()))

    class _Conn:
        def __init__(self):
            self.cur = _Cur()
            self.committed = False

        def cursor(self):
            outer = self

            class _C:
                def __enter__(self_inner):
                    return outer.cur

                def __exit__(self_inner, *a):
                    return False

            return _C()

        def commit(self):
            self.committed = True

    conn = _Conn()
    approvals_tenant.apply_postgres(conn)
    joined = " ".join(conn.cur.executed)
    assert "ADD COLUMN IF NOT EXISTS tenant_id TEXT" in joined
    assert "CREATE INDEX IF NOT EXISTS idx_approvals_tenant" in joined
    assert "UPDATE approvals SET tenant_id" in joined
    # Backfill only touches still-untagged rows (idempotent).
    assert "tenant_id IS NULL OR tenant_id = ''" in joined
    assert conn.committed
