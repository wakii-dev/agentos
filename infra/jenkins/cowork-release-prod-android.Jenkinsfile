// RAI Cowork — Android build, channel prod, distributed through the company App Center (universal .apk, signed release).
// Spec: docs/specs/cowork-release-pipeline.html (R-21, §Design 25) · GitLab #2748.
//
// Job `cowork-release-prod-android`, Pipeline from SCM (branch `main`), release branch chosen per run (default `main`),
// triggered by "Build with Parameters" like the macOS and iOS jobs (a person, the OneClick portal or the CI account
// `rai`); no GitLab webhook. B 2026-12-05: App Center only, package vn.frt.raicowork (AppId fixed below); no S3 feed, no updater key,
// no version gate (App Center keys a version by VersionCode = BUILD_NUMBER = versionCode). The pipeline never bumps,
// commits or pushes.
//
// One executor: the macOS agent MacStudio-Android-Agent (shared with the mobile team), one workspace.
// Signing (R-21c): RAI Cowork's own release keystore (PKCS12, alias raicowork), one for both channels, like the RSA
// apps' single signingConfig but held in Jenkins credentials, never in the repo. Only stage 2 (build) binds secrets:
// the keystore file and its password; cowork-android-build.sh hands them to apksigner alone (not to npm, tauri or
// Gradle) and removes its copy of the keystore. Stage 3 (App Center) binds none.
// Login on Android is only checked in this round (OQ-41). Never `set -x` here; the scripts never echo a credential.

def ANDROID_AGENT = 'MacStudio-Android-Agent'
// Secret file: the release keystore (spec OQ-39, T-26: IT loads it under this id).
def KEYSTORE_CREDENTIAL_ID = 'cowork-android-keystore'
// Secret text: the keystore (and key) password.
def KEYSTORE_PASSWORD_CREDENTIAL_ID = 'cowork-android-keystore-password'

// The branch this run builds (parameter COWORK_RELEASE_BRANCH, default `main`). Its scripts run with this job's
// signing keystore, so only people trusted with it may have Build rights.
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
  currentBuild.description = "Android ${b} @ ${commit}"
  echo("release source: ${b} @ ${commit}" + (b == 'main' ? '' : ' (NOT the default branch main)'))
}

def assertReleaseBranch() {
  if (env.COWORK_SOURCE_BRANCH != releaseBranch()) {
    error("release_branch_not_checked_out: wanted ${releaseBranch()}, workspace holds ${env.COWORK_SOURCE_BRANCH ?: '<nothing>'}")
  }
  // The job must be the one made for THIS file (the macOS prod job ends in `cowork-release-prod`, the iOS one in
  // `-ios`: both refused here, and their files refuse this job).
  if (!(env.JOB_NAME ?: '').endsWith('cowork-release-prod-android')) {
    error("release_job_mismatch: JOB_NAME=${env.JOB_NAME ?: '<unset>'} but this file ships the Android prod build; check the job's Script Path")
  }
}

pipeline {
  agent { label ANDROID_AGENT }

  options {
    disableConcurrentBuilds()
    buildDiscarder(logRotator(daysToKeepStr: '30', artifactDaysToKeepStr: '30'))
  }

  parameters {
    string(name: 'COWORK_RELEASE_BRANCH', defaultValue: 'main',
           description: 'Branch to build and ship (default `main`). The pipeline steps come from the branch set in the job; the sources and scripts come from this one.')
    string(name: 'COWORK_RELEASE_DRY_RUN', defaultValue: '1',
           description: '1 (default until the first verified release) = stages 1-2 for real (signed .apk archived); stage 3 is only a plan (cowork-appcenter.sh --plan), nothing uploaded. Set 0 on purpose to upload.')
    string(name: 'COWORK_APPCENTER_URL', defaultValue: 'http://app-center-be.lc.frt.local',
           description: 'Base URL of the App Center (http:// or https://), same as the mobile and iOS jobs (B 2026-11-25, exception to P7).')
    string(name: 'COWORK_APPCENTER_OS_ID', defaultValue: '3a0c36d0-9413-c9a4-1937-7d3ae77cf7c6',
           description: 'OsId of Android in the App Center (R-21e).')
    string(name: 'COWORK_RELEASE_NOTES', defaultValue: '',
           description: 'Release notes. Empty = "RAI Cowork <version> (<commit>)".')
    string(name: 'COWORK_APPCENTER_FORCE', defaultValue: '1',
           description: '1 (default, internal app: #3373) = force update (IsForce); 0 = optional update.')
  }

  environment {
    COWORK_RELEASE_CHANNEL = 'prod'
    // SHA-256 of the release keystore's certificate (public, not a secret): the build stops when the .apk is signed
    // by anything else (R-21d).
    COWORK_ANDROID_CERT_SHA256 = '9a30d83556c28ddbaccc45020b5b054348f9701f0b7f2407fd9ee695068c41c9'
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
        // Same script as the macOS / iOS jobs and the GitLab MR job `cowork-tauri-checks`: fmt, clippy, test matrix,
        // then `cowork-release.sh --check-version`.
        sh 'bash scripts/ci/cowork-tauri-checks.sh'
      }
    }

    stage('2 · build Android') {
      options {
        timeout(time: 60, unit: 'MINUTES')
      }
      steps {
        script {
          assertReleaseBranch()
          // The job's only secrets, bound only here.
          withCredentials([file(credentialsId: KEYSTORE_CREDENTIAL_ID, variable: 'COWORK_ANDROID_KEYSTORE'),
                           string(credentialsId: KEYSTORE_PASSWORD_CREDENTIAL_ID, variable: 'COWORK_ANDROID_KEYSTORE_PASSWORD')]) {
            withEnv(["COWORK_RELEASE_DRY_RUN=${params.COWORK_RELEASE_DRY_RUN}"]) {
              sh 'bash scripts/ci/cowork-android-build.sh --channel prod'
            }
          }
        }
        archiveArtifacts artifacts: 'out/*.apk, out/android-build-evidence.json', fingerprint: true
      }
      post {
        always {
          sh 'bash scripts/ci/cowork-android-build.sh --cleanup'
        }
      }
    }

    stage('3 · App Center') {
      // The signed .apk (stage 2) goes to the company App Center. NO credential here: the base URL and OsId are job
      // parameters, the AppId is fixed; the upload link is pre-signed by the App Center itself. Dry-run = the plan only.
      steps {
        script {
          assertReleaseBranch()
          def appCenterEnv = [
            'COWORK_APPCENTER_ARTIFACT=android',
            "COWORK_APPCENTER_URL=${params.COWORK_APPCENTER_URL}",
            // Fixed, not a parameter (R-21a): the prod build can only go to the prod app.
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
        archiveArtifacts artifacts: 'out/appcenter-evidence.json', allowEmptyArchive: true
      }
    }
  }
}
