"""#2710: shape of the iOS Jenkinsfiles cowork-release-{ci,prod}-ios (spec cowork-release-pipeline R-19, R-20).

Read as text, no Jenkins needed (same helpers as test_cowork_release_jenkinsfile.py). Each test pins one rule, for both
channels: the one Mac agent; the match password as the only secret, only in the build stage, with cleanup; App Center
only (no S3 feed, no updater key); the channel's AppId fixed and the iOS OsId as default; dry-run by default; the
job-name guards that keep the four release files apart.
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
IOS_OS_ID = "3a0c36d0-c221-de12-22eb-f72fd2a35742"
CHANNELS = {
    "ci": {"file": J / "cowork-release-ci-ios.Jenkinsfile", "job": "cowork-release-ci-ios", "branch": "ci",
           "app_id": "3a2519c9-0ff2-5a27-3e5d-5dcce22dd304"},
    "prod": {"file": J / "cowork-release-prod-ios.Jenkinsfile", "job": "cowork-release-prod-ios", "branch": "main",
             "app_id": "3a2519c8-1eee-63f2-8889-cfd0dbfcae89"},
}
OLD_SIGNING = ("cowork-ios-dist-p12", "cowork-ios-profile-", "IOS_DIST_P12", "IOS_PROFILE_PATH")


@pytest.fixture(scope="module", params=list(CHANNELS))
def ch(request) -> dict:
    c = dict(CHANNELS[request.param], name=request.param)
    c["code"] = _strip_comments(c["file"].read_text(encoding="utf-8"))
    c["stages"] = {m.group(1): _block_after(c["code"], m.end())
                   for m in re.finditer(r"stage\('([^']+)'\)", c["code"])}
    return c


def test_stages_and_the_one_agent(ch):
    code = ch["code"]
    assert list(ch["stages"]) == ["0 · source", "1 · checks", "2 · build iOS", "3 · App Center"]
    assert re.search(r"def\s+MACOS_AGENT\s*=\s*'MacStudio-iOS-Agent'", code)
    assert len(re.findall(r"\bagent\b", code)) == 1 and "stash" not in code
    assert "disableConcurrentBuilds()" in code and "daysToKeepStr: '30'" in code


def test_match_and_keychain_passwords_are_the_only_secrets_and_only_in_the_build_stage(ch):
    # Red if a signing secret is bound anywhere but around cowork-ios-build.sh, or the old p12/profile path returns.
    code, build = ch["code"], _stage(ch["stages"], "2 · build iOS")
    assert re.search(r"def\s+MATCH_CREDENTIAL_ID\s*=\s*'cowork-ios-match-password'", code)
    # (the checkout reuses the SCM remotes' own credential, `credentialsId: it.credentialsId`: not a job secret)
    assert re.search(r"def\s+KEYCHAIN_CREDENTIAL_ID\s*=\s*'cowork-build-keychain'", code)
    assert code.count("withCredentials") == 1 and len(re.findall(r"credentialsId:\s*(?!\s|it\.)", code)) == 2
    # #2745: the build keychain password, bound in the same block, around the build script only.
    assert re.search(r"withCredentials\(\[string\(credentialsId: MATCH_CREDENTIAL_ID, variable: 'MATCH_PASSWORD'\),"
                     r"\s*string\(credentialsId: KEYCHAIN_CREDENTIAL_ID, variable: 'COWORK_BUILD_KEYCHAIN_PASSWORD'\)\]\)",
                     build)
    assert f"sh 'bash scripts/ci/cowork-ios-build.sh --channel {ch['name']}'" in build
    assert "sh 'bash scripts/ci/cowork-ios-build.sh --cleanup'" in _block_after(build, build.index("always"))
    for word in OLD_SIGNING:
        assert word not in code, word


def test_app_center_only_no_feed_no_updater_key(ch):
    for word in ("cowork-publish.sh", "s3-feed", "TAURI_SIGNING_PRIVATE_KEY", "cowork-updater-key", "cowork-s3-release",
                 "AWS_", "withVault", "cowork-macos-build.sh", "set -x"):
        assert word not in ch["code"], word


def test_app_center_stage_uses_the_channel_app(ch):
    st = _stage(ch["stages"], "3 · App Center")
    assert "'COWORK_APPCENTER_ARTIFACT=ios'" in st
    assert f"'COWORK_APPCENTER_APP_ID={ch['app_id']}'" in st
    other = next(c["app_id"] for n, c in CHANNELS.items() if n != ch["name"])
    assert other not in ch["code"]
    assert re.search(r"if \(params\.COWORK_RELEASE_DRY_RUN == '1'\)\s*\{\s*sh 'bash scripts/ci/cowork-appcenter.sh --plan'", st)
    assert "sh 'bash scripts/ci/cowork-appcenter.sh'" in st


def test_parameters_and_defaults(ch):
    code = ch["code"]
    assert not re.search(r"name:\s*'COWORK_APPCENTER_APP_ID'", code), "the AppId is fixed (R-16b, R-20a)"
    for name, default in (("COWORK_RELEASE_BRANCH", ch["branch"]), ("COWORK_RELEASE_DRY_RUN", "1"),
                          ("COWORK_APPCENTER_OS_ID", IOS_OS_ID), ("COWORK_APPCENTER_FORCE", "0"),
                          ("COWORK_APPCENTER_URL", "http://uat-app-center-be.lc.frt.local")):
        assert re.search(r"name:\s*'%s',\s*defaultValue:\s*'%s'" % (name, re.escape(default)), code), name
    assert f"?: '{ch['branch']}'" in code
    assert f"COWORK_RELEASE_CHANNEL = '{ch['name']}'" in code


def test_every_stage_after_source_checks_branch_and_job(ch):
    assert f"endsWith('{ch['job']}')" in ch["code"] and "release_job_mismatch" in ch["code"]
    for name in ("1 · checks", "2 · build iOS", "3 · App Center"):
        assert "assertReleaseBranch()" in ch["stages"][name], name


def test_job_name_guards_keep_the_four_release_files_apart():
    # Each file accepts only job names ending in its own suffix: a job pointed at another file stops, every pair.
    files = {"cowork-release-ci": J / "cowork-release-ci.Jenkinsfile",
             "cowork-release-prod": J / "cowork-release-prod.Jenkinsfile",
             "cowork-release-ci-ios": CHANNELS["ci"]["file"], "cowork-release-prod-ios": CHANNELS["prod"]["file"]}
    suffix = {job: re.search(r"endsWith\('([^']+)'\)", _strip_comments(f.read_text())).group(1)
              for job, f in files.items()}
    for job in files:
        assert ("x-" + job).endswith(suffix[job]), job
        for other in files:
            if other != job:
                assert not ("x-" + other).endswith(suffix[job]), (job, other)
