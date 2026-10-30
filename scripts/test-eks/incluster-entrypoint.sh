#!/usr/bin/env bash
# PID-1 command of the pytest Job (infra/docker/test.Dockerfile; spec dev-env-eks T-10).
# Launched by scripts/test-eks.sh; args = the pytest args. bash 3.2-safe.
#
# The PG sidecar of the same pod listens on 127.0.0.1:5432; its password arrives as PGPASSWORD
# (secretKeyRef) and libpq reads it from the environment — the DSN carries NO password, so
# nothing secret reaches argv, the log or the copied results.
#
# Out (/work/out, an emptyDir): pytest.log, junit.xml, rc, then results.tgz. The launcher
# copies results.tgz back and touches /work/out/collected; the pod then exits (or after
# TEST_EKS_COLLECT_WAIT seconds, so an abandoned run never pins a node).
set -u
OUT=/work/out
mkdir -p "$OUT"
: "${PGPASSWORD:?PGPASSWORD missing (Secret not mounted)}"
export AGENTOPS_TEST_PG_URL="postgresql://postgres@127.0.0.1:5432/agentos_test"

i=0
until python -c 'import psycopg, os; psycopg.connect(os.environ["AGENTOPS_TEST_PG_URL"], connect_timeout=3).close()' 2>/dev/null; do
  i=$((i + 1))
  [ "$i" -ge 90 ] && { echo "test-eks: PG sidecar not ready after 180 s" >&2; echo 1 >"$OUT/rc.tmp"; break; }
  sleep 2
done

if [ ! -s "$OUT/rc.tmp" ]; then
  echo "test-eks: pytest $* (cpu $(nproc))"
  start=$(date +%s)
  python -m pytest -p no:cacheprovider --junitxml="$OUT/junit.xml" "$@" 2>&1 | tee "$OUT/pytest.log"
  rc=${PIPESTATUS[0]}
  echo "test-eks: pytest exit $rc after $(( $(date +%s) - start )) s"
  echo "$rc" >"$OUT/rc.tmp"
fi
( cd "$OUT" && tar -czf results.tgz --exclude=results.tgz --exclude=rc.tmp . )
[ -f "$OUT/rc.tmp" ] && mv "$OUT/rc.tmp" "$OUT/rc"

waited=0
while [ ! -f "$OUT/collected" ] && [ "$waited" -lt "${TEST_EKS_COLLECT_WAIT:-900}" ]; do
  sleep 5; waited=$((waited + 5))
done
exit 0
