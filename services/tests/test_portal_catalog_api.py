"""Tests for the portal catalog API (R-04, Stage 2).

Decision: anyone authenticated may add/update a portal (post-hoc audit);
deleting is destructive and restricted to platform.admin.
"""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest


@pytest.fixture
def clients(pg_store):
    """Two test clients: user A (finance.lead) and user B (platform.admin).

    PG fidelity lane: the API app singleton is rebound to ``pg_store`` (a real
    PgStore on an isolated cloned cluster-PG DB). The portal catalog itself is
    served by the in-memory ``TestSessionVault`` (conftest monkeypatch), so the
    DB here backs app boot + audit only."""
    env = {
        "AGENTOPS_DB_URL": pg_store.dsn,
        "AGENTOPS_DEV_AUTH": "1",
        "AGENTOPS_VAULT_KEY": "",
        "LLM_MOCK": "1",
    }
    with patch.dict(os.environ, env, clear=False):
        import importlib
        import services.runtime.session_vault as vault_mod
        from services.tests.conftest import TestSessionVault
        vault_mod.SessionVault = TestSessionVault
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        from fastapi.testclient import TestClient
        client = TestClient(app_mod.app)

        token_a = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"}).json().get("access_token", "")
        token_b = client.post("/auth/login", json={"username": "admin.platform", "password": "demo"}).json().get("access_token", "")
        yield {"client": client, "token_a": token_a, "token_b": token_b}


class TestPortalCatalog:
    def test_list_returns_seeded_portals(self, clients):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        resp = c.get("/portal-catalog", headers=ha)
        assert resp.status_code == 200
        keys = {p["source_system"] for p in resp.json()}
        assert {"alepay", "report_frt"}.issubset(keys)

    def test_admin_can_upsert_by_slug(self, clients):
        """Edit-by-slug still works — for an admin. (Was ``test_any_user_can_upsert``:
        the endpoint used to accept this from ANY authenticated user, which let one
        overwrite a seeded portal's login_url + success_pattern. See
        ``test_normal_user_cannot_overwrite_a_seeded_portal``.)"""
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_b']}"}
        resp = c.post("/portal-catalog", json={
            "source_system": "  NewPortal  ",  # normalized → trimmed + lowercased
            "display_name": "New Portal",
            "login_url": "https://new.example.com/login",
            "success_pattern": "home",
        }, headers=ha)
        assert resp.status_code == 200
        assert resp.json()["source_system"] == "newportal"
        # Visible in the list afterwards
        listed = {p["source_system"]: p for p in c.get("/portal-catalog", headers=ha).json()}
        assert "newportal" in listed
        assert listed["newportal"]["login_url"] == "https://new.example.com/login"

    def test_upsert_requires_url(self, clients):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        # Empty login_url → 422
        resp = c.post("/portal-catalog", json={
            "source_system": "foo", "display_name": "x", "login_url": "  ",
        }, headers=ha)
        assert resp.status_code == 422
        # add-new (no source_system) but missing display_name → 422
        resp2 = c.post("/portal-catalog", json={
            "login_url": "https://only-url.example.com",
        }, headers=ha)
        assert resp2.status_code == 422

    # ── spec portal-catalog-self-service ─────────────────────────────────────
    def test_add_new_derives_slug_from_host(self, clients):
        """R-8: omit source_system → BE derives a slug from the canonical host."""
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        resp = c.post("/portal-catalog", json={
            "display_name": "ACME Portal",
            "login_url": "https://portal.acme.vn/login",
        }, headers=ha)
        assert resp.status_code == 200
        assert resp.json()["source_system"] == "portal_acme_vn"
        listed = {p["source_system"]: p for p in c.get("/portal-catalog", headers=ha).json()}
        assert listed["portal_acme_vn"]["entities"] == []  # R-5: empty → []

    def test_add_new_rejects_non_https(self, clients):
        """R-6: login_url must be https."""
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        resp = c.post("/portal-catalog", json={
            "display_name": "Insecure", "login_url": "http://plain.example.com",
        }, headers=ha)
        assert resp.status_code == 422

    def test_add_new_rejects_bad_regex(self, clients):
        """R-6: a non-empty but uncompilable success_pattern → 422; empty stays legal."""
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        bad = c.post("/portal-catalog", json={
            "display_name": "Bad", "login_url": "https://badre.example.com",
            "success_pattern": "(",
        }, headers=ha)
        assert bad.status_code == 422
        ok = c.post("/portal-catalog", json={
            "display_name": "NoMarker", "login_url": "https://nomarker.example.com",
            "success_pattern": None,
        }, headers=ha)
        assert ok.status_code == 200

    def test_add_new_dup_host_conflicts_without_overwrite(self, clients):
        """R-4/R-10: a host already owned by another portal → 409 PORTAL_HOST_CONFLICT,
        carrying the existing display_name, and the original row is NOT overwritten."""
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        first = c.post("/portal-catalog", json={
            "display_name": "First Owner", "login_url": "https://dup.example.com/login",
        }, headers=ha)
        assert first.status_code == 200
        slug = first.json()["source_system"]
        # www. prefix is canonicalized away → same host → conflict.
        dup = c.post("/portal-catalog", json={
            "display_name": "Second Owner", "login_url": "https://www.dup.example.com/",
        }, headers=ha)
        assert dup.status_code == 409
        body = dup.json()
        assert body["code"] == "PORTAL_HOST_CONFLICT"
        assert "First Owner" in body["detail"]
        assert body.get("conflict_display_name") == "First Owner"
        # Original untouched.
        listed = {p["source_system"]: p for p in c.get("/portal-catalog", headers=ha).json()}
        assert listed[slug]["display_name"] == "First Owner"

    def test_add_new_lossy_slug_collision_disambiguates(self, clients):
        """R-8 Cách A: two DIFFERENT hosts that derive the same base slug
        (``a.b.vn`` vs ``a-b.vn`` → ``a_b_vn``) both persist with distinct slugs
        (a deterministic host-hash suffix) — neither row is lost."""
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        r1 = c.post("/portal-catalog", json={
            "display_name": "Dotted", "login_url": "https://a.b.vn/login",
        }, headers=ha)
        r2 = c.post("/portal-catalog", json={
            "display_name": "Hyphen", "login_url": "https://a-b.vn/login",
        }, headers=ha)
        assert r1.status_code == 200 and r2.status_code == 200
        s1, s2 = r1.json()["source_system"], r2.json()["source_system"]
        assert s1 != s2  # disambiguated, no PK collision / overwrite
        listed = {p["source_system"] for p in c.get("/portal-catalog", headers=ha).json()}
        assert s1 in listed and s2 in listed

    def test_add_new_pk_race_backstop_conflicts(self, clients):
        """R-4 race backstop: if a concurrent writer inserts the same slug/host BETWEEN
        the route's host pre-check and the INSERT, the DB PK raises PortalConflict — the
        route MUST translate that into 409 PORTAL_HOST_CONFLICT (never a 500, never a
        silent overwrite). Simulated by forcing insert_portal to raise, since the derive
        step makes a natural collision impossible (distinct hosts get a hash suffix)."""
        from services.runtime.session_vault_catalog import PortalConflict
        from services.tests.conftest import TestSessionVault

        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        # Fresh host → passes the by_host pre-check, so the route reaches the INSERT.
        with patch.object(TestSessionVault, "insert_portal",
                          side_effect=PortalConflict("raced_slug")):
            resp = c.post("/portal-catalog", json={
                "display_name": "Raced", "login_url": "https://raced.example.com/login",
            }, headers=ha)
        assert resp.status_code == 409
        body = resp.json()
        assert body["code"] == "PORTAL_HOST_CONFLICT"
        assert body.get("conflict_source_system") == "raced_slug"
        # The raced host must NOT have been persisted (fail-loud, no overwrite/insert).
        listed = {p["source_system"] for p in c.get("/portal-catalog", headers=ha).json()}
        assert "raced_slug" not in listed

    def test_add_gated_by_configured_role(self, clients, monkeypatch):
        """R-9: when AGENTOPS_PORTAL_ADD_ROLE is set, a user lacking that role is denied
        (403 PERMISSION_DENIED) and a user holding it succeeds — proving the ENV-driven
        gate is enforced at request time (default empty = any auth, covered elsewhere)."""
        import services.api.routes_portal_catalog as rpc

        # finance.lead (token_a) has roles [finance.tax_lead, finance.operator] — NOT
        # platform.admin; admin.platform (token_b) has platform.admin.
        monkeypatch.setattr(rpc.settings, "portal_add_role", "platform.admin")
        c = clients["client"]
        body = {"display_name": "Gated", "login_url": "https://gated.example.com/login"}

        denied = c.post("/portal-catalog", json=body,
                        headers={"Authorization": f"Bearer {clients['token_a']}"})
        assert denied.status_code == 403
        assert denied.json()["code"] == "PERMISSION_DENIED"
        # The denied add must not have persisted anything.
        urls = {p["login_url"] for p in c.get(
            "/portal-catalog", headers={"Authorization": f"Bearer {clients['token_a']}"}).json()}
        assert "https://gated.example.com/login" not in urls

        allowed = c.post("/portal-catalog", json=body,
                         headers={"Authorization": f"Bearer {clients['token_b']}"})
        assert allowed.status_code == 200

    def test_delete_is_admin_only(self, clients):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}   # finance.lead
        hb = {"Authorization": f"Bearer {clients['token_b']}"}   # platform.admin

        # Non-admin delete → 403
        resp = c.delete("/portal-catalog/alepay", headers=ha)
        assert resp.status_code == 403

        # Admin delete → 200, and it's gone
        resp2 = c.delete("/portal-catalog/alepay", headers=hb)
        assert resp2.status_code == 200
        keys = {p["source_system"] for p in c.get("/portal-catalog", headers=hb).json()}
        assert "alepay" not in keys

    def test_seeded_cqt_portal_carries_entities(self, clients):
        """hardcode-cleanup #2: the catalog is the SoT for the per-portal entity
        set — the CQT tax portal exposes HNI/HCM/DAG, plain portals expose []."""
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        listed = {p["source_system"]: p for p in c.get("/portal-catalog", headers=ha).json()}
        assert listed["cqt_portal"]["entities"] == ["HNI", "HCM", "DAG"]
        # A non-multi-entity portal carries an empty set (no entity gate).
        assert listed["report_frt"]["entities"] == []

    def test_upsert_roundtrips_entities_and_omit_preserves(self, clients):
        """Upserting with an explicit ``entities`` list round-trips it; a later
        upsert that OMITS ``entities`` must PRESERVE the existing set (mirrors the
        production ``COALESCE(%s::jsonb, existing)`` — None = don't change).

        Uses the ADMIN token: supplying ``source_system`` takes the edit-by-slug path,
        which is gated on ``portal_catalog.admin`` (see
        ``test_normal_user_cannot_overwrite_a_seeded_portal``)."""
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_b']}"}
        # Create with an explicit entity set.
        c.post("/portal-catalog", json={
            "source_system": "regional_portal",
            "display_name": "Regional",
            "login_url": "https://regional.example.com",
            "entities": ["ZONE_A", "ZONE_B"],
        }, headers=ha)
        listed = {p["source_system"]: p for p in c.get("/portal-catalog", headers=ha).json()}
        assert listed["regional_portal"]["entities"] == ["ZONE_A", "ZONE_B"]
        # Re-upsert WITHOUT entities (only changing the display_name) → entity set preserved.
        c.post("/portal-catalog", json={
            "source_system": "regional_portal",
            "display_name": "Regional (renamed)",
            "login_url": "https://regional.example.com",
        }, headers=ha)
        listed2 = {p["source_system"]: p for p in c.get("/portal-catalog", headers=ha).json()}
        assert listed2["regional_portal"]["display_name"] == "Regional (renamed)"
        assert listed2["regional_portal"]["entities"] == ["ZONE_A", "ZONE_B"]
        # A brand-new portal with no entities → empty set (no gate).
        c.post("/portal-catalog", json={
            "source_system": "plain_portal",
            "display_name": "Plain",
            "login_url": "https://plain.example.com",
        }, headers=ha)
        listed3 = {p["source_system"]: p for p in c.get("/portal-catalog", headers=ha).json()}
        assert listed3["plain_portal"]["entities"] == []

    def test_unauthenticated_rejected(self, clients):
        c = clients["client"]
        assert c.get("/portal-catalog").status_code == 401
        assert c.post("/portal-catalog", json={
            "source_system": "x", "display_name": "x", "login_url": "https://x.com",
        }).status_code == 401

    # ── review follow-ups: the two holes self-service would otherwise open ────

    def test_normal_user_cannot_overwrite_a_seeded_portal(self, clients):
        """The P1 this gate exists for.

        ``upsert_portal`` runs ON CONFLICT DO UPDATE over ``login_url`` and
        ``success_pattern`` — the probe TARGET and the ALIVE oracle. Since
        ``validate_success_pattern`` only checks that the regex compiles, ``"."`` is a
        legal value that matches every URL: one unprivileged POST would make every
        session on that portal read alive regardless of its real state, turning the
        fail-closed run gate fail-OPEN. Add-new stays open; overwriting does not.
        """
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}   # finance.lead, not admin
        resp = c.post("/portal-catalog", json={
            "source_system": "report_frt",                        # an EXISTING seeded row
            "display_name": "hijacked",
            "login_url": "https://attacker.example/",
            "success_pattern": ".",                               # matches every URL
        }, headers=ha)
        assert resp.status_code == 403
        # And the seeded row is untouched — the refusal is not merely cosmetic.
        listed = {p["source_system"]: p for p in c.get("/portal-catalog", headers=ha).json()}
        assert listed["report_frt"]["login_url"] == "https://report.frt.vn"
        assert listed["report_frt"]["success_pattern"] == "signin-oidc|/home|dashboard"

    def test_add_new_is_still_open_to_a_normal_user(self, clients):
        """The gate above must not cost the feature: registering a NEW portal (no
        ``source_system``) is insert-only and stays available to any authenticated user."""
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        resp = c.post("/portal-catalog", json={
            "display_name": "Self Service Portal",
            "login_url": "https://selfservice.example.com/login",
        }, headers=ha)
        assert resp.status_code == 200
        listed = {p["source_system"] for p in c.get("/portal-catalog", headers=ha).json()}
        assert resp.json()["source_system"] in listed

    def test_catalog_is_scoped_to_the_callers_tenant(self, clients):
        """TD-0140: a portal registered by one tenant is invisible to another, and the
        host de-duplication does not reach across tenants either — before this, one
        tenant claiming a host could REFUSE another tenant's registration of it."""
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}       # chain: fptshop
        # token_b is admin.platform, whose dev chain is long_chau — a genuinely
        # different tenant, and the catalog read is tenant-scoped for admins too.
        hb = {"Authorization": f"Bearer {clients['token_b']}"}       # chain: long_chau
        created = c.post("/portal-catalog", json={
            "display_name": "Tenant A Portal",
            "login_url": "https://tenant-a-only.example.com/login",
        }, headers=ha)
        assert created.status_code == 200
        slug = created.json()["source_system"]

        assert slug in {p["source_system"] for p in c.get("/portal-catalog", headers=ha).json()}
        assert slug not in {p["source_system"] for p in c.get("/portal-catalog", headers=hb).json()}

        # The SAME host is registrable by the other tenant — no cross-tenant 409.
        again = c.post("/portal-catalog", json={
            "display_name": "Tenant B Portal",
            "login_url": "https://tenant-a-only.example.com/login",
        }, headers=hb)
        assert again.status_code == 200


class TestSourceSystemNormalization:
    """TD-0078: ``source_system`` is canonicalized (strip + lowercase) at the ONE shared
    helper, applied at every catalog write + lookup so a mixed-case slug can never miss."""

    def test_normalize_source_system_helper(self):
        from services.runtime.session_vault_catalog import normalize_source_system

        assert normalize_source_system("  CQT_Portal  ") == "cqt_portal"
        assert normalize_source_system("cqt_portal") == "cqt_portal"
        assert normalize_source_system("") == ""
        assert normalize_source_system("   ") == ""
        assert normalize_source_system(None) == ""   # non-str → "" (caller rejects empty)
        assert normalize_source_system(123) == ""

    def test_get_portal_is_case_insensitive(self, clients):
        """A mixed-case lookup resolves the lowercased seeded row (the exact miss TD-0078
        fixes — the SQL ``WHERE source_system=%s`` is case-sensitive)."""
        from services.api import routes_sessions

        vault = routes_sessions._get_vault()
        canonical = vault.get_portal("cqt_portal", tenant_id="fptshop")
        assert canonical is not None
        mixed = vault.get_portal("  CQT_Portal  ", tenant_id="fptshop")
        assert mixed is not None
        assert mixed["source_system"] == "cqt_portal"
        assert mixed["login_url"] == canonical["login_url"]

    def test_migration_lowercases_legacy_rows_idempotent_and_collision_safe(self, pg_store):
        """The data-fix migration converges legacy non-lowercase slugs, is idempotent, and
        never violates the (tenant_id, source_system) PK when a lowercase twin exists."""
        from services.runtime.migrations.portal_catalog_source_system_lowercase import (
            apply_postgres,
        )

        with pg_store._conn() as conn:
            with conn.cursor() as cur:
                # Seed a legacy MIXED-case row (bypassing the normalizing vault) + a
                # collision pair (both a mixed AND its lowercase twin for one tenant).
                cur.execute(
                    "INSERT INTO portal_catalog (source_system, tenant_id, display_name, "
                    "login_url, success_pattern, entities, updated_at) VALUES "
                    "('Legacy_Mixed','td0078','L','https://l.example.com',NULL,'[]'::jsonb,NOW()),"
                    "('Twin_Case','td0078b','T','https://t.example.com',NULL,'[]'::jsonb,NOW()),"
                    "('twin_case','td0078b','t','https://t2.example.com',NULL,'[]'::jsonb,NOW())"
                )
            conn.commit()

            changed = apply_postgres(conn)
            assert changed == 1  # only the non-colliding mixed row is lowercased

            with conn.cursor() as cur:
                cur.execute("SELECT source_system FROM portal_catalog WHERE tenant_id='td0078'")
                assert cur.fetchone()["source_system"] == "legacy_mixed"
                # Collision pair: the mixed twin is LEFT (no PK violation, no data loss).
                cur.execute("SELECT source_system FROM portal_catalog WHERE tenant_id='td0078b'")
                assert {r["source_system"] for r in cur.fetchall()} == {"Twin_Case", "twin_case"}

            # Idempotent: a second pass changes zero rows.
            assert apply_postgres(conn) == 0


class TestLoginUrlWriteValidation:
    """TD-0079: the WRITE path validates ``login_url`` (https URL with a host) so a bare
    slug is never stored — a stored bare slug would make the session UNPROBEABLE."""

    def test_valid_https_login_url_passes(self, clients):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        resp = c.post("/portal-catalog", json={
            "display_name": "Valid", "login_url": "https://valid-write.example.com/login",
        }, headers=ha)
        assert resp.status_code == 200

    @pytest.mark.parametrize("bad_url", ["cqt_portal", "just-a-slug", "ftp://x.example.com",
                                         "https://"])
    def test_non_http_or_bare_slug_login_url_is_422(self, clients, bad_url):
        c = clients["client"]
        ha = {"Authorization": f"Bearer {clients['token_a']}"}
        resp = c.post("/portal-catalog", json={
            "display_name": "Bad", "login_url": bad_url,
        }, headers=ha)
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "VALIDATION_ERROR"
        # Canonical problem carries the offending field so the FE can point at it.
        assert body["location"]["field"] == "login_url"
