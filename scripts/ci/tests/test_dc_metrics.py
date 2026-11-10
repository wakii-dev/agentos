"""scripts/dc/metrics.py — one record per dc run + the project baseline (spec dc-pilot R-10).

A fake `glab` (the --glab seam) answers `api <path>` from a JSON file and a throwaway git repo holds the
squash commit, so no forge or network is touched.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
METRICS = ROOT / "scripts/dc/metrics.py"

FAKE_GLAB = r"""#!/usr/bin/env python3
import json, os, sys
d = json.load(open(os.environ["FAKE_GLAB_DATA"]))
assert sys.argv[1] == "api", sys.argv
path = sys.argv[2]
base, _, query = path.partition("?")
page = dict(p.split("=", 1) for p in query.split("&") if "=" in p).get("page")
key = base + ("?" + "&".join(p for p in query.split("&") if not p.startswith(("per_page=", "page="))) if query else "")
key = key.rstrip("?")
if key not in d:
    sys.stderr.write("404 Not Found: %s\n" % key); sys.exit(1)
out = d[key]
if page is not None and isinstance(out, list) and page != "1":
    out = []
print(json.dumps(out))
"""
GENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"}
DESCRIPTION = """Closes #12

## Senior review
Senior review: PASS
Reviewer độc lập: 0 P0/P1. Còn lại:
- [P2] services/a.py:3: thiếu test — nhánh lỗi
- [P3] services/a.py:9: tên biến — khó đọc
- [P3] services/b.py: chú thích — lệch
Follow-up: #77
"""


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=GENV).stdout


@pytest.fixture()
def env(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "ci")

    def commit(subject: str, when: str) -> None:   # every commit is dated: the result does not depend on today
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True, env=GENV)
        subprocess.run(["git", "commit", "-q", "-m", subject], cwd=repo, check=True,
                       env={**GENV, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when})

    shared = [f"L{i} = {i}\n" for i in range(9)]
    (repo / "services").mkdir()
    (repo / "services/a.py").write_text("A = 1\n", encoding="utf-8")
    (repo / "services/old.py").write_text("OLD = 1\n", encoding="utf-8")
    (repo / "services/shared.py").write_text("".join(shared), encoding="utf-8")
    commit("base", "2026-11-08T08:00:00Z")
    # a fix written on another branch BEFORE the merge, merged into the target after it: not rework of this MR
    _git(repo, "checkout", "-q", "-b", "side")
    (repo / "services/shared.py").write_text("".join(shared[:8]) + "L8 = 80\n", encoding="utf-8")
    commit("fix(shared): viết trước khi merge", "2026-11-09T08:00:00Z")
    _git(repo, "checkout", "-q", "ci")
    (repo / "services/a.py").write_text("A = 2\nB = 3\n", encoding="utf-8")
    (repo / "services/shared.py").write_text("L0 = 10\n" + "".join(shared[1:]), encoding="utf-8")
    _git(repo, "mv", "services/old.py", "services/new.py")     # numstat prints a rename as "services/{old.py => new.py}"
    (repo / "services/extra.py").write_text("X = 1\n", encoding="utf-8")
    (repo / "services/tests").mkdir()
    (repo / "services/tests/test_a.py").write_text("def test_a():\n    assert True\n", encoding="utf-8")
    commit("squash", "2026-11-10T11:50:00Z")
    sha = _git(repo, "rev-parse", "HEAD").strip()
    # what lands on the target after the merge (merged 2026-11-10T11:50Z, window 7 days)
    for when, subject, path in (("2026-11-11T08:00:00Z", "fix(a): sửa tiếp sau merge", "services/a.py"),
                                ("2026-11-12T08:00:00Z", "feat(a): việc khác trên cùng file", "services/a.py"),
                                ("2026-11-11T09:00:00Z", "fix(b): file khác", "services/other.py"),
                                ("2026-11-12T10:00:00Z", "fix(new): file đã đổi tên trong MR", "services/new.py"),
                                ("2026-11-20T08:00:00Z", "fix(a): ngoài cửa sổ", "services/a.py")):
        (repo / path).write_text(f"# {subject}\n", encoding="utf-8")
        commit(subject, when)
    subprocess.run(["git", "merge", "-q", "--no-ff", "side", "-m", "Merge branch 'side' into 'ci'"], cwd=repo, check=True,
                   env={**GENV, "GIT_COMMITTER_DATE": "2026-11-12T09:00:00Z", "GIT_AUTHOR_DATE": "2026-11-12T09:00:00Z"})
    _git(repo, "update-ref", "refs/remotes/origin/ci", "HEAD")
    run = tmp_path / "run"
    run.mkdir()
    (run / "status.json").write_text(json.dumps(
        {"run": "r1", "issue": 12, "backend": "claude", "started": "2026-11-10T09:00:00"}), encoding="utf-8")
    (run / "report.json").write_text(json.dumps({
        "run": "r1", "impact": True, "tasks": 2, "secs": 900, "usd": 3.21, "agent_calls": 11,
        "phases": {"plan": 60, "tasks": 600, "accept": 120, "publish": 120},
        "mr_url": "https://forge.example.test/g/p/-/merge_requests/5",
        "results": {"t1": {"status": "merged", "rounds": 2, "secs": 300, "decisions": [{"d": 1}]},
                    "t2": {"status": "failed", "rounds": 3, "secs": 300, "reason": "lệnh kiểm đỏ"}}}),
        encoding="utf-8")
    glab = tmp_path / "glab"
    glab.write_text(FAKE_GLAB, encoding="utf-8")
    glab.chmod(0o755)
    data = {
        "projects/:id/issues/12": {"title": "Fix a", "description": "Sửa `services/a.py` cho đúng."},
        "projects/:id/merge_requests/5": {
            "web_url": "https://forge.example.test/g/p/-/merge_requests/5", "state": "merged", "target_branch": "ci",
            "created_at": "2026-11-10T09:20:00Z", "merged_at": "2026-11-10T11:50:00Z", "closed_at": None,
            "description": DESCRIPTION, "squash_commit_sha": sha, "merge_commit_sha": None,
            "sha": sha, "diff_refs": {"base_sha": sha}},
        "projects/:id/merge_requests/5/commits": [
            {"created_at": "2026-11-10T09:19:30Z"}, {"created_at": "2026-11-10T10:40:00Z"}],
        "projects/:id/merge_requests/5/notes": [
            {"system": True, "body": "added 1 commit"}, {"system": False, "body": "sửa giúp chỗ này"},
            {"system": False, "body": "[dc-pilot] pytest EKS: 12 test, không có đỏ mới"}],
    }
    (tmp_path / "glab.json").write_text(json.dumps(data), encoding="utf-8")
    return {"repo": repo, "run": run, "glab": glab, "data": tmp_path / "glab.json", "tmp": tmp_path, "sha": sha}


def _metrics(e, *args: str) -> tuple[int, str, str]:
    p = subprocess.run([sys.executable, str(METRICS), *args, "--repo", str(e["repo"]), "--glab", str(e["glab"])],
                       capture_output=True, text=True, env={**GENV, "FAKE_GLAB_DATA": str(e["data"])})
    return p.returncode, p.stdout, p.stderr


def test_run_record_reads_report_forge_and_git(env):
    rc, out, err = _metrics(env, "run", str(env["run"]))
    assert rc == 0, err
    r = json.loads(out)
    assert (r["run"], r["issue"], r["backend"], r["outcome"], r["impact"]) == ("r1", 12, "claude", "merged", True)
    assert (r["secs"], r["usd"], r["agent_calls"]) == (900, 3.21, 11)
    assert r["phases"] == {"plan": 60, "tasks": 600, "accept": 120, "publish": 120}
    assert r["tasks"] == {"n": 2, "by_status": {"failed": 1, "merged": 1}, "rounds_total": 5, "rounds_max": 3,
                          "reasons": ["lệnh kiểm đỏ"], "decisions": 1}
    mr = r["mr"]
    assert (mr["iid"], mr["state"], mr["hours_to_merge"]) == (5, "merged", 2.5)
    assert (mr["commits"], mr["commits_after_open"], mr["human_notes"]) == (2, 1, 1)
    assert mr["review_findings"] == {"P2": 1, "P3": 2} and mr["follow_up_issue"] == 77
    assert mr["diff"] == {"files": 6, "insertions": 7, "deletions": 3, "test_files": 1,   # a rename = 2 files
                          "outside_issue_files": ["services/extra.py", "services/new.py", "services/old.py",
                                                  "services/shared.py"]}
    # after the merge: only a revert/fix of a file this MR changed (a renamed one too), created after the merge
    # and inside the 7-day window, counts
    pm = mr["post_merge"]
    assert pm["window_days"] == 7 and [c.split(" ", 1)[1] for c in pm["rework_commits"]] == [
        "fix(new): file đã đổi tên trong MR", "fix(a): sửa tiếp sau merge"]
    assert pm["complete"] is (dt.datetime.now(dt.timezone.utc) >= dt.datetime(2026, 11, 17, 11, 50, tzinfo=dt.timezone.utc))
    assert r["operator"] == {"interventions": None, "gate_blocks": None, "eks": None}   # not recorded = not measured


def test_operator_file_adds_what_no_api_holds_and_is_validated(env):
    op = env["tmp"] / "op.json"
    op.write_text(json.dumps({
        "interventions": [{"kind": "issue_edit", "note": "sửa mô tả"}],
        "gate_blocks": [{"gate": "loosen", "false_block": True, "note": "đổi assertion theo issue"}],
        "eks": {"command": "bash scripts/test-eks.sh services/tests/test_a.py", "secs": 300,
                "base_red": ["t::old"], "branch_red": ["t::old", "t::new"]}}), encoding="utf-8")
    rc, out, err = _metrics(env, "run", str(env["run"]), "--operator", str(op))
    assert rc == 0, err
    got = json.loads(out)["operator"]
    assert got["interventions"] == [{"kind": "issue_edit", "note": "sửa mô tả"}]
    assert got["gate_blocks"][0]["false_block"] is True and got["eks"]["new_red"] == ["t::new"]
    op.write_text(json.dumps({"intervention": []}), encoding="utf-8")
    rc, out, err = _metrics(env, "run", str(env["run"]), "--operator", str(op))
    assert rc == 1 and out == "" and "unknown key(s) ['intervention']" in err
    op.write_text(json.dumps({"eks": {"base_red": []}}), encoding="utf-8")
    rc, out, err = _metrics(env, "run", str(env["run"]), "--operator", str(op))
    assert rc == 1 and "base_red and branch_red" in err
    op.write_text(json.dumps([{"interventions": []}]), encoding="utf-8")
    rc, out, err = _metrics(env, "run", str(env["run"]), "--operator", str(op))
    assert rc == 1 and out == "" and "expected a JSON object" in err


def test_run_without_a_merge_request_is_no_mr(env):
    report = json.loads((env["run"] / "report.json").read_text(encoding="utf-8"))
    del report["mr_url"]
    report.update(impact=False, publish_error="cổng rà: 1 P1")
    (env["run"] / "report.json").write_text(json.dumps(report), encoding="utf-8")
    rc, out, err = _metrics(env, "run", str(env["run"]))
    assert rc == 0, err
    r = json.loads(out)
    assert (r["outcome"], r["mr"], r["impact"], r["publish_error"]) == ("no_mr", None, False, "cổng rà: 1 P1")


def test_ledger_keeps_one_line_per_run_and_updates_it(env):
    ledger = env["tmp"] / "ledger.jsonl"
    data = json.loads(env["data"].read_text(encoding="utf-8"))
    data["projects/:id/merge_requests/5"].update(state="opened", merged_at=None, squash_commit_sha=None)
    base = _git(env["repo"], "rev-parse", env["sha"] + "~1").strip()
    data["projects/:id/merge_requests/5"]["diff_refs"] = {"base_sha": base}
    env["data"].write_text(json.dumps(data), encoding="utf-8")
    assert _metrics(env, "run", str(env["run"]), "--ledger", str(ledger))[0] == 0
    first = [json.loads(x) for x in ledger.read_text(encoding="utf-8").splitlines()]
    assert [(r["run"], r["outcome"], r["mr"]["hours_to_merge"]) for r in first] == [("r1", "mr_open", None)]
    assert first[0]["mr"]["diff"]["files"] == 6 and first[0]["mr"]["post_merge"] is None   # not merged = not measured
    data["projects/:id/merge_requests/5"].update(state="merged", merged_at="2026-11-10T11:50:00Z")
    env["data"].write_text(json.dumps(data), encoding="utf-8")
    assert _metrics(env, "run", str(env["run"]), "--ledger", str(ledger))[0] == 0
    again = [json.loads(x) for x in ledger.read_text(encoding="utf-8").splitlines()]
    assert [(r["run"], r["outcome"], r["mr"]["hours_to_merge"]) for r in again] == [("r1", "merged", 2.5)]


def test_ledger_keeps_the_other_runs(env):
    ledger = env["tmp"] / "ledger.jsonl"
    ledger.write_text(json.dumps({"run": "r0", "outcome": "no_mr"}) + "\n", encoding="utf-8")
    assert _metrics(env, "run", str(env["run"]), "--ledger", str(ledger))[0] == 0
    rows = [json.loads(x) for x in ledger.read_text(encoding="utf-8").splitlines()]
    assert [(r["run"], r["outcome"]) for r in rows] == [("r0", "no_mr"), ("r1", "merged")]
    assert not list(env["tmp"].glob("ledger.jsonl.*")), "the temp file of the rewrite was left behind"


def test_forge_error_fails_loud_and_writes_no_ledger_line(env):
    data = json.loads(env["data"].read_text(encoding="utf-8"))
    del data["projects/:id/merge_requests/5/notes"]
    env["data"].write_text(json.dumps(data), encoding="utf-8")
    ledger = env["tmp"] / "ledger.jsonl"
    rc, out, err = _metrics(env, "run", str(env["run"]), "--ledger", str(ledger))
    assert rc == 1 and out == "" and "404" in err and not ledger.exists()


def test_missing_report_fails_loud(env):
    (env["run"] / "report.json").unlink()
    rc, out, err = _metrics(env, "run", str(env["run"]))
    assert rc == 1 and out == "" and "report.json" in err


def test_baseline_counts_merge_requests_and_issue_flow(env):
    data = json.loads(env["data"].read_text(encoding="utf-8"))
    q = "target_branch=ci&updated_after=2026-11-01T00:00:00Z"
    data[f"projects/:id/merge_requests?state=merged&{q}"] = [
        {"title": "fix(api): a", "created_at": "2026-11-03T08:00:00Z", "merged_at": "2026-11-03T09:00:00Z",
         "user_notes_count": 2},
        {"title": "feat(ui): b", "created_at": "2026-11-04T08:00:00Z", "merged_at": "2026-11-04T08:06:00Z",
         "user_notes_count": 0},
        {"title": "Revert \"feat(ui): b\"", "created_at": "2026-11-05T08:00:00Z",
         "merged_at": "2026-11-05T12:00:00Z", "user_notes_count": 0},
        {"title": "fix: old", "created_at": "2026-10-01T08:00:00Z", "merged_at": "2026-10-02T08:00:00Z",
         "user_notes_count": 0}]
    data[f"projects/:id/merge_requests?state=closed&{q}"] = [{"title": "x", "closed_at": "2026-11-06T08:00:00Z"}]
    data["projects/:id/issues?state=all&created_after=2026-11-01T00:00:00Z"] = [
        {"labels": ["kind::tech-debt", "P3"], "created_at": "2026-11-02T00:00:00Z", "closed_at": None},
        {"labels": ["kind::bug"], "created_at": "2026-11-02T00:00:00Z", "closed_at": None}]
    data["projects/:id/issues?state=closed&updated_after=2026-11-01T00:00:00Z"] = [
        {"labels": ["kind::tech-debt"], "created_at": "2026-10-01T00:00:00Z", "closed_at": "2026-11-03T00:00:00Z"},
        {"labels": ["kind::bug"], "created_at": "2026-10-01T00:00:00Z", "closed_at": "2026-10-20T00:00:00Z"}]
    env["data"].write_text(json.dumps(data), encoding="utf-8")
    rc, out, err = _metrics(env, "baseline", "--since", "2026-11-01")
    assert rc == 0, err
    b = json.loads(out)
    assert (b["mrs_merged"], b["mrs_closed_unmerged"], b["mrs_revert"], b["mrs_fix"]) == (3, 1, 1, 1)
    assert b["mrs_with_human_notes"] == 1 and b["hours_to_merge"]["median"] == 1.0
    assert b["mrs_merged_by_week"] == {"2026-W45": 3}
    assert b["issues"] == {"bug": {"opened": 1, "closed": 0}, "tech-debt": {"opened": 1, "closed": 1}}
