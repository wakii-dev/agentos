"""Factory Stage 3 H5 "QHLĐ – Hợp đồng & đánh giá" pack (WF-HR-07a deployed; 06 and 07 held).

Since spec ``hr-07a-econtract-import-prep`` (R-12, pack 1.1.0) the pack deploys only the
authoring fragment ``wf_hr_07a`` (Long Châu); its tests are
``test_hr_07a_econtract_import_pack*.py``. WF-HR-07 (one CBNV per run, L3 eContract / Inside
writes after approvals) is held with ``deploy: false``; its 1.0.0 pack is frozen in
``fixtures/packs`` for the token-strategy tests (``_legacy_hr_h5_pack.py``).

Pinned (red when the property is broken):
  * the finished pack is the generator draft + the authoring overlay + the fragment
    (finished IN-PROCESS for this stem only) and lints clean but for the RAI record A signs;
  * both generated workflows stay in the draft and are held by the overlay; WF-HR-06's
    survey step stays 'cần skill mới' (chờ sub-system khảo sát của AgentOS); the deployed
    workflow is the fragment, verbatim, in ``long_chau`` only.
"""
from __future__ import annotations

import json
import sys

import pytest

from services.tests._golden_fake_engine import PACKS, ROOT

PACK_ID = "hr-h5-labor-contract-review"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
OVERLAY = PACKS / "authoring" / PACK_FILE
WF = "wf_hr_07a"
FRAGMENT = PACKS / "authoring" / "fragments" / f"{WF}.json"
HELD = ("wf_hr_06", "wf_hr_07")  # generated from the workbook, not deployed
TEMPLATES = ROOT.parents[1] / "tmp"  # the use-case workbooks live outside the repo (B's files)

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


# ── offline ──────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not (TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx").exists(),
                    reason="use-case workbooks are B's files outside the repo")
def test_the_finished_pack_is_this_stem_s_draft_plus_its_overlay():
    """In-process ``--finish`` of THIS stem only (other workers' overlays are not read)."""
    import pack_from_template as P
    from _pack_from_template_build import _level, build_all, dump, load_library
    from _pack_from_template_finish import check_markers, finish, widen_contracts
    from _pack_from_template_source import CATALOG, CONFIG, load_config, read_templates

    templates = {"ams": TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx",
                 "hr": TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"}
    library = load_library(P.PACK_DIR)
    packs, _ = build_all(read_templates(templates, load_config(CONFIG)), library,
                         load_config(CONFIG))
    assert dump(packs[PACK_ID]) == DRAFT.read_text(encoding="utf-8")
    overlay = json.loads((P.AUTHORING_DIR / PACK_FILE).read_text(encoding="utf-8"))
    done = {PACK_ID: finish(packs[PACK_ID], overlay, library,
                            lambda s, t: _level(CATALOG.TOOL_LEVEL[(s, t)]), PACK_ID)}
    widen_contracts(done)
    check_markers(done)
    # S3i-gen: the cross-pack finish (derived dispatcher targets + widened contracts)
    from services.tests._dwf_finish_support import finished_text

    assert finished_text(PACK_ID) == (PACKS / PACK_FILE).read_text(encoding="utf-8")


def test_the_pack_lints_clean_but_for_the_rai_record_a_signs():
    """A signed the RAI record for 1.5.0 (2026-11-15); pack 1.6.0 (spec hr-07-fptshop: + the FPT
    Shop workflow and server ict-hr-profile) waits for A's signature (T-7) — only [rai] may be
    found."""
    import pack_lint
    from _pack_lint_context import build_context

    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert {f.check for f in found} <= {"rai"}, [(f.check, f.message) for f in found]


def test_the_generated_workflows_are_held_and_the_fragment_is_deployed_verbatim():
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))
    assert [w["id"] for w in draft["workflows"]] == list(HELD)
    assert overlay["workflows"] == {wf_id: {"deploy": False} for wf_id in HELD}
    # + HR-07b (T-9), + HR-07a FPT Shop (spec hr-07-fptshop)
    deployed = [WF, "wf_hr_07b", "wf_hr_07a_fptshop"]
    assert overlay["include_workflows"] == deployed
    pack = _pack()
    assert [w["id"] for w in pack["workflows"]] == deployed
    assert pack["intent_labels"] == [f"workflow:{w}" for w in deployed]
    fragment = json.loads(FRAGMENT.read_text(encoding="utf-8"))
    assert _wf(pack, WF) == fragment["workflow"]  # the finish adds nothing
    assert fragment["tenants"] == ["long_chau"]
    # Long Châu 07a stays long_chau only; the FPT Shop 07a fptshop only; 07b both (B 2026-11-30)
    # AD-24 (B 2026-12-03): 07b test recipients are per tenant (deployment.tenant_params)
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"],
                                  "workflow_tenants": {WF: ["long_chau"],
                                                       "wf_hr_07a_fptshop": ["fptshop"]},
                                  "tenant_params": {
                                      "fptshop": {"hr07b_test_recipient":
                                                  "thaodt70@fpt.com, duyenltk5@fpt.com"},
                                      "long_chau": {"hr07b_test_recipient":
                                                    "huynh56@fpt.com, hoant195@fpt.com"}}}
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    # #3297: declared for WF-HR-17, which is written on the Portal against this pack. The
    # sending outlives the runner's token, and Inside may take 25 s to confirm one file.
    assert set(servers) == {"lc-hr-profile", "ict-hr-profile", "lc-employee-file-write"}
    files = servers["lc-employee-file-write"]
    assert (files["token_strategy"], files["delegation_level"]) == ("approver_sso", "L3")
    assert files["timeout_s"] >= 30
    assert "TODO_" not in json.dumps(pack, ensure_ascii=False)


def test_the_360_review_stays_held_on_the_agentos_survey_sub_system():
    """WF-HR-06 step 8 'Thu kết quả survey' has no tool (B 2026-10-25: survey = a future
    AgentOS sub-system). The generator makes it a PERSON step carrying that reason, so the
    structure installs; the workflow stays undeployed."""
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    survey = {s["id"]: s for s in _wf(draft, "wf_hr_06")["definition"]["steps"]}[
        "s08_human_task"]
    assert survey["type"] == "approval" and "skill_ref" not in survey
    assert "chờ sub-system khảo sát của AgentOS" in survey["degrade_when_skipped"]["reason"]
    cfg = json.loads((ROOT / "scripts" / "_pack_from_template_config.json").read_text("utf-8"))
    assert "khảo sát của AgentOS" in cfg["platform_rows"]["pending_channels"]["survey-tool"]
    assert "wf_hr_06" not in {w["id"] for w in _pack()["workflows"]}
