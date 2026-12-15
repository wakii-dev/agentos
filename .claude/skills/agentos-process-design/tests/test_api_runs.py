"""Create a NEW workflow, test-run its draft per conclusion, check, publish (spec
agentos-process-design-skill R-18; workflow-create-api #3182 OQ-10…OQ-12). Every call goes
to the fake ``agentos_api.py``, which keeps its drafts and runs in the working folder.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from test_api_mode import BRIEF, FAKE, SCRIPTS, _next_text, _round, ok, run

STATE = ".fake-agentos-state.json"
NEW_BRIEF = {
    "slug": "new-wf",
    "name": "Kiểm tra hoá đơn mới",
    "request": "Tạo quy trình kiểm tra hoá đơn mới.",
    "domain": "ams",
    "tenants": ["tnt"],
    "pack_id": "pack-x",
    "wf_id": "wf_new",
    "description": "Đọc ticket rồi kết luận.",
    "data_purpose": "Đọc ticket để trả lời.",
    "data_classes": [],
    "trigger": {"kind": "chat"},
    "inputs": [{"name": "issue_key", "copy_from": "wf_target.issue_key"}],
    "steps": [
        {
            "id": "s01_read",
            "title": "Đọc ticket",
            "kind": "skill",
            "copy_from": "wf_target.s01_read",
        },
        {
            "id": "s02_facts",
            "title": "Dữ kiện",
            "kind": "skill",
            "copy_from": "wf_target.s02_facts",
        },
    ],
    "outcomes": [
        {
            "code": "ok",
            "text": "Đã xuất hoá đơn",
            "test_inputs": {"issue_key": "OK:ok"},
            "expect": "s02_facts.conclusion",
        }
    ],
}


def fake(cwd: Path, *args: str, body: dict | None = None):
    """The fake script called directly: what the AGENT does after the user's yes."""
    return subprocess.run(
        [sys.executable, "-I", str(FAKE), *args, *(["--data", "-"] if body else [])],
        cwd=cwd,
        input=json.dumps(body) if body else None,
        capture_output=True,
        text=True,
        timeout=60,
    )


def state(cwd: Path) -> dict:
    p = cwd / STATE
    return json.loads(p.read_text()) if p.is_file() else {"drafts": {}, "runs": {}}


@pytest.fixture
def work(tmp_path):
    ok(run(tmp_path, "collect.py", "--work", "w", "--wf-id", "wf_target", "--q", "hoá đơn"))
    return tmp_path / "w"


@pytest.fixture
def new_work(tmp_path):
    info = ok(run(tmp_path, "collect.py", "--work", "w", "--wf-id", "wf_new", "--q", "hoá đơn"))
    assert info["target_exists"] is False
    return tmp_path / "w"


def _draft(w: Path, brief: dict) -> None:
    (w / "brief.json").write_text(json.dumps(brief, ensure_ascii=False), encoding="utf-8")
    ok(
        run(
            w.parent,
            "draft_pack.py",
            "--api",
            str(w),
            "--brief",
            str(w / "brief.json"),
            "--out",
            str(w / "pack.json"),
        )
    )


def _check(w: Path) -> dict:
    return ok(
        run(
            w.parent,
            "check_api.py",
            "--work",
            str(w),
            "--brief",
            str(w / "brief.json"),
            "--draft",
            str(w / "pack.json"),
        )
    )


def test_schema_takes_a_test_case_per_outcome_and_refuses_a_bad_place():
    sys.path.insert(0, str(SCRIPTS))
    from _repo import BriefError, validate_brief

    validate_brief(NEW_BRIEF)
    bad = json.loads(json.dumps(NEW_BRIEF))
    bad["outcomes"][0]["expect"] = "conclusion"  # no step
    with pytest.raises(BriefError):
        validate_brief(bad)


def test_a_new_workflow_is_checked_by_the_create_dry_run(new_work):
    _draft(new_work, NEW_BRIEF)
    assert _check(new_work)["dry_run"] == "dry_run"
    dry = json.loads((new_work / "dryrun.json").read_text(encoding="utf-8"))
    assert dry["mode"] == "create" and dry["workflow_id"] == "wf_new.tnt"
    assert dry["steps"] == ["s01_read", "s02_facts"]
    assert json.loads((new_work / "check.json").read_text())["gaps"] == []
    assert state(new_work.parent)["drafts"] == {}  # a dry run writes nothing
    info = ok(
        run(
            new_work.parent,
            "gen_plan.py",
            "--work",
            str(new_work),
            "--brief",
            str(new_work / "brief.json"),
            "--draft",
            str(new_work / "pack.json"),
        )
    )
    assert info["next"] == "prompt"
    page = Path(info["plan"]).read_text(encoding="utf-8")
    assert "tạo quy trình mới wf_new.tnt" in page
    changes = page[page.index('id="h-changes"') : page.index('id="flow"')]
    assert "<b>Quy trình mới</b> — 2 bước" in changes and "Sửa quy trình" not in changes
    text = _next_text(page)
    assert "POST /workflows/source-creates" in text and "dry_run: true" in text
    assert "publish: false" in text and "check_runs.py" in text
    assert "POST /workflows/wf_new.tnt/publish --query version_id=" in text
    assert "source-edits" not in text


def test_a_refused_create_is_a_gap_with_the_reason(new_work):
    _draft(new_work, {**NEW_BRIEF, "pack_id": "pack-unknown"})
    assert _check(new_work)["dry_run"] == "refused"
    gaps = json.loads((new_work / "check.json").read_text(encoding="utf-8"))["gaps"]
    gap = next(g for g in gaps if g["subject"] == "dry_run")
    assert gap["owner"] == "agentos" and "Không có worker pack pack-unknown" in gap["evidence"]


def test_an_outcome_without_its_test_case_is_asked(new_work):
    brief = json.loads(json.dumps(NEW_BRIEF))
    del brief["outcomes"][0]["test_inputs"]
    _draft(new_work, brief)
    _check(new_work)
    info = ok(
        run(
            new_work.parent,
            "gen_plan.py",
            "--work",
            str(new_work),
            "--brief",
            str(new_work / "brief.json"),
            "--draft",
            str(new_work / "pack.json"),
        )
    )
    assert (info["status"], info["next"]) == ("clarify", "answers")
    page = Path(info["plan"]).read_text(encoding="utf-8")
    assert 'data-qid="AUTO-TEST-ok"' in page and "Ca thử cho kết luận ok" in page


def _edit_draft(cwd: Path) -> str:
    """A draft of wf_target, as the agent writes it after the user's yes."""
    src = json.loads(fake(cwd, "GET", "/workflows/wf_target.tnt/source").stdout)
    res = fake(
        cwd,
        "POST",
        "/workflows/wf_target.tnt/source-edits",
        "--write",
        body={
            "base_version": src["version"],
            "definition": src["definition"],
            "dry_run": False,
            "publish": False,
        },
    )
    assert res.returncode == 0, res.stdout
    return json.loads(res.stdout)["version_id"]


CASES = [
    {
        "code": "ok",
        "text": "Đã xuất",
        "test_inputs": {"issue_key": "OK:ok"},
        "expect": "s02_facts.conclusion",
    },
    {
        "code": "missing_info",
        "text": "Thiếu thông tin",
        "test_inputs": {"issue_key": "OK:other"},
        "expect": "s02_facts.rows.0.rule_id",
    },
    {
        "code": "read_failed",
        "text": "Lỗi đọc",
        "test_inputs": {"issue_key": "FAIL"},
        "expect": "s02_facts.conclusion",
    },
    {
        "code": "slow",
        "text": "Chậm",
        "test_inputs": {"issue_key": "HANG"},
        "expect": "s02_facts.conclusion",
    },
]


def _runs(w: Path, *extra: str):
    return run(
        w.parent,
        "check_runs.py",
        "--work",
        str(w),
        "--brief",
        str(w / "brief.json"),
        "--interval",
        "0",
        "--timeout",
        "1",
        *extra,
    )


def test_without_yes_the_runs_are_only_planned(work):
    vid = _edit_draft(work.parent)
    (work / "brief.json").write_text(json.dumps({**BRIEF, "outcomes": CASES}), encoding="utf-8")
    res = _runs(work, "--version-id", vid)
    plan = json.loads(res.stdout)
    assert res.returncode == 0 and len(plan["runs"]) == 4
    assert plan["runs"][0]["body"] == {
        "workflow_id": "wf_target.tnt",
        "inputs": {"issue_key": "OK:ok"},
        "workflow_version_id": vid,
    }
    assert state(work.parent)["runs"] == {} and not (work / "runs-check.json").exists()


def test_a_case_without_its_place_stops_before_any_run(work):
    vid = _edit_draft(work.parent)
    cases = [CASES[0], {k: v for k, v in CASES[1].items() if k != "expect"}]
    (work / "brief.json").write_text(json.dumps({**BRIEF, "outcomes": cases}), encoding="utf-8")
    res = _runs(work, "--version-id", vid, "--yes")
    assert res.returncode == 4 and "missing_info: thiếu expect" in res.stderr
    assert state(work.parent)["runs"] == {}


def test_each_run_is_checked_against_its_conclusion(work):
    vid = _edit_draft(work.parent)
    (work / "brief.json").write_text(json.dumps({**BRIEF, "outcomes": CASES}), encoding="utf-8")
    res = _runs(work, "--version-id", vid, "--yes")
    assert res.returncode == 1, res.stderr
    rep = json.loads((work / "runs-check.json").read_text(encoding="utf-8"))
    by = {c["outcome"]: c for c in rep["cases"]}
    assert rep["all_pass"] is False and rep["version_id"] == vid
    assert by["ok"]["outcome_ok"] is True and by["ok"]["conclusion"] == "ok"
    assert by["missing_info"]["outcome_ok"] is False  # ran fine, wrong conclusion
    assert by["missing_info"]["conclusion"] == "other" and "mong đợi" in by["missing_info"]["error"]
    assert (
        by["read_failed"]["status"] == "failed" and by["read_failed"]["failed_step"] == "s02_facts"
    )
    assert "timeout" in by["read_failed"]["error"]
    assert by["slow"]["status"] == "running" and "hết giờ" in by["slow"]["error"]
    runs = state(work.parent)["runs"]
    assert {r["body"]["workflow_version_id"] for r in runs.values()} == {vid}  # pinned draft
    # the plan shows the runs for business readers and does not offer the publish step
    info = _round(work, {**BRIEF, "outcomes": CASES}, 1)
    page = Path(info["plan"]).read_text(encoding="utf-8")
    assert info["next"] == "prompt" and 'id="runs"' in page and "Đạt 1/4 ca" in page
    assert "«s02_facts»" in page and "Không đạt" in page


def test_all_cases_passing_make_the_publish_the_next_step(work):
    vid = _edit_draft(work.parent)
    (work / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    assert _runs(work, "--version-id", vid, "--yes").returncode == 0
    info = _round(work, BRIEF, 1)
    page = Path(info["plan"]).read_text(encoding="utf-8")
    assert info["next"] == "publish" and "Mọi ca chạy thử đều ra đúng kết luận" in page
    assert re.search(r'<li class="now" aria-current="step">Đưa lên chạy thật', page)
    text = _next_text(page)
    assert f"POST /workflows/wf_target.tnt/publish --query version_id={vid}" in text
    assert "force" in text and "không dùng" in text  # never forced when the runs passed


def test_publish_needs_a_passing_run_of_that_exact_draft(work):
    cwd = work.parent
    vid = _edit_draft(cwd)
    q = ["--query", f"version_id={vid}"]
    res = fake(cwd, "POST", "/workflows/wf_target.tnt/publish", "--write", *q)
    assert res.returncode == 1
    assert json.loads(res.stdout)["extensions"]["reason"] == "no_passing_test_run"
    res = fake(
        cwd, "POST", "/workflows/wf_target.tnt/publish", "--write", *q, "--query", "force=true"
    )
    assert json.loads(res.stdout)["http_status"] == 422  # force needs a reason
    fake(
        cwd,
        "POST",
        "/runs",
        "--write",
        body={
            "workflow_id": "wf_target.tnt",
            "inputs": {"issue_key": "OK:ok"},
            "workflow_version_id": vid,
        },
    )
    res = fake(cwd, "POST", "/workflows/wf_target.tnt/publish", "--write", *q)
    assert res.returncode == 0 and json.loads(res.stdout)["forced"] is False
    unknown = fake(
        cwd,
        "POST",
        "/runs",
        "--write",
        body={"workflow_id": "wf_target.tnt", "inputs": {}, "workflow_version_id": "wfv_nope"},
    )
    assert json.loads(unknown.stdout)["http_status"] == 404
