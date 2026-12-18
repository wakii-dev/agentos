// RAI Cowork desktop — release pipeline, channel ci, macOS (Apple Silicon).
// Spec: docs/specs/cowork-release-pipeline.html (§Design 3, 4, 5, 9, 13, 18) · GitLab #1960
// IT config (job, executors, credentials): ITBU-12603 · ADR 0109 (G13 exception: native macOS build).
//
// Job `cowork-release-ci`, Pipeline from SCM (branch `ci`), release branch chosen per run (default `ci`), triggered by "Build with Parameters" like the
// company's other jobs (a person, the OneClick portal or the CI account `rai`); NO GitLab webhook, it does
// not start by itself on merge. COWORK_TRIGGER_PATHS only matters if a trigger is added later. It PUBLISHES only when the version went up (a separate bump MR,
// `scripts/cowork-release.sh --bump-only`). The pipeline never bumps, commits or pushes.
//
// ONE executor: every stage runs on the single macOS agent MacStudio-iOS-Agent, in ONE workspace, one
// stage after the other (B 2026-11-20, no Linux agent, no stash/unstash). Tools live in ~/cowork-tools
// (scripts/ci/cowork-env.sh puts them on PATH; scripts/ci/cowork-tools.sh --install once, by a person).
// Secrets: stage 3 (build) sees only the Apple notary key; the updater keys and the S3 credential
// exist only inside withCredentials in stage 4 (publish), after the version gate. Stages 1-3 bind none.
// Never `set -x` here; the scripts never echo a credential value.
//
// COWORK_RELEASE_TARGET (B 2026-11-23): `appcenter` (default) distributes the signed .app as a .zip through the
// company App Center, like the mobile job oneclickv4-mobile-build: stages 1 and 3, then '4 · App Center'
// (scripts/ci/cowork-appcenter.sh; no credential in that stage, the App Center URL and OsId are job parameters, the AppId is fixed).
// `s3-feed` keeps the updater-feed path unchanged: stages 2, 4 (dry-run or sign + publish) and 5. This job is the
// ci channel only; the other channel gets its own job.

// The ONE list of files that make a commit a Cowork build (§Design 13). Each entry is read by the build
// or its tests. Ant-style globs, as `changeset` expects.
//   apps/cowork/**/*                          webview, src-tauri, release-channels, version files
//   apps/cowork-extension/**/*                built by beforeBuildCommand; read by tests/native_bridge.rs
//   services/ui-v2/**/*                       alias `@` → services/ui-v2/src in apps/cowork/vite.config.ts
//   contracts/generated/rust/**/*             src/contracts.rs reads schemas.rs
//   services/runtime/skill_types/_schemas.py  tests/native_bridge.rs
//   scripts/cowork-release.sh, scripts/cowork/**/*, scripts/ci/cowork-*, this file   the chain itself
// The same globs are written once more in the `when` of stage 'release' below (declarative `changeset`
// takes one literal pattern per condition); test_cowork_release_jenkinsfile.py keeps the two equal.
// COWORK_TRIGGER_PATHS: apps/cowork/**/* apps/cowork-extension/**/* services/ui-v2/**/* contracts/generated/rust/**/* services/runtime/skill_types/_schemas.py scripts/cowork-release.sh scripts/cowork/**/* scripts/ci/cowork-* infra/jenkins/cowork-release-ci.Jenkinsfile

// Executor (ITBU-12603): the one Mac Studio agent, shared with the mobile team.
def MACOS_AGENT = 'MacStudio-iOS-Agent'

// First release of an EMPTY feed (cowork-release.sh gate_normal): an explicit choice for a real publish. A rehearsal
// (COWORK_RELEASE_DRY_RUN=1) writes nothing, so it only reports a missing feed instead of stopping on it.
// Passed inline on each command, so no inherited variable can override it.
def firstReleaseFlag() {
  return (params.COWORK_FIRST_RELEASE == '1' || params.COWORK_RELEASE_DRY_RUN == '1') ? '1' : '0'
}

// bridge / rollback re-point or re-sign the updater feed: they exist only for the s3-feed target.
def assertAppCenterMode() {
  if (params.COWORK_RELEASE_TARGET == 'appcenter' && params.COWORK_RELEASE_MODE != 'publish') {
    error("appcenter_mode_unsupported: COWORK_RELEASE_MODE=${params.COWORK_RELEASE_MODE} needs COWORK_RELEASE_TARGET=s3-feed (App Center is publish only)")
  }
}

// The branch this run builds and ships (parameter COWORK_RELEASE_BRANCH, default `ci`, B 2026-12-01). Any branch can
// be chosen: its scripts run with this job's secrets, so only people trusted with those may have Build rights.
def releaseBranch() {
  def b = (params.COWORK_RELEASE_BRANCH ?: '').trim() ?: 'ci'
  if (!(b ==~ /[A-Za-z0-9][A-Za-z0-9._\/-]*/) || b.contains('..')) {
    error("release_branch_invalid: COWORK_RELEASE_BRANCH=${b}")
  }
  return b
}

// Replace the workspace of "Checkout SCM" (the branch this Jenkinsfile was read from) with the chosen branch.
def checkoutReleaseBranch() {
  def b = releaseBranch()
  def remotes = scm.userRemoteConfigs.collect { [url: it.url, credentialsId: it.credentialsId] }
  checkout([$class: 'GitSCM', branches: [[name: "refs/heads/${b}"]], userRemoteConfigs: remotes])
  env.COWORK_SOURCE_BRANCH = b
  def commit = sh(script: 'git rev-parse --short=12 HEAD', returnStdout: true).trim()
  currentBuild.description = "${b} @ ${commit}"
  echo("release source: ${b} @ ${commit}" + (b == 'ci' ? '' : ' (NOT the default branch ci)'))
}

def assertReleaseBranch() {
  if (env.COWORK_SOURCE_BRANCH != releaseBranch()) {
    error("release_branch_not_checked_out: wanted ${releaseBranch()}, workspace holds ${env.COWORK_SOURCE_BRANCH ?: '<nothing>'}")
  }
  // The job must be the one made for THIS file: a job whose Script Path points at the other channel's file would
  // ship that channel under the wrong name (job MacOS-cowork-release-prod ran the ci file on 2026-12-01).
  if (!(env.JOB_NAME ?: '').endsWith('cowork-release-ci')) {
    error("release_job_mismatch: JOB_NAME=${env.JOB_NAME ?: '<unset>'} but this file ships the ci channel; check the job's Script Path")
  }
  // The Windows job's name ends the same way (Windows-cowork-release-ci) but has its own file (#2462 T-9).
  if ((env.JOB_NAME ?: '').endsWith('Windows-cowork-release-ci')) {
    error("release_job_mismatch: JOB_NAME=${env.JOB_NAME} is the Windows job; its Script Path is infra/jenkins/cowork-release-ci-windows.Jenkinsfile")
  }
}

pipeline {
  agent { label MACOS_AGENT }

  options {
    // One build at a time for the whole job: publish, bridge and rollback never overlap; a new build
    // queues (no abortPrevious — never cut an upload in half).
    disableConcurrentBuilds()
    buildDiscarder(logRotator(daysToKeepStr: '30', artifactDaysToKeepStr: '30'))
  }

  parameters {
    string(name: 'COWORK_RELEASE_BRANCH', defaultValue: 'ci',
           description: 'Branch to build and ship (default `ci`). The pipeline steps come from the branch set in the job; the sources and scripts come from this one.')
    string(name: 'COWORK_RELEASE_DRY_RUN', defaultValue: '1',
           description: '1 (default until the first verified release) = stages 1–3 for real; stage 4 is only a plan (appcenter: cowork-appcenter.sh --plan; s3-feed: --verify-only + feed-upload --plan); nothing uploaded, no credential. Set 0 on purpose to publish.')
    string(name: 'COWORK_FIRST_RELEASE', defaultValue: '0',
           description: '1 = the feed is EMPTY (no latest.json yet): publish its first release. A rehearsal (COWORK_RELEASE_DRY_RUN=1) treats a missing feed this way by itself because it writes nothing. Check the feed really is empty before a real run.')
    choice(name: 'COWORK_RELEASE_TARGET', choices: ['appcenter', 's3-feed'],
           description: 'appcenter (default) = zip of the signed .app to the company App Center (stages 1, 3, 4 App Center). s3-feed = updater feed (stages 2, 4, 5), the old path.')
    string(name: 'COWORK_APPCENTER_URL', defaultValue: 'http://app-center-be.lc.frt.local',
           description: 'appcenter: base URL of the App Center (http:// or https://), same as the mobile job. Default set here like the mobile job (B 2026-11-25, exception to P7).')
    string(name: 'COWORK_APPCENTER_OS_ID', defaultValue: '3a2519ba-72a9-fc3e-a3b9-4afb5b4dc62f',
           description: 'appcenter: OsId of macOS in the App Center (from the App Center admin).')
    string(name: 'COWORK_RELEASE_NOTES', defaultValue: '',
           description: 'appcenter: release notes. Empty = "RAI Cowork <version> (<commit>)".')
    string(name: 'COWORK_APPCENTER_FORCE', defaultValue: '1',
           description: 'appcenter: 1 (default, internal app: #3373) = force update (IsForce, popup and header on); 0 = optional update.')
    choice(name: 'COWORK_RELEASE_MODE', choices: ['publish', 'bridge', 'rollback'],
           description: 'publish = normal build. bridge = one-off key rotation (§Design 18). rollback = point latest.json back (§Design 12). bridge/rollback: by hand only.')
    string(name: 'COWORK_BRIDGE_FROM', defaultValue: '',
           description: 'bridge: commit of the last release on the OLD feed (0.1.21 = 0fd12964).')
    string(name: 'COWORK_ROLLBACK_TO', defaultValue: '',
           description: 'rollback: version already published on the current feed (releases/<v>.json must exist).')
    string(name: 'COWORK_UNLOCK_KEYCHAIN', defaultValue: '0',
           description: '0 = the signing keychain is already open (the mobile jobs unlock it); the codesign probe fails loud if not. 1 = bind credential cowork-build-keychain and unlock it first.')
    string(name: 'COWORK_APPLE_NOTARIZE', defaultValue: '0',
           description: '1 = notarize + staple with credential cowork-apple-notary-api. 0 = Developer ID signed, explicitly --unnotarized (until D-11 / ITBU-12603 delivers the key; then set the default to 1).')
  }

  environment {
    COWORK_RELEASE_CHANNEL = 'ci'
    APPLE_TEAM_ID = '44KB27KZ38'
  }

  stages {
    stage('release') {
      // A by-hand / OneClick / `rai` build (UserIdCause) always runs; the changeset test only matters if a trigger is added later.
      when {
        anyOf {
          triggeredBy cause: 'UserIdCause'
          changeset 'apps/cowork/**/*'
          changeset 'apps/cowork-extension/**/*'
          changeset 'services/ui-v2/**/*'
          changeset 'contracts/generated/rust/**/*'
          changeset 'services/runtime/skill_types/_schemas.py'
          changeset 'scripts/cowork-release.sh'
          changeset 'scripts/cowork/**/*'
          changeset 'scripts/ci/cowork-*'
          changeset 'infra/jenkins/cowork-release-ci.Jenkinsfile'
        }
      }
      stages {
        stage('0 · source') {
          steps {
            script { checkoutReleaseBranch() }
          }
        }

        stage('1 · checks') {
          when {
            expression { return params.COWORK_RELEASE_MODE != 'rollback' }
          }
          steps {
            script {
              assertReleaseBranch()
              assertAppCenterMode()
            }
            // Same script as the GitLab MR job `cowork-tauri-checks` (#423): fmt, clippy, test matrix
            // from apps/cowork/release-channels/*.json, then `cowork-release.sh --check-version`.
            sh 'bash scripts/ci/cowork-tauri-checks.sh'
          }
        }

        stage('2 · version gate') {
          // No secret is bound here: GET latest.json + HEAD releases/<v>.json on the public feed.
          // exit 0 = publish, exit 3 = version_already_published (build stays green, stages 4–5 skip).
          when {
            expression { return params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_MODE != 'rollback' }
          }
          steps {
            script {
              def rc = sh(script: "COWORK_FIRST_RELEASE=${firstReleaseFlag()} bash scripts/ci/cowork-publish.sh --gate macos ci", returnStatus: true)
              if (rc != 0 && rc != 3) {
                error("version gate exit ${rc} (see the named error above)")
              }
              env.COWORK_PUBLISH = (rc == 0) ? '1' : '0'
              echo "COWORK_PUBLISH=${env.COWORK_PUBLISH}"
            }
          }
        }

        stage('3 · build macOS') {
          when {
            expression { return params.COWORK_RELEASE_MODE != 'rollback' }
          }
          options {
            // No lock(): the Lockable Resources plugin is not installed on this Jenkins, and the mobile jobs do not
            // take such a lock either, so it would protect nothing; disableConcurrentBuilds() above already keeps
            // this job to one run at a time (per job: the prod job may run next to it, in its own workspace). Timeout so a stuck notarization cannot hold the executor forever.
            timeout(time: 60, unit: 'MINUTES')
          }
          environment {
            // Preferred path: the identity IT installed in the agent user's keychain (OQ-17). Missing ⇒
            // cowork-macos-build.sh stops with developer_id_identity_missing before `tauri build`.
            APPLE_SIGNING_IDENTITY = 'Developer ID Application: FPT DIGITAL RETAIL JOINT STOCK COMPANY (44KB27KZ38)'
            // Notary Key ID and Issuer ID are identifiers, not secrets (B 2026-11-25): set here for this stage only, so
            // no other job on the shared agent sees them. The key itself is the Secret file cowork-apple-notary-api.
            // cowork-macos-build.sh --unnotarized removes both again.
            APPLE_API_KEY = 'DOVRL3UZSEBW'
            APPLE_API_ISSUER = 'e7575943-04c9-4aa7-9d5c-cfb419a76990'
          }
          steps {
            script {
              assertReleaseBranch()
              def runBuild = {
                if (params.COWORK_APPLE_NOTARIZE == '1') {
                  // cowork-apple-notary-api = Secret file (the App Store Connect .p8). Key ID and Issuer ID
                  // are identifiers, not secrets: job environment APPLE_API_KEY / APPLE_API_ISSUER (IT).
                  withCredentials([file(credentialsId: 'cowork-apple-notary-api', variable: 'APPLE_API_KEY_PATH')]) {
                    sh 'bash scripts/ci/cowork-macos-build.sh'
                  }
                } else {
                  sh 'bash scripts/ci/cowork-macos-build.sh --unnotarized'
                }
              }
              // Decision A: the Developer ID identity sits in the mobile team's keychain, which their own jobs
              // unlock on every run, so it is normally open. Default: bind nothing; the script's codesign probe
              // fails loud (keychain_sign_probe_failed) if it is locked. Only then set COWORK_UNLOCK_KEYCHAIN=1:
              // credential cowork-build-keychain (Secret text) lets the script unlock it, drop the variable, probe.
              if (params.COWORK_UNLOCK_KEYCHAIN == '1') {
                withCredentials([string(credentialsId: 'cowork-build-keychain', variable: 'COWORK_BUILD_KEYCHAIN_PASSWORD')]) {
                  runBuild()
                }
              } else {
                runBuild()
              }
            }
            archiveArtifacts artifacts: 'out/*.app.tar.gz, out/*.dmg, out/*.zip, out/*.manifest.json', fingerprint: true
          }
          post {
            always {
              sh 'bash scripts/ci/cowork-macos-build.sh --cleanup'
            }
          }
        }

        stage('4 · App Center') {
          // The zip of the signed .app (stage 3) goes to the company App Center. NO credential here: the base URL,
          // OsId are job parameters (the AppId is fixed); the upload link is pre-signed by the App Center itself.
          // Dry-run = the plan only (no network).
          when {
            expression { return params.COWORK_RELEASE_TARGET == 'appcenter' }
          }
          steps {
            script {
              assertReleaseBranch()
              assertAppCenterMode()
              def appCenterEnv = [
                "COWORK_APPCENTER_URL=${params.COWORK_APPCENTER_URL}",
                // Fixed, not a parameter (R-16b): the ci build can only go to the ci app.
                'COWORK_APPCENTER_APP_ID=3a2519c9-0ff2-5a27-3e5d-5dcce22dd304',
                // #2828: the same file is also registered for the ICT app of this channel (fixed, not a parameter).
                'COWORK_APPCENTER_EXTRA_APP_IDS=3a256610-acb1-5f3f-14d0-2a0551250b99',
                "COWORK_APPCENTER_OS_ID=${params.COWORK_APPCENTER_OS_ID}",
                "COWORK_RELEASE_NOTES=${params.COWORK_RELEASE_NOTES}",
                "COWORK_APPCENTER_FORCE=${params.COWORK_APPCENTER_FORCE}",
              ]
              withEnv(appCenterEnv) {
                if (params.COWORK_RELEASE_DRY_RUN == '1') {
                  sh 'bash scripts/ci/cowork-appcenter.sh --plan'
                } else {
                  sh 'bash scripts/ci/cowork-appcenter.sh'
                }
              }
            }
            archiveArtifacts artifacts: 'out/appcenter-evidence.json', allowEmptyArchive: true
          }
        }

        stage('4 · kiểm khô (dry-run)') {
          // Dry-run: same checks as stage 4 with --verify-only + feed-upload.sh --plan. No credential, no upload.
          when {
            expression { return params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_DRY_RUN == '1' }
          }
          steps {
            script { assertReleaseBranch() }
            sh "COWORK_FIRST_RELEASE=${firstReleaseFlag()} bash scripts/ci/cowork-publish.sh --dry-run macos ci"
          }
          post {
            always {
              sh 'bash scripts/ci/cowork-publish.sh --cleanup'
            }
          }
        }

        stage('4 · ký updater + publish') {
          when {
            expression {
              return params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_DRY_RUN != '1' &&
                     (params.COWORK_RELEASE_MODE == 'rollback' || env.COWORK_PUBLISH == '1')
            }
          }
          environment {
            // S3 FPT Cloud rejects the new default checksums (XAmzContentSHA256Mismatch, guide §2.2).
            AWS_REQUEST_CHECKSUM_CALCULATION = 'when_required'
            AWS_RESPONSE_CHECKSUM_VALIDATION = 'when_required'
            // The non-prod feed bucket on FPT Cloud S3 (ITBU-12996, spec OQ-29). Not secrets; this stage only.
            COWORK_FEED_S3_ENDPOINT = 'https://s3-han02.fptcloud.com'
            COWORK_RELEASE_BUCKET = 'agentos-cowork-releases-nonprod'
          }
          steps {
            script { assertReleaseBranch() }
            // Tools checked BEFORE any secret exists in the environment (no lifecycle script may see a key):
            // aws + minisign + node + cargo from ~/cowork-tools (fails loud with the install command),
            // then the Tauri CLI that signs.
            sh 'bash scripts/ci/cowork-tools.sh'
            script {
              if (params.COWORK_RELEASE_MODE != 'rollback') {
                // This stage starts a fresh shell; restore the job-owned toolchain PATH before npm ci.
                sh '. scripts/ci/cowork-env.sh && cd apps/cowork && npm ci --no-audit --no-fund --ignore-scripts'
              }
              // Who started the build (R-13): the person or service account for a Build with Parameters run; a build with no
              // UserIdCause (a trigger added later) has none, and cowork-publish.sh then records the author of the commit.
              def starters = currentBuild.getBuildCauses('hudson.model.Cause$UserIdCause')
              if (starters) {
                env.COWORK_TRIGGERED_BY = starters[0].userId ?: starters[0].userName
              }
              // Jenkins credentials (B 2026-11-20, no Vault plugin on this Jenkins), bound only here:
              //   cowork-s3-release-nonprod (Username with password -> AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY),
              //   cowork-updater-key-ci + cowork-updater-key-password-ci (Secret text, not rollback),
              //   cowork-updater-key-prev + cowork-updater-key-password-prev (Secret text, bridge only).
              def creds = [
                usernamePassword(credentialsId: 'cowork-s3-release-nonprod',
                                 usernameVariable: 'AWS_ACCESS_KEY_ID', passwordVariable: 'AWS_SECRET_ACCESS_KEY'),
              ]
              if (params.COWORK_RELEASE_MODE != 'rollback') {
                // Rollback re-points latest.json to an already signed release: no updater key.
                creds << string(credentialsId: 'cowork-updater-key-ci', variable: 'TAURI_SIGNING_PRIVATE_KEY')
                creds << string(credentialsId: 'cowork-updater-key-password-ci', variable: 'TAURI_SIGNING_PRIVATE_KEY_PASSWORD')
              }
              if (params.COWORK_RELEASE_MODE == 'bridge') {
                // Bridge signs the same bytes twice: old key for the old feed, current key for the new one.
                creds << string(credentialsId: 'cowork-updater-key-prev', variable: 'COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY')
                creds << string(credentialsId: 'cowork-updater-key-password-prev', variable: 'COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY_PASSWORD')
              }
              withCredentials(creds) {
                // sign → key id → minisign -V → artifact → releases/<v>.json → latest.json (§Design 5, 7).
                sh "COWORK_FIRST_RELEASE=${firstReleaseFlag()} bash scripts/ci/cowork-publish.sh macos ci"
              }
            }
            archiveArtifacts artifacts: 'out/release-evidence.json', allowEmptyArchive: true
          }
          post {
            always {
              sh 'bash scripts/ci/cowork-publish.sh --cleanup'
            }
          }
        }

        stage('5 · smoke') {
          // Public feed only: latest.json, artifact SHA-256, minisign -V with the pubkey that feed's
          // machines trust, PUT refused. Bridge smokes both feeds.
          when {
            expression {
              return params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_DRY_RUN != '1' &&
                     (params.COWORK_RELEASE_MODE == 'rollback' || env.COWORK_PUBLISH == '1')
            }
          }
          steps {
            sh 'bash scripts/ci/cowork-tools.sh'
            script {
              try {
                sh 'bash scripts/ci/cowork-publish.sh --smoke macos ci'
              } finally {
                // The smoke result (ok or failed) is part of the evidence of this release (R-13).
                archiveArtifacts artifacts: 'out/release-evidence.json', allowEmptyArchive: true
              }
            }
          }
        }
      }
    }
  }
}
