// RAI Cowork desktop — release pipeline, channel prod, macOS (Apple Silicon).
// Spec: docs/specs/cowork-release-pipeline.html (R-16, §Design 21) · GitLab #1960 · ADR 0109
//
// Pipeline from SCM, branch `ci` ONLY, "Build with Parameters" only; no trigger. Pressing Build IS the release:
// there is no second approval step (waiver by B, 2026-11-25, recorded in ADR 0109). COWORK_RELEASE_DRY_RUN=1 is the
// default, so publishing is a deliberate choice.
//
// The channel and the App Center AppId are fixed HERE, not parameters: this job can only ship the prod build to the
// prod app. Target is the App Center only; no updater key and no S3 credential is bound anywhere in this job.
// Stage 2 builds with the same script as the ci job; the only secrets are the build keychain password and, when
// notarizing, the notary key. Never `set -x` here; the scripts never echo a credential value.

def MACOS_AGENT = 'MacStudio-iOS-Agent'

def assertReleaseBranch() {
  def b = (env.GIT_BRANCH ?: '').replaceFirst(/^refs\/heads\//, '').replaceFirst(/^origin\//, '')
  if (b != 'ci') {
    error("release_branch_not_ci: GIT_BRANCH=${env.GIT_BRANCH ?: '<unset>'}")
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
    string(name: 'COWORK_RELEASE_DRY_RUN', defaultValue: '1',
           description: '1 (default) = checks and build for real, App Center only prints its plan, nothing uploaded. Set 0 on purpose to RELEASE TO PRODUCTION.')
    string(name: 'COWORK_APPCENTER_URL', defaultValue: 'http://uat-app-center-be.lc.frt.local',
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
    stage('1 · checks') {
      steps {
        script {
          assertReleaseBranch()
          // Bad parameters stop here, not after the long build (also the first run of a new job).
          if (!((params.COWORK_APPCENTER_URL ?: '') ==~ /https?:\/\/\S+/)) {
            error('appcenter_url_unset: COWORK_APPCENTER_URL must be the http(s) base URL of the App Center')
          }
          if (!(params.COWORK_APPCENTER_FORCE in ['0', '1'])) {
            error('appcenter_version_invalid: COWORK_APPCENTER_FORCE must be 0 or 1')
          }
        }
        sh 'bash scripts/ci/cowork-tauri-checks.sh'
      }
    }

    stage('2 · build macOS') {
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

    stage('3 · App Center') {
      steps {
        script {
          assertReleaseBranch()
          def appCenterEnv = [
            "COWORK_APPCENTER_URL=${params.COWORK_APPCENTER_URL}",
            'COWORK_APPCENTER_APP_ID=3a2519c8-1eee-63f2-8889-cfd0dbfcae89',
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
  }
}
