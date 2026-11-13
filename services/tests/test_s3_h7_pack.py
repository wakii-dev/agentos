"""Factory Stage 3 H7 "Hỗ trợ CBNV" pack (WF-HR-10 giấy khai sinh, WF-HR-11 noti EHO).

Pinned (red when the property is broken):
  * the finished pack is the generator draft + the authoring overlay (stem-scoped check —
    eight other workers are authored in parallel), lints clean (RAI record signed) and
    differs from the draft ONLY in author data;
  * HR is an HO shared service: one pack, both tenants, approvals on a realm HR role;
  * WF-HR-05 is NOT a workflow (B, OQ-WLhr-2 — answered on kb_chat): no workflow, no label;
  * children's data (WF-HR-10) is minimised: compare + import on the child's name and birth
    date only, the message carries no child data, import only after the approval and only
    for a matched certificate; both workflows stay ``tested`` with the reason stated;
  * every L3 write sits behind an hr.approver approval;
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

STEM = PACK_ID = "hr-h7-employee-support"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
WORKFLOWS = ("wf_hr_10", "wf_hr_11")
TENANTS = ("fptshop", "long_chau")
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}
TEMPLATES = ROOT.parents[1] / "tmp"  # the use-case workbooks live outside the repo (B's files)
HR_TEMPLATE = TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"
AMS_TEMPLATE = TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx"

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_pack(), wf_id)["definition"]["steps"]}


# ── offline ──────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not (HR_TEMPLATE.exists() and AMS_TEMPLATE.exists()),
                    reason="use-case workbooks are B's files outside the repo")
def test_the_finished_pack_and_draft_are_reproducible_from_the_generator():
    """Stem-scoped twin of ``pack_from_template.py --check``: this worker's draft and
    finished pack are byte-identical to draft + overlay (other overlays are in progress)."""
    import pack_from_template as gen
    from _pack_from_template_build import _level, build_all, dump, load_library
    from _pack_from_template_finish import check_markers, finish, widen_contracts
    from _pack_from_template_source import CATALOG, load_config, read_templates

    cfg = load_config(gen.CONFIG)
    library = load_library(gen.PACK_DIR)
    packs, _ = build_all(read_templates({"ams": AMS_TEMPLATE, "hr": HR_TEMPLATE}, cfg),
                         library, cfg)
    overlay = json.loads((gen.AUTHORING_DIR / PACK_FILE).read_text(encoding="utf-8"))
    done = {STEM: finish(packs[STEM], overlay, library,
                         lambda s, t: _level(CATALOG.TOOL_LEVEL[(s, t)]), STEM)}
    widen_contracts(done)
    check_markers(done)
    assert DRAFT.read_text(encoding="utf-8") == dump(packs[STEM])
    # S3i-gen: the cross-pack finish (derived dispatcher targets + widened contracts)
    from services.tests._dwf_finish_support import finished_text

    assert finished_text(STEM) == (PACKS / PACK_FILE).read_text(encoding="utf-8")


def test_the_pack_lints_clean_with_its_signed_rai_record():
    import pack_lint
    from _pack_lint_context import build_context

    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [f.check for f in found] == []
    rai = json.loads((ROOT / "docs/governance/rai" / PACK_FILE).read_text(encoding="utf-8"))
    assert rai["signed_by"]["sub"] == "khoipd" and rai["signed_at"] == "2026-10-25"
    assert rai["data_classes"] == {w["id"]: w["data_classes"] for w in _pack()["workflows"]}


@pytest.mark.parametrize("wf_id", WORKFLOWS)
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


def test_hr_is_shared_by_both_tenants_and_approved_by_a_realm_hr_role():
    pack = _pack()
    assert pack["deployment"]["kind"] == "ho_shared"
    assert pack["deployment"]["tenants"] == list(TENANTS)
    assert set(pack["deployment"]["tenant_params"]) == set(TENANTS)
    roles = set().union(*realm_roles().values())
    for wf_id in WORKFLOWS:
        approvals = [s for s in _steps(wf_id).values() if s["type"] == "approval"]
        assert approvals and {s["approver_role"] for s in approvals} == {"hr.approver"}
    assert "hr.approver" in roles


def test_hr_05_is_not_a_workflow_of_this_pack():
    """B, OQ-WLhr-2: reset pass / Authen is answered on kb_chat — no step, no label."""
    pack = _pack()
    assert {w["id"] for w in pack["workflows"]} == set(WORKFLOWS)
    assert not [lb for lb in pack["intent_labels"] if "wf_hr_05" in lb]
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    assert "wf_hr_05" not in {w["id"] for w in draft["workflows"]}


def test_hr_10_publishes_and_hr_11_stays_tested_on_the_eho_format():
    """S3i-gen: WF-HR-10 reads the certificate itself (generated document parts) ⇒
    published; WF-HR-11 gets the generated content FILE but EHO's import format is unknown."""
    pack = _pack()
    assert {w["id"]: w["status"] for w in pack["workflows"]} == {
        "wf_hr_10": "published", "wf_hr_11": "tested"}
    note = " ".join(pack["_comment"])
    assert "document_ocr_fields" in note and "EHO" in note
    assert _steps("wf_hr_11")["s04a_dataset_sink"]["skill_ref"]["skill_id"] == "table_report_file"
    s04 = _steps("wf_hr_11")["s04b_upload_content"]
    assert s04["guard"] == "eho_content_ref and eho_audience_ref"
    assert "định dạng nạp EHO" in s04["degrade_when_skipped"]["reason"]


CHILD_FIELDS = {"full_name", "birth_date"}


def test_children_data_is_minimised():
    wf = _wf(_pack(), "wf_hr_10")
    assert "children_data" in wf["data_classes"]
    steps = _steps("wf_hr_10")
    compare = steps["s02b_compare"]
    assert compare["params"]["keys"] == ["full_name", "birth_date"]
    assert compare["params"]["compare_fields"] == []
    assert set(compare["inputs"]["left"][0]) == CHILD_FIELDS
    [record] = steps["s06_import_dependents"]["params"]["records"]
    assert set(record) == CHILD_FIELDS  # no parent names, no relation, nothing else
    text = steps["s04_send_employee_message"]["params"]["text"]
    assert "${" not in text.replace("${campaign}", "")  # the message carries no child data
    # S3i-gen: the certificate is read, not typed — the OCR asks for exactly two fields
    assert not [i for i in wf["definition"]["inputs"] if i["name"] == "certificate"]
    ocr = steps["s01c_extractor"]["params"]
    assert {f["name"] for f in ocr["fields"]} == set(ocr["required_fields"]) == CHILD_FIELDS


def test_the_import_waits_for_hr_and_a_matched_certificate():
    steps = _steps("wf_hr_10")
    imp = steps["s06_import_dependents"]
    # S3i-gen: approval → message to the CBNV (after the decision) → import
    assert imp["depends_on"] == ["s04_send_employee_message"]
    assert steps["s04_send_employee_message"]["depends_on"] == ["s05_approval"]
    assert imp["guard"] == "s02b_compare.reconciled.0._match == 'match'"
    assert imp["degrade_when_skipped"]["reason"]


def test_every_l3_write_sits_behind_an_hr_approval():
    from tools.mcp_mock import load_fixture

    for wf_id in WORKFLOWS:
        compiled = compiled_definition(_pack(), wf_id)
        seen_approval = False
        for step in compiled["steps"]:
            if step["type"] == "approval":
                seen_approval = True
            if step.get("activity") != "mcp_call":
                continue
            inputs = step["inputs"]
            tools = {t["name"]: t for t in load_fixture(inputs["server"])["tools"]}
            if tools[inputs["tool"]]["delegation_level"] == "L3":
                assert seen_approval, (wf_id, step["id"])


def test_only_the_certificate_reading_calls_a_model():
    """S3i-gen: WF-HR-10's certificate reading (read_ref + extract) is the ONLY model use —
    on self-hosted tiers only (GOV2 guard at publish); WF-HR-11's merge stays deterministic."""
    from services.runtime.ai.llm_data_class_guard import LLM_OPS

    for wf_id in WORKFLOWS:
        users = []
        for step in compiled_definition(_pack(), wf_id)["steps"]:
            spec = (step.get("config") or {}).get("skill_spec") or {}
            if {op.get("kind") for op in spec.get("operations") or []} & set(LLM_OPS):
                users.append(step["id"])
        assert users == (["s01b_extractor", "s01c_extractor"] if wf_id == "wf_hr_10" else [])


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
    """The publish GATE (the pack itself requests ``tested``): refused without
    credentials, published once the owner binds them."""
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-long-chill", "library-inside", "library-reconcile",
                       "library-report", "library-table", "library-eho", "library-text"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path (both tenants)
    expected = {"wf_hr_10": 4, "wf_hr_11": 1}  # list_uploads, get/import dependents, message
    for tenant in TENANTS:
        set_header_names(pg_conn, tenant, ["long-chill", "inside", "eho"])
        for wf in WORKFLOWS:
            wf_id = f"{wf}.{tenant}"
            row = workflow_row(pg_conn, wf_id)
            assert row["status"] == "tested" and row["tenant_id"] == tenant
            with pytest.raises(PublishRefused) as exc:
                publish(pg_conn, wf_id, tenant, owner)
            pg_conn.rollback()
            assert exc.value.reason == "mcp_credential"
            assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                          owner=owner) == expected[wf]
            publish(pg_conn, wf_id, tenant, owner)
            assert workflow_row(pg_conn, wf_id)["status"] == "published"
