"""#2471: a CI job that installs services/requirements.txt uses the pip cache and the CPU torch wheel.

requirements.txt pins `torch`. Installed from PyPI that is the CUDA build plus the nvidia-* wheels
(over 2.5 GB); no CI test uses a GPU. On pipeline 67547 that download took 11-19 minutes in each of
six jobs whose tests run in under 30 seconds, and one job ran close to the 60-minute job limit.

Every job (or hidden template) whose before_script/script installs requirements.txt must therefore:
  * install torch from the CPU index BEFORE that line, at the version requirements.txt pins
    (a different version would make pip fetch the CUDA build again);
  * never pass --no-cache-dir on a pip line;
  * carry PIP_CACHE_DIR and the same `cache:` as `.pip-cache` (one warm cache shared by all).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
CI_FILE = ROOT / ".gitlab-ci.yml"
REQUIREMENTS = ROOT / "services" / "requirements.txt"
CPU_INDEX = "https://download.pytorch.org/whl/cpu"
NON_JOB_KEYS = {"workflow", "stages", "include", "variables", "default"}


def _lines(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    out: list[str] = []
    for item in value:  # type: ignore[union-attr]
        out.extend(_lines(item))
    return out


def _resolve(ci: dict, name: str) -> dict:
    """`extends` as GitLab merges it: hashes merge key by key, anything else is replaced."""
    job = ci[name]
    parents = job.get("extends", [])
    merged: dict = {}
    for parent in [parents] if isinstance(parents, str) else parents:
        for key, value in _resolve(ci, parent).items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = value
    for key, value in job.items():
        if key == "extends":
            continue
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


def _torch_pin() -> str:
    match = re.search(r"^torch==(\S+)", REQUIREMENTS.read_text(encoding="utf-8"), re.MULTILINE)
    assert match, "services/requirements.txt no longer pins torch: update this guard"
    return match.group(1)


def problems(ci: dict, torch_pin: str) -> dict[str, list[str]]:
    """Job name -> what is wrong with its pip install steps. Empty dict = clean."""
    found: dict[str, list[str]] = {}
    shared_cache = ci.get(".pip-cache", {}).get("cache")
    for name, body in ci.items():
        if name in NON_JOB_KEYS or not isinstance(body, dict):
            continue
        job = _resolve(ci, name)
        steps = _lines(job.get("before_script")) + _lines(job.get("script"))
        pip_steps = [(i, s) for i, s in enumerate(steps) if re.search(r"\bpip3? install\b", s)]
        wrong: list[str] = []
        wrong += [f"--no-cache-dir on a pip line: {s}" for _, s in pip_steps
                  if "--no-cache-dir" in s and "requirements.txt" in " ".join(steps)]
        req = [i for i, s in pip_steps if "services/requirements.txt" in s]
        if req:
            cpu = [i for i, s in pip_steps
                   if CPU_INDEX in s and re.search(rf"\btorch=={re.escape(torch_pin)}(\s|$)", s)]
            if not cpu or min(cpu) > min(req):
                wrong.append(f"no `pip install --index-url {CPU_INDEX} torch=={torch_pin}` "
                             "before the requirements.txt install")
            if job.get("variables", {}).get("PIP_CACHE_DIR") != "$CI_PROJECT_DIR/.cache/pip":
                wrong.append("PIP_CACHE_DIR is not $CI_PROJECT_DIR/.cache/pip (extend .pip-cache)")
            if shared_cache is None or job.get("cache") != shared_cache:
                wrong.append("`cache:` differs from .pip-cache (extend .pip-cache)")
        if wrong:
            found[name] = wrong
    return found


@pytest.fixture(scope="module")
def ci() -> dict:
    return yaml.safe_load(CI_FILE.read_text(encoding="utf-8"))


def test_every_job_that_installs_requirements_uses_cache_and_cpu_torch(ci: dict) -> None:
    assert problems(ci, _torch_pin()) == {}


def test_the_guard_sees_the_jobs_it_is_about(ci: dict) -> None:
    """Not vacuous: the jobs measured on pipeline 67547 are among those the guard inspects."""
    installing = {name for name, body in ci.items()
                  if name not in NON_JOB_KEYS and isinstance(body, dict)
                  and any("services/requirements.txt" in s
                          for s in _lines(_resolve(ci, name).get("before_script")))}
    assert {"phase4-postgres-contract", "fresh-db-migrate-pg", "temporal-cancel-e2e", "runtime-proof",
            "conformance-gate", "security-test", "be-tests", "be-tests-mr"} <= installing


def test_be_pytest_and_pip_cache_share_one_cache_key(ci: dict) -> None:
    assert ci[".be-pytest"]["cache"] == ci[".pip-cache"]["cache"]
    assert ci[".be-pytest"]["variables"]["PIP_CACHE_DIR"] == ci[".pip-cache"]["variables"]["PIP_CACHE_DIR"]


BASE = {".pip-cache": {"variables": {"PIP_CACHE_DIR": "$CI_PROJECT_DIR/.cache/pip"},
                       "cache": {"key": "k", "paths": [".cache/pip"]}}}
GOOD = ["pip install pytest",
        f"pip install --index-url {CPU_INDEX} torch==9.9.9",
        "pip install -e . 2>/dev/null || pip install -r services/requirements.txt 2>/dev/null || true"]


@pytest.mark.parametrize(("job", "expected"), [
    ({"extends": ".pip-cache", "before_script": GOOD}, 0),
    ({"extends": ".pip-cache", "before_script": [GOOD[0], GOOD[2]]}, 1),               # CUDA torch
    ({"extends": ".pip-cache", "before_script": [GOOD[0], GOOD[2], GOOD[1]]}, 1),      # CPU wheel too late
    ({"extends": ".pip-cache",
      "before_script": [GOOD[0], GOOD[1].replace("9.9.9", "1.0.0"), GOOD[2]]}, 1),     # other version
    ({"before_script": GOOD}, 2),                                                      # no cache
    ({"extends": ".pip-cache",
      "before_script": [GOOD[0].replace("install", "install --no-cache-dir"), GOOD[1], GOOD[2]]}, 1),
    ({"before_script": ["pip install --no-cache-dir ruff"]}, 0),                       # not a requirements job
])
def test_the_checker_itself(job: dict, expected: int) -> None:
    found = problems({**BASE, "j": job}, "9.9.9")
    assert len(found.get("j", [])) == expected, found
