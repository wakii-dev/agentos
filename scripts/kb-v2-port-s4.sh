#!/usr/bin/env bash
# kb-v2-port-s4.sh — the ONE command for kb-v2-port Stage S4 (T-19 · T-20 · T-21) on the
# local kind cluster `agentos`, through the real ingress (rules §5.8, §7.1).
#
# Usage:
#   bash scripts/kb-v2-port-s4.sh                     # every step, in order, stop on first FAIL
#   bash scripts/kb-v2-port-s4.sh --only etl,lanes    # pick steps (resume after a fix)
#   bash scripts/kb-v2-port-s4.sh --list
#
# Steps (order matters: each one needs the previous one green):
#   deploy   ./scripts/deploy-fast.sh --helm api worker, then ui-v2 (values-local + secret.yaml)
#   realm    infra/keycloak/seed-local-users.py --apply (adds hr.operator / hr.lead / hr.approver)
#   etl      T-20: v2 local (kind ho-agentops, READ ONLY) → v3 local through etl_id_map:
#            dry-run → write → re-run (0 writes) → reembed --check → verify_kb_migration.py
#   lanes    e2e-local.sh --only kb,kb_admin,golden2,intent_chat,teach
#   golden   T-21: health/auth/smoke/guard, KB golden corpus A (seeds 11 + 23, cold + warm),
#            multiturn, tool_calc + feedback lanes, baseline_v1 corpus; compare vs v2
#   release  T-18 release check: kb_release_check --run <evidence dir> per seed (exit ≠ 0 on a miss)
#   bakeoff  T-19 embedding bake-off — gated on the card #2 embedding endpoints; skips loudly
#
# Env (all optional):
#   S4_THROWAWAY_DSN   throwaway migrated PG for tool_calc/feedback (else AGENTOPS_TEST_PG_URL)
#   S4_GUARD_BASE_URL  guard /v1 for the R-7 bake-off   (default: LLM_BASE_URL_GUARD of values-local)
#   S4_GOLDEN_DIR      sanitised golden                 (default: tmp/kb-golden-sanitised, OQ-4)
#   S4_V2_ROOT         v2 checkout for secrets + v2 runs (default: ../frt-aix-bo next to this repo)
#   S4_V2_SOURCE_POD   v2 source pod (default postgres-replica-0; the primary when the replica lags)
#   S4_ETL_DRY_ONLY=1  stop the etl step after the dry-run (inspect the report first)
#   S4_SEEDS           golden seeds (default "11 23")
#   S4_ETL_CHECKS_ONLY=1  skip the passes; run only reembed --check + verify_kb_migration
#   S4_ETL_REEMBED=1   rebuild served kb_chunk + kb_intent_example vectors before the checks
#   S4_ETL_RETIRE=1    pass --retire-missing to the write pass (OQ-10, soft-delete only)
#   S4_SRC_AS_POSTGRES=1   read v2 as its `postgres` superuser (still read-only) when the
#                      v2 app role lacks SELECT on a source table
#   S4_DEST_AS_POSTGRES=1  run the ETL as the v3 `postgres` superuser (when the report header
#                      says the app role does not bypass RLS — runbook §0 "Database role")
#   S4_EMBED_URL_BGE_M3 / S4_EMBED_URL_QWEN3   embedding /v1 URLs when not served in-cluster
#
# Secrets are read from the gitignored chart secret.yaml files into a 0600 env file under
# tmp/ (gitignored), sourced, and deleted on exit. Nothing here prints a value. Never run
# this with `bash -x`.
#
# ⚠ AgentOps v2 is LIVE on this machine. v2 is touched ONLY by `kubectl port-forward` on
#   context kind-ho-agentops (reads; with S4_SRC_AS_POSTGRES=1 also one `get secret` for
#   the v2 postgres password, and the source session is then forced read-only by
#   default_transaction_read_only). Every write goes to --context kind-agentos.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT" || exit 1
case "$-" in *x*) echo "refusing to run under set -x (it would print secrets)" >&2; exit 2 ;; esac

KCTX="kind-agentos"; V2CTX="kind-ho-agentops"
PY="$REPO_ROOT/.venv/bin/python"; [ -x "$PY" ] || PY=python3
V2_ROOT="${S4_V2_ROOT:-$(cd "$REPO_ROOT/../.." 2>/dev/null && pwd)/frt-aix-bo}"
[ -d "$V2_ROOT" ] || V2_ROOT="$HOME/Documents/workspaces/frt-aix-bo"
GOLDEN="${S4_GOLDEN_DIR:-$REPO_ROOT/tmp/kb-golden-sanitised}"
BASE="https://agentos.test:8443/api"
SEEDS="${S4_SEEDS:-11 23}"
TS="$(date +%Y%m%d-%H%M%S)"
OUT="$REPO_ROOT/tmp/kb-v2-port-s4/$TS-$$"

say() { printf "\033[1;36m==>\033[0m %s\n" "$*"; }
ok()  { printf "\033[1;32m ✓\033[0m %s\n" "$*"; }
err() { printf "\033[1;31m ✗\033[0m %s\n" "$*" >&2; }

STEPS_ALL="deploy realm etl lanes golden release bakeoff"
ONLY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --only) ONLY="${2:-}"; shift ;;
    --only=*) ONLY="${1#--only=}" ;;
    --list) echo "$STEPS_ALL"; exit 0 ;;
    -h|--help) sed -n '2,32p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) err "unknown arg $1"; exit 2 ;;
  esac
  shift
done
SELECTED="${ONLY:+$(printf '%s' "$ONLY" | tr ',' ' ')}"; SELECTED="${SELECTED:-$STEPS_ALL}"
for s in $SELECTED; do case " $STEPS_ALL " in *" $s "*) ;; *) err "unknown step $s"; exit 2 ;; esac; done
mkdir -p "$OUT"

# ─── guards ──────────────────────────────────────────────────────────────────
[ "$(kubectl config view -o jsonpath="{.contexts[?(@.name==\"$KCTX\")].context.cluster}")" = "kind-agentos" ] \
  || { err "context $KCTX does not resolve to cluster kind-agentos"; exit 1; }

PF_PIDS=""; ENV_FILE="$OUT/.etl.env"
cleanup() {
  for p in $PF_PIDS; do kill "$p" >/dev/null 2>&1; wait "$p" >/dev/null 2>&1; done
  rm -f "$ENV_FILE"
}
trap cleanup EXIT INT TERM

forward() { # forward <context> <ns> <target> <local:remote>
  local port="${4%%:*}" i=0
  kubectl --context "$1" port-forward -n "$2" "$3" "$4" >>"$OUT/port-forward.log" 2>&1 &
  PF_PIDS="$PF_PIDS $!"
  while [ "$i" -lt 20 ]; do (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null && return 0; sleep 1; i=$((i+1)); done
  err "port-forward $1 $2 $3 → :$port never came up ($OUT/port-forward.log)"; return 1
}

need_ingress_dns() {
  "$PY" -c 'import socket; socket.gethostbyname("agentos.test")' 2>/dev/null && return 0
  err "agentos.test does not resolve on this host; the Python runners need it."
  err "  add '127.0.0.1 agentos.test' to /etc/hosts yourself (sudo), then re-run --only $1"
  return 1
}

# ─── steps ───────────────────────────────────────────────────────────────────
step_deploy() {
  ./scripts/deploy-fast.sh --helm api worker && ./scripts/deploy-fast.sh ui-v2
}

step_realm() { "$PY" infra/keycloak/seed-local-users.py --apply; }

# Builds the ETL env from the four gitignored secret files; DSN hosts become local forwards.
write_etl_env() {
  ( umask 077; "$PY" - "$V2_ROOT" "$REPO_ROOT" "$KCTX" "${S4_DEST_AS_POSTGRES:-0}" "${S4_SRC_AS_POSTGRES:-0}" >"$ENV_FILE" <<'PYEOF'
import base64, shlex, subprocess, sys, yaml
from urllib.parse import quote, urlsplit, urlunsplit
v2, v3, kctx, as_pg, src_as_pg = sys.argv[1:6]
def sec(path):
    with open(path) as f:
        return (yaml.safe_load(f) or {}).get("secrets") or {}
v2a = sec(f"{v2}/infra/helm/agentops-api/secret.yaml")
v2w = sec(f"{v2}/infra/helm/agentops-worker/secret.yaml")
v3a = sec(f"{v3}/infra/helm/agentos-api/secret.yaml")
v3w = sec(f"{v3}/infra/helm/agentos-worker/secret.yaml")
def local(dsn, port, user=None, password=None):
    u = urlsplit(dsn)
    user = user or u.username
    password = password if password is not None else u.password
    auth = f"{quote(user, safe='')}:{quote(password or '', safe='')}@"
    return urlunsplit((u.scheme, f"{auth}127.0.0.1:{port}", u.path, u.query, ""))
src = v2a.get("AGENTOPS_DB_READ_URL") or v2a["AGENTOPS_DB_URL"]
dst = v3a["AGENTOS_DB_URL"]
if as_pg == "1":
    raw = subprocess.run(["kubectl", "--context", kctx, "get", "secret", "-n", "agentos-infra",
                          "postgres-postgresql", "-o", "jsonpath={.data.postgres-password}"],
                         check=True, capture_output=True, text=True).stdout
    dst_dsn = local(dst, 5437, "postgres", base64.b64decode(raw).decode())
else:
    dst_dsn = local(dst, 5437)
if src_as_pg == "1":
    # v2 superuser, READ ONLY (etl_v2/job.py opens the source read_only=True): for v2
    # tables the app role cannot read (2026-10-21: kb_category_suggestion owned by postgres).
    raw = subprocess.run(["kubectl", "--context", "kind-ho-agentops", "get", "secret", "-n",
                          "ho-agentops-infra", "postgres-postgresql", "-o",
                          "jsonpath={.data.postgres-password}"],
                         check=True, capture_output=True, text=True).stdout
    src_dsn = local(src, 5436, "postgres", base64.b64decode(raw).decode())
else:
    src_dsn = local(src, 5436)
# Server-side read-only too (T-22 pass 3): read_only=True in job.py is a client setting
# a superuser session could undo; this makes every source transaction read-only.
src_dsn += ("&" if "?" in src_dsn else "?") + "options=-c%20default_transaction_read_only%3Don"
env = {
    "AGENTOS_ETL_SOURCE_DB_URL": src_dsn,
    "AGENTOS_DB_URL": dst_dsn,
    "AGENTOS_ETL_SOURCE_S3_ENDPOINT": "http://127.0.0.1:9101",
    "AGENTOS_ETL_SOURCE_S3_BUCKET": "agentops-artifacts",
    "AGENTOS_ETL_SOURCE_S3_ACCESS_KEY": v2w["AGENTOPS_S3_ACCESS_KEY"],
    "AGENTOS_ETL_SOURCE_S3_SECRET_KEY": v2w["AGENTOPS_S3_SECRET_KEY"],
    "AGENTOS_S3_ENDPOINT": "http://127.0.0.1:9102",
    "AGENTOS_S3_BUCKET": "agentos-artifacts",
    "AGENTOS_S3_ACCESS_KEY": v3w["AGENTOS_S3_ACCESS_KEY"],
    "AGENTOS_S3_SECRET_KEY": v3w["AGENTOS_S3_SECRET_KEY"],
    "AGENTOS_KEYCLOAK_INTERNAL_URL": "http://127.0.0.1:8181/realms/agentos",
    "AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET": v3a["AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET"],
    "AGENTOS_ETL_RUN_WINDOW_DAYS": "90",
}
for k, v in env.items():
    print(f"export {k}={shlex.quote(str(v))}")
PYEOF
  ) || { err "could not build the ETL env from the secret.yaml files (names in the handoff)"; return 1; }
}

step_etl() {
  # v2 = READ ONLY: replica pod, and run_etl opens the source with read_only=True.
  # Source pod: the replica by default; S4_V2_SOURCE_POD=postgres-postgresql-0 when the local
  # replica lags the primary (2026-10-21: replica had 27 kb_* tables, primary 34). The source
  # connection is opened read_only=True by etl_v2/job.py either way.
  forward "$V2CTX" ho-agentops-infra "pod/${S4_V2_SOURCE_POD:-postgres-replica-0}" 5436:5432 || return 1
  forward "$V2CTX" ho-agentops-infra svc/minio 9101:9000 || return 1
  forward "$KCTX" agentos-infra pod/postgres-postgresql-0 5437:5432 || return 1
  forward "$KCTX" agentos-infra svc/minio 9102:9000 || return 1
  forward "$KCTX" agentos-infra svc/keycloak 8181:80 || return 1
  write_etl_env || return 1
  set -a
  # shellcheck source=/dev/null
  . "$ENV_FILE"
  set +a
  export AGENTOS_ETL_REPORT_DIR="$OUT/etl-reports"; mkdir -p "$AGENTOS_ETL_REPORT_DIR"
  local rc=0
  if [ "${S4_ETL_CHECKS_ONLY:-0}" != "1" ]; then
    say "ETL dry-run (writes nothing)";  "$PY" scripts/etl/run_etl.py --dry-run --group knowledge || return 1
    [ "${S4_ETL_DRY_ONLY:-0}" = "1" ] && { ok "dry-run only (S4_ETL_DRY_ONLY=1)"; return 0; }
    say "ETL write pass";                "$PY" scripts/etl/run_etl.py --group knowledge ${S4_ETL_RETIRE:+--retire-missing} || return 1
    say "ETL re-run (must write 0 rows)"
    "$PY" scripts/etl/run_etl.py --group knowledge || return 1
    # R-26 idempotency as a GATE, not an instruction: the newest write report must show
    # no row inserted / updated / re-keyed / succeeded / retired and no new id.
    "$PY" - "$AGENTOS_ETL_REPORT_DIR" <<'PYEOF' || { err "ETL re-run wrote rows (not idempotent)"; return 1; }
import json, pathlib, sys
latest = max(pathlib.Path(sys.argv[1]).glob("etl-*-write.json"), key=lambda p: p.name)
fields = ("inserted", "updated", "new_ids", "succeeded_vanished_v2_ids",
          "rekeyed_by_natural_key", "retired")
wrote = {e["entity"]: {f: e.get(f) for f in fields if e.get(f)}
         for e in json.loads(latest.read_text())["entities"]}
wrote = {k: v for k, v in wrote.items() if v}
print(f"re-run report {latest.name}: " + (f"WROTE {wrote}" if wrote else "0 writes"))
sys.exit(1 if wrote else 0)
PYEOF
  fi
  if [ "${S4_ETL_REEMBED:-0}" = "1" ]; then   # canonical rebuild of served rows (TD: v2 vectors)
    say "reembed kb_chunk + kb_intent_example (served rows only)"
    "$PY" -m services.runtime.knowledge.reembed --table kb_chunk || return 1
    "$PY" -m services.runtime.knowledge.reembed --table kb_intent_example || return 1
  fi
  # Both checks always run so one pass shows every gap (rules §13.3 step 2).
  say "vectors (cosine ≥ 0.999)";      "$PY" -m services.runtime.knowledge.reembed --check || rc=1
  say "verify_kb_migration";           "$PY" scripts/etl/verify_kb_migration.py || rc=1
  [ "$rc" -eq 0 ] || return 1
  ok "ETL reports: ${AGENTOS_ETL_REPORT_DIR#"$REPO_ROOT"/}"
}

step_lanes() { bash scripts/e2e-local.sh --only kb,kb_admin,golden2,intent_chat,teach; }

golden_run() { # golden_run <golden.jsonl> <out> <limit> <seed>
  "$PY" -m services.runtime.ai.eval.kb_golden_run --golden "$1" --out "$2" --base-url "$BASE" \
    --limit "$3" --sample-seed "$4" --concurrency 3 --max-cost-usd 5 \
    --user-for fptshop=finance.approver
}

step_golden() {
  need_ingress_dns golden || return 1
  [ -s "$GOLDEN/conversations.jsonl" ] || { err "golden not found at $GOLDEN (OQ-4: tmp only)"; return 1; }
  local dsn="${S4_THROWAWAY_DSN:-${AGENTOPS_TEST_PG_URL:-}}"
  [ -n "$dsn" ] || { err "set S4_THROWAWAY_DSN (throwaway migrated PG, e.g. the :5434 test DB)"; return 1; }
  local guard="${S4_GUARD_BASE_URL:-$(sed -nE 's/^ *LLM_BASE_URL_GUARD: *"([^"]+)".*/\1/p' infra/helm/agentos-api/values-local.yaml)}"
  export KB_CHECK_PASSWORD=demo   # LOCAL seed password (realm users above)
  local seed ev
  for seed in $SEEDS; do
    ev="$OUT/kb-release-A-s$seed"
    say "seed $seed · health · auth · kb-smoke · guard R-7 → ${ev#"$REPO_ROOT"/}"
    # A red pre-check is recorded (the release step reads it) but does not stop the golden:
    # rules §13.3 step 2 wants every failure of the run, not the first one.
    "$PY" -m services.runtime.ai.eval.kb_release_check --base-url "$BASE" --user finance.approver \
      --guard-base-url "$guard" --guard-model google/gemma-4-E4B-it --skip golden --out "$ev" \
      || err "seed $seed pre-checks NOT READY (see $ev/summary.md); continuing to measure"
    say "seed $seed · golden corpus A: cold (discarded), then the counted warm run"
    golden_run "$GOLDEN/conversations.jsonl" "$ev-cold" 200 "$seed" || return 1
    golden_run "$GOLDEN/conversations.jsonl" "$ev/golden-single_turn" 200 "$seed" || return 1
    "$PY" -m services.runtime.ai.eval.kb_golden_score --golden "$GOLDEN/conversations.jsonl" \
      --run "$ev/golden-single_turn" --dialog-gate || return 1
    say "seed $seed · multiturn"
    golden_run "$GOLDEN/conversations.multiturn.jsonl" "$ev/golden-multiturn" 60 "$seed" || return 1
    "$PY" -m services.runtime.ai.eval.kb_golden_score --golden "$GOLDEN/conversations.multiturn.jsonl" \
      --run "$ev/golden-multiturn" --dialog-gate || return 1
    say "seed $seed · deterministic lanes on the throwaway DB"
    # Lane misses are gate results (the release step reads the scores), not run failures.
    "$PY" -m services.runtime.ai.eval.kb_tool_calc --out "$ev" --dsn "$dsn" \
      || err "seed $seed tool_calc below its gate (scores in $ev)"
    # The lane's baselines were graded under the mock embedding (v2 ran it the same
    # way); the lane refuses any other backend (LaneEnvironmentError).
    AGENTOS_EMBEDDING_BACKEND=mock \
      "$PY" -m services.runtime.ai.eval.kb_feedback_lane --out "$ev" --dsn "$dsn" \
      --baseline "services/tests/fixtures/kb_feedback_regression/baselines/feedback-regression-seed$seed.json" \
      || err "seed $seed feedback lane below its gate (scores in $ev)"
    say "seed $seed · compare with v2 wave-4 corpus A"
    "$PY" -m services.runtime.ai.eval.kb_golden_report --compare \
      "$V2_ROOT/data/knowledge-base/golden/runs/20261021-w4-A-s200-seed$seed-r2" "$ev/golden-single_turn" \
      | tee "$ev/compare-v2.txt" || return 1
    if [ -s "$GOLDEN/baseline_v1/conversations.jsonl" ]; then
      say "seed $seed · baseline_v1 corpus (parity informational)"
      golden_run "$GOLDEN/baseline_v1/conversations.jsonl" "$OUT/kb-baseline_v1-s$seed/golden-single_turn" 200 "$seed" || return 1
      "$PY" -m services.runtime.ai.eval.kb_golden_score --golden "$GOLDEN/baseline_v1/conversations.jsonl" \
        --run "$OUT/kb-baseline_v1-s$seed/golden-single_turn" --dialog-gate || return 1
    fi
  done
}

step_release() {
  local seed rc=0 ev d
  for seed in $SEEDS; do
    ev=""   # newest evidence dir for this seed (run dirs sort by timestamp)
    for d in "$REPO_ROOT"/tmp/kb-v2-port-s4/*/kb-release-A-s"$seed"; do [ -d "$d" ] && ev="$d"; done
    [ -n "$ev" ] || { err "no evidence dir for seed $seed — run the golden step first"; return 1; }
    say "release check seed $seed → ${ev#"$REPO_ROOT"/}"
    "$PY" -m services.runtime.ai.eval.kb_release_check --run "$ev" || rc=1
  done
  return "$rc"
}

step_bakeoff() {
  local name url found=0
  for name in bge-m3 qwen3-0-6b; do
    case "$name" in bge-m3) url="${S4_EMBED_URL_BGE_M3:-}" ;; *) url="${S4_EMBED_URL_QWEN3:-}" ;; esac
    if [ -z "$url" ] && kubectl --context "$KCTX" get svc -n agentos-infra "agentos-vllm-embedding-$name" >/dev/null 2>&1; then
      url="in-cluster svc/agentos-vllm-embedding-$name"
    fi
    if [ -n "$url" ]; then ok "embedding candidate $name: $url"; found=$((found+1))
    else printf '   · embedding candidate %s: not served\n' "$name"; fi
  done
  if [ "$found" -eq 0 ]; then
    say "T-19 SKIPPED — no card #2 embedding endpoint (bge-m3 / Qwen3-0.6B) is served yet."
    say "  Install infra/helm/vllm/values-embedding-*.yaml on card #2 (DevOps), or set S4_EMBED_URL_*."
    return 0
  fi
  err "T-19: endpoints exist, but there is no automated bake-off runner yet (see the S4 prep"
  err "  handoff, 'T-19'): each candidate needs the embedding_v2 column + full re-embed, then"
  err "  this script's golden step with AGENTOS_EMBEDDING_* pointed at it. Run it by hand."
  return 1
}

# ─── main ────────────────────────────────────────────────────────────────────
say "kb-v2-port S4 · $(date '+%F %T') · steps: $SELECTED · logs: ${OUT#"$REPO_ROOT"/}"
for s in $SELECTED; do
  say "STEP $s"
  # Process substitution, not a pipe: the step must run in THIS shell so the trap above
  # sees its port-forward pids (a piped function runs in a subshell and leaks them).
  if "step_$s" > >(tee "$OUT/$s.log") 2>&1; then ok "STEP $s PASS"
  else err "STEP $s FAILED — log $OUT/$s.log; fix, then: bash scripts/kb-v2-port-s4.sh --only $s,…"; exit 1; fi
done
ok "S4 steps done: $SELECTED"
