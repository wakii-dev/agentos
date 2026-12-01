#!/usr/bin/env bash
# scripts/cowork/feed-upload.sh — write one Cowork update feed to the S3 bucket, or point it back.
# Spec cowork-release-pipeline T-3, Design 7 (feed contract), 12 (rollback), 18 (bridge: one call per feed).
#
#   feed-upload.sh --channel ci --version V --artifact F [--artifact F2 …] --record R --latest L
#                  [--platform darwin-aarch64] [--endpoint <updater_endpoint>] [--plan]
#   feed-upload.sh --channel ci --version V --rollback [--platform …] [--endpoint …] [--save-record FILE]
#
# ORDER (load-bearing): every artifact → releases/<V>.json → latest.json. A client reading the feed
# half-way sees the old version, never a broken new one.
# IMMUTABILITY: before the first write, every versioned key is HEAD-ed with the write credential. Same
# SHA-256 → skipped; different → `artifact_exists_different`; releases/<V>.json present →
# `release_record_exists`. A conflict stops the run BEFORE anything is written. latest.json is the only
# object overwritten.
# --plan prints the ordered object list and touches nothing (no credential, no aws call).
# --rollback copies releases/<V>.json over latest.json after checking the record exists
# (`release_record_missing`), the artifact bytes still match what was uploaded (`artifact_sha256_mismatch`)
# and verify against the channel pubkey (`signature_verify_failed`). Nothing is re-signed.
#
# PREFIX comes from the feed base (Design 7): updater_endpoint minus /cowork/updates/{{target}}-{{arch}}/latest.json,
# plus updates/ (old feed → updates/, new feed → feeds/ci-v2/updates/). --endpoint overrides the channel
# file's endpoint (the bridge uploads the same bytes to the old feed).
#
# ENV (names only): COWORK_FEED_S3_ENDPOINT (S3 endpoint URL), COWORK_RELEASE_BUCKET (required
# except with --plan), AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY (read by the aws CLI, never echoed).
# Never `set -x`: this script runs with the S3 write credential in its environment.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
. "$REPO_ROOT/scripts/ci/cowork-env.sh"
HELPER="$REPO_ROOT/scripts/ci/cowork-release-evidence.py"
BUCKET="${COWORK_RELEASE_BUCKET:-}"
CHANNEL="" VERSION="" PLATFORM="darwin-aarch64" ENDPOINT="" RECORD="" LATEST=""
PLAN=0 ROLLBACK=0 SAVE_RECORD=""
ARTIFACTS=()
TMP=""

die() { printf ' ✗ %s\n' "$*" >&2; exit 1; }
say() { printf ' · %s\n' "$*"; }
cleanup() { [ -n "$TMP" ] && rm -rf "$TMP"; return 0; }
trap cleanup EXIT

while [ $# -gt 0 ]; do
  case "$1" in
    --channel) CHANNEL="${2:-}"; shift 2 ;;
    --version) VERSION="${2:-}"; shift 2 ;;
    --platform) PLATFORM="${2:-}"; shift 2 ;;
    --endpoint) ENDPOINT="${2:-}"; shift 2 ;;
    --artifact) ARTIFACTS+=("${2:-}"); shift 2 ;;
    --record) RECORD="${2:-}"; shift 2 ;;
    --latest) LATEST="${2:-}"; shift 2 ;;
    --plan) PLAN=1; shift ;;
    --rollback) ROLLBACK=1; shift ;;
    --save-record) SAVE_RECORD="${2:-}"; shift 2 ;;
    *) die "unknown argument: $1" ;;
  esac
done
[[ "$CHANNEL" =~ ^[a-z]+$ ]] || die "--channel required (local|ci|uat|prod)"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "--version must be MAJOR.MINOR.PATCH"
[[ "$PLATFORM" =~ ^[a-z0-9_]+-[a-z0-9_]+$ ]] || die "--platform must look like darwin-aarch64"

CHANNEL_FILE="$REPO_ROOT/apps/cowork/release-channels/$CHANNEL.json"
[ -f "$CHANNEL_FILE" ] || die "release_channel_invalid: no $CHANNEL_FILE"
chan_field() { python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get(sys.argv[2]) or "")' "$CHANNEL_FILE" "$1"; }
[ -n "$ENDPOINT" ] || ENDPOINT="$(chan_field updater_endpoint)"
PREFIX="$(python3 -I "$HELPER" feed-prefix --endpoint "$ENDPOINT")"

ctype_of() {
  case "$1" in
    *.tar.gz) echo application/gzip ;;
    *.dmg) echo application/x-apple-diskimage ;;
    *.json) echo application/json ;;
    *) echo application/octet-stream ;;
  esac
}
sha_of() { shasum -a 256 "$1" | cut -d' ' -f1; }

# ── plan ─────────────────────────────────────────────────────────────────────
print_plan() {
  local n=0 f
  say "feed prefix: $PREFIX (bucket $BUCKET)"
  for f in ${ARTIFACTS[@]+"${ARTIFACTS[@]}"}; do
    n=$((n + 1)); printf 'PLAN %d %s/%s %s\n' "$n" "$PREFIX" "$(basename "$f")" "$(ctype_of "$f")"
  done
  n=$((n + 1)); printf 'PLAN %d %s/%s/releases/%s.json application/json\n' "$n" "$PREFIX" "$PLATFORM" "$VERSION"
  n=$((n + 1)); printf 'PLAN %d %s/%s/latest.json application/json (overwritten)\n' "$n" "$PREFIX" "$PLATFORM"
}
if [ "$PLAN" = 1 ]; then print_plan; exit 0; fi

# ── aws plumbing ─────────────────────────────────────────────────────────────
S3_ENDPOINT="${COWORK_FEED_S3_ENDPOINT:-}"
[ -n "$S3_ENDPOINT" ] || die "feed_s3_endpoint_unset: job environment COWORK_FEED_S3_ENDPOINT (D-7)"
[ -n "$BUCKET" ] || die "feed_bucket_unset: job environment COWORK_RELEASE_BUCKET (no default: a wrong bucket must not be guessed)"
command -v aws >/dev/null || die "aws CLI missing (scripts/ci/cowork-tools.sh --install, once on the Mac)"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/cowork-feed.XXXXXX")"; chmod 700 "$TMP"
# Path-style addressing for the FPT Cloud S3, without touching ~/.aws.
printf '[default]\ns3 =\n  addressing_style = path\n' > "$TMP/aws-config"
export AWS_CONFIG_FILE="$TMP/aws-config" AWS_EC2_METADATA_DISABLED=true
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
export AWS_PAGER=""
s3api() { aws --endpoint-url "$S3_ENDPOINT" s3api "$@"; }

# The AWS CLI starts its error with a blank line: print the whole message on one line (bounded), not line 1.
aws_err() { tr -s '\r\n' '  ' < "$TMP/err" | cut -c1-600; }

HEAD_META_SHA=""
# head_key <key>: 0 = exists (HEAD_META_SHA = sha256 metadata or ""), 1 = absent; anything else dies.
head_key() {
  local out rc=0
  out="$(s3api head-object --bucket "$BUCKET" --key "$1" 2>"$TMP/err")" || rc=$?
  if [ "$rc" -ne 0 ]; then
    if grep -qiE 'not found|404|NoSuchKey' "$TMP/err"; then HEAD_META_SHA=""; return 1; fi
    die "s3_head_failed: $1 (aws exit $rc: $(aws_err))"
  fi
  HEAD_META_SHA="$(printf '%s' "$out" | python3 -I -c 'import json,sys
d=json.load(sys.stdin)
print((d.get("Metadata") or {}).get("sha256",""))' 2>/dev/null || true)"
  return 0
}
get_key() { s3api get-object --bucket "$BUCKET" --key "$1" "$2" >/dev/null 2>"$TMP/err" || die "s3_get_failed: $1 ($(aws_err))"; }
put_key() {  # put_key <key> <file> <content-type> [sha256]
  local meta=()
  [ -n "${4:-}" ] && meta=(--metadata "sha256=$4")
  s3api put-object --bucket "$BUCKET" --key "$1" --body "$2" --content-type "$3" ${meta[@]+"${meta[@]}"} >/dev/null 2>"$TMP/err" \
    || die "s3_put_failed: $1 ($(aws_err))"
  say "wrote $1"
}

# ── rollback ─────────────────────────────────────────────────────────────────
if [ "$ROLLBACK" = 1 ]; then
  rec_key="$PREFIX/$PLATFORM/releases/$VERSION.json"
  head_key "$rec_key" || die "release_record_missing: $rec_key"
  get_key "$rec_key" "$TMP/record.json"
  if [ -n "$SAVE_RECORD" ]; then cp "$TMP/record.json" "$SAVE_RECORD"; fi
  read -r art_url sig dl_url dl_sha < <(python3 -I -c 'import json,sys
p=(json.load(open(sys.argv[1])).get("platforms") or {}).get(sys.argv[2]) or {}
print(p.get("url","-"),p.get("signature","-"),p.get("download_url","-"),p.get("sha256","-"))' "$TMP/record.json" "$PLATFORM")
  [ "$art_url" != "-" ] && [ "$sig" != "-" ] || die "release_record_missing: $rec_key has no platforms.$PLATFORM"
  art_name="$(basename "$art_url")"
  [[ "$art_name" =~ ^[A-Za-z0-9._-]+$ ]] || die "release_record_invalid: artifact name"
  head_key "$PREFIX/$art_name" || die "release_record_missing: artifact $PREFIX/$art_name is gone"
  uploaded_sha="$HEAD_META_SHA"
  get_key "$PREFIX/$art_name" "$TMP/artifact"
  have="$(sha_of "$TMP/artifact")"
  if [ -n "$uploaded_sha" ] && [ "$uploaded_sha" != "$have" ]; then
    die "artifact_sha256_mismatch: $art_name differs from what was uploaded"
  fi
  if [ "$dl_url" != "-" ] && [ "$dl_sha" != "-" ]; then
    dl_name="$(basename "$dl_url")"
    [[ "$dl_name" =~ ^[A-Za-z0-9._-]+$ ]] || die "release_record_invalid: installer name"
    head_key "$PREFIX/$dl_name" || die "release_record_missing: installer $PREFIX/$dl_name is gone"
    get_key "$PREFIX/$dl_name" "$TMP/installer"
    [ "$(sha_of "$TMP/installer")" = "$dl_sha" ] || die "artifact_sha256_mismatch: $dl_name differs from the record"
  fi
  python3 -I "$HELPER" verify --pubkey-b64 "$(chan_field updater_pubkey)" --sig-b64 "$sig" \
    --file "$TMP/artifact" --version "$VERSION"
  put_key "$PREFIX/$PLATFORM/latest.json" "$TMP/record.json" application/json
  say "rollback: $PLATFORM/latest.json now points at $VERSION"
  exit 0
fi

# ── upload ───────────────────────────────────────────────────────────────────
[ "${#ARTIFACTS[@]}" -gt 0 ] || die "at least one --artifact is required"
[ -f "$RECORD" ] || die "--record <releases/$VERSION.json source> missing"
[ -f "$LATEST" ] || die "--latest <latest.json source> missing"
for f in "${ARTIFACTS[@]}"; do
  [ -f "$f" ] || die "artifact_missing: $f"
  [[ "$(basename "$f")" =~ ^[A-Za-z0-9._-]+$ ]] || die "artifact name not allowed: $(basename "$f")"
done

# "The feed is EMPTY" (COWORK_FIRST_RELEASE=1) was judged on the PUBLIC URL, where a broken read path looks the same
# as an empty feed. The bucket itself is the authority: an existing latest.json is never overwritten on that flag.
if [ "${COWORK_FIRST_RELEASE:-0}" = 1 ] && [ "${COWORK_RELEASE_MODE:-publish}" != bridge ]; then
  if head_key "$PREFIX/$PLATFORM/latest.json"; then
    die "feed_not_empty: $PREFIX/$PLATFORM/latest.json already exists in bucket $BUCKET but COWORK_FIRST_RELEASE=1; set it to 0 and fix the public read path"
  fi
fi

# Preflight: nothing is written until every versioned key passed the immutability check.
SKIP=()
for f in "${ARTIFACTS[@]}"; do
  key="$PREFIX/$(basename "$f")"; want="$(sha_of "$f")"
  if head_key "$key"; then
    have="$HEAD_META_SHA"
    if [ -z "$have" ]; then
      get_key "$key" "$TMP/existing"; have="$(sha_of "$TMP/existing")"; rm -f "$TMP/existing"
    fi
    [ "$have" = "$want" ] || die "artifact_exists_different: $key already holds other bytes (versions are never overwritten)"
    SKIP+=("$key")
  fi
done
rec_key="$PREFIX/$PLATFORM/releases/$VERSION.json"
if head_key "$rec_key"; then die "release_record_exists: $rec_key (a version is published at most once per feed)"; fi

skipped() { local k; for k in ${SKIP[@]+"${SKIP[@]}"}; do [ "$k" = "$1" ] && return 0; done; return 1; }
for f in "${ARTIFACTS[@]}"; do
  key="$PREFIX/$(basename "$f")"
  if skipped "$key"; then say "kept $key (identical bytes already there)"; continue; fi
  put_key "$key" "$f" "$(ctype_of "$f")" "$(sha_of "$f")"
done
put_key "$rec_key" "$RECORD" application/json
put_key "$PREFIX/$PLATFORM/latest.json" "$LATEST" application/json
say "feed written: $PREFIX ($VERSION)"
