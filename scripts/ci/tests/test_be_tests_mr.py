"""#2671 R-3: scripts/ci/be_tests_mr.py (the job `be-tests-mr`) and its wiring in .gitlab-ci.yml.

The script runs on tiny throwaway git repositories built with plumbing (no hook, no signing, no user
config): real range resolution, real `git archive` of the merge-base, and either a fake pytest runner
(logic of the verdict) or the real pytest on a two-line test (the whole path end to end).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
CI_DIR = ROOT / "scripts" / "ci"
CI_FILE = ROOT / ".gitlab-ci.yml"
TEST_ID = "services.tests.test_mod::test_value_is_expected"
GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}

sys.path.insert(0, str(CI_DIR))  # be_tests_mr imports assurance_git the way the job does (script dir first)
_spec = importlib.util.spec_from_file_location("be_tests_mr", CI_DIR / "be_tests_mr.py")
be = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(be)


def source_of_test(expected: int) -> str:
    return (
        "# names services.runtime.mod, so a change to that module selects this file\n"
        "from pathlib import Path\n\n\n"
        "def test_value_is_expected():\n"
        "    scope = {}\n"
        "    exec(Path('services/runtime/mod.py').read_text(), scope)\n"
        f"    assert scope['VALUE'] == {expected}\n"
    )


class Repo:
    """A throwaway repository; commits are made with plumbing only."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.mkdir(parents=True)
        self.git("init", "-q")

    def git(self, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(self.path), *args], check=True, capture_output=True,
                              text=True, env=GIT_ENV)
        return done.stdout.strip()

    def write(self, name: str, text: str) -> None:
        target = self.path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def commit(self, message: str) -> str:
        self.git("add", "-A")
        tree = self.git("write-tree")
        parent = subprocess.run(["git", "-C", str(self.path), "rev-parse", "-q", "--verify", "HEAD"],
                                capture_output=True, text=True, env=GIT_ENV).stdout.strip()
        sha = self.git("commit-tree", tree, "-m", message, *(["-p", parent] if parent else []))
        self.git("update-ref", "HEAD", sha)
        return sha


def build(tmp_path: Path, *, base_value: int = 1, base_expected: int = 1, head_value: int = 2,
          head_expected: int | None = None, extra_head: dict[str, str] | None = None) -> tuple[Repo, str, str]:
    """base commit: mod VALUE=base_value, one test expecting base_expected; head commit: the MR's change."""
    repo = Repo(tmp_path / "repo")
    repo.write("services/runtime/mod.py", f"VALUE = {base_value}\n")
    repo.write("services/tests/test_mod.py", source_of_test(base_expected))
    repo.write("README.md", "base\n")
    base = repo.commit("base")
    repo.write("services/runtime/mod.py", f"VALUE = {head_value}\n")
    if head_expected is not None:
        repo.write("services/tests/test_mod.py", source_of_test(head_expected))
    for name, text in (extra_head or {}).items():
        repo.write(name, text)
    return repo, base, repo.commit("head")


def args_for(repo: Repo, base: str, head: str, tmp_path: Path, *, flags: str = "-q", cap: int = 150,
             event_type: str = "", source: str = "merge_request_event") -> object:
    return be._parser().parse_args([
        "--pipeline-source", source, "--mr-base", base, "--head", head, f"--pytest-flags={flags}",
        "--max-files", str(cap), "--mr-event-type", event_type,
        "--output", str(tmp_path / "selection.json"), "--junit", str(tmp_path / "junit.xml"),
    ])


def junit(red: list[str]) -> str:
    cases = "".join(
        f'<testcase classname="{entry.split("::")[0]}" name="{entry.split("::")[1]}"><failure message="x"/></testcase>'
        for entry in red
    )
    return f'<testsuites><testsuite name="pytest" tests="{len(red)}">{cases}</testsuite></testsuites>'


class FakeRunner:
    """Stands for pytest: writes the junit of the tree it is asked to run in (MR tree vs merge-base tree)."""

    def __init__(self, repo: Repo, *, now: list[str] | None, base: list[str] | None, code: int = 1) -> None:
        self.repo, self.now, self.base, self.code, self.calls = repo, now, base, code, []

    def __call__(self, flags, files, junit_path: Path, cwd: Path) -> int:
        on_mr = Path(cwd).resolve() == self.repo.path.resolve()
        self.calls.append(("mr" if on_mr else "base", list(files)))
        red = self.now if on_mr else self.base
        if red is None:
            return 2  # pytest died before writing a report
        junit_path.write_text(junit(red), encoding="utf-8")
        return self.code if red else 0


# ── the verdict (fake pytest, real git) ──────────────────────────────────────────────────────────────

def test_new_red_blocks_and_is_named(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    runner = FakeRunner(repo, now=[TEST_ID], base=[])
    report, code = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert (code, report["verdict"]) == (1, "blocked")
    assert report["red_new"] == [TEST_ID] and report["red_on_merge_base"] == []
    assert report["selected"] == ["services/tests/test_mod.py"]
    assert runner.calls == [("mr", ["services/tests/test_mod.py"]), ("base", ["services/tests/test_mod.py"])]


def test_red_on_the_merge_base_too_is_listed_and_never_blocks(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    runner = FakeRunner(repo, now=[TEST_ID], base=[TEST_ID])
    report, code = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert (code, report["verdict"]) == (0, "pass")
    assert report["red_on_merge_base"] == [TEST_ID] and report["red_new"] == []


def test_only_the_difference_blocks(tmp_path: Path) -> None:
    other = "services.tests.test_mod::test_other"
    repo, base, head = build(tmp_path)
    runner = FakeRunner(repo, now=[TEST_ID, other], base=[TEST_ID])
    report, code = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert code == 1 and report["red_new"] == [other] and report["red_on_merge_base"] == [TEST_ID]


def test_a_test_file_new_in_the_mr_has_no_merge_base_twin_so_its_red_blocks(tmp_path: Path) -> None:
    new_test = "services.tests.test_added::test_x"
    repo, base, head = build(tmp_path, extra_head={"services/tests/test_added.py": "def test_x():\n    assert False\n"})
    runner = FakeRunner(repo, now=[new_test], base=None)  # nothing exists on the merge-base: it must not even run there
    report, code = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert code == 1 and report["red_new"] == [new_test]
    assert [side for side, _ in runner.calls] == ["mr"]


def test_green_run_passes(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    report, code = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path,
                              runner=FakeRunner(repo, now=[], base=[], code=0))
    assert (code, report["verdict"], report["pytest_exit"]) == (0, "pass", 0)


def test_nothing_related_runs_nothing(tmp_path: Path) -> None:
    repo = Repo(tmp_path / "repo")
    repo.write("services/runtime/mod.py", "VALUE = 1\n")
    repo.write("README.md", "a\n")
    base = repo.commit("base")
    repo.write("README.md", "b\n")
    head = repo.commit("head")
    runner = FakeRunner(repo, now=[], base=[])
    report, code = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert (code, report["verdict"], runner.calls) == (0, "no_related_tests", [])
    assert any("nothing to run" in note for note in report["notes"])


def test_pytest_that_wrote_no_report_is_incomplete_not_a_pass(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    report, code = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path,
                              runner=FakeRunner(repo, now=None, base=None))
    assert (code, report["verdict"]) == (2, "incomplete")
    assert "outside a test" in report["error"]


def test_a_merge_base_run_without_report_cannot_be_compared(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    report, code = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path,
                              runner=FakeRunner(repo, now=[TEST_ID], base=None))
    assert (code, report["verdict"]) == (2, "incomplete") and "merge-base" in report["error"]


def test_an_unplaceable_red_entry_reruns_the_whole_selection_on_the_merge_base(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    runner = FakeRunner(repo, now=["no.such.module::test_y"], base=[])
    report, code = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert code == 1 and runner.calls[-1] == ("base", ["services/tests/test_mod.py"])


def test_empty_flags_fail_loud_instead_of_running_integration_tests(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    report, code = be.execute(args_for(repo, base, head, tmp_path, flags="  "), repo=repo.path,
                              runner=FakeRunner(repo, now=[], base=[]))
    assert (code, report["verdict"]) == (2, "error") and "BE_PYTEST_FLAGS" in report["error"]


def test_the_range_is_resolved_by_the_assurance_contract_and_fails_closed(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    for label, bad in (("no base", ""), ("not a sha", "main"), ("head of another tree", "f" * 40)):
        with_args = args_for(repo, bad, head, tmp_path)
        report, code = be.execute(with_args, repo=repo.path, runner=FakeRunner(repo, now=[], base=[]))
        assert (code, report["verdict"]) == (2, "error"), label
        assert report["error"]
    assert report["base_sha"] is None


def test_merged_result_pipelines_get_a_visible_note(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    report, _ = be.execute(args_for(repo, base, head, tmp_path, event_type="merged_result"), repo=repo.path,
                           runner=FakeRunner(repo, now=[], base=[], code=0))
    assert any("merged-results" in note for note in report["notes"]) and report["mr_event_type"] == "merged_result"


# ── the cap: a visible warning, never a cut (P2-1) ───────────────────────────────────────────────────

def over_cap_repo(tmp_path: Path) -> tuple[Repo, str, str]:
    extra = {f"services/tests/test_more_{i}.py": "# services.runtime.mod\ndef test_a():\n    pass\n" for i in range(3)}
    repo = Repo(tmp_path / "repo")
    repo.write("services/runtime/mod.py", "VALUE = 1\n")
    repo.write("services/tests/test_mod.py", source_of_test(1))
    for name, text in extra.items():
        repo.write(name, text)
    base = repo.commit("base")
    repo.write("services/runtime/mod.py", "VALUE = 2\n")
    repo.write("services/tests/test_mod.py", source_of_test(2))  # the one changed test file
    return repo, base, repo.commit("head")


def test_over_the_cap_every_related_file_still_runs_and_the_warning_is_visible(tmp_path: Path, capsys) -> None:
    repo, base, head = over_cap_repo(tmp_path)
    runner = FakeRunner(repo, now=[], base=[], code=0)
    report, code = be.execute(args_for(repo, base, head, tmp_path, cap=2), repo=repo.path, runner=runner)
    assert (code, report["verdict"], report["over_cap"]) == (0, "pass", True)
    assert len(report["selected"]) == report["related_total"] == 4
    assert runner.calls == [("mr", report["selected"])]  # all four, not only the changed test file
    assert "BE_MR_MAX_FILES=2" in report["warnings"][0] and "ALL" in report["warnings"][0]
    be.print_summary(report)
    assert "WARNING:" in capsys.readouterr().out  # in the job log, not only in the artifact


def test_an_mr_that_changes_no_test_file_is_not_green_with_zero_tests_over_the_cap(tmp_path: Path) -> None:
    repo, base, head = over_cap_repo(tmp_path)
    repo.git("checkout", "-q", base)
    repo.write("services/runtime/mod.py", "VALUE = 3\n")  # only a module: no changed test file at all
    head = repo.commit("module only")
    runner = FakeRunner(repo, now=[], base=[], code=0)
    report, code = be.execute(args_for(repo, base, head, tmp_path, cap=1), repo=repo.path, runner=runner)
    assert report["over_cap"] is True and len(report["selected"]) == 4 and runner.calls  # the old code ran 0 files here
    assert (code, report["verdict"]) == (0, "pass")


def test_at_or_under_the_cap_there_is_no_warning(tmp_path: Path) -> None:
    repo, base, head = over_cap_repo(tmp_path)
    runner = FakeRunner(repo, now=[], base=[], code=0)
    report, _ = be.execute(args_for(repo, base, head, tmp_path, cap=4), repo=repo.path, runner=runner)
    assert report["over_cap"] is False and len(report["selected"]) == 4 and report["warnings"] == []


def code_repo(tmp_path: Path, files: dict[str, str], head: dict[str, str | None]) -> tuple[Repo, str, str]:
    """base commit with `files`; head commit applies `head` (None = delete the file)."""
    repo = Repo(tmp_path / "repo")
    for name, text in files.items():
        repo.write(name, text)
    base = repo.commit("base")
    for name, text in head.items():
        if text is None:
            (repo.path / name).unlink()
        else:
            repo.write(name, text)
    return repo, base, repo.commit("head")


def run_fake(repo: Repo, base: str, head: str, tmp_path: Path) -> tuple[dict, int, FakeRunner]:
    runner = FakeRunner(repo, now=[], base=[], code=0)
    report, code = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    return report, code, runner


def test_a_service_module_with_no_test_to_run_is_its_own_red_verdict(tmp_path: Path) -> None:
    repo, base, head = code_repo(tmp_path, {"services/runtime/orphan.py": "X = 1\n"},
                                 {"services/runtime/orphan.py": "X = 2\n"})  # no test names it
    report, code, runner = run_fake(repo, base, head, tmp_path)
    assert (code, report["verdict"], runner.calls) == (2, "no_test_for_code", [])
    assert report["changed_code_paths"] == ["services/runtime/orphan.py"] and "nothing verifies" in report["error"]
    assert report["unmapped_code_paths"] == []


@pytest.mark.parametrize("path", ["scripts/tool.py", "scripts/ci/helper.py", "apps/cowork/x.py",
                                  "services/runtime/migrations/001.sql", "infra/db/seed.sql"])
def test_code_outside_what_related_tests_can_map_is_a_visible_note_not_red(tmp_path: Path, path: str) -> None:
    text = "SELECT 1;\n" if path.endswith(".sql") else "X = 1\n"
    repo, base, head = code_repo(tmp_path, {path: text}, {path: text + "-- changed\n" if path.endswith(".sql") else "X = 2\n"})
    report, code, runner = run_fake(repo, base, head, tmp_path)
    assert (code, report["verdict"], runner.calls) == (0, "no_related_tests", [])
    assert report["unmapped_code_paths"] == [path] and report["changed_code_paths"] == []
    assert any(path in note and "cannot be mapped" in note for note in report["notes"])


def test_the_scope_is_what_related_tests_maps(tmp_path: Path) -> None:
    # one source: every path be_tests_mr calls "mapped" is one related_tests can select a test for, and the reverse
    repo, base, head = code_repo(
        tmp_path,
        {"services/runtime/mod.py": "VALUE = 1\n", "services/tests/test_mod.py": source_of_test(1),
         "scripts/tool.py": "X = 1\n", "services/runtime/m.sql": "SELECT 1;\n"},
        {"services/runtime/mod.py": "VALUE = 2\n", "services/tests/test_mod.py": source_of_test(2),
         "scripts/tool.py": "X = 2\n", "services/runtime/m.sql": "SELECT 2;\n"})
    report, code, runner = run_fake(repo, base, head, tmp_path)
    assert report["selected"] == ["services/tests/test_mod.py"] and code == 0 and runner.calls  # tests run as before
    assert report["changed_code_paths"] == ["services/runtime/mod.py", "services/tests/test_mod.py"]
    assert report["unmapped_code_paths"] == ["scripts/tool.py", "services/runtime/m.sql"]
    checklib = be.load_checklib()
    for path in report["changed_code_paths"]:
        assert checklib.related_tests([path], str(repo.path), 10**6)[0], path


def test_a_deleted_module_and_its_deleted_test_are_not_red(tmp_path: Path) -> None:
    repo, base, head = code_repo(
        tmp_path, {"services/runtime/gone.py": "X = 1\n", "services/tests/test_gone.py": "# services.runtime.gone\n"},
        {"services/runtime/gone.py": None, "services/tests/test_gone.py": None})
    report, code, runner = run_fake(repo, base, head, tmp_path)
    assert (code, report["verdict"], runner.calls) == (0, "no_related_tests", [])
    assert sorted(report["unmapped_code_paths"]) == ["services/runtime/gone.py", "services/tests/test_gone.py"]


def test_unmapped_code_does_not_hide_a_mapped_one_without_a_test(tmp_path: Path) -> None:
    repo, base, head = code_repo(tmp_path, {"services/runtime/orphan.py": "X = 1\n", "scripts/tool.py": "X = 1\n"},
                                 {"services/runtime/orphan.py": "X = 2\n", "scripts/tool.py": "X = 2\n"})
    report, code, _ = run_fake(repo, base, head, tmp_path)
    assert (code, report["verdict"]) == (2, "no_test_for_code")
    assert report["changed_code_paths"] == ["services/runtime/orphan.py"] and report["unmapped_code_paths"] == ["scripts/tool.py"]


def test_the_note_is_in_the_job_log(tmp_path: Path, capsys) -> None:
    repo, base, head = code_repo(tmp_path, {"scripts/tool.py": "X = 1\n"}, {"scripts/tool.py": "X = 2\n"})
    report, _, _ = run_fake(repo, base, head, tmp_path)
    be.print_summary(report)
    assert "NOTE:" in capsys.readouterr().out


def test_a_docs_only_diff_passes_as_no_related_tests(tmp_path: Path) -> None:
    repo = Repo(tmp_path / "repo")
    repo.write("docs/a.md", "a\n")
    base = repo.commit("base")
    repo.write("docs/a.md", "b\n")
    head = repo.commit("head")
    runner = FakeRunner(repo, now=[], base=[], code=0)
    report, code = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert (code, report["verdict"], runner.calls) == (0, "no_related_tests", [])
    assert report["changed_code_paths"] == []


# ── only a run that ended normally is compared (P2-2) ────────────────────────────────────────────────

COLLECTION_ID = "::services.tests.test_mod"  # a collection failure: empty classname, dotted module as the name


def collection_junit(ids: list[str]) -> str:
    cases = "".join(f'<testcase classname="" name="{i.split("::", 1)[1]}"><error message="collection failure">x</error></testcase>'
                    for i in ids)
    return f'<testsuites><testsuite name="pytest" tests="{len(ids)}">{cases}</testsuite></testsuites>'


class ScriptedRunner:
    """Returns the scripted (exit code, junit text) for the MR tree, then for the merge-base tree."""

    def __init__(self, repo: Repo, mr: tuple[int, str | None], base: tuple[int, str | None] = (0, junit([]))) -> None:
        self.repo, self.script, self.calls = repo, {"mr": mr, "base": base}, []

    def __call__(self, flags, files, junit_path: Path, cwd: Path) -> int:
        side = "mr" if Path(cwd).resolve() == self.repo.path.resolve() else "base"
        self.calls.append(side)
        code, text = self.script[side]
        if text is not None:
            junit_path.write_text(text, encoding="utf-8")
        return code


@pytest.mark.parametrize("code", [3, 4, 5, -9, 139])
@pytest.mark.parametrize("with_red", [True, False])
def test_an_abnormal_pytest_exit_is_incomplete_even_with_a_report_full_of_old_red(tmp_path: Path, code: int, with_red: bool) -> None:
    repo, base, head = build(tmp_path)
    runner = ScriptedRunner(repo, mr=(code, junit([TEST_ID]) if with_red else junit([])), base=(1, junit([TEST_ID])))
    report, got = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert (got, report["verdict"]) == (2, "incomplete") and f"pytest exited {code}" in report["error"]
    assert runner.calls == ["mr"], "no merge-base comparison for a run that did not end normally"


def test_exit_1_without_a_failed_test_in_the_report_is_incomplete(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    report, got = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path,
                             runner=ScriptedRunner(repo, mr=(1, junit([]))))
    assert (got, report["verdict"]) == (2, "incomplete")


def test_exit_2_that_is_not_collection_errors_is_incomplete(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)  # exit 2 = interrupted session; its red entries are plain failures
    runner = ScriptedRunner(repo, mr=(2, junit([TEST_ID])), base=(1, junit([TEST_ID])))
    report, got = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert (got, report["verdict"]) == (2, "incomplete") and "interrupted" in report["error"]


def test_exit_2_from_a_new_collection_error_is_compared_and_blocks(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    runner = ScriptedRunner(repo, mr=(2, collection_junit([COLLECTION_ID])), base=(0, junit([])))
    report, got = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert (got, report["verdict"], report["red_new"]) == (1, "blocked", [COLLECTION_ID])
    assert runner.calls == ["mr", "base"]


def test_exit_2_from_a_collection_error_already_on_the_merge_base_is_not_green(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)  # the session aborted, so the other selected tests did not run
    runner = ScriptedRunner(repo, mr=(2, collection_junit([COLLECTION_ID])), base=(2, collection_junit([COLLECTION_ID])))
    report, got = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert (got, report["verdict"]) == (2, "incomplete") and report["red_on_merge_base"] == [COLLECTION_ID]
    assert "did not run" in report["error"]


@pytest.mark.parametrize("base_code", [3, 4, 5, -11])
def test_a_merge_base_run_that_did_not_end_normally_is_incomplete(tmp_path: Path, base_code: int) -> None:
    repo, base, head = build(tmp_path)
    runner = ScriptedRunner(repo, mr=(1, junit([TEST_ID])), base=(base_code, junit([TEST_ID])))
    report, got = be.execute(args_for(repo, base, head, tmp_path), repo=repo.path, runner=runner)
    assert (got, report["verdict"]) == (2, "incomplete") and "merge-base run cannot be compared" in report["error"]


KEYWORD_FLAGS = '-k "not integration" -q -n 2 --reruns 2'


class FakeCollector:
    """Stands for the `pytest --collect-only` run of a pytest exit 5."""

    def __init__(self, nodes: list[str] | None) -> None:
        self.nodes, self.calls = nodes, []

    def __call__(self, flags, files, cwd: Path):
        self.calls.append((list(flags), list(files)))
        return self.nodes


def exit_5(repo: Repo, base: str, head: str, tmp_path: Path, collector: FakeCollector, flags: str = KEYWORD_FLAGS):
    return be.execute(args_for(repo, base, head, tmp_path, flags=flags), repo=repo.path,
                      runner=ScriptedRunner(repo, mr=(5, junit([]))), collector=collector)


def test_exit_5_without_a_keyword_flag_is_incomplete_and_does_not_even_collect(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    collector = FakeCollector([TEST_ID])
    report, got = exit_5(repo, base, head, tmp_path, collector, flags="-q")
    assert (got, report["verdict"]) == (2, "incomplete") and "no -k" in report["error"] and collector.calls == []


def test_exit_5_when_collect_proves_every_selected_test_is_deselected_is_no_related_tests(tmp_path: Path, capsys) -> None:
    repo, base, head = build(tmp_path)
    collector = FakeCollector(["services/tests/test_mod.py::test_integration_a", "services/tests/test_mod.py::test_integration_b"])
    report, got = exit_5(repo, base, head, tmp_path, collector)
    assert (got, report["verdict"], report["pytest_exit"]) == (0, "no_related_tests", 5)
    assert collector.calls == [(["-n", "2", "--reruns", "2"], ["services/tests/test_mod.py"])]  # no -k, no -q: collect sets its own
    assert any("deselected by -k" in note and "2 test(s)" in note for note in report["notes"])
    be.print_summary(report)
    assert "NOTE:" in capsys.readouterr().out and report["red"] == [] and report["error"] is None


@pytest.mark.parametrize(("nodes", "why"), [([], "no test even without -k"), (None, "could not end normally")])
def test_exit_5_for_any_other_reason_stays_incomplete_and_red(tmp_path: Path, nodes, why: str) -> None:
    repo, base, head = build(tmp_path)
    report, got = exit_5(repo, base, head, tmp_path, FakeCollector(nodes))
    assert (got, report["verdict"]) == (2, "incomplete") and why.split()[-1] in report["error"]


@pytest.mark.parametrize(("flags", "expected"), [
    (["-k", "not integration", "-q", "-n", "2"], ["-n", "2"]),
    (["-q", "-knot integration", "-rfEs"], ["-rfEs"]),
    (["-k", "not integration", "-qq", "-v", "--quiet", "--timeout=5"], ["--timeout=5"]),
    (["-q", "-n", "2"], None),
    (["--keyword-like-flag", "-rfEs"], None),
])
def test_without_keyword_drops_only_the_keyword_and_the_verbosity(flags: list[str], expected) -> None:
    assert be.without_keyword(flags) == expected


def test_a_collection_error_entry_maps_to_its_test_file(tmp_path: Path) -> None:
    repo, _, _ = build(tmp_path)
    assert be.test_file_of(COLLECTION_ID, repo.path) == "services/tests/test_mod.py"
    assert be.test_file_of(TEST_ID.replace("::", "::", 1), repo.path) == "services/tests/test_mod.py"


# ── no secret variable reaches the pytest subprocess (P2-3) ──────────────────────────────────────────

LISTED = ["EKS_API_SERVER", "EKS_CA_B64", "EKS_DEPLOY_TOKEN", "PROD_EKS_API_SERVER", "PROD_EKS_CA_B64",
          "PROD_EKS_DEPLOY_TOKEN", "GITLAB_ISSUE_TOKEN", "PROD_CD_ENABLED", "KC_ADMIN_PASSWORD", "RUNTIME_SECRET",
          "RUNTIME_FPTSHOP_SECRET", "RUNTIME_LONGCHAU_SECRET", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
          "TAURI_SIGNING_PRIVATE_KEY", "APPLE_API_KEY", "POSTGRES_PASSWORD", "SOME_FUTURE_DEPLOY_TOKEN",
          "MY_CLIENT_SECRET", "CI_REGISTRY_PASSWORD"]
KEPT = ["CI_JOB_TOKEN", "PATH", "HOME", "AGENTOPS_TEST_PG_URL", "AGENTOS_DB_URL", "CI_PIPELINE_SOURCE",
        "BE_PYTEST_FLAGS", "AGENTOPS_VAULT_KEY"]


def test_scrubbed_env_drops_every_listed_secret_and_keeps_what_pytest_needs() -> None:
    environ = {name: "v" for name in LISTED + KEPT}
    result = be.scrubbed_env(environ)
    assert [n for n in LISTED if n in result] == []
    assert sorted(result) == sorted(KEPT)
    assert be.scrubbed_env({"eks_deploy_token": "v", "ci_job_token": "v"}) == {"ci_job_token": "v"}  # name match is case-blind


def test_every_credential_named_in_the_ci_files_is_scrubbed() -> None:
    sources = [CI_FILE, *sorted((ROOT / ".gitlab" / "ci").glob("*.yml")), *sorted(CI_DIR.glob("*.sh"))]
    named = set()
    for source in sources:
        named |= set(re.findall(r"\b[A-Z][A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|PASSWD|CA_B64|API_SERVER|PRIVATE_KEY|API_KEY)\b",
                                source.read_text(encoding="utf-8")))
    assert {"EKS_DEPLOY_TOKEN", "GITLAB_ISSUE_TOKEN", "PROD_EKS_DEPLOY_TOKEN", "EKS_API_SERVER"} <= named  # the scan sees them
    unscrubbed = sorted(n for n in named if not be.SECRET_ENV.matches(n) and n not in be.SECRET_ENV.keep)
    assert unscrubbed == [], f"credential-like CI variables that pytest would inherit: {unscrubbed}"


def test_the_real_pytest_subprocess_does_not_see_the_secrets(tmp_path: Path, monkeypatch) -> None:
    probe = tmp_path / "probe"
    probe.mkdir()
    (probe / "test_env.py").write_text(
        "import json, os\n\ndef test_dump():\n    open('seen.json', 'w').write(json.dumps(sorted(os.environ)))\n",
        encoding="utf-8")
    for name in ("EKS_DEPLOY_TOKEN", "GITLAB_ISSUE_TOKEN", "PROD_EKS_CA_B64", "KEEP_ME"):
        monkeypatch.setenv(name, "secret-value")
    monkeypatch.setenv("CI_JOB_TOKEN", "job")
    code = be.run_pytest(["-q"], ["test_env.py"], tmp_path / "j.xml", probe)
    seen = json.loads((probe / "seen.json").read_text(encoding="utf-8"))
    assert code == 0
    assert not {"EKS_DEPLOY_TOKEN", "GITLAB_ISSUE_TOKEN", "PROD_EKS_CA_B64"} & set(seen)
    assert {"KEEP_ME", "CI_JOB_TOKEN"} <= set(seen)


def test_the_merge_base_run_goes_through_the_same_scrubbed_runner(tmp_path: Path, monkeypatch) -> None:
    seen: list[dict] = []
    real = subprocess.run

    def spy(command, **kwargs):
        if "pytest" in command:  # not the git calls of the same module
            seen.append(kwargs.get("env"))
        return real(command, **kwargs)

    monkeypatch.setattr(be.subprocess, "run", spy)
    monkeypatch.setenv("EKS_DEPLOY_TOKEN", "secret-value")
    repo, base, head = build(tmp_path, base_value=1, base_expected=1, head_value=2)  # red on the MR, so both trees run
    code, artifact = run_main(repo, base, head, tmp_path)
    assert (code, artifact["verdict"]) == (1, "blocked") and len(seen) == 2  # MR tree + merge-base tree
    assert all(env is not None and "EKS_DEPLOY_TOKEN" not in env for env in seen)


# ── an MR with nothing committed, and an unexpected failure (P3-1, P3-2) ─────────────────────────────

def test_mr_base_equal_to_head_passes_as_no_changes_and_says_so(tmp_path: Path, capsys) -> None:
    repo, _, head = build(tmp_path)
    runner = FakeRunner(repo, now=[TEST_ID], base=[])
    report, code = be.execute(args_for(repo, head, head, tmp_path), repo=repo.path, runner=runner)
    assert (code, report["verdict"], runner.calls) == (0, "no_changes", [])
    assert report["base_sha"] == report["head_sha"] == head
    be.print_summary(report)
    assert "no change yet" in capsys.readouterr().out


def test_base_equal_to_head_is_only_no_changes_when_it_is_the_checked_out_head(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    report, code = be.execute(args_for(repo, base, base, tmp_path), repo=repo.path, runner=FakeRunner(repo, now=[], base=[]))
    assert (code, report["verdict"]) == (2, "error")  # base == head, but not the checked-out HEAD: the contract refuses


def test_base_equal_to_head_is_not_no_changes_outside_an_mr_pipeline(tmp_path: Path) -> None:
    repo, _, head = build(tmp_path)
    report, code = be.execute(args_for(repo, head, head, tmp_path, source="push"), repo=repo.path,
                              runner=FakeRunner(repo, now=[], base=[]))
    assert report["verdict"] != "no_changes" and code == 2


def test_an_unexpected_exception_still_writes_the_artifact_and_exits_red(tmp_path: Path, monkeypatch, capsys) -> None:
    repo, base, head = build(tmp_path)

    def boom(args, **kwargs):
        raise RuntimeError("disk exploded")

    monkeypatch.setattr(be, "execute", boom)
    out = tmp_path / "selection.json"
    code = be.main(["--pipeline-source", "merge_request_event", "--mr-base", base, "--head", head,
                    "--pytest-flags=-q", "--output", str(out), "--junit", str(tmp_path / "j.xml")])
    artifact = json.loads(out.read_text(encoding="utf-8"))
    assert code == 2 and artifact["verdict"] == "error" and "RuntimeError: disk exploded" in artifact["error"]
    assert "ERROR:" in capsys.readouterr().out


def test_an_interruption_writes_the_artifact_and_lets_the_exception_go_on(tmp_path: Path, monkeypatch) -> None:
    def interrupted(args, **kwargs):
        kwargs["report"]["notes"].append("partial")  # what was learned before the interruption stays in the artifact
        raise KeyboardInterrupt

    monkeypatch.setattr(be, "execute", interrupted)
    out = tmp_path / "selection.json"
    with pytest.raises(KeyboardInterrupt):
        be.main(["--pipeline-source", "merge_request_event", "--head", "a", "--pytest-flags=-q", "--output", str(out)])
    artifact = json.loads(out.read_text(encoding="utf-8"))
    assert artifact["verdict"] == "error" and "interrupted" in artifact["error"] and artifact["notes"] == ["partial"]


# ── the whole path with the real pytest ──────────────────────────────────────────────────────────────

def run_main(repo: Repo, base: str, head: str, tmp_path: Path, flags: str = "-q") -> tuple[int, dict]:
    argv = ["--pipeline-source", "merge_request_event", "--mr-base", base, "--head", head, f"--pytest-flags={flags}",
            "--output", str(tmp_path / "selection.json"), "--junit", str(tmp_path / "junit.xml")]
    cwd = os.getcwd()
    os.chdir(repo.path)  # the job runs from the repository root
    try:
        code = be.main(argv)
    finally:
        os.chdir(cwd)
    return code, json.loads((tmp_path / "selection.json").read_text(encoding="utf-8"))


def test_real_pytest_new_red_blocks(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path, base_value=1, base_expected=1, head_value=2)  # MR flips the value, test stays
    code, artifact = run_main(repo, base, head, tmp_path)
    assert (code, artifact["verdict"]) == (1, "blocked")
    assert artifact["red_new"] == [TEST_ID]


def test_real_pytest_red_before_the_mr_does_not_block(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path, base_value=1, base_expected=3, head_value=2)  # red on both trees
    code, artifact = run_main(repo, base, head, tmp_path)
    assert (code, artifact["verdict"]) == (0, "pass")
    assert artifact["red_on_merge_base"] == [TEST_ID] and artifact["red_new"] == []


def test_real_pytest_green_passes(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path, base_value=1, base_expected=1, head_value=2, head_expected=2)
    code, artifact = run_main(repo, base, head, tmp_path)
    assert (code, artifact["verdict"], artifact["pytest_exit"]) == (0, "pass", 0)


def test_real_pytest_a_new_collection_error_blocks_and_does_not_hide_the_other_tests(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path, base_value=1, base_expected=1, head_value=1, head_expected=1,
                             extra_head={"services/tests/test_broken.py": "import module_that_does_not_exist\n"})
    code, artifact = run_main(repo, base, head, tmp_path)
    assert (code, artifact["verdict"]) == (1, "blocked")
    assert artifact["red_new"] == ["::services.tests.test_broken"] and artifact["pytest_exit"] == 1  # exit 1: the run went on


INTEGRATION_ONLY = "def test_integration_a():\n    assert False\n\n\ndef test_integration_b():\n    pass\n"


def test_real_pytest_exit_5_from_a_file_with_only_integration_tests(tmp_path: Path) -> None:
    repo = Repo(tmp_path / "repo")
    repo.write("README.md", "a\n")
    base = repo.commit("base")
    repo.write("services/tests/test_only_integration.py", INTEGRATION_ONLY)
    head = repo.commit("head")
    code, artifact = run_main(repo, base, head, tmp_path, flags=KEYWORD_FLAGS.replace(" -n 2 --reruns 2", ""))
    assert (code, artifact["verdict"], artifact["pytest_exit"]) == (0, "no_related_tests", 5)
    assert artifact["red"] == [] and any("deselected by -k" in note for note in artifact["notes"])


def test_real_pytest_exit_5_from_a_file_with_no_test_at_all_is_incomplete(tmp_path: Path) -> None:
    repo = Repo(tmp_path / "repo")
    repo.write("README.md", "a\n")
    base = repo.commit("base")
    repo.write("services/tests/test_nothing.py", "HELPER = 1\n")
    head = repo.commit("head")
    code, artifact = run_main(repo, base, head, tmp_path, flags=KEYWORD_FLAGS.replace(" -n 2 --reruns 2", ""))
    assert (code, artifact["verdict"], artifact["pytest_exit"]) == (2, "incomplete", 5)
    assert "no test even without -k" in artifact["error"]


def test_real_pytest_a_unit_test_next_to_integration_ones_still_runs_and_blocks(tmp_path: Path) -> None:
    repo = Repo(tmp_path / "repo")
    repo.write("README.md", "a\n")
    base = repo.commit("base")
    repo.write("services/tests/test_mixed.py", INTEGRATION_ONLY + "\n\ndef test_unit():\n    assert False\n")
    head = repo.commit("head")
    code, artifact = run_main(repo, base, head, tmp_path, flags=KEYWORD_FLAGS.replace(" -n 2 --reruns 2", ""))
    assert (code, artifact["verdict"]) == (1, "blocked") and artifact["red_new"] == ["services.tests.test_mixed::test_unit"]


def test_main_writes_the_artifact_even_when_the_range_is_unusable(tmp_path: Path) -> None:
    repo, base, head = build(tmp_path)
    code, artifact = run_main(repo, "", head, tmp_path)
    assert code == 2 and artifact["verdict"] == "error" and artifact["error"]


def test_the_job_command_line_parses_with_the_real_flag_string(ci: dict) -> None:
    job = resolve(ci, "be-tests-mr")
    flags = job["variables"]["BE_PYTEST_FLAGS"]
    argv = ["--pipeline-source", "merge_request_event", "--head", "a", f"--pytest-flags={flags}"]
    assert shlex.split(be._parser().parse_args(argv).pytest_flags) == shlex.split(flags)
    with pytest.raises(SystemExit):  # the space form fails for a single flag like "-q": argparse reads it as an option
        be._parser().parse_args(["--pipeline-source", "merge_request_event", "--head", "a", "--pytest-flags", "-q"])


def test_the_max_files_flag_rejects_nonsense() -> None:
    for bad in ("0", "-3", "x", ""):
        with pytest.raises(SystemExit):
            be._parser().parse_args(["--pipeline-source", "merge_request_event", "--head", "a",
                                     "--pytest-flags=-q", "--max-files", bad])


# ── the wiring in .gitlab-ci.yml ─────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def ci() -> dict:
    return yaml.safe_load(CI_FILE.read_text(encoding="utf-8"))


def resolve(ci: dict, name: str) -> dict:
    job = ci[name]
    parents = job.get("extends") or []
    merged: dict = {}
    for parent in [parents] if isinstance(parents, str) else parents:
        resolved = resolve(ci, parent)
        merged.update({k: v for k, v in resolved.items() if k != "variables"})
        merged["variables"] = {**merged.get("variables", {}), **resolved.get("variables", {})}
    merged.update({k: v for k, v in job.items() if k != "variables"})
    merged["variables"] = {**merged.get("variables", {}), **job.get("variables", {})}
    return merged


def test_be_tests_mr_is_a_blocking_mr_only_job_on_postgres(ci: dict) -> None:
    job = resolve(ci, "be-tests-mr")
    mr_rule = {"if": '$CI_PIPELINE_SOURCE == "merge_request_event" && $CI_MERGE_REQUEST_TARGET_BRANCH_NAME == "ci"'}
    assert job["rules"] == [mr_rule], "only an MR into `ci` (B 2026-12-03); an MR into `main` has no be-tests-mr"
    assert mr_rule in ci["workflow"]["rules"], "the job rule and the workflow rule are one condition"
    assert job["allow_failure"] is False and job["stage"] == "test"
    assert "needs" not in job, "the base comes from assurance_git inside the job, not from assurance-bootstrap"
    assert job["variables"]["GIT_DEPTH"] == "0"
    assert job["variables"]["AGENTOPS_TEST_PG_URL"].startswith("postgresql://")  # from .pg-test
    assert job["services"], "Postgres service (.pg-test)"
    assert "--maxfail" not in " ".join(job["script"]), "every red test must be seen"
    script = " ".join(job["script"])
    assert "scripts/ci/be_tests_mr.py" in script
    # `=` form: a value that is one flag ("-q") is an option to argparse in the space form
    assert '--pytest-flags="$BE_PYTEST_FLAGS"' in script
    assert "be-tests-mr-selection.json" in job["artifacts"]["paths"] and job["artifacts"]["when"] == "always"


def test_pytest_flags_have_one_source_shared_by_be_tests_and_be_tests_mr(ci: dict) -> None:
    flags = ci[".be-pytest"]["variables"]["BE_PYTEST_FLAGS"]
    assert shlex.split(flags)[:2] == ["-k", "not integration"] and "--maxfail" not in flags
    assert "--only-rerun" in flags and "timed out" in shlex.split(flags)
    for name in ("be-tests", "be-tests-mr"):
        job = resolve(ci, name)
        assert job["variables"]["BE_PYTEST_FLAGS"] == flags
        assert job["before_script"] == ci[".be-pytest"]["before_script"] and job["cache"] == ci[".be-pytest"]["cache"]
    text = CI_FILE.read_text(encoding="utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert code.count("timeout_method=thread") == 1 and code.count("--only-rerun") == 2, "flags written twice"
    assert resolve(ci, "be-tests")["script"][-1] == 'pytest $(cat be-shard.txt) "$@" --maxfail=5'
    assert 'eval "set -- $BE_PYTEST_FLAGS"' in resolve(ci, "be-tests")["script"]


def test_be_tests_keeps_its_behaviour(ci: dict) -> None:
    job = resolve(ci, "be-tests")
    assert (job["parallel"], job["timeout"], job["allow_failure"]) == (6, "2h", True)
    assert job["rules"] == [{"if": '$RUN_CI == "true"'}]  # from .assurance-required: no MR rule
    assert job["variables"]["PIP_CACHE_DIR"] == "$CI_PROJECT_DIR/.cache/pip"


def test_the_eval_of_the_flags_gives_pytest_the_exact_arguments_of_before(ci: dict) -> None:
    flags = ci[".be-pytest"]["variables"]["BE_PYTEST_FLAGS"]
    shell = subprocess.run(["sh", "-c", f'BE_PYTEST_FLAGS={shlex.quote(flags)}; eval "set -- $BE_PYTEST_FLAGS"; '
                           'for a in "$@"; do printf "%s\\n" "$a"; done'], capture_output=True, text=True, check=True)
    before = ['-k', 'not integration', '-q', '-rfEs', '--timeout=600', '-o', 'timeout_method=thread', '-n', '2',
              '--reruns', '2', '--reruns-delay', '1', '--only-rerun', 'timed out', '--only-rerun', 'TimeoutError']
    assert shell.stdout.splitlines() == before  # the arguments of the `be-tests` line before #2671, minus --maxfail=5


def test_the_plugins_the_shared_flags_need_are_installed(ci: dict) -> None:
    spec = importlib.util.spec_from_file_location("plugins_check", CI_DIR / "tests" / "test_ci_pytest_job_plugins.py")
    plugins = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugins)
    for name in ("be-tests", "be-tests-mr"):
        job = resolve(ci, name)
        synthetic = {"before_script": job["before_script"],
                     "script": ["pytest " + job["variables"]["BE_PYTEST_FLAGS"]]}
        assert plugins.missing_plugins({"j": synthetic}, plugins._repo_addopts()) == {}, name
