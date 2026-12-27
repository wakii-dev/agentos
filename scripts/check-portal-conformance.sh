#!/usr/bin/env bash
# PORTAL CONFORMANCE — luật 1: 1 DAG là nguồn sự thật duy nhất.
# FE + API endpoint phục vụ FE KHÔNG được tự derive trạng thái ngoài
# read-model dag_view.py. Check tĩnh greppable — fail-loud, exit 1.
# Wire: services/ui-v2 `npm run check:conformance` (trong check:fe).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
fail=0

# R1: 'stall'/'working' (seat state) chỉ được định nghĩa ở dag_view.py —
# module khác tự chế trạng thái = vi phạm luật 1.
hits=$(grep -rln --include='*.py' -e "'stall'" -e '"stall"' "$ROOT/services/api" \
  | grep -v __pycache__ || true)
# Ngoại lệ tạm: chat_workers.py pre-existing (SeatsRoster còn gọi /chat/workers)
# — port sang dag_view trong ticket D1 follow-up, xoá khỏi list khi xong.
bad=$(echo "$hits" | grep -v 'dag_view.py' | grep -v 'chat_workers.py' || true)
if [ -n "$bad" ]; then
  echo "❌ R1 seat-state 'stall' định nghĩa ngoài dag_view.py:" >&2
  echo "$bad" >&2
  fail=1
fi

# R2: api không derive trạng thái ticket/seat từ team-chat.db — module
# mở team-chat db chỉ được dùng cho messages/rooms (seam harness_watch).
state_from_chat=$(grep -rln --include='*.py' '_team_chat_db' "$ROOT/services/api" \
  | grep -v __pycache__ | grep -v harness_watch.py | grep -v harness_expand.py \
  | grep -v harness_invariants.py | grep -v dag_view.py || true)
if [ -n "$state_from_chat" ]; then
  echo "⚠️  R2 module lạ mở team-chat.db — soi tay có derive trạng thái không:" >&2
  echo "$state_from_chat" >&2
fi

# R3: FE không tự tính trạng thái seat từ chữ trong tin chat — status
# phải đến từ response dag_view (contracts).
fe_status=$(grep -rn --include='*.ts' --include='*.tsx' \
  -e "=== *'stall'" -e "'stall' *===" -e "=== *'working'" -e "'working' *===" \
  "$ROOT/services/ui-v2/src" || true)
if [ -n "$fe_status" ]; then
  echo "❌ R3 FE tự derive seat-state từ chuỗi — phải dùng response dag_view:" >&2
  echo "$fe_status" >&2
  fail=1
fi

# R4: FE không đụng sqlite/team-chat trực tiếp (chỉ qua api client).
fe_db=$(grep -rln --include='*.ts' --include='*.tsx' \
  -e 'sqlite' -e 'team-chat.db' -e 'orchestration.db' \
  "$ROOT/services/ui-v2/src" || true)
if [ -n "$fe_db" ]; then
  echo "❌ R4 FE đọc db trực tiếp — mọi state qua api client:" >&2
  echo "$fe_db" >&2
  fail=1
fi

if [ "$fail" -ne 0 ]; then
  echo "check:portal-conformance FAIL — luật 1 bị vi phạm" >&2
  exit 1
fi
echo "check:portal-conformance OK — 1 DAG, không state song song"
