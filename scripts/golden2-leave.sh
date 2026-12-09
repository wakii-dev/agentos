#!/usr/bin/env bash
# golden2-leave.sh — Golden 2 ("Xin nghỉ phép") end to end, THROUGH THE INGRESS.
#
# WHAT THIS PROVES — the CURRENT design (pack hr-leave-request 1.3.x, spec
# leave-request-aegis, ADR-0096), every expectation read from the pack, the DB row
# the boot seeded, or the running mock's own fixture — never from an older lane:
#
#   * b0  the seed IS the contract: tenant long_chau, servers lc-leave (reads, L0) +
#         lc-leave-request (createLeaveRequest = write, L2, idempotency run_step), both
#         aegis + token_strategy user, wf_leave_request published with NO approval step.
#   * p1–p4 (password sign-in) a person signed in with username + password has no
#         company identity, so Inside could only refuse: the leave types are NOT
#         loaded, the field says which SSO button to use, no confirm card, ZERO calls
#         reach either mock and no run starts (mcp_requester_identity, fail-closed).
#   * b2–b12 (company sign-in) clarify → chip → typed form whose leave types come from
#         getLeaveTypes and whose dates are computed by CODE in the definition's
#         tenant_timezone; the confirm card is bound to plan_hash (an edited form ⇒ a new
#         hash, the old one ⇒ 409, nothing runs); confirm ⇒ exactly ONE run (same key ⇒
#         same run, another key ⇒ 409), exactly ONE createLeaveRequest with the dates in
#         dd/MM/yyyy and an Idempotency-Key, then getLeaveRequests; ledger + audit rows;
#         "Thôi" ⇒ nothing; Inside refusing (`mess`) ⇒ the run fails with that text and
#         nothing is re-sent.
#
# WHY THROUGH THE INGRESS (rules P3.4 / G7): a TestClient or a local uvicorn bypasses
# the ingress rewrite, the real auth, SSE, Temporal and the mock MCP servers. Each
# assertion prints ONE line `[id] PASS|FAIL …`; the script exits non-zero if any fails.
#
# USAGE
#   bash scripts/golden2-leave.sh              # everything
#   bash scripts/golden2-leave.sh --happy      # b0 + b1 + b2–b12 (company sign-in)
#   bash scripts/golden2-leave.sh --negative   # b0 + b1 + p1–p4 + the Inside refusal (b12)
#
# PERSONAS (from E2E_PASSWORD_FILE via scripts/e2e/e2e_target.py — never printed)
#   GOLDEN2_REQUESTER      a long_chau persona (default admin.platform, the long_chau
#                          account of the E2E roster). Password sign-in ⇒ p1–p4.
#   GOLDEN2_SSO_REQUESTER  a long_chau persona whose token carries identity_provider
#                          (signed in through a company IdP). Default: GOLDEN2_REQUESTER.
#                          Without one, b2–b12 cannot run and the lane says so in ONE
#                          red line (`[b2] FAIL BLOCKED …`) instead of a cascade.
#
# REQUIREMENTS: the dev EKS stack (scripts/lib/e2e-target.sh), mcp-mock-lc-leave and
# mcp-mock-lc-leave-request running in ns agentos, AGENTOS_SEED_DEMO_PACKS=1 (boot seeds
# the pack). Run via `bash scripts/e2e-local.sh --only golden2 [--in-cluster]`.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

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

PACK="$REPO_ROOT/services/runtime/workforce_seed/packs/hr-leave-request.json"
REQUESTER="${GOLDEN2_REQUESTER:-admin.platform}"
SSO_REQUESTER="${GOLDEN2_SSO_REQUESTER:-$REQUESTER}"
# Everything the lane expects of the seed comes from the pack (DATA): tenant, workflow,
# servers, the write tool. A pack bump moves the lane with it.
pack_get() { "$PY" - "$PACK" "$1" <<'PY'
import json, sys
p = json.load(open(sys.argv[1], encoding="utf-8"))
wf = p["workflow"]
write = [(s["server_key"], t["name"]) for s in p["mcp_servers"] for t in s["tools"]
         if t.get("effects") == "write"]
print({"tenant": p["tenant_id"], "pack_version": p["pack_version"], "wf_id": wf["id"],
       "wf_version": wf["version"], "write_server": write[0][0], "write_tool": write[0][1],
       "servers": " ".join(s["server_key"] for s in p["mcp_servers"])}[sys.argv[2]])
PY
}
TENANT="$(pack_get tenant)"
WF_ID="$(pack_get wf_id)"
WF_VERSION="$(pack_get wf_version)"
WF_LABEL="workflow:$WF_ID"
W_SERVER="$(pack_get write_server)"          # lc-leave-request
W_TOOL="$(pack_get write_tool)"              # createLeaveRequest
R_SERVER="lc-leave"                          # option source + read-back (asserted in b0)
W_KEY="$W_SERVER.$W_TOOL"

MODE="all"
case "${1:-}" in
  --negative) MODE="negative";;
  --happy) MODE="happy";;
  "") MODE="all";;
  *) echo "unknown argument: $1 (use --negative or --happy)" >&2; exit 2;;
esac

TMP="$(mktemp -d "${TMPDIR:-/tmp}/golden2.XXXXXX")"
FIXTURE_DIRTY=0
cleanup() {
  # Never leave the refusal mode on: every later leave request would be refused.
  [ "$FIXTURE_DIRTY" = 1 ] && mock_post "$W_SERVER" /__fixture "{\"$W_KEY\":\"default\"}" >/dev/null 2>&1
  rm -rf "$TMP"
}
trap cleanup EXIT

FAILED=0
pass() { printf '[%s] PASS %s\n' "$1" "$2"; }
fail() { printf '[%s] FAIL %s\n' "$1" "$2"; FAILED=$((FAILED + 1)); }
check() { # check <id> <condition-exit-code> <message>
  if [ "$2" -eq 0 ]; then pass "$1" "$3"; else fail "$1" "$3"; fi
}
note() { printf '      · %s\n' "$1"; }
die() { printf '[fatal] %s\n' "$1" >&2; exit 1; }

# Every in-cluster call goes through a pod (both are ClusterIP-only on purpose):
#   * SQL      → the api pod (its NetworkPolicy allows egress to agentos-infra)
#   * mock MCP → the WORKER pod (calling a company system is the worker's job; the api's
#     policy does not allow it). Admin routes only: /__stats, /__fixture — never a tool.
in_pod() { kubectl --context "$KCTX" exec "deploy/agentos-api" -n "$NS" -c api -- "$@"; }
worker_py() { kubectl --context "$KCTX" exec "deploy/agentos-worker" -n "$NS" -c worker -- python -c "$@"; }

# Values travel as ARGV, never interpolated into program text.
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
    cur.execute(sys.argv[1], sys.argv[2:] or None)
    row = cur.fetchone()
    print("" if row is None else list(dict(row).values())[0])
'
SQL_JSON_PY='
import json, sys
from services.runtime.store import Store
with Store()._conn() as c, c.cursor() as cur:
    cur.execute(sys.argv[1], sys.argv[2:] or None)
    print(json.dumps([dict(r) for r in cur.fetchall()], ensure_ascii=False, default=str))
'
# The running mock's OWN fixture (read inside its pod — no call, no counter moves).
FIXTURE_PY='
import json, sys
from tools.mcp_mock import load_fixture
tool = next(t for t in load_fixture(sys.argv[1])["tools"] if t["name"] == sys.argv[2])
print(json.dumps(tool["fixtures"], ensure_ascii=False))
'

mock_url() { printf 'http://mcp-mock-%s.%s.svc.cluster.local:8000%s' "$1" "$NS" "$2"; }
mock_get() { worker_py "$MOCK_GET_PY" "$(mock_url "$1" "$2")"; }
mock_post() { worker_py "$MOCK_POST_PY" "$(mock_url "$1" "$2")" "${3:-{\}}"; }
mock_fixture() { # mock_fixture <server> <tool> → that tool's fixtures JSON
  kubectl --context "$KCTX" exec "deploy/mcp-mock-$1" -n "$NS" -- python -c "$FIXTURE_PY" "$1" "$2"
}

# SQL helpers take %s parameters as extra args. One retry: a DNS blip inside a helper
# is not a verdict about the product; a second failure propagates (empty ⇒ FAIL).
sql_scalar() { in_pod python -c "$SQL_SCALAR_PY" "$@" 2>/dev/null || { sleep 4; in_pod python -c "$SQL_SCALAR_PY" "$@"; }; }
sql_json() { in_pod python -c "$SQL_JSON_PY" "$@" 2>/dev/null || { sleep 4; in_pod python -c "$SQL_JSON_PY" "$@"; }; }

# login <persona> → access token on stdout (never printed by the script). The account
# comes from the ONE resolver (scripts/e2e/e2e_target.py), the password never on argv.
login() {
  local attempt token
  for attempt in 1 2 3; do
    token="$("$PY" "$REPO_ROOT/scripts/e2e/e2e_target.py" token "$1" 2>/dev/null)"
    [ -n "$token" ] && { printf '%s' "$token"; return 0; }
    sleep 3
  done
  return 1
}

chat() { # chat <token> <json-body> <out-file> [extra curl args…]
  local token="$1" body="$2" out="$3"; shift 3
  curl -s -m 240 ${E2E_CURL_MAP[@]+"${E2E_CURL_MAP[@]}"} -X POST "$BASE/chat" \
    -H "Authorization: Bearer $token" -H 'Content-Type: application/json' \
    -D "$out.headers" -o "$out" --data-binary "$body" "$@"
}

confirm_body() { # confirm_body <conv> <turn> <plan_hash> [approve|cancel]
  printf '{"surface":"cowork","conversation_id":"%s","message":{"kind":"confirm","of_turn":"%s","plan_hash":"%s","decision":"%s"}}' \
    "$1" "$2" "$3" "${4:-approve}"
}

confirm_code() { # confirm_code <token> <body> <idem-key> <out> → HTTP status (5xx retried once)
  local code="" attempt
  for attempt in 1 2; do
    code="$(curl -s -m 120 ${E2E_CURL_MAP[@]+"${E2E_CURL_MAP[@]}"} -o "$4" -w '%{http_code}' \
      -X POST "$BASE/chat" -H "Authorization: Bearer $1" \
      -H 'Content-Type: application/json' -H "Idempotency-Key: $3" --data-binary "$2")"
    case "$code" in 5*|000) sleep 5;; *) break;; esac
  done
  printf '%s' "$code"
}

json_field() { # json_field <file> <key> → top-level value of a JSON (problem) body
  "$PY" -c 'import json, sys
try:
    v = json.load(open(sys.argv[1])).get(sys.argv[2])
    print("" if v is None else v)
except Exception:
    print("")' "$1" "$2"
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
                    value = value[int(part)] if part.isdigit() and int(part) < len(value) else None
                else:
                    value = (value or {}).get(part)
            print("" if value is None else
                  (json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value))
            break
PY
}

form_field() { # form_field <stream-file> <field-name> <key> → that field's key of the form card
  "$PY" - "$1" "$2" "$3" <<'PY'
import json, sys
for line in open(sys.argv[1], encoding="utf-8"):
    if line.startswith("data: ") and "[DONE]" not in line:
        frame = json.loads(line[6:])
        data = frame.get("data") or {}
        if frame.get("type") == "data-chat_card" and data.get("card") == "form":
            for f in (data.get("fields") or []) + (data.get("advanced") or []):
                if f.get("name") == sys.argv[2]:
                    v = f.get(sys.argv[3])
                    print("" if v is None else
                          (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v))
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

# reach_form <tok-role> <conv> <sentence> <out-prefix> → path of the stream holding the
# form card on stdout; ROUTE_FILE gets how it got there. The router either goes straight
# to the process or asks (clarify); a person then taps the process chip.
reach_form() {
  local role="$1" conv="$2" text="$3" out="$4" turn
  chat "$(tok "$role")" \
    "{\"surface\":\"cowork\",\"conversation_id\":\"$conv\",\"message\":{\"kind\":\"text\",\"text\":\"$text\"}}" \
    "$out.text.sse"
  if has_card "$out.text.sse" form; then
    echo "straight to the form" > "$out.route"; printf '%s' "$out.text.sse"; return 0
  fi
  if has_card "$out.text.sse" clarify && cards_of "$out.text.sse" | grep "\"$WF_LABEL\"" >/dev/null; then
    turn="$(card_field "$out.text.sse" clarify turn_id)"
    chat "$(tok "$role")" \
      "{\"surface\":\"cowork\",\"conversation_id\":\"$conv\",\"message\":{\"kind\":\"chip\",\"of_turn\":\"$turn\",\"chip_id\":\"$WF_LABEL\"}}" \
      "$out.chip.sse"
    echo "clarify offered $WF_LABEL → chip" > "$out.route"; printf '%s' "$out.chip.sse"; return 0
  fi
  echo "neither a form nor a clarify offering $WF_LABEL" > "$out.route"
  printf '%s' "$out.text.sse"
}

submit_form() { # submit_form <tok-role> <conv> <form-turn> <values-json> <out>
  chat "$(tok "$1")" \
    "{\"surface\":\"cowork\",\"conversation_id\":\"$2\",\"message\":{\"kind\":\"form\",\"of_turn\":\"$3\",\"form_id\":\"$WF_LABEL\",\"values\":$4}}" \
    "$5"
}

wait_for_run() { # wait_for_run <run_id> <expected-status…>
  local run_id="$1"; shift
  local deadline=$(( $(date +%s) + 180 )) status
  while [ "$(date +%s)" -lt "$deadline" ]; do
    status="$(sql_scalar "select status from runs where run_id=%s" "$run_id")"
    for want in "$@"; do [ "$status" = "$want" ] && { printf '%s' "$status"; return 0; }; done
    sleep 3
  done
  printf '%s' "${status:-unknown}"
  return 1
}

runs_count() { sql_scalar "select count(*) from runs where tenant_id=%s and workflow_id=%s" "$TENANT" "$WF_ID"; }

stat_of() { # stat_of <stats-json-file> <python-expr over s> → value
  "$PY" -c 'import json, sys
s = json.load(open(sys.argv[1]))
print(eval(sys.argv[2], {"s": s}))' "$1" "$2"
}

mock_total_calls() { # mock_total_calls <server> → every tool call that reached that mock
  mock_get "$1" /__stats | "$PY" -c 'import json, sys; print(sum(json.load(sys.stdin)["calls"].values()))'
}

date_fmt() { "$PY" -c 'import sys; from datetime import date; d = date.fromisoformat(sys.argv[1]); print(d.strftime("%d/%m/%Y") if sys.argv[2] == "dmy" else (d.fromordinal(d.toordinal() + int(sys.argv[2]))).isoformat())' "$1" "$2"; }

next_weekday_next_week() { # the date "thứ 3 tuần sau" means in <tz>, computed here independently
  "$PY" - "$1" <<'PY'
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
today = datetime.now(ZoneInfo(sys.argv[1])).date()
# "tuần sau" = the ISO week after this one; Tuesday is weekday 1.
print((today + timedelta(days=7 - today.weekday()) + timedelta(days=1)).isoformat())
PY
}

# ── preflight ────────────────────────────────────────────────────────────────
printf '=== Golden 2 · Xin nghỉ phép · %s · mode=%s · pack %s (tenant %s) ===\n' \
  "$(date '+%F %T')" "$MODE" "$(pack_get pack_version)" "$TENANT"
kubectl --context "$KCTX" get ns "$NS" >/dev/null 2>&1 || die "namespace $NS not found on $KCTX"
health=""
for attempt in 1 2 3; do
  health="$(curl -s -m 20 ${E2E_CURL_MAP[@]+"${E2E_CURL_MAP[@]}"} "$BASE/healthz" \
    | "$PY" -c 'import sys,json
try:
    print(json.load(sys.stdin).get("status",""))
except Exception:
    print("")')"
  [ "$health" = "ok" ] && break
  sleep 5
done
[ "$health" = "ok" ] || die "ingress $BASE/healthz is not ok — deploy first (./scripts/deploy-fast.sh)"

# Tokens are short-lived and the lane runs for minutes: every call asks `tok` for one
# that is still valid (re-login near expiry — TD-0578).
# shellcheck source=lib/jwt-refresh.sh
. "$REPO_ROOT/scripts/lib/jwt-refresh.sh"
JWT_PY="$PY"
tok() { # tok REQ|SSO → a currently valid token for the password / company-sign-in persona
  case "$1" in
    REQ) jwt_token "$TMP/.tok.req" "$REQUESTER" ;;
    SSO) jwt_token "$TMP/.tok.sso" "$SSO_REQUESTER" ;;
    *) return 1 ;;
  esac
}
[ -n "$(tok REQ)" ] || die "login failed for $REQUESTER"
[ -n "$(tok SSO)" ] || die "login failed for $SSO_REQUESTER"
note "personas: $REQUESTER (password branch) · $SSO_REQUESTER (company sign-in branch); tokens are never printed"

# ─────────────────────────────────────────────────────────────────────────────
# b0 — the seed IS the contract (pack → DB rows → the running mocks)
# ─────────────────────────────────────────────────────────────────────────────
b0_seed() {
  local servers tools wf tz
  servers="$(sql_json "select server_key, enabled, transport, token_strategy, base_url from mcp_servers where tenant_id=%s order by 1" "$TENANT")"
  printf '%s' "$servers" > "$TMP/servers.json"
  "$PY" - "$TMP/servers.json" "$PACK" <<'PY'
import json, sys
rows = {r["server_key"]: r for r in json.load(open(sys.argv[1]))}
pack = json.load(open(sys.argv[2], encoding="utf-8"))
bad = []
for s in pack["mcp_servers"]:
    r = rows.get(s["server_key"])
    if not r or not r["enabled"] or r["transport"] != s["transport"] \
            or r["token_strategy"] != s["token_strategy"] or r["base_url"] != s["base_url"]:
        bad.append(s["server_key"])
print("server rows off the pack: " + ", ".join(bad), file=sys.stderr) if bad else None
sys.exit(1 if bad else 0)
PY
  check b0 $? "mcp_servers ($TENANT): $(pack_get servers) enabled · aegis · token_strategy user · base_url = the in-cluster mock (as the pack seeds them)"

  tools="$(sql_json "select server_key, tool_name, delegation_level, effects, idempotency, enabled from mcp_server_tools where tenant_id=%s order by 1,2" "$TENANT")"
  printf '%s' "$tools" > "$TMP/tools.json"
  "$PY" - "$TMP/tools.json" "$PACK" <<'PY'
import json, sys
rows = {f"{r['server_key']}.{r['tool_name']}": r for r in json.load(open(sys.argv[1]))}
pack = json.load(open(sys.argv[2], encoding="utf-8"))
bad = []
for s in pack["mcp_servers"]:
    for t in s["tools"]:
        key = f"{s['server_key']}.{t['name']}"
        r = rows.get(key)
        if not r or not r["enabled"] or r["effects"] != t["effects"] \
                or r["delegation_level"] != t["delegation_level"] or r["idempotency"] != t["idempotency"]:
            bad.append(key)
print("tool rows off the pack: " + ", ".join(bad), file=sys.stderr) if bad else None
sys.exit(1 if bad else 0)
PY
  check b0 $? "mcp_server_tools: every pack tool enabled with its policy — $W_KEY = write · L2 · run_step (ADR-0096), reads = L0"

  wf="$(sql_json "select status, visibility, version, definition_json from workflows where id=%s and tenant_id=%s" "$WF_ID" "$TENANT")"
  printf '%s' "$wf" > "$TMP/wf.json"
  "$PY" - "$TMP/wf.json" "$WF_VERSION" "$W_SERVER" "$W_TOOL" "$R_SERVER" <<'PY'
import json, sys
rows = json.load(open(sys.argv[1]))
r = rows[0] if rows else {}
d = r.get("definition_json") or {}
if isinstance(d, str):
    d = json.loads(d)
steps = d.get("steps") or []
# The published definition is the COMPILED one (ai/mcp_step.py): each skill is an
# `mcp_call` activity step whose inputs name the server + tool, in DAG order.
calls = [((s.get("inputs") or {}).get("server"), (s.get("inputs") or {}).get("tool"))
         for s in steps if s.get("activity") == "mcp_call"]
opts = [i.get("x-agentos-options-from", {}) for i in d.get("inputs") or [] if i.get("name") == "leave_type"]
ok = (r.get("status") == "published" and r.get("visibility") == "tenant"
      and r.get("version") == sys.argv[2]
      and not any(s.get("type") == "approval" for s in steps)
      and calls == [(sys.argv[3], sys.argv[4]), (sys.argv[5], "getLeaveRequests")]
      and opts and opts[0].get("server") == sys.argv[5] and opts[0].get("tool") == "getLeaveTypes"
      and bool(d.get("tenant_timezone")))
print(f"compiled mcp_call steps: {calls}", file=sys.stderr) if not ok else None
sys.exit(0 if ok else 1)
PY
  check b0 $? "workflow $WF_ID $WF_VERSION published · tenant-visible · steps = $W_KEY → $R_SERVER.getLeaveRequests · NO approval step · leave_type options from $R_SERVER.getLeaveTypes"
  tz="$("$PY" -c 'import json,sys; r=json.load(open(sys.argv[1])); d=(r[0] if r else {}).get("definition_json") or {}; d=json.loads(d) if isinstance(d,str) else d; print(d.get("tenant_timezone") or "")' "$TMP/wf.json")"
  TENANT_TZ="${tz:-}"
  [ -n "$TENANT_TZ" ]
  check b0 $? "definition tenant_timezone = ${TENANT_TZ:-<none>} (relative dates are computed in it)"

  local ok=0 srv
  for srv in $(pack_get servers); do
    [ "$(mock_get "$srv" /healthz | "$PY" -c 'import json,sys; print(json.load(sys.stdin).get("status",""))' 2>/dev/null)" = "ok" ] || ok=1
  done
  check b0 $ok "mock servers answer /healthz: $(pack_get servers | sed 's/\([^ ]*\)/mcp-mock-\1/g')"

  # The leave types the form must offer: the running mock's own getLeaveTypes fixture.
  mock_fixture "$R_SERVER" getLeaveTypes > "$TMP/types.json" 2>/dev/null
  mock_fixture "$W_SERVER" "$W_TOOL" > "$TMP/write_fx.json" 2>/dev/null
  LEAVE_LABEL="$(stat_of "$TMP/types.json" 's["default"]["leaves"][0]["leaveTypeName"]' 2>/dev/null)"
  LEAVE_CODE="$(stat_of "$TMP/types.json" 's["default"]["leaves"][0]["leaveTypeCode"]' 2>/dev/null)"
  REJECT_MESS="$(stat_of "$TMP/write_fx.json" 's["__rejected__"][0]["mess"]' 2>/dev/null)"
  [ -n "$LEAVE_LABEL" ] && [ -n "$LEAVE_CODE" ] && [ -n "$REJECT_MESS" ]
  check b0 $? "mock fixtures read in their pods: first leave type «$LEAVE_LABEL» = $LEAVE_CODE · refusal mode __rejected__ answers «$REJECT_MESS»"
}

# ─────────────────────────────────────────────────────────────────────────────
# b1 — who is asking: tenant + sign-in kind, from the API's own /auth/me
# ─────────────────────────────────────────────────────────────────────────────
me_of() { curl -s -m 30 ${E2E_CURL_MAP[@]+"${E2E_CURL_MAP[@]}"} "$BASE/auth/me" -H "Authorization: Bearer $(tok "$1")"; }
b1_identity() {
  me_of REQ > "$TMP/me_req.json"; me_of SSO > "$TMP/me_sso.json"
  [ "$(json_field "$TMP/me_req.json" tenant_id)" = "$TENANT" ]
  check b1 $? "$REQUESTER is a $TENANT user (tenant_id=$(json_field "$TMP/me_req.json" tenant_id), identity_provider=$(json_field "$TMP/me_req.json" identity_provider | sed 's/^$/<none: password sign-in>/'))"
  [ "$(json_field "$TMP/me_sso.json" tenant_id)" = "$TENANT" ]
  check b1 $? "$SSO_REQUESTER is a $TENANT user (tenant_id=$(json_field "$TMP/me_sso.json" tenant_id))"
  SSO_IDP="$(json_field "$TMP/me_sso.json" identity_provider)"
  REQ_IDP="$(json_field "$TMP/me_req.json" identity_provider)"
}

# ─────────────────────────────────────────────────────────────────────────────
# p1–p4 — password sign-in: refused BEFORE any call, the fix is named, nothing runs
# ─────────────────────────────────────────────────────────────────────────────
p_password() {
  if [ -n "${REQ_IDP:-}" ]; then
    note "$REQUESTER signed in through $REQ_IDP — the password branch needs a password persona; skipped"
    return 0
  fi
  local conv="conv_g2pw_$(date +%s)_$$" form turn note_txt values runs_before runs_after
  local calls_r calls_w want
  calls_r="$(mock_total_calls "$R_SERVER")"; calls_w="$(mock_total_calls "$W_SERVER")"
  runs_before="$(runs_count)"

  form="$(reach_form REQ "$conv" "xin nghỉ phép thứ 3 tuần sau, lý do việc gia đình" "$TMP/pw")"
  has_card "$form" form
  check p1 $? "the leave sentence reaches the typed form — $(cat "$TMP/pw.route")"

  values="$(form_field "$form" leave_type values)"
  note_txt="$(form_field "$form" leave_type note)"
  [ -z "$values" ] && grep -q "đăng nhập lại" <<<"$note_txt" && grep -q "$R_SERVER" <<<"$note_txt"
  check p1 $? "leave types NOT loaded for a password sign-in; the field names the fix: $(printf '%s' "$note_txt" | cut -c1-110)…"

  # "thứ 3 tuần sau" is computed by CODE in the definition's tenant_timezone (R-6).
  want="$(next_weekday_next_week "$TENANT_TZ")"
  [ "$(form_field "$form" start_date value)" = "$want" ] && [ "$(form_field "$form" start_date source)" = "derived" ]
  check p2 $? "start_date from the sentence = '$(form_field "$form" start_date value)' source=$(form_field "$form" start_date source) (expected $want, derived, $TENANT_TZ — red = #1595)"

  turn="$(card_field "$form" form turn_id)"
  submit_form REQ "$conv" "$turn" \
    "{\"leave_type\":\"$LEAVE_LABEL\",\"start_date\":\"$want\",\"end_date\":\"$want\",\"reason\":\"việc gia đình\"}" \
    "$TMP/pw_submit.sse"
  ! has_card "$TMP/pw_submit.sse" confirm && has_card "$TMP/pw_submit.sse" form
  check p3 $? "a full form from a password sign-in gets the form back (leave type still refused), NO confirm card"

  runs_after="$(runs_count)"
  [ "$runs_before" = "$runs_after" ] \
    && [ "$(mock_total_calls "$R_SERVER")" = "$calls_r" ] && [ "$(mock_total_calls "$W_SERVER")" = "$calls_w" ]
  check p4 $? "ZERO calls reached mcp-mock-$R_SERVER ($calls_r) / mcp-mock-$W_SERVER ($calls_w), runs unchanged ($runs_before → $runs_after)"
}

# ─────────────────────────────────────────────────────────────────────────────
# b2–b12 — company sign-in: the whole request, end to end
# ─────────────────────────────────────────────────────────────────────────────
b2_form() {
  local form calls_before calls_after values hints want
  calls_before="$(mock_get "$R_SERVER" /__stats | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["calls"].get("lc-leave.getLeaveTypes",0))')"
  CONV_ID="conv_g2_$(date +%s)_$$"
  form="$(reach_form SSO "$CONV_ID" "xin nghỉ phép thứ 3 tuần sau, lý do việc gia đình" "$TMP/h")"
  has_card "$form" form
  check b2 $? "the leave sentence reaches the typed form — $(cat "$TMP/h.route")"

  values="$(form_field "$form" leave_type values)"
  "$PY" - "$TMP/types.json" "$values" <<'PY'
import json, sys
want = [l["leaveTypeName"] for l in json.load(open(sys.argv[1]))["default"]["leaves"]]
got = json.loads(sys.argv[2] or "[]")
sys.exit(0 if got == want else 1)
PY
  check b3 $? "leave types = getLeaveTypes, by label: $values"
  hints="$(form_field "$form" leave_type value_hints)"
  grep -q "tối đa" <<<"$hints"
  check b3 $? "each choice carries its hint from maxLeaveDays (display only): $hints"
  calls_after="$(mock_get "$R_SERVER" /__stats | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["calls"].get("lc-leave.getLeaveTypes",0))')"
  [ "${calls_after:-0}" -gt "${calls_before:-0}" ]
  check b3 $? "getLeaveTypes really called with the person's token ($calls_before → $calls_after)"

  want="$(next_weekday_next_week "$TENANT_TZ")"
  [ "$(form_field "$form" start_date value)" = "$want" ] && [ "$(form_field "$form" start_date source)" = "derived" ]
  check b3 $? "start_date from the sentence = '$(form_field "$form" start_date value)' source=$(form_field "$form" start_date source) (expected $want, derived, $TENANT_TZ — red = #1595)"

  FORM_TURN="$(card_field "$form" form turn_id)"
  [ -n "$FORM_TURN" ] && [ -n "$(card_field "$form" form plan_hash)" ]
  check b3 $? "form carries turn_id + plan_hash"
  START="$want"
}

b4_b5_confirm() {
  local runs_before runs_after code
  # The person submits the form (picker sends the LABEL; the code is what reaches Inside).
  submit_form SSO "$CONV_ID" "$FORM_TURN" \
    "{\"leave_type\":\"$LEAVE_LABEL\",\"start_date\":\"$START\",\"end_date\":\"$START\",\"reason\":\"việc gia đình\"}" \
    "$TMP/c1.sse"
  has_card "$TMP/c1.sse" confirm
  check b4 $? "confirm card shown before anything runs (effects=$(card_field "$TMP/c1.sse" confirm effects), $(card_field "$TMP/c1.sse" confirm delegation_level))"
  [ "$(card_field "$TMP/c1.sse" confirm effects)" = "write" ] && [ "$(card_field "$TMP/c1.sse" confirm delegation_level)" = "L2" ]
  check b4 $? "the card says what it is: a write at L2 — the requester's own confirmation is the HITL (ADR-0096)"
  C1_TURN="$(card_field "$TMP/c1.sse" confirm turn_id)"; C1_HASH="$(card_field "$TMP/c1.sse" confirm plan_hash)"

  # The person goes back and EDITS the form (2 days instead of 1) ⇒ a new plan, a new hash.
  END="$(date_fmt "$START" 1)"
  submit_form SSO "$CONV_ID" "$FORM_TURN" \
    "{\"leave_type\":\"$LEAVE_LABEL\",\"start_date\":\"$START\",\"end_date\":\"$END\",\"reason\":\"việc gia đình\"}" \
    "$TMP/c2.sse"
  C2_TURN="$(card_field "$TMP/c2.sse" confirm turn_id)"; C2_HASH="$(card_field "$TMP/c2.sse" confirm plan_hash)"
  [ -n "$C2_HASH" ] && [ "$C2_HASH" != "$C1_HASH" ]
  check b5 $? "edited form ⇒ new plan_hash (${C1_HASH:7:12}… → ${C2_HASH:7:12}…)"

  runs_before="$(runs_count)"
  code="$(confirm_code "$(tok SSO)" "$(confirm_body "$CONV_ID" "$C2_TURN" "$C1_HASH")" "g2-stale-$(date +%s)" "$TMP/stale.json")"
  [ "$code" = "409" ] && [ "$(json_field "$TMP/stale.json" reason)" = "plan_hash_mismatch" ]
  check b5 $? "the OLD hash on the edited plan → HTTP $code reason=$(json_field "$TMP/stale.json" reason) (expected 409 plan_hash_mismatch)"
  runs_after="$(runs_count)"
  [ "$runs_before" = "$runs_after" ]
  check b5 $? "runs unchanged by the stale confirm ($runs_before → $runs_after)"
}

b6_run() {
  local runs_mid code
  IDEM_KEY="g2-$(date +%s)-$$"
  RUNS_BEFORE="$(runs_count)"
  chat "$(tok SSO)" "$(confirm_body "$CONV_ID" "$C2_TURN" "$C2_HASH")" "$TMP/run.sse" -H "Idempotency-Key: $IDEM_KEY"
  RUN_ID="$(card_field "$TMP/run.sse" run_status run_id)"
  [ -n "$RUN_ID" ]
  check b6 $? "confirm → run started from the confirmed plan: ${RUN_ID:-<none> ($(head -c 200 "$TMP/run.sse"))}"

  runs_mid="$(runs_count)"
  chat "$(tok SSO)" "$(confirm_body "$CONV_ID" "$C2_TURN" "$C2_HASH")" "$TMP/replay.sse" -H "Idempotency-Key: $IDEM_KEY"
  [ "$(card_field "$TMP/replay.sse" run_status run_id)" = "$RUN_ID" ] && [ "$(runs_count)" = "$runs_mid" ] \
    && [ "$runs_mid" = "$((RUNS_BEFORE + 1))" ]
  check b6 $? "same Idempotency-Key again → the same run, exactly ONE run created ($RUNS_BEFORE → $runs_mid)"

  code="$(confirm_code "$(tok SSO)" "$(confirm_body "$CONV_ID" "$C2_TURN" "$C2_HASH")" "$IDEM_KEY-other" "$TMP/other.json")"
  [ "$code" = "409" ]
  check b6 $? "another key on the used confirmation → HTTP $code reason=$(json_field "$TMP/other.json" reason) (expected 409: consumed once)"
}

b7_b11_effects() {
  local status stats inv key writes
  status="$(wait_for_run "$RUN_ID" succeeded failed degraded awaiting_approval cancelled)"
  [ "$status" = "succeeded" ]
  check b7 $? "run finished: status=$status (error: $(sql_scalar "select coalesce(error,'') from runs where run_id=%s" "$RUN_ID" | cut -c1-120))"
  [ "$(sql_scalar "select count(*) from approvals where run_id=%s" "$RUN_ID")" = "0" ]
  check b7 $? "no approval row for the run — nobody else was asked (ADR-0096)"

  mock_get "$W_SERVER" /__stats > "$TMP/wstats.json"
  [ "$(stat_of "$TMP/wstats.json" "s['calls_by_run'].get('$RUN_ID', {}).get('$W_KEY', 0)")" = "1" ]
  check b8 $? "mock Inside received exactly $(stat_of "$TMP/wstats.json" "s['calls_by_run'].get('$RUN_ID', {}).get('$W_KEY', 0)") $W_TOOL call for the run"

  "$PY" - "$TMP/wstats.json" "$RUN_ID" "$LEAVE_CODE" "$(date_fmt "$START" dmy)" "$(date_fmt "$END" dmy)" <<'PY' > "$TMP/payload.txt"
import json, sys
s = json.load(open(sys.argv[1]))
mine = [w for w in s["writes"] if w.get("run_id") == sys.argv[2]]
want = {"leaveTypeCode": sys.argv[3], "startDate": sys.argv[4], "endDate": sys.argv[5],
        "reasonOff": "việc gia đình"}
print(json.dumps(mine[0]["arguments"] if mine else None, ensure_ascii=False))
sys.exit(0 if len(mine) == 1 and mine[0]["arguments"] == want and mine[0]["idempotency_key"] else 1)
PY
  check b8 $? "ONE write with the confirmed payload (code, dd/MM/yyyy dates) + an Idempotency-Key: $(cat "$TMP/payload.txt")"

  inv="$(sql_json "select step_id, server_key, tool_name, status, attempts, idempotency_key, identity_kind, principal_sub from tool_invocations where run_id=%s order by started_at" "$RUN_ID")"
  printf '%s' "$inv" > "$TMP/inv.json"
  key="$(stat_of "$TMP/inv.json" "next((r['idempotency_key'] for r in s if r['tool_name'] == '$W_TOOL'), '')")"
  grep -q "\"$key\"" "$TMP/wstats.json" && [ -n "$key" ]
  check b8 $? "the key Inside saw IS the ledger's run_step key (${key:0:16}…)"

  mock_get "$R_SERVER" /__stats > "$TMP/rstats.json"
  [ "$(stat_of "$TMP/rstats.json" "s['calls_by_run'].get('$RUN_ID', {}).get('$R_SERVER.getLeaveRequests', 0)")" = "1" ]
  check b9 $? "then getLeaveRequests read the requests back, once, for the run"

  "$PY" - "$TMP/inv.json" "$W_TOOL" "$SSO_REQUESTER" <<'PY' > "$TMP/inv.txt"
import json, sys
rows = json.load(open(sys.argv[1]))
print(" · ".join(f"{r['step_id']}={r['server_key']}.{r['tool_name']}:{r['status']}(x{r['attempts']},{r['identity_kind']})" for r in rows))
ok = ([r["tool_name"] for r in rows] == [sys.argv[2], "getLeaveRequests"]
      and all(r["status"] == "succeeded" and r["identity_kind"] == "user" for r in rows))
sys.exit(0 if ok else 1)
PY
  check b10 $? "tool_invocations: $(cat "$TMP/inv.txt")"

  [ "$(sql_scalar "select count(*) from audit_events where run_id=%s and event_type='tool.call.succeeded'" "$RUN_ID")" = "2" ]
  check b10 $? "audit_events: 2 × tool.call.succeeded for the run (+ $(sql_scalar "select count(*) from audit_events where run_id=%s" "$RUN_ID") event(s) in all)"

  sql_json "select coalesce(response_redacted::text,'') || coalesce(request_redacted::text,'') as body from tool_invocations where run_id=%s" "$RUN_ID" \
    | "$PY" -c '
import json, re, sys
bodies = " ".join(r["body"] for r in json.load(sys.stdin))
leaks = re.findall(r"(?:\+?84|0)[35789][0-9]{8}", bodies)
leaks += re.findall(r"[A-Za-z0-9._%+-]+@(?:gmail|yahoo|outlook|hotmail)\.[a-z]{2,}", bodies)
sys.exit(1 if leaks else 0)'
  check b10 $? "stored tool payloads carry no phone/personal-email PII"

  # "Thôi" on the first (never used) confirmation: nothing starts, nothing is written.
  writes="$(stat_of "$TMP/wstats.json" "len(s['writes'])")"
  chat "$(tok SSO)" "$(confirm_body "$CONV_ID" "$C1_TURN" "$C1_HASH" cancel)" "$TMP/cancel.sse" -H "Idempotency-Key: g2-cancel-$(date +%s)"
  sleep 3
  [ -z "$(card_field "$TMP/cancel.sse" run_status run_id)" ] && [ "$(runs_count)" = "$((RUNS_BEFORE + 1))" ] \
    && [ "$(mock_get "$W_SERVER" /__stats | "$PY" -c 'import json,sys; print(len(json.load(sys.stdin)["writes"]))')" = "$writes" ]
  check b11 $? "«Thôi» on a parked confirmation → no run, ZERO writes ($(stream_text "$TMP/cancel.sse" | cut -c1-60))"
}

# ─────────────────────────────────────────────────────────────────────────────
# b12 — Inside refuses (`mess`) ⇒ the run fails with Inside's words; nothing re-sent
# ─────────────────────────────────────────────────────────────────────────────
b12_rejected() {
  local conv form turn hash run_id status err stats
  note "switching mock $W_SERVER to the refusal fixture (__rejected__)"
  FIXTURE_DIRTY=1
  mock_post "$W_SERVER" /__fixture "{\"$W_KEY\":\"__rejected__\"}" >/dev/null
  conv="conv_g2rej_$(date +%s)_$$"
  form="$(reach_form SSO "$conv" "xin nghỉ phép thứ 3 tuần sau, lý do việc gia đình" "$TMP/rej")"
  turn="$(card_field "$form" form turn_id)"
  [ -n "${START:-}" ] || START="$(next_weekday_next_week "$TENANT_TZ")"
  submit_form SSO "$conv" "$turn" \
    "{\"leave_type\":\"$LEAVE_LABEL\",\"start_date\":\"$START\",\"end_date\":\"$START\",\"reason\":\"thử bị từ chối\"}" \
    "$TMP/rej_c.sse"
  turn="$(card_field "$TMP/rej_c.sse" confirm turn_id)"; hash="$(card_field "$TMP/rej_c.sse" confirm plan_hash)"
  chat "$(tok SSO)" "$(confirm_body "$conv" "$turn" "$hash")" "$TMP/rej_run.sse" -H "Idempotency-Key: g2-rej-$(date +%s)"
  run_id="$(card_field "$TMP/rej_run.sse" run_status run_id)"
  [ -n "$run_id" ]
  check b12 $? "refusal run started: ${run_id:-<none>}"

  status="$(wait_for_run "$run_id" failed succeeded degraded cancelled)"
  [ "$status" = "failed" ]
  check b12 $? "Inside said no ⇒ run status = $status (not a fake success)"
  err="$(sql_scalar "select coalesce(error,'') from runs where run_id=%s" "$run_id")"
  [ -z "$err" ] && err="$(sql_scalar "select coalesce(string_agg(error, ' | '),'') from run_steps where run_id=%s" "$run_id")"
  grep -qF "$REJECT_MESS" <<<"$err"
  check b12 $? "the person sees Inside's own reason: $(printf '%s' "$err" | cut -c1-140)"

  mock_get "$W_SERVER" /__stats > "$TMP/rej_stats.json"
  mock_get "$R_SERVER" /__stats > "$TMP/rej_rstats.json"
  [ "$(stat_of "$TMP/rej_stats.json" "s['calls_by_run'].get('$run_id', {}).get('$W_KEY', 0)")" = "1" ] \
    && [ "$(stat_of "$TMP/rej_rstats.json" "s['calls_by_run'].get('$run_id', {}).get('$R_SERVER.getLeaveRequests', 0)")" = "0" ]
  check b12 $? "exactly ONE $W_TOOL reached Inside (nothing re-sent) and the read-back did not run"
  [ "$(sql_scalar "select count(*) from tool_invocations where run_id=%s and tool_name=%s and status='failed'" "$run_id" "$W_TOOL")" = "1" ] \
    && [ "$(sql_scalar "select count(*) from audit_events where run_id=%s and event_type='tool.call.failed'" "$run_id")" -ge 1 ]
  check b12 $? "ledger row failed + audit tool.call.failed for the refused write"

  note "restoring mock $W_SERVER to the default fixture"
  mock_post "$W_SERVER" /__fixture "{\"$W_KEY\":\"default\"}" >/dev/null && FIXTURE_DIRTY=0
  [ "$(mock_get "$W_SERVER" /__stats | "$PY" -c "import json,sys; print(json.load(sys.stdin)['modes'].get('$W_KEY','default'))")" = "default" ]
  check b12 $? "mock fixture restored to default"
}

b13_logs() {
  local deployment logs count status leaked=0
  for deployment in agentos-api agentos-worker; do
    if ! logs="$(kubectl --context "$KCTX" logs "deploy/$deployment" -n "$NS" --tail=800 2>/dev/null)"; then
      fail b13 "cannot read pod logs for deploy/$deployment"
      return
    fi
    status=0
    count="$(grep -cE '(^|[^0-9A-Za-z])(\+?84|0)[35789][0-9]{8}([^0-9A-Za-z]|$)|[A-Za-z0-9._%+-]+@(gmail|yahoo|outlook|hotmail)\.[a-z]{2,}' <<< "$logs")" || status=$?
    if [ "$status" -gt 1 ]; then
      fail b13 "cannot scan pod logs for deploy/$deployment"
      return
    fi
    leaked=$((leaked + count))
  done
  [ "$leaked" -eq 0 ]
  check b13 $? "pod logs (api + worker, last 800 lines each): $leaked PII match(es)"
}

# ─────────────────────────────────────────────────────────────────────────────
main() {
  b0_seed
  b1_identity
  if [ "$MODE" != "happy" ]; then
    p_password
  fi
  if [ -z "${SSO_IDP:-}" ]; then
    # Not a product verdict and not a pass: the write path cannot be exercised without a
    # company sign-in (mcp_requester_identity refuses it, p1–p4). ONE red line, no cascade.
    fail b2 "BLOCKED — $SSO_REQUESTER signed in by password (no identity_provider): b2–b12 need a $TENANT E2E persona signed in through a company IdP (set GOLDEN2_SSO_REQUESTER)"
  else
    note "$SSO_REQUESTER signed in through $SSO_IDP"
    if [ "$MODE" != "negative" ]; then
      b2_form
      b4_b5_confirm
      b6_run
      b7_b11_effects
    fi
    b12_rejected
  fi
  b13_logs

  printf '\n=== %s ===\n' "$([ "$FAILED" -eq 0 ] && echo "GOLDEN 2 PASS — every assertion green" || echo "GOLDEN 2 FAIL — $FAILED assertion(s) red")"
  [ "$FAILED" -eq 0 ] || exit 1
}

main
