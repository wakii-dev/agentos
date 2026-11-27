#!/usr/bin/env bash
# scripts/ci/cowork-macos-build.sh — the build stage of the Jenkins jobs cowork-release-ci / -prod (agent MacStudio-iOS-Agent).
# Spec cowork-release-pipeline T-3, Design 5 (build side), 9 (what may sit on this Mac).
#
#   cowork-macos-build.sh [--channel ci|prod] [--unnotarized]   (default channel ci)
#                                           build + Developer ID sign (+ notarize unless --unnotarized)
#   cowork-macos-build.sh --cleanup         post { always }: remove temp files, check nothing secret is left
#
# What this stage may hold: the Developer ID identity already in the agent user's keychain (IT, OQ-17)
# and, when notarizing, the notary API key (Jenkins "Secret file" → APPLE_API_KEY_PATH; key id and issuer
# id are identifiers: APPLE_API_KEY / APPLE_API_ISSUER). It never holds the updater key or the S3
# credential: if one is in the environment the build stops with `channel_key_in_build_job`.
# The build itself is `scripts/cowork-release.sh --channel <ci|prod> --build-only` (throw-away build key,
# temp .sig dropped, <artifact>.manifest.json written); this script only gates, hands the credential
# over by environment, and cleans up. --unnotarized is this script's flag only: it removes the
# APPLE_API_* variables so Tauri signs with Developer ID and does not notarize (apple_signature.status
# = developer-id); cowork-release.sh has no such flag and is not given one. The notary key file is Jenkins-managed; it is never copied.
# Never `set -x`; no value read from the environment is echoed.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT_DIR="${COWORK_OUT_DIR:-$REPO_ROOT/out}"
SECRET_TMP="$REPO_ROOT/.cowork-build-tmp"
RELEASE="$REPO_ROOT/scripts/cowork-release.sh"
MODE=build
NOTARIZE=1
CHANNEL=ci

die() { printf ' ✗ %s\n' "$*" >&2; exit 1; }
say() { printf ' · %s\n' "$*"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --cleanup) MODE=cleanup ;;
    --unnotarized) NOTARIZE=0 ;;
    --channel) CHANNEL="${2:-}"; [ $# -lt 2 ] || shift ;;
    *) die "unknown argument: $1" ;;
  esac
  shift
done
case "$CHANNEL" in
  ci|prod) : ;;
  *) die "build_channel_invalid: --channel must be ci or prod, got '$CHANNEL'" ;;
esac

# ── --cleanup ────────────────────────────────────────────────────────────────
if [ "$MODE" = cleanup ]; then
  rm -rf "$SECRET_TMP" 2>/dev/null || true
  if [ -d "$OUT_DIR" ]; then
    find "$OUT_DIR" -type f \( -name '*.sig' -o -name '*.key' -o -name '*.p8' -o -name '*.p12' -o -name '*.pem' \) -delete 2>/dev/null || true
  fi
  left=""
  [ -e "$SECRET_TMP" ] && left="$SECRET_TMP"
  if [ -d "$OUT_DIR" ]; then
    f="$(find "$OUT_DIR" -type f \( -name '*.sig' -o -name '*.key' -o -name '*.p8' -o -name '*.p12' -o -name '*.pem' \) | head -n1)"
    [ -n "$f" ] && left="$f"
  fi
  [ -z "$left" ] || die "secret_file_left: $left"
  # The .p12 fallback path lets Tauri add a temp keychain to the user's list; it must be gone.
  if command -v security >/dev/null; then
    if security list-keychains -d user 2>/dev/null | grep -iE 'tauri|cowork-build' >/dev/null; then
      die "keychain_not_cleaned: a temporary build keychain is still in the user's keychain list"
    fi
  fi
  say "cleanup: no secret file or temp keychain left"
  exit 0
fi

# ── gates (before any build) ─────────────────────────────────────────────────
# The updater key and the S3 credential belong to stage 4 (publish) only.
for v in TAURI_SIGNING_PRIVATE_KEY TAURI_SIGNING_PRIVATE_KEY_PASSWORD COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY \
         COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY_PASSWORD AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY; do
  [ -z "${!v:-}" ] || die "channel_key_in_build_job: $v is set in the macOS build job (publish stage only, Design 9)"
done

IDENTITY="${APPLE_SIGNING_IDENTITY:-}"
case "$IDENTITY" in
  "Developer ID Application:"*) ;;
  *) die "developer_id_identity_missing: APPLE_SIGNING_IDENTITY must name a 'Developer ID Application: …' identity (no ad-hoc path)" ;;
esac
command -v security >/dev/null || die "developer_id_identity_missing: the 'security' tool is not on this agent"
if ! security find-identity -v -p codesigning 2>/dev/null | grep -F "\"$IDENTITY\"" >/dev/null; then
  die "developer_id_identity_missing: '$IDENTITY' is not a valid codesigning identity in the agent user's keychain (IT, OQ-17)"
fi
say "signing identity present in the agent keychain"

if [ "$NOTARIZE" = 1 ]; then
  [ -n "${APPLE_API_KEY_PATH:-}" ] && [ -f "${APPLE_API_KEY_PATH:-/nonexistent}" ] \
    || die "notary_credential_missing: APPLE_API_KEY_PATH (Jenkins credential cowork-apple-notary-api) is unset or not a file"
  [ -n "${APPLE_API_KEY:-}" ] || die "notary_credential_missing: APPLE_API_KEY (Key ID) is unset (job environment, IT)"
  [ -n "${APPLE_API_ISSUER:-}" ] || die "notary_credential_missing: APPLE_API_ISSUER (Issuer ID) is unset (job environment, IT)"
  export APPLE_API_KEY APPLE_API_ISSUER APPLE_API_KEY_PATH
  FLAGS=()
  say "notarize: on"
else
  unset APPLE_API_KEY APPLE_API_ISSUER APPLE_API_KEY_PATH
  FLAGS=()
  say "notarize: off (--unnotarized, Developer ID signed only)"
fi
export APPLE_SIGNING_IDENTITY="$IDENTITY"

# Toolchain: ONE directory owned by this job (cargo/, rustup/, node/, bin/), put on PATH by cowork-env.sh.
# The agent is shared with the mobile team; nothing else on the Mac is touched.
. "$REPO_ROOT/scripts/ci/cowork-env.sh"
TOOLS="$COWORK_TOOLS_DIR"
say "toolchain dir: $TOOLS"
for t in cargo node npm; do
  command -v "$t" >/dev/null || die "toolchain_missing: '$t' is not on PATH (expected under $TOOLS; run scripts/ci/cowork-tools.sh to see the install command)"
done

mkdir -p "$OUT_DIR" "$SECRET_TMP"
# One workspace for the whole job (no stash): drop the previous build's outputs so the publish stage can
# never pick up a stale artifact, manifest or evidence file.
rm -f "$OUT_DIR"/*.app.tar.gz "$OUT_DIR"/*.app.tar.gz.manifest.json "$OUT_DIR"/*.dmg "$OUT_DIR"/*.zip "$OUT_DIR"/release-evidence.json "$OUT_DIR"/appcenter-evidence.json
chmod 700 "$SECRET_TMP"

# ── signing keychain (spec decision A, OQ-17) ────────────────────────────────────────
# The Developer ID identity lives in the mobile team's `build` keychain of the agent user. That keychain
# is locked; their own pipelines unlock it at the start of each run, so this job does too. Password:
# Jenkins credential cowork-build-keychain, this stage only, dropped from the environment right after.
# Not re-locked afterwards (a concurrent mobile build may need it) and key ACLs are not touched
# (no set-key-partition-list on a shared keychain). Residual risk: `security unlock-keychain -p` shows
# the password in argv for a moment (ADR 0109).
KEYCHAIN="${COWORK_BUILD_KEYCHAIN:-}"
[ -n "$KEYCHAIN" ] || { [ -f "$HOME/Library/Keychains/build.keychain-db" ] && KEYCHAIN="$HOME/Library/Keychains/build.keychain-db"; } || true
if [ -n "${COWORK_BUILD_KEYCHAIN_PASSWORD:-}" ]; then
  [ -n "$KEYCHAIN" ] && [ -f "$KEYCHAIN" ] || die "keychain_unlock_failed: a keychain password is bound but the keychain file was not found (COWORK_BUILD_KEYCHAIN)"
  security unlock-keychain -p "$COWORK_BUILD_KEYCHAIN_PASSWORD" "$KEYCHAIN" >/dev/null 2>&1 \
    || die "keychain_unlock_failed: could not unlock $KEYCHAIN (wrong or stale cowork-build-keychain credential)"
  say "signing keychain unlocked (left as found: not re-locked)"
fi
unset COWORK_BUILD_KEYCHAIN_PASSWORD
# Fail loud before the long build: can this identity really sign here (locked keychain, key ACL)?
PROBE="$SECRET_TMP/sign-probe"
cp /usr/bin/true "$PROBE"
CS_ARGS=(--force --sign "$IDENTITY")
[ -z "$KEYCHAIN" ] || CS_ARGS+=(--keychain "$KEYCHAIN")
# codesign's own message (paths and an OSStatus name, never a secret) says WHY: errSecInternalComponent or
# "User interaction is not allowed" = the keychain is locked in this non-GUI session; "no identity found" = wrong
# keychain list. Show its first lines instead of guessing.
if ! probe_err="$(codesign "${CS_ARGS[@]}" "$PROBE" 2>&1 >/dev/null)"; then
  die "keychain_sign_probe_failed: codesign with '$IDENTITY' failed on a probe file; codesign said: $(printf '%s' "$probe_err" | head -n 3 | tr '\n' ' ' | cut -c1-300) (keychain locked, or the key does not allow codesign; set COWORK_UNLOCK_KEYCHAIN=1 with credential cowork-build-keychain, or ask the mobile team / IT)"
fi
rm -f "$PROBE"
say "codesign probe OK"
# Tauri styles the DMG window through Finder (AppleScript). A launchd/Jenkins agent has no usable Finder, so
# the bundler stalls ("AppleEvent timed out -1712") and `tauri build` fails after the .app is already signed.
# With CI set, tauri-bundler passes --skip-jenkins (dmg/mod.rs) and skips only that cosmetic step.
export CI=true
TMPDIR="$SECRET_TMP" bash "$RELEASE" --channel "$CHANNEL" --build-only ${FLAGS[@]+"${FLAGS[@]}"} --out-dir "$OUT_DIR"
# A notarizing run must end notarized: if Tauri signed but did not staple, the app would ship as plain
# Developer ID with the credential bound, i.e. a silent downgrade. Stop here, named, before the stash.
if [ "$NOTARIZE" = 1 ]; then
  for m in "$OUT_DIR"/*.app.tar.gz.manifest.json; do
    [ -f "$m" ] || die "artifact_missing: no $OUT_DIR/*.app.tar.gz.manifest.json after the build"
    st="$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get("apple_signature",{}).get("status",""))' "$m")"
    [ "$st" = notarized ] || die "notarize_not_confirmed: the build ran with the notary credential but apple_signature.status is '$st' ($(basename "$m"))"
  done
fi

# ── .zip of the signed .app for the App Center (B 2026-11-23) ───────────────────────────────────────
# After the notarize check, so the .app is already stapled when notarized. `ditto -c -k --sequesterRsrc
# --keepParent` keeps the signature (plain `zip` breaks it); the zip is then extracted into a private temp dir
# and checked with codesign, so a zip that would not open signed on a user's Mac fails here, named.
APP_BUNDLE=""
for a in "$REPO_ROOT"/apps/cowork/src-tauri/target/release/bundle/macos/*.app; do
  if [ -d "$a" ]; then APP_BUNDLE="$a"; break; fi
done
[ -n "$APP_BUNDLE" ] || die "zip_source_missing: no *.app under apps/cowork/src-tauri/target/release/bundle/macos after the build"
ART=""
for m in "$OUT_DIR"/rai-cowork-*-aarch64.app.tar.gz; do
  if [ -f "$m" ]; then ART="$m"; fi
done
[ -n "$ART" ] || die "artifact_missing: no $OUT_DIR/rai-cowork-<version>-aarch64.app.tar.gz to take the version from"
ZIP_VER="$(basename "$ART")"
ZIP_VER="${ZIP_VER#rai-cowork-}"
ZIP_VER="${ZIP_VER%-aarch64.app.tar.gz}"
ZIP_OUT="$OUT_DIR/rai-cowork-$ZIP_VER-aarch64.zip"
rm -f "$ZIP_OUT"
ditto -c -k --sequesterRsrc --keepParent "$APP_BUNDLE" "$ZIP_OUT" \
  || die "zip_source_missing: ditto could not zip $(basename "$APP_BUNDLE")"
ZIP_CHECK="$(mktemp -d "$SECRET_TMP/zipcheck.XXXXXX")"
chmod 700 "$ZIP_CHECK"
ditto -x -k "$ZIP_OUT" "$ZIP_CHECK" || die "zip_signature_invalid: $(basename "$ZIP_OUT") does not extract"
codesign --verify --deep --strict "$ZIP_CHECK/$(basename "$APP_BUNDLE")" >/dev/null 2>&1 \
  || die "zip_signature_invalid: the .app inside $(basename "$ZIP_OUT") fails codesign --verify --deep --strict"
rm -rf "$ZIP_CHECK"
say "zip: $(basename "$ZIP_OUT") (signature verified after extraction)"
say "build done → $OUT_DIR"
