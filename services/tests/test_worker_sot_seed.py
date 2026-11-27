"""Worker/capability SoT — seed-then-load + admin roster tests.

config-sot-migration P2 / bug B2: Postgres is now the runtime source of truth
for the worker roster. The hardcoded persona rosters are only the SEED SOURCE +
fail-safe fallback. These tests assert:

  * seed populates the workers AND capabilities tables (catalog no longer empty);
  * seed is idempotent (running twice does not duplicate);
  * load_from_db reproduces EXACTLY the same registry as the pure-hardcode path
    (behaviour parity — ids, skill_type, owner_role, risk_level, capabilities);
  * the DB-error / empty-after-seed fallback yields the full hardcode registry
    (the registry is NEVER empty);
  * admin CRUD: 403 for non-admins, owner_role validation, banned-name
    rejection, audit events, and write-through that refreshes the live registry.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime.workers.registry import WorkerRegistry
from services.runtime.workers.worker_seed import (
    build_seed_registry,
    register_all_rosters,
    seed_workers_to_db,
    seed_and_load_registry,
)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _shape(registry: WorkerRegistry) -> dict:
    """Canonical comparable shape of a registry: the governance-relevant fields."""
    out: dict[str, tuple] = {}
    for spec in registry.list_all():
        out[spec.worker_id] = (
            # AgentKind was removed (task #29): the persona's governance skill_type
            # (a plain string, no longer an enum) replaces the old ``kind.value``.
            spec.skill_type,
            spec.owner_role,
            spec.risk_level,
            tuple(sorted(c.name for c in spec.capabilities)),
        )
    return out


@pytest.fixture
def fresh_store(pg_store):
    """A fresh isolated real ``PgStore`` with EMPTY worker tables (PG-only harness).

    SQLite was removed, so a per-test ``Store(tmp_path)`` now RAISES. ``pg_store``
    is a real Postgres DB cloned from the migrated template — which seeds a
    ``__governance__`` sentinel worker (+ its capabilities) via the phase4c
    migration. Clear the three worker tables (links → workers → capabilities, FK
    order) so the seed-count assertions below see EXACTLY the hardcoded roster
    (34 workers / 32 capabilities / 34 links), not roster + the sentinel.
    """
    with pg_store._conn() as c:
        pg_store._exec(c, "DELETE FROM worker_capabilities")
        pg_store._exec(c, "DELETE FROM workers")
        pg_store._exec(c, "DELETE FROM capabilities")
    return pg_store


# ── Seed populates workers + capabilities ─────────────────────────────────────

class TestSeed:
    def test_seed_populates_workers_and_capabilities(self, fresh_store):
        count = seed_workers_to_db(fresh_store)
        # 7 bootstrap + 15 finance (HR-07b AD-7: + automation_portal_api)
        # + 4 enterprise/bank (deduped) + 3 pure-LLM (W4)
        # + 2 price-intel (W5: An Dò Giá / An So Giá) + 4 marketing (W6: An Biên Tập /
        # An Lịch Nội Dung / An Đăng Bài / An Đo Tương Tác).
        assert count == 34
        with fresh_store._conn() as c:
            n_workers = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM workers")[0])["n"]
            n_caps = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM capabilities")[0])["n"]
            n_links = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM worker_capabilities")[0])["n"]
        assert n_workers == 34
        assert n_caps > 0  # B2: capabilities catalog must NOT be empty
        assert n_links == 34

    def test_seed_is_idempotent(self, fresh_store):
        seed_workers_to_db(fresh_store)
        seed_workers_to_db(fresh_store)  # twice — must not duplicate
        with fresh_store._conn() as c:
            n_workers = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM workers")[0])["n"]
            n_links = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM worker_capabilities")[0])["n"]
        assert n_workers == 34
        assert n_links == 34

    def test_capability_catalog_covers_finance_caps(self, fresh_store):
        seed_workers_to_db(fresh_store)
        with fresh_store._conn() as c:
            names = {
                dict(r)["name"]
                for r in fresh_store._fetchall(c, "SELECT name FROM capabilities")
            }
        # A representative slice of the declared persona capabilities.
        assert {"fetch.cqt", "map.columns", "reconcile.bi_cqt",
                "orchestrate.cross_domain", "fetch.bank_statement"} <= names


# ── Behaviour parity: DB load == hardcode ────────────────────────────────────

class TestParity:
    def test_load_from_db_matches_hardcode(self, fresh_store):
        hardcode = build_seed_registry()
        live = WorkerRegistry()
        seed_and_load_registry(fresh_store, live)
        assert _shape(live) == _shape(hardcode)

    def test_parity_is_through_the_db_not_fallback(self, fresh_store):
        """Prove parity goes THROUGH the DB (not the in-memory fallback): seed,
        then load into a fresh registry with ONLY load_from_db (no seed, no
        fallback). If the DB round-trip dropped/mutated any worker this fails —
        making the parity assertion non-tautological."""
        seed_workers_to_db(fresh_store)
        # Sanity: the DB really holds the full roster (else "load" reads nothing).
        with fresh_store._conn() as c:
            n = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM workers")[0])["n"]
        assert n == 34
        from_db = WorkerRegistry()
        from_db.set_store(fresh_store)
        from_db.load_from_db()  # pure DB read — no seed, no hardcode fallback
        assert _shape(from_db) == _shape(build_seed_registry())
        assert len(from_db.list_all()) == 34

    def test_owner_role_and_risk_preserved(self, fresh_store):
        live = WorkerRegistry()
        seed_and_load_registry(fresh_store, live)
        # Spot-check governance-driving fields survive the round-trip verbatim.
        einvoice = live.lookup("api_einvoice_resubmit")
        assert einvoice is not None
        assert einvoice.owner_role == "finance.tax_lead"
        assert einvoice.risk_level == "risky_action"
        gov = live.lookup("governance_finance_v1")
        assert gov.owner_role == "platform.admin"
        assert gov.risk_level == "sensitive"

    def test_human_approver_override_preserved(self, fresh_store):
        """The finance human_approver (skill_type=approval, 'Người duyệt') must win
        over the bootstrap human_approver — same as the legacy boot order."""
        live = WorkerRegistry()
        seed_and_load_registry(fresh_store, live)
        ha = live.lookup("human_approver")
        assert ha is not None
        # AgentKind removed (task #29): the human-approval gate now carries the
        # 'approval' skill_type (derived from its approve.tax_resubmit capability).
        assert ha.skill_type == "approval"
        assert ha.display_name == "Người duyệt"
        assert [c.name for c in ha.capabilities] == ["approve.tax_resubmit"]


# ── Fallback: DB error / empty → hardcode, never empty ───────────────────────

class TestFallback:
    def test_db_error_falls_back_to_hardcode(self):
        class _BadStore:
            def set_store(self, *a):  # registry.set_store target
                pass

            def _conn(self):
                raise RuntimeError("db down")

        live = WorkerRegistry()
        seed_and_load_registry(_BadStore(), live)
        assert len(live.list_all()) == 34  # never empty
        assert _shape(live) == _shape(build_seed_registry())

    def test_register_all_rosters_count(self):
        reg = WorkerRegistry()
        n = register_all_rosters(reg)
        assert n == 34

    def test_load_from_db_is_a_mirror_drops_ghosts(self, fresh_store):
        """load_from_db rebuilds the live set from the DB: a worker removed from
        the DB must NOT linger in memory (SoT = DB), and a transient read error
        must NOT blow away an already-populated registry."""
        seed_workers_to_db(fresh_store)
        reg = WorkerRegistry()
        reg.set_store(fresh_store)
        reg.load_from_db()
        assert reg.lookup("api_einvoice_resubmit") is not None
        # Delete one worker from the DB, then reload — it must disappear in memory.
        with fresh_store._conn() as c:
            fresh_store._exec(
                c, "DELETE FROM worker_capabilities WHERE worker_id=?",
                ("api_einvoice_resubmit",))
            fresh_store._exec(
                c, "DELETE FROM workers WHERE worker_id=?", ("api_einvoice_resubmit",))
        reg.load_from_db()
        assert reg.lookup("api_einvoice_resubmit") is None
        assert len(reg.list_all()) == 33
        # A read error must leave the (now 33-worker) registry intact, not empty.
        class _BoomStore:
            def _conn(self):
                raise RuntimeError("transient read error")
        reg.set_store(_BoomStore())
        with pytest.raises(RuntimeError):
            reg.load_from_db()
        assert len(reg.list_all()) == 33  # unchanged — not wiped


# ── Admin roster API ─────────────────────────────────────────────────────────

@pytest.fixture
def client(_clean_test_workers):
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"

# Worker ids the CRUD tests create on the SHARED app store/singleton. Cleaned up
# before+after each test so the suite is order-independent and re-runnable
# against the persistent test sqlite file.
_TEST_WORKER_IDS = (
    "test_custom_worker", "bad_owner_worker", "banned_name_worker", "bad_kind_worker",
    "x_forbidden", "audited_worker", "upd_worker",
)


def _purge_test_workers() -> None:
    store = get_store()
    from services.runtime.workers.registry import worker_registry
    # PG-only harness: the per-test clone the app store is bound to is migrated but
    # carries NO worker seed (boot seeding ran against a different DB). The admin
    # list/duplicate/update tests need the canonical roster present (ai_mapping_worker,
    # human_approver, enterprise_orchestrator_default, …), so seed it idempotently
    # here. ON CONFLICT upserts → no duplicates, safe to run before every test.
    seed_workers_to_db(store)
    with store._conn() as c:
        for aid in _TEST_WORKER_IDS:
            store._exec(c, "DELETE FROM worker_capabilities WHERE worker_id=?", (aid,))
            store._exec(c, "DELETE FROM workers WHERE worker_id=?", (aid,))
    # Refresh the live registry so it no longer holds the purged workers.
    worker_registry.set_store(store)
    worker_registry.load_from_db()


@pytest.fixture
def _clean_test_workers():
    """Admin-API tests only (requested by ``client``): they write on the SHARED app store,
    which the per-test flip clone rebinds. The ``fresh_store`` (``pg_store``) tests above
    skip that rebind, so purging through ``get_store()`` there touched whatever app store
    the xdist worker last held — on the EKS Job a dropped flip clone
    (``database "agentos_flip_…" does not exist`` at setup); they never needed it."""
    _purge_test_workers()
    yield
    _purge_test_workers()


def _audit(event_type: str) -> list[dict]:
    return [e for e in get_store().list_audit(page_size=200)[0]
            if e.get("event_type") == event_type]


class TestAdminList:
    def test_list_returns_db_roster(self, client):
        resp = client.get("/admin/workers", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        body = resp.json()
        ids = {a["worker_id"] for a in body["workers"]}
        # The boot seed populated the shared store with the full roster.
        assert {"ai_mapping_worker", "human_approver",
                "enterprise_orchestrator_default"} <= ids
        assert body["count"] == len(body["workers"])

    def test_list_requires_admin(self, client):
        assert client.get("/admin/workers", headers=_hdr(_NON_ADMIN)).status_code == 403

    def test_list_requires_auth(self, client):
        assert client.get("/admin/workers").status_code in (401, 403)


class TestAdminCreate:
    def test_create_201_and_registry_live(self, client):
        from services.runtime.workers.registry import worker_registry
        resp = client.post("/admin/workers", json={
            "worker_id": "test_custom_worker",
            "display_name": "An Custom",
            "skill_type": "transform",
            "capabilities": ["custom.cap"],
            "owner_role": "finance.tax_lead",
            "risk_level": "normal",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 201, resp.text
        assert resp.json()["worker_id"] == "test_custom_worker"
        # Write-through refreshed the live registry.
        assert worker_registry.lookup("test_custom_worker") is not None

    def test_create_invalid_owner_role_422(self, client):
        resp = client.post("/admin/workers", json={
            "worker_id": "bad_owner_worker",
            "display_name": "An Owner",
            "skill_type": "transform",
            "owner_role": "not.a.real.role",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 422
        assert resp.json()["detail"]["error"] == "INVALID_OWNER_ROLE"

    def test_create_banned_name_422(self, client):
        # "An Bao" is in BANNED_DISPLAY_NAMES.
        resp = client.post("/admin/workers", json={
            "worker_id": "banned_name_worker",
            "display_name": "An Bao",
            "skill_type": "transform",
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 422
        assert resp.json()["detail"]["error"] == "INVALID_DISPLAY_NAME"

    def test_create_invalid_kind_422(self, client):
        # The request field is now ``skill_type`` (AgentKind removed); an
        # unrecognised skill_type is rejected. The error CODE is still INVALID_KIND
        # (services/api/routes_workers_admin.py:_validate_skill_type keeps that code).
        resp = client.post("/admin/workers", json={
            "worker_id": "bad_kind_worker",
            "display_name": "An Kind",
            "skill_type": "not_a_kind",
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 422
        assert resp.json()["detail"]["error"] == "INVALID_KIND"

    def test_create_duplicate_409(self, client):
        resp = client.post("/admin/workers", json={
            "worker_id": "ai_mapping_worker",  # already seeded
            "display_name": "An Dup",
            "skill_type": "narrative",
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 409

    def test_create_requires_admin_403(self, client):
        resp = client.post("/admin/workers", json={
            "worker_id": "x_forbidden",
            "display_name": "An Forbid",
            "skill_type": "transform",
        }, headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403

    def test_create_emits_audit(self, client):
        client.post("/admin/workers", json={
            "worker_id": "audited_worker",
            "display_name": "An Audit",
            "skill_type": "transform",
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        events = _audit("admin.worker.created")
        assert any(e["payload"].get("worker_id") == "audited_worker" for e in events)
        assert all(e["actor"] == _ADMIN for e in events
                   if e["payload"].get("worker_id") == "audited_worker")


class TestAdminUpdate:
    def test_update_200_and_persisted(self, client):
        client.post("/admin/workers", json={
            "worker_id": "upd_worker",
            "display_name": "An Upd",
            "skill_type": "transform",
            "owner_role": "finance.tax_lead",
            "risk_level": "normal",
        }, headers=_hdr(_ADMIN))
        resp = client.put("/admin/workers/upd_worker", json={
            "risk_level": "sensitive",
            "capabilities": ["new.cap.one", "new.cap.two"],
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["risk_level"] == "sensitive"
        assert set(body["capabilities"]) == {"new.cap.one", "new.cap.two"}

    def test_update_invalid_owner_role_422(self, client):
        resp = client.put("/admin/workers/ai_mapping_worker", json={
            "owner_role": "ghost.role",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 422

    def test_update_missing_404(self, client):
        resp = client.put("/admin/workers/does_not_exist", json={
            "risk_level": "normal"}, headers=_hdr(_ADMIN))
        assert resp.status_code == 404

    def test_update_requires_admin_403(self, client):
        resp = client.put("/admin/workers/ai_mapping_worker", json={
            "risk_level": "normal"}, headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403

    def test_update_emits_audit(self, client):
        client.put("/admin/workers/ai_mapping_worker", json={"version": "1.0.1"},
                   headers=_hdr(_ADMIN))
        events = _audit("admin.worker.updated")
        assert any(e["payload"].get("worker_id") == "ai_mapping_worker" for e in events)
