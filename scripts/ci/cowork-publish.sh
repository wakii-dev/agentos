#!/usr/bin/env bash
# scripts/ci/cowork-publish.sh — version gate, publish and smoke stages of the Jenkins jobs cowork-release-ci / -prod.
# Spec cowork-release-pipeline T-3, Design 4 (stages + error codes), 5, 7, 9, 12, 18.
#
#   cowork-publish.sh --gate <platform> <channel>        stage 2: version gate. NO secret, never reads a credential.
#                                                        exit 0 = publish, exit 3 = version_already_published
#   cowork-publish.sh <platform> <channel>               stage 4 (inside withCredentials): sign → key id → minisign -V
#                                                        → artifact → releases/<v>.json → latest.json → evidence
#   cowork-publish.sh --dry-run <platform> <channel>     --verify-only + feed-upload --plan; no secret, no upload
#   cowork-publish.sh --smoke <platform> <channel>       stage 5: public feed only (cowork-release.sh --verify-feed)
#   cowork-publish.sh --cleanup                          post { always }: delete temp files, fail if a secret file is left
# <platform> is `macos` (darwin-aarch64, job cowork-release-ci) or `windows` (windows-x86_64, job
# Windows-cowork-release-ci, spec cowork-app-builds §Design 7: the signed rai-cowork-<v>-x64-setup.exe that
# cowork-windows-build.sh left in out/, published through cowork-release.sh --windows-release-artifact). Mode comes from the job parameters, exported by Jenkins:
#   COWORK_RELEASE_MODE=publish|bridge|rollback · COWORK_BRIDGE_FROM=<commit> · COWORK_ROLLBACK_TO=<version>
# ENV read (names only): TAURI_SIGNING_PRIVATE_KEY[_PASSWORD] (stage 4, not rollback), COWORK_PREV_TAURI_SIGNING_
# PRIVATE_KEY[_PASSWORD] (bridge), AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY, COWORK_FEED_S3_ENDPOINT,
# COWORK_OUT_DIR (default ./out), BUILD_NUMBER / BUILD_URL / BUILD_USER_ID / COWORK_TRIGGERED_BY (evidence).
# Secrets stay in the environment: nothing here writes one to a file, argv or log; never `set -x`.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
. "$REPO_ROOT/scripts/ci/cowork-env.sh"
HELPER="$REPO_ROOT/scripts/ci/cowork-release-evidence.py"
RELEASE="$REPO_ROOT/scripts/cowork-release.sh"
UPLOAD="$REPO_ROOT/scripts/cowork/feed-upload.sh"
OUT_DIR="${COWORK_OUT_DIR:-$REPO_ROOT/out}"
WORK="$REPO_ROOT/.cowork-publish-tmp"
MODE="${COWORK_RELEASE_MODE:-publish}"
BRIDGE_FROM="${COWORK_BRIDGE_FROM:-}"
ROLLBACK_TO="${COWORK_ROLLBACK_TO:-}"
PLATFORM_KEY=""                  # set from <platform> below: darwin-aarch64 | windows-x86_64
SECRET_VARS=(TAURI_SIGNING_PRIVATE_KEY TAURI_SIGNING_PRIVATE_KEY_PASSWORD COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY
  COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY_PASSWORD AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN)

die() { printf ' ✗ %s\n' "$*" >&2; exit 1; }
say() { printf ' · %s\n' "$*"; }
helper() { python3 -I "$HELPER" "$@"; }
drop_secrets() { local v; for v in "${SECRET_VARS[@]}"; do unset "$v"; done; }

# ── tiny readers (no secret involved) ────────────────────────────────────────
json_get() {  # json_get <file> <dotted.path> → value or empty
  python3 -I -c 'import json,sys
d=json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."):
    d=d.get(k) if isinstance(d,dict) else None
print("" if d is None else d)' "$1" "$2"
}
tree_version() { json_get "$REPO_ROOT/apps/cowork/src-tauri/tauri.conf.json" version; }
chan_file() { echo "$REPO_ROOT/apps/cowork/release-channels/$1.json"; }

# Old-feed side of a bridge (Design 18): endpoint + pubkey of the channel file AT the commit. The gate
# and the signing are cowork-release.sh's; this is only what the pre-upload re-check needs.
bridge_old() {  # bridge_old <channel>: fills OLD_ENDPOINT / OLD_PUBKEY
  local channel="$1" rel
  rel="apps/cowork/release-channels/$channel.json"
  [ -n "$BRIDGE_FROM" ] || die "bridge_from_missing: COWORK_BRIDGE_FROM is empty"
  mkdir -p "$WORK"; chmod 700 "$WORK"
  git -C "$REPO_ROOT" show "$BRIDGE_FROM:$rel" > "$WORK/old-channel.json" 2>/dev/null     || die "bridge_from_missing: $rel is absent at $BRIDGE_FROM"
  OLD_ENDPOINT="$(json_get "$WORK/old-channel.json" updater_endpoint)"
  OLD_PUBKEY="$(json_get "$WORK/old-channel.json" updater_pubkey)"
}

# ── stage 2: version gate ────────────────────────────────────────────────────
# One gate, one implementation: `cowork-release.sh --version-gate` (public HTTP only; exit 0 = publish,
# 3 = version_already_published, 1 = a named error). The secret variables are removed first, so
# nothing below can read one, and no credential read exists on this path.
do_gate() {
  local channel="$1"; local -a extra=()
  drop_secrets
  case "$MODE" in
    rollback) say "gate: rollback mode has no version gate"; return 0 ;;
    bridge) extra=(--bridge-from "$BRIDGE_FROM") ;;
    publish) ;;
    *) die "COWORK_RELEASE_MODE must be publish|bridge|rollback, got '$MODE'" ;;
  esac
  bash "$RELEASE" --channel "$channel" --version-gate ${extra[@]+"${extra[@]}"} --target "$PLATFORM_KEY"
}

# ── stage 4 helpers ──────────────────────────────────────────────────────────
need_env() { local v; for v in "$@"; do [ -n "${!v:-}" ] || die "${NEED_CODE:-env_missing}: $v is not set"; done; }
find_one() {  # find_one <dir> <glob> → the single match, else empty
  local -a m=(); local f
  for f in "$1"/$2; do [ -e "$f" ] && m+=("$f"); done
  [ "${#m[@]}" = 1 ] && printf '%s' "${m[0]}"
  return 0
}
feed_json() {  # feed_json <endpoint> <prefix> <object>… → one JSON object for the evidence
  python3 -I -c 'import json,sys;print(json.dumps({"endpoint":sys.argv[1],"prefix":sys.argv[2],"objects":sys.argv[3:]}))' "$@"
}

# Checks the signature before any byte leaves the machine (Design 5 steps 5-6): key id first, then an
# independent minisign -V. $1 = latest.json, $2 = pubkey (b64), $3 = artifact, $4 = version, $5 = mismatch code.
# cowork-release.sh already did both; this is the second net, so a bug there cannot reach the bucket.
check_signed() {
  local latest="$1" pubkey="$2" art="$3" version="$4" code="$5" want got sig
  want="$(helper key-id --pubkey-b64 "$pubkey")"
  got="$(helper key-id --latest "$latest" --platform "$PLATFORM_KEY")"
  [ "$want" = "$got" ] || die "$code: signed with key $got, expected $want"
  sig="$(json_get "$latest" "platforms.$PLATFORM_KEY.signature")"
  helper verify --pubkey-b64 "$pubkey" --sig-b64 "$sig" --file "$art" --version "$version"
}

# upload_feed <channel> <version> <endpoint> <stage-root> <artifact>… : one feed, in the fixed order.
upload_feed() {
  local channel="$1" version="$2" ep="$3" root="$4"; shift 4
  local dir f prefix; local -a args=()
  prefix="$(helper feed-prefix --endpoint "$ep")"; dir="$root/$prefix/$PLATFORM_KEY"
  for f in "$@"; do args+=(--artifact "$f"); done
  bash "$UPLOAD" --channel "$channel" --version "$version" --platform "$PLATFORM_KEY" --endpoint "$ep" "${args[@]}" \
    --record "$dir/releases/$version.json" --latest "$dir/latest.json"
}

# The built artifact in out/ and the flag cowork-release.sh takes for it. macOS: the .app.tar.gz (+ .dmg
# installer); Windows: the setup.exe, which is both the update package and the installer (no second file).
find_artifact() {
  case "$PLATFORM" in
    macos)
      ART="$(find_one "$OUT_DIR" '*.app.tar.gz')"; [ -n "$ART" ] || die "artifact_missing: exactly one $OUT_DIR/*.app.tar.gz expected (stage 3 output)"
      DMG="$(find_one "$OUT_DIR" '*.dmg')"; ART_FLAG=--macos-artifact ;;
    windows)
      ART="$(find_one "$OUT_DIR" '*-x64-setup.exe')"; [ -n "$ART" ] || die "artifact_missing: exactly one $OUT_DIR/*-x64-setup.exe expected (stage 3 output)"
      DMG=""; ART_FLAG=--windows-release-artifact ;;
  esac
}

do_publish() {
  local channel="$1" cf version commit art dmg manifest root new_ep new_prefix latest new_kid old_kid="" old_latest=""
  cf="$(chan_file "$channel")"; [ -f "$cf" ] || die "release_channel_invalid: $cf"
  version="$(tree_version)"; commit="$(git -C "$REPO_ROOT" rev-parse HEAD)"
  NEED_CODE=s3_credential_missing need_env AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
  NEED_CODE=feed_s3_endpoint_unset need_env COWORK_FEED_S3_ENDPOINT
  NEED_CODE=updater_key_missing need_env TAURI_SIGNING_PRIVATE_KEY
  if [ "$MODE" = bridge ]; then NEED_CODE=updater_prev_key_missing need_env COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY; fi

  find_artifact; art="$ART"; dmg="$DMG"
  manifest="$art.manifest.json"; [ -f "$manifest" ] || die "artifact_manifest_missing: $manifest"

  # cowork-release.sh runs the version gate first (Design 5 step 1: the feed may have moved since
  # stage 2), checks the manifest against the bytes, signs, compares key ids, runs minisign -V and
  # stages every object under <root>/<prefix>/ exactly as it goes into the bucket. It uploads nothing.
  root="$WORK/feed"; mkdir -p "$root"; chmod 700 "$WORK"
  local -a extra=()
  if [ "$MODE" = bridge ]; then extra=(--bridge-from "$BRIDGE_FROM"); fi
  TMPDIR="$WORK" bash "$RELEASE" --channel "$channel" "$ART_FLAG" "$art" ${extra[@]+"${extra[@]}"} --out-dir "$root"

  new_ep="$(json_get "$cf" updater_endpoint)"; new_prefix="$(helper feed-prefix --endpoint "$new_ep")"
  latest="$root/$new_prefix/$PLATFORM_KEY/latest.json"
  [ -f "$latest" ] && [ -f "$root/$new_prefix/$PLATFORM_KEY/releases/$version.json" ] \
    || die "artifact_missing: cowork-release.sh staged no $new_prefix/$PLATFORM_KEY/{latest.json,releases/$version.json}"
  check_signed "$latest" "$(json_get "$cf" updater_pubkey)" "$art" "$version" updater_key_mismatch
  new_kid="$(helper key-id --latest "$latest" --platform "$PLATFORM_KEY")"
  if [ "$MODE" = bridge ]; then
    bridge_old "$channel"
    old_latest="$root/$(helper feed-prefix --endpoint "$OLD_ENDPOINT")/$PLATFORM_KEY/latest.json"
    [ -f "$old_latest" ] || die "bridge_previous_key_mismatch: no old-feed latest.json staged for $OLD_ENDPOINT"
    check_signed "$old_latest" "$OLD_PUBKEY" "$art" "$version" bridge_previous_key_mismatch
    old_kid="$(helper key-id --latest "$old_latest" --platform "$PLATFORM_KEY")"
  fi

  # Everything verified: only now bytes leave. Bridge: new feed first, then the old one (Design 18).
  local -a files=("$art") feeds=() names=()
  [ -z "$dmg" ] || files+=("$dmg")
  local f; for f in "${files[@]}"; do names+=("$(basename "$f")"); done
  names+=("$PLATFORM_KEY/releases/$version.json" "$PLATFORM_KEY/latest.json")
  upload_feed "$channel" "$version" "$new_ep" "$root" "${files[@]}"
  feeds+=("$(feed_json "$new_ep" "$new_prefix" "${names[@]}")")
  if [ "$MODE" = bridge ]; then
    upload_feed "$channel" "$version" "$OLD_ENDPOINT" "$root" "${files[@]}"
    feeds+=("$(feed_json "$OLD_ENDPOINT" "$(helper feed-prefix --endpoint "$OLD_ENDPOINT")" "${names[@]}")")
  fi
  write_evidence "$channel" "$version" "$commit" "$art" "${dmg:-}" "$new_kid" "$old_kid" "${feeds[@]}"
  say "published $version ($MODE)"
}

write_evidence() {  # write_evidence <channel> <version> <commit> <art> <dmg> <kid> <prev-kid> <feed-json>…
  local channel="$1" version="$2" commit="$3" art="$4" dmg="$5" kid="$6" prev="$7"; shift 7
  local -a fa=() ; local j
  for j in "$@"; do fa+=(--feed "$j"); done
  local trig="${COWORK_TRIGGERED_BY:-${BUILD_USER_ID:-$(git -C "$REPO_ROOT" log -1 --format=%an 2>/dev/null || echo unknown)}}"
  local art_sha=""; [ -z "$art" ] || art_sha="$(sha_of "$art")"
  local dmg_sha=""; [ -z "$dmg" ] || dmg_sha="$(sha_of "$dmg")"
  helper write --out "$OUT_DIR/release-evidence.json" --mode "$MODE" --channel "$channel" --platform "$PLATFORM_KEY" \
    --version "$version" --commit "$commit" --triggered-by "$trig" --artifact-sha256 "$art_sha" \
    --build-number "${BUILD_NUMBER:-}" --build-url "${BUILD_URL:-}" \
    --installer-sha256 "$dmg_sha" --key-id "$kid" --previous-key-id "$prev" ${fa[@]+"${fa[@]}"}
  say "evidence → $OUT_DIR/release-evidence.json"
}
sha_of() { shasum -a 256 "$1" | cut -d' ' -f1; }

do_rollback() {
  local channel="$1" cf ep kid="" commit
  [[ "$ROLLBACK_TO" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "rollback_target_missing: COWORK_ROLLBACK_TO must be a published MAJOR.MINOR.PATCH"
  NEED_CODE=s3_credential_missing need_env AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
  NEED_CODE=feed_s3_endpoint_unset need_env COWORK_FEED_S3_ENDPOINT
  cf="$(chan_file "$channel")"; ep="$(json_get "$cf" updater_endpoint)"
  mkdir -p "$WORK"; chmod 700 "$WORK"
  bash "$UPLOAD" --channel "$channel" --version "$ROLLBACK_TO" --platform "$PLATFORM_KEY" --endpoint "$ep" --rollback --save-record "$WORK/rollback-record.json"
  kid="$(helper key-id --latest "$WORK/rollback-record.json" --platform "$PLATFORM_KEY")"
  commit="$(git -C "$REPO_ROOT" rev-parse HEAD)"
  write_evidence "$channel" "$ROLLBACK_TO" "$commit" "" "" "$kid" "" \
    "$(feed_json "$ep" "$(helper feed-prefix --endpoint "$ep")" "$PLATFORM_KEY/latest.json")"
}

# ── dry-run: no secret, no upload ────────────────────────────────────────────
do_dry_run() {
  local channel="$1" cf version art dmg ep
  drop_secrets
  cf="$(chan_file "$channel")"; ep="$(json_get "$cf" updater_endpoint)"; version="$(tree_version)"
  if [ "$MODE" = rollback ]; then
    [[ "$ROLLBACK_TO" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "rollback_target_missing: COWORK_ROLLBACK_TO must be a MAJOR.MINOR.PATCH"
    say "dry-run: rollback would copy releases/$ROLLBACK_TO.json over $PLATFORM_KEY/latest.json in $(helper feed-prefix --endpoint "$ep")"
    return 0
  fi
  find_artifact; art="$ART"; dmg="$DMG"
  local -a extra=() args=(--artifact "$art")
  [ -z "$dmg" ] || args+=(--artifact "$dmg")
  if [ "$MODE" = bridge ]; then extra=(--bridge-from "$BRIDGE_FROM"); fi
  mkdir -p "$WORK"; chmod 700 "$WORK"
  # exit 3 = version_already_published: the normal state of a rehearsal on a tree that was not bumped.
  # A real run would skip stages 4-5 there, so the rehearsal reports it and stays green (the manifest
  # is not compared: the gate stops first); any other non-zero exit is a named failure.
  local rc=0
  TMPDIR="$WORK" bash "$RELEASE" --channel "$channel" "$ART_FLAG" "$art" --verify-only ${extra[@]+"${extra[@]}"} --out-dir "$WORK/feed" || rc=$?
  if [ "$rc" = 3 ]; then
    say "dry-run: version gate says version_already_published; a real run would skip stages 4-5 (manifest not compared)"
    return 0
  fi
  [ "$rc" = 0 ] || exit "$rc"
  bash "$UPLOAD" --plan --channel "$channel" --version "$version" --platform "$PLATFORM_KEY" --endpoint "$ep" "${args[@]}"
  if [ "$MODE" = bridge ]; then
    bridge_old "$channel"
    bash "$UPLOAD" --plan --channel "$channel" --version "$version" --platform "$PLATFORM_KEY" --endpoint "$OLD_ENDPOINT" "${args[@]}"
  fi
}

# ── stage 5: smoke ───────────────────────────────────────────────────────────
do_smoke() {
  local channel="$1" version rc=0
  drop_secrets
  if [ "$MODE" = rollback ]; then version="$ROLLBACK_TO"; else version="$(tree_version)"; fi
  [ -n "$version" ] || die "feed_smoke_failed:version: no version to check"
  bash "$RELEASE" --channel "$channel" --verify-feed "$version" --target "$PLATFORM_KEY" || rc=$?
  if [ "$rc" = 0 ] && [ "$MODE" = bridge ]; then
    bash "$RELEASE" --channel "$channel" --verify-feed "$version" --target "$PLATFORM_KEY" --bridge-from "$BRIDGE_FROM" || rc=$?
  fi
  if [ "$rc" != 0 ]; then
    helper smoke --evidence "$OUT_DIR/release-evidence.json" --status failed --check "verify-feed exit $rc"
    die "feed_smoke_failed:verify-feed (exit $rc, see the named check above)"
  fi
  helper smoke --evidence "$OUT_DIR/release-evidence.json" --status ok --check "verify-feed $version"
  say "smoke: feed serves $version"
}

# ── --cleanup ────────────────────────────────────────────────────────────────
do_cleanup() {
  local left="" f
  # Everything secret-bearing this job leaves in the shared workspace: the publish temp (staged feed,
  # old-channel copy, rollback record) and the build temp. The tools dir (~/cowork-tools) is persistent, never deleted.
  rm -rf "$WORK" "$REPO_ROOT/.cowork-build-tmp" 2>/dev/null || true
  if [ -d "$OUT_DIR" ]; then
    find "$OUT_DIR" -type f \( -name '*.key' -o -name '*.p8' -o -name '*.p12' -o -name '*.pem' \) -delete 2>/dev/null || true
  fi
  [ ! -e "$WORK" ] || left="$WORK"
  [ ! -e "$REPO_ROOT/.cowork-build-tmp" ] || left="$REPO_ROOT/.cowork-build-tmp"
  if [ -d "$OUT_DIR" ]; then
    f="$(find "$OUT_DIR" -type f \( -name '*.key' -o -name '*.p8' -o -name '*.p12' -o -name '*.pem' \) | head -n1)"
    [ -z "$f" ] || left="$f"
  fi
  [ -z "$left" ] || die "secret_file_left: $left"
  say "cleanup: no secret file left"
}

# ── dispatch ─────────────────────────────────────────────────────────────────
ACTION=publish
while [ $# -gt 0 ]; do
  case "$1" in
    --gate) ACTION=gate; shift ;;
    --dry-run) ACTION=dry-run; shift ;;
    --smoke) ACTION=smoke; shift ;;
    --cleanup) ACTION=cleanup; shift ;;
    -*) die "unknown argument: $1" ;;
    *) break ;;
  esac
done
if [ "$ACTION" = cleanup ]; then do_cleanup; exit 0; fi
PLATFORM="${1:-}"; CHANNEL="${2:-}"
case "$PLATFORM" in
  macos) PLATFORM_KEY=darwin-aarch64 ;;
  windows) PLATFORM_KEY=windows-x86_64 ;;
  *) die "platform_unsupported: '$PLATFORM' (macos | windows)" ;;
esac
case "$CHANNEL" in
  ci) : ;;
  # R-18: the prod key is new, there is no old prod feed to bridge from.
  prod) [ "$MODE" != bridge ] || die "channel_unsupported: COWORK_RELEASE_MODE=bridge exists for ci only" ;;
  *) die "channel_unsupported: '$CHANNEL' (Jenkins publishes ci or prod; uat is deferred)" ;;
esac

case "$ACTION" in
  gate) rc=0; do_gate "$CHANNEL" || rc=$?; exit "$rc" ;;
  dry-run) do_dry_run "$CHANNEL" ;;
  smoke) do_smoke "$CHANNEL" ;;
  publish) if [ "$MODE" = rollback ]; then do_rollback "$CHANNEL"; else do_publish "$CHANNEL"; fi ;;
esac
