"""Factory Stage 3 (H2) — the generic follow-up declaration + the dataset store double.

* library DATA: ``criteria_evidence_score@1.0.1`` declares ``spec.provenance.follow_up``
  (disparity check); 1.0.0 and every other ``library-hr`` entry are unchanged;
* generator: the follow-ups are inserted after ANY usage of a declaring definition — the
  rule reads the library, it knows no skill id (proved on a synthetic declaration on an
  unrelated definition); a malformed declaration fails loud;
* lint ``follow_up``: a usage whose follow-ups are missing, unwired or guarded is refused,
  also through an older (non-declaring) version of the same skill;
* golden engine: the ``agentos-dataset`` double feeds ``dataset_read`` from the golden case
  and fails loud on an unknown dataset.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_build as build  # noqa: E402
import _pack_from_template_flow as flow_mod  # noqa: E402
import _pack_from_template_library as lib_mod  # noqa: E402
from _pack_from_template_source import CONFIG, load_config  # noqa: E402

PACK_DIR = ROOT / "services/runtime/workforce_seed/packs"
LIB_HR = "services/runtime/workforce_seed/packs/library-hr.json"
H2 = PACK_DIR / "hr-h2-candidate-screening.json"
HINTS = json.loads(CONFIG.read_text(encoding="utf-8"))["approver_hints"]
WORKER = {"code": "H9", "name": "Thử nghiệm", "tenant": "fptshop, long_chau",
          "level": "L3 – đề xuất", "team": "hr", "scope": ""}
SCORER_TEXT = "Chấm điểm CV theo tiêu chí JD"
FOLLOW = ["column_derive", "table_lookup", "group_pass_rate"]


@pytest.fixture(scope="module")
def library():
    return build.load_library(PACK_DIR)


def _row(tt, kind, text):
    return {"worker": "H9", "wf_name": "Quy trình HR-99", "rw": "Đọc", "team": "hr",
            "wf": "WF-HR-99", "tt": str(tt), "skill": text, "type": kind, "system": "—",
            "who": "AI/Agent"}  # naming-ignore: template "Ai làm" value (external data)


def _steps(rows, library):
    cfg = load_config()
    _, pack, _ = build.build_pack(WORKER, rows, {"WF-HR-99": ["fptshop", "long_chau"]}, {},
                                  library, "s", "Book-v1", HINTS,
                                  notify_channels=cfg["notify_channels"],
                                  flow=flow_mod.Flow(team="hr", cfg=cfg))
    return pack["workflows"][0]["definition"]["steps"]


# ── library data ─────────────────────────────────────────────────────────────


def _entries(doc):
    return {(e["skill_id"], e["version"]): e for e in doc["skills"]}


def test_the_declaration_is_new_patch_data_and_every_old_entry_is_unchanged():
    # S3i-gen: no longer compared with git HEAD (HEAD moves with every commit — red by design
    # once committed); the pins are the patch's own: a NEW version beside an unchanged 1.0.0
    now = json.loads((ROOT / LIB_HR).read_text(encoding="utf-8"))
    new = _entries(now)
    assert {("criteria_evidence_score", "1.0.0"), ("criteria_evidence_score", "1.0.1")} <= set(new)
    assert "follow_up" not in (new[("criteria_evidence_score", "1.0.0")]["spec"]
                               .get("provenance") or {})
    assert tuple(int(x) for x in now["pack_version"].split(".")) >= (1, 2, 0)
    decl = new[("criteria_evidence_score", "1.0.1")]["spec"]["provenance"]["follow_up"]
    assert lib_mod.follow_up_problem(decl) is None
    assert [s["definition"] for s in decl["steps"]] == FOLLOW
    # same operations as 1.0.0 — the declaration is the ONLY change
    a, b = (copy.deepcopy(new[("criteria_evidence_score", v)]["spec"]) for v in ("1.0.0", "1.0.1"))
    assert a["operations"] == b["operations"] and a["outputs"] == b["outputs"]


@pytest.mark.parametrize("mutate, problem", [
    (lambda d: d.pop("reason"), "id + reason"),
    (lambda d: d.update(steps=[]), "non-empty"),
    (lambda d: d["steps"][0].update(suffix="Bad Suffix"), "suffix"),
    (lambda d: d["steps"][0]["inputs"].update(rows="${s03a.scores}"), "@self"),
    (lambda d: d["steps"][1].update(author_inputs=["rows"]), "not both"),
])
def test_a_malformed_declaration_fails_loud_when_the_library_loads(mutate, problem):
    entry = copy.deepcopy(_entries(json.loads((ROOT / LIB_HR).read_text("utf-8")))[
        ("criteria_evidence_score", "1.0.1")])
    mutate(entry["spec"]["provenance"]["follow_up"])
    with pytest.raises(build.BuildError, match=re.escape(problem)):
        lib_mod.follow_up_json(entry, build.BuildError)


# ── generator ────────────────────────────────────────────────────────────────


def test_every_usage_of_the_scorer_gets_the_declared_follow_ups_wired_in_order(library):
    steps = _steps([_row(1, "evaluator", SCORER_TEXT)], library)
    assert [s["skill_ref"]["skill_id"] for s in steps] == ["criteria_evidence_score", *FOLLOW]
    scorer, outcome, group, disparity = steps
    assert scorer["skill_ref"]["version"] == "1.0.1"
    assert outcome["inputs"] == {"rows": f"${{{scorer['id']}.scores}}"}
    assert group["inputs"] == {"rows": f"${{{outcome['id']}.rows_derived}}",
                               "reference": "TODO_AUTHOR"}  # the author binds the group source
    assert disparity["inputs"] == {"results": f"${{{group['id']}.rows_mapped}}"}
    assert [s["id"] for s in steps] == ["s01a_evaluator", "s01b_outcome", "s01c_group",
                                        "s01d_disparity"]
    assert disparity["params"] == {"group_column": "TODO_AUTHOR", "outcome_column": "TODO_AUTHOR"}


def test_the_rule_reads_the_library_data_not_a_skill_id(library):
    """Declare a follow-up on an UNRELATED definition: the generator follows it there and
    a non-declaring scorer gets none — nothing in code names the scorer."""
    decl = {"id": "probe", "reason": "probe", "steps": [
        {"definition": "table_report_file", "suffix": "probe", "title": "Probe",
         "inputs": {"rows": "${@self.verdict}"}}]}
    import _pack_from_template_parts as parts

    probe = dataclasses.replace(next(d for d in library if d.skill_id == "rule_check_summary"),
                                follow_up=json.dumps(decl))
    out = parts._follow_ups([("mapped", probe, [], None)], library, "mapped", build.BuildError)
    assert [p[1].skill_id for p in out] == ["rule_check_summary", "table_report_file"]
    assert out[1][3][0] == parts.FOLLOW_UP
    stripped = [dataclasses.replace(d, follow_up="") for d in library]
    scorer = _steps([_row(1, "evaluator", SCORER_TEXT)], stripped)
    assert [s["skill_ref"]["skill_id"] for s in scorer] == ["criteria_evidence_score"]


def test_the_shipped_h2_draft_carries_the_disparity_steps():
    draft = json.loads((PACK_DIR / "drafts" / H2.name).read_text("utf-8"))
    ids = [s["id"] for s in draft["workflows"][0]["definition"]["steps"]]
    # s03a = the generated column select (S3i-gen list → table) before the scorer
    assert ids[2:7] == ["s03a_select", "s03b_evaluator", "s03c_outcome", "s03d_group",
                        "s03e_disparity"]


# ── lint ─────────────────────────────────────────────────────────────────────


def _lint(pack):
    import pack_lint
    from _pack_lint_context import build_context

    return [f for f in pack_lint.lint_pack(pack, build_context()) if f.check == "follow_up"]


def _pack():
    return json.loads(H2.read_text(encoding="utf-8"))


def _step(pack, sid):
    return next(s for s in pack["workflows"][0]["definition"]["steps"] if s["id"] == sid)


def test_the_finished_pack_has_its_follow_ups():
    assert _lint(_pack()) == []


def test_a_missing_disparity_step_is_refused():
    pack = _pack()
    steps = pack["workflows"][0]["definition"]["steps"]
    steps[:] = [s for s in steps if s["id"] != "s03e_disparity"]
    _step(pack, "s04_report")["depends_on"] = ["s03d_group"]
    _step(pack, "s04_report")["guard"] = "True"
    [finding] = _lint(pack)
    assert "group_pass_rate" in finding.message and "missing or not wired" in finding.message


def test_a_guarded_or_rewired_follow_up_is_refused():
    pack = _pack()
    _step(pack, "s03e_disparity")["guard"] = "False"
    assert "guarded" in _lint(pack)[0].message
    pack = _pack()
    _step(pack, "s03d_group")["inputs"]["rows"] = "${s03b_evaluator.scores}"  # skips outcome
    assert "table_lookup" in _lint(pack)[0].message


def test_an_older_non_declaring_version_cannot_slip_past_the_check():
    pack = _pack()
    _step(pack, "s03b_evaluator")["skill_ref"]["version"] = "1.0.0"
    steps = pack["workflows"][0]["definition"]["steps"]
    steps[:] = [s for s in steps if s["id"] not in ("s03c_outcome", "s03d_group",
                                                     "s03e_disparity")]
    _step(pack, "s04_report")["depends_on"] = ["s03b_evaluator"]
    _step(pack, "s04_report")["guard"] = "True"
    assert _lint(pack) and "column_derive" in _lint(pack)[0].message


# ── golden engine: the dataset store double ──────────────────────────────────


def test_the_dataset_double_reads_the_golden_rows_and_fails_loud_otherwise():
    from services.tests._golden_fake_datasets import DATASET_STORE
    from services.tests._golden_fake_engine import GoldenMocks

    mocks = GoldenMocks({DATASET_STORE: "http://m/agentos-dataset"})
    mocks.call("POST", "http://m/agentos-dataset/__reset")
    rows = [{"ma_ho_so": "HS-MOCK-1"}]
    mocks.call("POST", "http://m/agentos-dataset/__records",
               {"records": [{"dataset_id": "pool", "rows": rows, "tenant": "fptshop"}]})
    store = mocks.state(DATASET_STORE)
    config = {"dataset_ref": {"mode": "catalog", "dataset_id": "pool"}, "period": "mtd"}
    assert store.run("dataset_read", config, {}, "fptshop")["frame"] == rows
    with pytest.raises(ValueError, match="not found"):
        store.run("dataset_read", config, {}, "long_chau")  # another tenant's rows: never
    with pytest.raises(ValueError, match="not found"):
        store.run("dataset_read", {**config, "dataset_ref": {"mode": "catalog",
                                                             "dataset_id": "other"}}, {}, None)
    stats = mocks.call("GET", "http://m/agentos-dataset/__stats")
    assert stats["calls"] == {"agentos-dataset.dataset_read": 3} and stats["writes"] == []
    with pytest.raises(ValueError, match="rows"):
        mocks.call("POST", "http://m/agentos-dataset/__records",
                   {"records": [{"dataset_id": "pool"}]})
    out = store.run("dataset_store", {"dataset": {"name": "sink"}}, {"rows": rows}, "fptshop")
    assert out == {"dataset_id": "sink", "rows_stored": 1} and store.stored[0]["rows"] == rows
