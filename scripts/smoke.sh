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

# 3. auth flow (404 = P1 chưa làm — hợp lệ tới khi P1 ship, sau đó phải chặn 401)
CODE=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE/auth/login" -H 'Content-Type: application/json' \
     -d '{"email":"smoke@invalid","password":"wrong"}')
case "$CODE" in
  404) echo "  - /auth/login chưa có (P1 chưa ship) — bỏ qua" ;;
  401|400) pass "auth sai → chặn ($CODE)" ;;
  *) fail "login sai vẫn qua? HTTP $CODE" ;;
esac

echo "SMOKE OK"
