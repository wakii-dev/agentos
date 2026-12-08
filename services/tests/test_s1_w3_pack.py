"""Factory Stage 1 W3 (T-11/T-12) — the finished ``ams-w3-finance-reconciliation`` pack.

* lint (``scripts/pack_lint.py``) reports 0 findings;
* the pack only FILLS the generator's draft (same steps, refs, edges, titles, source refs);
  the two non-pilot workflows stay in the draft;
* real PostgreSQL: the library packs it uses are installed + trialled + published, the pack
  installs through ``scripts/seed_worker_pack.py``, every workflow lands ``tested``, the ONE
  publish door refuses while an MCP usage has no owner credential and publishes once the
  owner's (synthetic) credential is bound to every usage.
"""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest

from services.runtime.workforce_seed import load_pack, seed_worker_pack
from services.tests._dwf_finish_support import without_block_steps, without_notice_gates
from services.tests._dwf_wire_support import (  # noqa: F401 — fixtures
    rows, store, temporal,
)

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
PACK_ID = "ams-w3-finance-reconciliation"
TENANT = "long_chau"  # every W3 pilot use case is TADS/VADS (template Project)
OWNER = "finance.lead"
MAINTAINER = "maint.sub-w3"
#: S4-close: finished once Wave L defined their reads (PIM, RSA Ecom). #2219: INC-19.1 (the only
#: AR reader) moved to W2, so W3 no longer carries the server ar.
#: #2293: INC-13.1 (the only mail reader, the only schedule) moved to W2.
FINISHED = ("wf_ams_inc_01_1", "wf_ams_inc_05_1", "wf_ams_inc_12_1",
            "wf_ams_inc_12_2",  # #2579 (spec ams-inc-12-2-aegis Nháp 10): INC-12.2 1.0.0, fptshop
            "wf_ams_inc_16_1", "wf_ams_inc_16_2")
#: Workflows of the long_chau instance (INC-12.1 is fptshop's, template Project FADS).
FPTSHOP = ("wf_ams_inc_12_1", "wf_ams_inc_12_2")
LONG_CHAU = tuple(w for w in FINISHED if w not in FPTSHOP)
LIBRARIES = ("library-rsa", "library-fund-report", "library-bravo", "library-jira-confluence",
             "library-mail", "library-rules", "library-table", "library-reconcile",
             "library-workflow", "library-ar", "library-pim",
             # #2302 (spec ams-inc-12-1-aegis): wf_ams_inc_12_1 2.0.0 reads through aegis
             "library-atlassian-aegis", "library-ict-sales", "library-log-center",
             "library-ams-intake", "library-report", "library-text")
#: Synthetic, test-only token value (not a secret).
PAT = "pat-w3-test-EEEE5555FFFF6666"
#: Author-only fields of a step (everything else is the generator's structure).
AUTHOR_STEP_KEYS = {"params", "guard", "inputs", "degrade_when_skipped"}
#: #2302: INC-12.1 2.0.0 ALSO authors for_each, its own titles and pins skill versions, like the
#: W2 overlays — only that workflow (G8 pass 1 F-7: every other W3 workflow stays strict).
AUTHOR_STEP_KEYS_BY_WF = {"wf_ams_inc_12_1": AUTHOR_STEP_KEYS | {"for_each", "title", "skill_ref"},
                          # #2579: INC-12.2 authors the same keys as INC-12.1 (image chain + Monitor reads)
                          "wf_ams_inc_12_2": AUTHOR_STEP_KEYS | {"for_each", "title", "skill_ref"}}


def _strip_authored(steps: list, wf_id: str) -> list:
    keys = AUTHOR_STEP_KEYS_BY_WF.get(wf_id, AUTHOR_STEP_KEYS)
    return [{k: v for k, v in s.items() if k not in keys} for s in steps]


def _cli(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main


def test_lint_reports_no_finding(capsys):
    assert _cli("pack_lint")([str(PACKS / f"{PACK_ID}.json"), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is True and report["packs"][0]["findings"] == []


def test_the_pack_only_fills_the_generated_draft():
    pack = load_pack(PACK_ID)
    draft = json.loads((PACKS / "drafts" / f"{PACK_ID}.json").read_text(encoding="utf-8"))
    assert "TODO_" not in json.dumps(pack, ensure_ascii=False)
    assert [w["id"] for w in pack["workflows"]] == list(FINISHED)
    assert {w["id"] for w in draft["workflows"]} == set(FINISHED)
    drafted = {w["id"]: w for w in draft["workflows"]}
    for wf in pack["workflows"]:
        mine = without_block_steps(without_notice_gates(wf["definition"]["steps"]))
        gen = drafted[wf["id"]]["definition"]["steps"]
        assert _strip_authored(mine, wf["id"]) == _strip_authored(gen, wf["id"]), wf["id"]
        for m, g in zip(mine, gen, strict=True):
            assert set(m.get("params") or {}) >= set(g.get("params") or {})
        # version, status: authored (S4: published); name: "<code> - " + drafted (#2367)
        assert wf["source_ref"] == drafted[wf["id"]]["source_ref"]
        code = wf["source_ref"].rsplit(":", 1)[-1]
        assert wf["name"] == f"{code} - {drafted[wf['id']]['name']}"
        assert wf["status"] == "published"
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    # #2302: INC-12.1 2.0.0 reads through aegis (ticket, images, order, PIS); the provider-call
    # log (ict-log-read) is back in 2.3.0 (spec ams-inc-12-1-ncc-log, owner 2026-12-08);
    # pim / rsa-ecom (mocks only INC-12.1 1.0.x used) are gone; ar left with INC-19.1 (#2219),
    # mail with INC-13.1 (#2293)
    assert set(servers) == {"rsa-by-project", "fund-report", "bravo", "jira-confluence",
                            "jira-requester-read", "jira-files", "ict-order-read", "ict-pis-read",
                            "ict-pis-portal-read", "ict-log-read"}  # #2579: INC-12.2 reads the PIM list
    drafted_servers = {s["server_key"]: s for s in draft["mcp_servers"]}
    for key, server in servers.items():  # only pruned to the tools the pilots call
        assert set(server["allow_tools"]) <= set(drafted_servers[key]["allow_tools"])
    # S4: INC-12.1 is fptshop's (FADS) — the pack serves both tenants, each workflow its own;
    # #2420: the aegis image shrink limits of INC-12.1's jira_get_attachment (tenant data)
    limits = {"image_max_bytes": "300000", "image_max_px": "1600"}
    assert pack["deployment"] == {
        "kind": "ho_shared", "tenants": ["fptshop", TENANT],
        "tenant_params": {"fptshop": limits, TENANT: limits},
        "workflow_tenants": {**{w: [TENANT] for w in LONG_CHAU},
                             **{w: ["fptshop"] for w in FPTSHOP}}}
    assert pack["worker"] == {**draft["worker"], "owner_sub": OWNER}


def test_only_inc_12_1_may_author_for_each_titles_and_skill_versions():
    """G8 pass 1 F-7: the widened author keys are INC-12.1's; a drift of ``skill_ref`` /
    ``for_each`` / ``title`` in any other W3 workflow is still caught."""
    pack = load_pack(PACK_ID)
    draft = json.loads((PACKS / "drafts" / f"{PACK_ID}.json").read_text(encoding="utf-8"))
    drafted = {w["id"]: w for w in draft["workflows"]}
    assert set(AUTHOR_STEP_KEYS_BY_WF) == set(FPTSHOP)  # #2579: + INC-12.2
    for wf in pack["workflows"]:
        if wf["id"] in FPTSHOP:
            continue
        mine = copy.deepcopy(without_block_steps(without_notice_gates(wf["definition"]["steps"])))
        gen = drafted[wf["id"]]["definition"]["steps"]
        step = next(s for s in mine if s.get("skill_ref"))
        step["skill_ref"] = {**step["skill_ref"], "version": "9.9.9"}
        assert _strip_authored(mine, wf["id"]) != _strip_authored(gen, wf["id"]), wf["id"]


# ── real PostgreSQL ──────────────────────────────────────────────────────────


@pytest.fixture
def db(store, monkeypatch):  # noqa: F811
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: store)
    return store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def _install_libraries(db) -> None:
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    for pack_id in LIBRARIES:
        seed_worker_pack(db, pack_id, owner_sub=MAINTAINER)
        assert maintainer_cli(["trial", "--pack", pack_id, "--maintainer-sub", MAINTAINER]) == 0
        seed_worker_pack(db, pack_id, maintainer_sub=MAINTAINER)


def _bind_every_usage(db, vault, wf_id: str) -> int:
    """The owner registers one credential per server and binds it to every usage."""
    from services.runtime.tools import mcp_credentials as mc
    from services.runtime.tools.mcp_credentials_resolve import definition_usages
    from services.tests._mcp_credentials_support import CONSENT, future

    definition = rows(db, "SELECT definition_json FROM workflows WHERE id = %s",
                      (wf_id,))[0]["definition_json"]
    usages = definition_usages(definition)
    creds: dict[str, str] = {}
    with db._conn() as conn:
        for usage in usages:
            server = usage["server_key"]
            if server not in creds:
                creds[server] = mc.register_credential(
                    conn, vault, tenant_id=TENANT, owner_sub=OWNER, server_key=server,
                    secret=PAT, expires_at=future(), consent_text_version=CONSENT,
                    actor=OWNER)["id"]
            mc.bind_credential(conn, vault, tenant_id=TENANT, workflow_id=wf_id,
                               usage_id=usage["usage_id"], server_key=server,
                               credential_id=creds[server], actor=OWNER)
    return len(usages)


def _publish(db, wf_id: str):
    from services.runtime.workflow_versions import set_published

    with db._conn() as conn:
        version_id = rows(db, "SELECT current_version_id FROM workflows WHERE id = %s",
                          (wf_id,))[0]["current_version_id"]
        with conn.cursor() as cur:
            done = set_published(cur, wf_id, tenant_id=TENANT, version_id=version_id,
                                 actor=OWNER, source=f"pack:{PACK_ID}")
        conn.commit()
    return done


def _status(db, wf_id: str) -> str:
    return rows(db, "SELECT status FROM workflows WHERE id = %s", (wf_id,))[0]["status"]


def test_installs_tested_refuses_publish_until_bound_then_publishes(db, vault, temporal,
                                                                    capsys):
    from services.runtime.workflow_versions import PublishRefused

    _install_libraries(db)
    assert _cli("seed_worker_pack")(["--pack", PACK_ID, "--tenant", TENANT]) == 0
    assert '"workflow_ids"' in capsys.readouterr().out
    ids = [f"{w}.{TENANT}" for w in LONG_CHAU]
    assert {_status(db, w) for w in ids} == {"tested"}
    assert rows(db, "SELECT owner_sub FROM workers WHERE worker_id = %s",
                (f"wk_ams_w3.{TENANT}",))[0]["owner_sub"] == OWNER

    # every MCP server of the pack is a skill_owner_secret server; the header names come
    # from the admin door (not the pack) — set them here as that door would.
    with db._conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET credential_headers = %s::jsonb WHERE tenant_id = %s "
                    "AND token_strategy = 'skill_owner_secret'",
                    (json.dumps({"X-Owner-Token": "secret"}), TENANT))
        conn.commit()

    for wf_id in (f"wf_ams_inc_05_1.{TENANT}",):  # #2293: INC-13.1 moved to W2
        with pytest.raises(PublishRefused):
            _publish(db, wf_id)
        assert _status(db, wf_id) == "tested"
        assert _bind_every_usage(db, vault, wf_id) >= 3
        _publish(db, wf_id)
        assert _status(db, wf_id) == "published"
    assert f"wf_ams_inc_01_1.{TENANT}" in ids and _status(db, f"wf_ams_inc_01_1.{TENANT}") \
        == "tested"  # an unbound workflow stays out of routing
    # #2293: the pack's only schedule (INC-13.1 08:00) left with INC-13.1 — W3 arms none
    assert len(temporal.schedules) == 0
