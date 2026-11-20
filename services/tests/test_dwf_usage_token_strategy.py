"""AD-S5-1 (OQ-E4-1): the token strategy is a property of the SKILL USAGE, not of the
(tenant, server) pair.

E2E-4 on kind: the HR packs declare ``inside`` = ``skill_owner_secret``; the golden2
``hr-leave-request`` pack declares ``inside`` = ``user``. With ONE column per (tenant,
server) the last install won: every api boot flipped fptshop back to ``user``, the HR
workflows then published without inside credentials and failed at run time (and the
other order broke golden2 30/49).

Pinned (red when the server column is again the only answer):
  * both packs installed into one tenant, in EITHER order: each workflow's usages keep
    their own strategy (the readiness gate, the hub and the refusal audit read it);
  * the HR workflow still refuses publish until its owner binds, then publishes; the
    leave workflow needs no owner credential at all;
  * a usage with no declaration reads the server default (rows written before the
    usage table existed keep their behaviour).
"""
from __future__ import annotations

import pytest

from services.tests._golden_fake_engine import (
    bind_owner_credentials,
    install_libraries,
    publish,
    seed_cli,
    set_header_names,
    workflow_row,
)
from services.tests._legacy_hr_h5_pack import LEGACY_HR_H5_PACK_PATH, legacy_hr_h5_pack
from services.tests._legacy_leave_pack import LEGACY_LEAVE_PACK_PATH

TENANT = "fptshop"
# The frozen hr-h5 1.0.0 (wf_hr_07, fptshop): the shipped 1.1.0 is Long Châu only (R-12).
HR_PACK, HR_WF = str(LEGACY_HR_H5_PACK_PATH), f"wf_hr_07.{TENANT}"
LEAVE_PACK, LEAVE_WF = str(LEGACY_LEAVE_PACK_PATH), "wf_leave_request"
HR_LIBRARIES = ("library-inside", "library-econtract", "library-long-chill",
                "library-table", "library-rules", "library-report")


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def _install(order: tuple[str, ...]) -> None:
    for pack_id in order:
        argv = ["--pack", pack_id] + (["--tenant", TENANT] if pack_id == HR_PACK else [])
        assert seed_cli(argv) == 0, pack_id


def _hr_owner() -> str:
    return legacy_hr_h5_pack()["worker"]["owner_sub"]


@pytest.mark.usefixtures("self_hosted_llm")
@pytest.mark.parametrize("order", [(HR_PACK, LEAVE_PACK), (LEAVE_PACK, HR_PACK)],
                         ids=["hr_first", "leave_first"])
def test_two_packs_keep_their_own_strategy_for_one_server(db, pg_conn, vault, order):
    from services.runtime.tools.mcp_credential_gate import acting_identity
    from services.runtime.tools.mcp_credentials_resolve import (
        missing_credentials,
        owner_secret_server_keys,
        usage_strategy,
    )
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(HR_LIBRARIES)
    _install(order)
    set_header_names(pg_conn, TENANT, ["inside", "econtract", "long-chill"])

    assert usage_strategy(pg_conn, tenant_id=TENANT, server_key="inside",
                          workflow_id=HR_WF) == "skill_owner_secret"
    assert usage_strategy(pg_conn, tenant_id=TENANT, server_key="inside",
                          workflow_id=LEAVE_WF) == "user"
    assert "inside" in owner_secret_server_keys(pg_conn, TENANT)  # a PAT may be registered

    # the leave workflow never asks for an owner credential; the HR one does
    leave = workflow_row(pg_conn, LEAVE_WF)
    assert missing_credentials(pg_conn, tenant_id=TENANT, workflow_id=LEAVE_WF,
                               definition=leave["version_def"] or leave["definition_json"]) == []
    hr = workflow_row(pg_conn, HR_WF)
    gaps = missing_credentials(pg_conn, tenant_id=TENANT, workflow_id=HR_WF,
                               definition=hr["version_def"] or hr["definition_json"])
    assert "inside" in {g["server_key"] for g in gaps}

    owner = _hr_owner()
    with pytest.raises(PublishRefused) as exc:
        publish(pg_conn, HR_WF, TENANT, owner)
    pg_conn.rollback()
    assert exc.value.reason == "mcp_credential"
    bind_owner_credentials(pg_conn, vault, tenant=TENANT, workflow_id=HR_WF, owner=owner)
    publish(pg_conn, HR_WF, TENANT, owner)
    assert workflow_row(pg_conn, HR_WF)["status"] == "published"

    # the refusal audit names the identity the USAGE acts as
    for wf_id, strategy in ((HR_WF, "skill_owner_secret"), (LEAVE_WF, "user")):
        run_id = f"run_strategy_{wf_id.replace('.', '_')}"
        with pg_conn.cursor() as cur:
            cur.execute("INSERT INTO runs (run_id, workflow_id, workflow_version, status, "
                        "inputs_json, workspace, initiator, tenant_id) VALUES "
                        "(%s, %s, '', 'running', '{}'::jsonb, '', 'hr.operator', %s)",
                        (run_id, wf_id, TENANT))
        pg_conn.commit()
        got = acting_identity(pg_conn, tenant_id=TENANT, server_key="inside", run_id=run_id,
                              requester="hr.operator")
        assert got["token_strategy"] == strategy, wf_id


@pytest.mark.usefixtures("self_hosted_llm")
def test_the_hub_presents_the_usage_strategy_and_an_undeclared_usage_the_default(
        db, pg_conn):
    from services.runtime.tools.mcp_usage_policy import with_usage_strategy as _with_usage_strategy
    from services.runtime.tools.mcp_policy import resolve_tool_policy

    install_libraries(HR_LIBRARIES)
    _install((LEAVE_PACK, HR_PACK))
    with pg_conn.cursor() as cur:  # the server column is now only the default
        cur.execute("SELECT token_strategy FROM mcp_servers WHERE tenant_id = %s "
                    "AND server_key = 'inside'", (TENANT,))
        default = cur.fetchone()["token_strategy"]
        cur.execute("SELECT tool_name FROM mcp_server_tools WHERE tenant_id = %s "
                    "AND server_key = 'inside' ORDER BY tool_name LIMIT 1", (TENANT,))
        tool = cur.fetchone()["tool_name"]
    assert default == "user"  # first install wrote it; the HR pack did not overwrite it
    policy = resolve_tool_policy(pg_conn, tenant_id=TENANT, server_key="inside",
                                 tool_name=tool)
    assert _with_usage_strategy(pg_conn, policy, workflow_id=HR_WF,
                                run_id=None).token_strategy == "skill_owner_secret"
    assert _with_usage_strategy(pg_conn, policy, workflow_id=LEAVE_WF,
                                run_id=None).token_strategy == "user"
    # a workflow with no declaration (e.g. taught in the Portal) reads the default
    assert _with_usage_strategy(pg_conn, policy, workflow_id="wf_not_from_a_pack",
                                run_id=None).token_strategy == default


# ── GitLab #2359: the strategies follow the version that is CURRENT ──────────────

W2_PACK, INC08 = "ams-w2-order-payment-investigation", "wf_ams_inc_08_1"
INC08_SERVER = "ict-order-read"
W2_LIBRARIES = ("library-ict-sales", "library-atlassian-aegis", "library-rules", "library-table",
                "library-reconcile", "library-workflow", "library-report")


def _w2_with_inc08(version: str, strategies: dict | None) -> dict:
    """The shipped W2 pack, INC-08.1 re-versioned and (maybe) overriding ``ict-order-read``."""
    from services.runtime.workforce_seed import load_pack

    pack = load_pack(W2_PACK)
    wf = next(w for w in pack["workflows"] if w["id"] == INC08)
    pack["workflows"] = [wf]  # one workflow keeps the install to the libraries it needs
    scope = pack["deployment"]["workflow_tenants"]
    pack["deployment"]["workflow_tenants"] = {INC08: scope[INC08]}
    pack["deployment"]["tenants"] = [TENANT]
    pack["deployment"]["tenant_params"] = {}
    pack["intent_labels"] = [f"workflow:{INC08}"]
    wf["version"] = version
    wf["definition"].pop("mcp_server_strategies", None)
    if strategies:
        wf["definition"]["mcp_server_strategies"] = strategies
    return pack


@pytest.mark.usefixtures("self_hosted_llm")
def test_an_older_pack_that_keeps_a_newer_version_does_not_rewrite_its_strategies(db, pg_conn):
    """The newer version (INC-08.1 1.9.0: ``ict-order-read`` = item_actor_sso) stays current
    when an older image's pack syncs; the strategy must still be the newer definition's."""
    from services.runtime.tools.mcp_credentials_resolve import usage_strategy
    from services.runtime.workforce_seed import seed_worker_pack

    def strategy() -> str:
        return usage_strategy(pg_conn, tenant_id=TENANT, server_key=INC08_SERVER,
                              workflow_id=f"{INC08}.{TENANT}")

    install_libraries(W2_LIBRARIES)
    seed_worker_pack(db, _w2_with_inc08("1.9.0", {INC08_SERVER: "item_actor_sso"}))
    assert strategy() == "item_actor_sso"  # the first install of the newer one writes it
    seed_worker_pack(db, _w2_with_inc08("1.7.2", None))  # older image, no override: records only
    assert workflow_row(pg_conn, f"{INC08}.{TENANT}")["version_def"]["mcp_server_strategies"] == {
        INC08_SERVER: "item_actor_sso"}
    assert strategy() == "item_actor_sso"
