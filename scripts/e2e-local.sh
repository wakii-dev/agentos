#!/usr/bin/env bash
# shellcheck disable=SC2329
#   ^ every lane runs through indirect dispatch (`"lane_$name"`) and `cleanup`
#     runs from a trap, so shellcheck's "function is never invoked" is wrong
#     here by construction. Nothing else in the file is suppressed.
#
# e2e-local.sh — ONE command that runs the whole E2E suite against the dev EKS cluster (the
# only dev/E2E environment, rule G13), through the real ingress (rules P3.4). The local kind
# target was removed 2026-10-30 (GitLab #1579); `--target eks` is still accepted.
#
# Usage:
#   make e2e-local                      # every lane (includes the ~8 min real-model lane)
#   make e2e-local-quick                # same minus the long real-model lanes
#   bash scripts/e2e-local.sh --only golden2,parity
#   bash scripts/e2e-local.sh --skip device2            # e.g. no GUI available
#   bash scripts/e2e-local.sh --list
#   bash scripts/e2e-local.sh --quick             # context eks-agentos-dev; every client dials
#       the public https://$DEV_EKS_HOST directly (E2E_DIAL=public, the default — Cloudflare,
#       as a user goes; scripts/lib/e2e-target.sh). E2E_DIAL=nginx = the old path (rollback
#       window until ingress-nginx is removed): an ingress port-forward on 127.0.0.1:9443/9080,
#       URLs unchanged (curl --connect-to, Chromium host-resolver-rules, python dial);
#       accounts from E2E_PASSWORD_FILE (default tmp/dev-eks/secrets/e2e-users.json), tokens
#       from the CI realm. kb_lifecycle uses the realm's own kb/* groups (no provisioning).
#       sso + teach_byot were ported from kind to the CI realm in GitLab #1594 (the parts
#       that need a company-SSO account SKIP with the reason, #1596); external is not wired
#       until its zone is installed on EKS (TD-2310, GitLab #1550 — scripts/e2e/external_e2e.py).
#   bash scripts/e2e-local.sh --in-cluster --quick   # same lanes, run by a Job INSIDE the
#       cluster (2–5 ms/request instead of 0.5–0.8 s through the tunnel); image from
#       `scripts/deploy-fast.sh e2e`; run dir copied back to tmp/e2e-local/<run>/.
#
# Lanes (run SEQUENTIALLY on purpose: they share one cluster, one set of MCP
# mock fixtures and one Playwright install, so running them in parallel makes
# them fail on each other instead of on the product):
#
#   golden2     scripts/golden2-leave.sh                  Golden 2 "Xin nghỉ phép"
#   teach_byot  scripts/e2e/teach_byot_e2e.py             O-3…O-7 roster · assigned approver ·
#                                                         BYOT park/resume on the lane's own
#                                                         portal (#1601) · licences · owner gate
#   device1     scripts/e2e/device_e2e.py                 device/Cowork API outcomes
#   device2     scripts/e2e/device_browser_e2e.sh         extension in a real browser
#   device_recon scripts/e2e/device_recon_e2e.py          3+1 machine downloads → union → reconcile
#   parity      playwright --project=parity               v2 parity screens
#   i18n_en     playwright --project=i18n-en              Portal in English: Settings → EN at once +
#                                                         after reload, every sidebar page/tab of
#                                                         finance.lead + admin.platform has no
#                                                         Vietnamese outside user-content, back to vi
#                                                         (spec ui-i18n-en R-6)
#   sso         playwright --project=sso                  Portal sign-in via the BFF on the CI realm:
#                                                         SSO buttons + kc_idp_hint hand-off, password
#                                                         login, refresh past the token TTL, logout;
#                                                         company-SSO sign-in SKIPs without an sso.*
#                                                         persona (#1596)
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
#   pack_goldens scripts/e2e/pack_golden_e2e.py          the golden of each SHIPPED pack workflow
#                                                         listed in scripts/e2e/fixtures/pack_goldens.json
#                                                         (one row per workflow), on its MCP mocks;
#                                                         a missing mock / company-SSO login SKIPs
#                                                         the row with the reason (#1596)
#   sheet_row_enrich scripts/e2e/sheet_row_enrich_e2e.py  Cowork: drop a sheet of links in chat →
#                                                         plan → allow the site → each row's page
#                                                         read in a real Chromium → updated copy
#                                                         (3 REAL public links + 200 synthetic rows;
#                                                         spec cowork-sheet-row-enrich, needs internet)
#   hr_07a      scripts/e2e/hr_07a_cowork_e2e.py          HR-07a file import eContract + PPX: Cowork
#               + playwright --project=hr-07a             chat → form → confirm → run → summary, 5 files
#                                                         == golden cell by cell; Portal: 6 stored files
#                                                         + upload → Bị loại 12 / Cảnh báo 4 → 5 downloads
#   hr_07a_fptshop  playwright --project=hr-07a-fptshop    HR-07a FPT Shop (wf_hr_07a_fptshop): Portal 7
#                                                         stored files + upload → Bị loại 10 / Cảnh báo 2
#                                                         → 8 downloads, one per eContract form (no Cowork half)
#
# `--quick` drops `teach`, `kb`, `kb_admin`, `kb_uat`, `intent_chat` (the real-model lanes) and the two
# `teach_recorded*` lanes (each waits for a scheduled firing) and `sheet_row_enrich` (opens
# real public pages on the internet), `hr_07a` (a 33-step run on the Long Châu pack, up to
# 10 min per half) and `hr_07a_fptshop` (the FPT Shop run); everything else runs.
#
# What this script adds over running the lanes by hand:
#   1. Pre-flight that FAILS LOUD instead of letting a lane report an environment
#      stall as a product bug: pods Running, /api/healthz + /bff/healthz 200 within 3s.
#   2. One heal move: E2E_DIAL=nginx re-opens the ingress port-forward (the one local moving
#      part); E2E_DIAL=public has none and only re-probes. Out of moves ⇒ exit with the reason,
#      never a silent skip.
#   3. One retry — exactly one — for a lane whose failure is infrastructure
#      (504 / ECONNREFUSED / DNS / login timeout) AND only after a heal. A
#      PRODUCT failure is never retried: that would hide a flaky regression.
#   4. Per-lane log under tmp/e2e-local/<ts>/ plus one summary table, so the
#      numbers can be pasted into a handoff without re-running anything.
#
# ⚠ AgentOps v2 (a different product) is LIVE on the developer machine (cluster/ns
#   `ho-agentops`). Every call here pins --context eks-agentos-dev, and assert_v3_target
#   refuses any target that names v2 — same guard as scripts/deploy-fast.sh.
#
# NOT set -e on purpose: a failing lane must be recorded and summarised, not
# abort the run.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT" || exit 1

APP_NS="${APP_NAMESPACE:-agentos}"
INFRA_NS="${INFRA_NAMESPACE:-agentos-infra}"

# --target first: eks (default) or preprod (explicit, GitLab #2292; scripts/lib/e2e-target.sh
# refuses anything else and asks preprod for E2E_CONFIRM_TARGET).
E2E_TARGET="eks"
_prev=""
for _a in "$@"; do
  [ "$_prev" = "--target" ] && E2E_TARGET="$_a"
  case "$_a" in --target=*) E2E_TARGET="${_a#--target=}" ;; esac
  _prev="$_a"
done
# --list / --help only print: they need neither the env's accounts nor a cluster.
_info=0
case " $* " in *" --list "*|*" -h "*|*" --help "*) _info=1 ;; esac
# shellcheck source=lib/e2e-target.sh
. "$REPO_ROOT/scripts/lib/e2e-target.sh"
if [ "$_info" -eq 1 ]; then
  case "$E2E_TARGET" in
    eks) E2E_KCTX="eks-agentos-dev" ;;
    preprod) E2E_KCTX="preprod-no-kube-context" ;;
    *) _e2e_die "E2E_TARGET must be eks or preprod (the kind target was removed, GitLab #1579), got '$E2E_TARGET'" ;;
  esac
  E2E_ORIGIN=""
else
  e2e_target_init
fi
KCTX="$E2E_KCTX"
# 3s per the brief: a healthy ingress answers /healthz in well under 300ms, so
# anything slower is the stall this script is here to heal, not normal latency.
HEALTH_TIMEOUT="${E2E_HEALTH_TIMEOUT:-3}"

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

say()  { printf "\033[1;36m==>\033[0m %s\n" "$*"; }
ok()   { printf "\033[1;32m ✓\033[0m %s\n" "$*"; }
warn() { printf "\033[1;33m !\033[0m %s\n" "$*" >&2; }
err()  { printf "\033[1;31m ✗\033[0m %s\n" "$*" >&2; }
note() { printf "      · %s\n" "$*"; }

# ─── HARD GUARD: never touch AgentOps v2 ─────────────────────────────────────
assert_v3_target() {
  local blob="${APP_NS}|${INFRA_NS}|${KCTX}"
  case "$blob" in
    *agentops*)
      err "refusing to run: a target contains 'agentops' (AgentOps v2) → $blob"
      err "  This script only tests AgentOS v3 (ns 'agentos')."
      exit 1 ;;
  esac
  # preprod has no kube context from this runner (prod's API is private): nothing to resolve.
  e2e_has_kube || return 0
  # shellcheck source=lib/sandbox-targets.sh
  . "$REPO_ROOT/scripts/lib/sandbox-targets.sh"
  assert_sandbox_context "$KCTX" "$APP_NS" "$INFRA_NS"
}
[ "$_info" -eq 1 ] || assert_v3_target
# shellcheck source=lib/kube-retry.sh
. "$REPO_ROOT/scripts/lib/kube-retry.sh"
# A target without a kube context (preprod) refuses every kubectl step loud: a lane that needs
# the cluster fails with this reason, it never passes by skipping the step.
kc() {
  if ! e2e_has_kube; then
    err "kubectl $* — E2E_TARGET=$E2E_TARGET has no kube context from this runner (run that check on the jump)"
    return 1
  fi
  kube_run "$KCTX" "$@"
}
# --in-cluster: hand the SAME lane loop to a Job inside the cluster; the Mac only
# launches + collects (scripts/lib/e2e-incluster.sh). Everything below runs inside that pod.
_ic=0; _fwd=(); _prev=""
for _a in "$@"; do
  case "$_a" in --in-cluster) _ic=1 ;; --target|--target=*) ;; *) [ "$_prev" = "--target" ] || _fwd+=("$_a") ;; esac
  _prev="$_a"
done
[ "$_info" -eq 0 ] || _ic=0
if [ "$_ic" -eq 1 ]; then
  e2e_has_kube || _e2e_die "--in-cluster needs a kube context; E2E_TARGET=$E2E_TARGET has none"
  # shellcheck source=lib/e2e-incluster.sh
  . "$REPO_ROOT/scripts/lib/e2e-incluster.sh"
  e2e_incluster_launch ${_fwd[@]+"${_fwd[@]}"}
  exit $?
fi

# ─── lanes ───────────────────────────────────────────────────────────────────
LANES_ALL="golden2 teach_byot device1 device2 device_recon parity i18n_en sso teach kb kb_admin kb_uat kb_lifecycle intent_chat mcp_admin mcp_onboarding teach_recorded teach_recorded_generic factory pack_goldens mcp_credentials capability_review intent_settings reference_tables factory_admin sheet_row_enrich hr_07a hr_07a_fptshop cross_tenant_staff"
# cross_tenant_staff is full-run only: every run sends two real FPT Chat messages to its
# grantee and runs the backfill --apply on the shared env (idempotent, but a write).
# mcp_admin / mcp_onboarding are deterministic (no model turn: the onboarding analysis is
# a fixture double), so they belong to the quick set too.
LANES_QUICK="golden2 teach_byot device1 device2 device_recon parity i18n_en sso mcp_admin mcp_onboarding factory pack_goldens mcp_credentials capability_review intent_settings"

pw_run() { # pw_run <project>
  cd "$UI_DIR" || return 1
  if [ -n "$NODE_BIN" ]; then PATH="$NODE_BIN:$PATH"; export PATH; fi
  PLAYWRIGHT_BASE_URL="$PW_BASE_URL" npx playwright test --project="$1"
}

lane_golden2()    { bash "$REPO_ROOT/scripts/golden2-leave.sh"; }
lane_teach_byot() { "$PY" -u "$REPO_ROOT/scripts/e2e/teach_byot_e2e.py"; }
# The refresh test waits past the access-token TTL; read it from a token of the lane's
# persona (the CI realm decides it — no constant here). Printed: the number only.
lane_sso() {
  local ttl
  ttl="$("$PY" "$REPO_ROOT/scripts/e2e/e2e_target.py" ttl finance.lead)" || return 1
  E2E_ACCESS_TTL_S="$ttl" pw_run sso
}
lane_device1()    { "$PY" "$REPO_ROOT/scripts/e2e/device_e2e.py"; }
lane_device2()    { bash "$REPO_ROOT/scripts/e2e/device_browser_e2e.sh"; }
lane_device_recon() { "$PY" -u "$REPO_ROOT/scripts/e2e/device_recon_e2e.py"; }
lane_intent_chat()  { "$PY" -u "$REPO_ROOT/scripts/e2e/intent_chat_e2e.py"; }
lane_factory()      { "$PY" -u "$REPO_ROOT/scripts/e2e/factory_e2e.py"; }
lane_pack_goldens() { "$PY" -u "$REPO_ROOT/scripts/e2e/pack_golden_e2e.py"; }
lane_cross_tenant_staff() { "$PY" -u "$REPO_ROOT/scripts/e2e/cross_tenant_staff_e2e.py"; }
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
lane_i18n_en()    { pw_run i18n-en; }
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
  e2e_has_kube || { echo "kb_uat: OCR probe needs kubectl ($E2E_TARGET has no kube context) — OCR rows stay mandatory" >&2; return 0; }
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
# the CI realm owns the kb/* groups of its accounts, nothing to provision here. The OCR
# probe of kb_uat decides whether UC3/UC4 run.
lane_kb_lifecycle() {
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
# HR-07a: the Cowork driver (chat → run → summary → cells == golden), then the Portal half.
# Both run; the lane exits with the first non-zero code (as lane_mcp_onboarding).
lane_hr_07a() {
  local rc=0 pw=0
  "$PY" -u "$REPO_ROOT/scripts/e2e/hr_07a_cowork_e2e.py" || rc=$?
  ( pw_run hr-07a ) || pw=$?
  [ "$rc" -ne 0 ] || rc="$pw"
  return "$rc"
}
# HR-07a FPT Shop: Portal half only (no Cowork driver for wf_hr_07a_fptshop yet).
lane_hr_07a_fptshop() { pw_run hr-07a-fptshop; }

has_pw_project() { # has_pw_project <name> → 0 when playwright.config.ts declares it
  grep -qE "name:[[:space:]]*\"$1\"" "$PW_CONFIG" 2>/dev/null
}

lane_desc() {
  case "$1" in
    golden2)    echo "Golden 2 · Xin nghỉ phép (scripts/golden2-leave.sh)" ;;
    teach_byot) echo "Dạy việc + BYOT O-3…O-7 (API, fixture + cổng giả lập riêng)" ;;
    sso)        echo "Playwright · đăng nhập Portal qua BFF trên realm CI (SSO công ty SKIP khi thiếu tài khoản, #1596)" ;;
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
    factory)    echo "Nhà máy nhân viên số: gói v2 + trigger ticket + PAT chủ + duyệt + golden (API)" ;;
    pack_goldens) echo "Golden của quy trình trong gói (danh sách fixtures/pack_goldens.json) qua ingress, trên mock MCP (API)" ;;
    mcp_onboarding) echo "Onboarding nhân sự mới: chat → MCP + Cowork + duyệt → golden (API + Playwright)" ;;
    teach_recorded) echo "Dạy quy trình có bước ghi: chạy thử, map 3 hồ sơ, lịch + phiên hết hạn, FPT Chat (API + Playwright)" ;;
    teach_recorded_generic) echo "Như teach_recorded, miền thứ hai (tồn kho ↔ sổ kho, R-17)" ;;
    sheet_row_enrich) echo "Cowork: file link → kế hoạch → cho phép trang → đọc từng dòng (Chromium thật) → bản sao" ;;
    cross_tenant_staff) echo "Nhân sự của phòng: cấp/gỡ quyền làm việc ở đơn vị khác, R-7, backfill (E2E-1/4/5/7, API + in-pod)" ;;
    hr_07a)     echo "HR-07a file import eContract + PPX: Cowork chat → 5 file == golden; Portal 6 tệp lưu sẵn + tải (API + Playwright)" ;;
    hr_07a_fptshop) echo "HR-07a FPT Shop: Portal 7 tệp lưu sẵn + danh sách ký → 8 file theo form eContract (API + Playwright)" ;;
    parity)     echo "Playwright · v2 parity screens" ;;
    i18n_en)    echo "Playwright · Portal in English, no Vietnamese outside user-content" ;;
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
        printf '  %-11s %s%s\n' "$l" "$(lane_desc "$l")" \
          "$(in_list "$l" "$LANES_QUICK" || printf '  [full run only]')"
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
for pair in sso:sso kb:kb kb_admin:kb-admin kb_uat:kb-uat kb_lifecycle:kb-lifecycle mcp_admin:mcp-admin; do
  lane="${pair%%:*}"; project="${pair#*:}"
  if in_list "$lane" "$SELECTED" && ! has_pw_project "$project"; then
    warn "playwright project '$project' not found in services/ui-v2/playwright.config.ts — skipping lane $lane"
    KEPT=""; for l in $SELECTED; do [ "$l" = "$lane" ] || KEPT="$KEPT $l"; done; SELECTED="$KEPT"
  fi
done
SELECTED="$(printf '%s' "$SELECTED" | tr -s ' ' | sed 's/^ //;s/ $//')"
[ -n "$SELECTED" ] || { err "no lanes selected"; exit 2; }

TS="$(date +%Y%m%d-%H%M%S)"
# $$ in the name because two runs started in the same second (an --only probe
# next to a long run) would otherwise share a directory and overwrite each
# other's lane logs — i.e. destroy the evidence this script exists to produce.
LOG_DIR="$REPO_ROOT/tmp/e2e-local/$TS-$$"   # tmp/ is gitignored (verified)
mkdir -p "$LOG_DIR"

# ─── cleanup: the port-forward must not outlive the run ──────────────────────
SAMPLER_PID=0
# shellcheck disable=SC2329  # invoked by the EXIT/INT/TERM trap below
cleanup() {
  # Port-forward first: it is the process that would outlive the run and hold its
  # ports against the next one.
  e2e_pf_stop
  sampler_stop
}
trap cleanup EXIT INT TERM

# ─── health through the ingress ──────────────────────────────────────────────
probe() { # probe <path> → prints the HTTP code; exit 0 only on 200
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' -m "$HEALTH_TIMEOUT" \
    ${E2E_CURL_MAP[@]+"${E2E_CURL_MAP[@]}"} "$E2E_ORIGIN$1" 2>/dev/null)"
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

# ─── the heal move ───────────────────────────────────────────────────────────
# E2E_DIAL=nginx: the one local moving part is the ingress port-forward (it dies with an idle
# or reset stream). Re-open it once; anything else is a real finding. E2E_DIAL=public: there
# is no local part (e2e_pf_* are no-ops), so the move is the bounded re-probe only.
HEALS=0
heal_cluster() {
  HEALS=$((HEALS + 1))
  say "heal #$HEALS: re-open the dial ($E2E_DIAL) and re-probe"
  e2e_pf_stop
  e2e_pf_start "$LOG_DIR/ingress-forward.log" && health_wait 3 quiet && { ok "healthy again"; return 0; }
  err "out of moves: $E2E_ORIGIN not answering 200 (dial $E2E_DIAL; nginx forward log: $LOG_DIR/ingress-forward.log)"
  if e2e_has_kube; then
    err "  next: kubectl --context $KCTX get pods -n $APP_NS | grep -v Running"
    err "        kubectl --context $KCTX logs -n ingress-nginx deploy/ingress-nginx-controller --tail=50"
  else
    err "  next: no kube context on $E2E_TARGET from this runner — check pods + logs on the jump"
  fi
  return 1
}

# ─── pre-flight ──────────────────────────────────────────────────────────────
need_playwright() {
  in_list parity "$SELECTED" || in_list i18n_en "$SELECTED" || in_list sso "$SELECTED" || in_list teach "$SELECTED" || in_list kb "$SELECTED" \
    || in_list kb_admin "$SELECTED" || in_list kb_uat "$SELECTED" || in_list kb_lifecycle "$SELECTED" \
    || in_list mcp_admin "$SELECTED" \
    || in_list mcp_onboarding "$SELECTED" \
    || in_list teach_recorded "$SELECTED" || in_list teach_recorded_generic "$SELECTED" \
    || in_list hr_07a "$SELECTED" || in_list hr_07a_fptshop "$SELECTED"
}

preflight() {
  local missing=0 notready tools="kubectl curl"
  e2e_has_kube || tools="curl"
  for tool in $tools; do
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

  if ! e2e_has_kube; then
    warn "pods not checked: E2E_TARGET=$E2E_TARGET has no kube context from this runner (check them on the jump)"
  else
    kc get ns "$APP_NS" >/dev/null 2>&1 || {
      err "namespace '$APP_NS' not found on context '$KCTX'"
      err "  bring the env up: bash infra/helm/bootstrap/install-all.sh --target eks"; exit 1; }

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
  fi

  e2e_pf_start "$LOG_DIR/ingress-forward.log" || exit 1
  case "$E2E_DIAL" in
    nginx) ok "dial nginx: ingress port-forward 127.0.0.1:$E2E_DIAL_PORT/$E2E_S3_DIAL_PORT → $KCTX ingress-nginx (killed on exit)" ;;
    *)     ok "dial public: $E2E_ORIGIN directly (no port-forward)" ;;
  esac
  if health_wait 1; then
    ok "ingress healthy: /api/healthz + /bff/healthz 200 in <${HEALTH_TIMEOUT}s"
  else
    warn "ingress not healthy on the first probe — applying the heal runbook"
    heal_cluster || exit 1
  fi
}

# ─── result bookkeeping ──────────────────────────────────────────────────────
R_NAME=(); R_STATUS=(); R_CHECKS=(); R_SECS=(); R_LOG=(); R_NOTE=()

strip_ansi() { sed $'s/\033\[[0-9;]*[a-zA-Z]//g' "$1" 2>/dev/null; }

lane_checks() { # lane_checks <log> → "N/M[+Ks]" or "-"
  local log="$1" plain k
  plain="$(strip_ansi "$log")"
  # A SKIPPED check (python "(K skipped: …)", Playwright "K skipped") is shown next to the
  # count, so a lane that could not run part of itself never reads as fully green (#1594).
  k="$(printf '%s\n' "$plain" | grep -oE '[0-9]+ skipped' | tail -1 | awk '{print $1}')"
  printf '%s%s' "$(_lane_counts "$plain")" "$([ "${k:-0}" -gt 0 ] && printf '+%ss' "$k")"
}

_lane_counts() { # _lane_counts <plain log text> → "N/M" or "-"
  local plain="$1" hit p f
  # 1. device lanes: "48/48 checks passed"
  hit="$(printf '%s\n' "$plain" | grep -oE '[0-9]+/[0-9]+ checks passed' | tail -1 | awk '{print $1}')"
  [ -n "$hit" ] && { printf '%s' "$hit"; return; }
  # 2. golden2: one "[id] PASS|FAIL …" line per assertion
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
say "AgentOS v3 E2E ($E2E_TARGET) · $(date '+%F %T') · context=$(e2e_has_kube && printf '%s' "$KCTX" || printf 'none (no kube from this runner)') ns=$APP_NS · $E2E_ORIGIN"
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
[ "$HEALS" -gt 0 ] && note "heal move (dial $E2E_DIAL) applied $HEALS time(s) during this run"

printf '\n'
if [ "$FAILED" -eq 0 ]; then
  ok "ALL ${#R_NAME[@]} LANE(S) PASS"
  exit 0
fi
err "$FAILED of ${#R_NAME[@]} lane(s) FAILED — logs in ${LOG_DIR#"$REPO_ROOT"/}"
exit 1
