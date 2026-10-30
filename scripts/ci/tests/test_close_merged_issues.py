"""close_merged_issues — closes `Closes #n` issues of MRs merged into ci (issue #1572)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("close_merged_issues", ROOT / "scripts/ci/close_merged_issues.py")
cmi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cmi)

PID = 42


class FakeGitLab:
    def __init__(self, mrs, closes):
        self.mrs, self.closes, self.calls = mrs, closes, []

    def call(self, method, path, data=None):
        self.calls.append((method, path, data))
        if path.startswith("/repository/commits/"):
            return self.mrs
        if path.endswith("/closes_issues"):
            return self.closes[int(path.split("/")[2])]
        return {}


def _closed(gl):
    return [p for m, p, d in gl.calls if m == "PUT"]


def test_closes_open_issues_of_mr_merged_into_ci():
    gl = FakeGitLab([{"iid": 7, "state": "merged", "target_branch": "ci"}],
                    {7: [{"iid": 1, "project_id": PID, "state": "opened"},
                         {"iid": 2, "project_id": PID, "state": "closed"},
                         {"iid": 3, "project_id": 999, "state": "opened"}]})
    assert cmi.close_for_commit(gl, PID, "abc123") == [(7, 1)]
    assert _closed(gl) == ["/issues/1"]
    put = [d for m, p, d in gl.calls if m == "PUT"][0]
    assert put["state_event"] == "close" and "status::doing" in put["remove_labels"]
    assert any(m == "POST" and p == "/issues/1/notes" for m, p, d in gl.calls)


def test_ignores_mrs_not_merged_into_ci():
    gl = FakeGitLab([{"iid": 8, "state": "merged", "target_branch": "main"},
                     {"iid": 9, "state": "opened", "target_branch": "ci"}],
                    {8: [{"iid": 1, "project_id": PID, "state": "opened"}],
                     9: [{"iid": 1, "project_id": PID, "state": "opened"}]})
    assert cmi.close_for_commit(gl, PID, "abc123") == []
    assert _closed(gl) == []


def test_main_needs_token_on_ci(monkeypatch, capsys):
    monkeypatch.setenv("CI_COMMIT_BRANCH", "ci")
    monkeypatch.delenv("GITLAB_ISSUE_TOKEN", raising=False)
    assert cmi.main() == 1
    assert "GITLAB_ISSUE_TOKEN" in capsys.readouterr().err


def test_main_noop_off_ci(monkeypatch):
    monkeypatch.setenv("CI_COMMIT_BRANCH", "feat/1-x")
    assert cmi.main() == 0
