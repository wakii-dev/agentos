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
    for name, default in (("COWORK_RELEASE_DRY_RUN", "1"), ("COWORK_APPCENTER_FORCE", "1"),
                          ("COWORK_APPCENTER_URL", "http://uat-app-center-be.lc.frt.local"), ("COWORK_APPLE_NOTARIZE", "0")):
        assert re.search(r"name:\s*'%s',\s*defaultValue:\s*'%s'" % (name, default), code), name


def test_only_an_explicit_zero_publishes(code: str) -> None:
    assert re.search(r"if \(params\.COWORK_RELEASE_DRY_RUN == '0'\) \{\s*"
                     r"sh 'bash scripts/ci/cowork-appcenter\.sh'\s*\} else \{\s*"
                     r"sh 'bash scripts/ci/cowork-appcenter\.sh --plan'", code)


def test_no_channel_secret_no_trigger_branch_guard_on_every_stage(code: str) -> None:
    assert set(re.findall(r"credentialsId:\s*'([^']+)'", code)) == {
        "cowork-build-keychain", "cowork-apple-notary-api"}
    for word in ("TAURI_SIGNING_PRIVATE_KEY", "AWS_", "cowork-publish", "feed-upload", "triggers", "set -x"):
        assert word not in code
    assert code.count("assertReleaseBranch()") == 4  # definition + three stages
    assert "agent { label MACOS_AGENT }" in code and "disableConcurrentBuilds()" in code
    assert "cowork-macos-build.sh --cleanup" in code


def test_ci_job_app_id_is_fixed_to_the_ci_app() -> None:
    ci = _code("cowork-release-ci.Jenkinsfile")
    assert f"'COWORK_APPCENTER_APP_ID={CI_APP_ID}'" in ci
    assert ci.count("COWORK_APPCENTER_APP_ID") == 1 and PROD_APP_ID not in ci


def test_bad_parameters_stop_before_the_build(code: str) -> None:
    first = code[code.index("stage('1"):code.index("stage('2")]
    assert "appcenter_url_unset" in first and "appcenter_version_invalid" in first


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
