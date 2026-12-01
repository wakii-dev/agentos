"""Factory Stage 2 H6 "BHXH" pack (WF-HR-08 chứng từ chế độ, WF-HR-12 tăng/giảm).

Pinned (red when the property is broken):
  * the finished pack is the generator draft + the authoring overlay (``--check`` rc 0),
    lints clean but for the RAI item A signs, and differs from the draft ONLY in author data;
  * HR is an HO shared service: one pack, both tenants, approvals on a realm HR role;
  * the worker never submits: no write tool anywhere in the pack, the BHXH file comes after
    the comparison and is followed by an HR approval guarded on the SAME condition;
  * the OCR threshold stays the definition's 0.95 (a usage cannot lower it) and every
    Inside read / comparison / file waits for ``review.route == 'auto'``;
  * consolidation (spec hr-bhxh-worker-consolidation): the pack also carries HR-12a / HR-12b
    (authoring fragments, ``include_workflows``); since hr-12-fptshop-tenant every workflow
    installs into both tenants, each tenant reading its own Inside (``tenant_params``);
  * PG: every workflow installs in both tenants as ``tested``; WF-HR-08's publish
    refuses until bound, then publishes. The worker sits in ``hr-operations`` (the org is
    seeded first — a pack worker's unit must exist in its tenant).
"""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    realm_roles, seed_cli, set_header_names, workflow_row,
)

PACK_ID = "hr-h6-social-insurance"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
WORKFLOWS = ("wf_hr_08",)  # the generator's (workbook rows) — draft-compared; wf_hr_12 is held (R-13)
FRAGMENTS = ("wf_hr_12a", "wf_hr_12b",  # included (R-4)
             "wf_hr_12c",  # + HR-12c (spec hr-12c)
             "wf_hr_12d",  # + HR-12d (spec hr-12d)
             "wf_hr_12e",
             "wf_hr_12f")  # + HR-12e, HR-12f (specs hr-12e, hr-12f)
#: hr-12-fptshop-tenant R-3: each tenant's Inside source of HR-12 (the server part of the
#: library skill id ``mcp_<server>_<tool>``); FPT Shop keeps maternity on its own server.
HR_SOURCES = {"fptshop": {"hr_inside": "ict_inside_hr", "hr_maternity": "ict_hr_maternity",
                          "hr_long_leave": "ict_hr_long_leave"},
              "long_chau": {"hr_inside": "lc_inside_hr", "hr_maternity": "lc_inside_hr",
                            "hr_long_leave": "lc_hr_long_leave"}}
#: spec hr-12c v10 R-13 (B 2026-12-01): the 12c shop code column (BO) is Long Châu only.
HR_12C_SHOP_CODE = {"fptshop": {"hr_12c_shop_code": "null"},
                    "long_chau": {"hr_12c_shop_code": "shopOrganCode"}}
TENANTS = ("fptshop", "long_chau")
RAI_FIXTURE = ROOT / "services" / "tests" / "fixtures" / "pack_lint" / "rai-checklist.json"
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}
TEMPLATES = ROOT.parents[1] / "tmp"  # the use-case workbooks live outside the repo (B's files)
ROUTE_AUTO = "s02b_extractor.extraction.review.route == 'auto'"

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_pack(), wf_id)["definition"]["steps"]}


# ── offline ──────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not (TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx").exists(),
                    reason="use-case workbooks are B's files outside the repo")
def test_the_finished_pack_is_reproducible_from_the_generator():
    cmd = [sys.executable, str(ROOT / "scripts" / "pack_from_template.py"), "--check",
           "--template", f"ams={TEMPLATES / 'ams' / 'AMS-Top20-usecase-v02-template.xlsx'}",
           "--template", f"hr={TEMPLATES / 'hr' / 'HR-Workflow-AI-v02-template.xlsx'}"]
    done = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, check=False)
    assert done.returncode == 0, done.stderr


def test_the_pack_lints_clean_and_needs_only_the_rai_item_from_ci():
    import pack_lint
    from _pack_lint_context import build_context

    assert pack_lint.main([str(PACKS / PACK_FILE), "--rai-checklist", str(RAI_FIXTURE)]) == 0
    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [f.check for f in found] == []  # L3: signed RAI record docs/governance/rai/ clears it


@pytest.mark.parametrize("wf_id", WORKFLOWS)
def test_only_author_data_differs_from_the_generator_draft(wf_id):
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    src = _wf(draft, wf_id)["definition"]["steps"]
    got = _wf(_pack(), wf_id)["definition"]["steps"]
    assert [s["id"] for s in got] == [s["id"] for s in src]
    for a, b in zip(got, src, strict=True):
        assert {k: v for k, v in a.items() if k not in AUTHOR_KEYS} == \
            {k: v for k, v in b.items() if k not in AUTHOR_KEYS}, a["id"]
        extra = set(a.get("params") or {}) - set(b.get("params") or {})
        assert set(b.get("params") or {}) <= set(a.get("params") or {}), a["id"]
        assert extra <= _optional_params(a), a["id"]  # S2c: an OPTIONAL param may be authored
    assert "TODO_" not in json.dumps(_pack(), ensure_ascii=False)


def _optional_params(step: dict) -> set[str]:
    """The optional parameters of the step's library definition (the generator only emits
    the required ones as TODO_AUTHOR; an author may set an optional one, e.g. a filter)."""
    ref = step.get("skill_ref") or {}
    for path in PACKS.glob("library-*.json"):
        for e in json.loads(path.read_text(encoding="utf-8")).get("skills") or []:
            if (e["skill_id"], e["version"]) == (ref.get("skill_id"), ref.get("version")):
                return {p["name"] for p in e.get("parameters") or [] if not p.get("required")}
    return set()


def test_hr_is_shared_by_both_tenants_and_approved_by_a_realm_hr_role():
    pack = _pack()
    assert pack["deployment"] == {  # hr-12-fptshop-tenant R-1: every workflow, both tenants
        "kind": "ho_shared", "tenants": list(TENANTS),
        "tenant_params": {t: {"ssc_company": c, **HR_SOURCES[t], **HR_12C_SHOP_CODE[t]}
                          for t, c in (("fptshop", "FPTSHOP"), ("long_chau", "LONGCHAU"))}}
    assert {w["id"]: w["status"] for w in pack["workflows"]} == dict.fromkeys(
        (*WORKFLOWS, *FRAGMENTS), "published")
    roles = set().union(*realm_roles().values())
    for wf_id in (*WORKFLOWS, *FRAGMENTS):
        approvals = [s for s in _steps(wf_id).values() if s["type"] == "approval"]
        assert approvals and {s["approver_role"] for s in approvals} == {"hr.approver"}
        assert "hr.approver" in roles


#: S2c: the ONE write — the message to the CBNV (L2, adds a message, after HR's approval).
EMPLOYEE_MESSAGE = ("long-chill", "send_employee_message")


def test_the_worker_never_submits_anything():
    """R-11: HR submits on the BHXH software. Every MCP tool of the pack is a READ, except
    the L2 message to the employee (S2c) — nothing is submitted or changed anywhere."""
    from tools.mcp_mock import load_fixture

    for server in _pack()["mcp_servers"]:
        effects = {t["name"]: t["effects"] for t in load_fixture(server["server_key"])["tools"]}
        if server["server_key"] == EMPLOYEE_MESSAGE[0]:
            assert server["allow_tools"] == [EMPLOYEE_MESSAGE[1]]
            assert server["delegation_level"] == "L2"
            continue
        assert {effects[t] for t in server["allow_tools"]} == {"read"}, server["server_key"]
        assert server["delegation_level"] == "L0"
    from services.runtime.workforce_seed import pack_v2

    for wf_id, tenant in [(w, t) for w in (*WORKFLOWS, *FRAGMENTS)
                          for t in pack_v2.workflow_scope(_pack(), w)]:
        compiled = compiled_definition(_pack(), wf_id, tenant)  # each tenant's own source
        calls = [s for s in compiled["steps"] if s.get("activity") == "mcp_call"]
        writes = [s for s in calls if s["inputs"]["compiled_effects"] != "read"]
        assert calls and all((s["inputs"]["server"], s["inputs"]["tool"]) == EMPLOYEE_MESSAGE
                             for s in writes)


def test_the_bhxh_file_needs_a_verified_continuous_match_and_an_hr_approval_after():
    steps = _steps("wf_hr_08")
    ok = steps["s07_report"]["guard"]
    # S2c: a ticket-started run has no template file ⇒ the file step is skipped, said why
    assert ok.startswith(f"bhxh_template and {ROUTE_AUTO}")
    assert "s03b_continuity.continuity.0.continuous == True" in ok
    assert "s03d_compare.reconciled.0._match == 'match'" in ok
    assert steps["s08_approval"]["guard"] == ok  # nothing to submit ⇒ no approval asked
    assert steps["s08_approval"]["depends_on"] == ["s07_report"]
    assert steps["s07_report"]["degrade_when_skipped"]["reason"]
    assert steps["s07_report"]["params"]["template_input"] == "bhxh_template"
    inputs = {i["name"]: i for i in _wf(_pack(), "wf_hr_08")["definition"]["inputs"]}
    assert inputs["bhxh_template"]["type"] == "file"
    assert inputs["bhxh_template"]["required"] is False  # the SSC trigger passes the ticket only


def test_ocr_below_threshold_stops_every_comparison_and_says_why():
    steps = _steps("wf_hr_08")
    for sid in ("s03a_list_leave_records", "s03b_continuity", "s03d_compare", "s04_report"):
        assert steps[sid]["guard"].startswith(ROUTE_AUTO), sid
    assert "0.95" in steps["s03a_list_leave_records"]["degrade_when_skipped"]["reason"]
    assert set(steps["s02b_extractor"]["params"]["required_fields"]) == {
        f["name"] for f in steps["s02b_extractor"]["params"]["fields"]}
    # the threshold lives in the DEFINITION; the usage only names the fields
    assert "min_confidence" not in json.dumps(steps["s02b_extractor"]["params"])
    lib = json.loads((PACKS / "library-text.json").read_text(encoding="utf-8"))
    ocr = next(d for d in lib["skills"] if d["skill_id"] == "document_ocr_fields")
    assert ocr["spec"]["operations"][0]["params"]["review"]["min_confidence"] == 0.95


def test_minimal_fields_only_for_health_documents():
    """DPIA (OQ-7): four fields off the chứng từ, nothing else (no diagnosis, no number)."""
    fields = _steps("wf_hr_08")["s02b_extractor"]["params"]["fields"]
    assert [f["name"] for f in fields] == ["ho_ten", "loai_nghi", "tu_ngay", "den_ngay"]
    assert "health_data" in _wf(_pack(), "wf_hr_08")["data_classes"]


# ── PG: install → publish refused → bind → published (both tenants) ─────────


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod
    from services.runtime.workers import org_seed

    org_seed.seed_organisation(pg_store)  # the worker's org_unit (hr-operations) must exist

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


@pytest.mark.usefixtures("self_hosted_llm")
def test_installs_where_scoped_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-ssc", "library-inside", "library-text", "library-table",
                       "library-reconcile", "library-report", "library-rules",
                       "library-long-chill"))
    owner = _pack()["worker"]["owner_sub"]
    from services.runtime.workforce_seed.pack_v2 import workflow_scope

    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path (both tenants)
    # MCP usages: ssc ×2 + inside + long-chill + the SSC ticket trigger (S2c); inside
    expected = {"wf_hr_08": 5}
    with pg_conn.cursor() as cur:  # hr-12-fptshop-tenant R-1/R-8: HR-12a..f at FPT Shop too
        cur.execute("SELECT id FROM workflows WHERE id LIKE %s ORDER BY id", ("wf_hr_%.fptshop",))
        assert [r["id"] for r in cur.fetchall()] == [f"{w}.fptshop"
                                                     for w in (*WORKFLOWS, *FRAGMENTS)]
    for tenant in TENANTS:
        set_header_names(pg_conn, tenant, ["ssc", "inside", "long-chill"])
        for wf in (w for w in WORKFLOWS if tenant in workflow_scope(_pack(), w)):
            wf_id = f"{wf}.{tenant}"
            assert workflow_row(pg_conn, wf_id)["status"] == "tested"
            with pytest.raises(PublishRefused) as exc:
                publish(pg_conn, wf_id, tenant, owner)
            pg_conn.rollback()
            assert exc.value.reason == "mcp_credential"
            assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                          owner=owner) == expected[wf]
            publish(pg_conn, wf_id, tenant, owner)
            assert workflow_row(pg_conn, wf_id)["status"] == "published"
