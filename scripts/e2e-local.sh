#!/usr/bin/env bash
# shellcheck disable=SC2329
#   ^ every lane runs through indirect dispatch (`"lane_$name"`) and `cleanup`
#     runs from a trap, so shellcheck's "function is never invoked" is wrong
#     here by construction. Nothing else in the file is suppressed.
#
# e2e-local.sh — ONE command that runs the whole local E2E suite against the
# kind cluster `agentos`, through the real ingress (rules.md §5.8).
#
# Usage:
#   make e2e-local                      # every lane (includes the ~8 min real-model lane)
#   make e2e-local-quick                # same minus the long real-model lanes
#   bash scripts/e2e-local.sh --only golden2,parity
#   bash scripts/e2e-local.sh --skip device2            # e.g. no GUI available
#   bash scripts/e2e-local.sh --list
#   bash scripts/e2e-local.sh --target eks --quick     # the dev EKS env (spec dev-env-eks T-5):
#       context eks-agentos-dev, an ingress port-forward on 127.0.0.1:9443/9080, every client
#       keeps https://$DEV_EKS_HOST (curl --connect-to, Chromium host-resolver-rules, python
#       dial — scripts/lib/e2e-target.sh); accounts from E2E_PASSWORD_FILE (default
#       tmp/dev-eks/secrets/e2e-users.json), tokens from the CI realm. Not on EKS: sso
#       (simulated IdP on a local Keycloak), teach_byot (kind DB DSN), external (zone not
#       deployed there); kb_lifecycle uses the realm's own kb/* groups (no provisioning).
#   bash scripts/e2e-local.sh --target eks --in-cluster --quick   # same lanes, run by a Job
#       INSIDE the cluster (2–5 ms/request instead of 0.5–0.8 s through the tunnel); image from
#       `scripts/deploy-fast.sh --target eks e2e`; run dir copied back to tmp/e2e-local/<run>/.
#
# Lanes (run SEQUENTIALLY on purpose: they share one cluster, one set of MCP
# mock fixtures and one Playwright install, so running them in parallel makes
# them fail on each other instead of on the product):
#
#   golden2     scripts/golden2-leave.sh                  Golden 2 "Xin nghỉ phép"
#   teach_byot  scripts/e2e/teach_byot_e2e.py             O-3…O-7 API outcomes
#   device1     scripts/e2e/device_e2e.py                 device/Cowork API outcomes
#   device2     scripts/e2e/device_browser_e2e.sh         extension in a real browser
#   device_recon scripts/e2e/device_recon_e2e.py          3+1 machine downloads → union → reconcile
#   parity      playwright --project=parity               v2 parity screens
#   sso         playwright --project=sso                  company SSO via the BFF against the
#                                                         simulated IdP (provision-idp-sim.py)
#   teach       playwright --project=teach                Dạy việc — REAL MODEL, ~8 min
#   kb          playwright --project=kb                   KB chat — REAL MODEL (if the
#                                                         project exists in the config)
#   kb_admin    playwright --project=kb-admin             KbAdmin 11 tabs + KB quality w2 —
#                                                         REAL MODEL (needs hr.* realm users)
#   kb_lifecycle playwright --project=kb-lifecycle        vòng đời Văn bản & FAQ 2 cấp, UC1–UC13 (spec
#                                                         kb-doc-faq-lifecycle T-10): Cấp 1/Cấp 2 thật của 2
#                                                         phòng ban (provision-kb-groups.py), job ngày chạy tay
#   kb_uat      playwright --project=kb-uat               KB UAT pack, automatable rows (R-8/R-9/
#                                                         R-10/R-11) — REAL MODEL, hr.* realm users
#   intent_chat scripts/e2e/intent_chat_e2e.py            intent golden, Portal + Cowork — REAL MODEL
#   mcp_admin   playwright --project=mcp-admin            "Kết nối hệ thống" admin (R-12)
#   mcp_onboarding scripts/e2e/mcp_onboarding_e2e.py      "Onboarding nhân sự mới" taught by chat,
#               + playwright --project=mcp-onboarding     run on the MCP mocks → golden (T-8)
#   teach_recorded scripts/e2e/teach_recorded_e2e.py      recorded steps taught end to end on mock
#               (+ playwright --project=teach-recorded,   sites: map over 3 accounts/profiles, test
#                invoked by the driver)                   replay, schedule + expired sessions, FPT
#                                                         Chat stub (spec teach-recorded-workflow-e2e)
#   teach_recorded_generic  same driver, --variant warehouse — a second domain (R-17)
#   mcp_credentials playwright --project=mcp-credentials  "Kết nối của tôi": PAT → publish refused →
#                                                         bind each step → publish (mcp-enabler T-7)
#   capability_review playwright --project=capability-review  capability cards review (registry T-4b)
#   intent_settings playwright --project=intent-settings  admin "Định tuyến ý định": save margin → audit
#   reference_tables playwright --project=reference-tables admin "Bảng tra cứu": edit cell → new version (needs a seeded pack table)
#   factory_admin   playwright --project=factory-admin    registry per environment + X1 Kết nối per tenant (needs seeded factory packs)
#   factory     scripts/e2e/factory_e2e.py                digital-worker factory (T-8): a v2 pack
#                                                         with a ticket trigger on the mock Jira →
#                                                         owner PAT bind → publish → poll → approval
#                                                         → L2 notify, acting as the owner + golden
#   external    scripts/e2e/external_e2e.py               external MCP zone (mcp-external-gateway T-12):
#               (+ playwright --project=external,         vendor profiles → "Kết nối" (Portal + API) →
#                invoked by the driver)                   refresh → read/approved reply/DM through the
#                                                         external gateway on the in-zone vendor mock +
#                                                         the §Verification security checks (R-2…R-12)
#   sheet_row_enrich scripts/e2e/sheet_row_enrich_e2e.py  Cowork: drop a sheet of links in chat →
#                                                         plan → allow the site → each row's page
#                                                         read in a real Chromium → updated copy
#                                                         (3 REAL public links + 200 synthetic rows;
#                                                         spec cowork-sheet-row-enrich, needs internet)
#
# `--quick` drops `teach`, `kb`, `kb_admin`, `kb_uat`, `intent_chat` (the real-model lanes) and the two
# `teach_recorded*` lanes (each waits for a scheduled firing) and `sheet_row_enrich` (opens
# real public pages on the internet); everything else runs.
#
# What this script adds over running the seven commands by hand:
#   1. Pre-flight that FAILS LOUD instead of letting a lane report a cluster
#      stall as a product bug: pods Running, /api/healthz + /bff/healthz 200
#      within 3s, and the Postgres port-forward `teach_byot_e2e.py` reads.
#   2. The known kind heal runbook (TD-0575 / TD-0463): kindnet pod delete →
#      recheck → coredns + agentos-bff rollout restart → recheck. Out of moves
#      ⇒ exit with the runbook, never a silent skip.
#   3. One retry — exactly one — for a lane whose failure is infrastructure
#      (504 / ECONNREFUSED / DNS / login timeout) AND only after a heal. A
#      PRODUCT failure is never retried: that would hide a flaky regression.
#   4. Per-lane log under tmp/e2e-local/<ts>/ plus one summary table, so the
#      numbers can be pasted into a handoff without re-running anything.
#
# ⚠ AgentOps v2 is LIVE on this machine (cluster/ns `ho-agentops`, host ports
#   80/443) and is often the CURRENT kubectl context. Every call here pins
#   --context kind-agentos, and assert_v3_target below refuses to run if any
#   target names v2 — same guard as scripts/deploy-fast.sh.
#
# NOT set -e on purpose: a failing lane must be recorded and summarised, not
# abort the run.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT" || exit 1

CLUSTER_NAME="${KIND_CLUSTER_NAME:-agentos}"
APP_NS="${APP_NAMESPACE:-agentos}"
INFRA_NS="${INFRA_NAMESPACE:-agentos-infra}"

# --target first: the guard below and every URL depend on it (scripts/lib/e2e-target.sh).
E2E_TARGET="kind"
_prev=""
for _a in "$@"; do
  [ "$_prev" = "--target" ] && E2E_TARGET="$_a"
  case "$_a" in --target=*) E2E_TARGET="${_a#--target=}" ;; esac
  _prev="$_a"
done
# shellcheck source=lib/e2e-target.sh
. "$REPO_ROOT/scripts/lib/e2e-target.sh"
e2e_target_init
KCTX="$E2E_KCTX"
HOST="$E2E_HOST"
# Lanes that cannot run on the dev EKS env (see the header).
EKS_UNSUPPORTED="sso teach_byot external"
# 3s per the brief: a healthy ingress answers /healthz in well under 300ms, so
# anything slower is the stall this script is here to heal, not normal latency.
HEALTH_TIMEOUT="${E2E_HEALTH_TIMEOUT:-3}"
HEAL_SETTLE="${E2E_HEAL_SETTLE:-6}"

PY="${PY:-$REPO_ROOT/.venv/bin/python}"
# A git worktree has no .venv of its own: use the main checkout's (TD-2320), else python3.
[ -x "$PY" ] || PY="$(cd "$REPO_ROOT" && cd "$(git rev-parse --git-common-dir 2>/dev/null || echo .)/.." && pwd)/.venv/bin/python"
[ -x "$PY" ] || PY="python3"
# Playwright + the extension harness run on the repo's Node 20 lane (same
# default as scripts/e2e/device_browser_e2e.sh); fall back to whatever `node`
# is on PATH when that nvm install is absent.
NODE_BIN="${E2E_NODE_BIN:-$HOME/.nvm/versions/node/v20.20.2/bin}"
[ -d "$NODE_BIN" ] || NODE_BIN=""

UI_DIR="$REPO_ROOT/services/ui-v2"
PW_CONFIG="$UI_DIR/playwright.config.ts"
PW_BASE_URL="${PLAYWRIGHT_BASE_URL:-$E2E_ORIGIN}"
DSN_FILE="${E2E_DSN_FILE:-$HOME/.agentos/v3-local-dsn}"

say()  { printf "\033[1;36m==>\033[0m %s\n" "$*"; }
ok()   { printf "\033[1;32m ✓\033[0m %s\n" "$*"; }
warn() { printf "\033[1;33m !\033[0m %s\n" "$*" >&2; }
err()  { printf "\033[1;31m ✗\033[0m %s\n" "$*" >&2; }
note() { printf "      · %s\n" "$*"; }

# ─── HARD GUARD: never touch AgentOps v2 ─────────────────────────────────────
assert_v3_target() {
  local blob="${CLUSTER_NAME}|${APP_NS}|${INFRA_NS}|${KCTX}"
  case "$blob" in
    *agentops*)
      err "refusing to run: a target contains 'agentops' (AgentOps v2) → $blob"
      err "  This script only tests AgentOS v3 (cluster/ns 'agentos')."
      exit 1 ;;
  esac
  if [ "$E2E_TARGET" = "eks" ]; then
    # shellcheck source=lib/sandbox-targets.sh
    . "$REPO_ROOT/scripts/lib/sandbox-targets.sh"
    assert_sandbox_context "$KCTX" "$APP_NS" "$INFRA_NS"
    return 0
  fi
  [ "$KCTX" = "kind-agentos" ] || { err "kube context must be 'kind-agentos', got '$KCTX'."; exit 1; }
  [ "$CLUSTER_NAME" = "agentos" ] || { err "kind cluster must be 'agentos', got '$CLUSTER_NAME'."; exit 1; }
  [ "$APP_NS" = "agentos" ] || { err "namespace must be 'agentos', got '$APP_NS'."; exit 1; }
  local ctx_cluster
  ctx_cluster="$(kubectl config view -o jsonpath="{.contexts[?(@.name==\"$KCTX\")].context.cluster}" 2>/dev/null || true)"
  if [ -n "$ctx_cluster" ] && [ "$ctx_cluster" != "kind-agentos" ]; then
    err "context '$KCTX' resolves to cluster '$ctx_cluster', expected kind-agentos."; exit 1
  fi
}
assert_v3_target
# shellcheck source=lib/kube-retry.sh
. "$REPO_ROOT/scripts/lib/kube-retry.sh"
kc() { kube_run "$KCTX" "$@"; }
# --in-cluster (eks only): hand the SAME lane loop to a Job inside the cluster; the Mac only
# launches + collects (scripts/lib/e2e-incluster.sh). Everything below runs inside that pod.
_ic=0; _fwd=(); _prev=""
for _a in "$@"; do
  case "$_a" in --in-cluster) _ic=1 ;; --target|--target=*) ;; *) [ "$_prev" = "--target" ] || _fwd+=("$_a") ;; esac
  _prev="$_a"
done
case " $* " in *" --list "*|*" -h "*|*" --help "*) _ic=0 ;; esac
if [ "$_ic" -eq 1 ]; then
  [ "$E2E_TARGET" = "eks" ] || { err "--in-cluster needs --target eks"; exit 2; }
  # shellcheck source=lib/e2e-incluster.sh
  . "$REPO_ROOT/scripts/lib/e2e-incluster.sh"
  e2e_incluster_launch ${_fwd[@]+"${_fwd[@]}"}
  exit $?
fi

# ─── lanes ───────────────────────────────────────────────────────────────────
LANES_ALL="golden2 teach_byot device1 device2 device_recon parity sso teach kb kb_admin kb_uat kb_lifecycle intent_chat mcp_admin mcp_onboarding teach_recorded teach_recorded_generic factory mcp_credentials capability_review intent_settings reference_tables factory_admin sheet_row_enrich external"
# mcp_admin / mcp_onboarding are deterministic (no model turn: the onboarding analysis is
# a fixture double), so they belong to the quick set too.
LANES_QUICK="golden2 teach_byot device1 device2 device_recon parity sso mcp_admin mcp_onboarding factory mcp_credentials capability_review intent_settings external"

pw_run() { # pw_run <project>
  cd "$UI_DIR" || return 1
  if [ -n "$NODE_BIN" ]; then PATH="$NODE_BIN:$PATH"; export PATH; fi
  PLAYWRIGHT_BASE_URL="$PW_BASE_URL" npx playwright test --project="$1"
}

lane_golden2()    { bash "$REPO_ROOT/scripts/golden2-leave.sh"; }
lane_teach_byot() { "$PY" "$REPO_ROOT/scripts/e2e/teach_byot_e2e.py"; }
lane_device1()    { "$PY" "$REPO_ROOT/scripts/e2e/device_e2e.py"; }
lane_device2()    { bash "$REPO_ROOT/scripts/e2e/device_browser_e2e.sh"; }
lane_device_recon() { "$PY" -u "$REPO_ROOT/scripts/e2e/device_recon_e2e.py"; }
lane_intent_chat()  { "$PY" -u "$REPO_ROOT/scripts/e2e/intent_chat_e2e.py"; }
lane_factory()      { "$PY" -u "$REPO_ROOT/scripts/e2e/factory_e2e.py"; }
lane_external()     { "$PY" -u "$REPO_ROOT/scripts/e2e/external_e2e.py"; }
# The driver seeds an UNPUBLISHED personal workflow (factory pack, no trigger) owned by
# finance.lead; the Portal half registers a PAT, sees publish refused, binds, publishes.
lane_mcp_credentials() {
  local wf
  wf="$("$PY" "$REPO_ROOT/scripts/e2e/factory_e2e.py" --seed-mc | tail -1)" || return 1
  E2E_MC_WORKFLOW_ID="$wf" pw_run mcp-credentials
}
lane_capability_review() { pw_run capability-review; }
lane_intent_settings() { pw_run intent-settings; }
lane_reference_tables() { pw_run reference-tables; }
lane_factory_admin() { pw_run factory-admin; }
lane_parity()     { pw_run parity; }
# The simulated company IdP is dev infra the lane needs; the provisioner is
# idempotent and refuses any non-local Keycloak, so (re)applying it first makes a
# fresh cluster pass without a manual step.
#
# The spec also reads Keycloak's OWN session count (spec v3-identity-access-layer R-6a:
# "logout ⇒ 0 sessions"), so the lane hands Playwright an admin port-forward to
# svc/keycloak and the kind admin password from Secret `keycloak` — as env only, never
# printed, never on argv. The forward is this lane's own and dies with it.
lane_sso() {
  "$PY" "$REPO_ROOT/infra/keycloak/provision-idp-sim.py" --apply &&
    "$PY" "$REPO_ROOT/infra/keycloak/provision-bff-client.py" --apply || return 1
  local port pid i=1 rc kc_pass
  port="$("$PY" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
  # `kubectl` directly (not `kc`): `$!` must be kubectl itself — see start_pg_forward.
  kubectl --context "$KCTX" port-forward -n "$INFRA_NS" svc/keycloak "$port:80" \
    >"$LOG_DIR/sso-keycloak-forward.log" 2>&1 &
  pid=$!
  until tcp_open "$port"; do
    if [ "$i" -gt 20 ] || ! kill -0 "$pid" 2>/dev/null; then
      echo "keycloak admin port-forward never came up — $LOG_DIR/sso-keycloak-forward.log" >&2
      kill "$pid" >/dev/null 2>&1; return 1
    fi
    sleep 1; i=$((i + 1))
  done
  kc_pass="$(kc get secret keycloak -n "$INFRA_NS" -o jsonpath='{.data.admin-password}' | base64 -d)"
  if [ -z "$kc_pass" ]; then
    echo "Secret keycloak/admin-password unreadable in ns $INFRA_NS" >&2
    kill "$pid" >/dev/null 2>&1; return 1
  fi
  E2E_KC_ADMIN_URL="http://127.0.0.1:$port" E2E_KC_ADMIN_PASSWORD="$kc_pass" pw_run sso
  rc=$?
  kill "$pid" >/dev/null 2>&1; wait "$pid" >/dev/null 2>&1
  return "$rc"
}
lane_teach()      { pw_run teach; }
lane_kb()         { pw_run kb; }
lane_kb_admin()   { pw_run kb-admin; }
# The OCR rows (R-8) need the worker to hand page images to the vision tier, which the
# product only does for an https URL on an allow-listed host (`ai/image_fetch.
# can_deliver_image`). Ask the worker itself, with that same rule, on the URL it would
# sign for an OCR page (prints only ok/no — never the URL, it carries a signature). When
# it cannot, the OCR test is reported SKIPPED with the reason ("Không kiểm được"), never
# passed; any other answer leaves the OCR test mandatory.
kb_uat_ocr_probe() {
  kc exec -n "$APP_NS" deploy/agentos-worker -c worker -- python -c '
from services.api.config import get_s3_bucket
from services.infra.s3_client import get_s3_presign_client
from services.runtime.ai.image_fetch import can_deliver_image
url = get_s3_presign_client().generate_presigned_url(
    "get_object", Params={"Bucket": get_s3_bucket(), "Key": "kb/e2e/ocr/page-0001.jpg"},
    ExpiresIn=60)
print("ok" if can_deliver_image(url) else "no")' 2>/dev/null | tail -1
}
lane_kb_uat() {
  local probe
  probe="$(kb_uat_ocr_probe)"
  case "$probe" in
    ok) unset E2E_KB_UAT_OCR ;;
    no) export E2E_KB_UAT_OCR="unavailable: worker không giao được ảnh trang OCR cho model (URL ký không phải https / host ngoài AGENTOS_IMAGE_HOST_ALLOWLIST)"
        echo "kb_uat: OCR rows R-8 = Không kiểm được on this cluster — $E2E_KB_UAT_OCR" >&2 ;;
    *)  echo "kb_uat: OCR probe gave no answer ('$probe') — OCR rows stay mandatory" >&2 ;;
  esac
  pw_run kb-uat
}
# ADR-0097: Cấp 1 / Cấp 2 per department come from the token's kb/<dept>/<level> groups —
# (re)applying the idempotent kind preset first makes a fresh cluster pass without a manual
# step (same as install-all.sh 7b2). The OCR probe of kb_uat decides whether UC3/UC4 run.
lane_kb_lifecycle() {
  # eks: the CI realm owns the kb/* groups of its accounts — nothing to provision here.
  if [ "$E2E_TARGET" = "kind" ]; then
    "$PY" "$REPO_ROOT/infra/keycloak/provision-kb-groups.py" --apply \
      --context "$KCTX" --namespace "$INFRA_NS" --realm agentos || return 1
  fi
  local probe
  probe="$(kb_uat_ocr_probe)"
  if [ "$probe" = "no" ]; then
    export E2E_KB_UAT_OCR="unavailable: worker không giao được ảnh trang OCR cho model"
  else
    unset E2E_KB_UAT_OCR
  fi
  pw_run kb-lifecycle
}
lane_mcp_admin()  { pw_run mcp-admin; }
# The driver runs everything (mock sites + a real Chromium per browser profile beside it) and
# invokes its own Playwright project (`teach-recorded`) once a run has finished, because the
# Portal half needs the ids the driver just created.
lane_teach_recorded() {
  [ -z "$NODE_BIN" ] || PATH="$NODE_BIN:$PATH"
  "$PY" -u "$REPO_ROOT/scripts/e2e/teach_recorded_e2e.py" --variant einvoice
}
lane_teach_recorded_generic() {
  [ -z "$NODE_BIN" ] || PATH="$NODE_BIN:$PATH"
  "$PY" -u "$REPO_ROOT/scripts/e2e/teach_recorded_e2e.py" --variant warehouse
}
# One driver: the simulated Cowork host replays every row in a real Chromium (Python
# Playwright; `E2E_CHROMIUM_EXECUTABLE` overrides the build) — no Portal half.
lane_sheet_row_enrich() {
  "$PY" -u "$REPO_ROOT/scripts/e2e/sheet_row_enrich_e2e.py"
}
# The driver first (catalog refresh + allow-list, then teach → run → golden on the mocks),
# then the UI half. Both must pass; the UI half runs even when the driver failed so one
# red does not hide the other, and the lane exits with the first non-zero code.
lane_mcp_onboarding() {
  local rc=0 pw=0
  "$PY" -u "$REPO_ROOT/scripts/e2e/mcp_onboarding_e2e.py" || rc=$?
  if has_pw_project mcp-onboarding; then
    ( pw_run mcp-onboarding ) || pw=$?
    [ "$rc" -ne 0 ] || rc="$pw"
  else
    echo "playwright project 'mcp-onboarding' not found in services/ui-v2/playwright.config.ts — UI half skipped" >&2
  fi
  return "$rc"
}

has_pw_project() { # has_pw_project <name> → 0 when playwright.config.ts declares it
  grep -qE "name:[[:space:]]*\"$1\"" "$PW_CONFIG" 2>/dev/null
}

lane_desc() {
  case "$1" in
    golden2)    echo "Golden 2 · Xin nghỉ phép (scripts/golden2-leave.sh)" ;;
    teach_byot) echo "Dạy việc + BYOT O-3…O-7 (API, qua ingress)" ;;
    device1)    echo "Device/Cowork outcomes (API)" ;;
    device2)    echo "Extension replay in a real browser (headed)" ;;
    device_recon) echo "3+1 machine downloads → union → reconcile (API)" ;;
    intent_chat) echo "Intent golden · Portal + Cowork (REAL MODEL)" ;;
    mcp_admin)  echo "Playwright · Kết nối hệ thống (MCP admin, R-12)" ;;
    mcp_credentials) echo "Playwright · Kết nối của tôi: PAT → gắn từng bước → phát hành" ;;
    capability_review) echo "Playwright · Năng lực & thẻ mô tả (duyệt thẻ)" ;;
    intent_settings) echo "Playwright · Định tuyến ý định: lưu khoảng cách → kiểm toán" ;;
    reference_tables) echo "Playwright · Bảng tra cứu: sửa ô → phiên bản mới + kiểm toán" ;;
    factory_admin) echo "Playwright · Địa chỉ hệ thống theo môi trường + Kết nối theo đơn vị (X1)" ;;
    external)   echo "Vùng MCP ngoài: hồ sơ hãng → Kết nối → đọc / trả lời công khai / tin trực tiếp đã duyệt + kiểm bảo mật (API + Playwright)" ;;
    factory)    echo "Nhà máy nhân viên số: gói v2 + trigger ticket + PAT chủ + duyệt + golden (API)" ;;
    mcp_onboarding) echo "Onboarding nhân sự mới: chat → MCP + Cowork + duyệt → golden (API + Playwright)" ;;
    teach_recorded) echo "Dạy quy trình có bước ghi: chạy thử, map 3 hồ sơ, lịch + phiên hết hạn, FPT Chat (API + Playwright)" ;;
    teach_recorded_generic) echo "Như teach_recorded, miền thứ hai (tồn kho ↔ sổ kho, R-17)" ;;
    sheet_row_enrich) echo "Cowork: file link → kế hoạch → cho phép trang → đọc từng dòng (Chromium thật) → bản sao" ;;
    parity)     echo "Playwright · v2 parity screens" ;;
    sso)        echo "Playwright · SSO công ty qua BFF (IdP giả lập idp-sim)" ;;
    teach)      echo "Playwright · Dạy việc (REAL MODEL, ~8 min)" ;;
    kb)         echo "Playwright · KB chat (REAL MODEL)" ;;
    kb_admin)   echo "Playwright · KbAdmin 11 tabs + KB quality w2 (REAL MODEL)" ;;
    kb_uat)     echo "Playwright · KB UAT pack, automatable rows (REAL MODEL)" ;;
    kb_lifecycle) echo "Playwright · vòng đời Văn bản & FAQ 2 cấp, UC1–UC13" ;;
    *)          echo "?" ;;
  esac
}

in_list() { # in_list <needle> <space-separated list>
  case " $2 " in *" $1 "*) return 0 ;; esac
  return 1
}

# ─── args ────────────────────────────────────────────────────────────────────
QUICK=0; ONLY=""; SKIP=""
usage() {
  # Marker-based, not line numbers: the header above is the only help text, and
  # a line-range would silently drift the first time a comment is added.
  awk '/^# e2e-local\.sh —/,/^# `--quick` drops/' "${BASH_SOURCE[0]}" \
    | sed 's/^# \{0,1\}//'
  exit 0
}
while [ $# -gt 0 ]; do
  case "$1" in
    --quick) QUICK=1 ;;
    --target) shift ;;          # consumed above
    --target=*) ;;
    --in-cluster) ;;            # handled above (only reached with --list/--help)
    --only)  ONLY="${2:-}"; shift ;;
    --only=*) ONLY="${1#--only=}" ;;
    --skip)  SKIP="${2:-}"; shift ;;
    --skip=*) SKIP="${1#--skip=}" ;;
    --list)
      for l in $LANES_ALL; do
        printf '  %-11s %s%s%s\n' "$l" "$(lane_desc "$l")" \
          "$(in_list "$l" "$LANES_QUICK" || printf '  [full run only]')" \
          "$([ "$E2E_TARGET" = eks ] && in_list "$l" "$EKS_UNSUPPORTED" && printf '  [not on eks]')"
      done
      exit 0 ;;
    -h|--help) usage ;;
    *) err "unknown arg: $1 (try --help)"; exit 2 ;;
  esac
  shift
done

SELECTED=""
if [ -n "$ONLY" ]; then
  for l in $(printf '%s' "$ONLY" | tr ',' ' '); do
    in_list "$l" "$LANES_ALL" || { err "unknown lane in --only: $l (--list to see them)"; exit 2; }
    SELECTED="$SELECTED $l"
  done
else
  SELECTED="$([ "$QUICK" -eq 1 ] && echo "$LANES_QUICK" || echo "$LANES_ALL")"
fi
if [ -n "$SKIP" ]; then
  KEPT=""
  for l in $(printf '%s' "$SKIP" | tr ',' ' '); do
    in_list "$l" "$LANES_ALL" || { err "unknown lane in --skip: $l"; exit 2; }
  done
  for l in $SELECTED; do
    in_list "$l" "$(printf '%s' "$SKIP" | tr ',' ' ')" || KEPT="$KEPT $l"
  done
  SELECTED="$KEPT"
fi
# Playwright-only lanes are optional: each is kept only when the config really
# declares its project, so a config change degrades to "skipped", not a red lane.
# (mcp_onboarding is NOT here: its driver half always runs; the lane itself skips
# a missing UI project with a warning.)
for pair in kb:kb kb_admin:kb-admin kb_uat:kb-uat kb_lifecycle:kb-lifecycle mcp_admin:mcp-admin; do
  lane="${pair%%:*}"; project="${pair#*:}"
  if in_list "$lane" "$SELECTED" && ! has_pw_project "$project"; then
    warn "playwright project '$project' not found in services/ui-v2/playwright.config.ts — skipping lane $lane"
    KEPT=""; for l in $SELECTED; do [ "$l" = "$lane" ] || KEPT="$KEPT $l"; done; SELECTED="$KEPT"
  fi
done
if [ "$E2E_TARGET" = "eks" ]; then
  KEPT=""
  for l in $SELECTED; do
    if in_list "$l" "$EKS_UNSUPPORTED"; then
      [ -z "$ONLY" ] || { err "lane $l does not run on --target eks (see --help)"; exit 2; }
      warn "lane $l does not run on --target eks — skipped"
    else
      KEPT="$KEPT $l"
    fi
  done
  SELECTED="$KEPT"
fi
SELECTED="$(printf '%s' "$SELECTED" | tr -s ' ' | sed 's/^ //;s/ $//')"
[ -n "$SELECTED" ] || { err "no lanes selected"; exit 2; }

TS="$(date +%Y%m%d-%H%M%S)"
# $$ in the name because two runs started in the same second (an --only probe
# next to a long run) would otherwise share a directory and overwrite each
# other's lane logs — i.e. destroy the evidence this script exists to produce.
LOG_DIR="$REPO_ROOT/tmp/e2e-local/$TS-$$"   # tmp/ is gitignored (verified)
mkdir -p "$LOG_DIR"

# ─── cleanup: the port-forward must not outlive the run ──────────────────────
PF_PID=""
SAMPLER_PID=0
# shellcheck disable=SC2329  # invoked by the EXIT/INT/TERM trap below
cleanup() {
  # Port-forward first: it is the process that would outlive the run and hold
  # :5435 against the next one.
  if [ -n "$PF_PID" ]; then
    kill "$PF_PID" >/dev/null 2>&1
    wait "$PF_PID" >/dev/null 2>&1
    PF_PID=""
  fi
  e2e_pf_stop
  sampler_stop
}
trap cleanup EXIT INT TERM

# ─── health through the ingress ──────────────────────────────────────────────
probe() { # probe <path> → prints the HTTP code; exit 0 only on 200
  local code
  code="$(curl -sk -o /dev/null -w '%{http_code}' -m "$HEALTH_TIMEOUT" \
    "${E2E_CURL_MAP[@]}" "$E2E_ORIGIN$1" 2>/dev/null)"
  printf '%s' "${code:-000}"
  [ "$code" = "200" ]
}

health_once() { # health_once [quiet] → 0 when BOTH probes are 200
  local quiet="${1:-}" path code bad=0
  for path in /api/healthz /bff/healthz; do
    code="$(probe "$path")" || {
      bad=1
      [ "$quiet" = quiet ] || warn "$E2E_ORIGIN$path → ${code} (want 200 within ${HEALTH_TIMEOUT}s)"
    }
  done
  return "$bad"
}

health_wait() { # health_wait <attempts> [quiet]
  local n="$1" quiet="${2:-}" i=1
  while [ "$i" -le "$n" ]; do
    health_once "$quiet" && return 0
    i=$((i + 1)); [ "$i" -le "$n" ] && sleep 3
  done
  return 1
}

# ─── the known heal runbook (TD-0575 / TD-0463) ──────────────────────────────
# kind's kindnet CNI stalls pod networking / pod DNS under load on this machine:
# the ingress then 504s on /bff/* and pods report "Temporary failure in name
# resolution". Both have been reproduced and both are fixed by a restart — this
# is the documented remedy, not a workaround for a product bug.
HEALS=0
heal_cluster() {
  HEALS=$((HEALS + 1))
  if [ "$E2E_TARGET" = "eks" ]; then
    # No kindnet on EKS; the one local moving part is the ingress port-forward (it dies
    # with an idle or reset stream). Re-open it once; anything else is a real finding.
    say "heal #$HEALS (eks): re-open the ingress port-forward"
    e2e_pf_stop
    e2e_pf_start "$LOG_DIR/ingress-forward.log" && health_wait 3 quiet && { ok "healthy again"; return 0; }
    err "out of moves on eks: ingress not answering 200 through the port-forward ($LOG_DIR/ingress-forward.log)"
    return 1
  fi
  say "healing the cluster (heal #$HEALS) — known kindnet stall, TD-0575"
  note "kubectl delete pod -n kube-system -l app=kindnet"
  kc delete pod -n kube-system -l app=kindnet --wait=false >>"$LOG_DIR/heal.log" 2>&1
  kc -n kube-system rollout status ds/kindnet --timeout=120s >>"$LOG_DIR/heal.log" 2>&1
  sleep "$HEAL_SETTLE"
  if health_wait 3 quiet; then ok "healthy again after the kindnet restart"; return 0; fi

  note "still unhealthy → rollout restart deploy/coredns + deploy/agentos-bff"
  {
    kc -n kube-system rollout restart deploy/coredns
    kc -n "$APP_NS" rollout restart deploy/agentos-bff
    kc -n kube-system rollout status deploy/coredns --timeout=180s
    kc -n "$APP_NS" rollout status deploy/agentos-bff --timeout=180s
  } >>"$LOG_DIR/heal.log" 2>&1
  sleep "$HEAL_SETTLE"
  if health_wait 5 quiet; then ok "healthy again after coredns + agentos-bff"; return 0; fi

  err "out of moves: the ingress is still not answering 200 on /api/healthz + /bff/healthz"
  err "  tried: kindnet pod delete → coredns restart → agentos-bff restart (TD-0575)"
  err "  next:  kubectl --context $KCTX get pods -A | grep -v Running"
  err "         kubectl --context $KCTX logs -n ingress-nginx deploy/ingress-nginx-controller --tail=50"
  err "         ./scripts/deploy-fast.sh            # if a pod runs a stale image"
  err "  heal log: $LOG_DIR/heal.log"
  return 1
}

# ─── pre-flight ──────────────────────────────────────────────────────────────
need_pg_forward() { in_list teach_byot "$SELECTED"; }
need_playwright() {
  in_list parity "$SELECTED" || in_list sso "$SELECTED" || in_list teach "$SELECTED" || in_list kb "$SELECTED" \
    || in_list kb_admin "$SELECTED" || in_list kb_uat "$SELECTED" || in_list kb_lifecycle "$SELECTED" \
    || in_list mcp_admin "$SELECTED" \
    || in_list mcp_onboarding "$SELECTED" \
    || in_list teach_recorded "$SELECTED" || in_list teach_recorded_generic "$SELECTED"
}

dsn_port() { # the local port teach_byot_e2e.py will dial, read from the DSN
  local p                                    # (never prints the DSN itself)
  p="$(sed -E 's#^.*@[^:/]*:([0-9]+)/.*$#\1#' "$DSN_FILE" 2>/dev/null | head -1)"
  case "$p" in ''|*[!0-9]*) p=5435 ;; esac
  printf '%s' "$p"
}

tcp_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

start_pg_forward() {
  local port="$1" i=1
  if tcp_open "$port"; then
    note "127.0.0.1:$port already accepts connections — reusing that forward"
    return 0
  fi
  # `kubectl` directly, NOT the `kc` helper: backgrounding a shell FUNCTION puts
  # a subshell between us and kubectl, so `$!` is the subshell and `kill $!`
  # leaves an orphaned port-forward holding :5435 for the next run (observed
  # 2026-10-19: pid 50142 killed, kubectl 50144 reparented to init).
  kubectl --context "$KCTX" port-forward -n "$INFRA_NS" pod/postgres-postgresql-0 \
    "$port:5432" >"$LOG_DIR/port-forward.log" 2>&1 &
  PF_PID=$!
  while [ "$i" -le 20 ]; do
    tcp_open "$port" && { ok "postgres port-forward up on 127.0.0.1:$port (pid $PF_PID, killed on exit)"; return 0; }
    kill -0 "$PF_PID" 2>/dev/null || break
    sleep 1; i=$((i + 1))
  done
  err "port-forward to postgres on :$port never came up — see $LOG_DIR/port-forward.log"
  PF_PID=""
  return 1
}

preflight() {
  local missing=0 notready
  for tool in kubectl curl; do
    command -v "$tool" >/dev/null || { err "$tool not in PATH"; missing=1; }
  done
  if need_playwright; then
    if [ -n "$NODE_BIN" ]; then
      [ -x "$NODE_BIN/npx" ] || { err "npx not found in $NODE_BIN (set E2E_NODE_BIN)"; missing=1; }
    else
      command -v npx >/dev/null || { err "npx not in PATH (Playwright lanes need Node)"; missing=1; }
    fi
    [ -d "$UI_DIR/node_modules/@playwright/test" ] \
      || { err "@playwright/test missing — run: (cd services/ui-v2 && npm install)"; missing=1; }
  fi
  [ "$missing" -eq 0 ] || exit 1

  kc get ns "$APP_NS" >/dev/null 2>&1 || {
    err "namespace '$APP_NS' not found on context '$KCTX'"
    err "  bring the cluster up: bash infra/helm/bootstrap/install-all.sh"; exit 1; }

  # Pods: STATUS Running AND every container ready. A 0/1-Ready pod answers
  # nothing, so reporting it here is the difference between "the cluster is not
  # up yet" and seven red lanes.
  notready="$(kc get pods -n "$APP_NS" --no-headers 2>/dev/null \
    | grep -v Terminating \
    | awk '{split($2,r,"/"); if ($3 != "Running" || r[1] != r[2]) print "        - "$1" "$2" "$3}')"
  if [ -n "$notready" ]; then
    warn "pods in ns $APP_NS that are not Running+Ready:"
    printf '%s\n' "$notready" >&2
  else
    ok "all pods in ns $APP_NS are Running and Ready"
  fi

  if [ "$E2E_TARGET" = "eks" ]; then
    e2e_pf_start "$LOG_DIR/ingress-forward.log" || exit 1
    ok "ingress port-forward 127.0.0.1:$E2E_DIAL_PORT/$E2E_S3_DIAL_PORT → $KCTX ingress-nginx (killed on exit)"
  fi
  if health_wait 1; then
    ok "ingress healthy: /api/healthz + /bff/healthz 200 in <${HEALTH_TIMEOUT}s"
  else
    warn "ingress not healthy on the first probe — applying the heal runbook"
    heal_cluster || exit 1
  fi

  if need_pg_forward; then
    if [ ! -f "$DSN_FILE" ]; then
      err "missing $DSN_FILE — scripts/e2e/teach_byot_e2e.py reads its DSN from there."
      err "  create it once (password stays out of the shell history / this log):"
      err "    mkdir -p \"\$(dirname $DSN_FILE)\" && printf 'postgresql://<user>:<pw>@127.0.0.1:5435/agentos' > $DSN_FILE"
      err "  or run without that lane: bash scripts/e2e-local.sh --skip teach_byot"
      exit 1
    fi
    start_pg_forward "$(dsn_port)" || exit 1
  fi
}

# ─── result bookkeeping ──────────────────────────────────────────────────────
R_NAME=(); R_STATUS=(); R_CHECKS=(); R_SECS=(); R_LOG=(); R_NOTE=()

strip_ansi() { sed $'s/\033\[[0-9;]*[a-zA-Z]//g' "$1" 2>/dev/null; }

lane_checks() { # lane_checks <log> → "N/M" or "-"
  local log="$1" plain hit p f
  plain="$(strip_ansi "$log")"
  # 1. device lanes: "48/48 checks passed"
  hit="$(printf '%s\n' "$plain" | grep -oE '[0-9]+/[0-9]+ checks passed' | tail -1 | awk '{print $1}')"
  [ -n "$hit" ] && { printf '%s' "$hit"; return; }
  # 2. golden2 / teach_byot: one "[id] PASS|FAIL …" line per assertion
  p="$(printf '%s\n' "$plain" | grep -cE '^\[[^]]+\] PASS ')"
  f="$(printf '%s\n' "$plain" | grep -cE '^\[[^]]+\] FAIL ')"
  if [ "$((p + f))" -gt 0 ]; then printf '%s/%s' "$p" "$((p + f))"; return; fi
  # 3. Playwright: "20 passed (16.7s)" / "2 failed"
  p="$(printf '%s\n' "$plain" | grep -oE '[0-9]+ passed' | tail -1 | awk '{print $1}')"
  f="$(printf '%s\n' "$plain" | grep -oE '[0-9]+ (failed|flaky)' | tail -1 | awk '{print $1}')"
  p="${p:-0}"; f="${f:-0}"
  if [ "$((p + f))" -gt 0 ]; then printf '%s/%s' "$p" "$((p + f))"; return; fi
  printf '%s' "-"
}

# Transport-level strings only. A product assertion failing prints a Vietnamese
# message or a "[id] FAIL …" line and matches none of these — which is why a
# product failure is never retried.
INFRA_SIGNATURE='504 Gateway|HTTP 504| 504 |-> 504|502 Bad Gateway|ECONNREFUSED|ECONNRESET|connection refused|upstream timed out|Temporary failure in name resolution|failed to resolve host|dev login failed|login failed for|Max retries exceeded|Read timed out|ReadTimeout|net::ERR_CONNECTION|net::ERR_EMPTY_RESPONSE|net::ERR_TIMED_OUT|ingress .*not healthy|ingress .*is not ok'

# ─── health sampler: watch the cluster WHILE a lane runs ─────────────────────
# Why this exists (observed 2026-10-19, run tmp/e2e-local/20261019-113606): a
# kindnet stall degraded the cluster mid-lane. Golden 2 printed no transport
# string at all — its token checks started answering 401 and one step crossed
# its bounded 180s wait — and by the time the lane exited the ingress answered
# 200 again, so a post-hoc probe said "healthy" and the lane looked like a
# product regression. It was not: the run it gave up on reached
# `awaiting_approval` on its own minutes later. Sampling DURING the lane is the
# only honest way to tell the two apart, and it still never retries a product
# failure: a red lane whose whole window sampled 200 is a real finding.
sampler_start() { # sampler_start <samples-file>
  local out="$1"
  : >"$out"
  (
    while :; do
      health_once quiet || date '+%F %T' >>"$out"
      sleep "${E2E_HEALTH_SAMPLE_INTERVAL:-10}"
    done
  ) >&- 2>&- &
  SAMPLER_PID=$!
}
sampler_stop() {
  if [ "$SAMPLER_PID" -ne 0 ]; then
    kill "$SAMPLER_PID" >/dev/null 2>&1
    wait "$SAMPLER_PID" >/dev/null 2>&1
    SAMPLER_PID=0
  fi
}

is_infra_failure() { # is_infra_failure <log> <samples-file>
  # 1. The ingress is unhealthy right now → the lane died with the cluster.
  health_once quiet || return 0
  # 2. It was unhealthy at some point while the lane ran (see above).
  if [ -s "$2" ]; then
    note "the ingress failed $(wc -l <"$2" | tr -d ' ') health sample(s) during this lane (first: $(head -1 "$2"))"
    return 0
  fi
  # 3. The lane itself printed a transport-level failure.
  strip_ansi "$1" | grep >/dev/null -Ei "$INFRA_SIGNATURE"
}

# A red lane is reported with its CAUSE when the log names one, so the summary
# is readable without opening it. This only labels — it never retries and never
# downgrades a FAIL. Token expiry is called out because every lane logs in ONCE
# and the realm's access token lives 300s: a lane that runs longer than that
# (a slow cluster, a concurrent redeploy) 401s from there on, and that is not a
# product regression.
lane_cause() { # lane_cause <log>
  local plain
  plain="$(strip_ansi "$1")"
  if printf '%s\n' "$plain" | grep >/dev/null -Ei 'Signature has expired|invalid token|token.*expired'; then
    printf 'token expired mid-lane (realm access token = 300s)'
  elif printf '%s\n' "$plain" | grep >/dev/null -Ei 'timed out after [0-9]+s waiting'; then
    printf 'a bounded wait expired (cluster slower than the lane budget)'
  fi
}

run_lane() { # run_lane <name>
  # Two `local` statements on purpose: under `set -u` bash 3.2 evaluates the
  # right-hand sides of ONE `local` before binding any of them, so
  # `local name="$1" log=".../$name.log"` dies with "name: unbound variable".
  local name="$1"
  local log="$LOG_DIR/$name.log"
  local samples="$LOG_DIR/$name.health"
  local t0 rc dur checks status note_txt=""
  say "lane $name — $(lane_desc "$name")  →  ${log#"$REPO_ROOT"/}"
  t0="$(date +%s)"
  sampler_start "$samples"
  ( "lane_$name" ) >"$log" 2>&1
  rc=$?
  sampler_stop

  if [ "$rc" -ne 0 ] && is_infra_failure "$log" "$samples"; then
    warn "lane $name failed on infrastructure, not on an assertion — healing, then ONE retry"
    if heal_cluster; then
      mv "$log" "${log%.log}.attempt1.log"
      sampler_start "$samples"
      ( "lane_$name" ) >"$log" 2>&1
      rc=$?
      sampler_stop
      note_txt="retried after infra heal"
      note "first attempt kept at ${log%.log}.attempt1.log → ${log#"$REPO_ROOT"/}"
    else
      note_txt="infra unhealed — not retried"
    fi
  fi
  [ -s "$samples" ] || rm -f "$samples"

  dur=$(( $(date +%s) - t0 ))
  checks="$(lane_checks "$log")"
  if [ "$rc" -eq 0 ]; then
    status=PASS; ok "lane $name PASS ($checks checks, ${dur}s)"
  else
    status=FAIL
    local cause; cause="$(lane_cause "$log")"
    if [ -n "$cause" ]; then
      note_txt="${note_txt:+$note_txt; }$cause"
    fi
    err "lane $name FAIL (exit $rc, $checks checks, ${dur}s)${cause:+ — $cause} — tail:"
    strip_ansi "$log" | tail -12 | sed 's/^/        /' >&2
  fi

  R_NAME+=("$name"); R_STATUS+=("$status"); R_CHECKS+=("$checks")
  R_SECS+=("$dur");  R_LOG+=("${log#"$REPO_ROOT"/}"); R_NOTE+=("$note_txt")
}

# ─── main ────────────────────────────────────────────────────────────────────
say "AgentOS v3 E2E ($E2E_TARGET) · $(date '+%F %T') · context=$KCTX ns=$APP_NS · $E2E_ORIGIN"
note "lanes: $SELECTED"
note "logs:  ${LOG_DIR#"$REPO_ROOT"/}"
preflight

T0="$(date +%s)"
for lane in $SELECTED; do
  run_lane "$lane"
done
TOTAL=$(( $(date +%s) - T0 ))

printf '\n'
say "summary — $(date '+%F %T') · total ${TOTAL}s"
printf '  %-11s %-6s %-9s %-7s %s\n' LANE STATUS CHECKS TIME LOG
printf '  %-11s %-6s %-9s %-7s %s\n' ----------- ------ --------- ------- ---
FAILED=0
i=0
while [ "$i" -lt "${#R_NAME[@]}" ]; do
  printf '  %-11s %-6s %-9s %-7s %s' \
    "${R_NAME[$i]}" "${R_STATUS[$i]}" "${R_CHECKS[$i]}" "${R_SECS[$i]}s" "${R_LOG[$i]}"
  [ -n "${R_NOTE[$i]}" ] && printf '   (%s)' "${R_NOTE[$i]}"
  printf '\n'
  [ "${R_STATUS[$i]}" = FAIL ] && FAILED=$((FAILED + 1))
  i=$((i + 1))
done
[ "$HEALS" -gt 0 ] && note "cluster healed $HEALS time(s) during this run (TD-0575)"

printf '\n'
if [ "$FAILED" -eq 0 ]; then
  ok "ALL ${#R_NAME[@]} LANE(S) PASS"
  exit 0
fi
err "$FAILED of ${#R_NAME[@]} lane(s) FAILED — logs in ${LOG_DIR#"$REPO_ROOT"/}"
exit 1
