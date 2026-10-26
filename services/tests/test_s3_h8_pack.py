"""Factory Stage 3 H8 "Phân tích nhân sự (HRBP)" pack (WF-HR-13 luân chuyển, WF-HR-14 nghỉ việc).

Pinned (red when the property is broken):
  * the finished pack is the generator draft + the authoring overlay (``--finish`` of this stem
    reproduces it), lints with 0 findings and differs from the draft ONLY in author data;
  * HR is an HO shared service: one pack, both tenants, the SSC search scoped per tenant;
  * analytics are deterministic aggregates: no model step, every MCP tool a READ, the report
    groups by vùng/chức danh/thâm niên and never by person, the per-person list is withheld
    and the run degrades with the reason;
  * both workflows publish — the 1.1.0 aggregates suppress every group smaller than 5 (S3i-gen)
    and WF-HR-14 reads its reasons through the generated column select (IR-H8-2 closed);
  * PG: installs in both tenants as ``tested``; publish refuses until bound, then publishes.
"""
from __future__ import annotations

import json
import sys

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    realm_roles, seed_cli, set_header_names, workflow_row,
)

STEM = "hr-h8-hr-analytics"
PACK_FILE = f"{STEM}.json"
WORKFLOWS = ("wf_hr_13", "wf_hr_14")
TENANTS = ("fptshop", "long_chau")
AUTHOR_KEYS = {"params", "config", "approver_role", "guard", "degrade_when_skipped", "inputs",
               "for_each"}
TEMPLATES = ROOT.parents[1] / "tmp"  # the use-case workbooks live outside the repo (B's files)
MIN_GROUP_SIZE = 5  # the re-identification floor B asked for (IR-H8-1)

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_pack(), wf_id)["definition"]["steps"]}


def _definition(skill_id: str, version: str) -> dict:
    for path in PACKS.glob("library-*.json"):
        for e in json.loads(path.read_text(encoding="utf-8")).get("skills") or []:
            if (e["skill_id"], e["version"]) == (skill_id, version):
                return e
    raise AssertionError(f"{skill_id}@{version} is not in a library pack")


# ── offline ──────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not (TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx").exists(),
                    reason="use-case workbooks are B's files outside the repo")
def test_this_finished_pack_is_reproducible_from_the_generator():
    """Only THIS stem (other workers' overlays may be mid-edit in the shared tree)."""
    import pack_from_template as gen

    files = gen.generate({"ams": TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx",
                          "hr": TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"},
                         finish_packs=True)
    for path in (gen.DRAFT_DIR / PACK_FILE, gen.PACK_DIR / PACK_FILE):
        assert files[path] == path.read_text(encoding="utf-8"), path.name


def test_the_pack_lints_with_zero_findings():
    import pack_lint
    from _pack_lint_context import build_context

    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [(f.check, f.message) for f in found] == []
    assert "TODO_" not in json.dumps(_pack(), ensure_ascii=False)


@pytest.mark.parametrize("wf_id", WORKFLOWS)
def test_only_author_data_differs_from_the_generator_draft(wf_id):
    draft = json.loads((PACKS / "drafts" / PACK_FILE).read_text(encoding="utf-8"))
    src = _wf(draft, wf_id)["definition"]["steps"]
    got = _wf(_pack(), wf_id)["definition"]["steps"]
    assert [s["id"] for s in got] == [s["id"] for s in src]
    for a, b in zip(got, src, strict=True):
        assert {k: v for k, v in a.items() if k not in AUTHOR_KEYS} == \
            {k: v for k, v in b.items() if k not in AUTHOR_KEYS}, a["id"]


def test_hr_is_shared_by_both_tenants_and_the_ssc_search_is_tenant_scoped():
    pack = _pack()
    assert pack["deployment"]["kind"] == "ho_shared"
    assert pack["deployment"]["tenants"] == list(TENANTS)
    assert pack["deployment"]["tenant_params"] == {"fptshop": {"ssc_company": "FPTSHOP"},
                                                   "long_chau": {"ssc_company": "LONGCHAU"}}
    search = _steps("wf_hr_14")["s01a_search_tickets"]["params"]
    assert search["company_code"] == "${tenant.ssc_company}"
    approval = _steps("wf_hr_14")["s03_approval"]
    assert approval["approver_role"] in set().union(*realm_roles().values())


def test_numbers_are_fixed_formulas_and_every_tool_is_a_read():
    from tools.mcp_mock import load_fixture

    for server in _pack()["mcp_servers"]:
        effects = {t["name"]: t["effects"] for t in load_fixture(server["server_key"])["tools"]}
        assert {effects[t] for t in server["allow_tools"]} == {"read"}, server["server_key"]
        assert server["delegation_level"] == "L0"
    model_kinds = {"extract", "llm_generate", "agentic_enrich"}
    for wf_id in WORKFLOWS:
        for step in compiled_definition(_pack(), wf_id)["steps"]:
            spec = (step.get("config") or {}).get("skill_spec") or {}
            assert not {op["kind"] for op in spec.get("operations") or []} & model_kinds


def test_the_transfer_report_is_aggregates_only():
    steps = _steps("wf_hr_13")
    report = steps["s04_report"]["params"]
    assert "ma_nv" not in report["group_by"]
    assert {a["func"] for a in report["aggregations"]} <= {"count", "nunique"}
    assert steps["s03_transform"]["params"]["group_by"] == ["vung", "nhom_tham_nien"]
    sink = steps["s05_dataset_sink"]  # TT5 per-person list: withheld, said why
    assert sink["guard"] == "False" and sink["degrade_when_skipped"]["reason"]
    rules = steps["s02b_transform"]["params"]["checks"]
    assert rules[0]["conditions"][0]["value"] == ["NV bán thuốc báo hồng",
                                                  "Trưởng nhóm Báo hồng"]
    short = steps["s02c_short_return"]
    assert short["inputs"] == {"rows": "${s02b_transform.unmatched}"}
    assert "max_days" not in short["params"]  # the definition's default 5 (template '≤5 ngày')
    assert _definition("short_return_flag", "1.0.0")["parameters"][2]["default"] == 5


def test_both_workflows_publish_because_small_groups_are_suppressed():
    """S3i-gen closed IR-H8-1: the aggregates are the 1.1.0 versions whose ``min_group_size``
    (default 5, never below 5) hides every smaller group — nothing to bind, both publish."""
    assert {w["id"]: w["status"] for w in _pack()["workflows"]} == dict.fromkeys(
        WORKFLOWS, "published")
    for skill in ("grouped_summary_report", "grouped_rate"):
        params = {p["name"]: p for p in _definition(skill, "1.1.0")["parameters"]}
        assert params["min_group_size"]["default"] == MIN_GROUP_SIZE
        used = [s for w in _pack()["workflows"] for s in w["definition"]["steps"]
                if (s.get("skill_ref") or {}).get("skill_id") == skill]
        assert used and {s["skill_ref"]["version"] for s in used} == {"1.1.0"}
        assert all("min_group_size" not in (s.get("params") or {}) for s in used)


# ── PG: install → publish refused → bind → published (both tenants) ─────────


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


@pytest.mark.usefixtures("self_hosted_llm")
def test_installs_in_both_tenants_and_publishes_only_once_bound(db, pg_conn, vault):
    """The publish gate works for this pack; the hold (``tested``) is the owner's decision."""
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-inside", "library-ssc", "library-table", "library-hr"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", STEM]) == 0
    expected = {"wf_hr_13": 1, "wf_hr_14": 2}
    for tenant in TENANTS:
        set_header_names(pg_conn, tenant, ["inside", "ssc"])
        for wf in WORKFLOWS:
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
