"""W2 install on the real schema (PG): per-workflow tenants, publish only once bound, and
W2 beside W3/W4 in the same tenants. Split from ``test_s3_w2_pack`` (800-LOC test budget)."""
from __future__ import annotations

import pytest

from services.tests._golden_fake_engine import (
    PACKS, bind_owner_credentials, compiled_definition, install_libraries, publish, seed_cli,
    set_header_names, workflow_row,
)
from services.tests.test_s3_w2_pack import INC08, LIBRARIES, PACK_ID, SR021, W1_PACK, _pack

#: Published W2 workflows with NO owner-credential (``skill_owner_secret``) usage: nothing to
#: bind (R-4), so the install's own publish door passes and they install ``published`` (as
#: W4 INC-02.3 does on the PG lane). INC-03.1 / INC-03.2 / INC-11.1 are NOT here: since #2054
#: (b3f2dcd8), 909d8219 and #2091 (9524e858) their ``mcp_server_strategies`` read Jira
#: (jira-requester-read / jira-files) with the workflow owner's credential.
USER_TOKEN_ONLY = {INC08, SR021, "wf_ams_inc_21_1"}


def owner_servers(pack: dict, wf_id: str) -> set[str]:
    """The servers ``wf_id``'s compiled MCP steps reach with the OWNER's credential, as the
    pack declares it (AD-S5-1): ``mcp_servers[].token_strategy`` (default ``user``),
    overridden per workflow by ``definition.mcp_server_strategies``."""
    declared = {s["server_key"]: s.get("token_strategy") or "user" for s in pack["mcp_servers"]}
    wf = next(w for w in pack["workflows"] if w["id"] == wf_id)
    declared.update(wf["definition"].get("mcp_server_strategies") or {})
    return {s["inputs"]["server"] for s in compiled_definition(pack, wf_id)["steps"]
            if s.get("activity") == "mcp_call"
            and declared.get(s["inputs"]["server"]) == "skill_owner_secret"}


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    # facebook is an external-zone server (dwf_catalog.ZONE + its contract): a new row
    # gets the EXTERNAL gateway endpoint, never the internal one (mcp-external-gateway R-8).
    monkeypatch.setenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL",
                       "http://ext-gw.agentos-external.svc.cluster.local/mcp")
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


@pytest.mark.usefixtures("self_hosted_llm")
def test_installs_per_workflow_tenant_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.tools.mcp_credential_gate import _as_definition, missing_for
    from services.runtime.workflow_versions import PublishRefused
    from services.runtime.workforce_seed import pack_v2

    install_libraries(LIBRARIES)
    pack = _pack()
    owner = pack["worker"]["owner_sub"]
    assert seed_cli(["--pack", W1_PACK]) == 0  # W1's tables the intake block binds
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path
    servers = [s["server_key"] for s in pack["mcp_servers"]]
    for tenant in pack["deployment"]["tenants"]:
        set_header_names(pg_conn, tenant, servers)
    published = 0
    assert {w["id"] for w in pack["workflows"] if w["status"] == "published"
            and not owner_servers(pack, w["id"])} == USER_TOKEN_ONLY
    for wf in pack["workflows"]:
        for tenant in pack_v2.workflow_scope(pack, wf["id"]):
            wf_id = pack_v2.instance_id(wf["id"], tenant, True)
            if wf["status"] != "published":
                assert workflow_row(pg_conn, wf_id)["status"] == "tested", wf_id
                continue
            row = workflow_row(pg_conn, wf_id)
            # the PRODUCTION gate decides, on the installed rows (a pack-level guess missed
            # INC-14.1.long_chau, published at install): nothing missing ⇒ already published
            missing = missing_for(pg_conn, tenant_id=tenant, workflow_id=wf_id,
                                  definition=_as_definition(row["version_def"] or row["definition_json"]))
            if wf["id"] in USER_TOKEN_ONLY or not missing:  # nothing to bind
                assert not missing and row["status"] == "published", wf_id
                published += 1
                continue
            assert row["status"] == "tested", wf_id
            with pytest.raises(PublishRefused) as exc:
                publish(pg_conn, wf_id, tenant, owner)
            pg_conn.rollback()
            assert exc.value.reason == "mcp_credential", wf_id
            assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                          owner=owner) > 0
            publish(pg_conn, wf_id, tenant, owner)
            assert workflow_row(pg_conn, wf_id)["status"] == "published", wf_id
            published += 1
    assert published == 24  # 23 published workflows (INC-20.1 stays tested), SR-13.1 in both tenants


@pytest.mark.usefixtures("self_hosted_llm")
def test_w2_w3_w4_install_side_by_side_in_the_same_tenants(db, pg_conn):
    """E2E-4 on kind: with W3 installed, W2 and W4 were REFUSED (`table ams_conclusions:
    already installed … by pack 'ams-w3-…'`). Each worker pack now ships its own table."""
    install_libraries(tuple(sorted(p.stem for p in PACKS.glob("library-*.json"))))
    assert seed_cli(["--pack", W1_PACK]) == 0  # W3 INC-12.1 (#2302) / W2 bind W1's tables
    for pack_id in ("ams-w3-finance-reconciliation", PACK_ID, "ams-w4-channel-integration-check"):
        assert seed_cli(["--pack", pack_id]) == 0, pack_id
    rows = pg_conn.execute("SELECT DISTINCT name, pack_id FROM pack_tables "
                           "WHERE name LIKE %s ORDER BY name", ("%conclusions",)).fetchall()
    assert [(r["name"], r["pack_id"]) for r in rows] == [("ams_w2_conclusions", PACK_ID),
            ("ams_w3_conclusions", "ams-w3-finance-reconciliation"),
            ("ams_w4_conclusions", "ams-w4-channel-integration-check"),
            # INC-02.3's own table (#2422-#2424, 9965fa3c)
            ("ams_w4_inc_02_3_conclusions", "ams-w4-channel-integration-check")]
