"""#1613: every .gitlab-ci.yml job that runs pytest installs the plugins its options need.

pyproject's `addopts` carries plugin flags (`-n auto --dist loadgroup` → pytest-xdist). A job
that runs a bare `pytest …` from the repo root inherits them; if it does not install the plugin,
pytest dies at argument parsing ("unrecognized arguments: -n --dist") before collecting a test.
`assurance-selftest` did exactly that. Jobs that want single-process pass `-o addopts=''`.

Only an explicit `pip install <dist>` counts as installed: the `pip install -e . … ||
pip install -r services/requirements.txt … || true` fallback in many jobs is masked by
`|| true`, so it is no evidence that a plugin is present.

An option that is neither core pytest nor mapped to its plugin below FAILS this test, so a new
plugin flag in addopts or in a job forces the mapping (and thus the install check) to be updated.
"""
from __future__ import annotations

import re
import shlex
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
CI_FILE = ROOT / ".gitlab-ci.yml"
PYPROJECT = ROOT / "pyproject.toml"

# Plugin-owned options → the distribution that registers them.
PLUGIN_OPTIONS = {
    "-n": "pytest-xdist",
    "--numprocesses": "pytest-xdist",
    "--dist": "pytest-xdist",
    "--reruns": "pytest-rerunfailures",
    "--reruns-delay": "pytest-rerunfailures",
    "--only-rerun": "pytest-rerunfailures",
    "--timeout": "pytest-timeout",
    "--asyncio-mode": "pytest-asyncio",
}
# Core pytest options used in this repo (no plugin needed).
CORE_OPTIONS = {
    "--import-mode", "-m", "-k", "-q", "-v", "-x", "-s", "-r", "-ra", "-rfEs", "-p", "-o",
    "--override-ini", "--tb", "--maxfail", "--strict-markers", "--durations", "--co",
    "--collect-only",
}
# Options (core or plugin) that consume the following token as their value.
TAKES_VALUE = {
    "-m", "-k", "-p", "-o", "--override-ini", "--tb", "--maxfail", "--durations", "--import-mode",
    "-n", "--numprocesses", "--dist", "--reruns", "--reruns-delay", "--only-rerun", "--timeout",
    "--asyncio-mode",
}
_SHELL_SEPARATORS = {"&&", "||", ";", "|"}


def _norm(dist: str) -> str:
    return re.sub(r"[-_.]+", "-", dist).lower()


def _parse_options(args: list[str]) -> tuple[set[str], str | None]:
    """Return (plugin dists the options need, addopts override value or None)."""
    needs: set[str] = set()
    override: str | None = None
    i = 0
    while i < len(args):
        tok = args[i]
        if not tok.startswith("-") or tok == "-":
            i += 1
            continue
        name, has_eq, inline = tok.partition("=")
        if name.startswith("-o") and name not in ("-o",):  # -oaddopts=…
            name, inline, has_eq = "-o", tok[2:], "="
        value = inline if has_eq else (args[i + 1] if name in TAKES_VALUE and i + 1 < len(args)
                                       else None)
        if name in PLUGIN_OPTIONS:
            needs.add(PLUGIN_OPTIONS[name])
        elif name not in CORE_OPTIONS:
            raise AssertionError(
                f"pytest option {tok!r} is not classified: add it to CORE_OPTIONS or map it to "
                "its plugin in PLUGIN_OPTIONS (test_ci_pytest_job_plugins.py)"
            )
        if name in ("-o", "--override-ini") and value and value.startswith("addopts="):
            override = value[len("addopts="):]
        i += 1 if has_eq or name not in TAKES_VALUE else 2
    return needs, override


def addopts_plugins(addopts: str) -> set[str]:
    needs, _ = _parse_options(shlex.split(addopts))
    return needs


def _resolve(jobs: dict, name: str) -> dict:
    job = jobs[name]
    parents = job.get("extends") or []
    merged: dict = {}
    for parent in [parents] if isinstance(parents, str) else parents:
        merged.update(_resolve(jobs, parent))
    merged.update(job)
    return merged


def _lines(value) -> list[str]:
    if value is None:
        return []
    return [value] if isinstance(value, str) else [str(v) for v in value]


def _pytest_invocations(line: str) -> list[list[str]]:
    lex = shlex.shlex(line, posix=True, punctuation_chars=";&|")
    lex.whitespace_split = True
    lex.commenters = "#"
    tokens = list(lex)
    out: list[list[str]] = []
    for i, tok in enumerate(tokens):
        at_cmd = i == 0 or tokens[i - 1] in _SHELL_SEPARATORS
        is_mod = tok == "-m" and i >= 1 and tokens[i - 1].startswith("python")
        if (tok == "pytest" and at_cmd) or (is_mod and tokens[i + 1:i + 2] == ["pytest"]):
            start = i + (2 if is_mod else 1)
            end = next((j for j in range(start, len(tokens)) if tokens[j] in _SHELL_SEPARATORS),
                       len(tokens))
            out.append(tokens[start:end])
    return out


def _installed(lines: list[str]) -> set[str]:
    dists: set[str] = set()
    for line in lines:
        tokens = shlex.split(line, comments=True)
        for i in range(len(tokens) - 1):
            if tokens[i].endswith("pip") and tokens[i + 1] == "install":
                for tok in tokens[i + 2:]:
                    if tok in _SHELL_SEPARATORS or tok.startswith(("2>", ">")):
                        break
                    if tok.startswith("-"):
                        continue  # -r/-e/--no-cache-dir: not an explicit dist
                    m = re.match(r"[A-Za-z0-9_.\-]+", tok)
                    if m and m.group(0) != ".":
                        dists.add(_norm(m.group(0)))
    return dists


def missing_plugins(ci: dict, addopts: str) -> dict[str, set[str]]:
    """job name → plugin dists its pytest commands need but its pip installs do not name."""
    jobs = {k: v for k, v in ci.items() if isinstance(v, dict)}
    report: dict[str, set[str]] = {}
    for name in jobs:
        if name.startswith("."):
            continue
        job = _resolve(jobs, name)
        lines = _lines(job.get("before_script")) + _lines(job.get("script"))
        env_addopts = str((job.get("variables") or {}).get("PYTEST_ADDOPTS", ""))
        needs: set[str] = set()
        for line in lines:
            for args in _pytest_invocations(line):
                cmd_needs, override = _parse_options(args)
                effective = addopts if override is None else override
                needs |= cmd_needs | addopts_plugins(effective) | addopts_plugins(env_addopts)
        missing = {d for d in needs if _norm(d) not in _installed(lines)}
        if missing:
            report[name] = missing
    return report


def _repo_addopts() -> str:
    with PYPROJECT.open("rb") as fh:
        return tomllib.load(fh)["tool"]["pytest"]["ini_options"]["addopts"]


def test_every_ci_pytest_job_installs_the_plugins_its_options_need() -> None:
    ci = yaml.safe_load(CI_FILE.read_text(encoding="utf-8"))
    assert missing_plugins(ci, _repo_addopts()) == {}


def test_repo_addopts_needs_xdist() -> None:
    # Guards the premise of this file: if addopts drops xdist, re-check the jobs anyway.
    assert addopts_plugins(_repo_addopts()) == {"pytest-xdist"}


_ADDOPTS = "--import-mode=importlib -m 'not real' -n auto --dist loadgroup"


@pytest.mark.parametrize(
    ("job", "expected"),
    [
        ({"script": ["pytest -q scripts/ci/tests"]}, {"pytest-xdist"}),
        ({"before_script": ["pip install pytest pytest-xdist"],
          "script": ["pytest -q scripts/ci/tests"]}, set()),
        ({"script": ["pytest -p no:cacheprovider -o addopts='' tests -q"]}, set()),
        ({"script": ["pytest -o addopts='' tests --reruns 2"]}, {"pytest-rerunfailures"}),
        # requirements fallback masked by `|| true` is not evidence
        ({"before_script": ["pip install -e . || pip install -r services/requirements.txt || true"],
          "script": ["cd x && python -m pytest tests  # comment"]}, {"pytest-xdist"}),
        ({"script": ["python scripts/chaos/weekly-runner.py"]}, set()),
    ],
)
def test_checker_flags_jobs_missing_their_plugins(job: dict, expected: set[str]) -> None:
    report = missing_plugins({"j": job}, _ADDOPTS)
    assert report.get("j", set()) == expected


def test_checker_resolves_extends_before_script() -> None:
    ci = {
        ".base": {"before_script": ["pip install pytest pytest-xdist"]},
        "j": {"extends": [".base"], "script": ["pytest tests"]},
    }
    assert missing_plugins(ci, _ADDOPTS) == {}


def test_unclassified_option_fails_loud() -> None:
    with pytest.raises(AssertionError, match="not classified"):
        missing_plugins({"j": {"script": ["pytest --cov=services tests"]}}, _ADDOPTS)
