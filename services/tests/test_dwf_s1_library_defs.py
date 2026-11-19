"""Factory Stage 1 (AMS pilot) — the shared definitions the pilot workflows were missing.

Pilot (B 2026-10-23/24): W1 WF-W1-01..04 · W3 INC-01.1, INC-05.1, INC-13.1, INC-16.1,
INC-16.2 · W6 SR-09.1 · W7 SR-06.1, SR-07.1. Every "cần skill mới" / "một phần" step of
those workflows gets a GENERIC library definition (rules §3.2: no use-case name in an id;
one definition per capability, the variation is a usage parameter):

* **MCP** (9) — ``mcp_<family>_<tool>``, trialled on the generic MCP mock (the contract
  the real server honours) exactly like T-0c;
* **generic** (7) — rule check summary, grounded field extraction, text draft (the ONE
  LLM path: redaction, cost guard, audit; a trial never calls a model), table lookup,
  column derivation, workflow handoff. Each is trialled on its shipped contract case
  (``packs/trials/<pack>.json``) through the same binder + interpreter a workflow uses.

Lifecycle (PG): install as the maintainer → maintainer CLI ``trial`` (→ ``mark_tested``)
→ maintainer review publishes, in BOTH tenants, same ``definition_hash``.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from services.runtime.skills.contract_trial import ContractTrialError, bind_usage, trial
from services.runtime.skills.contract_trial_cases import case_for, case_trial
from services.runtime.skills.versioning import definition_hash, gate_signature
from services.runtime.workforce_seed import load_pack, seed_worker_pack
from services.runtime.workforce_seed.skill_library import (
    LibraryError, library_row_id, resolve_step,
)

ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
DRAFT_DIR = PACK_DIR / "drafts"
TENANTS = ("fptshop", "long_chau")
MAINTAINER = "maint.sub-s1"

#: pack → the Stage 1 definitions it ships (extended T-0c packs keep their own entries).
S1_DEFS = {
    "library-jira-confluence": ("mcp_jira_confluence_jira_search",
                                "mcp_jira_confluence_jira_list_project_fields",
                                "mcp_jira_confluence_jira_update_issue",
                                "mcp_jira_confluence_jira_transition",
                                "mcp_jira_confluence_jira_create_issue"),
    "library-fund-report": ("mcp_fund_report_get_daily_fund_compare",),
    "library-bravo": ("mcp_bravo_list_receipt_vouchers",),
    "library-iam": ("mcp_iam_get_user_permissions", "mcp_iam_grant_permission"),
    "library-rules": ("rule_check_summary",),
    "library-text": ("document_field_extract", "text_draft"),
    "library-table": ("table_lookup", "column_derive"),
    "library-workflow": ("workflow_handoff",),
}
S1_IDS = tuple(i for ids in S1_DEFS.values() for i in ids)
T0C_PACKS = ("library-data-warehouse", "library-fund-report", "library-jira-confluence",
             "library-mail", "library-promotion", "library-ptt-notify", "library-rsa",
             "library-rules", "library-ssc")

#: the inventory key(s) each generic definition answers (template → pack generator, T-2).
GENERIC_KEYS = {
    "rule_check_summary": ["evaluator:kiểm đủ thông tin"],
    "document_field_extract": ["detect:nhận diện use case"],
    "text_draft": ["narrative:soạn phản hồi cho", "narrative:tóm tắt yêu cầu"],
    "table_lookup": ["mapping:gắn", "mapping:gắn monitor, chuỗi, label", "mapping:ánh xạ pl /"],
    "column_derive": ["transform:tính due date theo"],
    "workflow_handoff": ["action:chuyển sang workflow use"],
}
PILOT = {"ams-w1-ticket-coordination": None,
         # #2293: INC-13.1 left the W3 draft (hand-written W2 fragment)
         "ams-w3-finance-reconciliation": ("INC-01.1", "INC-05.1", "INC-16.1", "INC-16.2"),
         "ams-w6-access-config-admin": ("SR-09.1",),
         "ams-w7-data-export": ("SR-06.1", "SR-07.1")}
#: declared exceptions: keys no library definition serves. ``notify`` is the platform
#: ``notify_send`` ACTIVITY (skill_types.activity_graph) — the generator must emit it as a
#: native step (integration request, handoff stage-1a).
PILOT_EXCEPTIONS = {"notify:fpt-chat"}


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def entry(skill_id: str) -> dict:
    for pack_id, ids in S1_DEFS.items():
        if skill_id in ids:
            return next(e for e in load_pack(pack_id)["skills"] if e["skill_id"] == skill_id)
    raise KeyError(skill_id)


def _latest(skill_id: str) -> str:
    """Newest shipped version of a definition (packs may carry several)."""
    from services.runtime.skills.versioning import latest_semver

    for pack_id, ids in S1_DEFS.items():
        if skill_id in ids:
            return latest_semver([e["version"] for e in load_pack(pack_id)["skills"]
                                  if e["skill_id"] == skill_id])
    raise KeyError(skill_id)


# ── offline: shape + keys ────────────────────────────────────────────────────


#: Library packs added after Stage 1 (factory S1c-data: the keyed comparison, G-2).
S1C_PACKS = ("library-reconcile",)
#: Library packs added by factory Stage 2 (S2a HR quick wins: test_s2a_library_defs.py).
S2A_PACKS = ("library-inside", "library-payroll", "library-report")
#: Library packs added by factory S2c (the CBNV message on Long Chill).
S2C_PACKS = ("library-long-chill",)


#: Library packs added by factory Wave L (one per server + the generic HR pack), per slice:
#: WL-config, WL-orders, WL-hr (handoffs digital-worker-factory-wave-l-*.md).
WL_CONFIG_PACKS = ("library-cms", "library-doc-library", "library-dsms", "library-epayment",
                   "library-mrp", "library-outside", "library-uservices")
WL_ORDERS_PACKS = ("library-ar", "library-omni", "library-outbound-fsell", "library-pim",
                   "library-pos")
WL_HR_PACKS = ("library-bapp", "library-econtract", "library-eho", "library-hr",
               "library-sharepoint", "library-survey-tool")
WAVE_L_PACKS = WL_CONFIG_PACKS + WL_ORDERS_PACKS + WL_HR_PACKS


def test_the_library_directory_includes_t0c_stage1_and_wave_l():
    """Every shipped stage keeps its packs (a later wave may add more: ⊇, not ==)."""
    shipped = {p.stem for p in PACK_DIR.glob("library-*.json")}
    expected = (set(T0C_PACKS) | set(S1_DEFS) | set(S1C_PACKS) | set(S2A_PACKS)
                | set(S2C_PACKS) | set(WAVE_L_PACKS))
    assert len(WAVE_L_PACKS) == len(set(WAVE_L_PACKS)) == 18
    assert expected <= shipped, sorted(expected - shipped)


def test_every_stage1_definition_is_generic_and_declares_its_keys():
    for skill_id in S1_IDS:
        e = entry(skill_id)
        prov = e["spec"]["provenance"]
        keys = prov.get("library_keys") or [prov["library_key"]]
        assert prov["library_key"] == keys[0]
        if e.get("mcp_server"):
            family = "rsa" if e["mcp_server"].startswith("rsa") else e["mcp_server"]
            assert keys == [f"mcp:{family}.{e['tools'][0]}"]
            assert skill_id == "mcp_" + family.replace("-", "_") + "_" + e["tools"][0]
            assert e["credential"] == "required"
        else:
            assert keys == GENERIC_KEYS[skill_id], skill_id
            assert e["credential"] == "none" and case_for(e) is not None
        assert "owner" not in e  # the installing maintainer owns the row


@pytest.mark.parametrize("skill_id", [i for i in S1_IDS if i.startswith("mcp_")])
def test_mcp_definition_contract_on_the_mock(mock, skill_id):
    e = entry(skill_id)
    assert trial(mock, e) == gate_signature(e["spec"])


@pytest.mark.parametrize("skill_id", sorted(GENERIC_KEYS))
def test_generic_definition_passes_its_contract_case(mock, skill_id):
    e = entry(skill_id)
    assert trial(mock, e) == gate_signature(e["spec"])


# ── offline: the case trial is a real gate (fail-loud) ──────────────────────


def test_a_definition_that_drifts_from_its_case_fails():
    e = copy.deepcopy(entry("table_lookup"))
    e["spec"]["operations"][0]["params"]["join_how"] = "inner"  # would drop unmatched rows
    with pytest.raises(ContractTrialError, match="rows_mapped"):
        case_trial(e, case_for(entry("table_lookup")))


def test_a_case_expectation_the_definition_does_not_meet_fails():
    case = copy.deepcopy(case_for(entry("rule_check_summary")))
    case["expect"]["verdict"]["blocked"] = 0
    with pytest.raises(ContractTrialError, match="verdict"):
        case_trial(entry("rule_check_summary"), case)


def test_a_malformed_usage_must_be_refused_at_bind():
    case = copy.deepcopy(case_for(entry("table_lookup")))
    case["refuse"] = [{"params": {"left_on": ["k"], "right_on": ["k"]}, "match": "x"}]
    with pytest.raises(ContractTrialError, match="was accepted"):
        case_trial(entry("table_lookup"), case)


def test_an_llm_op_in_a_trial_runs_on_the_mock_only():
    """The trial records the LLM op as simulated; a case that does not expect it fails."""
    case = copy.deepcopy(case_for(entry("text_draft")))
    case["simulated"] = []
    with pytest.raises(ContractTrialError, match="never call a model"):
        case_trial(entry("text_draft"), case)


def test_a_text_draft_without_its_grounding_data_fails_loud():
    case = copy.deepcopy(case_for(entry("text_draft")))
    case["inputs"] = {}
    with pytest.raises(Exception, match="context"):
        case_trial(entry("text_draft"), case)


def test_a_non_mcp_definition_without_a_case_is_not_trialled_green(mock):
    e = copy.deepcopy(entry("column_derive"))
    e["version"] = "9.9.9"  # no shipped case for this version
    with pytest.raises((ContractTrialError, LibraryError)):
        trial(mock, e)


def test_the_extraction_never_returns_an_unquoted_value():
    """Grounding is the extract op's own validator: a value without its verbatim quote in
    the source is demoted to null (anti-hallucination, rules §8.6)."""
    from services.runtime.ai.eval.extraction_validation import validate_extraction_result

    fields = bind_usage(entry("document_field_extract"), case_for(
        entry("document_field_extract"))["params"])["operations"][0]["params"]["fields"]
    source = "Ticket mẫu: đơn ORD-MOCK-0001 thiếu phiếu thu."
    raw = {"data": {"use_case": "INC-99", "order_code": "ORD-MOCK-0001"},
           "evidence": {"use_case": {"source_span": {"quote": "use case INC-99"}},
                        "order_code": {"source_span": {"quote": "đơn ORD-MOCK-0001 thiếu "
                                                                 "phiếu thu"}}}}
    from services.runtime.ai.extraction_contract import validate_field_config
    from services.api.config import settings

    out = validate_extraction_result(source, raw, validate_field_config(fields, limits=settings))
    assert out["data"]["use_case"] is None
    assert out["data"]["order_code"] == "ORD-MOCK-0001"


# ── pilot mapping (checked-in drafts, regenerated by scripts/pack_from_template.py) ──


def _pilot_steps():
    for pack_id, wfs in PILOT.items():
        doc = json.loads((DRAFT_DIR / f"{pack_id}.json").read_text(encoding="utf-8"))
        for wf in doc["workflows"]:
            code = wf["source_ref"].rsplit(":", 1)[1]
            if wfs is None or code in wfs:
                yield code, wf["definition"]["steps"]


def test_the_pilot_workflows_need_no_new_definition():
    seen, new = set(), []
    for code, steps in _pilot_steps():
        seen.add(code)
        for s in steps:
            todo = (s.get("params") or {}).get("TODO_NEW_SKILL")
            if todo and not set(todo["definition_keys"]) <= PILOT_EXCEPTIONS:
                new.append((code, s["id"], todo["definition_keys"]))
    assert len(seen) == 11 and new == []


def test_every_key_a_partial_pilot_step_still_needs_has_a_definition():
    """A partial step (several MCP tools in one template row) must be split by its author
    (an MCP skill has exactly ONE op — ai.mcp_step.compile_mcp_step); each part exists."""
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_from_template_build import load_library

    have = {k for d in load_library(PACK_DIR) for k in d.keys}
    note = re.compile(r"^bước còn dùng (.+) — ")
    missing = []
    for code, steps in _pilot_steps():
        for s in steps:
            m = note.match(str((s.get("params") or {}).get("TODO_AUTHOR") or ""))
            if m:
                missing += [(code, k) for k in m.group(1).split(", ") if k not in have]
    assert missing == []


# ── install → maintainer CLI trial → mark_tested → publish, both tenants (PG) ──


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    return pg_store


def _rows(store) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(
            conn, "SELECT s.id, s.status, s.visibility, s.owner_sub, v.version, "
                  "v.definition_hash, v.gate_signature, cv.version AS current "
                  "FROM skills s JOIN skill_versions v ON v.skill_id = s.id "
                  "LEFT JOIN skill_versions cv ON cv.id = s.current_version_id "
                  "WHERE s.id = ANY(%s) ORDER BY s.id",
            ([library_row_id(i, t) for i in S1_IDS for t in TENANTS],))]


def test_stage1_definitions_are_trialled_and_published_in_both_tenants(db):
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    for pack_id in S1_DEFS:
        seed_worker_pack(db, pack_id, owner_sub=MAINTAINER)
    assert {r["status"] for r in _rows(db)} == {"draft"}
    for pack_id in S1_DEFS:
        assert maintainer_cli(["trial", "--pack", pack_id, "--maintainer-sub", MAINTAINER]) == 0
    assert {r["status"] for r in _rows(db)} == {"tested"}
    for pack_id in S1_DEFS:
        seed_worker_pack(db, pack_id, maintainer_sub=MAINTAINER)
    # Stage 1 pins 1.0.0; a definition may have shipped a newer compatible version since
    # (S1c I-1: jira_create_issue@1.1.0, optional labels) — then that one is current.
    rows = [r for r in _rows(db) if r["version"] == "1.0.0"]
    assert len(rows) == len(S1_IDS) * len(TENANTS)
    assert {(r["status"], r["visibility"], r["owner_sub"]) for r in rows} == \
        {("published", "ho", MAINTAINER)}
    assert {(r["id"].rsplit(".", 1)[0], r["current"]) for r in rows} == \
        {(i, _latest(i)) for i in S1_IDS}
    by_id: dict[str, set] = {}
    for r in rows:
        by_id.setdefault(r["id"].rsplit(".", 1)[0], set()).add(r["definition_hash"])
    assert {k: v for k, v in by_id.items()} == \
        {i: {definition_hash(entry(i)["spec"])} for i in S1_IDS}

    def usage(skill_id: str, params: dict) -> dict:
        return {"id": "use", "type": "ai_generated", "depends_on": [],
                "skill_ref": {"skill_id": skill_id, "version": "1.0.0"}, "params": params}

    with db._conn() as conn:
        step, ref, status = resolve_step(db, conn, usage(
            "table_lookup", {"left_on": ["decision"], "right_on": ["code"]}), "long_chau")
        mcp_step, _, _ = resolve_step(db, conn, usage(
            "mcp_iam_grant_permission",
            {"username": "${user}", "role": "${role}", "scope": "${scope}"}), "fptshop")
        with pytest.raises(LibraryError, match="params/left_on"):
            resolve_step(db, conn, usage("table_lookup",
                                         {"left_on": "decision", "right_on": ["code"]}),
                         "fptshop")
    assert status == "published" and ref["ref"] == "table_lookup@1.0.0"
    assert step["config"]["skill_spec"]["operations"][0]["params"]["left_on"] == ["decision"]
    assert mcp_step["config"]["skill_spec"]["operations"][0]["kind"] == "tool_call"
