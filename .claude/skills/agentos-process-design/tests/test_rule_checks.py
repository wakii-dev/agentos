"""Rules checked on real rows, the draft against the running version, tool fields, runs
started by someone else (spec agentos-process-design-skill R-20…R-25, #3234).

The rows copy the HR-12a case that started this: a run ended with the right conclusion
while one branch of the formula was wrong. All data here is invented.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from test_api_mode import BRIEF, SCRIPTS, _next_text, _round, ok, run
from test_api_runs import STATE, _edit_draft, _runs, state, work  # noqa: F401 - fixture

sys.path.insert(0, str(SCRIPTS))
import _rule_cases as rules  # noqa: E402
import _tool_fields as tool_fields  # noqa: E402
from _repo import BriefError, validate_brief  # noqa: E402
from compare_runs import compare  # noqa: E402

ROWS = [
    {"code": "A1", "rate": "32PT", "dual": False, "plan": "GH"},
    {"code": "A2", "rate": "0PT", "dual": False, "plan": "GH"},  # wrong: must stay blank
]
CASES = [
    {"id": "RC-1", "step": "s02_facts", "when": {"rate": "32PT"}, "then": {"plan": "GH"}},
    {"id": "RC-2", "step": "s02_facts", "when": {"rate": "0PT"}, "then": {"plan": "<blank>"}},
    {"id": "RC-3", "step": "s02_facts", "when": {"rate": "<blank>"}, "then": {"plan": "GH"}},
]


def _brief(key: str, cases: list[dict] = CASES, **extra) -> dict:
    outcome = {**BRIEF["outcomes"][0], "test_inputs": {"issue_key": key}}
    return {**BRIEF, "outcomes": [outcome], "rule_cases": cases, **extra}


def _key(rows: list[dict], kind: str = "ROWS") -> str:
    return f"{kind}:{json.dumps(rows, ensure_ascii=False)}"


def _save(w: Path, brief: dict) -> None:
    (w / "brief.json").write_text(json.dumps(brief, ensure_ascii=False), encoding="utf-8")


def _report(w: Path) -> dict:
    return json.loads((w / "runs-check.json").read_text(encoding="utf-8"))


def _steps(outputs) -> dict:
    return {"steps": [{"step_id": "s02_facts", "outputs": outputs}]}


# ── values and rows ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("actual", "wanted", "expected"),
    [
        (None, None, True),
        ("", None, False),
        (False, None, False),
        (False, False, True),
        (0, False, False),  # 0 == False in Python
        (1, True, False),
        (32.0, 32, True),
        ("32", 32, False),
        (None, "<blank>", True),
        ("  ", "<blank>", True),
        (False, "<blank>", False),
        (0, "<blank>", False),
    ],
)
def test_null_blank_and_false_are_three_values(actual, wanted, expected):
    assert rules.same(actual, wanted) is expected


def test_rows_are_read_from_a_list_and_from_a_saved_table():
    table = {"__kind__": "dataframe", "columns": ["a"], "records": [{"a": 1}, {"a": 2}]}
    assert rules.step_rows(_steps({"rows": table, "few": [{"a": 9}]}), "s02_facts") == [
        {"a": 1},
        {"a": 2},
    ]
    assert rules.step_rows(_steps({"rows": table, "few": [{"a": 9}]}), "s02_facts", "few") == [
        {"a": 9}
    ]
    assert rules.step_rows(_steps({"status": "x"}), "s02_facts") is None
    assert rules.step_rows(_steps(None), "s02_facts") is None
    assert rules.step_rows({}, "s02_facts") is None


def test_a_column_the_rows_do_not_have_is_a_failure_not_a_silent_pass():
    case = {"id": "RC-1", "step": "s02_facts", "when": {"flag": None}, "then": {"plan": "GH"}}
    got = rules.check([case], [_steps({"rows": ROWS})])[0]
    assert got["status"] == "fail" and "không có cột flag" in got["why"]


# ── the runs ─────────────────────────────────────────────────────────────────


def test_a_wrong_branch_fails_although_the_run_reached_its_conclusion(work):  # noqa: F811
    vid = _edit_draft(work.parent)
    _save(work, _brief(_key(ROWS)))
    res = _runs(work, "--version-id", vid, "--yes")
    rep = _report(work)
    assert rep["cases"][0]["outcome_ok"] is True  # what the skill checked before
    assert res.returncode == 1 and rep["all_pass"] is False
    by = {r["id"]: r for r in rep["rules"]}
    assert [by[f"RC-{i}"]["status"] for i in (1, 2, 3)] == ["pass", "fail", "not_seen"]
    assert by["RC-2"]["why"] == "1/1 dòng sai"
    assert "A2" not in json.dumps(rep)  # counts only, never a row
    info = _round(work, _brief(_key(ROWS)), 1)
    page = Path(info["plan"]).read_text(encoding="utf-8")
    assert info["next"] == "prompt"
    assert 'id="rules"' in page and "1 ca luật ra sai" in page


def test_a_rule_no_row_reached_is_said_before_publishing(work):  # noqa: F811
    vid = _edit_draft(work.parent)
    brief = _brief(_key([ROWS[0]]))
    _save(work, brief)
    res = _runs(work, "--version-id", vid, "--yes")
    assert res.returncode == 0
    assert json.loads(res.stdout)["rules_not_seen"] == ["RC-2", "RC-3"]
    info = _round(work, brief, 1)
    page = Path(info["plan"]).read_text(encoding="utf-8")
    assert info["next"] == "publish" and "2 ca luật chưa gặp dòng thật nào" in page
    assert "Ca luật chưa gặp dòng thật nào: RC-2, RC-3" in _next_text(page)


def test_a_refused_account_says_who_can_run_it_and_that_run_is_then_checked(work):  # noqa: F811
    vid = _edit_draft(work.parent)
    _save(work, _brief("COMPANY", []))
    assert _runs(work, "--version-id", vid, "--yes").returncode == 1
    assert "--run ok=<run_id>" in _report(work)["cases"][0]["error"]

    # a person with a company account started the same body: the fake keeps it as a run
    key = _key([ROWS[0]])
    _save(work, _brief(key))
    doc = state(work.parent)
    body = {
        "workflow_id": "wf_target.tnt",
        "inputs": {"issue_key": key},
        "workflow_version_id": vid,
    }
    doc["runs"]["run_person"] = {"body": body, "polls": 5, "final": "ok"}
    other = {**body, "workflow_version_id": "wfv_old"}
    doc["runs"]["run_old"] = {"body": other, "polls": 5, "final": "ok"}
    wrong = {**body, "inputs": {"issue_key": "OK:ok"}}
    doc["runs"]["run_inputs"] = {"body": wrong, "polls": 5, "final": "ok"}
    (work.parent / STATE).write_text(json.dumps(doc), encoding="utf-8")

    res = _runs(work, "--version-id", vid, "--run", "ok=run_person")  # starts nothing: no --yes
    assert res.returncode == 0, res.stderr
    assert _report(work)["cases"][0]["run_id"] == "run_person"
    assert len(state(work.parent)["runs"]) == 3
    for rid, why in (
        ("run_old", "không phải bản nháp"),
        ("run_inputs", "khác đầu vào"),
        ("run_nope", "404"),
    ):
        res = _runs(work, "--version-id", vid, "--run", f"ok={rid}")
        assert res.returncode == 4 and why in res.stderr
    res = _runs(work, "--version-id", vid, "--run", "nope=run_person")
    assert res.returncode == 4 and "mã kết luận" in res.stderr


def test_a_run_waiting_for_an_approver_stops_the_wait_and_is_listed(work):  # noqa: F811
    vid = _edit_draft(work.parent)
    _save(work, _brief(_key([ROWS[0]], "APPROVAL")))
    res = _runs(work, "--version-id", vid, "--yes")
    rep = _report(work)
    assert res.returncode == 1 and rep["all_pass"] is False
    rid = rep["pending_approvals"][0]
    assert "đang chờ người duyệt" in rep["cases"][0]["error"]
    assert rep["rules"][0]["status"] == "pass"  # the rows are there: rules are checked already
    doc = state(work.parent)
    doc["runs"][rid]["approved"] = True
    (work.parent / STATE).write_text(json.dumps(doc), encoding="utf-8")
    res = _runs(work, "--version-id", vid, "--run", f"ok={rid}")
    assert res.returncode == 0 and _report(work)["pending_approvals"] == []
    doc = state(work.parent)
    doc["runs"][rid]["outcome"] = "rejected"
    (work.parent / STATE).write_text(json.dumps(doc), encoding="utf-8")
    assert _runs(work, "--version-id", vid, "--run", f"ok={rid}").returncode == 1
    assert "đã từ chối" in _report(work)["cases"][0]["error"]


# ── the draft against the running version ────────────────────────────────────


def test_compare_counts_changed_rows_and_shows_only_the_named_column():
    new = [{**ROWS[1], "plan": ""}, {**ROWS[0], "note": "x"}]  # other order
    got = compare(ROWS, new, "code", ["plan"])
    assert got["columns_changed"] == {"plan": 1} and got["columns_added"] == ["note"]
    assert got["moves"] == {"plan": {'"GH" → ""': 1}} and got["same"] is False
    assert compare(ROWS, list(ROWS), None, [])["same"] is True
    assert compare(ROWS, ROWS[:1], "code", [])["only_old"] == 1
    with pytest.raises(ValueError, match="--key"):
        compare(ROWS, ROWS[:1], None, [])
    with pytest.raises(ValueError, match="không có cột"):
        compare(ROWS, ROWS, "nope", [])


def test_compare_runs_reads_two_runs_and_the_plan_shows_it(work):  # noqa: F811
    vid = _edit_draft(work.parent)
    good = [ROWS[0], {**ROWS[1], "plan": ""}]
    brief = _brief(_key(good))
    _save(work, brief)
    assert _runs(work, "--version-id", vid, "--yes").returncode == 0
    new = _report(work)["cases"][0]["run_id"]
    doc = state(work.parent)
    body = {"workflow_id": "wf_target.tnt", "inputs": {"issue_key": _key(ROWS)}}
    doc["runs"]["run_live"] = {"body": body, "polls": 5, "final": "ok"}
    (work.parent / STATE).write_text(json.dumps(doc), encoding="utf-8")
    args = ["--old", "run_live", "--new", new, "--key", "code", "--work", str(work)]
    got = ok(run(work.parent, "compare_runs.py", *args, "--step", "s02_facts"))
    assert got["steps"]["s02_facts"]["columns_changed"] == {"plan": 1}
    assert got["inputs_differ"] == ["issue_key"] and "A2" not in json.dumps(got)
    page = Path(_round(work, brief, 1)["plan"]).read_text(encoding="utf-8")
    assert "So với bản đang chạy" in page and "plan: 1 dòng" in page
    assert "Hai lượt chạy khác đầu vào" in page
    res = run(work.parent, "compare_runs.py", *args, "--step", "s01_read")
    assert res.returncode == 4 and "không có bảng dòng" in res.stderr


# ── the fields and the questions ─────────────────────────────────────────────


def test_a_field_agentos_drops_is_an_order_to_agentos(work):  # noqa: F811
    assert json.loads((work / "tools.json").read_text())["hr.list_leavers"] == [
        "total",
        "data",
        "data[].code",
        "data[].rate",
    ]
    fields = [
        {"tool": "hr.list_leavers", "field": "rate", "values": "0PT: không đóng"},
        {"tool": "hr.list_leavers", "field": "dualFlag", "values": "false: không có thông tin"},
    ]
    info = _round(work, {**BRIEF, "fields": fields}, 1)
    gaps = json.loads((work / "check.json").read_text(encoding="utf-8"))["gaps"]
    assert [(g["owner"], g["status"], g["subject"]) for g in gaps] == [
        ("agentos", "missing", "hr.list_leavers · dualFlag")
    ]
    assert info["next"] == "team"
    text = _next_text(Path(info["plan"]).read_text(encoding="utf-8"))
    assert "Gửi Team AgentOS" in text and "chưa khai báo trường dualFlag" in text


def test_an_unknown_tool_or_one_without_a_schema_is_never_called_fine():
    known = {"hr.no_schema": [], "hr.list": ["a"]}
    got = tool_fields.gaps(
        [{"tool": "hr.nope", "field": "x"}, {"tool": "hr.no_schema", "field": "x"}], known
    )
    assert [(g["owner"], g["status"]) for g in got] == [
        ("mcp_team", "missing"),
        ("agentos", "unknown"),
    ]
    assert tool_fields.gaps([{"tool": "hr.list", "field": "a"}], None)[0]["status"] == "unknown"


def _rule_brief(**extra) -> dict:
    step = {
        "id": "s02_facts",
        "title": "Dữ kiện (sửa luật)",
        "kind": "skill",
        "skill_id": "column_derive",
        "params": {"derivations": [{"as": "plan", "expr": "'GH' if rate == 32 else ''"}]},
    }
    return {**BRIEF, "steps": [step], **extra}


def test_a_changed_rule_and_an_unexplained_field_are_asked(work):  # noqa: F811
    field = {"tool": "hr.list_leavers", "field": "rate"}
    info = _round(work, _rule_brief(fields=[field]), 1)
    page = Path(info["plan"]).read_text(encoding="utf-8")
    assert info["open_questions"] == 2 and info["next"] == "answers"
    assert 'data-qid="AUTO-RULE-s02_facts"' in page and 'data-qid="AUTO-FIELD-' in page
    cases = [CASES[0]]
    brief = _rule_brief(fields=[{**field, "values": "32PT: đóng 32%"}], rule_cases=cases)
    info = _round(work, brief, 2)
    page = Path(info["plan"]).read_text(encoding="utf-8")
    assert info["open_questions"] == 0 and "Chưa thử" in page
    assert 'RC-1 ở s02_facts: {"rate": "32PT"} ⇒ {"plan": "GH"}' in _next_text(page)


def test_a_step_whose_rule_did_not_change_is_not_asked(work):  # noqa: F811
    assert _round(work, BRIEF, 1)["open_questions"] == 0


def test_bad_rule_cases_are_refused(work):  # noqa: F811
    brief = json.loads((SCRIPTS.parent / "tests/fixtures/brief-sr-22-3.json").read_text())
    with pytest.raises(BriefError) as exc:
        validate_brief({**brief, "rule_cases": [{**CASES[0], "then": {}}, CASES[0]]})
    assert any("then: empty" in p for p in exc.value.problems)
    assert any("duplicate id" in p for p in exc.value.problems)
    _round(work, BRIEF, 1)
    _save(work, {**BRIEF, "rule_cases": [{**CASES[0], "step": "s99_none"}]})
    args = ["--work", str(work), "--brief", str(work / "brief.json")]
    res = run(work.parent, "check_api.py", *args, "--draft", str(work / "pack.json"))
    assert res.returncode == 4 and "no such step" in res.stderr


def test_rule_text_cannot_become_markup():
    case = {**CASES[0], "note": "<script>x</script>", "when": {"<b>": "<i>"}}
    html = rules.section({"rule_cases": [case]}, None)
    assert "<script>" not in html and "<b>" not in html and "<i>" not in html


def test_saved_answers_name_the_next_round(work):  # noqa: F811
    info = _round(work, _rule_brief(), 1)
    doc = {"slug": BRIEF["slug"], "round": 1, "answers": {"AUTO-RULE-s02_facts": "32 thì GH"}}
    args = ["--brief", str(work / "brief.json"), "--spec", info["plan"], "--answers", "-"]
    got = ok(
        run(work.parent, "apply_answers.py", *args, stdin="AGENTOS-ANSWERS " + json.dumps(doc))
    )
    assert "gen_plan.py --round 2" in got["next"] and got["still_open"] == []
