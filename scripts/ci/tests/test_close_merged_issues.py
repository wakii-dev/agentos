"""close_merged_issues — closes `Closes #n` issues of MRs merged into ci (issues #1572)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "close_merged_issues", ROOT / "scripts/ci/close_merged_issues.py")
cmi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cmi)

PATH = "grp/sub/proj"
URL = "https://git.example.test/grp/sub/proj/-/work_items/12"


@pytest.mark.parametrize("text, want", [
    ("Closes #1", [1]),
    ("closes: #1, #2 and #3", [1, 2, 3]),
    ("Fixes #4\nResolves grp/sub/proj#5", [4, 5]),
    ("Implements #6 · Refs #7", [6]),            # Refs is not a closing keyword
    ("Closes other/proj#8 and #9", [9]),          # another project's issue is not ours to close
    ("Closes " + URL, [12]),
    ("See #10; mentions #11", []),
    ("closed #1 closing #1", [1]),                # unique
])
def test_closing_refs(text, want):
    assert cmi.closing_refs(text, PATH) == want


class FakeGitLab:
    """Mirrors GitLab for an MR into a non-default branch: closes_issues is EMPTY (seen on !107)."""

    def __init__(self, mrs, issue_state, merged=(), jobs=()):
        self.mrs, self.issue_state, self.calls = mrs, issue_state, []
        self.merged, self.jobs = list(merged), list(jobs)

    def call(self, method, path, data=None):
        self.calls.append((method, path, data))
        if path.startswith("/repository/commits/"):
            return self.mrs
        if path.startswith("/merge_requests?"):
            return self.merged
        if path.startswith("/jobs?"):
            return self.jobs
        if path.endswith("/closes_issues"):
            return []
        if method == "GET" and path.startswith("/issues/"):
            return {"state": self.issue_state.get(int(path.rsplit("/", 1)[1]), "opened")}
        return {}


def _puts(gl):
    return [(p, d) for m, p, d in gl.calls if m == "PUT"]


def test_closes_open_issues_named_in_merged_ci_mr():
    gl = FakeGitLab([{"iid": 7, "state": "merged", "target_branch": "ci", "title": "feat: x",
                      "description": "Closes #1, #2\n\nRefs #3"}], {2: "closed"})
    assert cmi.close_for_commit(gl, PATH, "abc123") == [(7, 1)]
    (path, data), = _puts(gl)
    assert path == "/issues/1" and data["state_event"] == "close"
    assert "status::doing" in data["remove_labels"]
    assert ("POST", "/issues/1/notes") in [(m, p) for m, p, _ in gl.calls]


def test_ignores_mrs_not_merged_into_ci():
    gl = FakeGitLab([{"iid": 8, "state": "merged", "target_branch": "main", "description": "Closes #1"},
                     {"iid": 9, "state": "opened", "target_branch": "ci", "description": "Closes #1"}],
                    {})
    assert cmi.close_for_commit(gl, PATH, "abc123") == []
    assert _puts(gl) == []


def test_main_needs_token_on_ci(monkeypatch, capsys):
    monkeypatch.setenv("CI_COMMIT_BRANCH", "ci")
    monkeypatch.delenv("GITLAB_ISSUE_TOKEN", raising=False)
    assert cmi.main() == 1
    assert "GITLAB_ISSUE_TOKEN" in capsys.readouterr().err


def test_main_noop_off_ci(monkeypatch):
    monkeypatch.setenv("CI_COMMIT_BRANCH", "feat/1-x")
    assert cmi.main() == 0


def test_last_success_skips_this_job_and_other_jobs():
    gl = FakeGitLab([], {}, jobs=[
        {"id": 9, "name": "close-merged-issues", "ref": "ci", "started_at": "2026-10-30T10:20:00Z"},
        {"id": 8, "name": "deploy-eks", "ref": "ci", "started_at": "2026-10-30T10:10:00Z"},
        {"id": 7, "name": "close-merged-issues", "ref": "ci", "started_at": "2026-10-30T10:00:00Z"},
    ])
    assert cmi.last_success_at(gl, "9") == "2026-10-30T10:00:00Z"
    assert cmi.last_success_at(FakeGitLab([], {}), "9") is None


def test_merges_whose_own_pipeline_was_cancelled_are_covered():
    """#1591: auto-cancel dropped the runs of !11 and !12; the run of !13 must close all three."""
    since = "2026-10-30T10:00:00Z"
    merged = [
        {"iid": 11, "state": "merged", "target_branch": "ci", "merged_at": "2026-10-30T10:05:00Z",
         "description": "Closes #1"},
        {"iid": 12, "state": "merged", "target_branch": "ci", "merged_at": "2026-10-30T10:06:00Z",
         "description": "Closes #2"},
        {"iid": 5, "state": "merged", "target_branch": "ci", "merged_at": "2026-10-30T09:00:00Z",
         "description": "Closes #3"},   # merged before the last good run: already handled
    ]
    own = [{"iid": 13, "state": "merged", "target_branch": "ci", "merged_at": "2026-10-30T10:07:00Z",
            "description": "Closes #4"}]
    gl = FakeGitLab(own, {}, merged=merged)
    got = cmi.close_for_commit(gl, PATH, "abc123", since)
    assert sorted(got) == [(11, 1), (12, 2), (13, 4)]       # #3 (e.g. reopened on purpose) untouched


def test_without_a_previous_run_only_this_commit_is_used():
    own = [{"iid": 13, "state": "merged", "target_branch": "ci", "description": "Closes #4"}]
    gl = FakeGitLab(own, {}, merged=[{"iid": 11, "state": "merged", "target_branch": "ci",
                                      "merged_at": "2026-10-30T10:05:00Z", "description": "Closes #1"}])
    assert cmi.close_for_commit(gl, PATH, "abc123", None) == [(13, 4)]
    assert not any(p.startswith("/merge_requests?") for _, p, _ in gl.calls)
