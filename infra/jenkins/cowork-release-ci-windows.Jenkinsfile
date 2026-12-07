// RAI Cowork desktop — release pipeline, channel ci, WINDOWS (x86_64), cross-built on the macOS agent.
// Spec: docs/specs/cowork-app-builds.html (R-6, T-5, §Design 7) · GitLab #2462
// Template: infra/jenkins/cowork-release-ci.Jenkinsfile (job MacOS-cowork-release-ci) — same stages, same rules;
// that job is not changed. IT config (job, token, credential): request in spec §Design 7.
//
// Job `Windows-cowork-release-ci`, Pipeline from SCM, branch `ci` ONLY, triggered by "Build with Parameters" like the
// company's other jobs; NO GitLab webhook, it does not start by itself on merge. It PUBLISHES only when the version
// went up (a separate bump MR), and only an Authenticode-signed installer. The pipeline never bumps, commits or pushes.
//
// No Windows agent: every stage runs on MacStudio-iOS-Agent, in ONE workspace, one stage after the other.
// Stage 3 cross-builds with cargo-xwin (tools: scripts/ci/cowork-windows-build.sh names the install command when one
// is missing) and signs with the SafeNet USB token plugged into that Mac (PKCS#11, jsign).
// Secrets: stage 3 sees only the token PIN (cowork-windows-token-pin-ci); the updater keys and the S3 credential exist
// only inside withCredentials in stage 4 (publish), after the version gate. Stages 1-2 bind none.
// A wrong PIN locks the token: the build script tries it at most once per run — never re-run blindly after a PIN error.
// Never `set -x` here; the scripts never echo a credential value.

// The ONE list of files that make a commit a Cowork Windows build. Ant-style globs, as `changeset` expects.
// The same globs are written once more in the `when` of stage 'release' below (declarative `changeset` takes one
// literal pattern per condition); test_cowork_release_windows_jenkinsfile.py keeps the two equal.
// COWORK_TRIGGER_PATHS: apps/cowork/**/* apps/cowork-extension/**/* services/ui-v2/**/* contracts/generated/rust/**/* services/runtime/skill_types/_schemas.py scripts/cowork-release.sh scripts/cowork/**/* scripts/ci/cowork-* infra/jenkins/cowork-release-ci-windows.Jenkinsfile

// Executor: the one Mac Studio agent, shared with the mobile team and the macOS job.
def MACOS_AGENT = 'MacStudio-iOS-Agent'

def firstReleaseFlag() {
  return (params.COWORK_FIRST_RELEASE == '1' || params.COWORK_RELEASE_DRY_RUN == '1') ? '1' : '0'
}

def assertReleaseBranch() {
  def b = (env.GIT_BRANCH ?: '').replaceFirst(/^refs\/heads\//, '').replaceFirst(/^origin\//, '')
  if (b != 'ci') {
    error("release_branch_not_ci: GIT_BRANCH=${env.GIT_BRANCH ?: '<unset>'}")
  }
}

pipeline {
  agent { label MACOS_AGENT }

  options {
    // One build at a time: publish and rollback never overlap, and the token is used by one run only.
    disableConcurrentBuilds()
    buildDiscarder(logRotator(daysToKeepStr: '30', artifactDaysToKeepStr: '30'))
  }

  parameters {
    string(name: 'COWORK_RELEASE_DRY_RUN', defaultValue: '1',
           description: '1 (default until the first verified release) = stages 1–3 for real, stage 4 only --verify-only + feed-upload --plan; nothing uploaded, no updater/S3 credential. Set 0 on purpose to publish.')
    string(name: 'COWORK_FIRST_RELEASE', defaultValue: '0',
           description: '1 = the windows-x86_64 feed is EMPTY (no latest.json yet): publish its first release. Check the feed really is empty before a real run.')
    choice(name: 'COWORK_RELEASE_MODE', choices: ['publish', 'rollback'],
           description: 'publish = normal build. rollback = point windows-x86_64/latest.json back to COWORK_ROLLBACK_TO (by hand only).')
    string(name: 'COWORK_ROLLBACK_TO', defaultValue: '',
           description: 'rollback: version already published on the windows-x86_64 feed (releases/<v>.json must exist).')
    string(name: 'COWORK_WINDOWS_SIGN', defaultValue: '1',
           description: '1 = Authenticode-sign with the SafeNet token (credential cowork-windows-token-pin-ci). 0 = build check only, UNSIGNED: archived, never published (stages 4–5 skip).')
  }

  environment {
    COWORK_RELEASE_CHANNEL = 'ci'
    // PKCS#11 label of the code-signing certificate on the token (public; changes when the certificate is renewed).
    COWORK_WINDOWS_CERT_LABEL = 'te-8edd1f26-edde-4dad-a663-cee836b97319'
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
          changeset 'infra/jenkins/cowork-release-ci-windows.Jenkinsfile'
        }
      }
      stages {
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
          // No secret is bound here: GET windows-x86_64/latest.json + HEAD releases/<v>.json on the public feed.
          // exit 0 = publish, exit 3 = version_already_published (build stays green, stages 4–5 skip).
          when {
            expression { return params.COWORK_RELEASE_MODE != 'rollback' }
          }
          steps {
            script {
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
            // No lock(): the Lockable Resources plugin is not installed on this Jenkins. Timeout so a stuck
            // build or timestamp server cannot hold the executor forever.
            timeout(time: 90, unit: 'MINUTES')
          }
          steps {
            script {
              assertReleaseBranch()
              if (params.COWORK_WINDOWS_SIGN == '1') {
                // cowork-windows-token-pin-ci = Secret text; jsign reads it as env:COWORK_WINDOWS_TOKEN_PIN, never argv.
                withCredentials([string(credentialsId: 'cowork-windows-token-pin-ci', variable: 'COWORK_WINDOWS_TOKEN_PIN')]) {
                  sh 'bash scripts/ci/cowork-windows-build.sh'
                }
              } else {
                sh 'bash scripts/ci/cowork-windows-build.sh --unsigned'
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

        stage('4 · kiểm khô (dry-run)') {
          // Dry-run: same checks as stage 4 with --verify-only + feed-upload.sh --plan. No credential, no upload.
          // An unsigned build check (COWORK_WINDOWS_SIGN=0) has nothing publishable to rehearse.
          when {
            expression { return params.COWORK_RELEASE_DRY_RUN == '1' && params.COWORK_WINDOWS_SIGN == '1' }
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
              return params.COWORK_RELEASE_DRY_RUN != '1' &&
                     (params.COWORK_RELEASE_MODE == 'rollback' ||
                      (env.COWORK_PUBLISH == '1' && params.COWORK_WINDOWS_SIGN == '1'))
            }
          }
          environment {
            // S3 FPT Cloud rejects the new default checksums (XAmzContentSHA256Mismatch, guide §2.2).
            AWS_REQUEST_CHECKSUM_CALCULATION = 'when_required'
            AWS_RESPONSE_CHECKSUM_VALIDATION = 'when_required'
            // Same non-prod feed bucket as the macOS job (ITBU-12996). Not secrets; this stage only.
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
              // Same credentials as the macOS job (one ci updater key for every platform), bound only here:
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
              return params.COWORK_RELEASE_DRY_RUN != '1' &&
                     (params.COWORK_RELEASE_MODE == 'rollback' ||
                      (env.COWORK_PUBLISH == '1' && params.COWORK_WINDOWS_SIGN == '1'))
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
  }
}
