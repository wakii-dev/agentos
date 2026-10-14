#!/usr/bin/env bash
# Deterministic source/render regression for the local PostgreSQL bootstrap.
# This command renders only; it never contacts or mutates a Kubernetes cluster.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_SCRIPT="$ROOT/infra/helm/bootstrap/install-all.sh"
VALUES="$ROOT/infra/helm/bootstrap/values/postgres.values.yaml"
CHART_VERSION="18.6.6"

command -v helm >/dev/null 2>&1 || {
  echo "FAIL: helm is required for the PostgreSQL bootstrap render regression" >&2
  exit 1
}

grep -Fq "POSTGRES_CHART_VERSION=\"$CHART_VERSION\"" "$INSTALL_SCRIPT" || {
  echo "FAIL: install-all.sh does not pin PostgreSQL chart $CHART_VERSION" >&2
  exit 1
}
grep -Fq -- "--version \"\$POSTGRES_CHART_VERSION\"" "$INSTALL_SCRIPT" || {
  echo "FAIL: the PostgreSQL Helm invocation does not consume its version pin" >&2
  exit 1
}
grep -Fq 'allowInsecureImages: true' "$VALUES" || {
  echo "FAIL: custom pgvector image opt-in is missing" >&2
  exit 1
}

rendered="$(mktemp)"
trap 'rm -f "$rendered"' EXIT
helm template postgres bitnami/postgresql \
  --version "$CHART_VERSION" \
  --namespace ho-agentops-infra \
  --values "$VALUES" \
  --show-only templates/primary/svc.yaml >"$rendered"

grep -Fq 'name: postgres-postgresql' "$rendered" || {
  echo "FAIL: rendered primary Service name changed" >&2
  exit 1
}
grep -Fq 'helm.sh/chart: postgresql-18.6.6' "$rendered" || {
  echo "FAIL: rendered chart metadata is not postgresql-18.6.6" >&2
  exit 1
}
grep -Eq '^  type: ClusterIP$' "$rendered" || {
  echo "FAIL: rendered primary Service is not ClusterIP" >&2
  exit 1
}
grep -Eq '^      nodePort: null$' "$rendered" || {
  echo "FAIL: rendered primary Service unexpectedly exposes a nodePort" >&2
  exit 1
}

printf 'PASS: postgresql-%s renders postgres-postgresql as ClusterIP with no nodePort\n' "$CHART_VERSION"
