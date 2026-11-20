"""#1960: shape of infra/jenkins/cowork-release-ci.Jenkinsfile (spec cowork-release-pipeline, T-5).

Read as text, no Jenkins needed, the same way test_ci_pytest_job_plugins.py reads .gitlab-ci.yml.
Each test pins one rule of the spec that a later edit could quietly break:

* R-1  the macOS stage runs on MacStudio-iOS-Agent, only calls cowork-macos-build.sh, no
       docker/kubectl/helm, no withVault, no updater/S3 credential, inside a lock, post { always }.
* R-4/R-9  withVault exists ONLY in the Linux publish stage, after the version gate; stage 2 binds
       nothing; the dry-run stage binds nothing.
* R-5  one build at a time; the trigger globs are the ONE list of §Design 13; branch `ci` only.
* R-10 buildDiscarder keeps 30 days.
* R-14 bridge / rollback are by-hand modes; the bridge reads the previous key only in bridge mode.
* Out of scope today: no uat / prod / Windows stage.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
JENKINSFILE = ROOT / "infra/jenkins/cowork-release-ci.Jenkinsfile"

# §Design 13 of the spec, in order.
TRIGGER_PATHS = [
    "apps/cowork/**/*",
    "apps/cowork-extension/**/*",
    "services/ui-v2/**/*",
    "contracts/generated/rust/**/*",
    "services/runtime/skill_types/_schemas.py",
    "scripts/cowork-release.sh",
    "scripts/cowork/**/*",
    "scripts/ci/cowork-*",
    "infra/jenkins/cowork-release-ci.Jenkinsfile",
]
MACOS = "MacStudio-iOS-Agent"
SECRET_WORDS = ("withVault", "TAURI_SIGNING_PRIVATE_KEY", "AWS_SECRET_ACCESS_KEY", "AWS_ACCESS_KEY_ID",
                "s3-release", "updater-ci", "COWORK_UPDATER_KEY_PATH", "COWORK_UPDATER_PREV_KEY_PATH")


def _strip_comments(text: str) -> str:
    """Drop // line comments outside quotes, so prose cannot satisfy or break a rule."""
    out = []
    for line in text.splitlines():
        quote = None
        cut = len(line)
        i = 0
        while i < len(line):
            ch = line[i]
            if quote:
                if ch == "\\":
                    i += 2
                    continue
                if ch == quote:
                    quote = None
            elif ch in ("'", '"'):
                quote = ch
            elif line.startswith("//", i):
                cut = i
                break
            i += 1
        out.append(line[:cut])
    return "\n".join(out)


def _block_after(text: str, start: int) -> str:
    """Body of the first {...} that opens at or after `start` (quote-aware brace matching)."""
    i = text.index("{", start)
    depth, quote = 0, None
    for j in range(i, len(text)):
        ch = text[j]
        if quote:
            if ch == "\\":
                continue
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[i + 1:j]
    raise AssertionError("unbalanced braces after offset %d" % start)


@pytest.fixture(scope="module")
def raw() -> str:
    assert JENKINSFILE.is_file(), "missing %s" % JENKINSFILE.relative_to(ROOT)
    return JENKINSFILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def code(raw: str) -> str:
    return _strip_comments(raw)


@pytest.fixture(scope="module")
def stages(code: str) -> dict[str, str]:
    found = {}
    for m in re.finditer(r"stage\('([^']+)'\)", code):
        found[m.group(1)] = _block_after(code, m.end())
    return found


def _stage(stages: dict[str, str], prefix: str) -> str:
    hits = [body for name, body in stages.items() if name.startswith(prefix)]
    assert len(hits) == 1, "expected one stage starting with %r, got %d: %s" % (prefix, len(hits), list(stages))
    return hits[0]


def _agent(code: str, body: str) -> str:
    m = re.search(r"agent\s*\{\s*label\s+(\w+|'[^']+')\s*\}", body)
    assert m, "stage has no `agent { label … }`"
    label = m.group(1)
    if label.startswith("'"):
        return label.strip("'")
    d = re.search(r"def\s+%s\s*=\s*'([^']+)'" % re.escape(label), code)
    assert d, "agent label variable %s is not defined" % label
    return d.group(1)


def test_stage_names_and_order(stages):
    names = list(stages)
    assert names[0] == "release"
    order = ["1 · checks", "2 · version gate", "3 · build macOS", "4 · kiểm khô", "4 · ký updater", "5 · smoke"]
    idx = [next(i for i, n in enumerate(names) if n.startswith(p)) for p in order]
    assert idx == sorted(idx), "stages out of order: %s" % names


def test_job_options(code):
    assert re.search(r"options\s*\{[^}]*disableConcurrentBuilds\(\)", code), "R-5: one build at a time"
    assert "abortPrevious" not in code, "never cut an upload in half (§Design 4)"
    m = re.search(r"logRotator\(([^)]*)\)", code)
    assert m and "artifactDaysToKeepStr: '30'" in m.group(1), "R-10: keep build artifacts 30 days"


def test_trigger_globs_are_the_one_list(raw, stages):
    when = _block_after(stages["release"], 0)
    globs = re.findall(r"changeset\s+'([^']+)'", when)
    assert globs == TRIGGER_PATHS, "R-5: the trigger list must be §Design 13, in order"
    assert re.search(r"triggeredBy\s+cause:\s*'UserIdCause'", when), "a by-hand build must run"
    header = re.search(r"^// COWORK_TRIGGER_PATHS: (.+)$", raw, re.M)
    assert header and header.group(1).split() == TRIGGER_PATHS, "header list and `when` drifted apart"


def test_release_branch_guard(code, stages):
    assert "release_branch_not_ci" in code
    for prefix in ("1 · checks", "3 · build macOS", "4 · kiểm khô", "4 · ký updater"):
        assert "assertReleaseBranch()" in _stage(stages, prefix), "%s: guard missing" % prefix


def test_checks_stage_calls_the_shared_script(code, stages):
    body = _stage(stages, "1 · checks")
    assert _agent(code, body) == "linux"
    assert "bash scripts/ci/cowork-tauri-checks.sh" in body, "R-2: same script as the GitLab MR job"


def test_version_gate_binds_nothing(code, stages):
    body = _stage(stages, "2 · version gate")
    assert _agent(code, body) == "linux"
    assert "cowork-publish.sh --gate macos ci" in body
    assert "returnStatus: true" in body and "rc != 3" in body, "exit 3 = already published, not a failure"
    for word in SECRET_WORDS + ("withCredentials",):
        assert word not in body, "R-9: stage 2 must not bind %s" % word


def test_macos_stage(code, stages):
    body = _stage(stages, "3 · build macOS")
    assert _agent(code, body) == MACOS, "R-1: macOS build only on the Mac Studio executor"
    assert re.search(r"options\s*\{[^}]*lock\('mac-studio-signing'\)", body), "shared Mac: lock around signing"
    assert "timeout(" in body
    calls = re.findall(r"sh\s+'([^']+)'", body)
    assert calls and all(c.startswith("bash scripts/ci/cowork-macos-build.sh") for c in calls), calls
    for tool in ("docker", "kubectl", "helm"):
        assert not re.search(r"\b%s\b" % tool, body), "R-1: %s on the macOS agent" % tool
    for word in SECRET_WORDS:
        assert word not in body, "R-4: the macOS stage must never see %s" % word
    creds = re.findall(r"credentialsId:\s*'([^']+)'", body)
    assert sorted(creds) == ["cowork-apple-notary-api", "cowork-build-keychain"], (
        "only the notary key and the signing-keychain password on the Mac, got %s" % creds)
    assert "--unnotarized" in body, "without the notary key the build says so explicitly"
    assert "Developer ID Application: FPT DIGITAL RETAIL JOINT STOCK COMPANY (44KB27KZ38)" in body
    assert re.search(r"post\s*\{\s*always\s*\{[^}]*cowork-macos-build\.sh --cleanup", body)
    assert "stash name: 'macos'" in body


def test_keychain_credential_is_bound_only_when_asked_for(code, stages):
    # B 2026-11-20: the mobile jobs already unlock the shared keychain, so by default nothing is bound and
    # the script's codesign probe fails loud. Red if the password credential is bound unconditionally.
    assert re.search(r"string\(name:\s*'COWORK_UNLOCK_KEYCHAIN',\s*defaultValue:\s*'0'", code), "param default must be 0"
    body = _stage(stages, "3 · build macOS")
    assert body.count("cowork-build-keychain") == 1
    gate = re.search(r"if\s*\(params\.COWORK_UNLOCK_KEYCHAIN\s*==\s*'1'\)", body)
    assert gate, "the keychain credential needs the COWORK_UNLOCK_KEYCHAIN == '1' condition"
    guarded = _block_after(body, gate.end())
    assert "cowork-build-keychain" in guarded and "COWORK_BUILD_KEYCHAIN_PASSWORD" in guarded
    assert "COWORK_BUILD_KEYCHAIN_PASSWORD" not in body.replace(guarded, ""), "the variable exists only inside the guard"
    # the build closure (what runs in both branches) binds the notary .p8 and nothing else
    rb = re.search(r"def\s+runBuild\s*=", body)
    assert rb, "the build is one closure shared by both branches"
    run_build = _block_after(body, rb.end())
    assert re.findall(r"credentialsId:\s*'([^']+)'", run_build) == ["cowork-apple-notary-api"]
    assert "file(credentialsId: 'cowork-apple-notary-api'" in run_build, "the notary key is a Secret file, never a string"
    assert run_build.count("runBuild") == 0 and "cowork-macos-build.sh --unnotarized" in run_build


def test_vault_only_in_the_linux_publish_stage(code, stages):
    assert code.count("withVault") == 1, "withVault appears exactly once"
    publish = _stage(stages, "4 · ký updater")
    assert "withVault" in publish
    assert _agent(code, publish) == "linux", "R-4: keys only on the Linux agent"
    names = list(stages)
    assert names.index(next(n for n in names if n.startswith("2 · version gate"))) < \
        names.index(next(n for n in names if n.startswith("4 · ký updater"))), "gate before any secret"
    when = _block_after(publish, publish.index("when"))
    assert "COWORK_PUBLISH == '1'" in when and "COWORK_RELEASE_DRY_RUN != '1'" in when
    assert re.search(r"post\s*\{\s*always\s*\{[^}]*cowork-publish\.sh --cleanup", publish)
    assert "AWS_REQUEST_CHECKSUM_CALCULATION = 'when_required'" in publish


def test_publish_stage_installs_its_tools_before_any_secret(code, stages):
    # Without these the Linux agent has no aws/minisign/Tauri CLI: stage 4 would die on `aws CLI missing`.
    body = _stage(stages, "4 · ký updater")
    tools = body.index("cowork-tools.sh")
    npm = body.index("npm ci")
    assert "--ignore-scripts" in body[npm:npm + 80], "no npm lifecycle script may run next to a key"
    assert tools < body.index("withVault") and npm < body.index("withVault"), "tools first, secrets last"
    assert ".cowork-tools/bin" in body, "the pinned aws CLI must be on PATH inside the secret block"
    assert "COWORK_TRIGGERED_BY" in body, "R-13: the evidence names who started the build"


def test_smoke_result_reaches_the_archived_evidence(code, stages):
    # Stage 5 is another agent/workspace: without stash/unstash + archive the smoke result is lost (R-13).
    publish, smoke = _stage(stages, "4 · ký updater"), _stage(stages, "5 · smoke")
    assert "stash name: 'evidence'" in publish
    assert "unstash 'evidence'" in smoke and "archiveArtifacts" in smoke and "finally" in smoke
    assert "cowork-tools.sh" in smoke, "minisign is needed by the smoke check"


def test_dry_run_binds_nothing(code, stages):
    body = _stage(stages, "4 · kiểm khô")
    assert _agent(code, body) == "linux"
    assert "COWORK_RELEASE_DRY_RUN == '1'" in body
    assert "cowork-publish.sh --dry-run macos ci" in body
    for word in SECRET_WORDS + ("withCredentials",):
        assert word not in body, "R-9: the dry-run must not bind %s" % word


def test_previous_key_only_in_bridge_mode(stages):
    publish = _stage(stages, "4 · ký updater")
    prev = publish.index("COWORK_UPDATER_PREV_KEY_PATH_CI")
    guard = publish.rfind("if (params.COWORK_RELEASE_MODE == 'bridge')", 0, prev)
    assert guard != -1, "R-14: the old key is read only in bridge mode"
    rollback_guard = publish.index("if (params.COWORK_RELEASE_MODE != 'rollback')")
    assert rollback_guard < publish.index("COWORK_UPDATER_KEY_PATH_CI"), "rollback does not sign"


def test_modes_and_parameters(code):
    assert re.search(r"choice\(name:\s*'COWORK_RELEASE_MODE',\s*choices:\s*\['publish',\s*'bridge',\s*'rollback'\]", code)
    for name in ("COWORK_RELEASE_DRY_RUN", "COWORK_BRIDGE_FROM", "COWORK_ROLLBACK_TO", "COWORK_APPLE_NOTARIZE"):
        assert re.search(r"name:\s*'%s'" % name, code), "missing parameter %s" % name
    assert "COWORK_RELEASE_CHANNEL = 'ci'" in code, "channel is fixed to ci today"


def test_smoke_runs_after_publish(code, stages):
    body = _stage(stages, "5 · smoke")
    assert _agent(code, body) == "linux"
    assert "cowork-publish.sh --smoke macos ci" in body
    for word in SECRET_WORDS:
        assert word not in body


def test_out_of_scope_today(code):
    for word in ("uat", "prod", "windows", "Windows", "cowork-v"):
        assert not re.search(r"\b%s\b" % word, code), "out of scope today: %s" % word


def test_no_shell_tracing(code):
    assert not re.search(r"set\s+-[a-wyz]*x", code), "never `set -x` in a release pipeline"
