"""Factory Stage 1 — W1 pack on PostgreSQL: install via the seed CLI, publish gate.

Real PG (:5434 test DB), real DDL, the real seed CLI (``scripts/seed_worker_pack.py``)
and the real pre-publish credential hook. The library packs W1 references are installed
the canonical way first (seed as owner → maintainer CLI trial → seed as maintainer).
Credentials are a test double vault + a synthetic, test-only value.
"""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from services.runtime.workforce_seed import seed_worker_pack

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
LIBRARIES = ("library-jira-confluence", "library-atlassian-aegis", "library-text",
             "library-rules", "library-table", "library-workflow")
MAINTAINER = "maint.sub-s1w1"
TENANTS = ("fptshop", "long_chau")
SERVER = "jira-confluence"
#: Synthetic, test-only "PAT" value (not a secret).
PAT = "pat-s1w1-AAAA1111BBBB2222"


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod
    from services.runtime.migrations.mcp_credentials import apply_postgres as apply_cred
    from services.runtime.migrations.trigger_cursor import apply_postgres as apply_cursor
    from services.runtime.tools import mcp_policy
    from services.runtime.tools.mcp_schema_ddl import apply_to
    from services.tests._dwf_lib_support import GATEWAY_URL

    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", GATEWAY_URL)
    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    # GOV2: AMS workflows declare personal data ⇒ they publish only on self-hosted LLM tiers
    for tier in ("LIGHT", "STANDARD", "VISION"):
        monkeypatch.setenv(f"LLM_PROVIDER_{tier}", "openai_compat")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    with pg_store._conn() as conn:
        apply_to(conn)
        apply_cred(conn)
        apply_cursor(conn)
    mcp_policy.invalidate_policy_cache()
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def _seed_cli():
    spec = importlib.util.spec_from_file_location("seed_worker_pack_cli",
                                                  ROOT / "scripts/seed_worker_pack.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod.main


def _install(db) -> None:
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    for pack_id in LIBRARIES:
        seed_worker_pack(db, pack_id, owner_sub=MAINTAINER)
        assert maintainer_cli(["trial", "--pack", pack_id, "--maintainer-sub", MAINTAINER]) == 0
        seed_worker_pack(db, pack_id, maintainer_sub=MAINTAINER)
    assert _seed_cli()(["--pack", str(PACK)]) == 0


def _status(db, wf_id: str) -> str:
    with db._conn() as conn:
        return db._fetchone(conn, "SELECT status FROM workflows WHERE id = %s", (wf_id,))["status"]


def _publish(db, wf_id: str, tenant: str) -> None:
    from services.runtime.workflow_versions import set_published

    with db._conn() as conn:
        with conn.cursor() as cur:
            set_published(cur, wf_id, tenant_id=tenant, actor="t", source="test")
        conn.commit()


def _owner() -> str:
    return json.loads(PACK.read_text(encoding="utf-8"))["worker"]["owner_sub"]


def test_installs_in_both_tenants_and_stays_tested(db):
    _install(db)
    for tenant in TENANTS:
        # KhoiPD onboarding plan, step "D chiều" (spec ams-w1-02-aegis AD-W2-10): every W1
        # workflow runs on the OWNER's PAT (skill_owner_secret, aegis too), so none
        # publishes until the owner binds it — the aegis W1-01/02 included.
        for n in range(1, 5):
            assert _status(db, f"wf_ams_w1_0{n}.{tenant}") == "tested"
    with db._conn() as conn:
        row = db._fetchone(conn, "SELECT owner_sub FROM workers WHERE worker_id = %s",
                           ("wk_ams_w1.long_chau",))
    assert row["owner_sub"] == _owner()


def test_reinstall_is_idempotent(db):
    _install(db)
    assert _seed_cli()(["--pack", str(PACK)]) == 0
    assert _status(db, "wf_ams_w1_03.fptshop") == "tested"


def test_publish_is_refused_until_bound_then_publishes(db, vault):
    from services.runtime.tools import mcp_credentials as mc
    from services.runtime.workflow_versions import PublishRefused

    _install(db)
    wf, tenant = "wf_ams_w1_04.long_chau", "long_chau"
    with pytest.raises(PublishRefused) as exc:
        _publish(db, wf, tenant)
    assert exc.value.reason == "mcp_credential"
    assert _status(db, wf) == "tested"
    with db._conn() as conn:
        # Server config, not pack data: the port's header (fixture _comment_auth). The pack
        # schema (array of names) and the seed writer (object) disagree — handoff G-5.
        with conn.cursor() as cur:
            cur.execute("UPDATE mcp_servers SET credential_headers = %s::jsonb "
                        "WHERE tenant_id = %s AND server_key = %s",
                        (json.dumps({"X-Jira-Token": "secret"}), tenant, SERVER))
        conn.commit()
        cred = mc.register_credential(
            conn, vault, tenant_id=tenant, owner_sub=_owner(), server_key=SERVER, secret=PAT,
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            consent_text_version="consent-v1", actor=_owner())
        bound = mc.bind_credential_for_server(
            conn, vault, tenant_id=tenant, worker_id="wk_ams_w1.long_chau", server_key=SERVER,
            credential_id=cred["id"], actor=_owner())
    assert {b["workflow_id"] for b in bound} >= {wf}
    _publish(db, wf, tenant)
    assert _status(db, wf) == "published"
    assert _status(db, "wf_ams_w1_04.fptshop") == "tested"  # other tenant: no binding


def test_the_aegis_workflow_publishes_once_the_owner_binds_both_jira_servers(db, vault):
    """KhoiPD plan, step "D chiều" (spec ams-w1-02-aegis AD-W2-10): W1-02 reads ``jira`` and
    writes ``jira-write`` (aegis) on the OWNER's PAT — refused until the owner binds a
    credential for each server, then it publishes."""
    from services.runtime.tools import mcp_credentials as mc
    from services.runtime.workflow_versions import PublishRefused

    _install(db)
    wf, tenant = "wf_ams_w1_02.long_chau", "long_chau"
    with pytest.raises(PublishRefused) as exc:
        _publish(db, wf, tenant)
    assert exc.value.reason == "mcp_credential"
    with db._conn() as conn:
        for server in ("jira", "jira-write"):
            cred = mc.register_credential(
                conn, vault, tenant_id=tenant, owner_sub=_owner(), server_key=server,
                secret=PAT, expires_at=datetime.now(timezone.utc) + timedelta(days=30),
                consent_text_version="consent-v1", actor=_owner())
            mc.bind_credential_for_server(
                conn, vault, tenant_id=tenant, worker_id="wk_ams_w1.long_chau",
                server_key=server, credential_id=cred["id"], actor=_owner())
    _publish(db, wf, tenant)
    assert _status(db, wf) == "published"
