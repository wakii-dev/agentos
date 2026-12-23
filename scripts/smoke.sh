#!/usr/bin/env bash
# scripts/smoke.sh — smoke cả stack trong 1 lệnh: api boot → healthz → orca rpc → login flow.
# Exit non-zero nếu bất kỳ bước nào hỏng. Cần Wakii đang mở cho bước RPC (bỏ qua bằng SMOKE_SKIP_RPC=1).
# Dùng: make smoke  (PORT mặc định 8093 để không đụng dev server)
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="${PY:-.venv/bin/python}"
PORT="${SMOKE_PORT:-8093}"
TOKEN="${SMOKE_TOKEN:-smoke-test-token}"
BASE="http://localhost:$PORT"

fail() { echo "SMOKE FAIL: $1" >&2; [ -n "${API_PID:-}" ] && kill "$API_PID" 2>/dev/null; exit 1; }
pass() { echo "  ✓ $1"; }

# 1. boot api
AGENTOS_AUTH_SECRET="${AGENTOS_AUTH_SECRET:-smoke-secret-not-prod}" \
AGENTOS_DB_URL="${AGENTOS_DB_URL:-postgresql://localhost:5432/agentos_dev}" \
BRIDGE_TOKEN="$TOKEN" \
"$PY" -m uvicorn services.api.app:app --port "$PORT" &>/tmp/agentos-smoke.log &
API_PID=$!
trap 'kill $API_PID 2>/dev/null' EXIT
for _ in $(seq 1 30); do curl -sf "$BASE/healthz" >/dev/null 2>&1 && break; sleep 0.5; done
curl -sf "$BASE/healthz" >/dev/null || fail "api không boot được (xem /tmp/agentos-smoke.log)"
pass "api boot + healthz"

# 2. orca RPC qua runtime thật (bỏ qua được khi Wakii tắt)
if [ "${SMOKE_SKIP_RPC:-0}" = "1" ]; then
  echo "  - rpc bỏ qua (SMOKE_SKIP_RPC=1)"
else
  R=$(curl -sf -X POST "$BASE/rpc/status.get" -H "Authorization: Bearer $TOKEN" -d '{}') \
    || fail "rpc/status.get hỏng — Wakii runtime đang mở chưa?"
  echo "$R" | grep -q '"ok":true' || fail "rpc/status.get trả không ok: $R"
  pass "rpc/status.get qua runtime thật"
fi

# 3. auth flow — BẮT BUỘC từ P1 (plan task 1.6): cần PG + migration + user seed thật.
PG_URL="${AGENTOS_DB_URL:-postgresql://localhost:5432/agentos_dev}"
AGENTOS_DB_URL="$PG_URL" "$PY" -m services.runtime.migrate >/tmp/agentos-smoke-migrate.log 2>&1 \
  || fail "migration hỏng (xem /tmp/agentos-smoke-migrate.log)"
AGENTOS_DB_URL="$PG_URL" "$PY" -c "
from services.api.auth.create_user import create_user
create_user('smoke@agentos.local', 'smoke-pass-1', 'member')" >/dev/null 2>&1

CODE=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE/auth/login" -H 'Content-Type: application/json' \
     -d '{"email":"smoke@agentos.local","password":"wrong"}')
[ "$CODE" = "401" ] || fail "login sai phải 401, nhận HTTP $CODE"
pass "auth sai → 401"

CJAR=/tmp/agentos-smoke-cookies.txt
CODE=$(curl -s -o /dev/null -w '%{http_code}' -c "$CJAR" -X POST "$BASE/auth/login" \
  -H 'Content-Type: application/json' -d '{"email":"smoke@agentos.local","password":"smoke-pass-1"}')
[ "$CODE" = "200" ] || fail "login đúng phải 200, nhận HTTP $CODE"
grep -q agentos_session "$CJAR" || fail "login đúng nhưng không set cookie"
pass "auth đúng → 200 + cookie session"

CODE=$(curl -s -o /dev/null -w '%{http_code}' -b "$CJAR" "$BASE/auth/me")
[ "$CODE" = "200" ] || fail "/auth/me với cookie phải 200, nhận HTTP $CODE"
pass "/auth/me với cookie → 200"

echo "SMOKE OK"
