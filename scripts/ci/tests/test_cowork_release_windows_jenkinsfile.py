"""#2462 T-9: shape of the Windows Jenkinsfiles Windows-cowork-release-{ci,prod} (spec cowork-app-builds R-6, §Design 7b).

Read as text, no Jenkins needed (same helpers as test_cowork_release_jenkinsfile.py). Each test pins one rule, for both
channels: the one Mac agent (cross-build, no Windows agent); the token PIN of the channel as the only secret, only in
the build stage, with cleanup; App Center only (no S3 feed, no updater key, no version gate); the channel's AppId fixed
and the Windows OsId as default; an unsigned build check never reaches App Center; the job-name guards that keep the
six release files apart (the Windows names end like the macOS ones).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_cowork_release_jenkinsfile import _block_after, _stage, _strip_comments  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
J = ROOT / "infra/jenkins"
WINDOWS_OS_ID = "3a0c6032-11d0-91ac-5649-a15ea6c61b05"
CHANNELS = {
    "ci": {"file": J / "cowork-release-ci-windows.Jenkinsfile", "job": "Windows-cowork-release-ci", "branch": "ci",
           "app_id": "3a2519c9-0ff2-5a27-3e5d-5dcce22dd304", "pin": "cowork-windows-token-pin-ci"},
    "prod": {"file": J / "cowork-release-prod-windows.Jenkinsfile", "job": "Windows-cowork-release-prod",
             "branch": "main", "app_id": "3a2519c8-1eee-63f2-8889-cfd0dbfcae89", "pin": "cowork-windows-token-pin-ci"},
}


@pytest.fixture(scope="module", params=list(CHANNELS))
def ch(request) -> dict:
    c = dict(CHANNELS[request.param], name=request.param)
    c["code"] = _strip_comments(c["file"].read_text(encoding="utf-8"))
    c["stages"] = {m.group(1): _block_after(c["code"], m.end())
                   for m in re.finditer(r"stage\('([^']+)'\)", c["code"])}
    return c


def test_stages_and_the_one_mac_agent(ch):
    code = ch["code"]
    assert list(ch["stages"]) == ["0 · source", "1 · checks", "2 · build Windows", "3 · App Center"]
    assert re.search(r"def\s+MACOS_AGENT\s*=\s*'MacStudio-iOS-Agent'", code)
    assert len(re.findall(r"\bagent\b", code)) == 1 and "agent none" not in code and "stash" not in code
    assert "disableConcurrentBuilds()" in code and "daysToKeepStr: '30'" in code


def test_the_channel_pin_is_the_only_secret_and_only_in_the_build_stage(ch):
    # Red if the PIN is bound outside the build stage, or another credential appears.
    code, build = ch["code"], _stage(ch["stages"], "2 · build Windows")
    assert re.search(r"def\s+PIN_CREDENTIAL_ID\s*=\s*'%s'" % ch["pin"], code)
    assert "cowork-windows-token-pin-prod" not in code, "one PIN, one credential for both jobs (B 2026-12-07)"
    assert code.count("withCredentials") == 1 and len(re.findall(r"credentialsId:\s*(?!\s|it\.)", code)) == 1
    assert "withCredentials([string(credentialsId: PIN_CREDENTIAL_ID, variable: 'COWORK_WINDOWS_TOKEN_PIN')])" in build
    assert f"sh 'bash scripts/ci/cowork-windows-build.sh --channel {ch['name']}'" in build
    assert f"sh 'bash scripts/ci/cowork-windows-build.sh --channel {ch['name']} --unsigned'" in build
    assert "sh 'bash scripts/ci/cowork-windows-build.sh --cleanup'" in _block_after(build, build.index("always"))
    assert "out/*-x64-setup.exe, out/*-x64-setup.exe.manifest.json" in build


def test_app_center_only_no_feed_no_updater_key(ch):
    for word in ("cowork-publish.sh", "s3-feed", "TAURI_SIGNING_PRIVATE_KEY", "cowork-updater-key", "cowork-s3-release",
                 "AWS_", "withVault", "COWORK_FIRST_RELEASE", "COWORK_RELEASE_MODE", "rollback", "set -x"):
        assert word not in ch["code"], word


def test_app_center_stage_uses_the_channel_app_and_skips_an_unsigned_build(ch):
    st = _stage(ch["stages"], "3 · App Center")
    assert "'COWORK_APPCENTER_ARTIFACT=windows'" in st
    assert f"'COWORK_APPCENTER_APP_ID={ch['app_id']}'" in st
    other = next(c["app_id"] for n, c in CHANNELS.items() if n != ch["name"])
    assert other not in ch["code"]
    # Red if the `when` is dropped: a COWORK_WINDOWS_SIGN=0 build check would be offered to App Center.
    assert "params.COWORK_WINDOWS_SIGN != '0'" in _block_after(st, st.index("when"))
    assert re.search(r"if \(params\.COWORK_RELEASE_DRY_RUN == '1'\)\s*\{\s*sh 'bash scripts/ci/cowork-appcenter.sh --plan'", st)
    assert "sh 'bash scripts/ci/cowork-appcenter.sh'" in st


def test_parameters_and_defaults(ch):
    code = ch["code"]
    assert not re.search(r"name:\s*'COWORK_APPCENTER_APP_ID'", code), "the AppId is fixed"
    for name, default in (("COWORK_RELEASE_BRANCH", ch["branch"]), ("COWORK_RELEASE_DRY_RUN", "1"),
                          ("COWORK_WINDOWS_SIGN", "1"), ("COWORK_APPCENTER_OS_ID", WINDOWS_OS_ID),
                          ("COWORK_APPCENTER_FORCE", "0"),
                          ("COWORK_APPCENTER_URL", "http://app-center-be.lc.frt.local")):
        assert re.search(r"name:\s*'%s',\s*defaultValue:\s*'%s'" % (name, re.escape(default)), code), name
    assert f"?: '{ch['branch']}'" in code
    assert f"COWORK_RELEASE_CHANNEL = '{ch['name']}'" in code
    assert "COWORK_WINDOWS_CERT_LABEL = 'te-" in code


def test_every_stage_after_source_checks_branch_and_job(ch):
    assert f"endsWith('{ch['job']}')" in ch["code"] and "release_job_mismatch" in ch["code"]
    for name in ("1 · checks", "2 · build Windows", "3 · App Center"):
        assert "assertReleaseBranch()" in ch["stages"][name], name


def _accepts(code: str, job_name: str) -> bool:
    """The job names a file's assertReleaseBranch lets through: `!(…).endsWith('X')` must hold, and any extra
    `if ((…).endsWith('Y'))` refusal must not."""
    must = re.findall(r"if \(!\(env\.JOB_NAME \?: ''\)\.endsWith\('([^']+)'\)\)", code)
    refuse = re.findall(r"if \(\(env\.JOB_NAME \?: ''\)\.endsWith\('([^']+)'\)\)", code)
    assert len(must) == 1, must
    return job_name.endswith(must[0]) and not any(job_name.endswith(r) for r in refuse)


def test_job_name_guards_keep_the_six_release_files_apart():
    # Red if a file runs under another file's job: e.g. the macOS ci file under AgentOS/Windows-cowork-release-ci
    # (both names end in cowork-release-ci) would ship a macOS build through the Windows job.
    files = {"MacOS-cowork-release-ci": J / "cowork-release-ci.Jenkinsfile",
             "MacOS-cowork-release-prod": J / "cowork-release-prod.Jenkinsfile",
             "cowork-release-ci-ios": J / "cowork-release-ci-ios.Jenkinsfile",
             "cowork-release-prod-ios": J / "cowork-release-prod-ios.Jenkinsfile",
             "Windows-cowork-release-ci": CHANNELS["ci"]["file"],
             "Windows-cowork-release-prod": CHANNELS["prod"]["file"]}
    codes = {job: _strip_comments(f.read_text(encoding="utf-8")) for job, f in files.items()}
    for job, code in codes.items():
        for other in files:
            assert _accepts(code, "AgentOS/" + other) == (other == job), (files[job].name, other)
