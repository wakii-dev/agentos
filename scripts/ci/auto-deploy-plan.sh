#!/usr/bin/env bash
# Scheduled dev EKS deploy, plan step (spec auto-deploy-eks, #2679). Runs in `auto-deploy-plan`,
# a job WITHOUT an environment, so it never shows up as a dev-eks deployment itself.
# Asks scripts/ci/auto_deploy_gate.py and writes the child pipeline `auto-deploy-run` triggers:
#   build → one job `auto-deploy-eks` extending .deploy-eks-base (same path as manual deploy-eks);
#   skip  → one no-op job, no environment (no deployment recorded, watcher stays quiet).
# A gate error fails this job: no silent build, no silent skip.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT="${1:-auto-deploy-child.yml}"

verdict="$(python3 "$REPO_ROOT/scripts/ci/auto_deploy_gate.py")" || {
  printf '\033[1;31m ✗\033[0m auto-deploy gate failed (see above) — not deploying\n' >&2; exit 1; }

case "$verdict" in
  build)
    cat >"$OUT" <<'YAML'
include:
  - local: .gitlab/ci/deploy-eks-base.yml
auto-deploy-eks:
  extends: .deploy-eks-base
YAML
    ;;
  skip)
    cat >"$OUT" <<'YAML'
auto-deploy-skip:
  stage: deploy
  tags: [agentos]
  image: python:3.12-bookworm
  variables:
    GIT_STRATEGY: none
  script:
    - echo "nothing to deploy this round (see auto-deploy-plan)"
stages: [deploy]
YAML
    ;;
  *) printf '\033[1;31m ✗\033[0m auto-deploy gate printed %q, expected build|skip\n' "$verdict" >&2; exit 1 ;;
esac
echo "auto-deploy plan: $verdict → $OUT"
