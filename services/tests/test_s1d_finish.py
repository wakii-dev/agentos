"""Factory S1d — finished pack = generated draft + authoring overlay (``--finish``).

* the 4 shipped pilot packs are byte-identical to a fresh ``--finish`` (local xlsx);
* an overlay carries ONLY authored values: an unknown key / workflow / step, a generated
  table name, an untyped input, a left author marker → ``FinishError``;
* ``deploy: false`` drops the workflow, its intent label and the MCP tools only it used,
  and narrows an ``ho_shared`` deployment to the deployed workflows' tenants;
* a dispatcher hand-off makes every target declare the targets' union of required inputs.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
sys.path[:0] = [str(SCRIPTS)]

import _pack_from_template_finish as fin  # noqa: E402
import _pack_from_template_tables as TABLES  # noqa: E402
import pack_from_template as cli  # noqa: E402
from _pack_from_template_build import _level  # noqa: E402
from _pack_from_template_source import CATALOG  # noqa: E402

from services.tests._dwf_finish_support import (  # noqa: E402
    omitted_steps, without_block_steps, without_notice_gates,
)

PACKS = cli.PACK_DIR
PILOTS = ("ams-w1-ticket-coordination", "ams-w3-finance-reconciliation",
          "ams-w6-access-config-admin", "ams-w7-data-export",
          "hr-h4-payroll-data-control", "hr-h6-social-insurance")  # Stage 2 HR pilots
TEMPLATES = next((d for d in (ROOT / "tmp", ROOT.parent) if (d / "ams").is_dir()), ROOT / "tmp")
AMS_XLSX = TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx"
HR_XLSX = TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def library():
    from _pack_from_template_build import load_library

    return load_library(PACKS)


def _level_of(server: str, tool: str) -> str:
    return _level(CATALOG.TOOL_LEVEL[(server, tool)])


def _finish(stem: str, overlay: dict, library) -> dict:
    return fin.finish(_load(cli.DRAFT_DIR / f"{stem}.json"), overlay, library, _level_of, stem)


def test_every_pilot_has_an_overlay_and_every_overlay_finishes_a_draft():
    overlays = {p.stem for p in cli.AUTHORING_DIR.glob("*.json")}
    assert set(PILOTS) <= overlays  # Stage 3 adds overlays for the remaining workers
    assert overlays <= {p.stem for p in cli.DRAFT_DIR.glob("*.json")}  # no orphan overlay


@pytest.mark.skipif(not (AMS_XLSX.is_file() and HR_XLSX.is_file()),
                    reason="use-case xlsx templates are local-only (gitignored tmp/)")
def test_the_shipped_finished_packs_are_a_fresh_finish(tmp_path):
    files = cli.generate({"ams": AMS_XLSX, "hr": HR_XLSX}, finish_packs=True)
    finished = {p.stem: text for p, text in files.items() if p.parent == PACKS}
    assert sorted(finished) == sorted(p.stem for p in cli.AUTHORING_DIR.glob("*.json"))
    for stem, text in finished.items():
        assert (PACKS / f"{stem}.json").read_text(encoding="utf-8") == text, stem


def test_the_finished_packs_merge_the_overlay_into_the_checked_in_drafts(library):
    """Offline (no xlsx): checked-in draft + overlay → the shipped pack, all four together
    (the dispatcher contract spans packs)."""
    # every overlay: the dispatcher's derived targets (S3i-gen) span every worker pack
    stems = sorted(p.stem for p in cli.AUTHORING_DIR.glob("*.json"))
    done = {stem: _finish(stem, _load(cli.AUTHORING_DIR / f"{stem}.json"), library)
            for stem in stems}
    fin.derive_dispatch(done)
    fin.widen_contracts(done)
    fin.check_markers(done)
    from services.tests._pack_hand_edits import HAND_EDITED_PACKS, assert_still_hand_edited

    for stem, pack in done.items():
        if stem in HAND_EDITED_PACKS:  # #2480: edited in the finished pack, not the overlay
            assert_still_hand_edited(stem, pack, _load(PACKS / f"{stem}.json"))
            continue
        assert pack == _load(PACKS / f"{stem}.json"), stem


def _included_workflows(stem: str) -> set[str]:
    """The workflow ids the overlay's ``include_workflows`` fragments add (hand-written,
    no draft to compare with — spec hr-bhxh-worker-consolidation R-4)."""
    import _pack_from_template_include as include

    names = _load(cli.AUTHORING_DIR / f"{stem}.json").get(include.INCLUDE_KEY) or []
    return {str(f["workflow"]["id"])
            for _, f in include.load_fragments(names, include.FRAGMENT_DIR, stem)}


@pytest.mark.parametrize("stem", PILOTS)
def test_a_finished_pack_keeps_the_draft_structure(stem):
    """Ids, order, types, skill refs and edges of every deployed workflow are the draft's
    (an included fragment workflow is not generated, so it has no draft to keep)."""
    def shape(pack):
        return {w["id"]: [(s["id"], s["type"], s.get("skill_ref"), s.get("depends_on"),
                           s.get("activity"), s.get("source_ref"))
                          for s in w["definition"]["steps"]] for w in pack["workflows"]}

    shipped = _load(PACKS / f"{stem}.json")
    included = _included_workflows(stem)
    shipped["workflows"] = [w for w in shipped["workflows"] if w["id"] not in included]
    for w in shipped["workflows"]:  # minus the generated notice approvals (TD-2035)
        # and minus an included block (ib_*, not generated; #2302 W3 INC-12.1 ams_ticket_fields)
        w["definition"]["steps"] = without_block_steps(without_notice_gates(w["definition"]["steps"]))
    draft = _load(cli.DRAFT_DIR / f"{stem}.json")
    # #2143 (ffecaa24): ``skill_ref`` is an authored step value (a version pin) — the draft
    # shape carries the overlay's pin, as the finisher merges it
    authored = _load(cli.AUTHORING_DIR / f"{stem}.json").get("workflows") or {}
    for w in draft["workflows"]:
        for s in w["definition"]["steps"]:
            ref = ((authored.get(w["id"]) or {}).get("steps") or {}).get(s["id"], {})
            if "skill_ref" in ref:
                s["skill_ref"] = ref["skill_ref"]
    draft, done = shape(draft), shape(shipped)
    omit = omitted_steps(stem)  # the steps the owner dropped ("omit": true)
    draft = {wf: [s for s in steps if s[0] not in omit.get(wf, set())]
             for wf, steps in draft.items()}
    if stem == "ams-w1-ticket-coordination":  # #2480: W1-01..04 steps edited in the pack
        from services.tests._pack_hand_edits import assert_still_hand_edited

        assert_still_hand_edited(stem, {k: draft[k] for k in done}, done)
        return
    assert {k: draft[k] for k in done} == done


@pytest.mark.parametrize(("mutate", "match"), [
    (lambda o: o["pack"].update(schema=3), "not an authored value"),
    (lambda o: o["pack"].update(worker={"worker_id": "x"}), "not an authored value"),
    (lambda o: o["workflows"]["wf_ams_w1_04"].update(definition={}), "not an authored value"),
    # #2143 (ffecaa24) made ``skill_ref`` an authored step value; a step's edges still are not
    (lambda o: o["workflows"]["wf_ams_w1_04"]["steps"]["s01_jira_get_issue"].update(
        depends_on=["s99_x"]), "not an authored value"),
    (lambda o: o["workflows"]["wf_ams_w1_04"]["steps"].update(s99_new={"params": {}}),
     "not a step of the draft"),
    (lambda o: o["workflows"].update(wf_nope={}), "not in the draft"),
    (lambda o: o["pack"]["tables"].append({"name": "ams_use_case_routes"}),
     "is a generated table"),
    (lambda o: o["workflows"]["wf_ams_w1_04"]["inputs"].append({"name": "x"}), "no type"),
    # R-17 ``omit``: alone and ``true``, never a step a kept step still needs
    (lambda o: o["workflows"]["wf_ams_w1_04"]["steps"].update(
        s01_jira_get_issue={"omit": True, "guard": "x"}), "stand alone"),
    (lambda o: o["workflows"]["wf_ams_w1_04"]["steps"].update(
        s01_jira_get_issue={"omit": True}), "cannot omit"),
])
def test_an_overlay_may_not_carry_structure(library, mutate, match):
    overlay = copy.deepcopy(_load(cli.AUTHORING_DIR / f"{PILOTS[0]}.json"))
    mutate(overlay)
    with pytest.raises(fin.FinishError, match=match):
        _finish(PILOTS[0], overlay, library)


@pytest.mark.parametrize(("entry", "match"), [
    ({"extends": True, "version": "9.9.9", "columns": [{"name": "x", "type": "string"}]},
     "a default per new column"),
    ({"extends": True, "columns": [{"name": "x", "type": "string", "default": ""}]},
     "needs a version"),
    ({"extends": True, "version": "9.9.9", "rows": [{"nope": 1}]}, "must fill exactly"),
    ({"extends": True, "version": "9.9.9", "shape": 1}, "not an authored value"),
])
def test_extending_a_generated_table_fails_loud_on_bad_data(entry, match):
    table = {"name": "t", "version": "1.0.0", "columns": [{"name": "a", "type": "string"}],
             "rows": [{"a": "1"}]}
    with pytest.raises(fin.FinishError, match=match):
        TABLES.author_tables([table], [{"name": "t", **entry}], "stem", fin.FinishError)


def test_an_extension_keeps_the_generated_rows_and_a_stray_one_is_refused():
    table = {"name": "t", "version": "1.0.0", "description": "d",
             "columns": [{"name": "a", "type": "string"}], "rows": [{"a": "1"}]}
    extension = {"name": "t", "extends": True, "version": "1.1.0",
                 "columns": [{"name": "b", "type": "string", "default": ""}],
                 "rows": [{"a": "2", "b": "x"}]}
    assert TABLES.author_tables([table], [extension], "stem", fin.FinishError) == [
        {"name": "t", "version": "1.1.0", "description": "d",
         "columns": [{"name": "a", "type": "string"}, {"name": "b", "type": "string"}],
         "rows": [{"a": "1", "b": ""}, {"a": "2", "b": "x"}]}]
    assert table["version"] == "1.0.0" and "default" in extension["columns"][0]  # inputs intact
    with pytest.raises(fin.FinishError, match="extends no generated table"):
        TABLES.author_tables([], [extension], "stem", fin.FinishError)


def test_an_after_part_can_follow_a_row_that_calls_no_tool(library):
    """A rule-table row has no ``server.tool``: ``definition:<skill id>`` names its part, and the
    parts land between it and the hand-back (INC-08.1: decision → lookup → image → hand-off)."""
    import _pack_from_template_parts as parts
    from _pack_from_template_build import BuildError, mcp_key

    by_id = {d.skill_id: d for d in library}
    base = [("mapped", by_id["rule_table_decision"], ["k"], None),
            ("mapped", by_id["workflow_handoff"], [], ("handback", "WF-W1-02"))]
    spec = [{"definition": "table_lookup", "suffix": "conclusion", "title": "t"},
            {"definition": "table_evidence_image", "suffix": "evidence", "title": "t"}]
    out = parts.after_parts(base, {"after": {"definition:rule_table_decision": spec}}, library,
                            "mapped", mcp_key, BuildError)
    assert [p[1].skill_id for p in out] == ["rule_table_decision", "table_lookup",
                                            "table_evidence_image", "workflow_handoff"]
    with pytest.raises(BuildError, match="no part of the row answers"):
        parts.after_parts(base, {"after": {"definition:table_totals": spec}}, library, "mapped",
                          mcp_key, BuildError)


def test_an_omitted_last_step_is_dropped_and_nothing_else_moves(library):
    def ids(pack):
        return {w["id"]: [s["id"] for s in w["definition"]["steps"]] for w in pack["workflows"]}

    overlay = copy.deepcopy(_load(cli.AUTHORING_DIR / f"{PILOTS[0]}.json"))
    base = _finish(PILOTS[0], copy.deepcopy(overlay), library)
    last = ids(base)["wf_ams_w1_04"][-1]  # the workflow's LAST step, whatever its id (#1604)
    overlay["workflows"]["wf_ams_w1_04"]["steps"][last] = {"omit": True}
    done = _finish(PILOTS[0], overlay, library)

    want = ids(base)
    want["wf_ams_w1_04"] = want["wf_ams_w1_04"][:-1]
    assert ids(done) == want


def test_an_authored_name_renames_the_workflow_and_its_definition(library):
    """#2057: the list reads wf.name, the run page definition.name — one authored value
    sets both (as HR-12a's 'HR-12a - …'); blank text is refused."""
    overlay = copy.deepcopy(_load(cli.AUTHORING_DIR / f"{PILOTS[0]}.json"))
    overlay["workflows"].setdefault("wf_ams_w1_04", {})["name"] = "Synthetic"
    wf = next(w for w in _finish(PILOTS[0], overlay, library)["workflows"]
              if w["id"] == "wf_ams_w1_04")
    # #2367: the W1 overlay sets pack.name_code_prefix, so the code heads the authored name
    assert wf["name"] == wf["definition"]["name"] == "WF-W1-04 - Synthetic"
    overlay["workflows"]["wf_ams_w1_04"]["name"] = " "
    with pytest.raises(fin.FinishError, match="name: must be non-empty text"):
        _finish(PILOTS[0], overlay, library)


def test_an_overlay_authors_how_a_generated_server_is_reached(library):
    """spec mcp-aegis-jira-confluence R-1: identity + wire of a GENERATED server (token
    strategy, aegis transport + mock URL, PAT system/headers) are author values merged by
    server_key; its tools and level stay the generator's; a server no deployed step calls,
    or a structural key, is refused."""
    stem = "ams-w6-access-config-admin"
    overlay = copy.deepcopy(_load(cli.AUTHORING_DIR / f"{stem}.json"))
    jira = {s["server_key"]: s for s in _finish(stem, overlay, library)["mcp_servers"]}["jira"]
    assert (jira["token_strategy"], jira["transport"], jira["credential_system"],
            jira["display_name"]) == ("skill_owner_secret", "aegis", "jira", "Jira")  # ADR-0099
    # the steps' tools (generated) + the reads the authored data makes on the same server
    # (T-8: the approval card's group picker reads jira_list_groups) — never authored here
    assert jira["allow_tools"] == ["jira_get_issue", "jira_get_project_role",
                                   "jira_get_user_access", "jira_list_groups",
                                   "jira_list_project_roles"]
    assert jira["delegation_level"] == "L0"
    for mutate, match in (
            (lambda o: o["pack"]["mcp_servers"].update(iam2={"display_name": "x"}),
             "no deployed step calls"),
            (lambda o: o["pack"]["mcp_servers"]["jira"].update(allow_tools=["x"]),
             "not an authored value"),
            # #2167 (a85afb45): the access approval card moved to wf_ams_access_grant
            (lambda o: o["workflows"]["wf_ams_access_grant"]["steps"]["s03_approval"][
                "editable_inputs"].append({"name": "doc_group", "x-agentos-options-from": {
                    "server": "iam2", "tool": "t", "items": "/x", "value": ".",
                    "label": "."}}),
             "authored reads on server")):
        bad = copy.deepcopy(overlay)
        mutate(bad)
        with pytest.raises(fin.FinishError, match=match):
            _finish(stem, bad, library)


def test_a_left_author_marker_is_refused(library):
    overlay = copy.deepcopy(_load(cli.AUTHORING_DIR / f"{PILOTS[0]}.json"))
    del overlay["workflows"]["wf_ams_w1_04"]["steps"]["s02_narrative"]["params"]
    pack = _finish(PILOTS[0], overlay, library)
    with pytest.raises(fin.FinishError, match="author marker"):
        fin.check_markers({PILOTS[0]: pack})


def test_deploy_false_drops_the_workflow_its_label_its_tools_and_narrows_tenants(library):
    overlay = copy.deepcopy(_load(cli.AUTHORING_DIR / "ams-w7-data-export.json"))
    overlay["workflows"]["wf_ams_sr_06_1"] = {"deploy": False}  # the only fptshop workflow
    pack = _finish("ams-w7-data-export", overlay, library)
    assert [w["id"] for w in pack["workflows"]] == ["wf_ams_sr_07_1", "wf_ams_sr_08_1"]
    assert pack["intent_labels"] == ["workflow:wf_ams_sr_07_1", "workflow:wf_ams_sr_08_1"]
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": ["long_chau"]}
    draft = _load(cli.DRAFT_DIR / "ams-w3-finance-reconciliation.json")
    # #2302 (03b998a8): INC-12.1 reads through aegis (ict-*-read) and is the only user of these
    # servers; the draft no longer declares ar / pim / rsa-ecom at all
    only_inc_12_1 = {"ict-log-read", "ict-order-read", "ict-pis-read", "jira-files"}
    assert only_inc_12_1 <= {s["server_key"] for s in draft["mcp_servers"]}
    w3_overlay = copy.deepcopy(_load(cli.AUTHORING_DIR / "ams-w3-finance-reconciliation.json"))
    w3_overlay["workflows"]["wf_ams_inc_12_1"] = {"deploy": False}
    with pytest.raises(fin.FinishError, match="no deployed step calls"):  # its authored wire
        _finish("ams-w3-finance-reconciliation", copy.deepcopy(w3_overlay), library)
    for key in only_inc_12_1:  # ... goes with it
        w3_overlay["pack"]["mcp_servers"].pop(key, None)
    w3 = _finish("ams-w3-finance-reconciliation", w3_overlay, library)
    assert not only_inc_12_1 & {s["server_key"] for s in w3["mcp_servers"]}


def test_a_pack_whose_draft_workflows_are_all_held_finishes_with_its_fragments(library,
                                                                               tmp_path):
    """spec hr-07a-econtract-import-prep AD-1: the deployed fragments count — a pack that
    holds every draft workflow back still finishes with what it includes."""
    _write(tmp_path, frag_a=_fragment())  # tenants ["long_chau"]
    overlay = _h6_overlay()
    overlay["workflows"]["wf_hr_08"] = {"deploy": False}  # wf_hr_12 is already held back
    overlay["include_workflows"] = ["frag_a"]
    pack = _finish_with(overlay, library, tmp_path)
    assert [w["id"] for w in pack["workflows"]] == [FRAG_WF]
    assert pack["intent_labels"] == [f"workflow:{FRAG_WF}"]
    assert [s["server_key"] for s in pack["mcp_servers"]] == ["lc-inside-hr"]
    dep = pack["deployment"]  # narrowed to the fragment's tenants; the scope is implied
    assert (dep["tenants"], "workflow_tenants" in dep) == (["long_chau"], False)


def test_no_draft_workflow_and_no_fragment_is_still_refused(library):
    overlay = _h6_overlay()
    overlay["workflows"]["wf_hr_08"] = {"deploy": False}
    with pytest.raises(fin.FinishError, match="no workflow is deployed"):
        _finish(H6, overlay, library)


def test_a_dispatcher_widens_every_target_to_the_union_of_required_inputs():
    def wf(wid, *inputs, steps=()):
        return {"id": wid, "definition": {"inputs": list(inputs), "steps": list(steps)}}

    req = lambda n: {"name": n, "type": "string", "label": n, "required": True}  # noqa: E731
    dispatcher = {"id": "s1", "params": {"target_workflow": "${route.rows_mapped.0.wf}",
                                         "allowed_targets": ["wf_a", "wf_b"]}}
    packs = {"p": {"workflows": [wf("wf_d", steps=[dispatcher]),
                                 wf("wf_a", req("k"), req("x")),
                                 wf("wf_b", req("k"), req("y"))]}}
    fin.widen_contracts(packs)
    a, b = packs["p"]["workflows"][1:]
    assert [(i["name"], i["required"]) for i in a["definition"]["inputs"]] == [
        ("k", True), ("x", True), ("y", False)]
    assert [(i["name"], i["required"]) for i in b["definition"]["inputs"]] == [
        ("k", True), ("y", True), ("x", False)]
    assert b["definition"]["inputs"][-1]["advanced"] is True
    packs["p"]["workflows"][0]["definition"]["steps"][0]["params"]["allowed_targets"].append(
        "wf_unknown")
    with pytest.raises(fin.FinishError, match="wf_unknown"):
        fin.widen_contracts(packs)


def test_the_overlay_provenance_and_declared_gaps_land_in_the_finished_pack(library):
    """spec wf-readiness R-5 / T-5: ``declared_gaps`` is an authored workflow value and a
    table's ``provenance``/``owner`` pass through ``--finish`` as-is (the readiness tool
    reads the FINISHED pack). The shipped HR-H6 overlay carries the table provenance; the
    declared gap is added to a copy of it here (no shipped workflow declares one today)."""
    stem = "hr-h6-social-insurance"
    overlay = _load(cli.AUTHORING_DIR / f"{stem}.json")
    table = next(t for t in overlay["pack"]["tables"] if t["name"] == "hr_leave_type_codes")
    assert (table["provenance"], bool(table["owner"])) == ("synthetic", True)
    authored = copy.deepcopy(overlay)
    gaps = [{"kind": "capability", "owner": "agentos", "text": "synthetic declared gap"}]
    authored["workflows"]["wf_hr_08"]["declared_gaps"] = gaps
    finished = _finish(stem, authored, library)
    wf = {w["id"]: w for w in finished["workflows"]}
    assert wf["wf_hr_08"]["declared_gaps"] == gaps
    assert "declared_gaps" not in wf["wf_hr_12a"]
    for pack in (finished, _load(PACKS / f"{stem}.json")):
        done = next(t for t in pack["tables"] if t["name"] == "hr_leave_type_codes")
        assert (done["provenance"], done["owner"]) == (table["provenance"], table["owner"])


# --- spec hr-bhxh-worker-consolidation R-6: worker identity, per-workflow tenants, fragments
H6 = "hr-h6-social-insurance"
FRAG_WF = "wf_fragment_synthetic"


def _h6_overlay() -> dict:
    """The shipped H6 overlay WITHOUT its include list — each test below names its own
    synthetic fragments (the shipped ones are pinned by the shipped-pack tests)."""
    overlay = copy.deepcopy(_load(cli.AUTHORING_DIR / f"{H6}.json"))
    overlay.pop("include_workflows", None)
    # The shipped overlay holds the generated wf_hr_12 back (deploy:false, consolidation R-13):
    # wf_hr_08 is the one deployed workflow of the draft, so it is the vehicle for the scope tests.
    return overlay


def test_the_shipped_h6_includes_fragments_the_draft_does_not_have():
    included = _included_workflows(H6)
    assert included == {"wf_hr_12a", "wf_hr_12b", "wf_hr_12c", "wf_hr_12d", "wf_hr_12e",
                        "wf_hr_12f"}
    draft_ids = {w["id"] for w in _load(cli.DRAFT_DIR / f"{H6}.json")["workflows"]}
    assert not included & draft_ids
    assert included <= {w["id"] for w in _load(PACKS / f"{H6}.json")["workflows"]}


def _fragment(wf_id: str = FRAG_WF) -> dict:
    """A SYNTHETIC hand-written workflow: one library MCP read + one pack-table lookup."""
    return {"_comment": ["synthetic fragment (test)"],
            "workflow": {"id": wf_id, "version": "1.0.0", "status": "tested", "domain": "hr",
                         "name": "Synthetic fragment", "triggers": [{"kind": "chat"}],
                         "definition": {"workflow_id": wf_id, "inputs": [
                             {"name": "from_date", "type": "date", "required": True}],
                             "steps": [
                                 {"id": "s01_list", "type": "ai_generated", "depends_on": [],
                                  "skill_ref": {"skill_id":
                                                "mcp_lc_inside_hr_get_resigned_employees",
                                                "version": "1.0.0"},
                                  "params": {"from_date": "${from_date}",
                                             "to_date": "${from_date}"}},
                                 {"id": "s02_lookup", "type": "ai_generated",
                                  "depends_on": ["s01_list"],
                                  "skill_ref": {"skill_id": "table_lookup", "version": "1.0.0"},
                                  "inputs": {"rows": "${s01_list.data}",
                                             "reference": "${table.fragment_codes}"},
                                  "params": {"left_on": ["code"], "right_on": ["code"]}}]}},
            "tables": [{"name": "fragment_codes", "version": "1.0.0", "description": "synthetic",
                        "columns": [{"name": "code", "type": "string"}],
                        "rows": [{"code": "A"}]}],
            "mcp_servers": [{"server_key": "lc-inside-hr", "display_name": "Inside (synthetic)",
                             "token_strategy": "user", "transport": "aegis",
                             "delegation_level": "L0", "allow_tools": ["getResignedEmployees"]}],
            "intent_labels": [f"workflow:{wf_id}"],
            "tenants": ["long_chau"]}


def _write(directory: Path, **fragments: dict) -> Path:
    for name, frag in fragments.items():
        (directory / f"{name}.json").write_text(json.dumps(frag, ensure_ascii=False),
                                                encoding="utf-8")
    return directory


def _finish_with(overlay: dict, library, fragments: Path) -> dict:
    return fin.finish(_load(cli.DRAFT_DIR / f"{H6}.json"), overlay, library, _level_of, H6,
                      fragments=fragments)


def test_an_overlay_authors_the_worker_identity_and_department(library):
    overlay = _h6_overlay()
    overlay["pack"]["worker"].update(display_name="An BHXH (synthetic)",
                                     description="Mô tả synthetic", org_unit="hr-operations")
    worker = _finish(H6, overlay, library)["worker"]
    assert (worker["display_name"], worker["description"], worker["org_unit"]) == (
        "An BHXH (synthetic)", "Mô tả synthetic", "hr-operations")
    assert worker["worker_id"] == _load(cli.DRAFT_DIR / f"{H6}.json")["worker"]["worker_id"]
    overlay["pack"]["worker"]["org_unit"] = " "
    with pytest.raises(fin.FinishError, match="non-empty text"):
        _finish(H6, overlay, library)


def test_workflow_tenants_land_in_the_deployment_and_narrow(library, tmp_path):
    everywhere = _fragment()
    everywhere["tenants"] = ["fptshop", "long_chau"]
    _write(tmp_path, frag_a=everywhere)
    overlay = _h6_overlay()
    overlay["include_workflows"] = ["frag_a"]
    overlay["workflows"]["wf_hr_08"]["tenants"] = ["long_chau"]
    pack = _finish_with(copy.deepcopy(overlay), library, tmp_path)
    assert pack["deployment"]["tenants"] == ["fptshop", "long_chau"]
    assert pack["deployment"]["workflow_tenants"] == {"wf_hr_08": ["long_chau"]}
    assert "tenants" not in {k for w in pack["workflows"] for k in w}  # never on the workflow
    # the fragment's scope equals the deployment's tenants ⇒ dropped; with ONLY the scoped
    # workflow deployed the deployment narrows and the scope is implied
    narrowed = _finish(H6, _h6_overlay_scoped(["long_chau"]), library)["deployment"]
    assert (narrowed["tenants"], "workflow_tenants" in narrowed) == (["long_chau"], False)
    # a scope equal to the deployment's tenants is dropped
    overlay["workflows"]["wf_hr_08"]["tenants"] = ["fptshop", "long_chau"]
    assert "workflow_tenants" not in _finish_with(overlay, library, tmp_path)["deployment"]


def _h6_overlay_scoped(tenants: list) -> dict:
    overlay = _h6_overlay()
    overlay["workflows"]["wf_hr_08"]["tenants"] = tenants
    return overlay


@pytest.mark.parametrize(("tenants", "shared", "match"), [
    (["nowhere"], True, "not in deployment.tenants"),
    ([], True, "non-empty"),
    (["long_chau", "long_chau"], True, "distinct"),
    (["long_chau"], False, "ho_shared"),
])
def test_workflow_tenants_are_refused_outside_the_deployment(library, tenants, shared, match):
    overlay = _h6_overlay_scoped(tenants)
    draft = _load(cli.DRAFT_DIR / f"{H6}.json")
    if not shared:
        draft["deployment"]["kind"] = "tenant"
    with pytest.raises(fin.FinishError, match=match):
        fin.finish(draft, overlay, library, _level_of, H6)


def test_an_included_fragment_joins_the_pack_with_its_tables_servers_labels_tenants(
        library, tmp_path):
    second = _fragment("wf_fragment_synthetic_b")  # shares the table + server, identical
    second["tenants"] = ["fptshop", "long_chau"]
    _write(tmp_path, frag_a=_fragment(), frag_b=second)
    overlay = _h6_overlay()
    overlay["include_workflows"] = ["frag_a", "frag_b"]
    pack = _finish_with(copy.deepcopy(overlay), library, tmp_path)
    assert [w["id"] for w in pack["workflows"]] == [
        "wf_hr_08", FRAG_WF, "wf_fragment_synthetic_b"]  # wf_hr_12 is held (R-13)
    assert pack["workflows"][1] == _fragment()["workflow"]  # appended as written
    assert [t["name"] for t in pack["tables"]] == ["hr_leave_type_codes", "fragment_codes"]
    assert [s["server_key"] for s in pack["mcp_servers"]].count("lc-inside-hr") == 1
    assert pack["intent_labels"] == ["workflow:wf_hr_08", f"workflow:{FRAG_WF}",
                                     "workflow:wf_fragment_synthetic_b"]
    # frag_b's scope equals the deployment ⇒ dropped by the narrowing; frag_a's stays
    assert pack["deployment"]["workflow_tenants"] == {FRAG_WF: ["long_chau"]}
    done = {H6: pack}
    fin.derive_dispatch(done)
    fin.widen_contracts(done)
    fin.check_markers(done)
    again = _finish_with(copy.deepcopy(overlay), library, tmp_path)  # idempotent
    assert cli.dump(again) == cli.dump(_finish_with(overlay, library, tmp_path))
    assert again == _finish_with(overlay, library, tmp_path)


def _drop(key):
    return lambda f: f.pop(key)


@pytest.mark.parametrize(("mutate", "match"), [
    (lambda f: f.update(definition={}), "not an authored value"),
    (lambda f: f["workflow"].update(id="wf_hr_08"), "already a workflow"),
    (_drop("tables"), r"binds table\(s\) \['fragment_codes'\]"),
    (_drop("mcp_servers"), "calls server 'lc-inside-hr'"),
    (lambda f: f["mcp_servers"][0].update(allow_tools=["x"]), "outside its allow_tools"),
    (lambda f: f["tables"].append({"name": "hr_leave_type_codes", "rows": []}), "differs"),
    (lambda f: f["workflow"]["definition"]["steps"][0]["params"].update(to_date="TODO_AUTHOR"),
     "author marker"),
    (lambda f: f.update(tenants=["nowhere"]), "not in deployment.tenants"),
    (lambda f: f.update(intent_labels=["workflow:wf_elsewhere"]), "name no workflow"),
    (lambda f: f["workflow"].pop("definition"), "must be a pack workflow"),
])
def test_a_fragment_is_refused_loud(library, tmp_path, mutate, match):
    frag = _fragment()
    mutate(frag)
    _write(tmp_path, frag_a=frag)
    overlay = _h6_overlay()
    overlay["include_workflows"] = ["frag_a"]
    with pytest.raises(fin.FinishError, match=match):
        _finish_with(overlay, library, tmp_path)


def test_a_fragment_binds_another_pack_s_table_only_through_external_tables(library, tmp_path):
    """#2333: a fragment reading a table another pack owns (W2 SR-22/23 → W1's
    ams_required_fields) lists it in ``external_tables`` — the SAME rule as a block's
    (``_pack_from_template_blocks``): not declared and not listed ⇒ refused; listed ⇒ bound by
    name, not copied into the pack; the key never lands on the finished workflow."""
    frag = _fragment()
    frag.pop("tables")
    overlay = _h6_overlay()
    overlay["include_workflows"] = ["frag_a"]
    for listed in (None, ["another_table"]):
        if listed is not None:
            frag["external_tables"] = listed
        _write(tmp_path, frag_a=frag)
        with pytest.raises(fin.FinishError, match=r"binds table\(s\) \['fragment_codes'\]"):
            _finish_with(copy.deepcopy(overlay), library, tmp_path)
    frag["external_tables"] = ["fragment_codes"]
    _write(tmp_path, frag_a=frag)
    pack = _finish_with(copy.deepcopy(overlay), library, tmp_path)
    assert "fragment_codes" not in [t["name"] for t in pack["tables"]]
    assert pack["workflows"][1] == frag["workflow"] and "external_tables" not in pack["workflows"][1]
    frag["external_tables"] = ["fragment_codes", "fragment_codes"]
    _write(tmp_path, frag_a=frag)
    with pytest.raises(fin.FinishError, match="distinct non-empty names"):
        _finish_with(copy.deepcopy(overlay), library, tmp_path)


def test_a_fragment_replaces_a_draft_workflow_only_when_the_overlay_held_it_back(
        library, tmp_path):
    """#2172 (spec ams-sr-13-1): a hand-written body may take over the id of a draft workflow,
    but ONLY one the overlay un-deployed (``deploy: false``): the id is then free, never two
    workflows under one id / Thay workflow nháp chỉ khi overlay đã `deploy: false`."""
    _write(tmp_path, frag_a=_fragment("wf_hr_08"))
    overlay = _h6_overlay()
    overlay["include_workflows"] = ["frag_a"]
    with pytest.raises(fin.FinishError, match="already a workflow"):  # still deployed
        _finish_with(copy.deepcopy(overlay), library, tmp_path)
    overlay["workflows"]["wf_hr_08"] = {"deploy": False}
    pack = _finish_with(overlay, library, tmp_path)
    got = [w for w in pack["workflows"] if w["id"] == "wf_hr_08"]
    assert len(got) == 1 and got[0]["name"] == "Synthetic fragment"
    assert pack["intent_labels"].count("workflow:wf_hr_08") == 1


@pytest.mark.parametrize(("include", "match"), [
    (["missing"], "no fragment file"),
    (["../frag_a"], "file stem"),
    (["frag_a", "frag_a"], "distinct"),
    ("frag_a", "distinct"),
    (["frag_a", "frag_b"], "differs"),  # same server_key, different entry
])
def test_an_include_list_is_refused_loud(library, tmp_path, include, match):
    other = _fragment("wf_fragment_synthetic_b")
    other["mcp_servers"][0]["display_name"] = "Inside (another)"
    _write(tmp_path, frag_a=_fragment(), frag_b=other)
    overlay = _h6_overlay()
    overlay["include_workflows"] = include
    with pytest.raises(fin.FinishError, match=match):
        _finish_with(overlay, library, tmp_path)


def test_an_authored_null_removes_the_generated_input_key(library):
    """spec access-request-chat-self-service OQ-7 / R-21: SR-10.1's ``issue_key`` is the
    access-request ticket, so the overlay nulls the generated link derive and pattern — the
    finish DROPS those keys (a ``null`` never reaches ``pack_checks.check_derive_declarations``)
    while the generated derives of its partners stay."""
    stem = "ams-w6-access-config-admin"
    pack = _finish(stem, _load(cli.AUTHORING_DIR / f"{stem}.json"), library)
    sr10 = next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_10_1")
    inputs = {i["name"]: i for i in sr10["definition"]["inputs"]}
    assert not any(v is None for i in inputs.values() for v in i.values())
    assert not {"x-agentos-derive", "pattern", "x-agentos-pattern-reason"} & set(
        inputs["issue_key"])
    assert "from_slot" in inputs["project_key"]["x-agentos-derive"]
    assert "from_tool" in inputs["issue_type"]["x-agentos-derive"]
    merged = fin._merge_inputs([{"name": "a", "type": "string", "pattern": "^x$"}],
                               [{"name": "a", "pattern": None}], "w")
    assert merged == [{"name": "a", "type": "string"}]
    # Only an AUTHORED null removes a key: a generated null is left for the loader to judge.
    kept = fin._merge_inputs([{"name": "b", "type": "string", "default": None}],
                             [{"name": "b", "label": "B"}], "w")
    assert kept == [{"name": "b", "type": "string", "default": None, "label": "B"}]


def test_a_derive_read_on_a_server_no_step_calls_needs_a_declared_read_server(library):
    """spec access-request-chat-self-service R-21: the ticket-envelope derive reads
    ``jira-requester-read`` (no step calls it). The finish installs it from the generator
    config ``workflow_inputs.read_servers`` with exactly the tools the data reads; an
    undeclared server stays refused; a declared one a step ALSO calls is one server with the
    declared identity and the union of the tools (INC-08.1 reads the ticket in a step)."""
    from _pack_from_template_source import load_config

    declared = load_config()["workflow_inputs"]["read_servers"]
    stem = "ams-w7-data-export"
    pack = _finish(stem, _load(cli.AUTHORING_DIR / f"{stem}.json"), library)
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert servers["jira-requester-read"] == {"server_key": "jira-requester-read",
                                              **declared["jira-requester-read"],
                                              "allow_tools": ["jira_get_issue"]}
    assert servers["jira-requester-read"]["token_strategy"] == "runner_pat"
    assert [s["server_key"] for s in pack["mcp_servers"]] == sorted(servers)
    draft = _load(cli.DRAFT_DIR / f"{stem}.json")
    draft["workflows"] = [{**pack["workflows"][0]}]
    with pytest.raises(fin.FinishError, match="no deployed step calls"):
        fin._servers(draft, library, _level_of, {})
    # a step that calls the declared server: its identity is the declared one, the tools unite
    both = _load(cli.DRAFT_DIR / "ams-w2-order-payment-investigation.json")
    wf = next(w for w in both["workflows"] if w["id"] == "wf_ams_inc_08_1")
    called = {s["server_key"]: s for s in fin._servers(
        {**both, "workflows": [wf]}, library, _level_of, declared)}
    assert called["jira-requester-read"] == {"server_key": "jira-requester-read",
                                             **declared["jira-requester-read"],
                                             "allow_tools": ["jira_get_issue"]}
    assert called["jira-requester-read"]["token_strategy"] == "runner_pat"
