"""#1960: shape of infra/jenkins/cowork-release-ci.Jenkinsfile (spec cowork-release-pipeline, T-5).

Read as text, no Jenkins needed, the same way test_ci_pytest_job_plugins.py reads .gitlab-ci.yml.
B 2026-11-20: the WHOLE job runs on the one macOS agent MacStudio-iOS-Agent, one workspace, no stash.
Each test pins one rule of the spec that a later edit could quietly break:

* the executor is the Mac Studio for every stage; no other label exists (no Linux agent);
* R-1  the build stage only calls cowork-macos-build.sh, no docker/kubectl/helm, inside the signing lock,
       post { always } cleanup, and holds NO S3 / updater credential (the stage separation that
       a shared workspace makes more important, not less);
* R-4/R-9  the S3 + updater Jenkins credentials (withCredentials) exist ONLY in the publish stage, after
       the version gate; stages 1, 2, 3 and the dry-run bind none; withVault never appears (plugin not
       installed); the publish stage cleans up after itself;
* R-5  one build at a time; the trigger globs are the ONE list of §Design 13; branch `ci` only;
* R-10 buildDiscarder keeps 30 days;  R-14 bridge / rollback are by-hand modes;
* order artifact -> releases/<v>.json -> latest.json is the script's (feed-upload.sh), not the pipeline's;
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
# B 2026-11-20: no Vault plugin on this Jenkins; the publish stage binds these Jenkins credentials.
PUBLISH_CREDENTIALS = ("cowork-s3-release-nonprod", "cowork-updater-key-ci", "cowork-updater-key-password-ci",
                       "cowork-updater-key-prev", "cowork-updater-key-password-prev")
SECRET_WORDS = ("TAURI_SIGNING_PRIVATE_KEY", "AWS_SECRET_ACCESS_KEY", "AWS_ACCESS_KEY_ID",
                "COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY", "cowork-updater-key", "cowork-s3-release")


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


def test_whole_job_runs_on_the_one_macos_agent(code, stages):
    # B 2026-11-20: one executor for every stage. Red if a stage gets its own agent, `agent none` returns, or
    # any other label (a Linux one, say) appears anywhere in the code.
    pipeline = re.search(r"pipeline\s*\{\s*agent\s*\{\s*label\s+(\w+)\s*\}", code)
    assert pipeline, "the pipeline must open with a single `agent { label ... }`"
    assert re.search(r"def\s+%s\s*=\s*'%s'" % (pipeline.group(1), MACOS), code)
    assert len(re.findall(r"\bagent\b", code)) == 1, "no per-stage agent, no `agent none`"
    assert "label '" not in code and "linux" not in code.lower() and "LINUX_AGENT" not in code
    assert "stash" not in code, "one workspace: nothing to stash or unstash"
    assert "beforeAgent" not in code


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
    assert "release_branch_not_checked_out" in code
    for prefix in ("1 · checks", "3 · build macOS", "4 · kiểm khô", "4 · ký updater"):
        assert "assertReleaseBranch()" in _stage(stages, prefix), "%s: guard missing" % prefix


def test_checks_stage_calls_the_shared_script(code, stages):
    body = _stage(stages, "1 · checks")
    assert "bash scripts/ci/cowork-tauri-checks.sh" in body, "R-2: same script as the GitLab MR job"


def test_version_gate_binds_nothing(code, stages):
    body = _stage(stages, "2 · version gate")
    assert "cowork-publish.sh --gate macos ci" in body
    assert "returnStatus: true" in body and "rc != 3" in body, "exit 3 = already published, not a failure"
    for word in SECRET_WORDS + ("withCredentials",):
        assert word not in body, "R-9: stage 2 must not bind %s" % word


def test_dry_run_is_the_default_until_the_first_verified_release(code):
    assert re.search(r"name:\s*'COWORK_RELEASE_DRY_RUN',\s*defaultValue:\s*'1'", code), \
        "a first run with default parameters must not publish"


def test_first_release_switch_is_explicit_for_a_real_publish(code):
    assert re.search(r"name:\s*'COWORK_FIRST_RELEASE',\s*defaultValue:\s*'0'", code), "the switch is off by default"
    helper = code[code.index("def firstReleaseFlag()"):]
    helper = helper[:helper.index("}") + 1]
    assert "params.COWORK_FIRST_RELEASE == '1'" in helper and "params.COWORK_RELEASE_DRY_RUN == '1'" in helper
    for cmd in ("--gate macos ci", "--dry-run macos ci", "publish.sh macos ci\""):
        line = next(ln for ln in code.splitlines() if "cowork-publish.sh" in ln and cmd in ln)
        assert "COWORK_FIRST_RELEASE=${firstReleaseFlag()}" in line, "stage command without the flag: " + cmd


def test_macos_stage(code, stages):
    body = _stage(stages, "3 · build macOS")
    assert "lock(" not in body, "the Lockable Resources plugin is not installed: a lock() option breaks the whole Jenkinsfile"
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
    assert "archiveArtifacts" in body and "out/*.app.tar.gz" in body, "the artifacts are archived for the audit trail"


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


def test_credentials_only_in_the_publish_stage_after_the_gate(code, stages):
    assert "withVault" not in code and "vaultSecrets" not in code, "the Vault plugin is not installed on this Jenkins"
    publish = _stage(stages, "4 · ký updater")
    for cid in PUBLISH_CREDENTIALS:
        assert code.count("credentialsId: '%s'" % cid) == 1, "%s is bound exactly once" % cid
        assert "credentialsId: '%s'" % cid in publish, "%s only in the publish stage" % cid
    assert code.count("withCredentials(creds)") == 1 and "withCredentials(creds)" in publish
    for name, body in stages.items():
        if name == "release" or name.startswith("4 · ký updater"):
            continue  # the parent holds the publish stage; the publish stage is the one allowed
        for word in SECRET_WORDS:
            assert word not in body, "%s must not see %s" % (name, word)
    build = _stage(stages, "3 · build macOS")
    for word in SECRET_WORDS:
        assert word not in build, "the build stage must never see %s" % word
    names = list(stages)
    assert names.index(next(n for n in names if n.startswith("2 · version gate"))) < \
        names.index(next(n for n in names if n.startswith("4 · ký updater"))), "gate before any secret"
    assert code.index("cowork-publish.sh --gate") < code.index("withCredentials(creds)"), \
        "the version gate runs before any secret bind"
    assert code.index("cowork-publish.sh --gate") < code.index("cowork-s3-release")
    when = _block_after(publish, publish.index("when"))
    assert "COWORK_PUBLISH == '1'" in when and "COWORK_RELEASE_DRY_RUN != '1'" in when
    assert re.search(r"post\s*\{\s*always\s*\{[^}]*cowork-publish\.sh --cleanup", publish)
    assert "AWS_REQUEST_CHECKSUM_CALCULATION = 'when_required'" in publish


def test_credential_types_and_env_names(stages):
    publish = _stage(stages, "4 · ký updater")
    assert re.search(r"usernamePassword\(credentialsId: 'cowork-s3-release-nonprod',\s*usernameVariable: 'AWS_ACCESS_KEY_ID', "
                     r"passwordVariable: 'AWS_SECRET_ACCESS_KEY'\)", publish)
    for cid, var in (("cowork-updater-key-ci", "TAURI_SIGNING_PRIVATE_KEY"),
                     ("cowork-updater-key-password-ci", "TAURI_SIGNING_PRIVATE_KEY_PASSWORD"),
                     ("cowork-updater-key-prev", "COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY"),
                     ("cowork-updater-key-password-prev", "COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY_PASSWORD")):
        assert "string(credentialsId: '%s', variable: '%s')" % (cid, var) in publish
    assert "COWORK_UPDATER_KEY_PATH" not in publish and "COWORK_UPDATER_PREV_KEY_PATH" not in publish, "no Vault paths"
    # the secret never goes through Groovy string interpolation into a shell command
    for call in re.findall(r'sh\s+"([^"]*)"', publish):
        assert not re.search(r"\$\{?(TAURI|AWS_|COWORK_PREV)", call), call


def test_build_and_publish_both_clean_up_after_themselves(stages):
    for prefix, script in (("3 · build macOS", "cowork-macos-build.sh --cleanup"), ("4 · ký updater", "cowork-publish.sh --cleanup")):
        body = _stage(stages, prefix)
        assert re.search(r"post\s*\{\s*always\s*\{[^}]*%s" % re.escape(script), body), prefix


def test_the_pipeline_only_calls_scripts_it_does_not_talk_to_the_bucket(code):
    # The order artifact -> releases/<v>.json -> latest.json lives in feed-upload.sh (one implementation);
    # the Jenkinsfile must not upload by itself.
    assert not re.search(r"\baws\b|s3 cp|put-object", code)
    text = (ROOT / "scripts/cowork/feed-upload.sh").read_text()
    art, rec, latest = (text.index(m) for m in ('put_key "$key" "$f"', 'put_key "$rec_key"', 'put_key "$PREFIX/$PLATFORM/latest.json" "$LATEST"'))
    assert art < rec < latest, "artifact first, then releases/<v>.json, latest.json last"


def test_publish_stage_installs_its_tools_before_any_secret(code, stages):
    # Without the check a Mac with no aws/minisign/Tauri CLI would die in the middle of stage 4.
    body = _stage(stages, "4 · ký updater")
    tools = body.index("cowork-tools.sh")
    npm = body.index("npm ci")
    bind = body.index("withCredentials(creds)")
    assert "--ignore-scripts" in body[npm:npm + 80], "no npm lifecycle script may run next to a key"
    assert tools < bind and npm < bind, "tools first, secrets last"
    assert ".cowork-tools" not in body and "PATH+" not in body, "tools come from ~/cowork-tools via cowork-env.sh"
    assert re.search(r"sh 'bash scripts/ci/cowork-tools\.sh'", body), "the tool check takes no argument and runs first"
    assert "COWORK_TRIGGERED_BY" in body, "R-13: the evidence names who started the build"


def test_smoke_result_reaches_the_archived_evidence(code, stages):
    # Same workspace as stage 4 (no stash): the smoke result is written into out/release-evidence.json and
    # archived again in `finally`, ok or failed (R-13).
    smoke = _stage(stages, "5 · smoke")
    assert "archiveArtifacts" in smoke and "finally" in smoke
    assert "cowork-tools.sh" in smoke, "minisign is needed by the smoke check"


def test_dry_run_binds_nothing(code, stages):
    body = _stage(stages, "4 · kiểm khô")
    assert "COWORK_RELEASE_DRY_RUN == '1'" in body
    assert "cowork-publish.sh --dry-run macos ci" in body
    for word in SECRET_WORDS + ("withCredentials",):
        assert word not in body, "R-9: the dry-run must not bind %s" % word


def test_previous_key_only_in_bridge_mode(stages):
    publish = _stage(stages, "4 · ký updater")
    prev = publish.index("cowork-updater-key-prev'")
    guard = publish.rfind("if (params.COWORK_RELEASE_MODE == 'bridge')", 0, prev)
    assert guard != -1, "R-14: the old key is bound only in bridge mode"
    assert "cowork-updater-key-password-prev" in publish[guard:]
    rollback_guard = publish.index("if (params.COWORK_RELEASE_MODE != 'rollback')", publish.index("def creds"))
    assert rollback_guard < publish.index("cowork-updater-key-ci"), "rollback does not sign"
    assert rollback_guard < publish.index("cowork-updater-key-password-ci")
    assert publish.index("cowork-s3-release") < rollback_guard, "the S3 credential is bound in every mode"


def test_modes_and_parameters(code):
    assert re.search(r"choice\(name:\s*'COWORK_RELEASE_MODE',\s*choices:\s*\['publish',\s*'bridge',\s*'rollback'\]", code)
    for name in ("COWORK_RELEASE_DRY_RUN", "COWORK_BRIDGE_FROM", "COWORK_ROLLBACK_TO", "COWORK_APPLE_NOTARIZE"):
        assert re.search(r"name:\s*'%s'" % name, code), "missing parameter %s" % name
    assert "COWORK_RELEASE_CHANNEL = 'ci'" in code, "channel is fixed to ci today"


def test_publish_stage_targets_the_non_prod_bucket(stages):
    body = _stage(stages, "4 · ký updater + publish")
    assert "COWORK_FEED_S3_ENDPOINT = 'https://s3-han02.fptcloud.com'" in body
    assert "COWORK_RELEASE_BUCKET = 'agentos-cowork-releases-nonprod'" in body


def test_smoke_runs_after_publish(code, stages):
    body = _stage(stages, "5 · smoke")
    assert "cowork-publish.sh --smoke macos ci" in body
    for word in SECRET_WORDS:
        assert word not in body


def test_out_of_scope_today(code):
    # The one App Center host both jobs share (spec OQ-28) is not a uat stage.
    rest = code.replace("http://app-center-be.lc.frt.local", "")
    # #2462 T-9: the one Windows mention allowed is the guard refusing the Windows job's name (its own file ships it).
    rest = re.sub(r"if \(\(env\.JOB_NAME \?: ''\)\.endsWith\('Windows-cowork-release-ci'\)\) \{.*?\n\s*\}", "", rest, flags=re.S)
    for word in ("uat", "prod", "windows", "Windows", "cowork-v"):
        assert not re.search(r"\b%s\b" % word, rest), "out of scope today: %s" % word


def test_no_shell_tracing(code):
    assert not re.search(r"set\s+-[a-wyz]*x", code), "never `set -x` in a release pipeline"


# ── B 2026-11-23: App Center target (ci channel) ─────────────────────────────
def _when(body: str) -> str:
    return _block_after(body, body.index("when"))


def test_release_target_and_app_center_parameters(code):
    assert re.search(r"choice\(name:\s*'COWORK_RELEASE_TARGET',\s*choices:\s*\['appcenter',\s*'s3-feed'\]", code), \
        "appcenter is the default (first choice)"
    for name, default in (("COWORK_APPCENTER_URL", "http://app-center-be.lc.frt.local"), ("COWORK_APPCENTER_OS_ID", "3a2519ba-72a9-fc3e-a3b9-4afb5b4dc62f"),
                          ("COWORK_RELEASE_NOTES", ""), ("COWORK_APPCENTER_FORCE", "0")):
        assert re.search(r"string\(name:\s*'%s',\s*defaultValue:\s*'%s'" % (name, default), code), name


def test_app_center_stage_runs_the_script_with_no_credential(code, stages):
    body = _stage(stages, "4 · App Center")
    assert "withCredentials" not in body and "credentialsId" not in body
    for word in SECRET_WORDS:
        assert word not in body
    assert re.search(r"expression\s*\{\s*return params\.COWORK_RELEASE_TARGET == 'appcenter'\s*\}", _when(body))
    # dry-run = the plan (no network); a real run = the upload
    dry = re.search(r"if \(params\.COWORK_RELEASE_DRY_RUN == '1'\)\s*\{\s*sh 'bash scripts/ci/cowork-appcenter\.sh --plan'\s*\}"
                    r"\s*else\s*\{\s*sh 'bash scripts/ci/cowork-appcenter\.sh'\s*\}", body)
    assert dry, "dry-run runs --plan, otherwise the real upload"
    assert "assertReleaseBranch()" in body and "assertAppCenterMode()" in body
    # only the validated params reach the script, by environment (never interpolated into a shell string)
    assert "withEnv(appCenterEnv)" in body
    assert not re.search(r'sh\s+"', body), "no Groovy-interpolated shell command in the App Center stage"
    for var in ("COWORK_APPCENTER_URL", "COWORK_APPCENTER_OS_ID",
                "COWORK_RELEASE_NOTES", "COWORK_APPCENTER_FORCE"):
        assert '"%s=${params.%s}"' % (var, var) in body
    assert "appcenter-evidence.json" in body and "archiveArtifacts" in body
    assert "out/*.zip" in _stage(stages, "3 · build macOS"), "the zip is archived with the build"


def test_s3_feed_stages_are_gated_by_the_target(code, stages):
    # Red if a feed stage (version gate, dry-run, publish, smoke) can run for the App Center target.
    for prefix in ("2 · version gate", "4 · kiểm khô", "4 · ký updater", "5 · smoke"):
        assert "params.COWORK_RELEASE_TARGET == 's3-feed'" in _when(_stage(stages, prefix)), prefix
    for prefix in ("1 · checks", "3 · build macOS"):
        assert "COWORK_RELEASE_TARGET" not in _when(_stage(stages, prefix)), "%s runs for both targets" % prefix


def test_app_center_is_publish_mode_only(code, stages):
    helper = code[code.index("def assertAppCenterMode()"):]
    helper = helper[:helper.index("\n}\n") + 3]
    assert "params.COWORK_RELEASE_TARGET == 'appcenter'" in helper and "params.COWORK_RELEASE_MODE != 'publish'" in helper
    assert "appcenter_mode_unsupported" in helper and "error(" in helper
    assert "assertAppCenterMode()" in _stage(stages, "1 · checks")
    assert "assertAppCenterMode()" in _stage(stages, "4 · App Center"), "stage 1 is skipped in rollback mode"


def test_app_center_stage_sits_between_the_build_and_the_feed_stages(stages):
    names = list(stages)
    build, ac, dry = (next(i for i, n in enumerate(names) if n.startswith(p))
                      for p in ("3 · build macOS", "4 · App Center", "4 · kiểm khô"))
    assert build < ac < dry
