#!/usr/bin/env bash
# scripts/ci/prod-plan.sh — job prod-plan (.gitlab/ci/prod-cd.yml). Không ghi gì lên cluster.
#
#   1 deploy-plan.txt     scripts/deploy/deploy-prod.sh --plan: argv đầy đủ mọi bước; script này
#                         KHÔNG gọi cluster/registry/helm (deploy-prod.sh, nhánh --plan).
#   2 context guard       prod_context_guard (chỉ đọc kubeconfig) trước mọi lệnh chạm cluster.
#   3 helm-history.txt    helm history --max 5 từng release của PROD_CHARTS.
#   4 diff/<chart>.diff   so manifest ĐANG CHẠY (helm get manifest) với manifest MỚI do
#                         `helm upgrade --dry-run=server` dựng — argv lấy đúng helm_command upgrade
#                         của scripts/deploy/lib/helm-args.sh + --kube-context --server-side=true
#                         --force-conflicts như deploy-prod.sh (bỏ --wait/--timeout). dry-run=server
#                         GỌI API server (dryRun=All): admission/validating webhook vẫn chạy, quyền
#                         RBAC như ghi thật, nhưng KHÔNG resource nào được lưu và helm không ghi
#                         release. Hook (migrate Job) không chạy. Document kind Secret bị bỏ khỏi
#                         diff ở cả hai phía (và --hide-secret) để secret không vào artifact.
#                         Release chưa cài ⇒ phía cũ rỗng. Lỗi dry-run ⇒ job FAIL (cùng lỗi sẽ
#                         làm --apply hỏng).
#   5 plan.env (dotenv)   PLAN_DEPLOYED_TAG (tag agentos-api đang chạy) và PLAN_MIGRATIONS_CHANGED
#                         yes|no|unknown: services/runtime/migrations/ khác giữa commit đang chạy và
#                         CI_COMMIT_SHA (cần GIT_DEPTH 0). prod-deploy đòi PROD_BACKUP_ACK khi ≠ no.
# Cần: môi trường của prod-env.sh (PROD_NEEDS_KUBE=1), IMAGE_TAG + PROD_IMAGE_DIGESTS (prod-build).
# Không -E: ERR trap chỉ ở mức script, không bắn trong $(…) của điều kiện if.
set -euo pipefail
trap 'printf "\033[1;31m ✗\033[0m prod-plan.sh:%s exited %s: %s\n" "$LINENO" "$?" "$BASH_COMMAND" >&2' ERR

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/deploy/lib/helm-args.sh
. "$ROOT/scripts/deploy/lib/helm-args.sh"
# shellcheck source=scripts/deploy/lib/prod-common.sh
. "$ROOT/scripts/deploy/lib/prod-common.sh"

A="${PROD_PLAN_DIR:-$CI_PROJECT_DIR/prod-artifacts}"
mkdir -p "$A/diff"
[ -n "${PROD_IMAGE_DIGESTS:-}" ] || die "thiếu PROD_IMAGE_DIGESTS (dotenv của prod-build) — plan phải ghim đúng digest sẽ deploy"

# 1
"$ROOT/scripts/deploy/deploy-prod.sh" --plan | tee "$A/deploy-plan.txt"
# 2
prod_context_guard
# 3 + 4
: > "$A/helm-history.txt"
strip_secrets() {  # stdin multi-doc YAML → stdout, bỏ mọi document kind: Secret
  python3 -c '
import re, sys
docs = re.split(r"(?m)^---[ \t]*$", sys.stdin.read())
keep = [d for d in docs if not re.search(r"(?m)^kind:[ \t]*Secret[ \t]*$", d)]
sys.stdout.write("---".join(keep))'
}
for c in $HELM_ARGS_CHARTS; do
  ns="$(prod_release_namespace "$c")"
  { echo "## $c ($ns)"; helm history "$c" -n "$ns" --kube-context "$PROD_KUBE_CONTEXT" --max 5 2>&1 || true; } >> "$A/helm-history.txt"
  helm get manifest "$c" -n "$ns" --kube-context "$PROD_KUBE_CONTEXT" 2>/dev/null | strip_secrets > "$A/diff/$c.current.yaml" || true
  helm_command upgrade "$c" || die "$c: env contract"
  say "dry-run=server $c"
  helm "${HELM_CMD[@]}" --kube-context "$PROD_KUBE_CONTEXT" --server-side=true --force-conflicts \
      --dry-run=server --hide-secret -o json > "$A/diff/$c.release.json" 2> "$A/diff/$c.dry-run.err" \
    || { cat "$A/diff/$c.dry-run.err" >&2; die "$c: helm upgrade --dry-run=server FAILED — --apply sẽ hỏng ở cùng chỗ"; }
  python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("manifest",""))' "$A/diff/$c.release.json" \
    | strip_secrets > "$A/diff/$c.new.yaml"
  rm -f "$A/diff/$c.release.json"         # release object có thể mang values; chỉ giữ manifest đã lọc
  if diff -u --label "$c (đang chạy)" --label "$c (sẽ deploy)" "$A/diff/$c.current.yaml" "$A/diff/$c.new.yaml" > "$A/diff/$c.diff"; then
    say "$c: không đổi manifest"
  else
    say "$c: $(grep -c '^[-+][^-+]' "$A/diff/$c.diff" || true) dòng khác (diff/$c.diff)"
  fi
done
# 5
DEPLOYED="$(helm get values agentos-api -n agentos --kube-context "$PROD_KUBE_CONTEXT" -o json 2>/dev/null \
  | python3 -c 'import json,sys; v=json.load(sys.stdin) or {}; print((v.get("image") or {}).get("tag") or "")' || true)"
OLD12="${DEPLOYED%%@*}"; OLD12="${OLD12#dev-}"; OLD12="${OLD12#prod-}"
# Thư mục build của shell runner dùng lại giữa các job (prod-build clone GIT_DEPTH 1): GIT_DEPTH 0
# không chắc unshallow ⇒ tự unshallow. Lỗi thì MIG=unknown (fail-safe: prod-deploy đòi PROD_BACKUP_ACK).
if [ "$(git -C "$ROOT" rev-parse --is-shallow-repository 2>/dev/null)" = "true" ]; then
  git -C "$ROOT" fetch --quiet --unshallow origin 2>/dev/null || say "không unshallow được — migration có thể = unknown"
fi
git -C "$ROOT" fetch --quiet origin ci 2>/dev/null || say "không fetch được origin/ci — so migration trên lịch sử main"
OLD=""
[[ "$OLD12" =~ ^[0-9a-f]{7,40}$ ]] && OLD="$(git -C "$ROOT" rev-parse --verify --quiet "$OLD12^{commit}" || true)"
MIG=unknown
if [ -n "$OLD" ]; then
  if git -C "$ROOT" diff --quiet "$OLD" "$CI_COMMIT_SHA" -- services/runtime/migrations/; then MIG=no; else MIG=yes; fi
  git -C "$ROOT" diff --stat "$OLD" "$CI_COMMIT_SHA" -- services/runtime/migrations/ > "$A/migrations-diff.txt" || true
fi
DEPLOYED_TAG="${DEPLOYED%%@*}"
say "đang chạy: ${DEPLOYED:-<chưa cài>} → sẽ deploy: $IMAGE_TAG · migration mới: $MIG"
printf 'PLAN_DEPLOYED_TAG=%s\nPLAN_MIGRATIONS_CHANGED=%s\n' "${DEPLOYED_TAG:-none}" "$MIG" > "$A/plan.env"
