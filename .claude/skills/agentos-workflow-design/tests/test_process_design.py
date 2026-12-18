"""Tests of the agentos-workflow-design skill scripts — no infrastructure, stdlib + pytest.

They read the packs shipped in the repo (the same files the scripts read) and write only
under pytest's tmp_path. Spec agentos-process-design-skill T-3, T-4, T-5. Brief, similar,
draft pack, spec and flows; the live catalog, questions and status are in
test_process_design_pages.py.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _repo  # noqa: E402
import _spec_brief  # noqa: E402
import _spec_flow  # noqa: E402
import draft_pack  # noqa: E402
import similar  # noqa: E402
from _common import BRIEF, READINESS, REPO, _wf, run  # noqa: E402

# ── brief (R-1) ─────────────────────────────────────────────────────────────


def test_the_fixture_brief_is_valid(brief):
    assert _repo.validate_brief(brief) is brief


def test_missing_fields_become_one_list_of_questions(brief):
    for key in ("trigger", "outcomes", "data_purpose"):
        brief.pop(key)
    with pytest.raises(_repo.BriefError) as exc:
        _repo.validate_brief(brief)
    schema = _repo.load_schema()["properties"]
    assert exc.value.questions == [
        schema[k]["x-question"] for k in ("data_purpose", "trigger", "outcomes")
    ]


@pytest.mark.parametrize(
    ("mutate", "problem"),
    [
        (lambda b: b["steps"][0].pop("copy_from"), "kind=skill needs skill_id or copy_from"),
        (lambda b: b["steps"][6].pop("need"), "kind=need needs need"),
        (lambda b: b["steps"][1].update(depends_on=["s99_nowhere"]), "unknown step 's99_nowhere'"),
        (lambda b: b["steps"].append(dict(b["steps"][0])), "duplicate step id"),
        (lambda b: b["inputs"][0].pop("copy_from"), "inputs[0].label: missing"),
        (lambda b: b.update(slug="Không-ASCII"), "does not match"),
        (lambda b: b.update(extra=1), "$.extra: unknown field"),
    ],
)
def test_a_broken_brief_is_refused_with_the_reason(brief, mutate, problem):
    mutate(brief)
    with pytest.raises(_repo.BriefError) as exc:
        _repo.validate_brief(brief)
    assert any(problem in p for p in exc.value.problems), exc.value.problems


# ── similar (R-2) ───────────────────────────────────────────────────────────


def test_sr_22_1_and_22_2_rank_top_for_sr_22_3_even_unnamed(repo, brief):
    brief.pop("references")
    ranked = [r["wf_id"] for r in similar.rank_workflows(repo, brief, [], top=4)]
    assert {"wf_ams_sr_22_1", "wf_ams_sr_22_2"} <= set(ranked)
    assert ranked[0] == "wf_ams_sr_22_3"  # redesign: its own steps are the closest model


def test_a_table_read_through_input_options_counts_as_shared(repo, brief):
    mine = similar.brief_features(repo, brief)
    assert "ams_monitors" in mine["tables"]
    assert "ams_monitors" in repo.features("wf_ams_sr_22_1")["tables"]  # x-agentos-options-from


def test_named_workflows_come_first_and_ci_only_ones_are_listed(repo, brief):
    ci = [{"workflow_id": "wf_ci_only_einvoice.long_chau", "name": "Kiểm tra hoá đơn điện tử"}]
    brief["references"] = ["wf_ams_sr_22_2"]
    rows = similar.rank_workflows(repo, brief, ci, top=200)
    assert rows[0]["wf_id"] == "wf_ams_sr_22_3" and rows[0]["target"]
    assert rows[1]["wf_id"] == "wf_ams_sr_22_2" and rows[1]["named_by_user"]
    ci_row = next(r for r in rows if r["wf_id"] == "wf_ci_only_einvoice")
    assert ci_row["where"] == "ci" and ci_row["score"] > 0


def test_skill_search_finds_the_invoice_read_skill(repo):
    rows = similar.search_skills(repo, "hoá đơn điện tử RSA", None, [], top=10)
    assert "mcp_lc_rsa_order_invoice_read_get_order_invoice" in [r["skill_id"] for r in rows]
    only = similar.search_skills(repo, "", "lc-rsa-order-read", [], top=50)
    assert only and {r["server"] for r in only} == {"lc-rsa-order-read"}


# ── draft pack (R-3) ────────────────────────────────────────────────────────


def test_a_need_step_is_one_declared_gap_and_its_dependents_wait_on_its_deps(repo, brief):
    pack = draft_pack.build_pack(repo, brief)
    wf = _wf(pack, "wf_ams_sr_22_3")
    ids = [s["id"] for s in wf["definition"]["steps"]]
    assert "s02x_check_tax_portal" not in ids
    assert wf["declared_gaps"] == [
        {
            "kind": "capability",
            "owner": "mcp_team",
            "text": "Bước s02x_check_tax_portal (Đối chiếu hoá đơn trên cổng thuế): chưa có "
            "tool đọc hoá đơn trên cổng Tổng cục Thuế qua aegis",
        }
    ]
    after = next(s for s in wf["definition"]["steps"] if s["id"] == "s02b_invoice_facts")
    assert after["depends_on"] == ["s02a_get_order_invoice"]


def test_copied_steps_and_inputs_are_the_shipped_ones(repo, brief):
    wf = _wf(draft_pack.build_pack(repo, brief), "wf_ams_sr_22_3")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s00m_monitor_email")
    src = repo.step("wf_ams_sr_22_1.s00m_monitor_email")
    assert step["skill_ref"] == src["skill_ref"] and step["params"] == src["params"]
    assert step["depends_on"] == []
    monitor = next(i for i in wf["definition"]["inputs"] if i["name"] == "monitor")
    assert monitor["x-agentos-options-from"]["table"] == "ams_monitors"


def test_an_existing_workflow_keeps_its_pack_its_status_and_golden(repo, brief):
    pack = draft_pack.build_pack(repo, brief)
    shipped = repo.workflows["wf_ams_sr_22_3"]
    wf = _wf(pack, "wf_ams_sr_22_3")
    assert wf["version"] == draft_pack._bump_minor(shipped["version"])
    assert wf["status"] == shipped["status"] and wf["golden"] == shipped["golden"]
    assert wf["intent"] == shipped["intent"]
    assert [w["id"] for w in pack["workflows"]] == [
        w["id"] for w in repo.packs[brief["pack_id"]]["workflows"]
    ]


def test_a_table_shipped_by_another_pack_is_checked_not_copied(repo, brief):
    pack = draft_pack.build_pack(repo, brief)
    base = repo.packs[brief["pack_id"]]
    assert [t["name"] for t in pack.get("tables") or []] == [
        t["name"] for t in base.get("tables") or []
    ]
    brief["tables"] = ["no_such_table"]
    with pytest.raises(draft_pack.DraftError, match="no_such_table"):
        draft_pack.build_pack(repo, brief)


def test_an_unknown_skill_or_copy_source_is_refused_never_invented(repo, brief):
    bad = copy.deepcopy(brief)
    bad["steps"][3] = {"id": "s01a_x", "title": "x", "kind": "skill", "skill_id": "mcp_nope"}
    with pytest.raises(draft_pack.DraftError, match="mcp_nope"):
        draft_pack.build_pack(repo, bad)
    brief["steps"][0]["copy_from"] = "wf_ams_sr_22_1.s99_none"
    with pytest.raises(draft_pack.DraftError, match="s99_none"):
        draft_pack.build_pack(repo, brief)


def test_a_new_pack_gets_a_skeleton_and_a_worker_gap(repo, brief):
    brief.update(pack_id="ams-new-process-pack", wf_id="wf_ams_new_check")
    brief["steps"] = [
        s for s in brief["steps"] if not s.get("copy_from", "").startswith("wf_ams_sr_22_3")
    ]
    brief["inputs"] = [brief["inputs"][2]]
    pack = draft_pack.build_pack(repo, brief)
    wf = _wf(pack, "wf_ams_new_check")
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": ["long_chau"]}
    assert pack["intent_labels"] == ["workflow:wf_ams_new_check"]
    assert {s["server_key"] for s in pack["mcp_servers"]} == {"jira"}
    assert wf["version"] == "0.1.0" and wf["status"] == "tested"
    assert [g["owner"] for g in wf["declared_gaps"]] == ["mcp_team", "builder"]


def test_a_chain_of_need_steps_and_a_need_step_first_rewire_to_real_steps(repo, brief):
    need = {"kind": "need", "need": {"kind": "other", "owner": "builder", "text": "x"}}
    brief["steps"].insert(0, {"id": "s00_first_need", "title": "n0", **need})
    i = next(i for i, s in enumerate(brief["steps"]) if s["id"] == "s02x_check_tax_portal")
    brief["steps"].insert(i + 1, {"id": "s02y_second_need", "title": "n2", **need})
    wf = _wf(draft_pack.build_pack(repo, brief), "wf_ams_sr_22_3")
    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    assert steps["s00a_jira_get_issue"]["depends_on"] == []
    assert steps["s02b_invoice_facts"]["depends_on"] == ["s02a_get_order_invoice"]
    assert len(wf["declared_gaps"]) == 3


def test_a_dependency_on_a_later_need_step_is_rewired_in_any_order(repo, brief):
    brief["steps"][1]["depends_on"] = ["s02x_check_tax_portal"]
    wf = _wf(draft_pack.build_pack(repo, brief), "wf_ams_sr_22_3")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s00m_monitor_email")
    assert step["depends_on"] == ["s02a_get_order_invoice"]  # the need step's own dependency


def test_a_copied_step_waits_on_what_its_source_waits_on(repo, brief):
    wf = _wf(draft_pack.build_pack(repo, brief), "wf_ams_sr_22_3")
    for step in wf["definition"]["steps"]:
        src = next(s for s in brief["steps"] if s["id"] == step["id"])
        if "depends_on" not in src:  # not given in the brief ⇒ the copy source's, not "previous"
            assert step["depends_on"] == repo.step(src["copy_from"])["depends_on"], step["id"]


def test_a_copied_step_whose_source_needs_a_missing_step_is_refused(repo, brief):
    brief["steps"] = [s for s in brief["steps"] if s["id"] != "s01a_get_order_history"]
    with pytest.raises(draft_pack.DraftError, match="give depends_on"):
        draft_pack.build_pack(repo, brief)


def _keep_brief(brief: dict) -> dict:
    brief.update(base="keep", inputs=[], remove=["s03e_handoff"])
    brief["steps"] = [
        {
            "id": "s00m_monitor_email",
            "title": "Email Monitor",
            "kind": "skill",
            "copy_from": "wf_ams_sr_22_1.s00m_monitor_email",
            "after": "s00a_jira_get_issue",
        },
        {
            "id": "s02x_check_tax_portal",
            "title": "Cổng thuế",
            "kind": "need",
            "after": "s02b_invoice_facts",
            "depends_on": ["s02b_invoice_facts"],
            "need": {"kind": "capability", "owner": "mcp_team", "text": "chưa có tool"},
        },
    ]
    return brief


def test_keep_mode_edits_the_shipped_workflow_without_listing_it(repo, brief):
    shipped = repo.steps("wf_ams_sr_22_3")
    wf = _wf(draft_pack.build_pack(repo, _keep_brief(brief)), "wf_ams_sr_22_3")
    ids = [s["id"] for s in wf["definition"]["steps"]]
    expected = [s["id"] for s in shipped if s["id"] != "s03e_handoff"]
    expected.insert(expected.index("s00a_jira_get_issue") + 1, "s00m_monitor_email")
    assert ids == expected
    kept = {s["id"]: s for s in wf["definition"]["steps"]}
    for s in shipped:  # kept steps keep their dependencies
        if s["id"] in kept:
            assert kept[s["id"]]["depends_on"] == s.get("depends_on", [])
    assert wf["definition"]["inputs"] == repo.workflows["wf_ams_sr_22_3"]["definition"]["inputs"]
    assert [g["owner"] for g in wf["declared_gaps"]] == ["mcp_team"]


def test_keep_mode_refuses_unknown_targets(repo, brief):
    brief = _keep_brief(brief)
    brief["remove"] = ["s99_none"]
    with pytest.raises(draft_pack.DraftError, match="s99_none"):
        draft_pack.build_pack(repo, brief)
    brief["remove"], brief["steps"][0]["after"] = [], "s98_none"
    with pytest.raises(draft_pack.DraftError, match="s98_none"):
        draft_pack.build_pack(repo, brief)
    brief["wf_id"] = "wf_ams_not_shipped"
    with pytest.raises(draft_pack.DraftError, match="not shipped"):
        draft_pack.build_pack(repo, brief)


def test_keep_and_after_and_remove_need_base_keep(brief):
    brief["remove"] = ["s01a_get_order_history"]
    with pytest.raises(_repo.BriefError, match="only with base=keep"):
        _repo.validate_brief(brief)


def test_a_ci_version_ahead_of_the_pack_lifts_the_draft_and_is_a_gap(repo, brief):
    shipped = repo.workflows["wf_ams_sr_22_3"]["version"]
    wf = _wf(draft_pack.build_pack(repo, brief, ci_version="9.4.1"), "wf_ams_sr_22_3")
    assert wf["version"] == "9.5.0"
    assert any("CI chạy 9.4.1" in g["text"] and shipped in g["text"] for g in wf["declared_gaps"])
    same = _wf(draft_pack.build_pack(repo, brief, ci_version=shipped), "wf_ams_sr_22_3")
    assert not any("CI chạy" in g["text"] for g in same.get("declared_gaps") or [])


def test_an_existing_definition_keeps_what_the_brief_does_not_rebuild(repo, brief):
    shipped = repo.workflows["wf_ams_sr_22_3"]["definition"]
    wf = _wf(draft_pack.build_pack(repo, brief), "wf_ams_sr_22_3")
    for key in ("mcp_server_strategies", "result_steps"):
        assert wf["definition"][key] == shipped[key]


def test_shipped_triggers_of_the_same_kind_are_kept_without_a_gap(repo, brief):
    wf_id = next(
        w for w, x in repo.workflows.items() if any(t["kind"] == "ticket" for t in x["triggers"])
    )
    brief.update(wf_id=wf_id, pack_id=repo.wf_pack[wf_id], trigger={"kind": "ticket"})
    brief["steps"] = [s for s in brief["steps"] if s["kind"] == "need"]
    brief["inputs"] = []
    wf = _wf(draft_pack.build_pack(repo, brief), wf_id)
    assert wf["triggers"] == repo.workflows[wf_id]["triggers"]
    assert all("Trigger" not in g["text"] for g in wf["declared_gaps"])


def test_a_workflow_id_shipped_by_another_pack_is_refused(repo, brief):
    brief["pack_id"] = "ams-w1-ticket-coordination"
    with pytest.raises(draft_pack.DraftError, match="one workflow id, one pack"):
        draft_pack.build_pack(repo, brief)


def test_an_api_error_saved_as_a_page_is_refused_not_read_as_empty(tmp_path):
    err = tmp_path / "ci.json"
    err.write_text(json.dumps({"http_status": 401, "title": "Unauthorized"}), encoding="utf-8")
    with pytest.raises(ValueError, match="not an API page"):
        similar._pages([err])
    err.write_text(json.dumps({"items": [{"id": "wf_a.long_chau"}]}), encoding="utf-8")
    assert similar._pages([err]) == [{"id": "wf_a.long_chau"}]


def test_cli_writes_the_draft_and_reports_bad_briefs(tmp_path):
    out = tmp_path / "pack.json"
    ok = run("draft_pack.py", "--brief", str(BRIEF), "--out", str(out))
    assert ok.returncode == 0, ok.stderr
    assert json.loads(ok.stdout)["declared_gaps"] == 1 and out.is_file()
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"slug": "x"}), encoding="utf-8")
    refused = run("draft_pack.py", "--brief", str(bad), "--out", str(tmp_path / "n.json"))
    assert refused.returncode == 4 and "questions" in refused.stderr
    assert not (tmp_path / "n.json").exists()


# ── spec (R-4, R-5) ─────────────────────────────────────────────────────────


def _lint(*findings: tuple[str, str, str]) -> dict:
    return {
        "ok": False,
        "packs": [{"findings": [dict(check=c, where=w, message=m) for c, w, m in findings]}],
    }


def test_lint_delta_keeps_only_findings_the_shipped_pack_does_not_have():
    old = ("golden", "$.workflows[1]", "no golden")
    new = ("tables", "$.tables[3]", "twice")
    assert _spec_brief.lint_delta(_lint(old, new), _lint(old)) == [
        {"check": "tables", "where": "$.tables[3]", "message": "twice"}
    ]


def test_spec_has_the_nine_sections_and_gap_counts_equal_readiness(tmp_path, brief):
    out = tmp_path / "spec.html"
    res = run(
        "gen_spec.py",
        "--repo",
        str(REPO),
        "--brief",
        str(BRIEF),
        "--readiness",
        str(READINESS),
        "--out-spec",
        str(out),
    )
    assert res.returncode == 0, res.stderr
    html = out.read_text(encoding="utf-8")
    assert [h for h in _spec_sections(html)] == [
        "Changelog",
        "Context",
        "Requirements",
        "Design",
        "Tasks",
        "Verification",
        "Open Questions",
        "References",
        "Reviewer Log",
    ]
    rep = json.loads(READINESS.read_text(encoding="utf-8"))
    gaps = _spec_brief.open_gaps(rep)
    for owner, label in _spec_brief.OWNERS.items():
        mine = [g for g in gaps if g["owner"] == owner]
        if mine:  # no base: every gap is new
            n_missing = sum(g["status"] == "missing" for g in mine)
            n_unknown = sum(g["status"] == "unknown" for g in mine)
            assert (
                f"<tr><td>{label}</td><td>{n_missing}</td><td>{n_unknown}</td><td>0</td></tr>"
                in html
            )
    missing = {(g["layer"], g["subject"]) for g in rep["gaps"] if g["status"] == "missing"}
    assert html.count("Đặt hàng: ") == len(missing)
    assert 'data-status="clarify"' in html  # unknown gaps ⇒ open questions
    assert "Trạng thái: Cần làm rõ thêm" in html and "CẦN LÀM RÕ THÊM" in html
    assert all(f"<code>{s['id']}</code>" in html for s in brief["steps"])


def test_spec_is_never_overwritten_and_needs_matching_readiness(tmp_path, brief):
    out = tmp_path / "spec.html"
    out.write_text("approved", encoding="utf-8")
    args = ["--repo", str(REPO), "--brief", str(BRIEF), "--readiness", str(READINESS)]
    res = run("gen_spec.py", *args, "--out-spec", str(out))
    assert res.returncode == 4 and out.read_text(encoding="utf-8") == "approved"
    brief["wf_id"] = "wf_other"
    other = tmp_path / "other.json"
    other.write_text(json.dumps(brief), encoding="utf-8")
    res = run(
        "gen_spec.py",
        "--repo",
        str(REPO),
        "--brief",
        str(other),
        "--readiness",
        str(READINESS),
        "--out-spec",
        str(tmp_path / "x.html"),
    )
    assert res.returncode == 4 and "readiness is for" in res.stderr


def test_brief_text_is_escaped_in_the_spec_and_a_bad_brief_is_refused(tmp_path, brief):
    evil = "<script>alert(1)</script> ${table.x}"
    brief["request"] = evil
    brief["steps"][0]["title"] = evil
    path = tmp_path / "b.json"
    path.write_text(json.dumps(brief), encoding="utf-8")
    out = tmp_path / "spec.html"
    args = ["--repo", str(REPO), "--readiness", str(READINESS)]
    res = run("gen_spec.py", *args, "--brief", str(path), "--out-spec", str(out))
    assert res.returncode == 0, res.stderr
    html = out.read_text(encoding="utf-8")
    assert "<script>alert" not in html and "${table.x}" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    brief.pop("outcomes")
    path.write_text(json.dumps(brief), encoding="utf-8")
    res = run("gen_spec.py", *args, "--brief", str(path), "--out-spec", str(tmp_path / "y.html"))
    assert res.returncode == 4 and "brief invalid" in res.stderr
    assert not (tmp_path / "y.html").exists()


def _spec_sections(html: str) -> list[str]:
    import re

    return re.findall(r"<h2>([^<]*)</h2>", html)


def test_tenants_must_be_shipped_by_the_pack_and_scope_the_workflow(repo, brief):
    pack = draft_pack.build_pack(repo, brief)
    assert pack["deployment"]["workflow_tenants"]["wf_ams_sr_22_3"] == ["long_chau"]
    brief["tenants"] = ["long_chau", "no_such_tenant"]
    with pytest.raises(draft_pack.DraftError, match="ships to tenants"):
        draft_pack.build_pack(repo, brief)


def test_a_copy_source_on_an_approval_or_need_step_is_refused(brief):
    brief["steps"][6]["copy_from"] = "wf_ams_sr_22_1.s00a_jira_get_issue"
    with pytest.raises(_repo.BriefError, match="takes no skill_id or copy_from"):
        _repo.validate_brief(brief)


def test_models_can_be_ranked_from_a_brief_still_being_written(tmp_path):
    draft = tmp_path / "brief.json"
    draft.write_text(
        json.dumps(
            {
                "name": "Kiểm tra thông tin xuất hoá đơn điện tử đơn hàng",
                "description": "ticket nhờ kiểm tra hoá đơn điện tử",
            }
        ),
        encoding="utf-8",
    )
    res = run("similar.py", "workflows", "--brief", str(draft), "--top", "3")
    assert res.returncode == 0, res.stderr
    assert "wf_ams_sr_22_3" in [r["wf_id"] for r in json.loads(res.stdout)]
    draft.write_text(json.dumps({"name": 3}), encoding="utf-8")  # present but wrong: refused
    assert run("similar.py", "workflows", "--brief", str(draft)).returncode == 4


def test_specs_naming_the_workflow_are_a_note_most_mentions_first(tmp_path):
    out = tmp_path / "spec.html"
    args = ["--repo", str(REPO), "--brief", str(BRIEF), "--readiness", str(READINESS)]
    res = run("gen_spec.py", *args, "--out-spec", str(out))
    assert res.returncode == 0 and "docs/specs/ams-sr-22-3-aegis.html" in res.stderr
    html = out.read_text(encoding="utf-8")
    assert "Spec đã nhắc workflow này" in html and "ams-sr-22-3-aegis.html" in html


def test_gaps_already_in_the_shipped_workflow_are_not_ordered_again(tmp_path):
    rep = json.loads(READINESS.read_text(encoding="utf-8"))
    base = copy.deepcopy(rep)
    first = next(g for g in rep["gaps"] if g["status"] == "missing")
    base["gaps"] = [first]
    path = tmp_path / "base.json"
    path.write_text(json.dumps(base), encoding="utf-8")
    out = tmp_path / "spec.html"
    draft = tmp_path / "pack.json"
    assert run("draft_pack.py", "--brief", str(BRIEF), "--out", str(draft)).returncode == 0
    res = run(
        "gen_spec.py",
        "--repo",
        str(REPO),
        "--brief",
        str(BRIEF),
        "--readiness",
        str(READINESS),
        "--readiness-base",
        str(path),
        "--draft",
        str(draft),
        "--out-spec",
        str(out),
    )
    assert res.returncode == 0, res.stderr
    html = out.read_text(encoding="utf-8")
    missing = {(g["layer"], g["subject"]) for g in rep["gaps"] if g["status"] == "missing"}
    assert html.count("Đặt hàng: ") == len(missing) - 1
    assert f"--pack {draft} --workflow wf_ams_sr_22_3" in html
    assert "Đã thiếu từ trước ở bản đang chạy (" in html


def test_removing_a_step_another_step_reads_is_refused(repo, brief):
    brief = _keep_brief(brief)
    brief["remove"] = ["s02e_buyer_facts"]  # s03a_detect reads it: its rows would vanish
    with pytest.raises(draft_pack.DraftError, match="reads step"):
        draft_pack.build_pack(repo, brief)


def test_a_copied_step_must_not_read_steps_of_its_source_workflow_unless_renamed(repo, brief):
    src = repo.step("wf_ams_sr_22_1.s03ba_team_pic")
    reads = draft_pack._step_refs(src, {x["id"] for x in repo.steps("wf_ams_sr_22_1")})
    missing = sorted(reads - {s["id"] for s in brief["steps"]})
    assert missing  # it reads SR-22.1 steps the fixture brief does not have
    brief["steps"].append(
        {
            "id": "s03ba_team_pic",
            "title": "Team PIC",
            "kind": "skill",
            "copy_from": "wf_ams_sr_22_1.s03ba_team_pic",
            "depends_on": ["s02b_invoice_facts"],
        }
    )
    with pytest.raises(draft_pack.DraftError, match="reads step"):
        draft_pack.build_pack(repo, brief)
    brief["steps"][-1]["rename"] = {r: "s02b_invoice_facts" for r in missing}
    wf = _wf(draft_pack.build_pack(repo, brief), "wf_ams_sr_22_3")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s03ba_team_pic")
    assert draft_pack._step_refs(step, set(missing)) == set()


def test_keep_mode_takes_what_the_repo_knows_and_asks_only_the_rest(repo):
    raw = {
        "slug": "x",
        "request": "r",
        "wf_id": "wf_ams_sr_22_3",
        "base": "keep",
        "steps": [],
        "outcomes": [{"code": "ok", "text": "t"}],
    }
    full = _repo.complete_brief(repo, raw)
    assert _repo.validate_brief(full) is full
    shipped = repo.workflows["wf_ams_sr_22_3"]
    assert full["tenants"] == ["long_chau"] and full["name"] == shipped["name"]
    assert full["trigger"]["kind"] == shipped["triggers"][0]["kind"]
    raw.pop("outcomes")
    with pytest.raises(_repo.BriefError) as exc:
        _repo.validate_brief(_repo.complete_brief(repo, raw))
    assert len(exc.value.questions) == 1  # only what the repo cannot know


# ── flows (B 2026-12-14: main flow + one flow per sub-process, ops grouped) ─────


def _shown(repo, brief) -> list[dict]:
    draft = _wf(draft_pack.build_pack(repo, brief), brief["wf_id"])
    return _spec_brief.display_steps(brief, draft)


def test_consecutive_ops_steps_are_one_node_and_milestones_stay_alone(repo, brief):
    brief.update(base="keep", inputs=[])  # SR-22.3 as shipped: ops in a row (s02b, s02c)
    brief["steps"] = [s for s in brief["steps"] if s["kind"] == "need"]
    shown = _shown(repo, brief)
    html = _spec_flow.flow(shown, repo)
    nodes = html.count('class="fnode')
    assert nodes < len(shown)  # something was grouped
    roles = [_spec_flow.role(s, repo)[0] for s in shown]
    runs = sum(1 for i, r in enumerate(roles) if r == "ops" and i and roles[i - 1] == "ops")
    assert "Xử lý nội bộ · " in html and runs > 0
    for s in shown:  # a need step is always its own node, in red
        if s["kind"] == "need":
            assert f'<span class="t">{s["id"]}</span>' in html
    assert 'class="fnode bad"' in html


def test_a_handoff_draws_the_sub_process_compact_under_the_main_flow(repo, brief):
    shown = _shown(repo, brief)
    shown.append(
        {
            "id": "s09_handoff",
            "title": "Chuyển W1-02",
            "kind": "kept",
            "_def": {
                "skill_ref": {"skill_id": "workflow_handoff"},
                "params": {"target_workflow": "wf_ams_w1_02"},
            },
        }
    )
    html = _spec_flow.flows_html(shown, repo)
    main, _, sub = html.partition("Quy trình con:")
    assert "wf_ams_w1_02" in sub and "gọi từ <code>s09_handoff</code>" in sub
    assert 'style="border-style:dashed"' in main
    sub_steps = repo.steps("wf_ams_w1_02")
    milestones = [
        s for s in sub_steps if _spec_flow.role({**s, "_def": s}, repo)[0] in _spec_flow.MILESTONES
    ]
    sub_nodes = sub.count('class="fnode')
    assert len(milestones) <= sub_nodes < len(sub_steps)  # compact: fewer nodes than steps


def test_steps_that_run_side_by_side_are_never_one_node():
    def ops(i, deps):
        return {
            "id": i,
            "title": i,
            "kind": "kept",
            "depends_on": deps,
            "_def": {"skill_ref": {"skill_id": "column_derive"}},
        }

    # a → (b ∥ c), c → d: b and c run side by side, c and d one after the other
    steps = [ops("a", []), ops("b", ["a"]), ops("c", ["a"]), ops("d", ["c"])]
    runs = [[s["id"] for s in run] for _, run in _spec_flow.segments(steps, None)]
    assert runs == [["a"], ["b"], ["c", "d"]]  # a branches: never merged with b
    # e waits on d AND on b (another branch): joining d's node would hide that it waits for b
    steps2 = [*steps, ops("e", ["d", "b"])]
    assert [[s["id"] for s in r] for _, r in _spec_flow.segments(steps2, None)][-1] == ["e"]
    # without any dependency data the page order is the only order: one node
    flat = [{**s, "depends_on": []} for s in steps]
    assert [len(r) for _, r in _spec_flow.segments(flat, None)] == [4]


def test_a_dynamic_or_unknown_sub_process_is_named_not_drawn(repo):
    steps = [
        {
            "id": "s1",
            "title": "x",
            "kind": "kept",
            "_def": {
                "skill_ref": {"skill_id": "workflow_handoff"},
                "params": {"target_workflow": "${s0.rows_mapped.0.workflow_id}"},
            },
        },
        {
            "id": "s2",
            "title": "y",
            "kind": "kept",
            "_def": {
                "skill_ref": {"skill_id": "workflow_handoff"},
                "params": {"target_workflow": "wf_not_in_repo"},
            },
        },
    ]
    assert [(t, how) for t, how, _ in _spec_flow.subprocesses(steps, repo)] == [
        ("${s0.rows_mapped.0.workflow_id}", "dynamic"),
        ("wf_not_in_repo", "unknown"),
    ]
    html = _spec_flow.flows_html(steps, repo)
    assert "đích chọn lúc chạy" in html and "không có trong pack của repo" in html


def test_the_generated_spec_carries_the_flows(tmp_path, brief):
    draft = tmp_path / "pack.json"
    assert run("draft_pack.py", "--brief", str(BRIEF), "--out", str(draft)).returncode == 0
    out = tmp_path / "spec.html"
    res = run(
        "gen_spec.py",
        "--repo",
        str(REPO),
        "--brief",
        str(BRIEF),
        "--readiness",
        str(READINESS),
        "--draft",
        str(draft),
        "--out-spec",
        str(out),
    )
    assert res.returncode == 0, res.stderr
    html = out.read_text(encoding="utf-8")
    assert "Luồng chính" in html
    assert 'class="fnode bad"' in html  # the need step
