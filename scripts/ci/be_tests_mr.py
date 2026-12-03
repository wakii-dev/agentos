#!/usr/bin/env python3
"""be-tests-mr (#2671 R-3): run the backend tests related to a merge request's diff on Postgres.

A thin join of existing pieces, nothing new decided here:
  range + changed files  scripts/ci/assurance_git.py  (the ONE base source of assurance-bootstrap, fail-closed)
  test selection         scripts/dc/checklib.py::related_tests   (changed test files + tests naming a changed module)
  red tests              scripts/dc/checklib.py::pytest_red      (junit XML -> `classname::name`)

Only NEW red blocks (rules G4.3.7, ROOT "block only on certain evidence"): a selected test that is red on the
MR and NOT red on the merge-base tree. A test red on both is listed, never blocks. Nothing else is green by
accident: the WHOLE related set always runs (BE_MR_MAX_FILES only raises a visible warning); a changed .py file
that related_tests CAN map to a test (a test file, a module under services/) with no test to run is its own red
verdict, any other .py/.sql file is only a visible note (`unmapped_code_paths`); only pytest exit 0, or exit 1 with a
failed test in the report (exit 2 only for collection errors), is compared with the merge-base; exit 5 is
`no_related_tests` only when a collect run proves `-k` deselected every selected test, any other exit (3, 4, 5, crash,
timeout) is `incomplete`. pytest runs without the CI's secret variables (SECRET_ENV).

Exit: 0 pass (verdicts pass | no_changes | no_related_tests) · 1 blocked (a new red) · 2 cannot decide
(verdicts incomplete | no_test_for_code | error). The artifact (`--output`) is written on every path, even
on an unexpected exception (verdict error), and is the evidence.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Mapping, NamedTuple, Sequence

from assurance_git import GitContractError, changed_paths, repository_head, resolve_range
from assurance_manifest import AssuranceError

HERE = Path(__file__).resolve().parent
SCHEMA_VERSION = 1
DEFAULT_MAX_FILES = 150
CODE_SUFFIXES = (".py", ".sql")  # a changed file of these kinds is code the MR must show a test for
MERGED_RESULT_TYPES = frozenset({"merged_result", "merge_train"})
FULL_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
TAG = "[be-tests-mr]"


class SecretEnv(NamedTuple):
    """The ONE list of CI variables pytest must never see (MR code runs in this job: a test, a conftest or a
    sitecustomize could print or send them). Matched on the NAME, so a masked variable added later is covered."""

    names: frozenset[str]  # exactly these (every protected/masked variable the repo's CI files name)
    prefixes: tuple[str, ...]  # whole families: EKS deploy, prod CD, Keycloak provisioning, Tauri/Apple, AWS
    suffixes: re.Pattern[str]  # any other variable that is named like a credential
    keep: frozenset[str]  # named like a credential on purpose, kept (short-lived job token)

    def matches(self, name: str) -> bool:
        upper = name.upper()
        if upper in self.keep:
            return False
        return upper in self.names or upper.startswith(self.prefixes) or bool(self.suffixes.search(upper))


SECRET_ENV = SecretEnv(
    names=frozenset({
        "GITLAB_ISSUE_TOKEN", "RUNTIME_SECRET", "RUNTIME_FPTSHOP_SECRET", "RUNTIME_LONGCHAU_SECRET",
        "KC_ADMIN_PASSWORD", "COWORK_BUILD_KEYCHAIN_PASSWORD", "COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY",
        "COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY_PASSWORD", "POSTGRES_PASSWORD",
    }),
    prefixes=("EKS_", "PROD_", "KC_", "TAURI_SIGNING_", "APPLE_", "AWS_"),
    suffixes=re.compile(
        r"(?:^|_)(?:TOKEN|SECRET|PASSWORD|PASSWD|PRIVATE_KEY|API_KEY|ACCESS_KEY|ACCESS_KEY_ID|SECRET_ACCESS_KEY"
        r"|SESSION_TOKEN|CA_B64|API_SERVER|CREDENTIALS?)$"
    ),
    keep=frozenset({"CI_JOB_TOKEN"}),
)

# flags, files, junit path, cwd -> pytest exit code
PytestRunner = Callable[[Sequence[str], Sequence[str], Path, Path], int]
TreeExtractor = Callable[[Path, str, Path], None]
# flags (without -k), files, cwd -> node ids pytest collects, None when it could not collect
Collector = Callable[[Sequence[str], Sequence[str], Path], "list[str] | None"]


def load_checklib() -> Any:
    """checklib lives in scripts/dc (the dc kit's comparison library); load it by path, no sys.path change."""
    spec = importlib.util.spec_from_file_location("dc_checklib", HERE.parent / "dc" / "checklib.py")
    if spec is None or spec.loader is None:
        raise ImportError("scripts/dc/checklib.py cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def say(message: str) -> None:
    print(f"{TAG} {message}", flush=True)


def scrubbed_env(environ: Mapping[str, str]) -> dict[str, str]:
    """`environ` without the variables SECRET_ENV names (the environment of every pytest subprocess)."""
    return {name: value for name, value in environ.items() if not SECRET_ENV.matches(name)}


def select_tests(checklib: Any, paths: list[str], root: Path, cap: int) -> dict[str, Any]:
    """Every pytest file related to the diff. `cap` never cuts: over it, only a visible warning is raised."""
    files, _ = checklib.related_tests(paths, str(root), sys.maxsize)
    over = len(files) > cap
    warning = (
        f"{len(files)} related test files, more than BE_MR_MAX_FILES={cap}: ALL of them run (the cap is a "
        "warning, not a cut) and the job can approach its timeout; narrow the MR if it does"
    ) if over else ""
    code = [p for p in paths if p.endswith(CODE_SUFFIXES)]
    # ONE scope source: what related_tests itself maps to a test (a test file, or a non-test module under services/),
    # and that still exists (it never lists a deleted file). A .sql, scripts/**, deleted file: a note, never red.
    mapped = [p for p in code if (root / p).is_file() and (checklib._is_test(p) or checklib._module(p))]
    return {"files": files, "over_cap": over, "warning": warning, "code_paths": mapped,
            "unmapped_code_paths": sorted(set(code) - set(mapped))}


def run_pytest(flags: Sequence[str], files: Sequence[str], junit: Path, cwd: Path) -> int:
    """pytest in `cwd` (python -m: the tree's own `services` package wins over an editable install of another tree).
    --continue-on-collection-errors: a module that fails to import must not hide every other test (exit 1, not 2)."""
    junit = junit.resolve()  # cwd differs between the MR run and the merge-base run
    junit.unlink(missing_ok=True)  # no report must mean "pytest did not get to write one", never a stale one
    command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--continue-on-collection-errors",
               *flags, f"--junitxml={junit}", *files]
    return subprocess.run(command, cwd=cwd, env=scrubbed_env(os.environ), check=False).returncode


def without_keyword(flags: Sequence[str]) -> list[str] | None:
    """`flags` without `-k <expr>` and without verbosity (the collect run sets its own), None when there is no -k."""
    out, found, skip = [], False, False
    for flag in flags:
        if skip:
            skip = False
        elif flag == "-k":
            found, skip = True, True
        elif flag.startswith("-k") and not flag.startswith("--"):
            found = True
        elif not (re.fullmatch(r"-[qv]+", flag) or flag in ("--quiet", "--verbose")):
            out.append(flag)
    return out if found else None


def collect_nodes(flags: Sequence[str], files: Sequence[str], cwd: Path) -> list[str] | None:
    """Node ids pytest collects from `files` (--collect-only -q: one `file::test` line each), None unless it ended 0/5."""
    command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--collect-only", "-q", *flags, *files]
    done = subprocess.run(command, cwd=cwd, env=scrubbed_env(os.environ), capture_output=True, text=True, check=False)
    if done.returncode not in (0, 5):
        return None
    return sorted(line.strip() for line in done.stdout.splitlines() if "::" in line and not line.startswith(" "))


def extract_tree(repo: Path, commit: str, dest: Path) -> None:
    """`git archive <commit>` into `dest` (the merge-base tree: tests read docs/, infra/, ... too)."""
    process = subprocess.Popen(
        ["git", "-C", str(repo), "archive", "--format=tar", commit], stdout=subprocess.PIPE
    )
    assert process.stdout is not None
    with tarfile.open(fileobj=process.stdout, mode="r|") as archive:
        archive.extractall(dest, filter="data")
    if process.wait() != 0:
        raise OSError(f"git archive {commit} failed with exit {process.returncode}")


def red_tests(checklib: Any, junit: Path) -> list[str] | None:
    """`classname::name` of each red test, or None when pytest wrote no usable report."""
    if not junit.is_file():
        return None
    try:
        return list(checklib.pytest_red(str(junit)))
    except SystemExit:
        return None


def only_collection_errors(junit: Path) -> bool:
    """True when every red testcase of the report is a collection failure (the `error` pytest writes for an import)."""
    try:
        cases = list(ET.parse(junit).getroot().iter("testcase"))
    except (OSError, ET.ParseError):
        return False
    red = [c for c in cases if c.find("failure") is not None or c.find("error") is not None]

    def is_collection_error(case: ET.Element) -> bool:
        error = case.find("error")
        return case.find("failure") is None and error is not None and error.get("message") == "collection failure"

    return bool(red) and all(is_collection_error(c) for c in red)


PYTEST_EXIT_NAMES = {3: "internal error", 4: "usage error", 5: "no tests collected"}


def judge_run(checklib: Any, code: int, junit: Path) -> tuple[list[str] | None, str]:
    """(red tests, "") for a run that ended normally; (None, why) for any run that cannot be compared.
    Normal = exit 0, exit 1 with a failed test in the report, exit 2 only when every red is a collection error."""
    if code == 0:
        return [], ""
    if code not in (1, 2):
        name = PYTEST_EXIT_NAMES.get(code, "abnormal end")
        return None, f"pytest exited {code} ({name}), not a normal run with red tests"
    red = red_tests(checklib, junit)
    if not red:
        return None, f"pytest exited {code} without a failed test in its report: an error outside a test"
    if code == 2 and not only_collection_errors(junit):
        return None, "pytest exited 2 (interrupted) and the red entries are not only collection errors"
    return red, ""


def test_file_of(entry: str, root: Path) -> str | None:
    """The test file of a `classname::name` entry: the longest dotted prefix of the classname that is a file.
    A collection failure has an empty classname and the dotted module path as its name."""
    classname, _, name = entry.partition("::")
    parts = (classname or name).split(".")
    for end in range(len(parts), 0, -1):
        candidate = "/".join(parts[:end]) + ".py"
        if (root / candidate).is_file():
            return candidate
    return None


def red_on_merge_base(
    *,
    checklib: Any,
    repo: Path,
    base_sha: str,
    red_now: list[str],
    selected: list[str],
    flags: Sequence[str],
    runner: PytestRunner,
    extract: TreeExtractor,
) -> tuple[list[str] | None, str]:
    """(which of `red_now` are red on the merge-base tree, ""); (None, why) when that run cannot be compared."""
    mapped = {test_file_of(entry, repo) for entry in red_now}
    files = sorted(selected if None in mapped else mapped)  # an entry we cannot place: run the whole selection
    with tempfile.TemporaryDirectory(prefix="be-tests-mr-base-") as scratch:
        tree = Path(scratch) / "tree"
        tree.mkdir()
        extract(repo, base_sha, tree)
        present = [f for f in files if (tree / f).is_file()]  # a file new in the MR has no merge-base twin
        if not present:
            return [], ""
        junit = Path(scratch) / "base-junit.xml"
        code = runner(flags, present, junit, tree)
        red_base, why = judge_run(checklib, code, junit)
    if red_base is None:
        return None, f"the merge-base run cannot be compared: {why}"
    return sorted(set(red_now) & set(red_base)), ""


def new_report(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "verdict": "error",
        "pipeline_source": args.pipeline_source,
        "mr_event_type": args.mr_event_type or None,
        "max_files": args.max_files,
        "base_sha": None,
        "base_source": None,
        "head_sha": None,
        "changed_path_count": None,
        "changed_code_paths": [],
        "unmapped_code_paths": [],
        "related_total": None,
        "over_cap": None,
        "selected": [],
        "notes": [],
        "warnings": [],
        "pytest_exit": None,
        "red": [],
        "red_on_merge_base": [],
        "red_new": [],
        "error": None,
    }


def range_is_empty(repo: Path, args: argparse.Namespace) -> bool:
    """MR base == head (an MR with nothing committed yet). Only for full object IDs of the checked-out HEAD."""
    if args.pipeline_source != "merge_request_event":
        return False
    base, head = (args.mr_base or "").strip().lower(), (args.head or "").strip().lower()
    return bool(FULL_SHA.fullmatch(base)) and base == head and head == repository_head(repo).lower()


def execute(
    args: argparse.Namespace,
    *,
    repo: Path = Path("."),
    runner: PytestRunner = run_pytest,
    extract: TreeExtractor = extract_tree,
    collector: Collector = collect_nodes,
    report: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], int]:
    """Run the whole check; always return the artifact payload and the exit code (`report` is filled in place)."""
    report = new_report(args) if report is None else report
    notes: list[str] = report["notes"]
    flags = shlex.split(args.pytest_flags)
    try:
        if not flags:
            raise ValueError("BE_PYTEST_FLAGS is empty: running without its -k/timeouts would run integration tests")
        checklib = load_checklib()
        if range_is_empty(repo, args):
            report.update(verdict="no_changes", base_sha=args.head.lower(), head_sha=args.head.lower(),
                          base_source="CI_MERGE_REQUEST_DIFF_BASE_SHA", changed_path_count=0)
            notes.append("the merge request has no change yet (diff base == head): nothing to run")
            return report, 0
        resolved = resolve_range(
            repo,
            pipeline_source=args.pipeline_source,
            mr_base=args.mr_base,
            push_base=args.push_base,
            manual_base=args.manual_base,
            head=args.head,
            default_branch=args.default_branch,
        )
        report.update(base_sha=resolved["base_sha"], base_source=resolved["base_source"], head_sha=resolved["head_sha"])
        paths, _ = changed_paths(repo, resolved["base_sha"], resolved["head_sha"])
        selection = select_tests(checklib, paths, repo, args.max_files)
        report.update(
            changed_path_count=len(paths),
            changed_code_paths=selection["code_paths"],
            unmapped_code_paths=selection["unmapped_code_paths"],
            related_total=len(selection["files"]),
            over_cap=selection["over_cap"],
            selected=selection["files"],
        )
        if selection["warning"]:
            report["warnings"].append(selection["warning"])
        if selection["unmapped_code_paths"]:
            shown = ", ".join(selection["unmapped_code_paths"][:20])
            notes.append(
                f"{len(selection['unmapped_code_paths'])} changed .py/.sql file(s) cannot be mapped to a test by "
                f"related_tests (not a test or a module under services/, or deleted), so they are not required to "
                f"show a test: {shown}"
            )
        if args.mr_event_type in MERGED_RESULT_TYPES:
            notes.append(
                f"merged-results pipeline ({args.mr_event_type}): CI_MERGE_REQUEST_DIFF_BASE_SHA also holds other MRs' "
                "changes there (GitLab docs), so a red caused by another MR can look new"
            )
        return _verdict(report, args.junit, repo, checklib, flags, (runner, extract, collector))
    except (GitContractError, AssuranceError, OSError, ValueError, ImportError) as exc:
        report["error"] = str(exc)
        return report, 2


def _incomplete(report: dict[str, Any], why: str) -> tuple[dict[str, Any], int]:
    report.update(verdict="incomplete", error=why)
    return report, 2


def _verdict(
    report: dict[str, Any],
    junit: Path,
    repo: Path,
    checklib: Any,
    flags: Sequence[str],
    tools: tuple[PytestRunner, TreeExtractor, Collector],
) -> tuple[dict[str, Any], int]:
    runner, extract, collector = tools
    selected: list[str] = report["selected"]
    if not selected:
        if report["changed_code_paths"]:
            report["verdict"] = "no_test_for_code"
            report["error"] = (
                f"{len(report['changed_code_paths'])} changed Python file(s) that map to a test and no test file is "
                "related to the diff, so nothing verifies this MR: add or change a test that covers it"
            )
            return report, 2
        report["verdict"] = "no_related_tests"
        report["notes"].append("no changed file maps to a test and no test file is related to the diff: nothing to run")
        return report, 0
    say(f"pytest on {len(selected)} file(s) related to the diff (merge-base {report['base_sha'][:12]})")
    report["pytest_exit"] = code = runner(flags, selected, junit, repo)
    if code == 5:
        return _no_test_collected(report, flags, selected, repo, collector)
    red_now, why = judge_run(checklib, code, junit)
    if red_now is None:
        return _incomplete(report, why)
    if code == 0:
        report["verdict"] = "pass"
        return report, 0
    report["red"] = red_now
    on_base, why = red_on_merge_base(
        checklib=checklib,
        repo=repo,
        base_sha=report["base_sha"],
        red_now=red_now,
        selected=selected,
        flags=flags,
        runner=runner,
        extract=extract,
    )
    if on_base is None:
        return _incomplete(report, why)
    report["red_on_merge_base"] = on_base
    report["red_new"] = sorted(set(red_now) - set(on_base))
    if report["red_new"]:
        report["verdict"] = "blocked"
        return report, 1
    if code == 2:  # collection errors aborted the session: the other tests did not run, so it cannot be green
        return _incomplete(report, "pytest exited 2 (collection errors, all already red on the merge-base): "
                                   "the other selected tests did not run")
    report["verdict"] = "pass"
    return report, 0


def _no_test_collected(
    report: dict[str, Any], flags: Sequence[str], selected: list[str], repo: Path, collector: Collector
) -> tuple[dict[str, Any], int]:
    """pytest exit 5. Green only when pytest's own collection proves `-k` deselected every selected test (it collects
    some without -k); no -k, nothing collected even without it, or a failed collect run: incomplete (red)."""
    loose = without_keyword(flags)
    if loose is None:
        return _incomplete(report, "pytest exited 5 (no tests collected) and the flags carry no -k: not a deselection")
    nodes = collector(loose, selected, repo)
    if nodes is None:
        return _incomplete(report, "pytest exited 5 and the collect run without -k could not end normally")
    if not nodes:
        return _incomplete(report, "pytest exited 5 and the selected files hold no test even without -k")
    report["verdict"] = "no_related_tests"
    report["notes"].append(
        f"pytest collected no test: the {len(nodes)} test(s) of the {len(selected)} selected file(s) are all deselected "
        "by -k (e.g. integration tests, which run on EKS): nothing ran here"
    )
    return report, 0


def write_report(report: dict[str, Any], output: Path) -> None:
    output.write_text(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def print_summary(report: dict[str, Any]) -> None:
    for warning in report["warnings"]:
        say(f"WARNING: {warning}")
    for note in report["notes"]:
        say(f"NOTE: {note}")
    if report["error"]:
        say(f"ERROR: {report['error']}")
    for label, key in (
        ("red here and NOT on the merge-base (blocks)", "red_new"),
        ("red here and already red on the merge-base (does not block)", "red_on_merge_base"),
    ):
        if report[key]:
            say(f"{len(report[key])} test(s) {label}:")
            print("\n".join(f"    {entry}" for entry in report[key]), flush=True)
    say(f"verdict {report['verdict']} · {len(report['selected'])} file(s) selected · "
        f"{report['related_total']} related · cap {report['max_files']}")


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return number


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline-source", required=True)
    parser.add_argument("--mr-base")
    parser.add_argument("--push-base")
    parser.add_argument("--manual-base")
    parser.add_argument("--default-branch")
    parser.add_argument("--head", required=True)
    parser.add_argument("--mr-event-type", default="")
    parser.add_argument("--pytest-flags", required=True, help="the shared BE_PYTEST_FLAGS string (shell quoting)")
    parser.add_argument("--max-files", type=_positive, default=DEFAULT_MAX_FILES)
    parser.add_argument("--output", type=Path, default=Path("be-tests-mr-selection.json"))
    parser.add_argument("--junit", type=Path, default=Path("be-tests-mr-junit.xml"))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    report, code, decided = new_report(args), 2, False
    try:
        _, code = execute(args, report=report)
        decided = True
    except Exception as exc:  # noqa: BLE001 - whatever it is, the artifact must say it and the job must be red
        report.update(verdict="error", error=f"unexpected {type(exc).__name__}: {exc}")
        decided = True
    finally:
        if not decided:  # killed / interrupted before any verdict: the exception goes on, the artifact still exists
            report.update(verdict="error", error="be_tests_mr.py was interrupted before it reached a verdict")
        write_report(report, args.output)
    print_summary(report)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
