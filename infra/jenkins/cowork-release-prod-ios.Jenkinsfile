// RAI Cowork — iOS build, channel prod, distributed through the company App Center (Enterprise In-House).
// Spec: docs/specs/cowork-release-pipeline.html (R-19, R-20, §Design 23, 24) · GitLab #2710 (split from #2462 T-3).
//
// Job `cowork-release-prod-ios`, Pipeline from SCM (branch `main`), release branch chosen per run (default `main`),
// triggered by "Build with Parameters" like the macOS jobs (a person, the OneClick portal or the CI account `rai`);
// no GitLab webhook. B 2026-12-03: App Center only (the prod app, AppId fixed below); no S3 feed, no updater key,
// no version gate (App Center keys a version by VersionCode = BUILD_NUMBER). The pipeline never bumps, commits or pushes.
//
// One executor: the macOS agent MacStudio-iOS-Agent (shared with the mobile team), one workspace.
// Signing (R-20): like the mobile team's jobs on this agent, `fastlane match enterprise --readonly` fetches the In-House
// certificate and the profile "match InHouse vn.frt.raicowork" from their certificates repo. Only stage 2 (build)
// binds secrets: MATCH_PASSWORD and the build keychain password (#2745); cowork-ios-build.sh hands them to
// `security unlock-keychain` and match alone (not to npm or tauri).
// Stage 3 (App Center) binds none.
// Login on iOS is not in this job's scope (B 2026-12-03): the app installs and opens, SSO comes in a follow-up.
// Never `set -x` here; the scripts never echo a credential value.

def MACOS_AGENT = 'MacStudio-iOS-Agent'
// Jenkins Secret text holding the match password of the mobile team's certificates repo (B 2026-12-03: the same
// secret the mobile job uses). IT: bind that secret under this id, or change the id here (spec OQ-37).
def MATCH_CREDENTIAL_ID = 'cowork-ios-match-password'
// Secret text: password of the agent user's build keychain (~/Library/Keychains/build.keychain-db), the same
// credential the macOS jobs use (cowork-build-keychain). The certificate is imported there, never into the login
// keychain, which locks with the user's session (#2745, iOS prod #4: errSecInternalComponent).
def KEYCHAIN_CREDENTIAL_ID = 'cowork-build-keychain'

// The branch this run builds (parameter COWORK_RELEASE_BRANCH, default `main`). Its scripts run with this job's
// signing certificate, so only people trusted with it may have Build rights.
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
  currentBuild.description = "iOS ${b} @ ${commit}"
  echo("release source: ${b} @ ${commit}" + (b == 'main' ? '' : ' (NOT the default branch main)'))
}

def assertReleaseBranch() {
  if (env.COWORK_SOURCE_BRANCH != releaseBranch()) {
    error("release_branch_not_checked_out: wanted ${releaseBranch()}, workspace holds ${env.COWORK_SOURCE_BRANCH ?: '<nothing>'}")
  }
  // The job must be the one made for THIS file (the macOS prod job ends in `cowork-release-prod`, so it is refused
  // here, and its own file refuses this job; the iOS ci file refuses it too).
  if (!(env.JOB_NAME ?: '').endsWith('cowork-release-prod-ios')) {
    error("release_job_mismatch: JOB_NAME=${env.JOB_NAME ?: '<unset>'} but this file ships the iOS prod build; check the job's Script Path")
  }
}

pipeline {
  agent { label MACOS_AGENT }

  options {
    disableConcurrentBuilds()
    buildDiscarder(logRotator(daysToKeepStr: '30', artifactDaysToKeepStr: '30'))
  }

  parameters {
    string(name: 'COWORK_RELEASE_BRANCH', defaultValue: 'main',
           description: 'Branch to build and ship (default `main`). The pipeline steps come from the branch set in the job; the sources and scripts come from this one.')
    string(name: 'COWORK_RELEASE_DRY_RUN', defaultValue: '1',
           description: '1 (default until the first verified release) = stages 1-2 for real (signed .ipa archived); stage 3 is only a plan (cowork-appcenter.sh --plan), nothing uploaded. Set 0 on purpose to upload.')
    string(name: 'COWORK_APPCENTER_URL', defaultValue: 'http://app-center-be.lc.frt.local',
           description: 'Base URL of the App Center (http:// or https://), same as the mobile job (B 2026-11-25, exception to P7).')
    string(name: 'COWORK_APPCENTER_OS_ID', defaultValue: '3a0c36d0-c221-de12-22eb-f72fd2a35742',
           description: 'OsId of iOS in the App Center (the value the mobile job uses).')
    string(name: 'COWORK_RELEASE_NOTES', defaultValue: '',
           description: 'Release notes. Empty = "RAI Cowork <version> (<commit>)".')
    string(name: 'COWORK_APPCENTER_FORCE', defaultValue: '1',
           description: '1 (default, internal app: #3373) = force update (IsForce); 0 = optional update.')
  }

  environment {
    COWORK_RELEASE_CHANNEL = 'prod'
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
        script { assertReleaseBranch() }
        // Same script as the macOS job and the GitLab MR job `cowork-tauri-checks`: fmt, clippy, test matrix,
        // then `cowork-release.sh --check-version`.
        sh 'bash scripts/ci/cowork-tauri-checks.sh'
      }
    }

    stage('2 · build iOS') {
      options {
        timeout(time: 60, unit: 'MINUTES')
      }
      steps {
        script {
          assertReleaseBranch()
          // The job's only secrets, bound only here (git read access to the match repo is the agent's own).
          withCredentials([string(credentialsId: MATCH_CREDENTIAL_ID, variable: 'MATCH_PASSWORD'),
                           string(credentialsId: KEYCHAIN_CREDENTIAL_ID, variable: 'COWORK_BUILD_KEYCHAIN_PASSWORD')]) {
            sh 'bash scripts/ci/cowork-ios-build.sh --channel prod'
          }
        }
        archiveArtifacts artifacts: 'out/*.ipa, out/ios-build-evidence.json', fingerprint: true
      }
      post {
        always {
          sh 'bash scripts/ci/cowork-ios-build.sh --cleanup'
        }
      }
    }

    stage('3 · App Center') {
      // The signed .ipa (stage 2) goes to the company App Center. NO credential here: the base URL and OsId are job
      // parameters, the AppId is fixed; the upload link is pre-signed by the App Center itself. Dry-run = the plan only.
      steps {
        script {
          assertReleaseBranch()
          def appCenterEnv = [
            'COWORK_APPCENTER_ARTIFACT=ios',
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
        archiveArtifacts artifacts: 'out/appcenter-evidence.json', allowEmptyArchive: true
      }
    }
  }
}
