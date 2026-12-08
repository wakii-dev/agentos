"""#1960 R-16: the production job (spec cowork-release-pipeline, §Design 21, T-12/T-13).

Text checks on infra/jenkins/cowork-release-prod.Jenkinsfile and the channel files, plus the
`--channel` flag of cowork-macos-build.sh run against the stubs of test_cowork_publish.py.
"""
# ruff: noqa: F811 — the imported `env` pytest fixture is named again by each test that uses it
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_cowork_publish import Env, env, mac, out  # noqa: E402, F401

ROOT = Path(__file__).resolve().parents[3]
CHANNELS = ROOT / "apps/cowork/release-channels"
PROD_APP_ID = "3a2519c8-1eee-63f2-8889-cfd0dbfcae89"
CI_APP_ID = "3a2519c9-0ff2-5a27-3e5d-5dcce22dd304"


def _code(name: str) -> str:
    text = (ROOT / "infra/jenkins" / name).read_text()
    return "\n".join(ln for ln in text.split("\n") if not ln.lstrip().startswith("//"))


@pytest.fixture(scope="module")
def code() -> str:
    return _code("cowork-release-prod.Jenkinsfile")


def test_prod_channel_has_real_hosts_and_its_own_key() -> None:
    prod = json.loads((CHANNELS / "prod.json").read_text())
    ci = json.loads((CHANNELS / "ci.json").read_text())
    assert prod["core_base_url"] == "https://oshin.frt.vn/api"
    assert prod["oidc_issuer"] == "https://keycloak.frt.vn/realms/ain-prod"
    assert prod["updater_endpoint"].startswith("https://oshin.frt.vn/cowork/updates/")
    assert prod["updater_pubkey"] and "updater_pending" not in prod
    assert prod["updater_pubkey"] != ci["updater_pubkey"]
    assert "<" not in json.dumps(prod)


def test_channel_and_app_id_are_fixed_not_parameters(code: str) -> None:
    assert "cowork-macos-build.sh --channel prod --unnotarized" in code
    assert "--channel ci" not in code
    assert f"'COWORK_APPCENTER_APP_ID={PROD_APP_ID}'" in code
    assert CI_APP_ID not in code
    assert not re.search(r"name:\s*'COWORK_APPCENTER_APP_ID'", code)
    assert "COWORK_RELEASE_CHANNEL" not in code


def test_defaults(code: str) -> None:
    assert re.search(r"choices:\s*\['s3-feed',\s*'appcenter'\]", code)
    for name, default in (("COWORK_RELEASE_DRY_RUN", "1"), ("COWORK_APPCENTER_FORCE", "1"),
                          ("COWORK_APPCENTER_URL", "http://app-center-be.lc.frt.local"), ("COWORK_APPLE_NOTARIZE", "0"), ("COWORK_FIRST_RELEASE", "0")):
        assert re.search(r"name:\s*'%s',\s*defaultValue:\s*'%s'" % (name, default), code), name


def _stages(code: str) -> dict[str, str]:
    marks = list(re.finditer(r"stage\('([^']+)'\)", code))
    return {m.group(1): code[m.start():(marks[i + 1].start() if i + 1 < len(marks) else len(code))]
            for i, m in enumerate(marks)}


def test_only_an_explicit_zero_publishes(code: str) -> None:
    assert re.search(r"if \(params\.COWORK_RELEASE_DRY_RUN == '0'\) \{\s*"
                     r"sh 'bash scripts/ci/cowork-appcenter\.sh'\s*\} else \{\s*"
                     r"sh 'bash scripts/ci/cowork-appcenter\.sh --plan'", code)
    stages = _stages(code)
    for name in ("4 · ký updater + publish", "5 · smoke"):
        assert "params.COWORK_RELEASE_DRY_RUN == '0'" in stages[name] and "DRY_RUN != '0'" not in stages[name]
    assert "params.COWORK_RELEASE_DRY_RUN != '0'" in stages["4 · kiểm khô (dry-run)"]


def test_prod_secrets_are_bound_only_in_the_publish_stage(code: str) -> None:
    stages = _stages(code)
    assert list(stages) == ["0 · source", "1 · checks", "2 · version gate", "3 · build macOS", "4 · App Center",
                            "4 · kiểm khô (dry-run)", "4 · ký updater + publish", "5 · smoke"]
    publish = stages["4 · ký updater + publish"]
    ids = ("cowork-s3-release-prod", "cowork-updater-key-prod", "cowork-updater-key-password-prod")
    for cred in ids:
        assert publish.count(f"'{cred}'") == 1 and code.count(f"'{cred}'") == 1
    assert set(re.findall(r"credentialsId:\s*'([^']+)'", code)) == {
        "cowork-build-keychain", "cowork-apple-notary-api", *ids}
    for name, body in stages.items():
        if name != "4 · ký updater + publish":
            assert "TAURI_SIGNING_PRIVATE_KEY" not in body and "AWS_SECRET" not in body, name
    assert "cowork-publish.sh --cleanup" in publish
    assert publish.index("feed_s3_unset") < publish.index("withCredentials(")


def test_ci_job_never_names_a_prod_credential() -> None:
    ci = _code("cowork-release-ci.Jenkinsfile")
    assert not re.search(r"cowork-[a-z0-9-]+-prod\b", ci) and "macos prod" not in ci


def test_every_publish_call_is_for_the_prod_channel(code: str) -> None:
    calls = re.findall(r"cowork-publish\.sh ([^\n\"']*)", code)
    assert calls and all(c.strip() == "--cleanup" or c.strip().endswith("macos prod") for c in calls), calls
    assert "--bridge" not in code and "'bridge'" not in code


def test_no_trigger_branch_guard_on_stages_that_ship(code: str) -> None:
    for word in ("triggers", "set -x"):
        assert word not in code
    stages = _stages(code)
    for name in ("1 · checks", "3 · build macOS", "4 · App Center", "4 · kiểm khô (dry-run)", "4 · ký updater + publish"):
        assert "assertReleaseBranch()" in stages[name], name
    assert "agent { label MACOS_AGENT }" in code and "disableConcurrentBuilds()" in code
    assert "cowork-macos-build.sh --cleanup" in code


@pytest.mark.parametrize("channel, branch", [("ci", "ci"), ("prod", "main")])
def test_each_job_defaults_to_its_branch_and_builds_the_chosen_one(channel: str, branch: str) -> None:
    code = _code(f"cowork-release-{channel}.Jenkinsfile")
    assert f"string(name: 'COWORK_RELEASE_BRANCH', defaultValue: '{branch}'" in code
    assert f"(params.COWORK_RELEASE_BRANCH ?: '').trim() ?: '{branch}'" in code
    assert "release_branch_invalid" in code and "b.contains('..')" in code
    assert 'branches: [[name: "refs/heads/${b}"]]' in code
    assert "if (env.COWORK_SOURCE_BRANCH != releaseBranch())" in code
    # the chosen sources are checked out before anything is built or signed
    assert code.index("stage('0 · source')") < code.index("stage('1 · checks')")


def test_ci_job_app_id_is_fixed_to_the_ci_app() -> None:
    ci = _code("cowork-release-ci.Jenkinsfile")
    assert f"'COWORK_APPCENTER_APP_ID={CI_APP_ID}'" in ci
    assert ci.count("COWORK_APPCENTER_APP_ID") == 1 and PROD_APP_ID not in ci


def test_bad_parameters_stop_before_the_build(code: str) -> None:
    first = _stages(code)["1 · checks"]
    for name in ("appcenter_url_unset", "appcenter_version_invalid", "appcenter_mode_unsupported",
                 "release_target_unset", "feed_s3_unset", "rollback_target_missing"):
        assert name in first


def test_release_script_loads_the_real_prod_channel() -> None:
    r = subprocess.run(["bash", "scripts/cowork-release.sh", "--channel", "prod", "--print-feed-prefix"],
                       cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.strip() == "updates"


def test_build_script_passes_the_prod_channel_through(env: Env) -> None:
    r = mac(env, "--channel", "prod", "--unnotarized")
    assert r.returncode == 0, out(r)
    (call,) = env.log("release.log")
    assert call.startswith("--channel prod --build-only")


@pytest.mark.parametrize("args", [("--channel", "uat"), ("--channel", ""), ("--channel",)])
def test_build_script_refuses_other_channels_before_building(env: Env, args: tuple) -> None:
    r = mac(env, "--unnotarized", *args)
    assert r.returncode != 0 and "build_channel_invalid" in out(r)
    assert env.log("release.log") == []


@pytest.mark.parametrize("args", [("--gate",), ("--dry-run",), ()])
def test_publish_script_refuses_bridge_on_prod_and_unknown_channels(env: Env, args: tuple) -> None:
    r = env.run("scripts/ci/cowork-publish.sh", *args, "macos", "prod", env={"COWORK_RELEASE_MODE": "bridge"})
    assert r.returncode != 0 and "channel_unsupported" in out(r)
    r = env.run("scripts/ci/cowork-publish.sh", *args, "macos", "uat")
    assert r.returncode != 0 and "channel_unsupported" in out(r)
    assert env.puts() == []


def test_publish_script_runs_the_prod_gate(env: Env) -> None:
    ch = env.repo / "apps/cowork/release-channels"
    (ch / "prod.json").write_text((ch / "ci.json").read_text().replace('"ci"', '"prod"'))
    r = env.run("scripts/ci/cowork-publish.sh", "--gate", "macos", "prod")
    assert r.returncode == 0, out(r)
    assert env.log("release.log")[-1].startswith("--channel prod --version-gate")


def _prod_env(env: Env) -> Path:
    ch = env.repo / "apps/cowork/release-channels"
    (ch / "prod.json").write_text((ch / "ci.json").read_text().replace('"ci"', '"prod"'))
    return env.build_out()


def test_prod_publish_writes_artifacts_then_record_then_latest(env: Env) -> None:
    _prod_env(env)
    r = env.run("scripts/ci/cowork-publish.sh", "macos", "prod", secrets=True)
    assert r.returncode == 0, out(r)
    puts = env.puts()
    assert puts[-2].endswith("/releases/0.2.0.json") and puts[-1].endswith("/latest.json")
    assert any(p.endswith(".app.tar.gz") for p in puts[:-2])


def test_first_release_flag_never_overwrites_an_existing_latest(env: Env) -> None:
    _prod_env(env)
    key = "feeds/ci-v2/updates/darwin-aarch64/latest.json"
    env.seed_s3(key, b"{}")
    r = env.run("scripts/ci/cowork-publish.sh", "macos", "prod", secrets=True, env={"COWORK_FIRST_RELEASE": "1"})
    assert r.returncode != 0 and "feed_not_empty" in out(r)
    assert env.puts() == []


def test_publish_without_a_bucket_writes_nothing(env: Env) -> None:
    _prod_env(env)
    r = env.run("scripts/ci/cowork-publish.sh", "macos", "prod", secrets=True, env={"COWORK_RELEASE_BUCKET": ""})
    assert r.returncode != 0 and "feed_bucket_unset" in out(r)
    assert env.puts() == []


@pytest.mark.parametrize("channel", ["ci", "prod"])
def test_each_pipeline_file_refuses_to_run_in_the_other_channels_job(channel: str) -> None:
    code = (ROOT / f"infra/jenkins/cowork-release-{channel}.Jenkinsfile").read_text()
    guard = code[code.index("def assertReleaseBranch()"):code.index("pipeline {")]
    assert f"if (!(env.JOB_NAME ?: '').endsWith('cowork-release-{channel}'))" in guard
    assert "release_job_mismatch" in guard
    # Every stage that builds or binds a credential calls the guard first.
    for stage in re.split(r"(?=stage\(')", code[code.index("pipeline {"):]):
        if "withCredentials" in stage:
            assert stage.index("assertReleaseBranch()") < stage.index("withCredentials"), stage[:60]



# #2828: every App Center job also registers the same file for the ICT app of its channel (fixed, not a parameter).
ICT_APP_ID = {"ci": "3a256610-acb1-5f3f-14d0-2a0551250b99", "prod": "3a256611-d787-d4ba-27d0-0e38b1381363"}


@pytest.mark.parametrize("channel", ["ci", "prod"])
@pytest.mark.parametrize("suffix", ["", "-ios", "-android", "-windows"])
def test_each_job_passes_the_ict_app_id_of_its_channel(channel: str, suffix: str) -> None:
    # Red if a job drops the ICT AppId, sends the other channel's, or makes it a parameter.
    c = _code(f"cowork-release-{channel}{suffix}.Jenkinsfile")
    other = ICT_APP_ID["prod" if channel == "ci" else "ci"]
    assert c.count(f"'COWORK_APPCENTER_EXTRA_APP_IDS={ICT_APP_ID[channel]}'") == 1 and other not in c
    main = c.index("'COWORK_APPCENTER_APP_ID=")
    assert 0 < c.index("COWORK_APPCENTER_EXTRA_APP_IDS") - main < 200, "in the same env list as the main AppId"
    assert not re.search(r"name:\s*'COWORK_APPCENTER_EXTRA_APP_IDS'", c)
