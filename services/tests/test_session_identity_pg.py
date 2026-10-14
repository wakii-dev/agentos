"""Server-resolved session identity, persisted — REAL PostgreSQL (MR394 package 2B).

Proves operation 1 of package 2B end to end, against a migrated PostgreSQL clone and the
PRODUCTION ``SessionVault`` (no SQLite, no in-memory double, no mocked storage):

* **both creation lanes** persist the server-resolved source identity, probe target,
  VALIDATED non-empty success pattern and the target's provenance —
  ``POST /sessions/start`` (+ its capture completion) and the recording auto-capture;
* an **empty/invalid** client-supplied pattern is REJECTED (422) and leaves no session row
  behind;
* a **legacy row** with a navigable target but a missing/uncompilable pattern is NO LONGER
  typed ``INVALID_POLICY`` (D-1): a missing pattern is a fast-path absence, not a hard
  block, so ``policy_outcome`` returns ``None`` and the row flows on to the browser probe
  (the differential decides). Only a non-navigable target degrades to ``UNPROBEABLE``. A
  legacy ``NULL`` provenance still reads as the closed ``none`` sentinel;
* the additive ``sessions.target_source`` migration is present, nullable and idempotent.

The API cases boot the real FastAPI app against the real DB with the REAL vault bound, so
every assertion below is read back out of PostgreSQL with SQL.
"""
from __future__ import annotations

import importlib
import os
from unittest.mock import patch

import pytest

from services.runtime.session_identity import (
    InvalidSessionPolicy,
    SessionLane,
    persist_session_identity,
    resolve_inherited_identity,
    resolve_session_identity,
)
from services.runtime.session_outcome import metadata_outcome, policy_outcome
from services.runtime.session_probe_types import TargetSource
from services.tests._vault_real import load_real_vault_class, real_vault

try:
    from cryptography.fernet import Fernet
    _HAS_CRYPTO = True
except ImportError:  # pragma: no cover - crypto is a hard dep in this repo
    _HAS_CRYPTO = False

pytestmark = pytest.mark.skipif(not _HAS_CRYPTO, reason="cryptography (Fernet) not available")

_TENANT = "fptshop"
# admin.platform's dev chain. The catalog is per-tenant (TD-0140), so a row written
# through the admin identity lands in ITS tenant, not the fixture owner's.
_ADMIN_TENANT = "long_chau"
_OWNER = "finance.lead"
_BLOB = b'{"cookies": [{"name": "SSO", "value": "x"}]}'
# Seeded by the base migration; the SERVER must resolve both of these itself.
_PORTAL = "cqt_portal"
_PORTAL_LOGIN = "https://hoadondientu.gdt.gov.vn"
_PORTAL_PATTERN = "trang-chu|dashboard"


@pytest.fixture
def vault(pg_store, monkeypatch):
    return real_vault(
        dsn=pg_store.dsn, key=Fernet.generate_key().decode(), monkeypatch=monkeypatch
    )


@pytest.fixture
def api(pg_store):
    """The real API bound to the real PostgreSQL clone AND the real SessionVault, so a
    route call writes a real encrypted row (the conftest double is explicitly replaced)."""
    key = Fernet.generate_key().decode()
    env = {
        "AGENTOPS_DB_URL": pg_store.dsn,
        "AGENTOPS_DEV_AUTH": "1",
        "AGENTOPS_VAULT_KEY": key,
        "LLM_MOCK": "1",
    }
    with patch.dict(os.environ, env, clear=False):
        import services.runtime.session_vault as vault_mod
        from services.tests.conftest import TestSessionVault

        real_cls = load_real_vault_class()
        vault_mod.SessionVault = real_cls
        import services.api.app as app_mod
        import services.api.routes_sessions as rs

        importlib.reload(app_mod)
        app_mod._store = pg_store
        rs._vault_instance = None
        from fastapi.testclient import TestClient

        client = TestClient(app_mod.app, raise_server_exceptions=False)
        token = client.post(
            "/auth/login", json={"username": _OWNER, "password": "demo"}
        ).json().get("access_token", "")
        # Edit-by-slug on /portal-catalog is gated on portal_catalog.admin (it rewrites
        # an existing portal's probe target + ALIVE oracle), so the tests that exercise
        # the UPSERT path need an admin identity. admin.platform's dev chain is
        # long_chau — hence _ADMIN_TENANT below when reading back its row.
        admin_token = client.post(
            "/auth/login", json={"username": "admin.platform", "password": "demo"}
        ).json().get("access_token", "")
        try:
            yield client, {"Authorization": f"Bearer {token}",
                           "X-Test-Admin-Token": admin_token}
        finally:
            rs._vault_instance = None
            vault_mod.SessionVault = TestSessionVault
            importlib.reload(app_mod)


def _row(pg_store, key: str) -> dict:
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(pg_store.dsn, row_factory=dict_row) as c:
        row = c.execute(
            "SELECT key, source_system, target_url, success_pattern, target_source, status "
            "FROM sessions WHERE key=%s",
            (key,),
        ).fetchone()
    return dict(row) if row else {}


def _sql(pg_store, sql, params=()):
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(pg_store.dsn, row_factory=dict_row) as c:
        cur = c.execute(sql, params)
        rows = cur.fetchall() if cur.description else []
        c.commit()
    return rows


# ── the additive migration ───────────────────────────────────────────────────

def test_target_source_column_exists_and_is_nullable(pg_store):
    cols = _sql(
        pg_store,
        "SELECT column_name, data_type, is_nullable, column_default FROM "
        "information_schema.columns WHERE table_name='sessions' AND column_name='target_source'",
    )
    assert len(cols) == 1, "sessions.target_source must exist exactly once"
    assert cols[0]["data_type"] == "text"
    # Nullable with no default: legacy rows keep NULL and are typed as the ``none``
    # sentinel, so the migration is additive and app-rollback-safe.
    assert cols[0]["is_nullable"] == "YES"
    assert cols[0]["column_default"] is None


def test_migration_is_idempotent_for_the_new_column(pg_store):
    import psycopg

    from services.runtime import migrations

    with psycopg.connect(pg_store.dsn) as conn:
        migrations.apply(conn)
        migrations.apply(conn)
    cols = _sql(
        pg_store,
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name='sessions' AND column_name='target_source'",
    )
    assert len(cols) == 1


# ── lane 1: POST /sessions/start (+ capture) ─────────────────────────────────

def test_start_lane_persists_catalog_resolved_identity(api, pg_store):
    """The FE sends only ``source_system``; the SERVER fills the target and the pattern
    from the portal catalog and records the provenance as ``catalog``."""
    client, headers = api
    resp = client.post("/sessions/start", json={"source_system": _PORTAL}, headers=headers)
    assert resp.status_code == 200, resp.text
    key = resp.json()["session_id"]
    row = _row(pg_store, key)
    assert row["source_system"] == _PORTAL
    assert row["target_url"] == _PORTAL_LOGIN
    assert row["success_pattern"] == _PORTAL_PATTERN
    assert row["target_source"] == TargetSource.CATALOG.value


def test_start_lane_records_explicit_target_provenance(api, pg_store):
    client, headers = api
    resp = client.post(
        "/sessions/start",
        json={"source_system": _PORTAL, "target_url": "https://portal.example.test/app",
              "success_pattern": "app|home"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    row = _row(pg_store, resp.json()["session_id"])
    assert row["target_url"] == "https://portal.example.test/app"
    assert row["success_pattern"] == "app|home"
    assert row["target_source"] == TargetSource.EXPLICIT.value


@pytest.mark.parametrize("pattern", ["", "   ", "(bad[regex"])
def test_start_lane_rejects_an_empty_or_invalid_pattern_without_writing_a_row(
    api, pg_store, pattern
):
    """A rejected write leaves NO session behind — the 422 happens before the row is
    created, so there is no half-identified session to probe later."""
    client, headers = api
    before = _sql(pg_store, "SELECT count(*) AS n FROM sessions")[0]["n"]
    resp = client.post(
        "/sessions/start",
        json={"source_system": _PORTAL, "success_pattern": pattern},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "VALIDATION_ERROR"
    after = _sql(pg_store, "SELECT count(*) AS n FROM sessions")[0]["n"]
    assert after == before, "an invalid policy must not create a session row"


@pytest.mark.parametrize("blank", ["", "   ", "\t"])
def test_start_lane_rejects_a_blank_source_system_without_writing_a_row(api, pg_store, blank):
    """Operation 4: a NEW start lane must leave a row that can name its own portal —
    ``sessions.source_system`` is half of the revoke snapshot's authority. A blank value
    is rejected instead of minting a row that is born in the legacy
    ``REMEDIATION_CONTEXT_MISSING`` state."""
    client, headers = api
    before = _sql(pg_store, "SELECT count(*) AS n FROM sessions")[0]["n"]
    resp = client.post("/sessions/start", json={"source_system": blank}, headers=headers)
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "VALIDATION_ERROR"
    assert _sql(pg_store, "SELECT count(*) AS n FROM sessions")[0]["n"] == before


def test_start_lane_normalizes_a_padded_source_system(api, pg_store):
    """A padded portal slug is trimmed before it is persisted, so the stored value still
    matches the catalog key the probe policy is resolved from."""
    client, headers = api
    resp = client.post(
        "/sessions/start", json={"source_system": f"  {_PORTAL}  "}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    row = _row(pg_store, resp.json()["session_id"])
    assert row["source_system"] == _PORTAL
    # …and the catalog policy still resolved (proving the trim happened BEFORE the lookup).
    assert row["target_url"] == _PORTAL_LOGIN
    assert row["target_source"] == TargetSource.CATALOG.value


# ── the portal catalog write (the `catalog` provenance's own source) ──────────

def _catalog_row(pg_store, source_system: str, tenant_id: str = _TENANT) -> dict:
    # TD-0140: the catalog holds one row per (tenant, portal), so a lookup by
    # source_system alone would pick an arbitrary tenant's copy.
    rows = _sql(
        pg_store,
        "SELECT source_system, login_url, success_pattern FROM portal_catalog "
        "WHERE source_system=%s AND tenant_id=%s",
        (source_system, tenant_id),
    )
    return dict(rows[0]) if rows else {}


@pytest.mark.parametrize("pattern", ["", "   ", "(bad[regex", "*bad"])
def test_catalog_write_rejects_an_empty_or_invalid_success_pattern(api, pg_store, pattern):
    """The catalog IS the server-side source of the probe policy for every session whose
    provenance is ``catalog`` (the FE sends only ``source_system``). An empty/uncompilable
    regex is rejected at write time — otherwise every later probe of that portal degrades
    to ``unknown/INVALID_POLICY`` with only a log line to explain it."""
    client, headers = api
    resp = client.post(
        "/portal-catalog",
        # No ``source_system`` → the add-new path: the door a normal user actually
        # uses. Edit-by-slug is gated on portal_catalog.admin (it can overwrite an
        # existing portal's probe target + ALIVE oracle), so sending it here would
        # short-circuit on 403 and never reach the validation this test is about.
        json={
            "display_name": "Catalog Reject",
            "login_url": "https://reject.example.test/login",
            "success_pattern": pattern,
        },
        headers=headers,
    )
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["location"]["field"] == "success_pattern"
    # Nothing was written: a rejected catalog write leaves no portal behind.
    assert _catalog_row(pg_store, "catalog_reject") == {}


def test_catalog_write_never_overwrites_a_valid_pattern_with_an_invalid_one(api, pg_store):
    """The rejection happens BEFORE the upsert, so an existing curated policy survives an
    invalid re-write instead of being clobbered."""
    client, headers = api
    good = {
        "source_system": "catalog_keep",
        "display_name": "Catalog Keep",
        "login_url": "https://keep.example.test/login",
        "success_pattern": "dashboard|home",
    }
    admin = {"Authorization": f"Bearer {headers['X-Test-Admin-Token']}"}
    assert client.post("/portal-catalog", json=good, headers=admin).status_code == 200
    bad = dict(good, success_pattern="(unclosed")
    assert client.post("/portal-catalog", json=bad, headers=admin).status_code == 422
    assert _catalog_row(
        pg_store, "catalog_keep", _ADMIN_TENANT
    )["success_pattern"] == "dashboard|home"


def test_catalog_write_accepts_an_omitted_pattern_and_trims_a_valid_one(api, pg_store):
    """Omitting the field stays legal — "this portal has no success marker yet" is a
    resolvable state (D-1: a navigable target with no pattern is probed via the
    differential rather than blocked), not a broken value pretending to be one. A valid
    pattern is stored stripped."""
    client, headers = api
    resp = client.post(
        "/portal-catalog",
        # Add-new path (no source_system): the server derives the slug from the host.
        json={
            "display_name": "Catalog None",
            "login_url": "https://none.example.test/login",
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    slug = resp.json()["source_system"]
    assert _catalog_row(pg_store, slug)["success_pattern"] in (None, "")
    resp = client.post(
        "/portal-catalog",
        json={
            "display_name": "Catalog Trim",
            "login_url": "https://trim.example.test/login",
            "success_pattern": "  dashboard  ",
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert _catalog_row(
        pg_store, resp.json()["source_system"]
    )["success_pattern"] == "dashboard"


def test_capture_completes_the_same_identity(api, pg_store):
    client, headers = api
    key = client.post(
        "/sessions/start", json={"source_system": _PORTAL}, headers=headers
    ).json()["session_id"]
    resp = client.post(
        f"/sessions/{key}/capture",
        json={"cookies": {"cookies": [{"name": "SSO", "value": "x"}]}},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    row = _row(pg_store, key)
    assert row["status"] == "captured"
    assert row["target_url"] == _PORTAL_LOGIN
    assert row["success_pattern"] == _PORTAL_PATTERN
    # A capture inherits the target, so the provenance is NOT rewritten to "explicit".
    assert row["target_source"] == TargetSource.CATALOG.value


def test_captured_session_with_full_identity_is_probeable(api, pg_store, vault):
    """Field-by-field trace: catalog → vault row → probe context → typed outcome. With a
    complete identity, metadata and policy are both inconclusive, i.e. the browser probe
    is the authority (no gate short-circuits to alive)."""
    client, headers = api
    key = client.post(
        "/sessions/start", json={"source_system": _PORTAL}, headers=headers
    ).json()["session_id"]
    client.post(
        f"/sessions/{key}/capture",
        json={"cookies": {"cookies": [{"name": "SSO", "value": "x"}]}},
        headers=headers,
    )
    ctx = vault.probe_context(key, tenant_id=_TENANT)
    assert ctx is not None
    assert ctx.target_url == _PORTAL_LOGIN
    assert ctx.success_pattern == _PORTAL_PATTERN
    assert ctx.target_source == TargetSource.CATALOG.value
    assert ctx.blob_decoded is True
    assert metadata_outcome(ctx, session_key=key) is None
    assert policy_outcome(ctx, session_key=key) is None


# ── lane 2: the recording auto-capture (same shared writer) ──────────────────

def test_recording_lane_persists_captured_provenance(vault, pg_store):
    """The recording lane resolves the portal from the URL it captured, so the target is
    the URL that was actually navigated → provenance ``captured``."""
    key = "sess_rec_lane"
    vault.put(key, _BLOB, actor=_OWNER, tenant_id=_TENANT)
    identity = resolve_session_identity(
        vault,
        tenant_id=_TENANT,
        lane=SessionLane.RECORDING,
        source_system=_PORTAL,
        target_url="https://hoadondientu.gdt.gov.vn/trang-chu",
    )
    persist_session_identity(
        vault, key, identity, tenant_id=_TENANT,
        base_meta={"name": "rec session"}, status="captured",
    )
    row = _row(pg_store, key)
    assert row["source_system"] == _PORTAL
    assert row["target_url"] == "https://hoadondientu.gdt.gov.vn/trang-chu"
    # The pattern comes from the catalog — the lane never invents one.
    assert row["success_pattern"] == _PORTAL_PATTERN
    assert row["target_source"] == TargetSource.CAPTURED.value
    assert row["status"] == "captured"


def test_recording_lane_for_an_unknown_portal_writes_no_policy(vault, pg_store):
    """An unrecognised portal (no catalog row) yields no pattern. Nothing is written for
    it — no ``''`` placeholder — and the probe then reports the resolvable unknown."""
    key = "sess_rec_unknown"
    vault.put(key, _BLOB, actor=_OWNER, tenant_id=_TENANT)
    identity = resolve_session_identity(
        vault,
        tenant_id=_TENANT, lane=SessionLane.RECORDING, source_system=None,
        target_url="https://unknown.example.test/app",
    )
    # D-3: probeable now means "has a navigable target" — the pattern is a fast-path,
    # not a pre-requisite — so this row IS probeable even with no catalog pattern.
    assert identity.is_probeable is True
    persist_session_identity(vault, key, identity, tenant_id=_TENANT, status="captured")
    row = _row(pg_store, key)
    assert row["success_pattern"] is None, "never persist a blank/invalid policy"
    assert row["target_url"] == "https://unknown.example.test/app"
    assert row["target_source"] == TargetSource.CAPTURED.value
    ctx = vault.probe_context(key, tenant_id=_TENANT)
    # D-1: navigable target + no pattern → policy tier does NOT block; it flows to the
    # browser probe (differential), so policy_outcome is None (no longer INVALID_POLICY).
    assert policy_outcome(ctx, session_key=key) is None


# ── legacy rows: deterministic typing, deterministic repair ──────────────────

def test_legacy_row_without_pattern_is_now_probeable(vault, pg_store):
    """D-1: a row written before this package (navigable target, pattern NULL, provenance
    NULL) is NO LONGER typed ``INVALID_POLICY``. A missing pattern is a fast-path absence,
    not a hard block, so ``policy_outcome`` returns ``None`` and the row flows on to the
    browser probe (the differential decides). The pattern column stays NULL (never
    invented) and the legacy ``NULL`` provenance still reads as the closed ``none``
    sentinel on the context."""
    key = "sess_legacy"
    vault.put(key, _BLOB, actor=_OWNER, tenant_id=_TENANT)
    _sql(
        pg_store,
        "UPDATE sessions SET target_url=%s, success_pattern=NULL, target_source=NULL, "
        "status='captured' WHERE key=%s",
        ("https://legacy.example.test/app", key),
    )
    ctx = vault.probe_context(key, tenant_id=_TENANT)
    assert ctx.success_pattern is None and ctx.target_source is None
    assert policy_outcome(ctx, session_key=key) is None


def test_legacy_row_with_uncompilable_pattern_is_now_probeable(vault, pg_store):
    """An uncompilable stored pattern compiles to ``None`` → treated like no pattern (D-1):
    a navigable target still flows to the probe rather than short-circuiting to
    ``INVALID_POLICY``."""
    key = "sess_legacy_bad"
    vault.put(key, _BLOB, actor=_OWNER, tenant_id=_TENANT)
    _sql(
        pg_store,
        "UPDATE sessions SET target_url=%s, success_pattern=%s, status='captured' "
        "WHERE key=%s",
        ("https://legacy.example.test/app", "(bad[regex", key),
    )
    ctx = vault.probe_context(key, tenant_id=_TENANT)
    assert policy_outcome(ctx, session_key=key) is None


def test_capture_repairs_a_legacy_invalid_policy_from_the_catalog(vault, pg_store):
    """The deterministic repair path: re-capturing a legacy session re-resolves its policy
    from the portal catalog instead of leaving it permanently unverifiable."""
    key = "sess_legacy_repair"
    vault.put(key, _BLOB, actor=_OWNER, source_system=_PORTAL, tenant_id=_TENANT)
    _sql(
        pg_store,
        "UPDATE sessions SET target_url=%s, success_pattern=%s, target_source=NULL, "
        "status='captured' WHERE key=%s",
        (_PORTAL_LOGIN, "(bad[regex", key),
    )
    meta = vault.read_meta(key, tenant_id=_TENANT)
    identity = resolve_inherited_identity(vault, meta, tenant_id=_TENANT)
    persist_session_identity(
        vault, key, identity, tenant_id=_TENANT, base_meta=dict(meta), status="captured"
    )
    row = _row(pg_store, key)
    assert row["success_pattern"] == _PORTAL_PATTERN
    assert row["target_source"] == TargetSource.CATALOG.value
    ctx = vault.probe_context(key, tenant_id=_TENANT)
    assert policy_outcome(ctx, session_key=key) is None, "repaired row is probeable"


def test_capture_keeps_a_valid_user_pattern(vault, pg_store):
    """A stored pattern that still compiles is NOT clobbered by the catalog."""
    key = "sess_keep_pattern"
    vault.put(key, _BLOB, actor=_OWNER, source_system=_PORTAL, tenant_id=_TENANT)
    _sql(
        pg_store,
        "UPDATE sessions SET target_url=%s, success_pattern=%s, target_source=%s, "
        "status='captured' WHERE key=%s",
        (_PORTAL_LOGIN, "my-own-landing", TargetSource.EXPLICIT.value, key),
    )
    meta = vault.read_meta(key, tenant_id=_TENANT)
    identity = resolve_inherited_identity(vault, meta, tenant_id=_TENANT)
    assert identity.success_pattern == "my-own-landing"
    assert identity.target_source is TargetSource.EXPLICIT


def test_unknown_persisted_provenance_is_re_derived(vault, pg_store):
    """A row carrying a provenance value outside the closed set is NOT trusted: the
    inherited resolver re-derives it (here: the target equals the catalog login URL that
    the client did not supply, so it re-derives as ``explicit`` for the inherited target)
    rather than propagating an unknown string into the typed outcome."""
    key = "sess_bad_provenance"
    vault.put(key, _BLOB, actor=_OWNER, source_system=_PORTAL, tenant_id=_TENANT)
    _sql(
        pg_store,
        "UPDATE sessions SET target_url=%s, success_pattern=%s, target_source=%s, "
        "status='captured' WHERE key=%s",
        (_PORTAL_LOGIN, _PORTAL_PATTERN, "wat", key),
    )
    meta = vault.read_meta(key, tenant_id=_TENANT)
    identity = resolve_inherited_identity(vault, meta, tenant_id=_TENANT)
    assert identity.target_source in tuple(TargetSource)
    assert identity.target_source.value != "wat"
    persist_session_identity(
        vault, key, identity, tenant_id=_TENANT, base_meta=dict(meta), status="captured"
    )
    assert _row(pg_store, key)["target_source"] in {t.value for t in TargetSource}


# ── the resolver contract itself ─────────────────────────────────────────────

@pytest.mark.parametrize("pattern", ["", "   ", "(bad[regex"])
def test_resolver_rejects_a_client_supplied_invalid_pattern(vault, pattern):
    with pytest.raises(InvalidSessionPolicy):
        resolve_session_identity(
            vault,
        tenant_id=_TENANT, lane=SessionLane.START, source_system=_PORTAL, success_pattern=pattern
        )


def test_resolver_never_emits_an_empty_string_policy(vault):
    identity = resolve_session_identity(
        vault,
        tenant_id=_TENANT, lane=SessionLane.START, source_system="   ", target_url="   "
    )
    assert identity.source_system is None
    assert identity.target_url is None
    assert identity.success_pattern is None
    assert identity.target_source is TargetSource.NONE
    assert identity.as_meta() == {}, "nothing blank is ever written"


def test_resolver_uses_a_pre_read_catalog_row(vault):
    """The route passes the row it already read, so one request performs one catalog read."""
    identity = resolve_session_identity(
        vault,
        tenant_id=_TENANT, lane=SessionLane.START, source_system=_PORTAL,
        catalog_row={"login_url": "https://prefetched.example.test/", "success_pattern": "ok"},
    )
    assert identity.target_url == "https://prefetched.example.test/"
    assert identity.success_pattern == "ok"
    assert identity.target_source is TargetSource.CATALOG


def test_probe_context_joins_only_the_sessions_own_tenant_catalog(vault):
    """TD-0140: ``portal_catalog`` holds one row per ``(tenant_id, source_system)`` and the
    probe LEFT JOINs it on BOTH columns. Two tenants that each own a portal with the SAME
    ``source_system`` but DIFFERENT login_url/success_pattern must resolve ONLY their own
    row — else a session would inherit another tenant's probe target + ALIVE oracle (after
    the PK was widened, a join on ``source_system`` alone would fan out across tenants)."""
    vault.insert_portal(
        "shared_portal", tenant_id=_TENANT, display_name="Tenant A",
        login_url="https://tenant-a.example.test/login", success_pattern="dash-A",
        created_by=_OWNER,
    )
    vault.insert_portal(
        "shared_portal", tenant_id=_ADMIN_TENANT, display_name="Tenant B",
        login_url="https://tenant-b.example.test/login", success_pattern="dash-B",
        created_by="admin.platform",
    )
    # A captured session in EACH tenant, keyed to the shared portal, carrying NO own
    # target/pattern — so each must inherit them from ITS tenant's catalog row.
    vault.put("sess_join_a", _BLOB, actor=_OWNER, source_system="shared_portal",
              tenant_id=_TENANT)
    vault.put("sess_join_b", _BLOB, actor="other.user", source_system="shared_portal",
              tenant_id=_ADMIN_TENANT)

    ctx_a = vault.probe_context("sess_join_a", tenant_id=_TENANT)
    ctx_b = vault.probe_context("sess_join_b", tenant_id=_ADMIN_TENANT)
    assert (ctx_a.target_url, ctx_a.success_pattern) == (
        "https://tenant-a.example.test/login", "dash-A")
    assert (ctx_b.target_url, ctx_b.success_pattern) == (
        "https://tenant-b.example.test/login", "dash-B")
    # The inherited target's provenance is CATALOG (it came from the catalog, not the row).
    assert ctx_a.target_source == TargetSource.CATALOG.value
