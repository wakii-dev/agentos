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

    def __init__(self, mrs, issue_state):
        self.mrs, self.issue_state, self.calls = mrs, issue_state, []

    def call(self, method, path, data=None):
        self.calls.append((method, path, data))
        if path.startswith("/repository/commits/"):
            return self.mrs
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
