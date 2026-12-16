"""Factory Wave L, HR family (H1/H2/H5/H7/H8) — the shared definitions the HR drafts lacked.

HR is an HO shared service ⇒ every definition installs in BOTH tenants. Generic only
(rules §3.2: no use-case or domain word in a skill_id):

* **MCP** (15) — ``mcp_<family>_<tool>`` on SharePoint, Bapp, Inside (+6), eContract,
  EHO, Long Chill (+1) and the PLANNED generic survey contract; trialled on the mock;
  writes are L3 ``tool_call`` (catalog-gated: an approval of the same workflow first);
* **generic** (9, ``library-hr``) — deterministic, no model ("không để LLM tính"):
  contact normalisation, reference-list match, grouped summary report, rule partition,
  grouped rate, group size check, weighted score, criteria scoring on evidence (HIGH RISK,
  EU AI Act Annex III: per-criterion results + reasons for EVERY record, never a reject)
  and the group pass-rate (adverse-impact) evaluator. Each is trialled on its shipped
  contract case through the binder + interpreter a workflow uses.

Lifecycle (PG): install as the maintainer → maintainer CLI ``trial`` → ``tested`` →
maintainer review publishes, in BOTH tenants, same ``definition_hash``.
"""
from __future__ import annotations

import asyncio
import copy
import importlib.util
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, bind_usage, trial
from services.runtime.skills.contract_trial_cases import case_for, case_trial
from services.runtime.skills.versioning import definition_hash, gate_signature
from services.runtime.workforce_seed import load_pack, seed_worker_pack
from services.runtime.workforce_seed.skill_library import (
    LibraryError, library_row_id, resolve_step,
)

ROOT = Path(__file__).resolve().parents[2]
TENANTS = ("fptshop", "long_chau")
MAINTAINER = "maint.sub-wl-hr"

#: pack → the Wave L definitions it ships (extended packs keep their earlier entries).
WL_DEFS = {
    "library-sharepoint": ("mcp_sharepoint_list_rows",),
    "library-bapp": ("mcp_bapp_export_candidates",),
    "library-inside": ("mcp_inside_get_headcount", "mcp_inside_get_employee_relations",
                       "mcp_inside_get_dependents", "mcp_inside_fetch_report",
                       "mcp_inside_attach_contract", "mcp_inside_import_dependents"),
    "library-econtract": ("mcp_econtract_create_contract", "mcp_econtract_submit_contract_signing",
                          "mcp_econtract_list_signing_status", "mcp_econtract_get_signed_file"),
    "library-eho": ("mcp_eho_upload_content",),
    "library-long-chill": ("mcp_long_chill_list_uploads",),
    "library-survey-tool": ("mcp_survey_tool_list_responses",),
    "library-hr": ("contact_fields_normalize", "reference_list_match", "grouped_summary_report",
                   "rule_partition", "grouped_rate", "group_size_check",
                   "grouped_weighted_score", "criteria_evidence_score", "group_pass_rate"),
}
WL_IDS = tuple(i for ids in WL_DEFS.values() for i in ids)
NEW_PACKS = ("library-sharepoint", "library-bapp", "library-econtract", "library-eho",
             "library-survey-tool", "library-hr")
#: library-hr 1.1.0 = WL-gen (OQ-WLhr-3: short_return_flag); 1.2.0 = Stage 3 H2
#: (criteria_evidence_score@1.0.1 declares the disparity follow-up); 1.0.0 entries unchanged.
#: 1.3.0 = S3i-gen (min_group_size: grouped_summary_report / grouped_rate / group_pass_rate
#: @1.1.0, test_s3i_gen_platform).
#: 1.4.0 = senior review 2026-10-25 (group_pass_rate@1.2.0: khong_du_nhom / chua_gan_nhom).
#: library-inside 1.3.0 = hr-07a AD-27 (the profile tool moved to aegis lc-hr-profile);
#: 1.4.0 = hr-12-fptshop-tenant R-3 (the FPT Shop ict-* twins of the HR-12 source skills);
#: 1.5.0 = hr-07-fptshop R-4 (the FPT Shop ict-hr-profile twin of the HR-07a profile skill);
#: 1.6.0 = ams-sr-data-export T-1 (ict/lc-employee-title job-title skills, #2613).
#: 1.7.0 = #3307 (mcp_lc_hr_profile_find_…: the profile read with absent_on, for HR-17).
EXTENDED = {"library-inside": "1.7.0", "library-long-chill": "1.1.0", "library-hr": "1.4.0"}
#: Stage 3 H2: the follow-up declaration is a NEW patch version (test_s3_h2_follow_up);
#: S3i-gen: the small-group suppression versions.
PATCHED = {("criteria_evidence_score", "1.0.1"), ("grouped_summary_report", "1.1.0"),
           ("grouped_rate", "1.1.0"), ("group_pass_rate", "1.1.0"),
           ("group_pass_rate", "1.2.0")}
WRITES = {"mcp_inside_attach_contract", "mcp_inside_import_dependents",
          "mcp_econtract_create_contract", "mcp_econtract_submit_contract_signing",
          "mcp_eho_upload_content"}
GENERIC_KEYS = {
    "contact_fields_normalize": ["transform:chuẩn hoá email, sđt"],
    "reference_list_match": ["detect:cảnh báo trùng +"],
    "grouped_summary_report": ["report:báo cáo luân chuyển", "report:báo cáo nghỉ việc",
                               "report:báo cáo tình trạng"],
    "rule_partition": ["detect:phân loại lý do", "transform:lọc theo rule"],
    "grouped_rate": ["transform:tính tần suất, tỷ"],
    "group_size_check": ["mapping:lập ds người đánh"],
    "grouped_weighted_score": ["transform:tổng hợp điểm theo"],
    "criteria_evidence_score": ["evaluator:chấm điểm cv theo"],
    "group_pass_rate": ["evaluator:đo tỷ lệ đạt theo nhóm"],
}
#: words that would make a skill_id use-case/domain specific (rules §3.2)
DOMAIN_WORDS = {"hr", "cv", "candidate", "employee", "contract", "payroll", "bhxh", "survey360"}


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def entry(skill_id: str) -> dict:
    for pack_id, ids in WL_DEFS.items():
        if skill_id in ids:
            return next(e for e in load_pack(pack_id)["skills"]
                        if e["skill_id"] == skill_id and e["version"] == "1.0.0")
    raise KeyError(skill_id)


def _catalog():
    path = ROOT / "docs" / "specs" / "_tools" / "dwf_catalog.py"
    spec = importlib.util.spec_from_file_location("dwf_catalog_wl_hr", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(skill_id: str, params: dict, inputs: dict) -> dict:
    """Bind a usage and run it on the interpreter (trial mode) → ``{output: frame}``."""
    from services.runtime.specs.interpreter import Interpreter

    spec = bind_usage(entry(skill_id), params)
    frames = {k: pd.DataFrame(v) if isinstance(v, list) else v for k, v in inputs.items()}
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, frames, extra={"run_id": "t", "step_id": "t", "trial": True,
                             "_llm_simulated": []}))
    return result.outputs


# ── offline: shape + keys ────────────────────────────────────────────────────


def test_every_wave_l_definition_is_generic_and_declares_its_keys():
    for skill_id in WL_IDS:
        e = entry(skill_id)
        prov = e["spec"]["provenance"]
        keys = sorted(prov.get("library_keys") or [prov["library_key"]])
        assert prov["library_key"] in keys
        assert "owner" not in e and e["status"] == "published"
        if e.get("mcp_server"):
            assert keys == [f"mcp:{e['mcp_server']}.{e['tools'][0]}"]
            assert skill_id == f"mcp_{e['mcp_server'].replace('-', '_')}_{e['tools'][0]}"
            assert e["credential"] == "required"
            assert e["delegation_level"] == ("L3" if skill_id in WRITES else "L0"), skill_id
        else:
            assert keys == GENERIC_KEYS[skill_id], skill_id
            assert e["credential"] == "none" and case_for(e) is not None
            assert not DOMAIN_WORDS & set(skill_id.split("_")), skill_id
            # deterministic: no model-backed op in any generic definition
            kinds = {op["kind"] for op in e["spec"]["operations"]}
            assert not kinds & {"extract", "llm_generate", "agentic_enrich", "tool_call"}, skill_id


def test_packs_are_ho_shared_and_extended_packs_bump_their_version():
    for pack_id in WL_DEFS:
        pack = load_pack(pack_id)
        assert pack["deployment"] == {"kind": "ho_shared", "tenants": list(TENANTS)}
        assert pack["pack_version"] == EXTENDED.get(pack_id, "1.0.0"), pack_id
    # the S2a / S2c entries of the extended packs are still shipped, unchanged versions
    inside = {(e["skill_id"], e["version"]) for e in load_pack("library-inside")["skills"]}
    assert {("mcp_inside_list_leave_records", "1.0.0"),
            ("mcp_inside_list_employee_changes", "1.0.0")} <= inside
    chill = {(e["skill_id"], e["version"]) for e in load_pack("library-long-chill")["skills"]}
    assert ("mcp_long_chill_send_employee_message", "1.0.0") in chill


@pytest.mark.parametrize("skill_id", [i for i in WL_IDS if i.startswith("mcp_")])
def test_mcp_definition_contract_on_the_mock(mock, skill_id):
    e = entry(skill_id)
    assert trial(mock, e) == gate_signature(e["spec"])


def test_writes_are_catalog_gated_tool_calls():
    """Every write is an L3 ``tool_call`` the catalog gates (pack lint then demands an
    approval of the same workflow before it, ``dwf_catalog.gated_writes``)."""
    catalog = _catalog()
    for skill_id in WRITES:
        e = entry(skill_id)
        (op,) = e["spec"]["operations"]
        assert (op["kind"], op["params"]["idempotency"]) == ("tool_call", "run_step")
        assert catalog.gated_writes({e["mcp_server"]: e["tools"]}) == \
            [f"{e['mcp_server']}.{e['tools'][0]}"], skill_id
    reads = [i for i in WL_IDS if i.startswith("mcp_") and i not in WRITES]
    for skill_id in reads:
        assert entry(skill_id)["spec"]["operations"][0]["kind"] == "fetch", skill_id


@pytest.mark.parametrize("skill_id", sorted(GENERIC_KEYS))
def test_generic_definition_passes_its_contract_case(mock, skill_id):
    e = entry(skill_id)
    assert trial(mock, e) == gate_signature(e["spec"])


# ── the planned survey contract ──────────────────────────────────────────────


def test_the_survey_contract_is_planned_and_not_bound_yet(mock):
    """B has not named the survey system: the catalog carries a generic contract marked
    planned, the mock serves it, and NO template row is bound to it (the row stays
    'cần skill mới' until B names the system — SYSTEM_MAP channel tbd)."""
    catalog = _catalog()
    assert "survey-tool" in catalog.PLANNED_SERVERS and "survey-tool" in catalog.SERVER_INDEX
    # B 2026-10-25 (OQ-WLhr-1): no FRT survey system — a future AgentOS sub-system
    assert catalog.PROVIDERS["survey-tool"] == "AgentOS (planned sub-system)"
    assert catalog.SYSTEM_MAP["Công cụ survey (chưa nêu)"] == [("survey-tool", catalog.TBD)]
    rows = json.loads(catalog.BINDINGS.read_text(encoding="utf-8"))["rows"]
    assert not [k for k, r in rows.items() if "survey-tool" in r["tools"]]
    assert "survey-tool" in mock.server_keys()
    state = mock.MockState("survey-tool")
    answer = mock.run_call(state, "survey-tool", "list_responses", {"campaign_id": "C-MOCK-1"},
                           idempotency_key=None, tenant="long_chau")
    assert answer.output["rows_ref"].startswith("minio://mock/tenants/long_chau/mcp/survey-tool/")
    assert answer.output["pending"] and "full_name" not in answer.output["pending"][0]


# ── offline: the case trial is a real gate (fail-loud) ──────────────────────


def test_a_reference_match_never_multiplies_rows():
    """A reference list that repeats a key (after any normalisation) must not duplicate
    the matched row: one row per key reaches the join. Normalising the join key without
    normalising the grouping (the first draft of this definition) listed UV-MOCK-02 twice."""
    e = copy.deepcopy(entry("reference_list_match"))
    e["spec"]["operations"][2]["params"]["key_normalize"] = ["trim", "lower"]
    case = copy.deepcopy(case_for(entry("reference_list_match")))
    case["inputs"]["reference"].append({"email": " UNG.VIEN.B@mock.example"})
    with pytest.raises(ContractTrialError, match="matches"):
        case_trial(e, case)


def test_a_rate_never_drops_a_group_without_denominator():
    e = copy.deepcopy(entry("grouped_rate"))
    e["spec"]["operations"][2]["params"]["join_how"] = "left"  # base-only groups
    with pytest.raises(ContractTrialError, match="rates"):
        case_trial(e, case_for(entry("grouped_rate")))


def test_contact_values_are_never_guessed():
    out = _run("contact_fields_normalize", {"email_column": "mail", "phone_column": "sdt"},
               {"rows": [{"id": "A", "mail": "a@b", "sdt": "+84 (90) 000-0009"},
                         {"id": "B", "mail": "x@mock.example", "sdt": "84123"}]})
    rows = out["rows_normalized"].to_dict("records")
    assert [r["email_normalized"] for r in rows] == [None, "x@mock.example"]
    assert [r["phone_normalized"] for r in rows] == ["0900000009", None]
    assert [r["sdt"] for r in rows] == ["+84 (90) 000-0009", "84123"]  # source untouched
    assert all(r["_email_text"] is None and r["_phone_text"] is None for r in rows)
    assert out["contact_errors"]["id"].tolist() == ["A", "B"]


# ── HIGH RISK: CV criteria scoring (EU AI Act Annex III) ─────────────────────


SCORE_CASE = case_for(entry("criteria_evidence_score"))


def _scores(e: dict | None = None, inputs: dict | None = None) -> pd.DataFrame:
    from services.runtime.specs.interpreter import Interpreter

    spec = bind_usage(e or entry("criteria_evidence_score"), SCORE_CASE["params"])
    frames = {k: pd.DataFrame(v) for k, v in (inputs or SCORE_CASE["inputs"]).items()}
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, frames, extra={"run_id": "t", "step_id": "t", "trial": True}))
    return result.outputs["scores"]


def test_scoring_keeps_every_record_and_has_no_decision_column():
    """Decision SUPPORT only: every input record is in the output, per-criterion result
    + reason, no reject / shortlist / rank-cut column; the person decides (WF-HR-04#5)."""
    got = _scores()
    assert got["ma_ho_so"].tolist() == ["HS-MOCK-01", "HS-MOCK-02", "HS-MOCK-03"]
    forbidden = {"decision", "rejected", "reject", "shortlist", "shortlisted", "pass", "passed",
                 "rank", "status", "ket_luan", "loai"}
    assert not forbidden & {c.lower() for c in got.columns}
    spec = entry("criteria_evidence_score")["spec"]
    for op in spec["operations"]:  # no op can drop a record of the scored output path
        rules = (op.get("params") or {}).get("rules") or []
        assert not [r for r in rules if r.get("type") in ("drop_rows", "keep_rows", "dedupe")]
        if op["kind"] == "merge":
            assert op["params"]["join_how"] == "left"


def test_scoring_sees_only_the_declared_evidence_columns():
    """Data minimisation: columns outside ``evidence_columns`` (birth year, gender …) never
    reach the criteria nor the output — the template forbids sensitive attributes."""
    got = _scores()
    assert {"nam_sinh", "gioi_tinh"}.isdisjoint(got.columns)
    assert set(got.columns) == {"ma_ho_so", "so_nam_kinh_nghiem", "bang_cap", "ky_nang",
                                "criteria_met", "criteria_reasons", "criteria_met_count"}
    e = copy.deepcopy(entry("criteria_evidence_score"))
    e["spec"]["operations"][0]["params"]["rules"][0]["columns"] = \
        ["ma_ho_so", "so_nam_kinh_nghiem", "bang_cap", "ky_nang", "nam_sinh", "gioi_tinh"]
    assert "gioi_tinh" in _scores(e).columns  # the select is what removes them (red check)


def test_scoring_reasons_are_per_criterion_and_a_record_meeting_none_stays():
    rows = {r["ma_ho_so"]: r for r in _scores().to_dict("records")}
    assert rows["HS-MOCK-01"]["criteria_reasons"].split("; ") == [
        "Từ 2 năm kinh nghiệm theo JD", "Có bằng Dược theo JD", "Có kỹ năng bán hàng theo JD"]
    assert rows["HS-MOCK-03"]["criteria_met_count"] == 0
    e = copy.deepcopy(entry("criteria_evidence_score"))
    e["spec"]["operations"][3]["params"]["join_how"] = "inner"
    with pytest.raises(ContractTrialError, match="scores"):
        case_trial(e, SCORE_CASE)  # an inner join silently auto-rejects HS-MOCK-03


def test_a_repeated_record_key_is_listed_for_a_person():
    inputs = copy.deepcopy(SCORE_CASE["inputs"])
    inputs["candidates"].append(dict(inputs["candidates"][1]))
    from services.runtime.specs.interpreter import Interpreter

    spec = bind_usage(entry("criteria_evidence_score"), SCORE_CASE["params"])
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"candidates": pd.DataFrame(inputs["candidates"])},
        extra={"run_id": "t", "step_id": "t", "trial": True}))
    dup = result.outputs["duplicate_candidates"]
    assert dup["ma_ho_so"].tolist() == ["HS-MOCK-02"]
    assert dup["check_id"].tolist() == ["ho_so_trung_khoa"]


def test_the_four_fifths_threshold_belongs_to_the_definition():
    e = entry("group_pass_rate")
    assert {p["name"] for p in e["parameters"]} == {"group_column", "outcome_column"}
    detect = next(op for op in e["spec"]["operations"] if op["id"] == "adverse_impact")
    assert detect["params"]["checks"][0]["conditions"][0]["value"] == 0.8
    with pytest.raises(LibraryError, match="not inputs declared"):
        bind_usage(e, {"group_column": "g", "outcome_column": "o", "threshold": 0.5})


def test_the_pass_rate_returns_aggregates_only():
    out = _run("group_pass_rate", {"group_column": "nhom", "outcome_column": "dat"},
               {"results": [{"ma": "HS-1", "nhom": "A", "dat": "có"},
                            {"ma": "HS-2", "nhom": "A", "dat": "có"},
                            {"ma": "HS-3", "nhom": "B", "dat": "không"},
                            {"ma": "HS-4", "nhom": "B", "dat": "có"}]})
    rates = out["pass_rates"]
    assert list(rates.columns) == ["nhom", "candidates", "passed", "pass_rate", "impact_ratio",
                                   "four_fifths_ok"]
    assert rates.to_dict("records")[1]["impact_ratio"] == 0.5
    assert out["adverse_impact"]["nhom"].tolist() == ["B"]


def _run_v(skill_id: str, version: str, params: dict, rows: list[dict]) -> dict:
    from services.runtime.specs.interpreter import Interpreter

    e = next(x for x in load_pack("library-hr")["skills"]
             if x["skill_id"] == skill_id and x["version"] == version)
    result = asyncio.run(Interpreter().run_skill_spec(
        bind_usage(e, params), {"results": pd.DataFrame(rows)},
        extra={"run_id": "t", "step_id": "t", "trial": True, "_llm_simulated": []}))
    return result.outputs


def _pool(groups: dict[str | None, int]) -> list[dict]:
    return [{"ma": f"HS-{g}-{i}", "nhom": g, "dat": "có"}
            for g, n in groups.items() for i in range(n)]


def _flags(groups: dict[str | None, int]) -> set[str]:
    out = _run_v("group_pass_rate", "1.2.0",
                 {"group_column": "nhom", "outcome_column": "dat"}, _pool(groups))
    return {c.strip() for v in out["adverse_impact"]["check_id"].dropna().tolist()
            for c in str(v).split(";")}


def test_a_single_measured_group_is_no_disparity_evidence():
    """Senior review 2026-10-25 (R-16): one group (or one group of enough sample) read as
    impact_ratio 1.0 ⇒ no adverse impact ⇒ the shortlist was produced unmeasured."""
    assert "khong_du_nhom" in _flags({"A": 8})
    assert "khong_du_nhom" in _flags({"A": 8, "B": 3})


def test_a_candidate_without_a_monitoring_group_is_flagged():
    assert "chua_gan_nhom" in _flags({"A": 6, "B": 6, None: 1})


def test_two_comparable_groups_with_equal_rates_raise_nothing():
    assert _flags({"A": 6, "B": 7}) == set()


# ── pilot mapping (generated in memory from the local templates) ─────────────

TEMPLATES = next((d for d in (ROOT / "tmp", ROOT.parent) if (d / "hr").is_dir()), ROOT / "tmp")
AMS_XLSX = TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx"
HR_XLSX = TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"
HR_STEMS = ("hr-h1-recruitment-data", "hr-h2-candidate-screening", "hr-h5-labor-contract-review",
            "hr-h7-employee-support", "hr-h8-hr-analytics")
#: keys still 'cần skill mới' after Wave L, each with its declared reason. WL-gen closed the
#: rest: aliases of existing generic definitions (IR-1, new patch versions), platform
#: dataset steps (IR-2), HR-05 answered on the kb_chat surface (OQ-WLhr-2).
DECLARED_NEW = {  # step title of the person step → its reason (S3i-gen placeholder rows)
    "Thu kết quả survey": "planned survey-tool (system not named, OQ-WLhr-1)",
    "Phân loại ticket tuyển dụng (thay thế/tuyển mới) + cảnh báo trùng (2.2)":
        "classification has no library definition (H1 HR-15, logic row)",
}


@pytest.mark.skipif(not (AMS_XLSX.is_file() and HR_XLSX.is_file()),
                    reason="use-case xlsx templates are local-only (gitignored tmp/)")
def test_the_hr_drafts_need_only_the_declared_new_definitions():
    sys.path[:0] = [str(ROOT / "scripts")]
    try:
        import pack_from_template as gen
    finally:
        sys.path.remove(str(ROOT / "scripts"))
    files = gen.generate({"ams": AMS_XLSX, "hr": HR_XLSX})
    new, used = {}, set()
    for stem in HR_STEMS:
        doc = json.loads(files[gen.DRAFT_DIR / f"{stem}.json"])
        for wf in doc["workflows"]:
            for step in wf["definition"]["steps"]:
                todo = (step.get("params") or {}).get("TODO_NEW_SKILL")
                assert not todo, step["id"]  # S3i-gen: a missing capability is a person step
                if step["id"].endswith("_human_task") and " — " in step["payload"]["summary"]:
                    new.setdefault(step["title"], []).append(f"{wf['id']}.{step['id']}")
                elif step.get("type") == "ai_generated":
                    used.add(step["skill_ref"]["skill_id"])
    assert set(new) == set(DECLARED_NEW), new
    # every Wave L definition the templates name is used by an HR draft
    # (group_pass_rate: used since Stage 3 — the scorer's declared follow-up, H2)
    assert set(WL_IDS) - used == {"mcp_survey_tool_list_responses"}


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
                  "v.definition_hash, cv.version AS current "
                  "FROM skills s JOIN skill_versions v ON v.skill_id = s.id "
                  "LEFT JOIN skill_versions cv ON cv.id = s.current_version_id "
                  "WHERE s.id = ANY(%s) ORDER BY s.id",
            ([library_row_id(i, t) for i in WL_IDS for t in TENANTS],))]


def test_wave_l_definitions_are_trialled_and_published_in_both_tenants(db):
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    for pack_id in WL_DEFS:
        seed_worker_pack(db, pack_id, owner_sub=MAINTAINER)
    assert {r["status"] for r in _rows(db)} == {"draft"}
    for pack_id in WL_DEFS:
        assert maintainer_cli(["trial", "--pack", pack_id, "--maintainer-sub", MAINTAINER]) == 0
    assert {r["status"] for r in _rows(db)} == {"tested"}
    for pack_id in WL_DEFS:
        seed_worker_pack(db, pack_id, maintainer_sub=MAINTAINER)
    rows = _rows(db)
    current: dict[str, str] = {}
    for i, v in PATCHED:  # the newest published version is the current one
        if tuple(map(int, v.split("."))) > tuple(map(int, current.get(i, "0.0.0").split("."))):
            current[i] = v
    patched = [r for r in rows if r["version"] != "1.0.0"]
    assert {(r["id"].rsplit(".", 1)[0], r["version"], r["status"], r["current"])
            for r in patched} == {(i, v, "published", current[i]) for i, v in PATCHED}
    assert len(patched) == len(PATCHED) * len(TENANTS)
    rows = [r for r in rows if r["version"] == "1.0.0"]
    assert len(rows) == len(WL_IDS) * len(TENANTS)
    assert {(r["status"], r["visibility"], r["owner_sub"], r["version"], r["current"])
            for r in rows} == {("published", "ho", MAINTAINER, "1.0.0",
                                current.get(r["id"].rsplit(".", 1)[0], "1.0.0"))
                               for r in rows}
    by_id: dict[str, set] = {}
    for r in rows:
        by_id.setdefault(r["id"].rsplit(".", 1)[0], set()).add(r["definition_hash"])
    assert by_id == {i: {definition_hash(entry(i)["spec"])} for i in WL_IDS}

    def usage(skill_id: str, params: dict) -> dict:
        return {"id": "use", "type": "ai_generated", "depends_on": [],
                "skill_ref": {"skill_id": skill_id, "version": "1.0.0"}, "params": params}

    with db._conn() as conn:
        step, ref, status = resolve_step(db, conn, usage(
            "criteria_evidence_score", SCORE_CASE["params"]), "long_chau")
        write, _, _ = resolve_step(db, conn, usage(
            "mcp_econtract_create_contract",
            {"template": "${template}", "employee_id": "${employee_id}",
             "fields": "${fields}"}), "fptshop")
        with pytest.raises(LibraryError, match="rules/0/columns"):
            resolve_step(db, conn, usage("criteria_evidence_score", {
                **SCORE_CASE["params"], "evidence_columns": "ma_ho_so"}), "fptshop")
    assert status == "published" and ref["ref"] == "criteria_evidence_score@1.0.0"
    assert step["config"]["skill_spec"]["operations"][0]["params"]["rules"][0]["columns"] == \
        SCORE_CASE["params"]["evidence_columns"]
    op = write["config"]["skill_spec"]["operations"][0]
    assert (op["kind"], op["params"]["server"], op["params"]["tool"]) == \
        ("tool_call", "econtract", "create_contract")
