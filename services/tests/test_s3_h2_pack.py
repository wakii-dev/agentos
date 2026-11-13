"""Factory Stage 3 H2 "Sàng lọc ứng viên" pack (WF-HR-04, HIGH RISK — EU AI Act Annex III).

Pinned (red when the property is broken):
  * the finished pack is the generator draft + the authoring overlay (H2 only, in-process —
    other stems are mid-flight), lints with 0 findings (the signed RAI record clears L3),
    and differs from the draft ONLY in author data;
  * decision support only: the scorer has no decision column, every shortlist is approved
    by a realm HR role, the pack has no MCP / write tool, and the monitoring group column
    is never an evidence column (the scorer cannot see it);
  * the RAI record is signed by khoipd 2026-10-25, NO waiver, and states the Annex III
    class, human oversight, the bias metric + 0.8 threshold, retention and the notice gap;
  * PG: installs in both tenants as ``tested``; publish is refused while an LLM tier is
    not self-hosted (personal data), then publishes on self-hosted tiers.
"""
from __future__ import annotations

import json
import sys

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, install_libraries, publish, realm_roles, seed_cli, workflow_row,
)

PACK_ID = "hr-h2-candidate-screening"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
TENANTS = ("fptshop", "long_chau")
AUTHOR_KEYS = {"params", "config", "approver_role", "guard", "degrade_when_skipped",
               "inputs", "for_each"}
TEMPLATES = ROOT.parents[1] / "tmp"
RAI = ROOT / "docs" / "governance" / "rai" / PACK_FILE
GROUP = "nhom_do_luong"

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in (pack or _pack())["workflows"][0]["definition"]["steps"]}


# ── offline ──────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not (TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx").exists(),
                    reason="use-case workbooks are B's files outside the repo")
def test_the_finished_pack_and_draft_are_reproducible_from_the_generator():
    import pack_from_template as cli
    from _pack_from_template_build import _level
    from _pack_from_template_finish import check_markers, finish
    from _pack_from_template_source import CATALOG

    templates = {"ams": TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx",
                 "hr": TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"}
    files = cli.generate(templates)
    assert files[DRAFT] == DRAFT.read_text(encoding="utf-8")
    assert files[cli.REPORT] == cli.REPORT.read_text(encoding="utf-8")
    draft = json.loads(files[DRAFT])
    overlay = json.loads((cli.AUTHORING_DIR / PACK_FILE).read_text(encoding="utf-8"))
    done = finish(draft, overlay, cli.load_library(cli.PACK_DIR),
                  lambda s, t: _level(CATALOG.TOOL_LEVEL[(s, t)]), PACK_ID)
    check_markers({PACK_ID: done})
    from _pack_from_template_build import dump

    # S3i-gen: the cross-pack finish (derived dispatcher targets + widened contracts)
    from services.tests._dwf_finish_support import finished_text

    assert finished_text(PACK_ID) == (PACKS / PACK_FILE).read_text(encoding="utf-8")


def test_the_pack_lints_with_zero_findings():
    import pack_lint
    from _pack_lint_context import build_context

    assert pack_lint.main([str(PACKS / PACK_FILE)]) == 0
    assert pack_lint.lint_pack(_pack(), build_context()) == []


def test_only_author_data_differs_from_the_generator_draft():
    src = _steps(json.loads(DRAFT.read_text(encoding="utf-8")))
    got = _steps()
    assert list(got) == list(src)
    for sid, step in got.items():
        assert {k: v for k, v in step.items() if k not in AUTHOR_KEYS} == \
            {k: v for k, v in src[sid].items() if k not in AUTHOR_KEYS}, sid
    assert "TODO_" not in json.dumps(_pack(), ensure_ascii=False)


def test_hr_is_shared_by_both_tenants_and_every_shortlist_needs_a_realm_hr_approval():
    pack = _pack()
    assert pack["deployment"]["kind"] == "ho_shared"
    assert pack["deployment"]["tenants"] == list(TENANTS)
    [wf] = pack["workflows"]
    assert wf["status"] == "tested"  # not published until pool + DPIA + notice (RAI)
    assert wf["data_classes"] == ["candidate_cv"]
    steps = _steps()
    approval = steps["s05_approval"]
    assert approval["type"] == "approval" and approval["approver_role"] == "hr.approver"
    assert approval["approver_role"] in set().union(*realm_roles().values())
    assert approval["guard"] == "True"  # never auto-skipped
    assert list(steps)[-1] == "s05_approval"  # nothing after the human decision


def test_decision_support_only_no_tool_no_reject_column_no_sensitive_evidence():
    from _pack_lint_sensitive import _hits, load_rules

    pack = _pack()
    assert pack["mcp_servers"] == []
    lib = json.loads((PACKS / "library-hr.json").read_text(encoding="utf-8"))
    scorer = _steps()["s03b_evaluator"]
    entry = next(e for e in lib["skills"]
                 if (e["skill_id"], e["version"]) == ("criteria_evidence_score", "1.0.1"))
    text = json.dumps(entry["spec"]["operations"], ensure_ascii=False)
    assert '"join_how": "left"' in text  # every candidate stays
    assert not any(w in text for w in ("reject", "decision", "cut_off", "loai"))
    evidence = scorer["params"]["evidence_columns"]
    assert GROUP not in evidence and scorer["params"]["candidate_key"] in evidence
    _, attributes = load_rules()
    for value in [*evidence, *(json.dumps(c, ensure_ascii=False)
                               for c in scorer["params"]["criteria"])]:
        assert _hits(value, attributes) == [], value
    disparity = _steps()["s03e_disparity"]
    assert disparity["params"] == {"group_column": GROUP, "outcome_column": "dat_moi_tieu_chi"}
    assert "threshold" not in json.dumps(disparity)  # 0.8 lives in the definition


def test_the_shortlist_file_is_withheld_when_a_group_falls_below_four_fifths():
    report = _steps()["s04_report"]
    assert report["guard"] == "not s03e_disparity.adverse_impact.0.check_id"
    assert "4/5" in report["degrade_when_skipped"]["reason"]
    assert report["inputs"] == {"rows": "${s03b_evaluator.scores}"}


def test_the_rai_record_is_signed_without_waiver_and_states_the_high_risk_controls():
    rec = json.loads(RAI.read_text(encoding="utf-8"))
    assert (rec["signed_by"]["sub"], rec["signed_at"]) == ("khoipd", "2026-10-25")
    assert rec["pack_version"] == _pack()["pack_version"] and rec["effective_level"] == "L3"
    assert rec["waiver"] is None and "waiver_adr" not in rec
    assert "Annex III" in rec["risk_classification"]["eu_ai_act"]
    assert "s05_approval" in rec["human_oversight"]["mechanism"]
    assert rec["bias_measurement"]["threshold"] == 0.8
    assert "group_pass_rate" in rec["bias_measurement"]["metric"]
    assert "30 days" in rec["logging_retention"]["retention"]
    assert rec["candidate_notice"]["status"].startswith("DATA GAP")
    assert set(rec["items"].values()) == {True}


# ── PG: install → publish refused (LLM tier not self-hosted) → self-hosted → published ──


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    return pg_store


def test_installs_in_both_tenants_and_publishes_only_on_self_hosted_tiers(
        db, pg_conn, monkeypatch, request):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-hr", "library-text", "library-table", "library-report"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path (both tenants)
    for tier in ("STANDARD", "VISION", "LIGHT", "HEAVY", "DECISION"):  # an external tier
        monkeypatch.setenv(f"LLM_PROVIDER_{tier}", "anthropic")
    for tenant in TENANTS:
        wf_id = f"wf_hr_04.{tenant}"
        assert workflow_row(pg_conn, wf_id)["status"] == "tested"
        with pytest.raises(PublishRefused) as exc:
            publish(pg_conn, wf_id, tenant, owner)
        pg_conn.rollback()
        assert exc.value.reason == "llm_data_class"
    request.getfixturevalue("self_hosted_llm")
    for tenant in TENANTS:
        wf_id = f"wf_hr_04.{tenant}"
        publish(pg_conn, wf_id, tenant, owner)
        row = workflow_row(pg_conn, wf_id)
        assert row["status"] == "published" and row["tenant_id"] == tenant
        ids = [s["id"] for s in row["version_def"]["steps"]]
        assert ids.index("s03e_disparity") < ids.index("s04_report") < ids.index("s05_approval")

