"""Agent/capability SoT — seed-then-load + admin roster tests.

config-sot-migration P2 / bug B2: Postgres is now the runtime source of truth
for the agent roster. The hardcoded persona rosters are only the SEED SOURCE +
fail-safe fallback. These tests assert:

  * seed populates the agents AND capabilities tables (catalog no longer empty);
  * seed is idempotent (running twice does not duplicate);
  * load_from_db reproduces EXACTLY the same registry as the pure-hardcode path
    (behaviour parity — ids, archetype, owner_role, risk_level, capabilities);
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
from services.runtime.agents.registry import AgentRegistry
from services.runtime.agents.agent_seed import (
    build_seed_registry,
    register_all_rosters,
    seed_agents_to_db,
    seed_and_load_registry,
)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _shape(registry: AgentRegistry) -> dict:
    """Canonical comparable shape of a registry: the governance-relevant fields."""
    out: dict[str, tuple] = {}
    for spec in registry.list_all():
        out[spec.agent_id] = (
            # AgentKind was removed (task #29): the persona's governance archetype
            # (a plain string, no longer an enum) replaces the old ``kind.value``.
            spec.archetype,
            spec.owner_role,
            spec.risk_level,
            tuple(sorted(c.name for c in spec.capabilities)),
        )
    return out


@pytest.fixture
def fresh_store(pg_store):
    """A fresh isolated real ``PgStore`` with EMPTY agent tables (PG-only harness).

    SQLite was removed, so a per-test ``Store(tmp_path)`` now RAISES. ``pg_store``
    is a real Postgres DB cloned from the migrated template — which seeds a
    ``__governance__`` sentinel agent (+ its capabilities) via the phase4c
    migration. Clear the three agent tables (links → agents → capabilities, FK
    order) so the seed-count assertions below see EXACTLY the hardcoded roster
    (33 agents / 31 capabilities / 33 links), not roster + the sentinel.
    """
    with pg_store._conn() as c:
        pg_store._exec(c, "DELETE FROM agent_capabilities")
        pg_store._exec(c, "DELETE FROM agents")
        pg_store._exec(c, "DELETE FROM capabilities")
    return pg_store


# ── Seed populates agents + capabilities ─────────────────────────────────────

class TestSeed:
    def test_seed_populates_agents_and_capabilities(self, fresh_store):
        count = seed_agents_to_db(fresh_store)
        # 7 bootstrap + 14 finance + 4 enterprise/bank (deduped) + 3 pure-LLM (W4)
        # + 2 price-intel (W5: An Dò Giá / An So Giá) + 4 marketing (W6: An Biên Tập /
        # An Lịch Nội Dung / An Đăng Bài / An Đo Tương Tác).
        assert count == 33
        with fresh_store._conn() as c:
            n_agents = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM agents")[0])["n"]
            n_caps = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM capabilities")[0])["n"]
            n_links = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM agent_capabilities")[0])["n"]
        assert n_agents == 33
        assert n_caps > 0  # B2: capabilities catalog must NOT be empty
        assert n_links == 33

    def test_seed_is_idempotent(self, fresh_store):
        seed_agents_to_db(fresh_store)
        seed_agents_to_db(fresh_store)  # twice — must not duplicate
        with fresh_store._conn() as c:
            n_agents = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM agents")[0])["n"]
            n_links = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM agent_capabilities")[0])["n"]
        assert n_agents == 33
        assert n_links == 33

    def test_capability_catalog_covers_finance_caps(self, fresh_store):
        seed_agents_to_db(fresh_store)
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
        live = AgentRegistry()
        seed_and_load_registry(fresh_store, live)
        assert _shape(live) == _shape(hardcode)

    def test_parity_is_through_the_db_not_fallback(self, fresh_store):
        """Prove parity goes THROUGH the DB (not the in-memory fallback): seed,
        then load into a fresh registry with ONLY load_from_db (no seed, no
        fallback). If the DB round-trip dropped/mutated any agent this fails —
        making the parity assertion non-tautological."""
        seed_agents_to_db(fresh_store)
        # Sanity: the DB really holds the full roster (else "load" reads nothing).
        with fresh_store._conn() as c:
            n = dict(fresh_store._fetchall(
                c, "SELECT COUNT(*) AS n FROM agents")[0])["n"]
        assert n == 33
        from_db = AgentRegistry()
        from_db.set_store(fresh_store)
        from_db.load_from_db()  # pure DB read — no seed, no hardcode fallback
        assert _shape(from_db) == _shape(build_seed_registry())
        assert len(from_db.list_all()) == 33

    def test_owner_role_and_risk_preserved(self, fresh_store):
        live = AgentRegistry()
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
        """The finance human_approver (archetype=approval, 'Người duyệt') must win
        over the bootstrap human_approver — same as the legacy boot order."""
        live = AgentRegistry()
        seed_and_load_registry(fresh_store, live)
        ha = live.lookup("human_approver")
        assert ha is not None
        # AgentKind removed (task #29): the human-approval gate now carries the
        # 'approval' archetype (derived from its approve.tax_resubmit capability).
        assert ha.archetype == "approval"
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

        live = AgentRegistry()
        seed_and_load_registry(_BadStore(), live)
        assert len(live.list_all()) == 33  # never empty
        assert _shape(live) == _shape(build_seed_registry())

    def test_register_all_rosters_count(self):
        reg = AgentRegistry()
        n = register_all_rosters(reg)
        assert n == 33

    def test_load_from_db_is_a_mirror_drops_ghosts(self, fresh_store):
        """load_from_db rebuilds the live set from the DB: an agent removed from
        the DB must NOT linger in memory (SoT = DB), and a transient read error
        must NOT blow away an already-populated registry."""
        seed_agents_to_db(fresh_store)
        reg = AgentRegistry()
        reg.set_store(fresh_store)
        reg.load_from_db()
        assert reg.lookup("api_einvoice_resubmit") is not None
        # Delete one agent from the DB, then reload — it must disappear in memory.
        with fresh_store._conn() as c:
            fresh_store._exec(
                c, "DELETE FROM agent_capabilities WHERE agent_id=?",
                ("api_einvoice_resubmit",))
            fresh_store._exec(
                c, "DELETE FROM agents WHERE agent_id=?", ("api_einvoice_resubmit",))
        reg.load_from_db()
        assert reg.lookup("api_einvoice_resubmit") is None
        assert len(reg.list_all()) == 32
        # A read error must leave the (now 32-agent) registry intact, not empty.
        class _BoomStore:
            def _conn(self):
                raise RuntimeError("transient read error")
        reg.set_store(_BoomStore())
        with pytest.raises(RuntimeError):
            reg.load_from_db()
        assert len(reg.list_all()) == 32  # unchanged — not wiped


# ── Admin roster API ─────────────────────────────────────────────────────────

@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"

# Agent ids the CRUD tests create on the SHARED app store/singleton. Cleaned up
# before+after each test so the suite is order-independent and re-runnable
# against the persistent test sqlite file.
_TEST_AGENT_IDS = (
    "test_custom_agent", "bad_owner_agent", "banned_name_agent", "bad_kind_agent",
    "x_forbidden", "audited_agent", "upd_agent",
)


def _purge_test_agents() -> None:
    store = get_store()
    from services.runtime.agents.registry import agent_registry
    # PG-only harness: the per-test clone the app store is bound to is migrated but
    # carries NO agent seed (boot seeding ran against a different DB). The admin
    # list/duplicate/update tests need the canonical roster present (ai_mapping_agent,
    # human_approver, enterprise_orchestrator_default, …), so seed it idempotently
    # here. ON CONFLICT upserts → no duplicates, safe to run before every test.
    seed_agents_to_db(store)
    with store._conn() as c:
        for aid in _TEST_AGENT_IDS:
            store._exec(c, "DELETE FROM agent_capabilities WHERE agent_id=?", (aid,))
            store._exec(c, "DELETE FROM agents WHERE agent_id=?", (aid,))
    # Refresh the live registry so it no longer holds the purged agents.
    agent_registry.set_store(store)
    agent_registry.load_from_db()


@pytest.fixture(autouse=True)
def _clean_test_agents():
    _purge_test_agents()
    yield
    _purge_test_agents()


def _audit(event_type: str) -> list[dict]:
    return [e for e in get_store().list_audit(page_size=200)[0]
            if e.get("event_type") == event_type]


class TestAdminList:
    def test_list_returns_db_roster(self, client):
        resp = client.get("/admin/agents", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        body = resp.json()
        ids = {a["agent_id"] for a in body["agents"]}
        # The boot seed populated the shared store with the full roster.
        assert {"ai_mapping_agent", "human_approver",
                "enterprise_orchestrator_default"} <= ids
        assert body["count"] == len(body["agents"])

    def test_list_requires_admin(self, client):
        assert client.get("/admin/agents", headers=_hdr(_NON_ADMIN)).status_code == 403

    def test_list_requires_auth(self, client):
        assert client.get("/admin/agents").status_code in (401, 403)


class TestAdminCreate:
    def test_create_201_and_registry_live(self, client):
        from services.runtime.agents.registry import agent_registry
        resp = client.post("/admin/agents", json={
            "agent_id": "test_custom_agent",
            "display_name": "An Custom",
            "archetype": "transform",
            "capabilities": ["custom.cap"],
            "owner_role": "finance.tax_lead",
            "risk_level": "normal",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 201, resp.text
        assert resp.json()["agent_id"] == "test_custom_agent"
        # Write-through refreshed the live registry.
        assert agent_registry.lookup("test_custom_agent") is not None

    def test_create_invalid_owner_role_422(self, client):
        resp = client.post("/admin/agents", json={
            "agent_id": "bad_owner_agent",
            "display_name": "An Owner",
            "archetype": "transform",
            "owner_role": "not.a.real.role",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 422
        assert resp.json()["detail"]["error"] == "INVALID_OWNER_ROLE"

    def test_create_banned_name_422(self, client):
        # "An Bao" is in BANNED_DISPLAY_NAMES.
        resp = client.post("/admin/agents", json={
            "agent_id": "banned_name_agent",
            "display_name": "An Bao",
            "archetype": "transform",
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 422
        assert resp.json()["detail"]["error"] == "INVALID_DISPLAY_NAME"

    def test_create_invalid_kind_422(self, client):
        # The request field is now ``archetype`` (AgentKind removed); an
        # unrecognised archetype is rejected. The error CODE is still INVALID_KIND
        # (services/api/routes_agents_admin.py:_validate_archetype keeps that code).
        resp = client.post("/admin/agents", json={
            "agent_id": "bad_kind_agent",
            "display_name": "An Kind",
            "archetype": "not_a_kind",
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 422
        assert resp.json()["detail"]["error"] == "INVALID_KIND"

    def test_create_duplicate_409(self, client):
        resp = client.post("/admin/agents", json={
            "agent_id": "ai_mapping_agent",  # already seeded
            "display_name": "An Dup",
            "archetype": "narrative",
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 409

    def test_create_requires_admin_403(self, client):
        resp = client.post("/admin/agents", json={
            "agent_id": "x_forbidden",
            "display_name": "An Forbid",
            "archetype": "transform",
        }, headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403

    def test_create_emits_audit(self, client):
        client.post("/admin/agents", json={
            "agent_id": "audited_agent",
            "display_name": "An Audit",
            "archetype": "transform",
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        events = _audit("admin.agent.created")
        assert any(e["payload"].get("agent_id") == "audited_agent" for e in events)
        assert all(e["actor"] == _ADMIN for e in events
                   if e["payload"].get("agent_id") == "audited_agent")


class TestAdminUpdate:
    def test_update_200_and_persisted(self, client):
        client.post("/admin/agents", json={
            "agent_id": "upd_agent",
            "display_name": "An Upd",
            "archetype": "transform",
            "owner_role": "finance.tax_lead",
            "risk_level": "normal",
        }, headers=_hdr(_ADMIN))
        resp = client.put("/admin/agents/upd_agent", json={
            "risk_level": "sensitive",
            "capabilities": ["new.cap.one", "new.cap.two"],
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["risk_level"] == "sensitive"
        assert set(body["capabilities"]) == {"new.cap.one", "new.cap.two"}

    def test_update_invalid_owner_role_422(self, client):
        resp = client.put("/admin/agents/ai_mapping_agent", json={
            "owner_role": "ghost.role",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 422

    def test_update_missing_404(self, client):
        resp = client.put("/admin/agents/does_not_exist", json={
            "risk_level": "normal"}, headers=_hdr(_ADMIN))
        assert resp.status_code == 404

    def test_update_requires_admin_403(self, client):
        resp = client.put("/admin/agents/ai_mapping_agent", json={
            "risk_level": "normal"}, headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403

    def test_update_emits_audit(self, client):
        client.put("/admin/agents/ai_mapping_agent", json={"version": "1.0.1"},
                   headers=_hdr(_ADMIN))
        events = _audit("admin.agent.updated")
        assert any(e["payload"].get("agent_id") == "ai_mapping_agent" for e in events)
