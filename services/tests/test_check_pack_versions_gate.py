"""#2085 F-14 / F-15 — the pack-version gate covers a clean ``git merge`` and never skips in silence.

Real git on a throw-away repo whose ``scripts/`` and ``.githooks/`` entries are symlinks to the
REAL files (so a red here is a red on the shipped hook, not on a copy):

* F-14 — a clean ``git merge`` runs ``pre-merge-commit`` and never ``pre-commit``; the F-1 table
  collision (both sides bumped to the same version, each with another row) was born from such a
  merge. ``pre-merge-commit`` runs the SAME script as ``pre-commit``'s gate [I].
* F-15 — no ``origin/ci`` ⇒ a visible warning (not a block); a ``--base`` that names no commit ⇒
  exit 2 on stderr (it used to make every pack «new» and pass), first stdout line ``base=<sha7>``.

The gate is a LOCAL hook; there is no CI job for it (spec ams-sr-23-ict-order-checks).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACK = "services/runtime/workforce_seed/packs/p.json"
LINKS = ("scripts/check_pack_versions.py", "scripts/check-pack-versions-gate.sh",
         "scripts/lib/repo-python.sh", ".githooks/pre-merge-commit")

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def _pack(version: str, top: str | None = None, bottom: str | None = None) -> str:
    """A pack file whose first and last row sit > 3 lines apart: two branches that each add a row
    at one end merge WITHOUT a conflict (git merges non-overlapping hunks)."""
    mid = [{"a": f"x{i}"} for i in range(2, 9)]
    rows = ([{"a": "x1"}] + ([{"a": top}] if top else []) + mid
            + ([{"a": bottom}] if bottom else []) + [{"a": "x9"}])
    body = ",\n".join("    " + json.dumps(r) for r in rows)
    return ('{\n "tables": [\n  {\n   "name": "fields",\n   "version": "%s",\n'
            '   "columns": [{"name": "a", "type": "string"}],\n   "rows": [\n%s\n   ]\n  }\n ],\n'
            ' "workflows": []\n}\n' % (version, body))


class _Repo:
    def __init__(self, path: Path, shim: Path):
        self.path = path
        self.env = {**os.environ, "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}",
                    "GIT_EDITOR": "true", "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}

    def run(self, *cmd: str, check: bool = True) -> subprocess.CompletedProcess:
        done = subprocess.run(cmd, cwd=self.path, env=self.env, capture_output=True,
                              encoding="utf-8", check=False)
        if check and done.returncode:
            raise AssertionError(f"{cmd}: {done.stdout}{done.stderr}")
        return done

    def write(self, rel: str, text: str) -> None:
        (self.path / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.path / rel).write_text(text, encoding="utf-8")

    def commit(self, msg: str) -> str:
        self.run("git", "add", "-A")
        self.run("git", "commit", "-q", "--allow-empty", "--no-verify", "-m", msg)  # the hooks are under test below
        return self.run("git", "rev-parse", "HEAD").stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> _Repo:
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "python").symlink_to(sys.executable)  # the hooks call plain ``python``
    work = tmp_path / "work"
    work.mkdir()
    r = _Repo(work, shim)
    r.run("git", "init", "-q", "-b", "main")
    r.run("git", "config", "core.hooksPath", ".githooks")
    for rel in LINKS:
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).symlink_to(ROOT / rel)
    r.write(PACK, _pack("1.0.0"))
    r.write("notes.txt", "base\n")
    r.commit("base")
    return r


def _ci(repo: _Repo, text: str) -> str:
    """Commit ``text`` as the pack on a side branch and publish it as ``origin/ci``."""
    repo.run("git", "checkout", "-q", "-b", "ci-side")
    repo.write(PACK, text)
    sha = repo.commit("ci")
    repo.run("git", "update-ref", "refs/remotes/origin/ci", sha)
    repo.run("git", "checkout", "-q", "main")
    return sha


def _hook_present(repo: _Repo) -> bool:
    return (repo.path / ".githooks/pre-merge-commit").exists()


def test_clean_merge_of_ci_with_the_same_table_version_and_other_rows_is_blocked_f14(repo):
    """Both sides bumped fields 1.0.0 → 1.1.0, ci added a row at the top, the branch one at the
    bottom: git merges it cleanly (no conflict, no pre-commit) to «1.1.0 + both rows»."""
    _ci(repo, _pack("1.1.0", top="from-ci"))
    repo.write(PACK, _pack("1.1.0", bottom="from-branch"))
    head = repo.commit("branch")
    done = repo.run("git", "merge", "--no-edit", "origin/ci", check=False)
    assert done.returncode != 0, "a clean merge that mixes two contents of one table version got through"
    assert "origin/ci" in done.stdout + done.stderr
    assert repo.run("git", "rev-parse", "HEAD").stdout.strip() == head   # no merge commit made


def test_the_merge_above_is_really_clean_without_the_hook_f14(repo):
    """The premise of the test above: without ``pre-merge-commit`` that merge SUCCEEDS (so only
    the hook stops it) — and ``pre-commit`` is not involved in it."""
    _ci(repo, _pack("1.1.0", top="from-ci"))
    repo.write(PACK, _pack("1.1.0", bottom="from-branch"))
    repo.commit("branch")
    (repo.path / ".githooks/pre-merge-commit").unlink()
    done = repo.run("git", "merge", "--no-edit", "origin/ci", check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "from-ci" in (repo.path / PACK).read_text() and "from-branch" in (repo.path / PACK).read_text()


def test_a_clean_merge_of_a_correct_bump_is_not_blocked_f14(repo):
    """ROOT O-2: the gate must not stop a right merge — ci bumped the table, the branch only
    touched another file."""
    _ci(repo, _pack("1.1.0", top="from-ci"))
    repo.write("notes.txt", "branch\n")
    repo.commit("branch")
    done = repo.run("git", "merge", "--no-edit", "origin/ci", check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "base=" in done.stdout + done.stderr  # …and the hook did run


def test_both_hooks_run_the_one_gate_script_and_no_copy_of_its_logic_f14():
    pre_commit = (ROOT / ".githooks/pre-commit").read_text(encoding="utf-8")
    pre_merge = (ROOT / ".githooks/pre-merge-commit").read_text(encoding="utf-8")
    assert "scripts/check-pack-versions-gate.sh" in pre_commit
    assert "scripts/check-pack-versions-gate.sh" in pre_merge
    for text in (pre_commit, pre_merge):
        assert "check_pack_versions.py" not in re.sub(r"(?m)^\s*#.*$", "", text)
    assert os.access(ROOT / ".githooks/pre-merge-commit", os.X_OK)


def test_no_origin_ci_is_a_visible_warning_not_a_silent_skip_f15(repo):
    done = repo.run("bash", "scripts/check-pack-versions-gate.sh", check=False)
    out = done.stdout + done.stderr
    assert done.returncode == 0, out  # a warning, never a block
    assert "no origin/ci" in out and "git fetch origin ci" in out


def test_with_origin_ci_there_is_no_such_warning_f15(repo):
    _ci(repo, _pack("1.0.0"))
    done = repo.run("bash", "scripts/check-pack-versions-gate.sh", check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "no origin/ci" not in done.stdout + done.stderr


def test_an_unresolvable_base_exits_nonzero_on_stderr_f15(repo):
    """It used to be exit 0 and no output: every pack looked «new» against a ref that is not there."""
    done = repo.run("python", "scripts/check_pack_versions.py", "--base", "origin/does-not-exist",
                    PACK, check=False)
    assert done.returncode == 2
    assert "origin/does-not-exist" in done.stderr and "không resolve được" in done.stderr
    assert "base=" not in done.stdout


def test_first_line_names_the_commit_compared_against_f15(repo):
    sha = _ci(repo, _pack("1.0.0"))
    done = repo.run("python", "scripts/check_pack_versions.py", "--base", "origin/ci", PACK)
    assert done.stdout.splitlines()[0] == f"base={sha[:7]} (origin/ci)"
    # a stale ref is visible: another sha7 for the same name after ci moves
    repo.run("git", "update-ref", "refs/remotes/origin/ci", repo.run("git", "rev-parse", "main").stdout.strip())
    again = repo.run("python", "scripts/check_pack_versions.py", "--base", "origin/ci", PACK)
    assert again.stdout.splitlines()[0] != done.stdout.splitlines()[0]


def test_the_gate_runs_without_a_bare_python_on_path_f22(repo):
    """#2085 F-22: the gate picks its interpreter through ``scripts/lib/repo-python.sh`` (TD-0066).
    A ``python`` that cannot run (exit 127, as on a machine without an activated venv) must not
    block a clean merge of a correct bump — ``python3`` is used instead."""
    shim = Path(repo.env["PATH"].split(os.pathsep)[0])
    (shim / "python").unlink()
    (shim / "python").write_text("#!/bin/sh\nexit 127\n", encoding="utf-8")
    (shim / "python").chmod(0o755)
    (shim / "python3").symlink_to(sys.executable)
    _ci(repo, _pack("1.1.0", top="from-ci"))
    repo.write("notes.txt", "branch\n")
    repo.commit("branch")
    done = repo.run("git", "merge", "--no-edit", "origin/ci", check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "base=" in done.stdout + done.stderr
