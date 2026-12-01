#!/usr/bin/env bash
# scripts/ci/prod-build.sh — job prod-build (.gitlab/ci/prod-cd.yml): build lại image app của lần
# chạy từ commit `main` này và push THẲNG ECR prod (D5 = P2, TechLead chốt). Không đọc ECR dev,
# không dùng danh tính dev.
#
#   image   = helm_args_images (scripts/deploy/lib/helm-args.sh) theo PROD_CHARTS — đúng các image
#             mà helm sẽ chạy (đợt 1: api worker bff edge-gateway ui-v2; agentos-mcp-vendor-rest chỉ
#             khi chart agentos-mcp-external-gateway ở trong PROD_CHARTS).
#   nguồn   = như scripts/deploy-fast.sh build_source: infra/docker/<svc>.Dockerfile + context gốc
#             repo; mcp-vendor-rest: connectors/agentos-mcps-template/servers/vendor-rest/Dockerfile
#             + context connectors/agentos-mcps-template.
#   cờ      = như scripts/lib/eks-builder.sh eks_build_push: --platform linux/amd64 --push
#             --provenance=false --sbom=false --build-arg BASE_REGISTRY=<PROD_BASE_REGISTRY,
#             mặc định docker.io/library như EKS_BASE_REGISTRY>.
#   tag     = prod-<sha12 của CI_COMMIT_SHA> (helm-args.sh chỉ đòi _HA_TAG_RE; tiền tố dev- dành cho
#             build dev, `prod-` nói rõ nguồn). ECR prod IMMUTABLE: tag đã có ⇒ đó là bản build
#             trước của CHÍNH commit này (retry) ⇒ dùng lại digest, không build/push lại.
#   cache   = buildx type=local trong PROD_BUILD_CACHE_DIR (trên VM, của runner prod) — không dùng
#             cache registry dev.
# Ra: release.env (dotenv) RELEASE_SOURCE_SHA, RELEASE_IMAGE_TAG, RELEASE_IMAGE_DIGESTS
#     ("<image>=sha256:…[,…]", đúng định dạng PROD_IMAGE_DIGESTS của helm-args.sh).
# Cần (từ prod-env.sh với PROD_ECR_LOGIN=docker): PROD_ECR_PREFIX, PROD_CHARTS, DOCKER_CONFIG đã
# đăng nhập ECR prod; docker daemon + buildx + crane trên VM.
# Không -E: ERR trap chỉ ở mức script, không bắn trong $(…) của điều kiện if.
set -euo pipefail
trap 'printf "\033[1;31m ✗\033[0m prod-build.sh:%s exited %s: %s\n" "$LINENO" "$?" "$BASH_COMMAND" >&2' ERR
die() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; exit 1; }
say() { printf '\033[1;34m ▸\033[0m %s\n' "$*"; }

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/deploy/lib/helm-args.sh
. "$ROOT/scripts/deploy/lib/helm-args.sh"
_ha_check_one PROD_ECR_PREFIX || die "PROD_ECR_PREFIX không hợp lệ"
[ -n "${CI_COMMIT_SHA:-}" ] || die "CI_COMMIT_SHA trống"
[ -z "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ] || die "cây làm việc bẩn — không build"
docker buildx version >/dev/null 2>&1 || die "thiếu docker buildx trên runner prod"

TAG="prod-$(printf '%s' "$CI_COMMIT_SHA" | cut -c1-12)"
IMAGE_TAG="$TAG" _ha_check_one IMAGE_TAG || die "tag $TAG không qua _HA_TAG_RE"
BASE_REGISTRY="${PROD_BASE_REGISTRY:-docker.io/library}"
CACHE="${PROD_BUILD_CACHE_DIR:?đặt PROD_BUILD_CACHE_DIR (config.toml của runner prod)}"
BUILDER="${PROD_BUILDX_BUILDER:-agentos-prod}"
META="$CI_PROJECT_DIR/.prod-work/build-meta"
mkdir -p "$CACHE" "$META"
# docker driver mặc định không xuất cache type=local ⇒ builder docker-container riêng của runner prod.
docker buildx inspect "$BUILDER" >/dev/null 2>&1 \
  || docker buildx create --name "$BUILDER" --driver docker-container >/dev/null

source_of() {   # <image> → "<dockerfile> <context>" (repo-relative), như deploy-fast.sh build_source
  case "$1" in
    agentos-mcp-vendor-rest) echo "connectors/agentos-mcps-template/servers/vendor-rest/Dockerfile connectors/agentos-mcps-template" ;;
    agentos-*) echo "infra/docker/${1#agentos-}.Dockerfile ." ;;
    *) return 1 ;;
  esac
}

# Image upstream phải nằm dưới ECR prod: mirror theo digest (cùng tên repo với relay_import.py).
case " $HELM_ARGS_CHARTS " in
  *" agentos-cowork-updates "*) bash "$ROOT/scripts/ci/prod-mirror-image.sh" "$ROOT/infra/helm/agentos-cowork-updates/values.yaml" ;;
esac

IMAGES="$(helm_args_images)"
[ -n "$IMAGES" ] || die "PROD_CHARTS không chạy app image nào"
say "commit $CI_COMMIT_SHA → tag $TAG · image: $(printf '%s ' "$IMAGES" | tr '\n' ' ')"
DIGESTS=""
for img in $IMAGES; do
  ref="$PROD_ECR_PREFIX/$img:$TAG"
  if d="$(crane digest "$ref" 2>/dev/null)" && [[ "$d" =~ $_HA_DIGEST_RE ]]; then
    say "[$img] $TAG đã có trong ECR prod ($d) — bản build trước của commit này, không push lại"
  else
    src="$(source_of "$img")" || die "không biết Dockerfile của $img"
    df="$ROOT/${src% *}"; ctx="$ROOT/${src#* }"
    [ -f "$df" ] || die "thiếu Dockerfile $df"
    say "[$img] build linux/amd64 → ${ref#*/}"
    t0=$(date +%s)
    docker buildx build --builder "$BUILDER" --platform linux/amd64 --push \
      --provenance=false --sbom=false --build-arg "BASE_REGISTRY=$BASE_REGISTRY" \
      --cache-from "type=local,src=$CACHE/$img" --cache-to "type=local,dest=$CACHE/$img.new,mode=max" \
      --metadata-file "$META/$img.json" --progress=plain -t "$ref" -f "$df" "${ctx%/.}"
    # cache local không tự dọn ⇒ thay bản cũ bằng bản vừa ghi
    rm -rf "${CACHE:?}/${img:?}"; mv "$CACHE/$img.new" "$CACHE/$img"
    pushed="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["containerimage.digest"])' "$META/$img.json")"
    d="$(crane digest "$ref")"
    [ "$d" = "$pushed" ] || die "[$img] digest sau push ($d) khác digest build ($pushed)"
    say "[$img] pushed $d trong $(( $(date +%s) - t0 ))s"
  fi
  DIGESTS="$DIGESTS${DIGESTS:+,}$img=$d"
done

printf 'RELEASE_SOURCE_SHA=%s\nRELEASE_IMAGE_TAG=%s\nRELEASE_IMAGE_DIGESTS=%s\n' \
  "$CI_COMMIT_SHA" "$TAG" "$DIGESTS" > "$CI_PROJECT_DIR/release.env"
cat "$CI_PROJECT_DIR/release.env"
