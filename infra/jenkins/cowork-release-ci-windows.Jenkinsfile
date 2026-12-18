// RAI Cowork — Windows (x86_64) installer, channel ci: App Center (default) or the updater feed (s3-feed).
// Spec: docs/specs/cowork-app-builds.html (R-6, T-5, T-9, §Design 7, 7b) · GitLab #2462 · IT ITBU-13154.
// Template: infra/jenkins/cowork-release-ci.Jenkinsfile (macOS ci: same two targets) and cowork-release-ci-ios
// (App Center stage). The macOS jobs are not changed by this file.
//
// Job `Windows-cowork-release-ci` (folder AgentOS), Pipeline from SCM (branch `ci`), release branch chosen per run
// (default `ci`), triggered by "Build with Parameters" like the other Cowork jobs; no GitLab webhook.
// Targets like the macOS ci job (B 2026-12-07): `appcenter` (default) distributes the signed installer through App
// Center (VersionCode = BUILD_NUMBER); `s3-feed` publishes the updater feed windows-x86_64 that the installed app
// checks (version gate, minisign with the ci updater key, smoke), only when the version went up. Only an
// Authenticode-signed installer is uploaded anywhere. The pipeline never bumps, commits or pushes.
//
// No Windows agent: every stage runs on MacStudio-iOS-Agent, one workspace. Stage 3 cross-builds with cargo-xwin and
// signs with the SafeNet USB token plugged into that Mac (PKCS#11, jsign); scripts/ci/cowork-windows-build.sh names
// the install command when a tool is missing.
// Secrets: the build stage binds only the token PIN (credential cowork-windows-token-pin-ci, Secret text); the App
// Center stage binds none; the updater key + S3 credential exist only in the s3-feed publish stage, after the gate.
// A wrong PIN locks the token: the build script tries it at most once per run — never re-run blindly after a PIN
// error. Never `set -x` here; the scripts never echo a credential value.

def MACOS_AGENT = 'MacStudio-iOS-Agent'
// One token, one PIN: the ci and prod Windows jobs bind the same credential, the one IT configured (B 2026-12-07).
def PIN_CREDENTIAL_ID = 'cowork-windows-token-pin-ci'

// The branch this run builds (parameter COWORK_RELEASE_BRANCH, default `ci`). Its scripts run with the token PIN,
// so only people trusted with it may have Build rights.
def releaseBranch() {
  def b = (params.COWORK_RELEASE_BRANCH ?: '').trim() ?: 'ci'
  if (!(b ==~ /[A-Za-z0-9][A-Za-z0-9._\/-]*/) || b.contains('..')) {
    error("release_branch_invalid: COWORK_RELEASE_BRANCH=${b}")
  }
  return b
}

def checkoutReleaseBranch() {
  def b = releaseBranch()
  def remotes = scm.userRemoteConfigs.collect { [url: it.url, credentialsId: it.credentialsId] }
  checkout([$class: 'GitSCM', branches: [[name: "refs/heads/${b}"]], userRemoteConfigs: remotes])
  env.COWORK_SOURCE_BRANCH = b
  def commit = sh(script: 'git rev-parse --short=12 HEAD', returnStdout: true).trim()
  currentBuild.description = "Windows ${b} @ ${commit}"
  echo("release source: ${b} @ ${commit}" + (b == 'ci' ? '' : ' (NOT the default branch ci)'))
}

def firstReleaseFlag() {
  return (params.COWORK_FIRST_RELEASE == '1' || params.COWORK_RELEASE_DRY_RUN == '1') ? '1' : '0'
}

// rollback re-points the updater feed: it exists only for the s3-feed target.
def assertTargetMode() {
  if (!(params.COWORK_RELEASE_TARGET in ['appcenter', 's3-feed'])) {
    error('release_target_unset: the job parameters are not registered yet (first run after a change); build again')
  }
  if (params.COWORK_RELEASE_TARGET == 'appcenter' && params.COWORK_RELEASE_MODE == 'rollback') {
    error('appcenter_mode_unsupported: rollback needs COWORK_RELEASE_TARGET=s3-feed')
  }
}

def assertReleaseBranch() {
  if (env.COWORK_SOURCE_BRANCH != releaseBranch()) {
    error("release_branch_not_checked_out: wanted ${releaseBranch()}, workspace holds ${env.COWORK_SOURCE_BRANCH ?: '<nothing>'}")
  }
  // The job must be the one made for THIS file (the macOS ci file refuses this job's name, and this one the others).
  if (!(env.JOB_NAME ?: '').endsWith('Windows-cowork-release-ci')) {
    error("release_job_mismatch: JOB_NAME=${env.JOB_NAME ?: '<unset>'} but this file ships the Windows ci build; check the job's Script Path")
  }
}

pipeline {
  agent { label MACOS_AGENT }

  options {
    // One build at a time: the token is used by one run only; publish and rollback never overlap.
    disableConcurrentBuilds()
    buildDiscarder(logRotator(daysToKeepStr: '30', artifactDaysToKeepStr: '30'))
  }

  parameters {
    string(name: 'COWORK_RELEASE_BRANCH', defaultValue: 'ci',
           description: 'Branch to build and ship (default `ci`). The pipeline steps come from the branch set in the job; the sources and scripts come from this one.')
    string(name: 'COWORK_RELEASE_DRY_RUN', defaultValue: '1',
           description: '1 (default until the first verified release) = checks and build for real (signed installer archived); the target only prints its plan (appcenter: cowork-appcenter.sh --plan; s3-feed: --verify-only + feed-upload --plan), nothing uploaded, no updater/S3 credential. Set 0 on purpose to publish.')
    choice(name: 'COWORK_RELEASE_TARGET', choices: ['appcenter', 's3-feed'],
           description: 'appcenter (default) = the signed installer to the company App Center. s3-feed = the updater feed windows-x86_64 the installed app checks (version gate, sign, publish, smoke), like the macOS ci job.')
    string(name: 'COWORK_WINDOWS_SIGN', defaultValue: '1',
           description: '1 = Authenticode-sign with the SafeNet token (credential cowork-windows-token-pin-ci). 0 = build check only, UNSIGNED: archived, never sent to App Center or the feed.')
    string(name: 'COWORK_APPCENTER_URL', defaultValue: 'http://app-center-be.lc.frt.local',
           description: 'appcenter: base URL of the App Center (http:// or https://), same as the mobile job (B 2026-11-25, exception to P7).')
    string(name: 'COWORK_APPCENTER_OS_ID', defaultValue: '3a0c6032-11d0-91ac-5649-a15ea6c61b05',
           description: 'appcenter: OsId of Windows in the App Center (B 2026-12-07).')
    string(name: 'COWORK_RELEASE_NOTES', defaultValue: '',
           description: 'appcenter: release notes. Empty = "RAI Cowork <version> (<commit>)".')
    string(name: 'COWORK_APPCENTER_FORCE', defaultValue: '1',
           description: 'appcenter: 1 (default, internal app: #3373) = force update (IsForce); 0 = optional update.')
    string(name: 'COWORK_FIRST_RELEASE', defaultValue: '0',
           description: 's3-feed: 1 = the windows-x86_64 feed is EMPTY (no latest.json yet): publish its first release. A rehearsal (COWORK_RELEASE_DRY_RUN=1) treats a missing feed this way by itself. Check the feed really is empty before a real run.')
    choice(name: 'COWORK_RELEASE_MODE', choices: ['publish', 'rollback'],
           description: 's3-feed: publish = normal build. rollback = point windows-x86_64/latest.json back to COWORK_ROLLBACK_TO (by hand only).')
    string(name: 'COWORK_ROLLBACK_TO', defaultValue: '',
           description: 's3-feed rollback: version already published on the windows-x86_64 feed (releases/<v>.json must exist).')
  }

  environment {
    COWORK_RELEASE_CHANNEL = 'ci'
    // PKCS#11 label of the code-signing certificate on the token (public; changes when the certificate is renewed).
    COWORK_WINDOWS_CERT_LABEL = 'te-8edd1f26-edde-4dad-a663-cee836b97319'
  }

  stages {
    stage('0 · source') {
      steps {
        script {
          checkoutReleaseBranch()
          assertTargetMode()
        }
      }
    }

    stage('1 · checks') {
      when {
        expression { return params.COWORK_RELEASE_MODE != 'rollback' }
      }
      steps {
        script { assertReleaseBranch() }
        // Same script as the macOS job and the GitLab MR job `cowork-tauri-checks`.
        sh 'bash scripts/ci/cowork-tauri-checks.sh'
      }
    }

    stage('2 · version gate') {
      // s3-feed only. No secret is bound here: GET windows-x86_64/latest.json + HEAD releases/<v>.json on the public
      // feed. exit 0 = publish, exit 3 = version_already_published (build stays green, publish and smoke skip).
      when {
        expression { return params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_MODE != 'rollback' }
      }
      steps {
        script {
          assertReleaseBranch()
          def rc = sh(script: "COWORK_FIRST_RELEASE=${firstReleaseFlag()} bash scripts/ci/cowork-publish.sh --gate windows ci", returnStatus: true)
          if (rc != 0 && rc != 3) {
            error("version gate exit ${rc} (see the named error above)")
          }
          env.COWORK_PUBLISH = (rc == 0) ? '1' : '0'
          echo "COWORK_PUBLISH=${env.COWORK_PUBLISH}"
        }
      }
    }

    stage('3 · build Windows') {
      when {
        expression { return params.COWORK_RELEASE_MODE != 'rollback' }
      }
      options {
        // No lock(): the Lockable Resources plugin is not installed on this Jenkins. Timeout so a stuck build or
        // timestamp server cannot hold the executor forever.
        timeout(time: 90, unit: 'MINUTES')
      }
      steps {
        script {
          assertReleaseBranch()
          if (params.COWORK_WINDOWS_SIGN == '0') {
            sh 'bash scripts/ci/cowork-windows-build.sh --channel ci --unsigned'
          } else {
            // The token PIN, bound only here; jsign reads it as env:COWORK_WINDOWS_TOKEN_PIN, never argv.
            withCredentials([string(credentialsId: PIN_CREDENTIAL_ID, variable: 'COWORK_WINDOWS_TOKEN_PIN')]) {
              sh 'bash scripts/ci/cowork-windows-build.sh --channel ci'
            }
          }
        }
        archiveArtifacts artifacts: 'out/*-x64-setup.exe, out/*-x64-setup.exe.manifest.json', fingerprint: true
      }
      post {
        always {
          sh 'bash scripts/ci/cowork-windows-build.sh --cleanup'
        }
      }
    }

    stage('4 · App Center') {
      // The signed installer (stage 3) goes to the company App Center. NO credential here: the base URL and OsId are
      // job parameters, the AppId is fixed; the upload link is pre-signed by the App Center itself. Dry-run = the plan
      // only. An unsigned build check never gets here.
      when {
        expression { return params.COWORK_RELEASE_TARGET == 'appcenter' && params.COWORK_WINDOWS_SIGN != '0' }
      }
      steps {
        script {
          assertReleaseBranch()
          def appCenterEnv = [
            'COWORK_APPCENTER_ARTIFACT=windows',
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
        archiveArtifacts artifacts: 'out/appcenter-evidence.json, out/*-x64-setup.exe', allowEmptyArchive: true
      }
    }

    stage('4 · kiểm khô (dry-run)') {
      // s3-feed dry-run: same checks as the publish with --verify-only + feed-upload.sh --plan. No credential, no upload.
      when {
        expression {
          return params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_DRY_RUN == '1' &&
                 params.COWORK_RELEASE_MODE != 'rollback' && params.COWORK_WINDOWS_SIGN != '0'
        }
      }
      steps {
        script { assertReleaseBranch() }
        sh "COWORK_FIRST_RELEASE=${firstReleaseFlag()} bash scripts/ci/cowork-publish.sh --dry-run windows ci"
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
                 (params.COWORK_RELEASE_MODE == 'rollback' ||
                  (env.COWORK_PUBLISH == '1' && params.COWORK_WINDOWS_SIGN != '0'))
        }
      }
      environment {
        // S3 FPT Cloud rejects the new default checksums (XAmzContentSHA256Mismatch, guide §2.2).
        AWS_REQUEST_CHECKSUM_CALCULATION = 'when_required'
        AWS_RESPONSE_CHECKSUM_VALIDATION = 'when_required'
        // Same non-prod feed bucket as the macOS ci job (ITBU-12996). Not secrets; this stage only.
        COWORK_FEED_S3_ENDPOINT = 'https://s3-han02.fptcloud.com'
        COWORK_RELEASE_BUCKET = 'agentos-cowork-releases-nonprod'
      }
      steps {
        script { assertReleaseBranch() }
        // Tools checked BEFORE any secret exists in the environment.
        sh 'bash scripts/ci/cowork-tools.sh'
        script {
          if (params.COWORK_RELEASE_MODE != 'rollback') {
            // This stage starts a fresh shell; restore the job-owned toolchain PATH before npm ci.
            sh '. scripts/ci/cowork-env.sh && cd apps/cowork && npm ci --no-audit --no-fund --ignore-scripts'
          }
          def starters = currentBuild.getBuildCauses('hudson.model.Cause$UserIdCause')
          if (starters) {
            env.COWORK_TRIGGERED_BY = starters[0].userId ?: starters[0].userName
          }
          // Same credentials as the macOS ci job (one ci updater key for every platform), bound only here:
          //   cowork-s3-release-nonprod (Username with password -> AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY),
          //   cowork-updater-key-ci + cowork-updater-key-password-ci (Secret text, not rollback).
          def creds = [
            usernamePassword(credentialsId: 'cowork-s3-release-nonprod',
                             usernameVariable: 'AWS_ACCESS_KEY_ID', passwordVariable: 'AWS_SECRET_ACCESS_KEY'),
          ]
          if (params.COWORK_RELEASE_MODE != 'rollback') {
            creds << string(credentialsId: 'cowork-updater-key-ci', variable: 'TAURI_SIGNING_PRIVATE_KEY')
            creds << string(credentialsId: 'cowork-updater-key-password-ci', variable: 'TAURI_SIGNING_PRIVATE_KEY_PASSWORD')
          }
          withCredentials(creds) {
            sh "COWORK_FIRST_RELEASE=${firstReleaseFlag()} bash scripts/ci/cowork-publish.sh windows ci"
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
      // Public feed only: windows-x86_64/latest.json, installer SHA-256, minisign -V, PUT refused.
      when {
        expression {
          return params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_DRY_RUN != '1' &&
                 (params.COWORK_RELEASE_MODE == 'rollback' ||
                  (env.COWORK_PUBLISH == '1' && params.COWORK_WINDOWS_SIGN != '0'))
        }
      }
      steps {
        sh 'bash scripts/ci/cowork-tools.sh'
        script {
          try {
            sh 'bash scripts/ci/cowork-publish.sh --smoke windows ci'
          } finally {
            archiveArtifacts artifacts: 'out/release-evidence.json', allowEmptyArchive: true
          }
        }
      }
    }
  }
}
