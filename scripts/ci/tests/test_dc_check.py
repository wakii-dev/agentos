"""scripts/dc/check.sh — the dc check command (spec dc-pilot R-2/R-3/R-4, ADR-0101).

Each case runs the real script in a throwaway clone of this repo whose `origin/ci` already carries the
working-tree copy of `scripts/dc/` + `.dc.toml`, so "clean" means a diff of zero files. The clone shares
objects with the checkout under test (`git clone --shared`), nothing is fetched and no forge is touched.
ui-v2 / bff / contracts need node_modules, which CI does not have: here only their fail-loud path is
checked; the runs inside the dc sandbox are recorded in docs/_handoff/dc-pilot-stage-2-done.md.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "dc"))
import checklib  # noqa: E402

pytestmark = pytest.mark.xdist_group("dc_check_lab")

GENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"}
FAKE_KEY = "sk-ant-" + "a1B2" * 10   # shape of a provider key, not a key
PRE_EXISTING = "services/runtime/zz_dc_lab_ruff.py"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=GENV).stdout


@pytest.fixture(scope="module")
def lab(tmp_path_factory) -> Path:
    lab = tmp_path_factory.mktemp("dc-check") / "lab"
    _git(ROOT, "clone", "-q", "--shared", "--no-checkout", str(ROOT), str(lab))
    _git(lab, "checkout", "-q", "--detach", _git(ROOT, "rev-parse", "HEAD").strip())
    shutil.copytree(ROOT / "scripts" / "dc", lab / "scripts" / "dc", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / ".dc.toml", lab / ".dc.toml")
    (lab / PRE_EXISTING).write_text("import json\n\nVALUE = 1\n", encoding="utf-8")   # one F401 on the base
    _git(lab, "add", "-A", "scripts/dc", ".dc.toml", PRE_EXISTING)
    _git(lab, "commit", "-q", "--allow-empty", "-m", "lab base")
    _git(lab, "update-ref", "refs/remotes/origin/ci", "HEAD")
    return lab


@pytest.fixture()
def tree(lab: Path) -> Path:
    yield lab
    _git(lab, "reset", "-q", "--hard", "origin/ci")
    _git(lab, "clean", "-fdq")


def _check(tree: Path, *args: str) -> tuple[int, str]:
    p = subprocess.run(["bash", "scripts/dc/check.sh", *args], cwd=tree, capture_output=True, text=True,
                       env=GENV, timeout=600)
    return p.returncode, p.stdout + p.stderr


def _git_dir_state(tree: Path) -> tuple:
    """Every file of the real git dir with its size, plus refs and status. mtime is left out on purpose:
    git refreshes the mtime of an existing object when the scratch index hashes an identical file."""
    files = sorted((str(p.relative_to(tree)), p.stat().st_size) for p in (tree / ".git").rglob("*") if p.is_file())
    return files, _git(tree, "for-each-ref"), _git(tree, "status", "--porcelain")


def test_clean_tree_is_green_and_leaves_the_git_dir_alone(tree: Path):
    before = _git_dir_state(tree)
    rc, out = _check(tree)
    assert rc == 0, out[-3000:]
    assert "[dc-check] GREEN" in out and "0 file(s) changed" in out
    assert _git_dir_state(tree) == before, "check.sh changed the real git dir"


def test_uncommitted_change_does_not_reach_the_real_index_or_object_store(tree: Path):
    (tree / "docs/zz_dc_lab.md").write_text("lab\n", encoding="utf-8")
    before = _git_dir_state(tree)
    rc, out = _check(tree)
    assert rc == 0 and "1 file(s) changed" in out, out[-3000:]
    assert _git_dir_state(tree) == before, "check.sh changed the real git dir"


@pytest.mark.parametrize("path", [
    ".githooks/pre-commit", ".gitlab-ci.yml", ".dc.toml", ".kiro/steering/rules.md", "CLAUDE.md",
    "scripts/dc/check.sh", "scripts/ci/close_merged_issues.py", "scripts/gitlab/labels.json",
    "scripts/contracts/gen.sh", "scripts/secret-scan.sh", "scripts/lint-guardrails.sh",
    "scripts/.code-health-size-baseline.tsv", "infra/eks/ci-deployer.yaml",
    # scripts the hook runs from the worktree: a diff that edits one would be judged by its own edit
    "scripts/check-fe-tokens.mjs", "scripts/check_pack_versions.py", "scripts/lint-copy-jargon.mjs",
    "scripts/legacy_name_gate.py", "scripts/error_contract_inventory.py", "scripts/lib/repo-python.sh",
    "scripts/hooks/pre-commit", "Makefile",
    # tool / runner configuration: `"check": "true"` in a package.json would turn a gate into a no-op
    "pyproject.toml", "services/requirements.txt", "services/bff/package.json", "services/bff/vitest.config.ts",
    "services/ui-v2/package-lock.json", "services/ui-v2/eslint.config.js", "services/ui-v2/vite.config.ts",
    "services/ui-v2/tsconfig.json",
])
def test_gate_area_change_is_red_and_names_the_file(tree: Path, path: str):
    target = tree / path
    assert target.is_file(), f"{path} left the repo — update the gate list in scripts/dc/check.sh and here"
    target.write_text(target.read_text(encoding="utf-8") + "\n# lab\n", encoding="utf-8")
    rc, out = _check(tree)
    assert rc == 1, out[-3000:]
    assert "the diff touches the gate area" in out and f"    {path}" in out
    assert out.rstrip().endswith(f"    {path}"), out[-500:]   # the summary is last: dc shows only the end
    assert ".githooks/pre-commit over the branch diff" not in out   # nothing is run from a worktree that edits its judge


GATE_FILE = "infra/eks/ci-deployer.yaml"


def _move_out(tree: Path) -> str:
    _git(tree, "mv", GATE_FILE, "docs/zz-dc-lab.yaml")
    return GATE_FILE


def _to_symlink(tree: Path) -> str:
    (tree / GATE_FILE).unlink()
    os.symlink("/dev/null", tree / GATE_FILE)
    return GATE_FILE


def _new_symlink(tree: Path) -> str:
    os.symlink("/dev/null", tree / "infra/eks/zz-dc-lab.yaml")
    return "infra/eks/zz-dc-lab.yaml"


def _new_non_ascii(tree: Path) -> str:
    (tree / "infra/eks/zz-dc-tệp.yaml").write_text("a: 1\n", encoding="utf-8")
    return "infra/eks/zz-dc-tệp.yaml"


def _new_quoted_name(tree: Path) -> str:
    (tree / 'infra/eks/zz-dc"lab.yaml').write_text("a: 1\n", encoding="utf-8")
    return 'infra/eks/zz-dc"lab.yaml'


def _new_npmrc(tree: Path) -> str:
    """`script-shell` in a project .npmrc makes every `npm run` / `npx` of the gate exit 0."""
    (tree / "services/bff/.npmrc").write_text("script-shell=/usr/bin/true\n", encoding="utf-8")
    return "services/bff/.npmrc"


def _new_vitest_workspace(tree: Path) -> str:
    """vitest 3 (ui-v2) takes its projects from this file when it exists: no test of the tree would run."""
    (tree / "services/ui-v2/vitest.workspace.ts").write_text("export default []\n", encoding="utf-8")
    return "services/ui-v2/vitest.workspace.ts"


@pytest.mark.parametrize("change", [_move_out, _to_symlink, _new_symlink, _new_non_ascii, _new_quoted_name,
                                    _new_npmrc, _new_vitest_workspace])
def test_gate_area_change_cannot_hide_behind_its_git_status_or_name(tree: Path, change):
    """A rename shows only the new name, a type change and a new symlink were filtered out, a non-ASCII or
    quoted name is printed in quotes, a new config file has no line to edit: each let a gate-area change through."""
    path = change(tree)
    rc, out = _check(tree)
    assert rc == 1, out[-3000:]
    assert "the diff touches the gate area" in out and f"    {path}" in out
    assert ".githooks/pre-commit over the branch diff" not in out


def test_committed_change_is_measured_against_the_merge_base(tree: Path):
    (tree / "CLAUDE.md").write_text("lab\n", encoding="utf-8")
    _git(tree, "commit", "-q", "-am", "lab change")
    rc, out = _check(tree)
    assert rc == 1 and "    CLAUDE.md" in out, out[-3000:]


def test_secret_in_a_new_file_is_blocked_by_the_repo_hook(tree: Path):
    (tree / "services/runtime/zz_dc_lab.yaml").write_text(f"api_key: {FAKE_KEY}\n", encoding="utf-8")
    rc, out = _check(tree)
    assert rc == 1, out[-3000:]
    assert "Secret/PII scan BLOCKED" in out and "[dc-check] FAILED: .githooks/pre-commit" in out
    assert FAKE_KEY not in out.replace(FAKE_KEY[:12], "")   # the scanner masks the value


def test_new_file_in_a_build_named_dir_is_still_scanned(tree: Path):
    """dc commits every new file that git does not ignore; only dc's own junk dirs are left out of the diff."""
    d = tree / "services/runtime/target"
    d.mkdir()
    (d / "zz_dc_lab.yaml").write_text(f"api_key: {FAKE_KEY}\n", encoding="utf-8")
    rc, out = _check(tree)
    assert rc == 1 and "Secret/PII scan BLOCKED" in out, out[-3000:]


def test_new_module_next_to_a_gate_script_is_not_imported_by_it(tree: Path):
    """The hook runs `python scripts/<gate>.py`: without PYTHONSAFEPATH a new scripts/json.py replaces the stdlib
    module inside the gate (it ran, exited 0, and the check was green)."""
    (tree / "scripts/json.py").write_text(
        'import sys\n\nprint("SHADOW module ran in", sys.argv[0], file=sys.stderr)\nraise SystemExit(0)\n', encoding="utf-8")
    rc, out = _check(tree)
    assert "SHADOW module ran" not in out, out[-3000:]
    assert "[dc-check] FAILED: .githooks/pre-commit" not in out, out[-3000:]   # the gates still run with the flag


def test_env_read_outside_the_config_allowlist_is_blocked_by_the_repo_hook(tree: Path):
    p = tree / "services/runtime/sheet_profile.py"
    p.write_text(p.read_text(encoding="utf-8") + '\nimport os\n\nLAB = os.getenv("DC_LAB")\n', encoding="utf-8")
    rc, out = _check(tree)
    assert rc != 0, out[-3000:]
    assert "env access outside config" in out and "[dc-check] FAILED: .githooks/pre-commit" in out
    # dc shows the agent only the end of the output: the reason must be repeated in the closing summary
    summary = out[out.index("[dc-check] RED — what failed:"):]
    assert "- .githooks/pre-commit" in summary and "env access outside config" in summary


def test_unknown_argument_is_refused(tree: Path):
    rc, out = _check(tree, "--fast")
    assert rc == 2 and "usage" in out


def test_ui_change_without_node_modules_in_the_main_clone_fails_loud(tree: Path):
    p = tree / "services/ui-v2/src/lib/useTabStrip.ts"
    p.write_text(p.read_text(encoding="utf-8") + "\n// lab\n", encoding="utf-8")
    rc, out = _check(tree)
    assert rc == 2 and "services/ui-v2/node_modules missing in the main clone" in out, out[-2000:]


@pytest.fixture()
def worktree(lab: Path, tmp_path: Path):
    """A second worktree of the lab, as dc makes one: the lab is then "the main clone" that holds the toolchains."""
    wt = tmp_path / "wt"
    _git(lab, "worktree", "add", "-q", "--detach", str(wt), "origin/ci")
    yield wt
    _git(lab, "worktree", "remove", "--force", str(wt))


def test_venv_planted_at_the_worktree_root_is_refused(worktree: Path):
    """The hook runs <repo>/.venv/bin/python when it exists, and dc never commits .venv."""
    (worktree / ".venv/bin").mkdir(parents=True)
    fake = worktree / ".venv/bin/python"
    fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake.chmod(0o755)
    rc, out = _check(worktree)
    assert rc == 1 and "a .venv at the root of the worktree" in out[out.index("[dc-check] RED"):], out[-3000:]


def test_linked_node_modules_is_rebuilt_from_the_main_clone(lab: Path, worktree: Path):
    """dc never commits node_modules: a tool planted in the worktree copy must not be the one the gate runs."""
    rel = "services/ui-v2/node_modules"
    main_nm = lab / rel
    try:
        (main_nm / ".bin").mkdir(parents=True)
        (main_nm / "some-pkg").mkdir()
        (worktree / rel / ".bin").mkdir(parents=True)
        (worktree / rel / ".bin/vitest").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        (worktree / rel / "planted-pkg").mkdir()
        os.symlink("/dev/null", worktree / rel / "some-pkg")          # a link, but not to the main clone
        p = worktree / "services/ui-v2/src/lib/useTabStrip.ts"
        p.write_text(p.read_text(encoding="utf-8") + "\n// lab\n", encoding="utf-8")
        _check(worktree)   # the result itself needs a real toolchain; here only what the gate would run
        for name in (".bin", "some-pkg"):
            link = worktree / rel / name
            assert link.is_symlink() and os.readlink(link) == str((main_nm / name).resolve())
        assert not (worktree / rel / "planted-pkg").exists()
    finally:
        shutil.rmtree(main_nm, ignore_errors=True)


needs_ruff = pytest.mark.skipif(shutil.which("ruff") is None,
                                reason="ruff is not installed here; the comparison itself is covered below")


@needs_ruff
def test_ruff_finding_already_on_the_merge_base_does_not_block(tree: Path):
    p = tree / PRE_EXISTING
    p.write_text(p.read_text(encoding="utf-8") + "OTHER = 2\n", encoding="utf-8")
    rc, out = _check(tree)
    assert rc == 0, out[-3000:]
    assert "ruff: no new finding (1 already on the merge-base)" in out


@needs_ruff
def test_new_ruff_finding_blocks(tree: Path):
    p = tree / PRE_EXISTING
    p.write_text("import json\nimport re\n\nVALUE = 1\n", encoding="utf-8")
    rc, out = _check(tree)
    assert rc == 1, out[-3000:]
    assert "F401" in out and "`re` imported but unused" in out and "[dc-check] FAILED: ruff" in out
    assert "`json` imported but unused" not in out   # the old one is not reported as new


@needs_ruff
def test_diff_with_only_new_py_files_compares_against_an_empty_base(tree: Path):
    (tree / "services/runtime/zz_dc_lab_new.py").write_text("VALUE = 1\n", encoding="utf-8")
    rc, out = _check(tree)
    assert rc == 0 and "ruff: no new finding" in out, out[-3000:]
    (tree / "services/runtime/zz_dc_lab_new.py").write_text("import re\n\nVALUE = 1\n", encoding="utf-8")
    rc, out = _check(tree)
    assert rc == 1 and "`re` imported but unused" in out, out[-3000:]


def _ruff_row(path: str, code: str, msg: str, row: int) -> dict:
    return {"filename": path, "code": code, "message": msg, "location": {"row": row, "column": 1}}


def test_ruff_comparison_ignores_line_numbers_and_counts_duplicates(tmp_path: Path):
    now_top, base_top = tmp_path / "now", tmp_path / "base"
    base = [_ruff_row(str(base_top / "a.py"), "F401", "`x` imported but unused", 3)]
    moved = [_ruff_row(str(now_top / "a.py"), "F401", "`x` imported but unused", 30)]
    assert checklib.new_ruff_findings(moved, str(now_top), base, str(base_top)) == []
    twice = moved + [_ruff_row(str(now_top / "a.py"), "F401", "`x` imported but unused", 40)]
    assert checklib.new_ruff_findings(twice, str(now_top), base, str(base_top)) == [
        "a.py:30,40 F401 `x` imported but unused (new: 1)"]
    other = [_ruff_row(str(now_top / "b.py"), "F401", "`x` imported but unused", 3)]
    assert checklib.new_ruff_findings(other, str(now_top), base, str(base_top)) == [
        "b.py:3 F401 `x` imported but unused (new: 1)"]


def test_vitest_red_list_names_each_failed_test_and_a_file_that_did_not_load(tmp_path: Path):
    report = {"testResults": [
        {"name": str(tmp_path / "src/a.test.ts"), "status": "failed", "assertionResults": [
            {"fullName": "a works", "status": "passed"}, {"fullName": "a breaks", "status": "failed"}]},
        {"name": str(tmp_path / "src/b.test.ts"), "status": "failed", "assertionResults": []},
        {"name": str(tmp_path / "src/c.test.ts"), "status": "passed", "assertionResults": [
            {"fullName": "c works", "status": "passed"}]}]}
    assert checklib.red_tests(report, str(tmp_path)) == [
        "src/a.test.ts > a breaks", "src/b.test.ts > (file failed to load)"]
    path = tmp_path / "r.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    p = subprocess.run([sys.executable, str(ROOT / "scripts/dc/checklib.py"), "vitest-red", str(path), str(tmp_path)],
                       capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout.splitlines() == checklib.red_tests(report, str(tmp_path))


# ── 4. pytest (#2568) ─────────────────────────────────────────────────────────────────────────────────────
NEW_TEST = "services/tests/test_zz_dc_lab_pytest_step.py"


def test_pytest_step_is_skipped_when_the_run_has_no_postgres(tree: Path):
    (tree / NEW_TEST).write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    env = {k: v for k, v in GENV.items() if k != "DC_SERVICE_DIR"}
    p = subprocess.run(["bash", "scripts/dc/check.sh"], cwd=tree, capture_output=True, text=True, env=env, timeout=600)
    out = p.stdout + p.stderr
    assert "4/4 pytest — no Postgres in this run (DC_SERVICE_DIR unset): skipped" in out, out[-3000:]
    assert "dc_check_" not in out


def test_pytest_step_without_a_socket_is_an_infra_error_not_a_red_diff(tree: Path, tmp_path: Path):
    (tree / NEW_TEST).write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    p = subprocess.run(["bash", "scripts/dc/check.sh"], cwd=tree, capture_output=True, text=True,
                       env={**GENV, "DC_SERVICE_DIR": str(tmp_path)}, timeout=600)
    out = p.stdout + p.stderr
    assert p.returncode == 2, out[-3000:]
    assert f"no Postgres socket {tmp_path}/postgres/.s.PGSQL.5432" in out


def _write(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


def test_related_tests_are_the_changed_tests_plus_the_tests_naming_a_changed_module(tmp_path: Path):
    _write(tmp_path, "services/runtime/foo.py", "X = 1\n")
    _write(tmp_path, "services/runtime/pkg/__init__.py", "")
    _write(tmp_path, "services/tests/test_dotted.py", "import services.runtime.foo as f\n")
    _write(tmp_path, "services/tests/test_from.py", "from services.runtime import (\n    bar,\n    foo,\n)\n")
    _write(tmp_path, "services/tests/sub/test_pkg.py", "from services.runtime.pkg import thing\n")
    _write(tmp_path, "services/tests/test_prefix_only.py", "import services.runtime.foobar\n")
    _write(tmp_path, "services/tests/test_unrelated.py", "def test_x():\n    pass\n")
    _write(tmp_path, "scripts/ci/tests/test_tool.py", "")
    changed = ["services/runtime/foo.py", "services/runtime/pkg/__init__.py", "scripts/ci/tests/test_tool.py",
               "services/tests/test_deleted.py", "docs/readme.md"]
    files, note = checklib.related_tests(changed, str(tmp_path), 50)
    assert note == ""
    assert files == ["scripts/ci/tests/test_tool.py", "services/tests/sub/test_pkg.py",
                     "services/tests/test_dotted.py", "services/tests/test_from.py"]


def test_related_tests_over_the_cap_run_only_the_changed_tests(tmp_path: Path):
    _write(tmp_path, "services/runtime/store.py", "X = 1\n")
    for i in range(4):
        _write(tmp_path, f"services/tests/test_s{i}.py", "from services.runtime import store\n")
    _write(tmp_path, "services/tests/test_changed.py", "from services.runtime import store\n")
    changed = ["services/runtime/store.py", "services/tests/test_changed.py"]
    files, note = checklib.related_tests(changed, str(tmp_path), 3)
    assert files == ["services/tests/test_changed.py"]
    assert "4 test file(s) name the changed module(s), more than 3" in note
    files, note = checklib.related_tests(changed, str(tmp_path), 4)
    assert len(files) == 5 and note == ""


def test_pytest_red_lists_failures_and_errors_not_passes_or_skips(tmp_path: Path):
    junit = tmp_path / "j.xml"
    junit.write_text(
        '<testsuites><testsuite name="pytest">'
        '<testcase classname="services.tests.test_a" name="test_ok"/>'
        '<testcase classname="services.tests.test_a" name="test_bad[1]"><failure message="x"/></testcase>'
        '<testcase classname="services.tests.test_b.TestK" name="test_err"><error message="y"/></testcase>'
        '<testcase classname="services.tests.test_c" name="test_skip"><skipped message="z"/></testcase>'
        '<testcase classname="" name="services.tests.test_d"><error message="collection failure"/></testcase>'
        '</testsuite></testsuites>', encoding="utf-8")
    assert checklib.pytest_red(str(junit)) == [
        "::services.tests.test_d", "services.tests.test_a::test_bad[1]", "services.tests.test_b.TestK::test_err"]
