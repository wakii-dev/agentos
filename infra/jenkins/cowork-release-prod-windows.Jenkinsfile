// RAI Cowork — Windows (x86_64) installer, channel prod, distributed through the company App Center.
// Spec: docs/specs/cowork-app-builds.html (R-6, T-5, T-9, §Design 7, 7b) · GitLab #2462 · IT ITBU-13154.
// Template: infra/jenkins/cowork-release-prod-ios.Jenkinsfile (same stages, same App Center stage); the macOS jobs are
// not changed by this file.
//
// Job `Windows-cowork-release-prod` (folder AgentOS), Pipeline from SCM (the branch set in the job), release branch chosen per run
// (default `main`), triggered by "Build with Parameters" like the other Cowork jobs; no GitLab webhook.
// B 2026-12-07: App Center only, like iOS; no S3 feed, no updater key, no version gate (App Center keys a version by
// VersionCode = BUILD_NUMBER). Only an Authenticode-signed installer is uploaded. The pipeline never bumps, commits
// or pushes.
//
// No Windows agent: every stage runs on MacStudio-iOS-Agent, one workspace. Stage 2 cross-builds with cargo-xwin and
// signs with the SafeNet USB token plugged into that Mac (PKCS#11, jsign); scripts/ci/cowork-windows-build.sh names
// the install command when a tool is missing.
// Secrets: stage 2 binds only the token PIN (credential cowork-windows-token-pin-prod, Secret text). Stage 3 (App
// Center) binds none. A wrong PIN locks the token: the build script tries it at most once per run — never re-run
// blindly after a PIN error. Never `set -x` here; the scripts never echo a credential value.

def MACOS_AGENT = 'MacStudio-iOS-Agent'
// One token, one PIN, but one credential per channel like macOS (B 2026-12-08, ITBU-13214): the prod job binds
// cowork-windows-token-pin-prod, the ci job cowork-windows-token-pin-ci; both hold the same PIN.
def PIN_CREDENTIAL_ID = 'cowork-windows-token-pin-prod'

// The branch this run builds (parameter COWORK_RELEASE_BRANCH, default `main`). Its scripts run with the token PIN,
// so only people trusted with it may have Build rights.
def releaseBranch() {
  def b = (params.COWORK_RELEASE_BRANCH ?: '').trim() ?: 'main'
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
  echo("release source: ${b} @ ${commit}" + (b == 'main' ? '' : ' (NOT the default branch main)'))
}

def assertReleaseBranch() {
  if (env.COWORK_SOURCE_BRANCH != releaseBranch()) {
    error("release_branch_not_checked_out: wanted ${releaseBranch()}, workspace holds ${env.COWORK_SOURCE_BRANCH ?: '<nothing>'}")
  }
  // The job must be the one made for THIS file (the macOS prod file refuses this job's name, and this one the others).
  if (!(env.JOB_NAME ?: '').endsWith('Windows-cowork-release-prod')) {
    error("release_job_mismatch: JOB_NAME=${env.JOB_NAME ?: '<unset>'} but this file ships the Windows prod build; check the job's Script Path")
  }
}

pipeline {
  agent { label MACOS_AGENT }

  options {
    // One build at a time: the token is used by one run only.
    disableConcurrentBuilds()
    buildDiscarder(logRotator(daysToKeepStr: '30', artifactDaysToKeepStr: '30'))
  }

  parameters {
    string(name: 'COWORK_RELEASE_BRANCH', defaultValue: 'main',
           description: 'Branch to build and ship (default `main`). The pipeline steps come from the branch set in the job; the sources and scripts come from this one.')
    string(name: 'COWORK_RELEASE_DRY_RUN', defaultValue: '1',
           description: '1 (default until the first verified release) = stages 1-2 for real (signed installer archived); stage 3 is only a plan (cowork-appcenter.sh --plan), nothing uploaded. Set 0 on purpose to upload.')
    string(name: 'COWORK_WINDOWS_SIGN', defaultValue: '1',
           description: '1 = Authenticode-sign with the SafeNet token (credential cowork-windows-token-pin-prod). 0 = build check only, UNSIGNED: archived, never sent to App Center (stage 3 skips).')
    string(name: 'COWORK_APPCENTER_URL', defaultValue: 'http://app-center-be.lc.frt.local',
           description: 'Base URL of the App Center (http:// or https://), same as the mobile job (B 2026-11-25, exception to P7).')
    string(name: 'COWORK_APPCENTER_OS_ID', defaultValue: '3a0c6032-11d0-91ac-5649-a15ea6c61b05',
           description: 'OsId of Windows in the App Center (B 2026-12-07).')
    string(name: 'COWORK_RELEASE_NOTES', defaultValue: '',
           description: 'Release notes. Empty = "RAI Cowork <version> (<commit>)".')
    string(name: 'COWORK_APPCENTER_FORCE', defaultValue: '1',
           description: '1 (default, internal app: #3373) = force update (IsForce); 0 = optional update.')
  }

  environment {
    COWORK_RELEASE_CHANNEL = 'prod'
    // PKCS#11 label of the code-signing certificate on the token (public; changes when the certificate is renewed).
    COWORK_WINDOWS_CERT_LABEL = 'te-8edd1f26-edde-4dad-a663-cee836b97319'
  }

  stages {
    stage('0 · source') {
      steps {
        script { checkoutReleaseBranch() }
      }
    }

    stage('1 · checks') {
      steps {
        script { assertReleaseBranch() }
        // Same script as the macOS job and the GitLab MR job `cowork-tauri-checks`.
        sh 'bash scripts/ci/cowork-tauri-checks.sh'
      }
    }

    stage('2 · build Windows') {
      options {
        // No lock(): the Lockable Resources plugin is not installed on this Jenkins. Timeout so a stuck build or
        // timestamp server cannot hold the executor forever.
        timeout(time: 90, unit: 'MINUTES')
      }
      steps {
        script {
          assertReleaseBranch()
          if (params.COWORK_WINDOWS_SIGN == '0') {
            sh 'bash scripts/ci/cowork-windows-build.sh --channel prod --unsigned'
          } else {
            // The job's only secret, bound only here; jsign reads it as env:COWORK_WINDOWS_TOKEN_PIN, never argv.
            withCredentials([string(credentialsId: PIN_CREDENTIAL_ID, variable: 'COWORK_WINDOWS_TOKEN_PIN')]) {
              sh 'bash scripts/ci/cowork-windows-build.sh --channel prod'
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

    stage('3 · App Center') {
      // The signed installer (stage 2) goes to the company App Center. NO credential here: the base URL and OsId are
      // job parameters, the AppId is fixed; the upload link is pre-signed by the App Center itself. Dry-run = the plan
      // only. An unsigned build check never gets here.
      when {
        expression { return params.COWORK_WINDOWS_SIGN != '0' }
      }
      steps {
        script {
          assertReleaseBranch()
          def appCenterEnv = [
            'COWORK_APPCENTER_ARTIFACT=windows',
            "COWORK_APPCENTER_URL=${params.COWORK_APPCENTER_URL}",
            // Fixed, not a parameter (R-20a): the prod build can only go to the prod app.
            'COWORK_APPCENTER_APP_ID=3a2519c8-1eee-63f2-8889-cfd0dbfcae89',
            // #2828: the same file is also registered for the ICT app of this channel (fixed, not a parameter).
            'COWORK_APPCENTER_EXTRA_APP_IDS=3a256611-d787-d4ba-27d0-0e38b1381363',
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
  }
}
