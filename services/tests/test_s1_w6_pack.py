"""Factory Stage 1 — W6 "Quản trị truy cập & cấu hình" pack (pilot SR-09.1, IAM grant).

Pinned (red when the property is broken):
  * the finished pack lints clean (pack_lint, the RAI item supplied as in CI) and differs
    from the generator draft ONLY in author data — step ids/order/types/skill refs/
    dependencies are the generator's;
  * the pilot still ships (pack 1.1.0 adds the 6 other W6 workflows — test_s3_w6_pack);
  * the IAM write runs only after the owner approval AND the human documentation step,
    neither of which can auto-skip; no evidence attachment (no step produces an evidence
    file — generator G-a); the result is handed back to WF-W1-04 (G-f);
  * the synthetic golden passes the B-golden scorer through the real runner against the
    pack-driven fakes; the deliberately broken set exits ≠ 0;
  * PG: installs into its template tenant (long_chau, G-c), publish refuses until the
    owner's credentials are bound, then publishes.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    realm_roles, run_and_score, seed_cli, set_header_names, workflow_row,
)

PACK_ID = "ams-w6-access-config-admin"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
WF = "wf_ams_sr_09_1"
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
RAI_FIXTURE = ROOT / "services" / "tests" / "fixtures" / "pack_lint" / "rai-checklist.json"
#: SR-09.1 is a Long Châu request (template Use case sheet: TADS, VADS) — the only tenant.
TENANTS = ("long_chau",)
RUN_TENANT = "long_chau"
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _draft() -> dict:
    return json.loads(DRAFT.read_text(encoding="utf-8"))


def _steps(pack: dict, wf_id: str = WF) -> list[dict]:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)["definition"]["steps"]


# ── offline ──────────────────────────────────────────────────────────────────


def test_the_pack_lints_clean_and_needs_only_the_rai_item_from_ci():
    import pack_lint

    rc = pack_lint.main([str(PACKS / PACK_FILE), "--rai-checklist", str(RAI_FIXTURE)])
    assert rc == 0
    from _pack_lint_context import build_context

    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [f.check for f in found] == []  # A signed docs/governance/rai/ (T-14)


def test_only_author_data_differs_from_the_generator_draft():
    draft, pack = _steps(_draft()), _steps(_pack())
    assert [s["id"] for s in pack] == [s["id"] for s in draft]
    for got, src in zip(pack, draft, strict=True):
        fixed = {k: v for k, v in src.items() if k not in AUTHOR_KEYS}
        assert {k: v for k, v in got.items() if k not in AUTHOR_KEYS} == fixed, got["id"]
        assert set(got.get("params") or {}) == set(src.get("params") or {}), got["id"]
    assert "TODO_" not in json.dumps(_pack(), ensure_ascii=False)


def test_the_pilot_still_ships_and_the_others_are_stage_3():
    # Stage 3 (pack 1.1.0) authored the 6 other W6 workflows — test_s3_w6_pack pins them.
    shipped = [w["id"] for w in _pack()["workflows"]]
    assert WF in shipped and len(shipped) == 7
    assert f"workflow:{WF}" in _pack()["intent_labels"]


def test_servers_are_cut_to_the_tools_the_pilot_calls():
    allowed = {s["server_key"]: set(s["allow_tools"]) for s in _pack()["mcp_servers"]}
    definition = compiled_definition(_pack(), WF)
    called = {(s["inputs"]["server"], s["inputs"]["tool"]) for s in definition["steps"]
              if s.get("activity") == "mcp_call"}
    assert called <= {(srv, t) for srv, tools in allowed.items() for t in tools}
    # skill owner's secret, plus each person's own PAT on the aegis Jira/Confluence servers
    # SR-10.1 uses (spec mcp-aegis-jira-confluence R-11: runner_pat / approver_pat)
    # + "user": the aegis DSMS servers (spec ams-dsms-aegis R-7) run on the caller's own lc-sso token
    assert {s["token_strategy"] for s in _pack()["mcp_servers"]} == {
        "skill_owner_secret", "runner_pat", "approver_pat", "user"}


def test_the_iam_write_follows_two_approvals_that_never_auto_skip():
    steps = {s["id"]: s for s in _steps(_pack())}
    assert steps["s02_approval"]["guard"] == "True"
    assert steps["s03_human_task"]["guard"] == "True"
    chain, cur = [], "s04_grant_permission"
    while steps[cur]["depends_on"]:
        cur = steps[cur]["depends_on"][0]
        chain.append(cur)
    assert chain[:2] == ["s03_human_task", "s02_approval"]
    roles = realm_roles()
    held = set().union(*roles.values())
    assert {steps["s02_approval"]["approver_role"],
            steps["s03_human_task"]["approver_role"]} <= held  # realm roles that exist


def test_no_evidence_attachment_and_the_result_goes_back_to_w1_04():
    steps = {s["id"]: s for s in _steps(_pack())}
    assert not [s for s in steps if "attachment" in s]
    back = steps["s05b_handoff"]
    assert back["params"]["target_workflow"] == "wf_ams_w1_04"
    assert back["params"]["handoff_inputs"] == {"issue_key": "${issue_key}"}
    assert _pack()["deployment"]["workflow_tenants"][WF] == list(TENANTS)


def test_golden_is_synthetic_pii_clean_and_scripted_by_realm_approvers():
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    golden = load_golden(GOLDEN / f"{WF}.jsonl")
    assert golden.config["synthetic"] is True and golden.config["workflow_id"] == WF
    assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
    roles = realm_roles()
    step_role = {s["id"]: s.get("approver_role") for s in _steps(_pack())}
    for case in golden.cases:
        for appr in case["approvals"]:
            user = golden.config["users"][appr["as_user"]]
            assert step_role[appr["step_id"]] in roles[user], (case["id"], appr)
    assert len(golden.cases) >= 5


def test_golden_passes_and_the_broken_set_exits_non_zero(tmp_path):
    code, scores = run_and_score(GOLDEN / f"{WF}.jsonl", tmp_path / "ok", PACK_FILE,
                                 tenant=RUN_TENANT)
    assert code == 0, scores["cases"]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    code, scores = run_and_score(GOLDEN / f"{WF}_broken.jsonl", tmp_path / "bad", PACK_FILE,
                                 tenant=RUN_TENANT)
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


# ── PG: install → publish refused → bind → published ────────────────────────


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    # Operator config: v2 servers get the ONE MCP gateway URL (writers._server_base_url).
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def test_installs_in_both_tenants_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-iam", "library-jira-confluence", "library-workflow",
                       "library-epayment", "library-uservices", "library-dsms",
                       "library-doc-library", "library-outside", "library-mrp",
                       "library-atlassian-aegis", "library-table"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path (both tenants)
    for tenant in TENANTS:
        wf_id = f"{WF}.{tenant}"
        assert workflow_row(pg_conn, wf_id)["status"] == "tested"
        with pytest.raises(PublishRefused) as exc:
            publish(pg_conn, wf_id, tenant, owner)
        pg_conn.rollback()
        assert exc.value.reason == "mcp_credential"
        set_header_names(pg_conn, tenant, ["iam", "jira-confluence"])
        assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                      owner=owner) == 3
        publish(pg_conn, wf_id, tenant, owner)
        assert workflow_row(pg_conn, wf_id)["status"] == "published"
    assert seed_cli(["--pack", PACK_ID]) == 0  # idempotent re-seed keeps it published
    assert {workflow_row(pg_conn, f"{WF}.{t}")["status"] for t in TENANTS} == {"published"}
