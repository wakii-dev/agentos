#!/usr/bin/env bash
# scripts/ci/cowork-ios-build.sh — the build stage of the Jenkins jobs cowork-release-ci-ios / cowork-release-prod-ios
# (agent MacStudio-iOS-Agent). GitLab #2710, spec cowork-release-pipeline R-19, R-20 (§Design 23, 24). B 2026-12-03:
# iOS is distributed through the company App Center, signed Enterprise In-House; no S3 feed, no updater key, no uat.
#
#   cowork-ios-build.sh --channel ci|prod   fetch the signing identity with fastlane match (read only), generate the
#                                           Xcode project signed by hand with it, build the .ipa, verify it, write
#                                           out/rai-cowork-<version>-ios.ipa
#   cowork-ios-build.sh --cleanup           post { always }: drop temp files, check no secret file is left in out/
#
# Signing (R-20, like the mobile team's jobs on this agent): `fastlane match enterprise --readonly` on the mobile
# team's certificates repo (branch enterprise) installs the In-House certificate in the build keychain and the
# profile "match InHouse <bundle>" in Xcode's profile dir (both locations are read); read only, it never creates or
# revokes anything. Inputs: MATCH_PASSWORD (Jenkins credential shared with the mobile job) and
# COWORK_BUILD_KEYCHAIN_PASSWORD (credential cowork-build-keychain, the one the macOS job uses), both bound only
# around this script; git read access to the repo is the agent's own.
# Keychain (#2745): the build keychain (${COWORK_BUILD_KEYCHAIN:-~/Library/Keychains/build.keychain-db}), like the
# mobile jobs, never the login keychain: that one locks with the agent user's session (codesign then fails with
# errSecInternalComponent, iOS prod #4). The script unlocks it each run, match imports into it, and codesign reads
# only it (OTHER_CODE_SIGN_FLAGS --keychain). Not re-locked afterwards (a concurrent mobile build may need it).
# Residual risk: `security unlock-keychain -p` shows the password in argv for a moment (ADR 0109).
# tauri-cli 2.12.3 sets manual signing only from IOS_CERTIFICATE / IOS_MOBILE_PROVISION (`synchronize_project_config`),
# and its project.yml template sets no CODE_SIGN_STYLE (Xcode's default, Automatic, cannot use an In-House profile).
# xcodegen runs only in `tauri ios init`, so the script adds the three signing settings to gen/apple/project.yml and
# regenerates; tauri merges its export keys over gen/apple/ExportOptions.plist, where the script writes the method
# (`enterprise`, which tauri's ExportMethod does not have) and the profile + certificate tauri adds only in its own
# manual-signing path.
# Login on iOS is out of scope (B 2026-12-03, #2713). Never `set -x`; no value read from the environment is echoed.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_DIR="$REPO_ROOT/apps/cowork"
TAURI_DIR="$APP_DIR/src-tauri"
OUT_DIR="${COWORK_OUT_DIR:-$REPO_ROOT/out}"
SECRET_TMP="$REPO_ROOT/.cowork-ios-tmp"
# fastlane (2.225+) installs profiles where the agent's Xcode reads them: Xcode 16+ uses UserData, older the legacy dir.
PROFILES_DIRS=("$HOME/Library/Developer/Xcode/UserData/Provisioning Profiles" "$HOME/Library/MobileDevice/Provisioning Profiles")
TEAM_ID="${APPLE_TEAM_ID:-44KB27KZ38}"
# The mobile team's match storage (same values as their Matchfile, spec §Design 24).
MATCH_GIT_URL="https://git2.fptshop.com.vn/mobile-team/devops/fastlane/certificates.git"
MATCH_GIT_BRANCH=enterprise
SIGN_IDENTITY="iPhone Distribution"
MODE=build
CHANNEL=""

die() { printf ' ✗ %s\n' "$*" >&2; exit 1; }
say() { printf ' · %s\n' "$*"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --cleanup) MODE=cleanup ;;
    --channel) CHANNEL="${2:-}"; [ $# -lt 2 ] || shift ;;
    *) die "unknown argument: $1" ;;
  esac
  shift
done

# ── --cleanup ────────────────────────────────────────────────────────────────
if [ "$MODE" = cleanup ]; then
  rm -rf "$SECRET_TMP" 2>/dev/null || true
  left=""
  [ -e "$SECRET_TMP" ] && left="$SECRET_TMP"
  if [ -d "$OUT_DIR" ]; then
    f="$(find "$OUT_DIR" -type f \( -name '*.p12' -o -name '*.mobileprovision' -o -name '*.key' -o -name '*.pem' \) | sed -n 1p)"
    [ -n "$f" ] && left="$f"
  fi
  [ -z "$left" ] || die "secret_file_left: $left"
  say "cleanup: no secret file left"
  exit 0
fi

# Each channel has its own App ID (R-20a); there is no uat on iOS.
case "$CHANNEL" in
  ci) BUNDLE_ID=vn.frt.raicowork.ci ;;
  prod) BUNDLE_ID=vn.frt.raicowork ;;
  *) die "build_channel_invalid: --channel must be ci or prod, got '$CHANNEL'" ;;
esac
PROFILE_NAME="match InHouse $BUNDLE_ID"

# ── gates (before any build) ─────────────────────────────────────────────────
# Nothing of the desktop release belongs here: no updater key, no S3 credential, no notary key.
for v in TAURI_SIGNING_PRIVATE_KEY TAURI_SIGNING_PRIVATE_KEY_PASSWORD COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY \
         COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY_PASSWORD AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY APPLE_API_KEY_PATH; do
  [ -z "${!v:-}" ] || die "channel_key_in_build_job: $v is set in the iOS build (App Center only, #2710)"
done
# tauri's own env signing would replace the match profile with a temporary keychain (R-20b).
for v in IOS_CERTIFICATE IOS_CERTIFICATE_PASSWORD IOS_MOBILE_PROVISION; do
  [ -z "${!v:-}" ] || die "tauri_signing_env_set: $v is set; iOS signs with fastlane match only (R-20b)"
done
[ -n "${MATCH_PASSWORD:-}" ] \
  || die "match_password_missing: MATCH_PASSWORD (the mobile job's match credential) is empty"
[ -n "${COWORK_BUILD_KEYCHAIN_PASSWORD:-}" ] \
  || die "keychain_password_missing: COWORK_BUILD_KEYCHAIN_PASSWORD (credential cowork-build-keychain) is empty"
KEYCHAIN="${COWORK_BUILD_KEYCHAIN:-$HOME/Library/Keychains/build.keychain-db}"
case "$KEYCHAIN" in
  *login.keychain*) die "keychain_login_refused: COWORK_BUILD_KEYCHAIN points at the login keychain (it locks with the session, #2745)" ;;
esac
[ -f "$KEYCHAIN" ] || die "keychain_missing: $KEYCHAIN not found (the mobile team's build keychain; COWORK_BUILD_KEYCHAIN to override)"
case "${BUILD_NUMBER:-}" in
  ''|*[!0-9]*) die "build_number_invalid: BUILD_NUMBER (CFBundleVersion, App Center VersionCode) must be an integer" ;;
esac
# From here the match password lives in a plain shell variable: npm, the front-end build and tauri never see it.
MATCH_PASS="$MATCH_PASSWORD"
KC_PASS="$COWORK_BUILD_KEYCHAIN_PASSWORD"
unset MATCH_PASSWORD COWORK_BUILD_KEYCHAIN_PASSWORD

# Toolchain: the job's own directory (scripts/ci/cowork-env.sh). `tauri ios init` would `brew install` xcodegen,
# libimobiledevice and cocoapods when it does not find them (cargo-mobile2 0.22.5 apple/deps), i.e. change the
# Mac shared with the mobile team: every one must already be on PATH, or the build stops here, named.
. "$REPO_ROOT/scripts/ci/cowork-env.sh"
for t in cargo rustup node npm xcodebuild xcodegen pod idevicesyslog fastlane security plutil codesign unzip; do
  command -v "$t" >/dev/null || die "tool_missing: '$t' is not on PATH (xcodegen: bash scripts/ci/cowork-tools.sh --install; pod / idevicesyslog / fastlane: the mobile team's, never brew from this job)"
done
installed_targets="$(rustup target list --installed 2>/dev/null || true)"
printf '%s\n' "$installed_targets" | grep -x aarch64-apple-ios >/dev/null \
  || die "tool_missing: rust target aarch64-apple-ios (bash scripts/ci/cowork-tools.sh --install)"
# Xcode's "Build Rust Code" step gets only TAURI*/WRY*/CARGO_*/RUST_*/TMPDIR/PATH (tauri-cli 2.12.3 mobile env_vars):
# RUSTUP_HOME is dropped and the rustup proxy would fall back to ~/.rustup. Put the toolchain's own bin first.
TOOLCHAIN_BIN="$(dirname "$(rustup which cargo)")" || die "tool_missing: rustup which cargo failed"
PATH="$TOOLCHAIN_BIN:$PATH"; export PATH
say "toolchain present (tools dir $COWORK_TOOLS_DIR)"

mkdir -p "$OUT_DIR" "$SECRET_TMP"
chmod 700 "$SECRET_TMP"
rm -f "$OUT_DIR"/*.ipa "$OUT_DIR"/ios-build-evidence.json "$OUT_DIR"/appcenter-evidence.json

# ── signing identity: fastlane match, read only, into the build keychain ─────
security unlock-keychain -p "$KC_PASS" "$KEYCHAIN" >/dev/null 2>&1 \
  || die "keychain_unlock_failed: could not unlock $KEYCHAIN (wrong or stale cowork-build-keychain credential)"
say "build keychain unlocked: $KEYCHAIN (left as found: not re-locked)"
# Run in an empty directory so no Fastfile/Matchfile is picked up: every value is on this command line; the keychain
# password goes by environment (MATCH_KEYCHAIN_PASSWORD), never argv.
mkdir -p "$SECRET_TMP/match"
(cd "$SECRET_TMP/match" \
  && MATCH_PASSWORD="$MATCH_PASS" MATCH_KEYCHAIN_PASSWORD="$KC_PASS" FASTLANE_SKIP_UPDATE_CHECK=1 \
     FASTLANE_HIDE_CHANGELOG=1 CI=true \
     fastlane match enterprise --readonly --git_url "$MATCH_GIT_URL" --git_branch "$MATCH_GIT_BRANCH" \
       --storage_mode git --team_id "$TEAM_ID" --app_identifier "$BUNDLE_ID" --keychain_name "$KEYCHAIN") \
  || die "match_failed: fastlane match enterprise --readonly for $BUNDLE_ID failed (is its profile in the match repo? spec OQ-36)"
unset MATCH_PASS KC_PASS
# Fail loud before the long build: can the identity sign from the build keychain alone (locked keychain, key ACL)?
PROBE="$SECRET_TMP/sign-probe"
cp /usr/bin/true "$PROBE"
codesign --force --sign "$SIGN_IDENTITY" --keychain "$KEYCHAIN" "$PROBE" >/dev/null 2>&1 \
  || die "keychain_sign_probe_failed: '$SIGN_IDENTITY' cannot sign from $KEYCHAIN (locked, missing identity or key ACL)"
rm -f "$PROBE"
say "codesign probe: '$SIGN_IDENTITY' signs from the build keychain"

# The profile Xcode will resolve by name must be there: In-House, this team, this bundle, not expired.
DECODED="$SECRET_TMP/profiles"; mkdir -p "$DECODED"
n=0
for pdir in "${PROFILES_DIRS[@]}"; do
  for f in "$pdir"/*.mobileprovision; do
    [ -f "$f" ] || continue
    n=$((n + 1))
    security cms -D -i "$f" > "$DECODED/$n.plist" 2>/dev/null || rm -f "$DECODED/$n.plist"
  done
done
PROFILE_UUID="$(python3 -I - "$DECODED" "$PROFILE_NAME" "$TEAM_ID" "$BUNDLE_ID" <<'PY'
import datetime, glob, os, plistlib, sys
d, name, team, bundle = sys.argv[1:5]
now = datetime.datetime.now(datetime.timezone.utc)
found, why = [], []
for f in glob.glob(os.path.join(d, "*.plist")):
    p = plistlib.load(open(f, "rb"))
    if p.get("Name") != name:
        continue
    exp = p.get("ExpirationDate")
    if team not in p.get("TeamIdentifier", []): why.append("wrong team")
    elif p.get("Entitlements", {}).get("application-identifier") != f"{team}.{bundle}": why.append("wrong bundle")
    elif p.get("ProvisionsAllDevices") is not True: why.append("not In-House")
    elif exp is None or exp.replace(tzinfo=datetime.timezone.utc) <= now: why.append("expired")
    else: found.append((p.get("CreationDate") or datetime.datetime.min, p["UUID"]))
if not found:
    print(f"match_profile_missing: no valid '{name}' after match" + (f" ({', '.join(why)})" if why else ""),
          file=sys.stderr)
    sys.exit(1)
print(max(found)[1])
PY
)" || die "match_profile_missing: see the reason above"
rm -rf "$DECODED"
say "match: profile '$PROFILE_NAME' (In-House, team $TEAM_ID), uuid $PROFILE_UUID"

# ── build ────────────────────────────────────────────────────────────────────
VERSION="$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["version"])' "$TAURI_DIR/tauri.conf.json")"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "version_invalid: tauri.conf.json version '$VERSION' is not x.y.z"

(cd "$REPO_ROOT/services/ui-v2" && npm ci --no-audit --no-fund)
(cd "$APP_DIR" && npm ci --no-audit --no-fund)
(cd "$APP_DIR/../cowork-extension" && npm ci --no-audit --no-fund)

# The channel's bundle id, the team and CFBundleVersion = BUILD_NUMBER (= App Center VersionCode), for both
# `ios init` and `ios build`. `--build-number` is not used: tauri-cli 2.12.3 would make CFBundleVersion
# "<version>.<n>" (four parts) through agvtool. beforeBuildCommand is emptied (tauri skips an empty hook): the
# front end is built below.
# productName = the channel's app name (ci: "RAI Cowork CI", scripts/cowork-product-name.sh).
OVERLAY="$SECRET_TMP/ios-overlay.json"
PRODUCT_NAME="$(bash "$REPO_ROOT/scripts/cowork-product-name.sh" "$CHANNEL")" || die "product_name_invalid: channel $CHANNEL"
python3 -I -c 'import json,sys
json.dump({"productName":sys.argv[5],"identifier":sys.argv[2],"build":{"beforeBuildCommand":""},
           "bundle":{"iOS":{"developmentTeam":sys.argv[3],"bundleVersion":sys.argv[4]}}},open(sys.argv[1],"w"))' \
  "$OVERLAY" "$BUNDLE_ID" "$TEAM_ID" "$BUILD_NUMBER" "$PRODUCT_NAME"

(cd "$APP_DIR" && npm run build && npm --prefix ../cowork-extension run build) \
  || die "frontend_build_failed: npm run build (apps/cowork, apps/cowork-extension)"

export CI=true
export APPLE_DEVELOPMENT_TEAM="$TEAM_ID"
# The channel under both names: tauri-cli forwards only TAURI*/CARGO_*/RUST_*/WRY* to the Xcode "Build Rust Code"
# step (build.rs MOBILE_CHANNEL_ENV).
export COWORK_RELEASE_CHANNEL="$CHANNEL"
export TAURI_COWORK_RELEASE_CHANNEL="$CHANNEL"
# The App Center VersionCode the app reports when it checks for updates (#2747; build.rs reads TAURI_* on mobile).
export TAURI_COWORK_BUILD_CODE="$BUILD_NUMBER"

# gen/apple is generated per run (not committed): same tauri-cli, same config, no stale project.
APPLE_DIR="$TAURI_DIR/gen/apple"
rm -rf "$APPLE_DIR"
(cd "$APP_DIR" && npx tauri ios init --ci --skip-targets-install --config "$OVERLAY") \
  || die "ios_init_failed: tauri ios init failed (see above)"
EXPORT_OPTS="$APPLE_DIR/ExportOptions.plist"
[ -f "$EXPORT_OPTS" ] || die "ios_init_failed: no $EXPORT_OPTS after tauri ios init"

# Manual signing with the match profile: added to the app's base settings in project.yml, then regenerated.
python3 -I - "$APPLE_DIR/project.yml" "$SIGN_IDENTITY" "$PROFILE_NAME" "$KEYCHAIN" <<'PY' || die "signing_config_missing: see the reason above"
import sys
path, identity, profile, keychain = sys.argv[1:5]
lines = open(path, encoding="utf-8").read().split("\n")
try:
    i = lines.index("settingGroups:")
    j = lines.index("  app:", i + 1)
    k = lines.index("    base:", j + 1)
except ValueError:
    print("signing_config_missing: settingGroups.app.base not found in gen/apple/project.yml", file=sys.stderr)
    sys.exit(1)
# The iphoneos-only identity too, as tauri does in its own manual path: an SDK-specific value would win otherwise.
lines[k + 1:k + 1] = ["      CODE_SIGN_STYLE: Manual", f'      CODE_SIGN_IDENTITY: "{identity}"',
                      f'      "CODE_SIGN_IDENTITY[sdk=iphoneos*]": "{identity}"',
                      f'      PROVISIONING_PROFILE_SPECIFIER: "{profile}"',
                      # codesign reads the build keychain only, never a locked login keychain (#2745).
                      f'      OTHER_CODE_SIGN_FLAGS: "--keychain {keychain}"']
open(path, "w", encoding="utf-8").write("\n".join(lines))
PY
(cd "$APPLE_DIR" && xcodegen generate --spec project.yml) || die "ios_init_failed: xcodegen generate failed"
PBXPROJ=""
for p in "$APPLE_DIR"/*.xcodeproj/project.pbxproj; do [ -f "$p" ] && PBXPROJ="$p"; done
[ -n "$PBXPROJ" ] || die "signing_config_missing: no project.pbxproj under gen/apple after xcodegen"
grep -Eq 'CODE_SIGN_STYLE = Manual;' "$PBXPROJ" \
  && grep -Fq "CODE_SIGN_IDENTITY = \"$SIGN_IDENTITY\";" "$PBXPROJ" \
  && grep -Fq "\"CODE_SIGN_IDENTITY[sdk=iphoneos*]\" = \"$SIGN_IDENTITY\";" "$PBXPROJ" \
  && grep -Fq "PROVISIONING_PROFILE_SPECIFIER = \"$PROFILE_NAME\";" "$PBXPROJ" \
  && grep -Fq "OTHER_CODE_SIGN_FLAGS = \"--keychain $KEYCHAIN\";" "$PBXPROJ" \
  || die "signing_config_missing: the generated project does not sign manually with '$PROFILE_NAME'"

plutil -replace method -string enterprise "$EXPORT_OPTS"
plutil -replace signingStyle -string manual "$EXPORT_OPTS"
plutil -replace signingCertificate -string "$SIGN_IDENTITY" "$EXPORT_OPTS"
plutil -replace teamID -string "$TEAM_ID" "$EXPORT_OPTS"
plutil -replace provisioningProfiles -json "{\"$BUNDLE_ID\": \"$PROFILE_NAME\"}" "$EXPORT_OPTS"
say "Xcode project signs manually with '$PROFILE_NAME'; export method enterprise"

(cd "$APP_DIR" && TMPDIR="$SECRET_TMP" npx tauri ios build --ci --config "$OVERLAY" --target aarch64) \
  || die "ios_build_failed: tauri ios build exited $?"

IPA=""
while IFS= read -r f; do
  [ -z "$IPA" ] || die "ipa_ambiguous: more than one .ipa under gen/apple/build"
  IPA="$f"
done < <(find "$APPLE_DIR/build" -name '*.ipa' -type f 2>/dev/null)
[ -n "$IPA" ] || die "ipa_missing: tauri ios build produced no .ipa under gen/apple/build"

# ── verify what a user will install ──────────────────────────────────────────
CHECK="$(mktemp -d "$SECRET_TMP/ipacheck.XXXXXX")"
unzip -q "$IPA" -d "$CHECK" || die "ipa_invalid: $(basename "$IPA") does not unzip"
APP_BUNDLE=""
for a in "$CHECK"/Payload/*.app; do
  if [ -d "$a" ]; then APP_BUNDLE="$a"; fi
done
[ -n "$APP_BUNDLE" ] || die "ipa_invalid: no Payload/*.app in $(basename "$IPA")"
codesign --verify --deep --strict "$APP_BUNDLE" >/dev/null 2>&1 \
  || die "ipa_signature_invalid: the .app inside $(basename "$IPA") fails codesign --verify --deep --strict"
security cms -D -i "$APP_BUNDLE/embedded.mobileprovision" > "$CHECK/embedded.plist" 2>/dev/null \
  || die "ipa_profile_missing: no readable embedded.mobileprovision in the .app"
EMBEDDED_UUID="$(python3 -I - "$CHECK/embedded.plist" "$APP_BUNDLE/Info.plist" "$PROFILE_NAME" "$TEAM_ID" "$BUNDLE_ID" \
  "$VERSION" "$BUILD_NUMBER" <<'PY'
import plistlib, sys
emb = plistlib.load(open(sys.argv[1], "rb")); info = plistlib.load(open(sys.argv[2], "rb"))
name, team, bundle, version, build = sys.argv[3:8]
bad = []
if emb.get("Name") != name: bad.append(f"embedded profile '{emb.get('Name')}' is not '{name}'")
if emb.get("ProvisionsAllDevices") is not True: bad.append("embedded profile is not In-House")
if emb.get("Entitlements", {}).get("application-identifier") != f"{team}.{bundle}":
    bad.append("embedded profile is for another App ID")
if info.get("CFBundleIdentifier") != bundle: bad.append(f"CFBundleIdentifier {info.get('CFBundleIdentifier')} != {bundle}")
if info.get("CFBundleShortVersionString") != version: bad.append(f"CFBundleShortVersionString {info.get('CFBundleShortVersionString')} != {version}")
if str(info.get("CFBundleVersion")) != build: bad.append(f"CFBundleVersion {info.get('CFBundleVersion')} != {build}")
if bad:
    print("ipa_mismatch: " + "; ".join(bad), file=sys.stderr); sys.exit(1)
print(emb.get("UUID", ""))
PY
)" || die "ipa_mismatch: see the reason above"
rm -rf "$CHECK"

DEST="$OUT_DIR/rai-cowork-$VERSION-ios.ipa"
cp "$IPA" "$DEST"
python3 -I -c 'import json,sys,hashlib,datetime,os.path
a=sys.argv
json.dump({"channel":a[2],"bundle_id":a[3],"version":a[4],"build_number":int(a[5]),"profile_uuid":a[6],
           "profile_name":a[7],"ipa":os.path.basename(a[8]),
           "ipa_sha256":hashlib.sha256(open(a[8],"rb").read()).hexdigest(),
           "signature":"enterprise-in-house","signing":"fastlane-match-readonly",
           "at":datetime.datetime.now(datetime.timezone.utc).isoformat()},
          open(a[1],"w"),indent=2)' "$OUT_DIR/ios-build-evidence.json" "$CHANNEL" "$BUNDLE_ID" "$VERSION" \
  "$BUILD_NUMBER" "$EMBEDDED_UUID" "$PROFILE_NAME" "$DEST"
say "ipa: $(basename "$DEST") (In-House, profile '$PROFILE_NAME', bundle and version verified after unzip)"
