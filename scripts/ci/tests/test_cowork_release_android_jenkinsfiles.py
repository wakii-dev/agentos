"""#2748: shape of the Android Jenkinsfiles cowork-release-{ci,prod}-android (spec cowork-release-pipeline R-21).

Read as text, no Jenkins needed (same helpers as test_cowork_release_jenkinsfile.py). Each test pins one rule, for both
channels: the Android agent; the keystore and its password as the only secrets, only in the build stage, with
cleanup; App Center only (no S3 feed, no updater key); the channel's AppId fixed and the Android OsId as default;
the expected certificate fixed; dry-run by default; the job-name guards that keep all six release files apart.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_cowork_release_jenkinsfile import _block_after, _stage, _strip_comments  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
J = ROOT / "infra/jenkins"
ANDROID_OS_ID = "3a0c36d0-9413-c9a4-1937-7d3ae77cf7c6"
CERT = "9a30d83556c28ddbaccc45020b5b054348f9701f0b7f2407fd9ee695068c41c9"
CHANNELS = {
    "ci": {"file": J / "cowork-release-ci-android.Jenkinsfile", "job": "cowork-release-ci-android", "branch": "ci",
           "app_id": "3a2519c9-0ff2-5a27-3e5d-5dcce22dd304"},
    "prod": {"file": J / "cowork-release-prod-android.Jenkinsfile", "job": "cowork-release-prod-android",
             "branch": "main", "app_id": "3a2519c8-1eee-63f2-8889-cfd0dbfcae89"},
}
BUILD = "2 · build Android"


@pytest.fixture(scope="module", params=list(CHANNELS))
def ch(request) -> dict:
    c = dict(CHANNELS[request.param], name=request.param)
    c["code"] = _strip_comments(c["file"].read_text(encoding="utf-8"))
    c["stages"] = {m.group(1): _block_after(c["code"], m.end())
                   for m in re.finditer(r"stage\('([^']+)'\)", c["code"])}
    return c


def test_stages_and_the_one_android_agent(ch):
    code = ch["code"]
    assert list(ch["stages"]) == ["0 · source", "1 · checks", BUILD, "3 · App Center"]
    assert re.search(r"def\s+ANDROID_AGENT\s*=\s*'MacStudio-Android-Agent'", code)
    assert re.search(r"pipeline\s*\{\s*agent\s*\{\s*label\s+ANDROID_AGENT\s*\}", code)
    assert len(re.findall(r"\bagent\b", code)) == 1 and "stash" not in code
    assert "MacStudio-iOS-Agent" not in code
    assert "disableConcurrentBuilds()" in code and "daysToKeepStr: '30'" in code


def test_keystore_and_password_are_the_only_secrets_and_only_in_the_build_stage(ch):
    # Red if a signing secret is bound anywhere but around cowork-android-build.sh.
    code, build = ch["code"], _stage(ch["stages"], BUILD)
    assert re.search(r"def\s+KEYSTORE_CREDENTIAL_ID\s*=\s*'cowork-android-keystore'", code)
    assert re.search(r"def\s+KEYSTORE_PASSWORD_CREDENTIAL_ID\s*=\s*'cowork-android-keystore-password'", code)
    # (the checkout reuses the SCM remotes' own credential, `credentialsId: it.credentialsId`: not a job secret)
    assert code.count("withCredentials") == 1 and len(re.findall(r"credentialsId:\s*(?!\s|it\.)", code)) == 2
    assert re.search(r"withCredentials\(\[file\(credentialsId: KEYSTORE_CREDENTIAL_ID, variable: 'COWORK_ANDROID_KEYSTORE'\),"
                     r"\s*string\(credentialsId: KEYSTORE_PASSWORD_CREDENTIAL_ID, "
                     r"variable: 'COWORK_ANDROID_KEYSTORE_PASSWORD'\)\]\)", build)
    for name, body in ch["stages"].items():
        if name != BUILD:
            assert "withCredentials" not in body and "KEYSTORE" not in body, name
    assert f"sh 'bash scripts/ci/cowork-android-build.sh --channel {ch['name']}'" in build
    assert "sh 'bash scripts/ci/cowork-android-build.sh --cleanup'" in _block_after(build, build.index("always"))
    # The build knows whether this run is a dry run (an unset certificate is allowed only then).
    assert 'withEnv(["COWORK_RELEASE_DRY_RUN=${params.COWORK_RELEASE_DRY_RUN}"])' in build


def test_expected_certificate_is_fixed_and_public(ch):
    assert f"COWORK_ANDROID_CERT_SHA256 = '{CERT}'" in ch["code"]
    assert not re.search(r"name:\s*'COWORK_ANDROID_CERT_SHA256'", ch["code"]), "fixed in the file, not a parameter"


def test_app_center_only_no_feed_no_updater_key_no_ios_signing(ch):
    for word in ("cowork-publish.sh", "s3-feed", "TAURI_SIGNING_PRIVATE_KEY", "cowork-updater-key", "cowork-s3-release",
                 "AWS_", "withVault", "cowork-macos-build.sh", "cowork-ios-build.sh", "MATCH_PASSWORD",
                 "cowork-build-keychain", "set -x"):
        assert word not in ch["code"], word


def test_app_center_stage_uses_the_channel_app(ch):
    st = _stage(ch["stages"], "3 · App Center")
    assert "'COWORK_APPCENTER_ARTIFACT=android'" in st
    assert f"'COWORK_APPCENTER_APP_ID={ch['app_id']}'" in st
    other = next(c["app_id"] for n, c in CHANNELS.items() if n != ch["name"])
    assert other not in ch["code"]
    assert re.search(r"if \(params\.COWORK_RELEASE_DRY_RUN == '1'\)\s*\{\s*sh 'bash scripts/ci/cowork-appcenter.sh --plan'", st)
    assert "sh 'bash scripts/ci/cowork-appcenter.sh'" in st


def test_parameters_and_defaults(ch):
    code = ch["code"]
    assert not re.search(r"name:\s*'COWORK_APPCENTER_APP_ID'", code), "the AppId is fixed (R-21a)"
    ios = _strip_comments((J / "cowork-release-ci-ios.Jenkinsfile").read_text())
    url = re.search(r"name:\s*'COWORK_APPCENTER_URL',\s*defaultValue:\s*'([^']+)'", ios).group(1)
    for name, default in (("COWORK_RELEASE_BRANCH", ch["branch"]), ("COWORK_RELEASE_DRY_RUN", "1"),
                          ("COWORK_APPCENTER_OS_ID", ANDROID_OS_ID), ("COWORK_APPCENTER_FORCE", "1"),
                          ("COWORK_APPCENTER_URL", url)):
        assert re.search(r"name:\s*'%s',\s*defaultValue:\s*'%s'" % (name, re.escape(default)), code), name
    assert f"?: '{ch['branch']}'" in code
    assert f"COWORK_RELEASE_CHANNEL = '{ch['name']}'" in code


def test_every_stage_after_source_checks_branch_and_job(ch):
    assert f"endsWith('{ch['job']}')" in ch["code"] and "release_job_mismatch" in ch["code"]
    for name in ("1 · checks", BUILD, "3 · App Center"):
        assert "assertReleaseBranch()" in ch["stages"][name], name


def test_job_name_guards_keep_the_six_release_files_apart():
    # Each file accepts only job names ending in its own suffix: a job pointed at another file stops, every pair.
    files = {"cowork-release-ci": J / "cowork-release-ci.Jenkinsfile",
             "cowork-release-prod": J / "cowork-release-prod.Jenkinsfile",
             "cowork-release-ci-ios": J / "cowork-release-ci-ios.Jenkinsfile",
             "cowork-release-prod-ios": J / "cowork-release-prod-ios.Jenkinsfile",
             "cowork-release-ci-android": CHANNELS["ci"]["file"],
             "cowork-release-prod-android": CHANNELS["prod"]["file"]}
    suffix = {job: re.search(r"endsWith\('([^']+)'\)", _strip_comments(f.read_text())).group(1)
              for job, f in files.items()}
    for job in files:
        assert ("x-" + job).endswith(suffix[job]), job
        for other in files:
            if other != job:
                assert not ("x-" + other).endswith(suffix[job]), (job, other)
