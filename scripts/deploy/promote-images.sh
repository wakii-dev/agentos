#!/usr/bin/env bash
# promote-images.sh — copy AgentOS images dev ECR → prod ECR BY DIGEST (spec prod-readiness R-6 / T-8a).
#
# Never rebuilds: the prod image is byte-for-byte the image tested on dev EKS. The source is
# resolved to its digest first, the copy is `src@sha256:… → dst:<tag>` and the target digest is
# read back and must equal the source digest. A multi-arch image index is copied as-is, so the
# index digest (not a per-platform child) is what lands in prod.
#
# Copy tool: crane (github.com/google/go-containerregistry/cmd/crane). Context7-verified
# (/google/go-containerregistry, 2026-11-17): `crane copy` without --platform pushes the raw
# fetched descriptor unchanged (an index stays an index → digest preserved); `crane digest`
# defaults to platform "all" (index digest); `crane auth login -u … --password-stdin` stores the
# credential in $DOCKER_CONFIG/config.json. Release version: Context7 carries no release metadata
# → verified 2026-11-17 against GitHub releases: latest stable v0.22.1 (2026-09-04). The version in use is printed at run time.
# Missing crane ⇒ fail loud (this script never installs anything).
#
# Modes (exactly one):
#   --plan     print source/target refs and every command that WOULD run. No network, no aws,
#              no crane needed.
#   --resolve  log in, read source + target digests (read-only), print the table. No copy.
#   --apply    resolve, copy missing images by digest, verify target digest == source digest.
#              Idempotent: a target tag already at the source digest is SKIPPED.
#
# Env (or the matching --flag=value):
#   IMAGE_TAG        REQUIRED. The dev tag to promote, e.g. dev-<sha12> (also the prod tag).
#   SOURCE_REGISTRY  REQUIRED. Dev ECR host <account>.dkr.ecr.<region>.amazonaws.com.
#   SOURCE_PREFIX    default frt/agentos      SOURCE_PROFILE  default agentos-dev
#   TARGET_REGISTRY  REQUIRED. Prod ECR host (different account from the source).
#   TARGET_PREFIX    default frt/agentos      TARGET_PROFILE  default agentos-prod
#   IMAGES           optional space-separated override of the default list. Entry forms:
#                      <name>            dev ECR  SOURCE_PREFIX/<name>:$IMAGE_TAG
#                      <name>:<tag>      dev ECR  SOURCE_PREFIX/<name>:<tag> (fixed tag)
#                      <host>/<path>:<tag>[@sha256:<pin>]   upstream mirror; a pin must match
#                    Every target is TARGET_REGISTRY/TARGET_PREFIX/<name>:<tag>.
#
# Default list (devops-prod-requirements §7.2):
#   app, tag $IMAGE_TAG : agentos-api agentos-worker (also the browser-worker image)
#                         agentos-bff agentos-edge-gateway agentos-ui-v2 agentos-mcp-vendor-rest
#   own infra, fixed    : postgresql-pgvector:17.6-pgvector0.8.7 (install-all.sh PGVECTOR_IMAGE_EKS)
#   upstream mirror     : cr.agentgateway.dev/agentgateway:v1.6.0 (mcp-gateway + external gateway)
#                         docker.io/nginxinc/nginx-unprivileged:1.29-alpine@sha256:0c79…fbe6
#                           (pin = infra/k8s/local/cowork-updates.yaml)
#                         docker.io/library/redis:7-alpine (infra/k8s/local/redis.yaml)
#   NOT in the default  : Temporal server/admin-tools/ui and the OTel collector — their tags come
#                         from the chart versions and are not pinned in this repo; pass them via
#                         IMAGES with an explicit tag once DevOps pins them (never guessed here).
#
# DevOps prerequisites (devops-prod-requirements §7.2):
#   - dev ECR repository policy grants ecr:BatchGetImage / GetDownloadUrlForLayer /
#     BatchCheckLayerAvailability to the jump role (profile SOURCE_PROFILE) — cross-account pull;
#   - prod ECR repos exist under TARGET_PREFIX with tag mutability IMMUTABLE and scan-on-push on,
#     lifecycle keeps ≥ 20 images; the jump role (TARGET_PROFILE) may push there;
#   - both profiles may call ecr:GetAuthorizationToken.
#
# Credentials: each registry gets `aws ecr get-login-password | crane auth login --password-stdin`
# into a throwaway 0700 DOCKER_CONFIG removed on exit. Tokens are never printed, never on argv,
# never in a shell variable.
set -Eeuo pipefail

usage() { awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; }
die() { printf ' ✗ %s\n' "$*" >&2; exit 2; }

MODE=""
for arg in "$@"; do
  case "$arg" in
    --plan) MODE="${MODE:+conflict}${MODE:-plan}" ;;
    --resolve) MODE="${MODE:+conflict}${MODE:-resolve}" ;;
    --apply) MODE="${MODE:+conflict}${MODE:-apply}" ;;
    --image-tag=*) IMAGE_TAG="${arg#*=}" ;;
    --source-registry=*) SOURCE_REGISTRY="${arg#*=}" ;;
    --source-prefix=*) SOURCE_PREFIX="${arg#*=}" ;;
    --source-profile=*) SOURCE_PROFILE="${arg#*=}" ;;
    --target-registry=*) TARGET_REGISTRY="${arg#*=}" ;;
    --target-prefix=*) TARGET_PREFIX="${arg#*=}" ;;
    --target-profile=*) TARGET_PROFILE="${arg#*=}" ;;
    --images=*) IMAGES="${arg#*=}" ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $arg (see --help)" ;;
  esac
done
case "$MODE" in plan|resolve|apply) ;; *) die "pass exactly one of --plan | --resolve | --apply" ;; esac

SOURCE_PREFIX="${SOURCE_PREFIX:-frt/agentos}"
SOURCE_PROFILE="${SOURCE_PROFILE:-agentos-dev}"
TARGET_PREFIX="${TARGET_PREFIX:-frt/agentos}"
TARGET_PROFILE="${TARGET_PROFILE:-agentos-prod}"
DEFAULT_IMAGES="agentos-api agentos-worker agentos-bff agentos-edge-gateway agentos-ui-v2
agentos-mcp-vendor-rest
postgresql-pgvector:17.6-pgvector0.8.7
cr.agentgateway.dev/agentgateway:v1.6.0
docker.io/nginxinc/nginx-unprivileged:1.29-alpine@sha256:0c79d56aee561a1d81c63f00eee5fb5fe29279560cdc55e91425133104c7fbe6
docker.io/library/redis:7-alpine"
IMAGES="${IMAGES:-$DEFAULT_IMAGES}"

# ---- validation (fail loud, before any network) --------------------------------------------
NAME_RE='^[a-z0-9]+([._-][a-z0-9]+)*(/[a-z0-9]+([._-][a-z0-9]+)*)*$'
TAG_RE='^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$'
ECR_RE='^[0-9]{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com$'

[ -n "${IMAGE_TAG:-}" ] || die "IMAGE_TAG is required (the dev tag to promote, e.g. dev-<sha12>)"
[[ "$IMAGE_TAG" =~ $TAG_RE ]] || die "IMAGE_TAG '$IMAGE_TAG' is not a valid image tag"
[ -n "${SOURCE_REGISTRY:-}" ] || die "SOURCE_REGISTRY is required (dev ECR host)"
[ -n "${TARGET_REGISTRY:-}" ] || die "TARGET_REGISTRY is required (prod ECR host)"
[[ "$SOURCE_REGISTRY" =~ $ECR_RE ]] || die "SOURCE_REGISTRY '$SOURCE_REGISTRY' is not an ECR host"
[[ "$TARGET_REGISTRY" =~ $ECR_RE ]] || die "TARGET_REGISTRY '$TARGET_REGISTRY' is not an ECR host"
[ "$SOURCE_REGISTRY" != "$TARGET_REGISTRY" ] || die "SOURCE_REGISTRY == TARGET_REGISTRY (promotion is cross-account)"
[[ "$SOURCE_PREFIX" =~ $NAME_RE ]] || die "SOURCE_PREFIX '$SOURCE_PREFIX' is not a repository path"
[[ "$TARGET_PREFIX" =~ $NAME_RE ]] || die "TARGET_PREFIX '$TARGET_PREFIX' is not a repository path"

ecr_region() { local h="${1#*.dkr.ecr.}"; echo "${h%%.amazonaws.com}"; }

# parse_entry <entry> → sets E_SRC (ref to read), E_SRC_REPO (no tag/pin), E_DST, E_NAME, E_TAG,
# E_PIN, E_KIND (dev|mirror). Refuses anything whose target is not under TARGET_PREFIX.
parse_entry() {
  local e="$1" first rest last
  E_PIN=""; E_KIND=""
  case "/$e/" in */../*|*/./*|*//*) die "image '$e': target would not be under $TARGET_PREFIX (path segments . / .. / empty)" ;; esac
  first="${e%%/*}"
  if [ "$first" != "$e" ] && { [[ "$first" == *.* ]] || [[ "$first" == *:* ]] || [ "$first" = localhost ]; }; then
    E_KIND=mirror
    case "$e" in *@sha256:*) E_PIN="sha256:${e##*@sha256:}"; e="${e%@sha256:*}" ;; esac
    [ -z "$E_PIN" ] || [[ "$E_PIN" =~ ^sha256:[0-9a-f]{64}$ ]] || die "image '$1': malformed sha256 pin"
    last="${e##*/}"
    case "$last" in *:*) ;; *) die "image '$1': upstream mirror needs an explicit tag" ;; esac
    E_TAG="${last##*:}"; E_NAME="${last%%:*}"
    E_SRC_REPO="${e%:*}"
  else
    E_KIND=dev
    rest="$e"; E_TAG="$IMAGE_TAG"
    case "${rest##*/}" in *:*) E_TAG="${rest##*:}"; rest="${rest%:*}" ;; esac
    E_NAME="$rest"
    E_SRC_REPO="$SOURCE_REGISTRY/$SOURCE_PREFIX/$E_NAME"
  fi
  [[ "$E_NAME" =~ $NAME_RE ]] || die "image '$1': '$E_NAME' is not a valid repository name"
  [[ "$E_TAG" =~ $TAG_RE ]] || die "image '$1': '$E_TAG' is not a valid tag"
  E_SRC="$E_SRC_REPO:$E_TAG${E_PIN:+@$E_PIN}"
  E_DST="$TARGET_REGISTRY/$TARGET_PREFIX/$E_NAME:$E_TAG"
  case "$E_DST" in "$TARGET_REGISTRY/$TARGET_PREFIX/"*) ;; *) die "image '$1': target $E_DST not under $TARGET_PREFIX" ;; esac
}

# Validate the whole list first (one bad entry ⇒ nothing runs).
COUNT=0; NEED_SOURCE_LOGIN=0
for entry in $IMAGES; do
  parse_entry "$entry"; COUNT=$((COUNT + 1))
  [ "$E_KIND" = dev ] && NEED_SOURCE_LOGIN=1
done
[ "$COUNT" -gt 0 ] || die "image list is empty"

login_cmd() {  # <profile> <host> → the command text (plan output)
  echo "aws ecr get-login-password --profile $1 --region $(ecr_region "$2") | crane auth login -u AWS --password-stdin $2"
}

# ---- --plan: text only ---------------------------------------------------------------------
if [ "$MODE" = plan ]; then
  echo "# promote-images plan — $COUNT image(s), tag $IMAGE_TAG (no network calls made)"
  echo "# auth (throwaway DOCKER_CONFIG, 0700, removed on exit):"
  [ "$NEED_SOURCE_LOGIN" -eq 0 ] || echo "  $(login_cmd "$SOURCE_PROFILE" "$SOURCE_REGISTRY")"
  echo "  $(login_cmd "$TARGET_PROFILE" "$TARGET_REGISTRY")"
  for entry in $IMAGES; do
    parse_entry "$entry"
    echo "IMAGE $E_KIND"
    echo "  source: $E_SRC"
    echo "  target: $E_DST"
    echo "  run:    crane digest $E_SRC_REPO:$E_TAG${E_PIN:+   # must equal pin $E_PIN}"
    echo "          crane digest $E_DST   # present at same digest ⇒ skip; other digest ⇒ fail"
    echo "          crane copy $E_SRC_REPO@<source-digest> $E_DST"
    echo "          crane digest $E_DST   # must equal <source-digest>"
  done
  exit 0
fi

# ---- --resolve / --apply -------------------------------------------------------------------
command -v crane >/dev/null 2>&1 || die "crane not found on PATH — install go-containerregistry crane (v0.22.1, verified 2026-11-17) and re-run; this script does not install tools"
command -v aws >/dev/null 2>&1 || die "aws CLI not found on PATH"
echo "crane $(crane version 2>/dev/null || echo '?')"

AUTH_DIR="$(mktemp -d "${TMPDIR:-/tmp}/promote-images.XXXXXX")"
chmod 700 "$AUTH_DIR"
trap 'rm -rf "$AUTH_DIR"' EXIT
export DOCKER_CONFIG="$AUTH_DIR"

ecr_login() {  # <profile> <host>
  aws ecr get-login-password --profile "$1" --region "$(ecr_region "$2")" \
    | crane auth login -u AWS --password-stdin "$2" >/dev/null \
    || die "ECR login failed for $2 (profile $1) — needs ecr:GetAuthorizationToken"
}
[ "$NEED_SOURCE_LOGIN" -eq 0 ] || ecr_login "$SOURCE_PROFILE" "$SOURCE_REGISTRY"
ecr_login "$TARGET_PROFILE" "$TARGET_REGISTRY"

ROWS=""; FAIL=0
row() { ROWS="$ROWS$(printf '%-34s %-26s %-72s %s' "$1" "$2" "$3" "$4")
"; }

for entry in $IMAGES; do
  parse_entry "$entry"
  repo="$TARGET_PREFIX/$E_NAME"
  src_digest="$(crane digest "$E_SRC_REPO:$E_TAG" 2>/dev/null)" || src_digest=""
  if ! [[ "$src_digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    row "$repo" "$E_TAG" "-" "FAIL source unreadable ($E_SRC_REPO:$E_TAG)"; FAIL=1; continue
  fi
  if [ -n "$E_PIN" ] && [ "$src_digest" != "$E_PIN" ]; then
    row "$repo" "$E_TAG" "$src_digest" "FAIL source digest != pin $E_PIN"; FAIL=1; continue
  fi
  tgt_digest="$(crane digest "$E_DST" 2>/dev/null)" || tgt_digest=""
  if [ "$tgt_digest" = "$src_digest" ]; then
    row "$repo" "$E_TAG" "$src_digest" "SKIP already promoted"; continue
  fi
  if [ -n "$tgt_digest" ]; then
    row "$repo" "$E_TAG" "$src_digest" "FAIL target tag at other digest $tgt_digest (IMMUTABLE — use a new tag)"
    FAIL=1; continue
  fi
  if [ "$MODE" = resolve ]; then
    row "$repo" "$E_TAG" "$src_digest" "WOULD COPY"; continue
  fi
  if ! crane copy "$E_SRC_REPO@$src_digest" "$E_DST" >/dev/null; then
    row "$repo" "$E_TAG" "$src_digest" "FAIL copy"; FAIL=1; continue
  fi
  after="$(crane digest "$E_DST" 2>/dev/null)" || after=""
  if [ "$after" = "$src_digest" ]; then
    row "$repo" "$E_TAG" "$src_digest" "COPIED verified"
  else
    row "$repo" "$E_TAG" "$src_digest" "FAIL digest mismatch after copy: target ${after:-unreadable}"
    FAIL=1
  fi
done

printf '%-34s %-26s %-72s %s\n' "REPO" "TAG" "DIGEST" "RESULT"
printf '%s' "$ROWS"
if [ "$FAIL" -ne 0 ]; then
  echo " ✗ promote-images: at least one image failed (see RESULT)" >&2
  exit 1
fi
echo " ✓ promote-images ($MODE): $COUNT image(s) OK"
