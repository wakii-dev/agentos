"""scripts/check-commit-ref.sh — issue reference + claim check (rules G10, P8.2; issues #1571,
#1623: labels + milestone).

Each case runs the real hook in a throwaway git repo with a forge-shaped `origin` and a fake
`glab` (COMMIT_REF_GLAB) that answers `api user` / `api projects/:id/issues/<n>` from a JSON map,
so no network is touched.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
HOOK = ROOT / "scripts/check-commit-ref.sh"

FAKE_GLAB = """#!/usr/bin/env python3
import json, os, sys
data = json.load(open(os.environ["FAKE_GLAB_DATA"]))
if data.get("fail"):
    sys.stderr.write("error connecting to git2\\n"); sys.exit(1)
path = sys.argv[2]
if path == "user":
    print(json.dumps({"username": data["me"]})); sys.exit(0)
iid = path.rsplit("/", 1)[-1]
issue = data["issues"].get(iid)
if issue is None:
    sys.stderr.write("404 Not Found\\n"); sys.exit(1)
ms = issue.get("milestone", "backlog")
print(json.dumps({"iid": int(iid), "state": issue.get("state", "opened"),
                  "assignees": [{"username": u} for u in issue.get("assignees", [])],
                  "labels": issue.get("labels", ["kind::feature", "P2", "area::tooling",
                                                 "status::doing"]),
                  "milestone": {"title": ms} if ms else None}))
"""


@pytest.fixture()
def repo(tmp_path: Path):
    r = tmp_path / "repo"
    r.mkdir()
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    for args in (["init", "-q", "-b", "feat/12-thing"],
                 ["remote", "add", "origin", "https://git.example.test/grp/proj.git"]):
        subprocess.run(["git", *args], cwd=r, check=True, env=env)
    glab = tmp_path / "glab"
    glab.write_text(FAKE_GLAB, encoding="utf-8")
    glab.chmod(0o755)
    return r, glab, tmp_path / "glab.json", env


def _run(repo, msg: str, data: dict, branch: str | None = None, **extra_env):
    r, glab, data_file, env = repo
    if branch:
        subprocess.run(["git", "checkout", "-q", "-b", branch], cwd=r, check=True, env=env)
    data_file.write_text(json.dumps(data), encoding="utf-8")
    msg_file = r / ".git" / "COMMIT_EDITMSG"
    msg_file.write_text(msg, encoding="utf-8")
    run_env = {**env, "COMMIT_REF_GLAB": str(glab), "FAKE_GLAB_DATA": str(data_file), **extra_env}
    run_env.pop("AGENTOS_STATUS_SKIP", None)
    run_env.pop("COMMIT_REF_SKIP", None)
    run_env.update(extra_env)
    p = subprocess.run(["bash", str(HOOK), str(msg_file)], cwd=r, env=run_env,
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def test_branch_issue_assigned_to_me_passes(repo):
    rc, out = _run(repo, "feat: x\n", {"me": "khoi", "issues": {"12": {"assignees": ["khoi"]}}})
    assert rc == 0, out


def test_unassigned_issue_blocks_with_claim_command(repo):
    rc, out = _run(repo, "feat: x\n", {"me": "khoi", "issues": {"12": {"assignees": []}}})
    assert rc == 1
    assert "bash scripts/gitlab/claim.sh 12 --spec <slug>" in out


def test_issue_of_someone_else_blocks(repo):
    rc, out = _run(repo, "feat: x\n", {"me": "khoi", "issues": {"12": {"assignees": ["lan"]}}})
    assert rc == 1
    assert "assigned to lan" in out


def test_closed_issue_passes(repo):
    rc, out = _run(repo, "feat: x\n",
                   {"me": "khoi", "issues": {"12": {"state": "closed", "assignees": []}}})
    assert rc == 0, out


def test_forge_unreachable_warns_but_passes(repo):
    rc, out = _run(repo, "feat: x\n", {"fail": True})
    assert rc == 0
    assert "not blocking" in out


def test_message_ref_is_checked_when_branch_has_none(repo):
    data = {"me": "khoi", "issues": {"7": {"assignees": ["lan"]}}}
    rc, out = _run(repo, "fix: y\n\nRefs #7\n", data, branch="topic")
    assert rc == 1 and "#7" in out


def test_cross_project_and_ledger_refs_need_no_claim(repo):
    data = {"fail": True}  # would warn if asked; the point is it is not asked
    rc, out = _run(repo, "chore: z\n\nRefs other/proj#9 TD-1234\n", data, branch="topic")
    assert rc == 0 and "[claim]" not in out


def test_no_reference_still_blocks(repo):
    rc, out = _run(repo, "chore: z\n", {"me": "khoi", "issues": {}}, branch="topic")
    assert rc == 1 and "names no issue" in out


def test_skip_env_bypasses_claim(repo):
    rc, out = _run(repo, "feat: x\n", {"me": "khoi", "issues": {"12": {"assignees": []}}},
                   AGENTOS_STATUS_SKIP="handover in progress")
    assert rc == 0 and "skipped" in out


# --- labels + milestone (issue #1623; the #1485 case) -------------------------------------------
MINE = {"assignees": ["khoi"]}


def _with_vocab(repo):
    r = repo[0]
    (r / "scripts/gitlab").mkdir(parents=True, exist_ok=True)
    (r / "scripts/gitlab/labels.json").write_text(
        (ROOT / "scripts/gitlab/labels.json").read_text(encoding="utf-8"), encoding="utf-8")


def _spec(repo, slug: str, stage: bool = False):
    r, _, _, env = repo
    (r / "docs/specs").mkdir(parents=True, exist_ok=True)
    (r / f"docs/specs/{slug}.html").write_text("<html></html>\n", encoding="utf-8")
    if stage:
        subprocess.run(["git", "add", f"docs/specs/{slug}.html"], cwd=r, check=True, env=env)


def _issue(**kw):
    return {"me": "khoi", "issues": {"12": {**MINE, **kw}}}


def test_missing_area_label_blocks_with_label_fix(repo):
    _with_vocab(repo)
    rc, out = _run(repo, "feat: x\n", _issue(labels=["kind::feature", "P2", "status::doing"]))
    assert rc == 1, out
    assert "area:: missing" in out and 'glab issue update 12 --label "area::<' in out


def test_label_outside_vocabulary_blocks(repo):
    _with_vocab(repo)
    rc, out = _run(repo, "feat: x\n",
                   _issue(labels=["kind::feature", "P2", "area::payments", "status::doing"]))
    assert rc == 1 and "not in labels.json: area::payments" in out, out
    assert '--unlabel "area::payments"' in out


def test_two_kind_labels_block(repo):
    _with_vocab(repo)
    rc, out = _run(repo, "feat: x\n",
                   _issue(labels=["kind::feature", "kind::bug", "P2", "area::ui", "status::doing"]))
    assert rc == 1 and "exactly one allowed" in out, out


def test_shape_only_without_labels_json(repo):
    # no labels.json in the repo: any one kind::/P/area:: passes, a missing group still blocks
    rc, out = _run(repo, "feat: x\n", _issue(labels=["kind::x", "P9", "area::whatever"]))
    assert rc == 0, out
    rc, out = _run(repo, "feat: x\n", _issue(labels=["kind::x", "area::whatever"]))
    assert rc == 1 and "P missing" in out, out


def test_no_milestone_blocks_with_claim_command(repo):
    _with_vocab(repo)
    rc, out = _run(repo, "feat: x\n", _issue(milestone=None))
    assert rc == 1 and "has no milestone" in out, out
    assert "bash scripts/gitlab/claim.sh 12 --spec <slug>" in out


def test_milestone_without_spec_file_blocks(repo):
    _with_vocab(repo)
    rc, out = _run(repo, "feat: x\n", _issue(milestone="sprint-42"))
    assert rc == 1 and "neither backlog nor a spec slug" in out, out


def test_milestone_matching_existing_spec_passes(repo):
    _with_vocab(repo)
    _spec(repo, "ui-i18n-en")
    rc, out = _run(repo, "feat: x\n", _issue(milestone="ui-i18n-en"))
    assert rc == 0, out


def test_staged_spec_with_backlog_milestone_blocks(repo):
    """#1485: the commit edits docs/specs/ui-i18n-en.html, the issue stayed on `backlog`."""
    _with_vocab(repo)
    _spec(repo, "ui-i18n-en", stage=True)
    rc, out = _run(repo, "feat: x\n", _issue(milestone="backlog"))
    assert rc == 1, out
    assert "bash scripts/gitlab/claim.sh 12 --spec ui-i18n-en" in out


def test_staged_spec_matching_milestone_passes(repo):
    _with_vocab(repo)
    _spec(repo, "ui-i18n-en", stage=True)
    _spec(repo, "_template")
    rc, out = _run(repo, "feat: x\n", _issue(milestone="ui-i18n-en"))
    assert rc == 0, out


def test_closed_issue_skips_metadata(repo):
    _with_vocab(repo)
    rc, out = _run(repo, "feat: x\n", _issue(state="closed", labels=[], milestone=None))
    assert rc == 0, out
