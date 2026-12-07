"""#2462: shape of infra/jenkins/cowork-release-ci-windows.Jenkinsfile (spec cowork-app-builds R-6, T-5, §Design 7).

Read as text, like test_cowork_release_jenkinsfile.py (same helpers). Each test pins one rule:
* every stage runs on the one Mac agent (no Windows agent: cross-build);
* the token PIN credential exists ONLY in the build stage; the S3 + updater credentials ONLY in the publish stage;
* an unsigned build check (COWORK_WINDOWS_SIGN=0) is never published or rehearsed;
* the platform reaching cowork-publish.sh is `windows` everywhere; the macOS job file is not touched by this one;
* trigger globs: one list, written twice, kept equal.
"""

from __future__ import annotations

import sys
import re
from pathlib import Path

import pytest

# --import-mode=importlib (pyproject addopts) does not put this directory on sys.path; the shared
# harness lives in the sibling test module (same pattern as test_assurance_ci.py).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_cowork_release_jenkinsfile import _block_after, _stage, _strip_comments  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
JENKINSFILE = ROOT / "infra/jenkins/cowork-release-ci-windows.Jenkinsfile"
MACOS = "MacStudio-iOS-Agent"
PIN_CRED = "cowork-windows-token-pin-ci"
PUBLISH_CREDENTIALS = (
    "cowork-s3-release-nonprod",
    "cowork-updater-key-ci",
    "cowork-updater-key-password-ci",
)


@pytest.fixture(scope="module")
def raw() -> str:
    return JENKINSFILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def code(raw: str) -> str:
    return _strip_comments(raw)


@pytest.fixture(scope="module")
def stages(code: str) -> dict[str, str]:
    return {
        m.group(1): _block_after(code, m.end()) for m in re.finditer(r"stage\('([^']+)'\)", code)
    }


def test_whole_job_runs_on_the_one_mac_agent(code: str) -> None:
    assert f"def MACOS_AGENT = '{MACOS}'" in code and "agent { label MACOS_AGENT }" in code
    assert len(re.findall(r"\blabel\b", code)) == 1 and "agent none" not in code


def test_stage_names_and_order(stages: dict[str, str]) -> None:
    assert list(stages) == [
        "release",
        "1 · checks",
        "2 · version gate",
        "3 · build Windows",
        "4 · kiểm khô (dry-run)",
        "4 · ký updater + publish",
        "5 · smoke",
    ]


def test_job_options_and_defaults(code: str) -> None:
    assert "disableConcurrentBuilds()" in code and "daysToKeepStr: '30'" in code
    assert re.search(r"name: 'COWORK_RELEASE_DRY_RUN', defaultValue: '1'", code)
    assert re.search(r"name: 'COWORK_WINDOWS_SIGN', defaultValue: '1'", code)
    assert "choices: ['publish', 'rollback']" in code, (
        "no bridge: the windows feed has no old key to rotate from"
    )


def test_trigger_globs_are_one_list(raw: str, stages: dict[str, str]) -> None:
    header = re.search(r"COWORK_TRIGGER_PATHS: (.+)", raw).group(1).split()
    when = re.findall(r"changeset '([^']+)'", stages["release"])
    assert header == when and "infra/jenkins/cowork-release-ci-windows.Jenkinsfile" in when


def test_branch_guard_in_every_stage_that_builds_or_publishes(stages: dict[str, str]) -> None:
    for prefix in ("1 · checks", "3 · build", "4 · kiểm khô", "4 · ký updater"):
        assert "assertReleaseBranch()" in _stage(stages, prefix), prefix


def test_gate_and_smoke_bind_nothing_and_name_windows(stages: dict[str, str]) -> None:
    for prefix in ("2 · version gate", "5 · smoke", "4 · kiểm khô"):
        body = _stage(stages, prefix)
        assert (
            "withCredentials" not in body and "cowork-publish.sh" in body and " windows ci" in body
        )


def test_pin_only_in_the_build_stage(code: str, stages: dict[str, str]) -> None:
    assert code.count(f"credentialsId: '{PIN_CRED}'") == 1
    build = _stage(stages, "3 · build")
    assert f"string(credentialsId: '{PIN_CRED}', variable: 'COWORK_WINDOWS_TOKEN_PIN')" in build
    assert "bash scripts/ci/cowork-windows-build.sh'" in build and "--unsigned" in build
    assert "bash scripts/ci/cowork-windows-build.sh --cleanup" in build, "post { always } cleanup"
    for cred in PUBLISH_CREDENTIALS:
        assert cred not in build


def test_publish_credentials_only_in_the_publish_stage(code: str, stages: dict[str, str]) -> None:
    pub = _stage(stages, "4 · ký updater")
    for cred in PUBLISH_CREDENTIALS:
        assert cred in pub and code.count(cred) == 1, cred
    assert "cowork-publish.sh windows ci" in pub and "cowork-tools.sh" in pub
    assert pub.index("cowork-tools.sh") < pub.index("withCredentials"), (
        "tools checked before any secret exists"
    )
    assert "withVault" not in code and "set -x" not in code


def test_unsigned_is_never_published_or_rehearsed(stages: dict[str, str]) -> None:
    # RED if the COWORK_WINDOWS_SIGN condition is dropped from a `when`.
    for prefix in ("4 · kiểm khô", "4 · ký updater", "5 · smoke"):
        when = _block_after(_stage(stages, prefix), 0)
        assert "params.COWORK_WINDOWS_SIGN == '1'" in when, prefix


def test_archives_the_installer_and_its_manifest(stages: dict[str, str]) -> None:
    assert "out/*-x64-setup.exe, out/*-x64-setup.exe.manifest.json" in _stage(stages, "3 · build")


def test_the_macos_job_still_publishes_macos_only() -> None:
    mac = (ROOT / "infra/jenkins/cowork-release-ci.Jenkinsfile").read_text(encoding="utf-8")
    assert "windows" not in _strip_comments(mac).lower()
