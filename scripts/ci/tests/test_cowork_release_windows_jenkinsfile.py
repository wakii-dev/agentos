"""#2462 T-9: shape of the Windows Jenkinsfiles Windows-cowork-release-{ci,prod} (spec cowork-app-builds R-6, §Design 7b).

Read as text, no Jenkins needed (same helpers as test_cowork_release_jenkinsfile.py). Each test pins one rule, for both
channels: the one Mac agent (cross-build, no Windows agent); the token PIN bound only in the build stage, with
cleanup; the channel's AppId fixed and the Windows OsId as default; an unsigned build check never reaches App Center
or the feed; the job-name guards that keep the six release files apart (the Windows names end like the macOS ones).
The ci job also has the macOS ci job's optional `s3-feed` target (B 2026-12-07: the installed app checks that feed);
prod is App Center only.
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
           "app_id": "3a2519c9-0ff2-5a27-3e5d-5dcce22dd304", "pin": "cowork-windows-token-pin-ci",
           "build": "3 · build Windows", "appcenter": "4 · App Center",
           "stage_names": ["0 · source", "1 · checks", "2 · version gate", "3 · build Windows", "4 · App Center",
                           "4 · kiểm khô (dry-run)", "4 · ký updater + publish", "5 · smoke"]},
    "prod": {"file": J / "cowork-release-prod-windows.Jenkinsfile", "job": "Windows-cowork-release-prod",
             "branch": "main", "app_id": "3a2519c8-1eee-63f2-8889-cfd0dbfcae89", "pin": "cowork-windows-token-pin-prod",
             "build": "2 · build Windows", "appcenter": "3 · App Center",
             "stage_names": ["0 · source", "1 · checks", "2 · build Windows", "3 · App Center"]},
}
FEED_CREDENTIALS = ("cowork-s3-release-nonprod", "cowork-updater-key-ci", "cowork-updater-key-password-ci")


@pytest.fixture(scope="module", params=list(CHANNELS))
def ch(request) -> dict:
    c = dict(CHANNELS[request.param], name=request.param)
    c["code"] = _strip_comments(c["file"].read_text(encoding="utf-8"))
    c["stages"] = {m.group(1): _block_after(c["code"], m.end())
                   for m in re.finditer(r"stage\('([^']+)'\)", c["code"])}
    return c


def test_stages_and_the_one_mac_agent(ch):
    code = ch["code"]
    assert list(ch["stages"]) == ch["stage_names"]
    assert re.search(r"def\s+MACOS_AGENT\s*=\s*'MacStudio-iOS-Agent'", code)
    assert len(re.findall(r"\bagent\b", code)) == 1 and "agent none" not in code and "stash" not in code
    assert "disableConcurrentBuilds()" in code and "daysToKeepStr: '30'" in code


def test_the_token_pin_is_bound_only_in_the_build_stage(ch):
    # Red if the PIN is bound outside the build stage.
    code, build = ch["code"], _stage(ch["stages"], ch["build"])
    assert re.search(r"def\s+PIN_CREDENTIAL_ID\s*=\s*'%s'" % ch["pin"], code)
    other = "prod" if ch["name"] == "ci" else "ci"
    assert f"cowork-windows-token-pin-{other}" not in code, "one credential per channel (B 2026-12-08)"
    assert code.count("PIN_CREDENTIAL_ID") == 2, "declared once, bound once"
    assert "withCredentials([string(credentialsId: PIN_CREDENTIAL_ID, variable: 'COWORK_WINDOWS_TOKEN_PIN')])" in build
    assert f"sh 'bash scripts/ci/cowork-windows-build.sh --channel {ch['name']}'" in build
    assert f"sh 'bash scripts/ci/cowork-windows-build.sh --channel {ch['name']} --unsigned'" in build
    assert "sh 'bash scripts/ci/cowork-windows-build.sh --cleanup'" in _block_after(build, build.index("always"))
    assert "out/*-x64-setup.exe, out/*-x64-setup.exe.manifest.json" in build
    for cred in FEED_CREDENTIALS:
        assert cred not in build, cred


def test_prod_is_app_center_only():
    code = _strip_comments(CHANNELS["prod"]["file"].read_text(encoding="utf-8"))
    assert code.count("withCredentials") == 1 and len(re.findall(r"credentialsId:\s*(?!\s|it\.)", code)) == 1
    for word in ("cowork-publish.sh", "s3-feed", "TAURI_SIGNING_PRIVATE_KEY", "cowork-updater-key", "cowork-s3-release",
                 "AWS_", "withVault", "COWORK_FIRST_RELEASE", "COWORK_RELEASE_MODE", "rollback", "set -x"):
        assert word not in code, word


def test_ci_feed_target_like_the_macos_ci_job(ch):
    # B 2026-12-07: the ci job also publishes the updater feed the installed app checks, like the macOS ci job.
    if ch["name"] != "ci":
        pytest.skip("prod is App Center only")
    code, st = ch["code"], ch["stages"]
    assert "choice(name: 'COWORK_RELEASE_TARGET', choices: ['appcenter', 's3-feed']" in code, "appcenter is the default"
    assert "choices: ['publish', 'rollback']" in code, "no bridge: the windows feed has no old key"
    # Each feed stage runs only for s3-feed; the App Center stage only for appcenter (red if a `when` loses it).
    for name in ("2 · version gate", "4 · kiểm khô (dry-run)", "4 · ký updater + publish", "5 · smoke"):
        when = _block_after(st[name], st[name].index("when"))
        assert "params.COWORK_RELEASE_TARGET == 's3-feed'" in when, name
    assert "params.COWORK_RELEASE_TARGET == 'appcenter'" in _block_after(st["4 · App Center"], 0)
    # An unsigned build check reaches neither App Center nor the feed.
    for name in ("4 · App Center", "4 · kiểm khô (dry-run)", "4 · ký updater + publish", "5 · smoke"):
        assert "params.COWORK_WINDOWS_SIGN != '0'" in _block_after(st[name], st[name].index("when")), name
    # The feed credentials exist only in the publish stage, after the tools check; gate/dry-run/smoke bind nothing.
    pub = st["4 · ký updater + publish"]
    for cred in FEED_CREDENTIALS:
        assert cred in pub and code.count(cred) == 1, cred
    assert pub.index("cowork-tools.sh") < pub.index("withCredentials")
    assert code.count("withCredentials") == 2
    for name in ("2 · version gate", "4 · kiểm khô (dry-run)", "5 · smoke"):
        assert "withCredentials" not in st[name] and "cowork-publish.sh" in st[name] and " windows ci" in st[name], name
    assert "cowork-publish.sh windows ci" in pub and "set -x" not in code and "withVault" not in code
    assert "appcenter_mode_unsupported" in code, "rollback exists only for the feed"


def test_app_center_stage_uses_the_channel_app_and_skips_an_unsigned_build(ch):
    st = _stage(ch["stages"], ch["appcenter"])
    assert "'COWORK_APPCENTER_ARTIFACT=windows'" in st
    assert f"'COWORK_APPCENTER_APP_ID={ch['app_id']}'" in st
    other = next(c["app_id"] for n, c in CHANNELS.items() if n != ch["name"])
    assert other not in ch["code"]
    # Red if the `when` is dropped: a COWORK_WINDOWS_SIGN=0 build check would be offered to App Center.
    assert "params.COWORK_WINDOWS_SIGN != '0'" in _block_after(st, st.index("when"))
    assert re.search(r"if \(params\.COWORK_RELEASE_DRY_RUN == '1'\)\s*\{\s*sh 'bash scripts/ci/cowork-appcenter.sh --plan'", st)
    assert "sh 'bash scripts/ci/cowork-appcenter.sh'" in st
    # The App Center gets the signed setup.exe itself (#2748): red if the stage archives a zip again.
    assert "archiveArtifacts artifacts: 'out/appcenter-evidence.json, out/*-x64-setup.exe'" in st
    assert "setup.zip" not in ch["code"]


def test_parameters_and_defaults(ch):
    code = ch["code"]
    assert not re.search(r"name:\s*'COWORK_APPCENTER_APP_ID'", code), "the AppId is fixed"
    for name, default in (("COWORK_RELEASE_BRANCH", ch["branch"]), ("COWORK_RELEASE_DRY_RUN", "1"),
                          ("COWORK_WINDOWS_SIGN", "1"), ("COWORK_APPCENTER_OS_ID", WINDOWS_OS_ID),
                          ("COWORK_APPCENTER_FORCE", "1"),
                          ("COWORK_APPCENTER_URL", "http://app-center-be.lc.frt.local")):
        assert re.search(r"name:\s*'%s',\s*defaultValue:\s*'%s'" % (name, re.escape(default)), code), name
    assert f"?: '{ch['branch']}'" in code
    assert f"COWORK_RELEASE_CHANNEL = '{ch['name']}'" in code
    assert "COWORK_WINDOWS_CERT_LABEL = 'te-" in code


def test_every_stage_after_source_checks_branch_and_job(ch):
    assert f"endsWith('{ch['job']}')" in ch["code"] and "release_job_mismatch" in ch["code"]
    for name in ch["stage_names"][1:]:
        if name != "5 · smoke":  # smoke reads the public feed only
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
