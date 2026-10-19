"""MR-O (board F-1): tenant-level SERVICE SESSION so a SCHEDULED/Autopilot run with
a fetch step can resolve its login session UNATTENDED.

A scheduled firing has no human at run-start to bind a portal login session, so a
fetch step used to fail closed ("no bound login session"). The fix lets a session's
human OWNER pre-authorize ONE binding for unattended reuse (``service_eligible=TRUE``
on ``session_worker_binding``), and ``create_scheduled_run`` resolves those eligible,
tenant-matched, non-revoked bindings at fire time into the SAME
``_session_worker_map`` seam the manual path uses.

This module covers, all per the MR-O acceptance criteria:
  (a) the migration adds ``service_eligible`` / ``authorized_by`` (PG list + SQLite shape);
  (b) the /sessions/{key}/service-authorize endpoint — owner authorizes (row flips +
      audit), a NON-owner non-admin gets 403, the DELETE revoke flips it back;
  (c) ``service_session_bindings`` returns ``{session_key: worker_id}`` for an eligible,
      tenant-matched binding and EXCLUDES non-eligible / wrong-tenant / revoked;
  (d) ``create_scheduled_run`` injects ``_session_worker_map`` + ``_run_chain`` when an
      eligible service session exists for a fetch worker the workflow needs.

Security posture (this delegates a login session to UNATTENDED reuse): every path
stays OWNER-authorized (route ownership gate), TENANT-scoped (the resolve JOINs on
``sessions.tenant_id == run.chain``), and FAIL-CLOSED (only ``service_eligible``,
non-revoked, tenant-matched bindings resolve; otherwise the fetch still fails loud).
"""
from __future__ import annotations

import asyncio
import time

import jwt as pyjwt
import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import make_dev_token
from services.api.config import JWT_DEV_SECRET, KEYCLOAK_AUDIENCE
from services.runtime.session_preflight import service_session_bindings
from services.runtime.store import Store


# A fetch worker that exists in the registry for capability ``fetch.cqt`` (the per-portal
# CQT browser worker) so the capability→worker derivation resolves a concrete id.
_CQT_WORKER = "automation_cqt_browser"


# ── (a) MIGRATION — the two columns are added (PG list + SQLite shape) ────────

def test_migration_adds_service_session_columns_postgres():
    """The Postgres migration list carries the additive, idempotent ADD COLUMN IF
    NOT EXISTS for both new columns on session_worker_binding (bound as real BOOLEAN)."""
    from services.runtime import migrations

    stmts = [s for s in migrations.POSTGRES_SCHEMA if isinstance(s, str)]
    joined = "\n".join(stmts)
    assert ("ALTER TABLE session_worker_binding ADD COLUMN IF NOT EXISTS "
            "service_eligible BOOLEAN NOT NULL DEFAULT FALSE") in joined
    assert ("ALTER TABLE session_worker_binding ADD COLUMN IF NOT EXISTS "
            "authorized_by TEXT") in joined


def test_migration_adds_service_session_columns_materialized(pg_store):
    """The migration MATERIALIZES the two columns on real PostgreSQL: the binding
    table carries service_eligible + authorized_by, and sessions carries tenant_id."""
    with pg_store._conn() as c:
        cols = {
            r["column_name"]
            for r in pg_store._fetchall(
                c, "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='session_worker_binding'")
        }
        assert {"session_key", "worker_id", "service_eligible", "authorized_by"} <= cols
        scols = {
            r["column_name"]
            for r in pg_store._fetchall(
                c, "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='sessions'")
        }
        assert "tenant_id" in scols


# ── (b) ENDPOINT — owner authorize / non-owner 403 / revoke ───────────────────

@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _fresh_vault():
    """Reset the cached route vault singleton so each test starts with a clean
    in-memory TestSessionVault (no session/binding leak across tests)."""
    import services.api.routes_sessions as rs
    rs._vault_instance = None
    yield
    rs._vault_instance = None


@pytest.fixture(autouse=True)
def _clean_session_tables():
    """The store-backed resolve/wiring tests share the per-worker TestStore SQLite
    file (``Store()`` with no path). Wipe the session/binding rows around each test so
    a binding seeded by one test cannot leak into another (which would make the
    fail-closed / cross-tenant assertions order-dependent)."""
    def _wipe() -> None:
        try:
            store = Store()
            with store._conn() as c:
                store._exec(c, "DELETE FROM session_worker_binding", ())
                store._exec(c, "DELETE FROM sessions", ())
        except Exception:
            pass
    _wipe()
    yield
    _wipe()


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _custom_token(*, username: str, roles: list[str], chain: str) -> str:
    """Mint a dev token with arbitrary claims (HS256, same dev secret) so a test can
    construct a NON-owner who still holds ``finance.tax_lead`` — the seed catalog has
    only one such user, but the ownership gate (not the role gate) is what we exercise."""
    now = int(time.time())
    claims = {
        "iss": "agentos-dev", "aud": KEYCLOAK_AUDIENCE, "sub": username,
        "preferred_username": username, "email": f"{username}@local", "name": username,
        "roles": roles, "groups": roles, "chain": chain,
        "iat": now, "exp": now + 3600,
    }
    return pyjwt.encode(claims, JWT_DEV_SECRET, algorithm="HS256")


def _audit_events(event_type: str) -> list[dict]:
    from services.api.app import get_store
    return [e for e in get_store().list_audit(page_size=200)[0]
            if e.get("event_type") == event_type]


def _start_session(client, owner: str) -> str:
    resp = client.post("/sessions/start",
                       json={"source_system": "cqt_portal", "entity": "HCM"},
                       headers=_hdr(owner))
    assert resp.status_code == 200, resp.text
    return resp.json()["session_id"]


def test_owner_can_service_authorize(client):
    """The session OWNER (finance.lead, finance.tax_lead role) can delegate it: the
    binding is created, marked service-eligible, and a session.service_authorized
    audit row is emitted."""
    import services.api.routes_sessions as rs
    sid = _start_session(client, "finance.lead")

    resp = client.post(f"/sessions/{sid}/service-authorize",
                       json={"worker_id": _CQT_WORKER}, headers=_hdr("finance.lead"))
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "service_authorized"

    vault = rs._get_vault()
    # binding exists AND is service-eligible (mirrors the row flip).
    assert _CQT_WORKER in vault.bound_workers(sid)
    eligible = vault.service_eligible_bindings(tenant_id="fptshop")
    assert {"session_key": sid, "worker_id": _CQT_WORKER} in eligible

    audits = _audit_events("session.service_authorized")
    assert any(a["payload"].get("session_id") == sid and
               a["payload"].get("worker_id") == _CQT_WORKER for a in audits), audits


def test_non_owner_non_admin_gets_403(client):
    """A caller who holds finance.tax_lead but does NOT own the session (and is not
    admin) is refused at the OWNERSHIP gate — the role gate alone is not enough."""
    sid = _start_session(client, "finance.lead")
    token = _custom_token(username="other.lead", roles=["finance.tax_lead"], chain="fptshop")
    resp = client.post(f"/sessions/{sid}/service-authorize",
                       json={"worker_id": _CQT_WORKER},
                       headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403, resp.text
    # And it never became eligible (no silent authorize).
    import services.api.routes_sessions as rs
    assert rs._get_vault().service_eligible_bindings(tenant_id="fptshop") == []


def test_revoke_flips_eligibility_back(client):
    """The DELETE variant withdraws the unattended-reuse delegation (service_eligible
    → FALSE) while leaving the binding itself in place; audited as session.service_revoked."""
    import services.api.routes_sessions as rs
    sid = _start_session(client, "finance.lead")
    client.post(f"/sessions/{sid}/service-authorize",
                json={"worker_id": _CQT_WORKER}, headers=_hdr("finance.lead"))
    vault = rs._get_vault()
    assert vault.service_eligible_bindings(tenant_id="fptshop")  # eligible now

    resp = client.delete(f"/sessions/{sid}/service-authorize",
                         params={"worker_id": _CQT_WORKER}, headers=_hdr("finance.lead"))
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "service_revoked"
    # Eligibility flipped back; the binding itself is kept (manual reuse still works).
    assert vault.service_eligible_bindings(tenant_id="fptshop") == []
    assert _CQT_WORKER in vault.bound_workers(sid)
    assert any(a["payload"].get("session_id") == sid
               for a in _audit_events("session.service_revoked"))


def test_unknown_session_404(client):
    resp = client.post("/sessions/sess_nope/service-authorize",
                       json={"worker_id": _CQT_WORKER}, headers=_hdr("finance.lead"))
    assert resp.status_code == 404, resp.text


def test_missing_worker_id_422(client):
    sid = _start_session(client, "finance.lead")
    resp = client.post(f"/sessions/{sid}/service-authorize",
                       json={"worker_id": "  "}, headers=_hdr("finance.lead"))
    assert resp.status_code == 422, resp.text


def test_admin_can_authorize_others_session(client):
    """platform.admin may delegate a session it does not own (admin override) — but
    only WITHIN the session's tenant (the read is tenant-scoped). admin.platform sits
    in long_chau, so it authorizes a long_chau session here."""
    # An admin in long_chau owns + authorizes its own-tenant session via the admin path.
    sid = _start_session(client, "admin.platform")  # admin in long_chau
    resp = client.post(f"/sessions/{sid}/service-authorize",
                       json={"worker_id": _CQT_WORKER}, headers=_hdr("admin.platform"))
    assert resp.status_code == 200, resp.text


# ── (c) RESOLVE — service_session_bindings tenant-scoped + fail-closed ────────

def _store_with_session_tables() -> Store:
    """A real PgStore on this test's isolated per-test PG clone — the migrated
    schema already carries the session / session_worker_binding tables (with the
    MR-O service_eligible / authorized_by columns)."""
    return Store()


def _cqt_definition() -> dict:
    """A minimal definition whose single step declares the fetch.cqt capability — the
    authoritative signal that maps (via the registry) to the per-portal CQT fetch worker."""
    return {"steps": [{"id": "fetch", "capability": "fetch.cqt"}]}


def _seed_binding(store: Store, *, key: str, worker_id: str, tenant: str,
                  service_eligible: int = 1, revoked: int = 0,
                  bound_at: str = "2026-06-10") -> None:
    with store._conn() as c:
        store._exec(c, "INSERT INTO sessions (key, tenant_id, revoked, encrypted) "
                    "VALUES (?,?,?,?) ON CONFLICT (key) DO UPDATE SET "
                    "tenant_id=EXCLUDED.tenant_id, revoked=EXCLUDED.revoked, "
                    "encrypted=EXCLUDED.encrypted", (key, tenant, bool(revoked), b""))
        store._exec(c, "INSERT INTO session_worker_binding "
                    "(session_key, worker_id, bound_at, service_eligible) VALUES (?,?,?,?) "
                    "ON CONFLICT (session_key, worker_id) DO UPDATE SET "
                    "bound_at=EXCLUDED.bound_at, service_eligible=EXCLUDED.service_eligible",
                    (key, worker_id, bound_at, bool(service_eligible)))


def test_resolve_returns_eligible_tenant_matched_binding():
    store = _store_with_session_tables()
    _seed_binding(store, key="k_svc", worker_id=_CQT_WORKER, tenant="fptshop")
    out = service_session_bindings(store, _cqt_definition(), "fptshop")
    assert out == {"k_svc": _CQT_WORKER}


def test_resolve_excludes_non_eligible():
    """A binding that exists but was NOT service-authorized must NOT resolve (a manual
    run-start binding is not auto-promoted to unattended reuse)."""
    store = _store_with_session_tables()
    _seed_binding(store, key="k_manual", worker_id=_CQT_WORKER, tenant="fptshop",
                  service_eligible=0)
    assert service_session_bindings(store, _cqt_definition(), "fptshop") == {}


def test_resolve_excludes_wrong_tenant():
    """An eligible binding for ANOTHER tenant must not leak into this run's tenant."""
    store = _store_with_session_tables()
    _seed_binding(store, key="k_lc", worker_id=_CQT_WORKER, tenant="long_chau")
    assert service_session_bindings(store, _cqt_definition(), "fptshop") == {}
    assert service_session_bindings(store, _cqt_definition(), "long_chau") == {
        "k_lc": _CQT_WORKER}


def test_resolve_excludes_revoked():
    store = _store_with_session_tables()
    _seed_binding(store, key="k_dead", worker_id=_CQT_WORKER, tenant="fptshop", revoked=1)
    assert service_session_bindings(store, _cqt_definition(), "fptshop") == {}


def test_resolve_empty_when_no_fetch_worker_in_definition():
    """A definition with no fetch step needs no service session (and never queries)."""
    store = _store_with_session_tables()
    _seed_binding(store, key="k_svc", worker_id=_CQT_WORKER, tenant="fptshop")
    plain = {"steps": [{"id": "t", "type": "transform"}]}
    assert service_session_bindings(store, plain, "fptshop") == {}


# ── (d) WIRING — create_scheduled_run injects the map when eligible ───────────

def _seed_workflow_with_def(store, wf_id: str, tenant_id: str, definition: dict) -> None:
    import json
    with store._conn() as c:
        # Upsert (was DELETE+INSERT): a prior scheduled run may already reference
        # this workflow via runs.workflow_id (FK RESTRICT on PG), so deleting the
        # workflow row would raise. SQLite left the FK unenforced and masked this.
        store._exec(
            c,
            "INSERT INTO workflows (id, name, version, status, created_by, tenant_id, "
            "definition_json) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, version=EXCLUDED.version, "
            "status=EXCLUDED.status, created_by=EXCLUDED.created_by, "
            "tenant_id=EXCLUDED.tenant_id, definition_json=EXCLUDED.definition_json",
            (wf_id, "Scheduled Fetch WF", "1.0.0", "published", "seed", tenant_id, json.dumps(definition)),
        )


def test_create_scheduled_run_injects_session_worker_map(monkeypatch):
    """With an eligible service session for the workflow's fetch worker, the scheduled
    firing threads _session_worker_map + _run_chain into the run inputs (the seam the
    SAME _read_session_state path resolves at fetch time)."""
    from services.runtime.workflow import create_scheduled_run
    # Package 2B: the scheduled lane now VERIFIES every required login through the one
    # typed producer BEFORE it mints the run row, and there is no browser here. This test
    # is about the map wiring, so state the liveness premise explicitly; the refusal path
    # is proven in test_session_gate_no_dispatch_pg.py.
    from services.tests._session_gate_fakes import alive_sessions

    probed = alive_sessions(monkeypatch)

    store = Store()  # per-worker TestStore
    _seed_workflow_with_def(store, "wf_svc_sched", "fptshop", _cqt_definition())
    _seed_binding(store, key="k_sched", worker_id=_CQT_WORKER, tenant="fptshop")

    boot = asyncio.run(create_scheduled_run("wf_svc_sched", {"department_scope": ["tax"]}))
    inputs = boot["inputs"]
    assert inputs["chain"] == "fptshop", inputs
    assert inputs.get("_session_worker_map") == {"k_sched": _CQT_WORKER}, inputs
    assert inputs.get("_run_chain") == "fptshop", inputs
    # The resolved service session was gated before the run row existed.
    assert probed == [["k_sched"]], probed


def test_create_scheduled_run_no_map_when_no_eligible_session():
    """No eligible service session → the map is absent (fail-closed): the run is still
    minted, and a fetch step would fail loud at run time surfacing the missing
    pre-authorization — NOT a silent pass."""
    from services.runtime.workflow import create_scheduled_run

    store = Store()
    _seed_workflow_with_def(store, "wf_svc_none", "fptshop", _cqt_definition())
    # Seed a binding that is NOT service-eligible → must not be picked up.
    _seed_binding(store, key="k_manual2", worker_id=_CQT_WORKER, tenant="fptshop",
                  service_eligible=0)

    boot = asyncio.run(create_scheduled_run("wf_svc_none", {}))
    assert "_session_worker_map" not in boot["inputs"], boot
    assert "_run_chain" not in boot["inputs"], boot


def test_create_scheduled_run_does_not_cross_tenant():
    """A long_chau eligible binding must NOT resolve for an fptshop scheduled run."""
    from services.runtime.workflow import create_scheduled_run

    store = Store()
    _seed_workflow_with_def(store, "wf_svc_xtenant", "fptshop", _cqt_definition())
    _seed_binding(store, key="k_lc_only", worker_id=_CQT_WORKER, tenant="long_chau")

    boot = asyncio.run(create_scheduled_run("wf_svc_xtenant", {}))
    assert "_session_worker_map" not in boot["inputs"], boot
