"""scripts/gitlab/claim.sh — one claim command (rules G10, P8.2; issue #1623).

Each case runs the real script in a throwaway clone of a local bare `origin` (branch `ci`) with a
stateful fake `glab` (CLAIM_GLAB) that serves `api` reads from a JSON file and applies PUT/POST
writes to it, so no network is touched and re-runs see the state the previous run left.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CLAIM = ROOT / "scripts/gitlab/claim.sh"

FAKE_GLAB = r"""#!/usr/bin/env python3
import json, os, sys
f = os.environ["FAKE_GLAB_DATA"]
d = json.load(open(f))
a = sys.argv[1:]
assert a[0] == "api", a
method = a[a.index("-X") + 1] if "-X" in a else "GET"
path = [x for x in a[1:] if x.startswith(("user", "projects/"))][0]
body = json.load(open(a[a.index("--input") + 1])) if "--input" in a else None
base = path.split("?")[0]
iss = d["issue"]
out = None
if method != "GET":
    d.setdefault("writes", []).append([method, base, body])
if base == "user":
    out = d["me"]
elif base == "projects/:id/issues/%d" % iss["iid"]:
    if method == "PUT":
        if "assignee_ids" in body:
            iss["assignees"] = [{"username": d["me"]["username"]}]
        labels = [l for l in iss["labels"] if l not in (body.get("remove_labels") or "").split(",")]
        for l in (body.get("add_labels") or "").split(","):
            if l and l not in labels:
                labels.append(l)
        iss["labels"] = labels
        if "milestone_id" in body:
            iss["milestone"] = [m for m in d["milestones"] if m["id"] == body["milestone_id"]][0]
    out = iss
elif base == "projects/:id/milestones":
    if method == "POST":
        m = {"id": 100 + len(d["milestones"]), "title": body["title"], "state": "active"}
        d["milestones"].append(m)
        out = m
    else:
        t = path.split("title=", 1)[1]
        out = [m for m in d["milestones"] if m["title"] == t]
elif base.endswith("/notes"):
    if method == "POST":
        d["notes"].append({"body": body["body"]})
        out = d["notes"][-1]
    else:
        out = d["notes"]
else:
    sys.stderr.write("404 Not Found\n"); sys.exit(1)
json.dump(d, open(f, "w"))
print(json.dumps(out))
"""

GOOD_LABELS = ["kind::feature", "P2", "area::tooling", "status::todo"]


@pytest.fixture()
def env(tmp_path: Path):
    genv = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"}
    seed, bare, clone = tmp_path / "seed", tmp_path / "origin.git", tmp_path / "main"
    for args, cwd in ((["init", "-q", "-b", "ci", str(seed)], tmp_path),
                      (["commit", "-q", "--allow-empty", "-m", "init"], seed),
                      (["clone", "-q", "--bare", str(seed), str(bare)], tmp_path),
                      (["clone", "-q", str(bare), str(clone)], tmp_path)):
        subprocess.run(["git", *args], cwd=cwd, check=True, env=genv)
    (clone / "scripts/gitlab").mkdir(parents=True)
    (clone / "scripts/gitlab/labels.json").write_text(
        (ROOT / "scripts/gitlab/labels.json").read_text(encoding="utf-8"), encoding="utf-8")
    (clone / "docs/specs").mkdir(parents=True)
    (clone / "docs/specs/ui-i18n-en.html").write_text("<html></html>\n", encoding="utf-8")
    glab = tmp_path / "glab"
    glab.write_text(FAKE_GLAB, encoding="utf-8")
    glab.chmod(0o755)
    return {"clone": clone, "glab": glab, "data": tmp_path / "glab.json", "genv": genv}


def _state(e, **issue):
    d = {"me": {"username": "khoi", "id": 7},
         "issue": {"iid": 12, "title": "Claim guard for tracker", "state": "opened",
                   "assignees": [], "labels": list(GOOD_LABELS),
                   "milestone": {"id": 1, "title": "backlog"}, **issue},
         "milestones": [{"id": 1, "title": "backlog", "state": "active"}], "notes": []}
    e["data"].write_text(json.dumps(d), encoding="utf-8")


def _claim(e, *args):
    p = subprocess.run(["bash", str(CLAIM), "12", *args], cwd=e["clone"], capture_output=True,
                       text=True, env={**e["genv"], "CLAIM_GLAB": str(e["glab"]),
                                       "FAKE_GLAB_DATA": str(e["data"])})
    return p.returncode, p.stdout + p.stderr, json.loads(e["data"].read_text(encoding="utf-8"))


def _branches(e):
    return subprocess.run(["git", "branch", "--format=%(refname:short)"], cwd=e["clone"],
                          capture_output=True, text=True, check=True).stdout.split()


def test_happy_path_sets_everything(env):
    _state(env)
    rc, out, d = _claim(env, "--spec", "ui-i18n-en")
    assert rc == 0, out
    iss = d["issue"]
    assert iss["assignees"] == [{"username": "khoi"}]
    assert "status::doing" in iss["labels"] and "status::todo" not in iss["labels"]
    assert iss["milestone"]["title"] == "ui-i18n-en"
    assert "feat/12-ui-i18n-en" in _branches(env)
    wt = env["clone"] / "tmp/wt-12"
    assert wt.is_dir() and (wt / ".git").exists()
    assert d["notes"] == [{"body": "Nhận việc: nhánh `feat/12-ui-i18n-en`"}]


def test_milestone_created_when_missing(env):
    _state(env)
    rc, out, d = _claim(env, "--spec", "ui-i18n-en", "--no-worktree")
    assert rc == 0, out
    created = [w for w in d["writes"] if w[:2] == ["POST", "projects/:id/milestones"]]
    assert created == [["POST", "projects/:id/milestones",
                        {"title": "ui-i18n-en", "description": "Spec docs/specs/ui-i18n-en.html"}]]


def test_existing_milestone_is_reused(env):
    _state(env)
    d = json.loads(env["data"].read_text())
    d["milestones"].append({"id": 5, "title": "ui-i18n-en", "state": "active"})
    env["data"].write_text(json.dumps(d))
    rc, out, d = _claim(env, "--spec", "ui-i18n-en", "--no-worktree")
    assert rc == 0, out
    assert not [w for w in d["writes"] if w[1] == "projects/:id/milestones"]
    assert d["issue"]["milestone"]["id"] == 5


def test_refuses_issue_of_someone_else(env):
    _state(env, assignees=[{"username": "lan"}])
    rc, out, d = _claim(env, "--spec", "ui-i18n-en")
    assert rc == 1 and "talk to lan" in out
    assert "writes" not in d and _branches(env) == ["ci"]


def test_refuses_closed_issue(env):
    _state(env, state="closed")
    rc, out, d = _claim(env, "--spec", "ui-i18n-en")
    assert rc == 1 and "closed" in out and "writes" not in d


def test_bad_labels_stop_with_fix_command(env):
    _state(env, labels=["kind::feature", "area::misc", "area::ui", "status::todo"])
    rc, out, d = _claim(env, "--spec", "ui-i18n-en")
    assert rc == 1, out
    assert "P missing" in out and "area:: 2 labels" in out
    assert 'glab issue update 12 --label "<P1|P2|P3>"' in out
    assert "writes" not in d


def test_missing_spec_file_stops(env):
    _state(env)
    rc, out, d = _claim(env, "--spec", "no-such-spec")
    assert rc == 1 and "docs/specs/no-such-spec.html does not exist" in out
    assert "writes" not in d


def test_without_spec_needs_a_valid_milestone(env):
    _state(env, milestone=None)
    rc, out, d = _claim(env)
    assert rc == 1 and "no milestone" in out and "writes" not in d
    _state(env, milestone={"id": 9, "title": "sprint-42"})
    rc, out, d = _claim(env)
    assert rc == 1 and "neither `backlog` nor a spec slug" in out


def test_backlog_without_spec_is_accepted(env):
    _state(env)
    rc, out, d = _claim(env, "--no-worktree")
    assert rc == 0, out
    assert "feat/12-claim-guard-for-tracker" in _branches(env)
    assert d["issue"]["milestone"]["title"] == "backlog"


def test_bug_gets_fix_branch(env):
    _state(env, labels=["kind::bug", "P1", "area::api", "status::todo"])
    rc, out, _ = _claim(env, "--no-worktree", "--slug", "null-guard")
    assert rc == 0, out
    assert "fix/12-null-guard" in _branches(env)


def test_rerun_is_a_noop(env):
    _state(env)
    rc, out, d1 = _claim(env, "--spec", "ui-i18n-en")
    assert rc == 0, out
    rc, out, d2 = _claim(env, "--spec", "ui-i18n-en")
    assert rc == 0, out
    assert "already yours — no change" in out
    assert d2["writes"] == d1["writes"] and len(d2["notes"]) == 1
    assert _branches(env).count("feat/12-ui-i18n-en") == 1


def test_dry_run_writes_nothing(env):
    _state(env)
    rc, out, d = _claim(env, "--spec", "ui-i18n-en", "--dry-run")
    assert rc == 0, out
    assert "writes" not in d and _branches(env) == ["ci"]
    assert not (env["clone"] / "tmp").exists()
    for want in ("would create milestone ui-i18n-en", "would assign @khoi",
                 "would set status::doing", "would add worktree tmp/wt-12", "would add note"):
        assert want in out, (want, out)
