"""Factory Stage 1 — W7 "Xuất dữ liệu" pack (pilot SR-06.1, SR-07.1; SR-08.1 not deployed).

Pinned (red when the property is broken):
  * the finished pack lints clean (pack_lint, the RAI item supplied as in CI) and differs
    from the generator draft ONLY in author data;
  * the export runs only after the TBP/BOD approval AND the final (data-owner) approval,
    neither of which can auto-skip; a rejection means 0 export calls (T-13);
  * personal data never travels as a file: the mail body is the export's access-
    controlled signed link, the usage has no ``attachments`` argument, and no ticket
    attachment part exists (no evidence producer — generator G-a); the result is handed
    back to WF-W1-04 (G-f);
  * SR-08.1 installs as ``tested`` and is never promoted by the seed (not deployed);
  * the synthetic goldens pass the B-golden scorer through the real runner against the
    pack-driven fakes; each broken set exits ≠ 0;
  * PG: installs in both tenants; publish refuses until bound, then publishes.
"""
from __future__ import annotations

import json
import sys

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    realm_roles, run_and_score, seed_cli, set_header_names, workflow_row,
)

PACK_ID = "ams-w7-data-export"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
PILOTS = ("wf_ams_sr_06_1", "wf_ams_sr_07_1")
PARKED = "wf_ams_sr_08_1"
ALL = (*PILOTS, PARKED)
CHAIN = {"wf_ams_sr_06_1": "ict", "wf_ams_sr_07_1": "vaccine", "wf_ams_sr_08_1": "pharmacy"}
#: The tenant instance each golden runs: the ICT chain is FPTShop, vaccine / pharmacy Long Châu.
RUN_TENANT = {"ict": "fptshop", "vaccine": "long_chau", "pharmacy": "long_chau"}
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
RAI_FIXTURE = ROOT / "services" / "tests" / "fixtures" / "pack_lint" / "rai-checklist.json"
TENANTS = ("fptshop", "long_chau")
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(pack: dict, wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack, wf_id)["definition"]["steps"]}


# ── offline ──────────────────────────────────────────────────────────────────


def test_the_pack_lints_clean_and_needs_only_the_rai_item_from_ci():
    import pack_lint
    from _pack_lint_context import build_context

    assert pack_lint.main([str(PACKS / PACK_FILE), "--rai-checklist", str(RAI_FIXTURE)]) == 0
    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [f.check for f in found] == []  # A signed docs/governance/rai/ (T-14)


@pytest.mark.parametrize("wf_id", ALL)
def test_only_author_data_differs_from_the_generator_draft(wf_id):
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    src = _wf(draft, wf_id)["definition"]["steps"]
    got = _wf(_pack(), wf_id)["definition"]["steps"]
    assert [s["id"] for s in got] == [s["id"] for s in src]
    for a, b in zip(got, src, strict=True):
        assert {k: v for k, v in a.items() if k not in AUTHOR_KEYS} == \
            {k: v for k, v in b.items() if k not in AUTHOR_KEYS}, a["id"]
        assert set(a.get("params") or {}) == set(b.get("params") or {}), a["id"]
    assert "TODO_" not in json.dumps(_pack(), ensure_ascii=False)


def test_every_workflow_requests_publish():
    status = {w["id"]: w["status"] for w in _pack()["workflows"]}
    # S4: G-3 (per-workflow tenant scope) is fixed — SR-08.1 is long_chau-only through
    # deployment.workflow_tenants, so it declares 'published' like every finished pack
    assert status == {w: "published" for w in ALL}


@pytest.mark.parametrize("wf_id", ALL)
def test_export_follows_two_approvals_that_never_auto_skip(wf_id):
    steps = _steps(_pack(), wf_id)
    assert steps["s02_approval"]["guard"] == steps["s03_approval"]["guard"] == "True"
    assert steps["s04a_export_by_template"]["depends_on"] == ["s03_approval"]
    assert steps["s03_approval"]["depends_on"] == ["s02_approval"]
    roles = set().union(*realm_roles().values())
    assert {steps["s02_approval"]["approver_role"],
            steps["s03_approval"]["approver_role"]} <= roles
    assert steps["s02_approval"]["approver_role"] != steps["s03_approval"]["approver_role"]
    assert steps["s04a_export_by_template"]["params"]["chain"] == CHAIN[wf_id]


@pytest.mark.parametrize("wf_id", ALL)
def test_personal_data_travels_as_a_signed_link_never_as_a_file(wf_id):
    definition = compiled_definition(_pack(), wf_id)
    calls = {s["id"]: s["inputs"] for s in definition["steps"] if s.get("activity") == "mcp_call"}
    mail = calls["s04b_send_mail"]["arguments"]
    assert "attachments" not in mail
    assert mail["body_ref"] == "${s04a_export_by_template.signed_link}"
    by_id = {s["id"]: s for s in definition["steps"]}
    assert not [s for s in by_id if "attachment" in s and s != "s01b_jira_get_attachment"]
    assert by_id["s05b_handoff"]["inputs"]["target_workflow"] == "wf_ams_w1_04"
    blob = json.dumps(calls, ensure_ascii=False)
    assert "s04a_export_by_template.file_ref" not in blob  # the file never leaves MinIO
    assert "customer_personal_data" in _wf(_pack(), wf_id)["data_classes"]


@pytest.mark.parametrize("wf_id", ALL)
def test_golden_is_synthetic_pii_clean_and_scripted_by_realm_approvers(wf_id):
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    golden = load_golden(GOLDEN / f"{wf_id}.jsonl")
    assert golden.config["synthetic"] is True and golden.config["workflow_id"] == wf_id
    assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
    roles = realm_roles()
    step_role = {sid: s.get("approver_role") for sid, s in _steps(_pack(), wf_id).items()}
    for case in golden.cases:
        for appr in case["approvals"]:
            assert step_role[appr["step_id"]] in roles[golden.config["users"][appr["as_user"]]]
    rejected = [c for c in golden.cases if c["kind"] == "no_export_without_approval"]
    assert len(rejected) == 2 and all(
        c["expect"]["decisions"]["calls.data-warehouse.export_by_template"] == 0
        for c in rejected)


@pytest.mark.parametrize("wf_id", ALL)
def test_golden_passes_and_the_broken_set_exits_non_zero(tmp_path, wf_id):
    tenant = RUN_TENANT[CHAIN[wf_id]]
    code, scores = run_and_score(GOLDEN / f"{wf_id}.jsonl", tmp_path / "ok", PACK_FILE,
                                 tenant=tenant)
    assert code == 0, scores["cases"]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    code, scores = run_and_score(GOLDEN / f"{wf_id}_broken.jsonl", tmp_path / "bad",
                                 PACK_FILE, tenant=tenant)
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


# ── PG: install → publish refused → bind → published; SR-08.1 stays tested ───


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

    from services.runtime.workforce_seed import pack_v2

    install_libraries(("library-data-warehouse", "library-jira-confluence",
                           "library-mail", "library-workflow"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path (both tenants)
    for tenant in TENANTS:
        set_header_names(pg_conn, tenant, ["data-warehouse", "jira-confluence", "mail"])
        scoped = [wf for wf in ALL if tenant in pack_v2.workflow_scope(_pack(), wf)]
        for wf in scoped:  # G-c: only the workflows the template scopes to this tenant
            assert workflow_row(pg_conn, f"{wf}.{tenant}")["status"] == "tested"
        for wf in ALL:
            if wf not in scoped:
                assert pg_conn.execute("SELECT 1 FROM workflows WHERE id = %s",
                                       (f"{wf}.{tenant}",)).fetchone() is None
        for wf in [w for w in ALL if w in scoped]:  # S4: SR-08.1 publishes like the pilots
            wf_id = f"{wf}.{tenant}"
            with pytest.raises(PublishRefused) as exc:
                publish(pg_conn, wf_id, tenant, owner)
            pg_conn.rollback()
            assert exc.value.reason == "mcp_credential"
            bound = bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                           owner=owner)
            assert bound == 5 if wf in PILOTS else bound >= 1
            publish(pg_conn, wf_id, tenant, owner)
            assert workflow_row(pg_conn, wf_id)["status"] == "published"

