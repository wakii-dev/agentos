// RAI Cowork desktop — release pipeline, channel prod, macOS (Apple Silicon).
// Spec: docs/specs/cowork-release-pipeline.html (R-16, R-18, §Design 21-22) · GitLab #1960 · ADR 0109
//
// Pipeline from SCM, release branch chosen per run (default `main`, B 2026-12-01), "Build with Parameters" only; no trigger. Pressing Build with
// COWORK_RELEASE_DRY_RUN=0 IS the release: there is no second approval step (waiver by B, 2026-11-25, ADR 0109).
//
// COWORK_RELEASE_TARGET: `s3-feed` (default) publishes the prod update feed (the Portal download card and the app's
// self-update read it); `appcenter` uploads the zip to the App Center instead. The channel, the AppId, the feed
// bucket and the credential ids are fixed HERE, not parameters: this job can only ship the prod build to prod.
// Secrets: the build stage sees only the keychain password (and the notary key when notarizing); the prod updater
// key and the prod S3 key exist only inside withCredentials in the publish stage, after the version gate.
// Never `set -x` here; the scripts never echo a credential value.

def MACOS_AGENT = 'MacStudio-iOS-Agent'

// The prod feed bucket on S3 (spec OQ-33, ITBU-13018). Not secrets. An empty value stops a real publish with
// feed_s3_unset before any credential is bound.
def PROD_FEED_S3_ENDPOINT = 'https://s3-han02.fptcloud.com'
def PROD_FEED_BUCKET = 'agentos-cowork-releases-prod'

// 1 = the prod feed is EMPTY: publish its first release. A rehearsal writes nothing, so it only reports it.
def firstReleaseFlag() {
  return (params.COWORK_FIRST_RELEASE == '1' || params.COWORK_RELEASE_DRY_RUN != '0') ? '1' : '0'
}

// The branch this run builds and ships (parameter COWORK_RELEASE_BRANCH, default `main`, B 2026-12-01). Any branch can
// be chosen: its scripts run with this job's secrets, so only people trusted with those may have Build rights.
def releaseBranch() {
  def b = (params.COWORK_RELEASE_BRANCH ?: '').trim() ?: 'main'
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
  echo("release source: ${b} @ ${commit}" + (b == 'main' ? '' : ' (NOT the default branch main)'))
}

def assertReleaseBranch() {
  if (env.COWORK_SOURCE_BRANCH != releaseBranch()) {
    error("release_branch_not_checked_out: wanted ${releaseBranch()}, workspace holds ${env.COWORK_SOURCE_BRANCH ?: '<nothing>'}")
  }
  // The job must be the one made for THIS file: a job whose Script Path points at the other channel's file would
  // ship that channel under the wrong name (job MacOS-cowork-release-prod ran the ci file on 2026-12-01).
  if (!(env.JOB_NAME ?: '').endsWith('cowork-release-prod')) {
    error("release_job_mismatch: JOB_NAME=${env.JOB_NAME ?: '<unset>'} but this file ships the prod channel; check the job's Script Path")
  }
  // The Windows job's name ends the same way (Windows-cowork-release-prod) but has its own file (#2462 T-9).
  if ((env.JOB_NAME ?: '').endsWith('Windows-cowork-release-prod')) {
    error("release_job_mismatch: JOB_NAME=${env.JOB_NAME} is the Windows job; its Script Path is infra/jenkins/cowork-release-prod-windows.Jenkinsfile")
  }
}

pipeline {
  agent { label MACOS_AGENT }

  options {
    // One release at a time; a new build queues (never cut an upload in half).
    disableConcurrentBuilds()
    buildDiscarder(logRotator(daysToKeepStr: '90', artifactDaysToKeepStr: '90'))
  }

  parameters {
    string(name: 'COWORK_RELEASE_BRANCH', defaultValue: 'main',
           description: 'Branch to build and ship (default `main`). The pipeline steps come from the branch set in the job; the sources and scripts come from this one.')
    string(name: 'COWORK_RELEASE_DRY_RUN', defaultValue: '1',
           description: '1 (default) = checks and build for real, the target only prints its plan, nothing uploaded. Set 0 on purpose to RELEASE TO PRODUCTION.')
    choice(name: 'COWORK_RELEASE_TARGET', choices: ['s3-feed', 'appcenter'],
           description: 's3-feed (default) = prod update feed (Portal download card + self-update). appcenter = zip to the App Center.')
    choice(name: 'COWORK_RELEASE_MODE', choices: ['publish', 'rollback'],
           description: 's3-feed only. rollback = point latest.json back to COWORK_ROLLBACK_TO (by hand).')
    string(name: 'COWORK_ROLLBACK_TO', defaultValue: '',
           description: 'rollback: version already published on the prod feed.')
    string(name: 'COWORK_FIRST_RELEASE', defaultValue: '0',
           description: '1 = the prod feed is EMPTY (no latest.json yet). Check it really is empty before a real run.')
    string(name: 'COWORK_APPCENTER_URL', defaultValue: 'http://app-center-be.lc.frt.local',
           description: 'Base URL of the App Center (http:// or https://). Default shared with the ci job (B 2026-11-25, exception to P7).')
    string(name: 'COWORK_APPCENTER_OS_ID', defaultValue: '3a2519ba-72a9-fc3e-a3b9-4afb5b4dc62f',
           description: 'OsId of macOS in the App Center.')
    string(name: 'COWORK_RELEASE_NOTES', defaultValue: '',
           description: 'Release notes. Empty = "RAI Cowork <version> (<commit>)".')
    string(name: 'COWORK_APPCENTER_FORCE', defaultValue: '1',
           description: '1 (default, B 2026-11-25) = force update (IsForce, popup and header on); 0 = optional update.')
    string(name: 'COWORK_UNLOCK_KEYCHAIN', defaultValue: '1',
           description: '1 = bind credential cowork-build-keychain and unlock the signing keychain first. 0 = it is already open.')
    string(name: 'COWORK_APPLE_NOTARIZE', defaultValue: '0',
           description: '1 = notarize + staple with credential cowork-apple-notary-api. 0 = Developer ID signed only (macOS warns users when they open it). Set the default to 1 once Apple accepts the key.')
  }

  environment {
    APPLE_TEAM_ID = '44KB27KZ38'
  }

  stages {
    stage('0 · source') {
      steps {
        script { checkoutReleaseBranch() }
      }
    }

    stage('1 · checks') {
      steps {
        script {
          assertReleaseBranch()
          // Bad parameters stop here, not after the long build. Jenkins registers new parameters only after a run.
          if (!(params.COWORK_RELEASE_TARGET in ['s3-feed', 'appcenter'])) {
            error('release_target_unset: the job parameters are not registered yet (first run after a change); build again')
          }
          if (params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_DRY_RUN == '0' &&
              (!PROD_FEED_S3_ENDPOINT || !PROD_FEED_BUCKET)) {
            error('feed_s3_unset: PROD_FEED_S3_ENDPOINT / PROD_FEED_BUCKET are empty in this Jenkinsfile (ITBU-13021)')
          }
          if (params.COWORK_RELEASE_MODE == 'rollback' && !((params.COWORK_ROLLBACK_TO ?: '') ==~ /\d+\.\d+\.\d+/)) {
            error('rollback_target_missing: COWORK_ROLLBACK_TO must be a published MAJOR.MINOR.PATCH')
          }
          if (params.COWORK_RELEASE_TARGET == 'appcenter' && params.COWORK_RELEASE_MODE != 'publish') {
            error('appcenter_mode_unsupported: rollback needs COWORK_RELEASE_TARGET=s3-feed')
          }
          if (params.COWORK_RELEASE_TARGET == 'appcenter' && !((params.COWORK_APPCENTER_URL ?: '') ==~ /https?:\/\/\S+/)) {
            error('appcenter_url_unset: COWORK_APPCENTER_URL must be the http(s) base URL of the App Center')
          }
          if (params.COWORK_RELEASE_TARGET == 'appcenter' && !(params.COWORK_APPCENTER_FORCE in ['0', '1'])) {
            error('appcenter_version_invalid: COWORK_APPCENTER_FORCE must be 0 or 1')
          }
        }
        sh 'bash scripts/ci/cowork-tauri-checks.sh'
      }
    }

    stage('2 · version gate') {
      // No secret: public prod feed only. exit 0 = publish, 3 = version_already_published (publish and smoke skip).
      when {
        expression { return params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_MODE != 'rollback' }
      }
      steps {
        script {
          def rc = sh(script: "COWORK_FIRST_RELEASE=${firstReleaseFlag()} bash scripts/ci/cowork-publish.sh --gate macos prod", returnStatus: true)
          if (rc != 0 && rc != 3) {
            error("version gate exit ${rc} (see the named error above)")
          }
          env.COWORK_PUBLISH = (rc == 0) ? '1' : '0'
        }
      }
    }

    stage('3 · build macOS') {
      when {
        expression { return params.COWORK_RELEASE_MODE != 'rollback' }
      }
      options {
        timeout(time: 60, unit: 'MINUTES')
      }
      environment {
        APPLE_SIGNING_IDENTITY = 'Developer ID Application: FPT DIGITAL RETAIL JOINT STOCK COMPANY (44KB27KZ38)'
        // Identifiers, not secrets (B 2026-11-25), this stage only. The key is the Secret file cowork-apple-notary-api.
        APPLE_API_KEY = 'DOVRL3UZSEBW'
        APPLE_API_ISSUER = 'e7575943-04c9-4aa7-9d5c-cfb419a76990'
      }
      steps {
        script {
          assertReleaseBranch()
          def runBuild = {
            if (params.COWORK_APPLE_NOTARIZE == '1') {
              withCredentials([file(credentialsId: 'cowork-apple-notary-api', variable: 'APPLE_API_KEY_PATH')]) {
                sh 'bash scripts/ci/cowork-macos-build.sh --channel prod'
              }
            } else {
              sh 'bash scripts/ci/cowork-macos-build.sh --channel prod --unnotarized'
            }
          }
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
      when {
        expression { return params.COWORK_RELEASE_TARGET == 'appcenter' }
      }
      steps {
        script {
          assertReleaseBranch()
          def appCenterEnv = [
            "COWORK_APPCENTER_URL=${params.COWORK_APPCENTER_URL}",
            'COWORK_APPCENTER_APP_ID=3a2519c8-1eee-63f2-8889-cfd0dbfcae89',
            // #2828: the same file is also registered for the ICT app of this channel (fixed, not a parameter).
            'COWORK_APPCENTER_EXTRA_APP_IDS=3a256611-d787-d4ba-27d0-0e38b1381363',
            "COWORK_APPCENTER_OS_ID=${params.COWORK_APPCENTER_OS_ID}",
            "COWORK_RELEASE_NOTES=${params.COWORK_RELEASE_NOTES}",
            "COWORK_APPCENTER_FORCE=${params.COWORK_APPCENTER_FORCE}",
          ]
          withEnv(appCenterEnv) {
            // Anything but an explicit 0 stays a plan.
            if (params.COWORK_RELEASE_DRY_RUN == '0') {
              sh 'bash scripts/ci/cowork-appcenter.sh'
            } else {
              sh 'bash scripts/ci/cowork-appcenter.sh --plan'
            }
          }
        }
        archiveArtifacts artifacts: 'out/appcenter-evidence.json', allowEmptyArchive: true
      }
    }

    stage('4 · kiểm khô (dry-run)') {
      // Anything but an explicit 0: --verify-only + feed-upload --plan. No credential, no upload.
      when {
        expression { return params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_DRY_RUN != '0' }
      }
      steps {
        script { assertReleaseBranch() }
        sh "COWORK_FIRST_RELEASE=${firstReleaseFlag()} bash scripts/ci/cowork-publish.sh --dry-run macos prod"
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
          return params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_DRY_RUN == '0' &&
                 (params.COWORK_RELEASE_MODE == 'rollback' || env.COWORK_PUBLISH == '1')
        }
      }
      environment {
        // S3 FPT Cloud rejects the new default checksums (XAmzContentSHA256Mismatch, guide §2.2).
        AWS_REQUEST_CHECKSUM_CALCULATION = 'when_required'
        AWS_RESPONSE_CHECKSUM_VALIDATION = 'when_required'
      }
      steps {
        script {
          assertReleaseBranch()
          if (!PROD_FEED_S3_ENDPOINT || !PROD_FEED_BUCKET) {
            error('feed_s3_unset: PROD_FEED_S3_ENDPOINT / PROD_FEED_BUCKET are empty in this Jenkinsfile (ITBU-13021)')
          }
        }
        // Tools checked BEFORE any secret exists in the environment.
        sh 'bash scripts/ci/cowork-tools.sh'
        script {
          if (params.COWORK_RELEASE_MODE != 'rollback') {
            sh '. scripts/ci/cowork-env.sh && cd apps/cowork && npm ci --no-audit --no-fund --ignore-scripts'
          }
          def starters = currentBuild.getBuildCauses('hudson.model.Cause$UserIdCause')
          if (starters) {
            env.COWORK_TRIGGERED_BY = starters[0].userId ?: starters[0].userName
          }
          def creds = [
            usernamePassword(credentialsId: 'cowork-s3-release-prod',
                             usernameVariable: 'AWS_ACCESS_KEY_ID', passwordVariable: 'AWS_SECRET_ACCESS_KEY'),
          ]
          if (params.COWORK_RELEASE_MODE != 'rollback') {
            // Rollback re-points latest.json to an already signed release: no updater key.
            creds << string(credentialsId: 'cowork-updater-key-prod', variable: 'TAURI_SIGNING_PRIVATE_KEY')
            creds << string(credentialsId: 'cowork-updater-key-password-prod', variable: 'TAURI_SIGNING_PRIVATE_KEY_PASSWORD')
          }
          withEnv(["COWORK_FEED_S3_ENDPOINT=${PROD_FEED_S3_ENDPOINT}", "COWORK_RELEASE_BUCKET=${PROD_FEED_BUCKET}"]) {
            withCredentials(creds) {
              sh "COWORK_FIRST_RELEASE=${firstReleaseFlag()} bash scripts/ci/cowork-publish.sh macos prod"
            }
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
      when {
        expression {
          return params.COWORK_RELEASE_TARGET == 's3-feed' && params.COWORK_RELEASE_DRY_RUN == '0' &&
                 (params.COWORK_RELEASE_MODE == 'rollback' || env.COWORK_PUBLISH == '1')
        }
      }
      steps {
        sh 'bash scripts/ci/cowork-tools.sh'
        script {
          try {
            sh 'bash scripts/ci/cowork-publish.sh --smoke macos prod'
          } finally {
            archiveArtifacts artifacts: 'out/release-evidence.json', allowEmptyArchive: true
          }
        }
      }
    }
  }
}
