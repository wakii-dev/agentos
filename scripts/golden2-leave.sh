#!/usr/bin/env bash
# golden2-leave.sh — Golden 2 ("Xin nghỉ phép") end to end, THROUGH THE INGRESS.
#
# WHAT THIS PROVES (plan docs/_handoff/v3-golden2-leave.md §4.3): an employee asks
# the policy question in chat, gets an answer with a citation and a chip, says
# "log giúp nghỉ phép thứ 3 tuần sau", fills the typed form, confirms a plan bound
# to its own plan_hash, and the run calls the company systems through the MCP tool
# hub — reading the leave balance, parking for the manager's approval, then filing
# ONE ticket no matter how many times the button is pressed. Plus the two branches
# that matter more than the happy path: balance = 0 (degraded, ZERO write calls)
# and a tampered plan_hash (409, ZERO runs created).
#
# WHY THROUGH THE INGRESS (rules.md §5.8 / §7.1): a TestClient or a local uvicorn
# bypasses the ingress rewrite, the real auth, the SSE plumbing, Temporal, the
# mock MCP servers and the tenant wiring — every one of which has already broken
# this flow once. Each assertion below prints ONE line `[bN] PASS|FAIL …`, and the
# script exits non-zero if any of them fails.
#
# USAGE
#   bash scripts/golden2-leave.sh              # b0 → b17 + negative + idempotency
#   bash scripts/golden2-leave.sh --negative   # only the balance = 0 branch
#   bash scripts/golden2-leave.sh --happy      # only the happy path
#
# REQUIREMENTS (all already true on a bootstrapped kind cluster)
#   * cluster kind-agentos up, `agentos` + `agentos-infra` namespaces Running
#   * ./scripts/deploy-fast.sh ran AFTER the last code change (a pod keeps its old
#     image until it is restarted — testing before that is a false pass)
#   * MCP mocks applied: kubectl --context kind-agentos apply -f infra/kind/mcp-mocks.yaml
#   * AGENTOS_SEED_DEMO_PACKS=1 on the api overlay (boot seeds the demo packs)
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# ── sandbox guard: v2 (AgentOps) is LIVE on this machine, never touch it ──────
# Target (kind default | eks via E2E_TARGET): ONE resolver, scripts/lib/e2e-target.sh.
# shellcheck source=lib/e2e-target.sh
. "$REPO_ROOT/scripts/lib/e2e-target.sh"
e2e_target_init
KCTX="$E2E_KCTX"
NS="agentos"
case "$KCTX$NS" in
  *agentops*) echo "refusing to run against an agentops (v2) target" >&2; exit 2;;
esac

BASE="$E2E_ORIGIN/api"
PY="${PY:-$REPO_ROOT/.venv/bin/python}"
[ -x "$PY" ] || PY="python3"

REQUESTER="${GOLDEN2_REQUESTER:-finance.lead}"
APPROVER="${GOLDEN2_APPROVER:-finance.approver}"
TENANT="${GOLDEN2_TENANT:-fptshop}"
WF_LABEL="workflow:wf_leave_request"
WF_ID="wf_leave_request"

MODE="all"
case "${1:-}" in
  --negative) MODE="negative";;
  --happy) MODE="happy";;
  "") MODE="all";;
  *) echo "unknown argument: $1 (use --negative or --happy)" >&2; exit 2;;
esac

TMP="$(mktemp -d "${TMPDIR:-/tmp}/golden2.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

FAILED=0
pass() { printf '[%s] PASS %s\n' "$1" "$2"; }
fail() { printf '[%s] FAIL %s\n' "$1" "$2"; FAILED=$((FAILED + 1)); }
check() { # check <id> <condition-exit-code> <message>
  if [ "$2" -eq 0 ]; then pass "$1" "$3"; else fail "$1" "$3"; fi
}
note() { printf '      · %s\n' "$1"; }
die() { printf '[fatal] %s\n' "$1" >&2; exit 1; }

curl_api() { # curl_api <method> <path> [extra curl args…]
  local method="$1" path="$2"; shift 2
  curl -sk "${E2E_CURL_MAP[@]}" -X "$method" "$BASE$path" "$@"
}

# Every in-cluster call goes through a pod, because both targets are
# ClusterIP-only ON PURPOSE: the DB password never leaves the cluster, and a test
# fixture must not be reachable from outside it.
#   * SQL        → the api pod (its NetworkPolicy allows egress to agentos-infra)
#   * mock MCP   → the WORKER pod. The api's policy deliberately does NOT allow
#     egress to pods in its own namespace: calling a company system is the
#     worker's job, never the API's. Using the api pod here would fail with a
#     timeout that says nothing about the flow under test.
in_pod() { kubectl --context "$KCTX" exec "deploy/agentos-api" -n "$NS" -c api -- "$@"; }

pod_py() { in_pod python -c "$1"; }

worker_py() { kubectl --context "$KCTX" exec "deploy/agentos-worker" -n "$NS" -c worker -- python -c "$@"; }

# Values are passed as ARGV, never interpolated into the program text: a SQL
# string ends in a quote often enough that string-pasting produced `''''` and a
# SyntaxError that looked like a cluster failure.
MOCK_GET_PY='
import sys, urllib.request
print(urllib.request.urlopen(sys.argv[1], timeout=10).read().decode())
'
MOCK_POST_PY='
import sys, urllib.request
req = urllib.request.Request(sys.argv[1], data=sys.argv[2].encode(), method="POST",
                             headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(req, timeout=10).read().decode())
'
SQL_SCALAR_PY='
import sys
from services.runtime.store import Store
with Store()._conn() as c, c.cursor() as cur:
    cur.execute(sys.argv[1])
    row = cur.fetchone()
    print("" if row is None else list(dict(row).values())[0])
'
SQL_JSON_PY='
import json, sys
from services.runtime.store import Store
with Store()._conn() as c, c.cursor() as cur:
    cur.execute(sys.argv[1])
    print(json.dumps([dict(r) for r in cur.fetchall()], ensure_ascii=False, default=str))
'

mock_url() { printf 'http://mcp-mock-%s.%s.svc.cluster.local:8000%s' "$1" "$NS" "$2"; }

mock_get() { # mock_get <inside|ssc> <path>
  worker_py "$MOCK_GET_PY" "$(mock_url "$1" "$2")"
}

mock_post() { # mock_post <inside|ssc> <path> [json]
  worker_py "$MOCK_POST_PY" "$(mock_url "$1" "$2")" "${3:-{\}}"
}

# Both SQL helpers retry ONCE: this cluster's CNI drops pod DNS under load
# ("Temporary failure in name resolution" — fixed by restarting ds/kindnet), and a
# name-resolution blip inside a helper is not a verdict about the product. A second
# consecutive failure propagates (empty output → the assertion fails loudly).
sql_scalar() { # sql_scalar <single-row single-column SQL>
  in_pod python -c "$SQL_SCALAR_PY" "$1" 2>/dev/null \
    || { sleep 4; in_pod python -c "$SQL_SCALAR_PY" "$1"; }
}

sql_json() { # sql_json <SQL> → JSON array of row objects
  in_pod python -c "$SQL_JSON_PY" "$1" 2>/dev/null \
    || { sleep 4; in_pod python -c "$SQL_JSON_PY" "$1"; }
}

# login_json <persona> → the token response JSON. The account comes from the ONE resolver
# (scripts/e2e/e2e_target.py), the password over stdin — never on a command line. kind: the
# core /auth/login as always; eks: the CI realm grant (the core has no ROPC client there).
login_json() {
  if [ "$E2E_TARGET" = "eks" ]; then
    "$PY" "$REPO_ROOT/scripts/e2e/e2e_target.py" token "$1" | "$PY" -c 'import json, sys
print(json.dumps({"access_token": sys.stdin.read().strip()}))'
    return
  fi
  "$PY" "$REPO_ROOT/scripts/e2e/e2e_target.py" login-body "$1" \
    | curl -sk -m 30 "${E2E_CURL_MAP[@]}" -X POST "$BASE/auth/login" \
        -H 'Content-Type: application/json' --data-binary @-
}

login() { # login <persona> → access token on stdout (never printed by the script)
  # Up to 3 attempts: Keycloak occasionally answers slowly right after a heavy run
  # and a transport blip must not be reported as a Golden-2 failure. The assertion
  # is unchanged — all attempts failing is still fatal.
  local attempt token
  for attempt in 1 2 3; do
    token="$(login_json "$1" \
      | "$PY" -c 'import sys, json
try:
    print(json.load(sys.stdin).get("access_token", ""))
except Exception:
    print("")')"
    [ -n "$token" ] && { printf '%s' "$token"; return 0; }
    sleep 3
  done
  return 1
}

chat() { # chat <token> <json-body> <out-file> ; returns curl exit code
  local token="$1" body="$2" out="$3"; shift 3
  curl -sk "${E2E_CURL_MAP[@]}" -X POST "$BASE/chat" \
    -H "Authorization: Bearer $token" -H 'Content-Type: application/json' \
    -D "$out.headers" -o "$out" --data-binary "$body" "$@"
}

# ── stream readers (one parser, used by every assertion) ─────────────────────
cards_of() { # cards_of <stream-file> → one JSON card per line
  "$PY" - "$1" <<'PY'
import json, sys
for line in open(sys.argv[1], encoding="utf-8"):
    if line.startswith("data: ") and "[DONE]" not in line:
        frame = json.loads(line[6:])
        if frame.get("type") == "data-chat_card":
            print(json.dumps(frame["data"], ensure_ascii=False))
PY
}

card_field() { # card_field <stream-file> <card> <dotted-path>
  "$PY" - "$1" "$2" "$3" <<'PY'
import json, sys
path = sys.argv[3].split(".") if sys.argv[3] else []
for line in open(sys.argv[1], encoding="utf-8"):
    if line.startswith("data: ") and "[DONE]" not in line:
        frame = json.loads(line[6:])
        if frame.get("type") == "data-chat_card" and frame["data"].get("card") == sys.argv[2]:
            value = frame["data"]
            for part in path:
                if isinstance(value, list):
                    value = value[int(part)]
                else:
                    value = (value or {}).get(part)
            print("" if value is None else
                  (json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value))
            break
PY
}

stream_text() { # stream_text <stream-file> → all text-delta content concatenated
  "$PY" - "$1" <<'PY'
import json, sys
out = []
for line in open(sys.argv[1], encoding="utf-8"):
    if line.startswith("data: ") and "[DONE]" not in line:
        frame = json.loads(line[6:])
        if frame.get("type") == "text-delta":
            out.append(frame.get("delta", ""))
print("".join(out))
PY
}

has_card() { cards_of "$1" | grep >/dev/null "\"card\": \"$2\""; }

next_tuesday() { # the date "thứ 3 tuần sau" means, computed independently of the server
  "$PY" - <<'PY'
from datetime import date, timedelta
from zoneinfo import ZoneInfo
today = date.fromisoformat(str(__import__("datetime").datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()))
# "tuần sau" = the ISO week after this one; Tuesday is weekday 1.
monday_next = today + timedelta(days=7 - today.weekday())
print((monday_next + timedelta(days=1)).isoformat())
PY
}

# ── preflight ────────────────────────────────────────────────────────────────
printf '=== Golden 2 · Xin nghỉ phép · %s · mode=%s ===\n' "$(date '+%F %T')" "$MODE"
kubectl --context "$KCTX" get ns "$NS" >/dev/null 2>&1 || die "namespace $NS not found on $KCTX"
health=""
for attempt in 1 2 3; do
  health="$(curl -sk -m 20 "${E2E_CURL_MAP[@]}" "$BASE/healthz" \
    | "$PY" -c 'import sys,json
try:
    print(json.load(sys.stdin).get("status",""))
except Exception:
    print("")')"
  [ "$health" = "ok" ] && break
  sleep 5
done
[ "$health" = "ok" ] \
  || die "ingress $BASE/healthz is not ok — deploy first (./scripts/deploy-fast.sh)"

# Tokens live 300 s in the `agentos` realm and this lane runs for minutes, so every
# call asks `tok` for one that is still valid (re-login near expiry — TD-0578).
# shellcheck source=lib/jwt-refresh.sh
. "$REPO_ROOT/scripts/lib/jwt-refresh.sh"
JWT_PY="$PY"
tok() { # tok REQ|APP → a currently valid token for the requester / approver
  case "$1" in
    REQ) jwt_token "$TMP/.tok.req" "$REQUESTER" ;;
    APP) jwt_token "$TMP/.tok.app" "$APPROVER" ;;
    *) return 1 ;;
  esac
}
[ -n "$(tok REQ)" ] || die "dev login failed for $REQUESTER"
[ -n "$(tok APP)" ] || die "dev login failed for $APPROVER"
note "logged in: $REQUESTER (requester) + $APPROVER (approver); tokens are never printed"

# ─────────────────────────────────────────────────────────────────────────────
# b0 — the seed IS the contract: servers, per-tool policy, published process
# ─────────────────────────────────────────────────────────────────────────────
b0_seed() {
  local wf tools faq servers
  # By NAME, not by count: other lanes legitimately add rows to the same tenant —
  # the R-12 admin lane adds a (disabled) probe server, and a gateway refresh
  # (R-2) brings every tool the mocks serve, e.g. the onboarding lane's
  # inside.new_hires / inside.onboarding_update. Golden 2 needs ITS rows, enabled.
  servers="$(sql_json "select server_key, enabled from mcp_servers where tenant_id='$TENANT' order by 1")"
  printf '%s' "$servers" | "$PY" -c "
import json, sys
rows = {r['server_key']: r for r in json.load(sys.stdin)}
sys.exit(0 if all(k in rows and rows[k]['enabled'] for k in ('inside', 'ssc')) else 1)"
  check b0 $? "mcp_servers: inside + ssc present and enabled ($(printf '%s' "$servers" | "$PY" -c 'import sys,json; print(len(json.load(sys.stdin)))') server row(s) in the tenant)"

  tools="$(sql_json "select server_key, tool_name, delegation_level, effects, idempotency, enabled from mcp_server_tools where tenant_id='$TENANT' order by 1,2")"
  # The leave tools with their policy. A read's level is L1 as the pack seeds it,
  # or L0 once a gateway refresh re-derives it from readOnlyHint (OQ-6: reads are
  # L0) — both are the platform's own label; a write must stay L3 + run_step.
  printf '%s' "$tools" | "$PY" -c "
import json, sys
rows = {f\"{r['server_key']}.{r['tool_name']}\": r for r in json.load(sys.stdin)}
want = {'inside.leave_balance': ('read', {'L0', 'L1'}, 'none'),
        'inside.manager_of': ('read', {'L0', 'L1'}, 'none'),
        'ssc.ticket_create': ('write', {'L3'}, 'run_step')}
bad = [key for key, (effects, levels, idem) in want.items()
       if key not in rows or not rows[key]['enabled'] or rows[key]['effects'] != effects
       or rows[key]['delegation_level'] not in levels or rows[key]['idempotency'] != idem]
if bad:
    print('per-tool policy wrong for: ' + ', '.join(bad), file=sys.stderr)
sys.exit(1 if bad else 0)"
  check b0 $? "leave tools present + enabled: inside.leave_balance / manager_of = read (L0|L1) · ssc.ticket_create = L3/write/run_step ($(printf '%s' "$tools" | "$PY" -c 'import sys,json; print(len(json.load(sys.stdin)))') tool row(s) in the tenant)"

  wf="$(sql_json "select status, visibility, (definition_json->'next_steps') is not null as has_next, jsonb_array_length(definition_json->'steps') as steps from workflows where id='$WF_ID' and tenant_id='$TENANT'")"
  printf '%s' "$wf" | "$PY" -c '
import json, sys
rows = json.load(sys.stdin)
r = rows[0] if rows else {}
ok = (r.get("status") == "published" and r.get("visibility") == "tenant"
      and r.get("has_next") and (r.get("steps") or 0) >= 3)
sys.exit(0 if ok else 1)'
  check b0 $? "workflow $WF_ID: published · tenant-visible · has next_steps · $(printf '%s' "$wf" | "$PY" -c 'import json,sys; rows=json.load(sys.stdin); print((rows[0] if rows else {}).get("steps"))') steps"

  faq="$(sql_scalar "select count(*) from kb_faq where status='published'")"
  check b0 "$([ "${faq:-0}" -ge 1 ]; echo $?)" "KB: $faq published FAQ row(s) (the policy answer is grounded in a document)"
}

# ─────────────────────────────────────────────────────────────────────────────
# b1–b4 — the policy question: grounded answer + citation + chip (DATA, not LLM)
# ─────────────────────────────────────────────────────────────────────────────
b1_b4_question() {
  local conv="conv_g2_$(date +%s)_$$" out="$TMP/turn1.sse" text chip
  chat "$(tok REQ)" \
    "{\"surface\":\"cowork\",\"conversation_id\":\"$conv\",\"message\":{\"kind\":\"text\",\"text\":\"1 năm nghỉ phép bao nhiêu ngày?\"}}" \
    "$out"
  CONV_ID="$conv"

  grep -qi '^x-vercel-ai-ui-message-stream: v1' "$out.headers"
  check b1 $? "stream protocol header x-vercel-ai-ui-message-stream: v1"

  grep -qi '^content-type: text/event-stream' "$out.headers"
  check b1 $? "content-type: text/event-stream"

  tail -c 20 "$out" | grep >/dev/null '\[DONE\]'
  check b1 $? "stream terminated with [DONE] (no torn stream)"

  text="$(stream_text "$out")"
  grep -q '12' <<<"$text"
  check b2 $? "answer carries the real number: $(printf '%s' "$text" | tr '\n' ' ' | cut -c1-96)…"

  has_card "$out" citation
  check b3 $? "citation card: $(card_field "$out" citation title)"

  chip="$(card_field "$out" next_steps options.0.id)"
  [ "$chip" = "$WF_LABEL" ]
  check b4 $? "next_steps chip is the intent LABEL (clickable): ${chip:-<none>}"

  TURN_ONE="$(card_field "$out" next_steps turn_id)"
  [ -n "$TURN_ONE" ]
  check b4 $? "next_steps carries turn_id ($TURN_ONE) so the chip can be answered"
}

# ─────────────────────────────────────────────────────────────────────────────
# b5–b7 — "log giúp nghỉ phép thứ 3 tuần sau" → typed form, date computed by CODE
# ─────────────────────────────────────────────────────────────────────────────
b5_b7_form() {
  local out="$TMP/turn2.sse" out2="$TMP/turn2chip.sse" want got days adv route
  chat "$(tok REQ)" \
    "{\"surface\":\"cowork\",\"conversation_id\":\"$CONV_ID\",\"message\":{\"kind\":\"text\",\"text\":\"log giúp nghỉ phép thứ 3 tuần sau\"}}" \
    "$out"

  if has_card "$out" form; then
    route="T1 ON (router went straight to the process)"
  elif has_card "$out" clarify; then
    local turn
    turn="$(card_field "$out" clarify turn_id)"
    chat "$(tok REQ)" \
      "{\"surface\":\"cowork\",\"conversation_id\":\"$CONV_ID\",\"message\":{\"kind\":\"chip\",\"of_turn\":\"$turn\",\"chip_id\":\"$WF_LABEL\"}}" \
      "$out2"
    out="$out2"
    route="T1 OFF (clarify → chip pinned chosen_label)"
  else
    route="neither form nor clarify"
  fi
  has_card "$out" form
  check b5 $? "turn 2 reached the typed form — $route"

  want="$(next_tuesday)"
  got="$(card_field "$out" form fields.0.value)"
  [ "$got" = "$want" ]
  check b6 $? "start_date computed by CODE = $got (script computed $want for Asia/Ho_Chi_Minh)"

  [ "$(card_field "$out" form fields.0.source)" = "derived" ]
  check b6 $? "start_date is marked source=derived (the model never fills a date)"

  days="$(card_field "$out" form fields.1.required)"
  [ "$days" = "True" ] || [ "$days" = "true" ]
  check b6 $? "days is required (missing it clarifies instead of dispatching)"

  adv="$(card_field "$out" form advanced)"
  grep -q leave_type <<<"$adv"
  check b7 $? "technical field leave_type sits in advanced (friendly-first)"

  FORM_TURN="$(card_field "$out" form turn_id)"
  FORM_HASH="$(card_field "$out" form plan_hash)"
  [ -n "$FORM_TURN" ] && [ -n "$FORM_HASH" ]
  check b7 $? "form carries turn_id + plan_hash (the preview is bound to a plan)"
  FORM_START="$got"
}

# ─────────────────────────────────────────────────────────────────────────────
# b8 — submit → confirm card; then the NEGATIVE: a tampered plan_hash runs nothing
# ─────────────────────────────────────────────────────────────────────────────
b8_confirm() {
  local out="$TMP/turn3.sse" runs_before runs_after status bad_hash code
  chat "$(tok REQ)" \
    "{\"surface\":\"cowork\",\"conversation_id\":\"$CONV_ID\",\"message\":{\"kind\":\"form\",\"of_turn\":\"$FORM_TURN\",\"form_id\":\"$WF_LABEL\",\"values\":{\"start_date\":\"$FORM_START\",\"days\":1,\"reason\":\"việc gia đình\",\"leave_type\":\"annual\"}}}" \
    "$out"
  has_card "$out" confirm
  check b8 $? "confirm card shown before anything runs (effects=$(card_field "$out" confirm effects))"

  CONFIRM_TURN="$(card_field "$out" confirm turn_id)"
  CONFIRM_HASH="$(card_field "$out" confirm plan_hash)"
  [ -n "$CONFIRM_HASH" ]
  check b8 $? "confirmation is bound to plan_hash ${CONFIRM_HASH:0:20}…"

  # NEGATIVE first: a tampered hash must change nothing at all.
  runs_before="$(sql_scalar "select count(*) from runs")"
  bad_hash="${CONFIRM_HASH%?}X"
  code=""
  for attempt in 1 2; do
    code="$(curl -sk -m 60 "${E2E_CURL_MAP[@]}" -o "$TMP/bad.json" -w '%{http_code}' \
      -X POST "$BASE/chat" -H "Authorization: Bearer $(tok REQ)" \
      -H 'Content-Type: application/json' -H "Idempotency-Key: g2-bad-$(date +%s)" \
      --data-binary "{\"surface\":\"cowork\",\"conversation_id\":\"$CONV_ID\",\"message\":{\"kind\":\"confirm\",\"of_turn\":\"$CONFIRM_TURN\",\"plan_hash\":\"$bad_hash\",\"decision\":\"approve\"}}")"
    # 5xx/000 = the request never reached a verdict (ingress/proxy); retry once.
    case "$code" in 5*|000) sleep 5;; *) break;; esac
  done
  [ "$code" = "409" ]
  check b8 $? "tampered plan_hash → HTTP $code (expected 409, reason=$(
    "$PY" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("reason",""))' "$TMP/bad.json" 2>/dev/null))"
  runs_after="$(sql_scalar "select count(*) from runs")"
  [ "$runs_before" = "$runs_after" ]
  check b8 $? "runs table unchanged by the tampered confirm ($runs_before → $runs_after)"

  # The real confirmation (one-shot).
  IDEM_KEY="g2-$(date +%s)-$$"
  chat "$(tok REQ)" \
    "{\"surface\":\"cowork\",\"conversation_id\":\"$CONV_ID\",\"message\":{\"kind\":\"confirm\",\"of_turn\":\"$CONFIRM_TURN\",\"plan_hash\":\"$CONFIRM_HASH\",\"decision\":\"approve\"}}" \
    "$TMP/turn4.sse" -H "Idempotency-Key: $IDEM_KEY"
  RUN_ID="$(card_field "$TMP/turn4.sse" run_status run_id)"
  [ -n "$RUN_ID" ]
  check b8 $? "run started from the confirmed plan: ${RUN_ID:-<none>}"

  # Retry with the SAME Idempotency-Key (dropped connection, double click):
  # answered with the run already started — never a second run (TD-0466).
  local runs_mid
  runs_mid="$(sql_scalar "select count(*) from runs")"
  chat "$(tok REQ)" \
    "{\"surface\":\"cowork\",\"conversation_id\":\"$CONV_ID\",\"message\":{\"kind\":\"confirm\",\"of_turn\":\"$CONFIRM_TURN\",\"plan_hash\":\"$CONFIRM_HASH\",\"decision\":\"approve\"}}" \
    "$TMP/replay.sse" -H "Idempotency-Key: $IDEM_KEY"
  [ "$(card_field "$TMP/replay.sse" run_status run_id)" = "$RUN_ID" ] \
    && [ "$(sql_scalar "select count(*) from runs")" = "$runs_mid" ]
  check b8 $? "same-key retry → same run $RUN_ID, runs table unchanged ($runs_mid)"

  # Replay with a DIFFERENT key: the confirmation is consumed, so nothing starts.
  code="$(curl -sk "${E2E_CURL_MAP[@]}" -o "$TMP/replay.json" -w '%{http_code}' \
    -X POST "$BASE/chat" -H "Authorization: Bearer $(tok REQ)" \
    -H 'Content-Type: application/json' -H "Idempotency-Key: $IDEM_KEY-other" \
    --data-binary "{\"surface\":\"cowork\",\"conversation_id\":\"$CONV_ID\",\"message\":{\"kind\":\"confirm\",\"of_turn\":\"$CONFIRM_TURN\",\"plan_hash\":\"$CONFIRM_HASH\",\"decision\":\"approve\"}}")"
  [ "$code" = "409" ]
  check b8 $? "other-key replay → HTTP $code (expected 409: consumed once)"
}

wait_for_run() { # wait_for_run <run_id> <expected-status…>
  local run_id="$1"; shift
  local deadline=$(( $(date +%s) + 180 )) status
  while [ "$(date +%s)" -lt "$deadline" ]; do
    status="$(sql_scalar "select status from runs where run_id='$run_id'")"
    for want in "$@"; do [ "$status" = "$want" ] && { printf '%s' "$status"; return 0; }; done
    sleep 3
  done
  printf '%s' "${status:-unknown}"
  return 1
}

# ─────────────────────────────────────────────────────────────────────────────
# b9–b10 — the read tool really ran, exactly once, and its output was verified
# ─────────────────────────────────────────────────────────────────────────────
b9_b10_read_tool() {
  local status calls inv
  status="$(wait_for_run "$RUN_ID" awaiting_approval succeeded failed degraded)"
  [ "$status" = "awaiting_approval" ]
  check b9 $? "run parked for the manager (status=$status)"

  calls="$(mock_get inside /__stats | "$PY" -c 'import sys,json; s=json.load(sys.stdin); print(s["calls"].get("inside.leave_balance",0))')"
  [ "$calls" = "1" ]
  check b9 $? "mock Inside received exactly $calls call to leave_balance"

  inv="$(sql_json "select server_key, tool_name, status, attempts from tool_invocations where run_id='$RUN_ID' order by started_at")"
  printf '%s' "$inv" > "$TMP/inv.json"
  "$PY" -c "
import json, sys
rows = json.load(open(sys.argv[1]))
ok = any(r['tool_name'] == 'leave_balance' and r['status'] == 'succeeded' for r in rows)
print('ledger: ' + ' · '.join(f\"{r['server_key']}.{r['tool_name']}={r['status']}(x{r['attempts']})\" for r in rows))
sys.exit(0 if ok else 1)" "$TMP/inv.json" > "$TMP/inv.txt"
  check b10 $? "tool_invocations $(cat "$TMP/inv.txt" 2>/dev/null)"

  sql_json "select coalesce(response_redacted::text,'') as body from tool_invocations where run_id='$RUN_ID'" \
    | "$PY" -c '
import json, re, sys
bodies = " ".join(r["body"] for r in json.load(sys.stdin))
# A real employee identifier or a phone number must never be stored raw.
leaks = re.findall(r"(?:\+?84|0)[35789][0-9]{8}", bodies)
leaks += re.findall(r"[A-Za-z0-9._%+-]+@(?:gmail|yahoo|outlook|hotmail)\.[a-z]{2,}", bodies)
sys.exit(1 if leaks else 0)'
  check b10 $? "stored tool payloads carry no phone/personal-email PII"
}

# ─────────────────────────────────────────────────────────────────────────────
# b12–b13 — the manager approves (the endpoint that already existed), idempotently
# ─────────────────────────────────────────────────────────────────────────────
b12_b13_approval() {
  local pending appr_id code1 code2 role src
  pending="$(curl_api GET "/approvals?status=pending" -H "Authorization: Bearer $(tok APP)")"
  printf '%s' "$pending" > "$TMP/approvals.json"
  appr_id="$("$PY" - "$TMP/approvals.json" "$RUN_ID" <<'PY'
import json, sys
rows = json.load(open(sys.argv[1]))
rows = rows if isinstance(rows, list) else rows.get("items", [])
for row in rows:
    if row.get("run_id") == sys.argv[2]:
        print(row.get("approval_id") or row.get("id") or "")
        break
PY
)"
  [ -n "$appr_id" ]
  check b12 $? "manager inbox has the request: ${appr_id:-<none>}"

  role="$("$PY" - "$TMP/approvals.json" "$RUN_ID" <<'PY'
import json, sys
rows = json.load(open(sys.argv[1]))
rows = rows if isinstance(rows, list) else rows.get("items", [])
for row in rows:
    if row.get("run_id") == sys.argv[2]:
        print(row.get("approver_role") or "")
PY
)"
  [ "$role" = "finance.approver" ]
  check b12 $? "routed by approver_role = ${role:-<none>}"

  src="$(sql_scalar "select coalesce(payload_json->'manager'->>'source','') from approvals where run_id='$RUN_ID' limit 1")"
  case "$src" in keycloak|hrm|user_override) true;; *) false;; esac
  check b12 $? "the manager identity is attributed (payload_json.manager.source=${src:-<none>})"

  code1="$(curl -sk "${E2E_CURL_MAP[@]}" -o "$TMP/decide1.json" -w '%{http_code}' \
    -X POST "$BASE/approvals/$appr_id/decide" -H "Authorization: Bearer $(tok APP)" \
    -H 'Content-Type: application/json' --data-binary '{"status":"approved","comment":null}')"
  [ "$code1" = "200" ]
  check b13 $? "manager approved → HTTP $code1"

  code2="$(curl -sk "${E2E_CURL_MAP[@]}" -o "$TMP/decide2.json" -w '%{http_code}' \
    -X POST "$BASE/approvals/$appr_id/decide" -H "Authorization: Bearer $(tok APP)" \
    -H 'Content-Type: application/json' --data-binary '{"status":"approved","comment":null}')"
  [ "$code2" = "200" ]
  check b13 $? "pressing approve twice → HTTP $code2 (signal re-delivered, not a 409)"
}

# ─────────────────────────────────────────────────────────────────────────────
# b14–b16 — ONE ticket, the artifact, and the follow-up chips from the pack DATA
# ─────────────────────────────────────────────────────────────────────────────
b14_b16_ticket() {
  local status stats keys ticket_calls art chips
  status="$(wait_for_run "$RUN_ID" succeeded failed degraded)"
  [ "$status" = "succeeded" ]
  check b15 $? "run finished: status=$status"

  stats="$(mock_get ssc /__stats)"
  ticket_calls="$(printf '%s' "$stats" | "$PY" -c 'import sys,json; print(json.load(sys.stdin)["calls"].get("ssc.ticket_create",0))')"
  [ "$ticket_calls" = "1" ]
  check b14 $? "mock SSC received exactly $ticket_calls ticket_create call (one ticket, not two)"

  keys="$(printf '%s' "$stats" | "$PY" -c 'import sys,json; print(len(json.load(sys.stdin).get("idempotency_keys") or []))')"
  [ "$keys" = "1" ]
  check b14 $? "exactly $keys Idempotency-Key reached SSC (sha256(run_id, step_id))"

  art="$(sql_scalar "select coalesce(outputs_json->'create_ticket'->>'ticket_id','') from runs where run_id='$RUN_ID'")"
  [ -n "$art" ]
  check b15 $? "ticket id recorded on the run: ${art:-<none>}"

  chips="$(card_field "$TMP/turn4.sse" next_steps options)"
  grep -q "$WF_LABEL" <<<"$chips"
  check b16 $? "follow-up chips come from the pack's definition_json.next_steps (DATA): $(printf '%s' "$chips" | cut -c1-110)…"
}

# ─────────────────────────────────────────────────────────────────────────────
# b17 — the audit trail, and no PII in the pod logs
# ─────────────────────────────────────────────────────────────────────────────
b17_audit() {
  local events invocations leaked
  events="$(sql_scalar "select count(*) from audit_events where run_id='$RUN_ID'")"
  [ "${events:-0}" -ge 2 ]
  check b17 $? "audit_events for the run: $events"

  invocations="$(sql_scalar "select count(*) from tool_invocations where run_id='$RUN_ID'")"
  [ "${invocations:-0}" -ge 2 ]
  check b17 $? "tool_invocations for the run: $invocations (read + write)"

  leaked="$( { kubectl --context "$KCTX" logs "deploy/agentos-api" -n "$NS" --tail=800 2>/dev/null
               kubectl --context "$KCTX" logs "deploy/agentos-worker" -n "$NS" --tail=800 2>/dev/null; } \
             | grep -cE '(^|[^0-9A-Za-z])(\+?84|0)[35789][0-9]{8}([^0-9A-Za-z]|$)|[A-Za-z0-9._%+-]+@(gmail|yahoo|outlook|hotmail)\.[a-z]{2,}')"
  # Phone pattern is bounded by non-alphanumerics: unbounded, it matched hex
  # trace_ids (e.g. "…e08<9 digits>…") and turned b17 red on a clean run.
  [ "${leaked:-0}" -eq 0 ]
  check b17 $? "pod logs (api + worker, last 800 lines each): $leaked PII match(es)"
}

# ─────────────────────────────────────────────────────────────────────────────
# b11 — the NEGATIVE branch: balance = 0 ⇒ degraded, and ZERO write calls
# ─────────────────────────────────────────────────────────────────────────────
b11_negative() {
  local out turn hash start ssc_before ssc_after status reason run_id
  note "switching mock Inside to the balance = 0 fixture"
  mock_post inside /__fixture '{"inside.leave_balance":"__negative__"}' >/dev/null
  ssc_before="$(mock_get ssc /__stats | "$PY" -c 'import sys,json; print(json.load(sys.stdin)["calls"].get("ssc.ticket_create",0))')"

  local conv="conv_g2neg_$(date +%s)_$$"
  out="$TMP/neg_form.sse"
  chat "$(tok REQ)" \
    "{\"surface\":\"cowork\",\"conversation_id\":\"$conv\",\"message\":{\"kind\":\"chip\",\"of_turn\":\"turn_seed_negative\",\"chip_id\":\"$WF_LABEL\"}}" \
    "$out"
  has_card "$out" form
  check b11 $? "negative run: the chip reached the form"
  turn="$(card_field "$out" form turn_id)"
  start="$(card_field "$out" form fields.0.value)"
  [ -n "$start" ] || start="$(next_tuesday)"

  chat "$(tok REQ)" \
    "{\"surface\":\"cowork\",\"conversation_id\":\"$conv\",\"message\":{\"kind\":\"form\",\"of_turn\":\"$turn\",\"form_id\":\"$WF_LABEL\",\"values\":{\"start_date\":\"$start\",\"days\":1,\"reason\":\"test số dư 0\",\"leave_type\":\"annual\"}}}" \
    "$TMP/neg_confirm.sse"
  turn="$(card_field "$TMP/neg_confirm.sse" confirm turn_id)"
  hash="$(card_field "$TMP/neg_confirm.sse" confirm plan_hash)"
  chat "$(tok REQ)" \
    "{\"surface\":\"cowork\",\"conversation_id\":\"$conv\",\"message\":{\"kind\":\"confirm\",\"of_turn\":\"$turn\",\"plan_hash\":\"$hash\",\"decision\":\"approve\"}}" \
    "$TMP/neg_run.sse" -H "Idempotency-Key: g2-neg-$(date +%s)"
  run_id="$(card_field "$TMP/neg_run.sse" run_status run_id)"
  [ -n "$run_id" ]
  check b11 $? "negative run started: ${run_id:-<none>}"

  status="$(wait_for_run "$run_id" degraded succeeded failed awaiting_approval)"
  [ "$status" = "degraded" ]
  check b11 $? "balance = 0 ⇒ run status = $status (not a fake success)"

  reason="$(sql_scalar "select coalesce(error,'') from runs where run_id='$run_id'")"
  [ -n "$reason" ]
  check b11 $? "degraded reason recorded: $(printf '%s' "$reason" | cut -c1-90)"

  ssc_after="$(mock_get ssc /__stats | "$PY" -c 'import sys,json; print(json.load(sys.stdin)["calls"].get("ssc.ticket_create",0))')"
  [ "$ssc_before" = "$ssc_after" ]
  check b11 $? "ZERO write calls to SSC on the negative branch ($ssc_before → $ssc_after)"

  # The engine still records the approval row for the AUDIT TRAIL, auto-approved
  # with comment ``guard_false`` — what must be true is that NO HUMAN was asked:
  # nothing pending, nobody's decision.
  local pending decided
  pending="$(sql_scalar "select count(*) from approvals where run_id='$run_id' and status='pending'")"
  [ "${pending:-1}" -eq 0 ]
  check b11 $? "no manager was asked to decide (pending approvals = $pending)"
  decided="$(sql_scalar "select coalesce(string_agg(decided_by || '/' || coalesce(comment,''), ','),'-') from approvals where run_id='$run_id'")"
  [ "$decided" = "system/guard_false" ] || [ "$decided" = "-" ]
  check b11 $? "the skipped barrier is audited, not delegated to a person ($decided)"

  # Restore the DEFAULT fixture with ``/__reset`` (POST /__fixture {} is a no-op:
  # it only SETS named modes). Leaving the negative mode on is not a cosmetic
  # slip — every later run reads balance 0 and degrades, which is exactly how
  # this script once made the Playwright lane and a human retry "fail".
  note "clearing the mock Inside fixture mode (/__reset)"
  mock_post inside /__reset >/dev/null
  local left
  left="$(mock_get inside /__stats | "$PY" -c 'import sys,json; print(len(json.load(sys.stdin).get("modes") or {}))')"
  [ "${left:-1}" -eq 0 ]
  check b11 $? "mock fixture restored to default (active modes = $left)"
}

# ─────────────────────────────────────────────────────────────────────────────
main() {
  if [ "$MODE" != "negative" ]; then
    note "resetting mock counters (fixtures stay default)"
    mock_post inside /__reset >/dev/null
    mock_post ssc /__reset >/dev/null
    b0_seed
    b1_b4_question
    b5_b7_form
    b8_confirm
    b9_b10_read_tool
    b12_b13_approval
    b14_b16_ticket
    b17_audit
  fi
  if [ "$MODE" != "happy" ]; then
    b11_negative
  fi

  printf '\n=== %s ===\n' "$([ "$FAILED" -eq 0 ] && echo "GOLDEN 2 PASS — every assertion green" || echo "GOLDEN 2 FAIL — $FAILED assertion(s) red")"
  note "seed data is left in place on purpose so a human can retry the flow in Cowork"
  [ "$FAILED" -eq 0 ] || exit 1
}

main
