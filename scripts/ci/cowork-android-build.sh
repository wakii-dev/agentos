#!/usr/bin/env bash
# scripts/ci/cowork-android-build.sh — the build stage of the Jenkins jobs cowork-release-ci-android /
# cowork-release-prod-android (agent MacStudio-Android-Agent). GitLab #2748, spec cowork-release-pipeline R-21
# (§Design 25). B 2026-12-05: Android is distributed through the company App Center as a universal .apk
# (arm64-v8a + armeabi-v7a) signed release with RAI Cowork's own keystore (one keystore for both channels).
#
#   cowork-android-build.sh --channel ci|prod   build the unsigned release .apk with tauri, zipalign + apksigner sign
#                                               it, verify it, write out/rai-cowork-<version>-android.apk and
#                                               out/android-build-evidence.json
#   cowork-android-build.sh --cleanup           post { always }: drop the temp dir (keystore copy), check no
#                                               keystore is left in out/ (keystore_not_cleaned otherwise)
#
# Inputs (Jenkins, bound only around this script in stage 2):
#   COWORK_ANDROID_KEYSTORE           path of the Secret file `cowork-android-keystore` (PKCS12, alias raicowork)
#   COWORK_ANDROID_KEYSTORE_PASSWORD  Secret text `cowork-android-keystore-password`
#   COWORK_ANDROID_CERT_SHA256        expected SHA-256 of the signing certificate (public, set in the Jenkinsfile).
#                                     Unset / REPLACE-ME: refused (android_cert_sha256_unset) unless
#                                     COWORK_RELEASE_DRY_RUN=1, where the build goes on and prints the real digest;
#                                     the evidence then says cert_verified=false and cowork-appcenter.sh refuses it.
#   BUILD_NUMBER                      Jenkins build number = versionCode = App Center VersionCode
# Both secret values are read once into plain shell variables and unset from the environment before anything else
# runs: npm, the front-end build, tauri and Gradle never see them. The keystore is copied into a 0700 temp dir only
# for `apksigner sign` and removed right after; the password reaches apksigner by environment (--ks-pass env:...),
# never argv.
#
# tauri-cli 2.12.3 (read 2026-12-05, tag tauri-cli-v2.12.3): the Gradle template (templates/mobile/android/app/
# build.gradle.kts) has no signingConfig for release, so `tauri android build --apk` leaves
# gen/android/app/build/outputs/apk/universal/release/app-universal-release-unsigned.apk (cargo-mobile2 0.22.5
# android/apk.rs apks_paths + opts.rs Profile::suffixes); versionCode comes from tauri.conf `bundle.android.versionCode`
# through app/tauri.properties (src/mobile/android/mod.rs generate_tauri_properties); with --ci a missing SDK/NDK is an
# error, never a download (mod.rs ensure_sdk/ensure_ndk); the NDK is taken from NDK_HOME; the Rust step gets only
# TAURI*/WRY*/CARGO_*/RUST_*/TMPDIR/PATH (src/mobile/mod.rs env_vars).
# Never `set -x`; no secret value is echoed. Never brew, never an install into a shared dir.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_DIR="$REPO_ROOT/apps/cowork"
TAURI_DIR="$APP_DIR/src-tauri"
OUT_DIR="${COWORK_OUT_DIR:-$REPO_ROOT/out}"
SECRET_TMP="$REPO_ROOT/.cowork-android-tmp"
KEY_ALIAS=raicowork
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
  [ ! -e "$SECRET_TMP" ] || left="$SECRET_TMP"
  if [ -d "$OUT_DIR" ]; then
    f="$(find "$OUT_DIR" -type f \( -name '*.jks' -o -name '*.keystore' -o -name '*.p12' -o -name '*.pfx' \
      -o -name '*.key' -o -name '*.pem' \) | sed -n 1p)"
    [ -z "$f" ] || left="$f"
  fi
  [ -z "$left" ] || die "keystore_not_cleaned: $left"
  say "cleanup: no keystore left"
  exit 0
fi

# Each channel has its own package (R-21a); there is no uat on Android.
case "$CHANNEL" in
  ci) PACKAGE=vn.frt.raicowork.ci ;;
  prod) PACKAGE=vn.frt.raicowork ;;
  *) die "build_channel_invalid: --channel must be ci or prod, got '$CHANNEL'" ;;
esac

# ── gates (before any build) ─────────────────────────────────────────────────
# Nothing of the desktop release belongs here: no updater key, no S3 credential, no notary key.
for v in TAURI_SIGNING_PRIVATE_KEY TAURI_SIGNING_PRIVATE_KEY_PASSWORD COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY \
         COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY_PASSWORD AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY APPLE_API_KEY_PATH; do
  [ -z "${!v:-}" ] || die "channel_key_in_build_job: $v is set in the Android build (App Center only, #2748)"
done
[ -n "${COWORK_ANDROID_KEYSTORE:-}" ] && [ -f "${COWORK_ANDROID_KEYSTORE:-}" ] \
  || die "keystore_missing: COWORK_ANDROID_KEYSTORE (Secret file cowork-android-keystore) is not a file"
[ -n "${COWORK_ANDROID_KEYSTORE_PASSWORD:-}" ] \
  || die "keystore_password_missing: COWORK_ANDROID_KEYSTORE_PASSWORD (credential cowork-android-keystore-password) is empty"
case "${BUILD_NUMBER:-}" in
  ''|*[!0-9]*|0) die "build_number_invalid: BUILD_NUMBER (versionCode, App Center VersionCode) must be a positive integer" ;;
esac
[ "${#BUILD_NUMBER}" -le 9 ] || die "build_number_invalid: BUILD_NUMBER is above Android's versionCode range"
EXPECTED_CERT="$(printf '%s' "${COWORK_ANDROID_CERT_SHA256:-}" | tr -d ':' | tr 'A-Z' 'a-z')"
CERT_SET=1
case "$EXPECTED_CERT" in
  ''|replace-me*) CERT_SET=0 ;;
  *[!0-9a-f]*) die "android_cert_sha256_invalid: COWORK_ANDROID_CERT_SHA256 is not a hex SHA-256" ;;
esac
[ "$CERT_SET" = 0 ] || [ "${#EXPECTED_CERT}" = 64 ] \
  || die "android_cert_sha256_invalid: COWORK_ANDROID_CERT_SHA256 must be 64 hex digits"
if [ "$CERT_SET" = 0 ]; then
  [ "${COWORK_RELEASE_DRY_RUN:-0}" = 1 ] \
    || die "android_cert_sha256_unset: COWORK_ANDROID_CERT_SHA256 is unset or REPLACE-ME; only a dry run may build without it"
  say "COWORK_ANDROID_CERT_SHA256 unset (dry run): the digest is printed, the .apk cannot be published"
fi
# From here the secrets live in plain (not exported) shell variables only.
KS_SRC="$COWORK_ANDROID_KEYSTORE"
KS_PASS="$COWORK_ANDROID_KEYSTORE_PASSWORD"
unset COWORK_ANDROID_KEYSTORE COWORK_ANDROID_KEYSTORE_PASSWORD

# ── toolchain: report every version, then stop naming all that is missing (OQ-40) ───────────────
. "$REPO_ROOT/scripts/ci/cowork-env.sh"
missing=()
miss() { missing+=("$1"); printf ' ✗ tool_missing:%s — %s\n' "$1" "$2" >&2; }
ver() { printf ' · tool %-12s %s\n' "$1" "$2"; }
latest_dir() {  # latest_dir <dir>: its highest-versioned sub-directory (numeric compare, macOS has no sort -V);
  # at the same version a release beats a preview (36.0.0 over 36.0.0-rc1)
  python3 -I -c 'import os,re,sys
d = sys.argv[1]
subs = [s for s in os.listdir(d) if os.path.isdir(os.path.join(d, s))]
def key(s):
    parts = re.split(r"[.-]", s)
    return ([int(x) for x in parts if x.isdigit()], all(x.isdigit() for x in parts))
print(os.path.join(d, max(subs, key=key)) if subs else "")' "$1"
}

ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
# Jenkins agents often do not export the SDK path: fall back to the macOS default SDK location (where
# Android Studio / sdkmanager install it; MacStudio-Android-Agent has it there, #2748).
if [ -z "$ANDROID_HOME" ] && [ -d "$HOME/Library/Android/sdk" ]; then ANDROID_HOME="$HOME/Library/Android/sdk"; fi
if [ -n "$ANDROID_HOME" ] && [ -d "$ANDROID_HOME" ]; then
  ver ANDROID_HOME "$ANDROID_HOME"
else
  miss ANDROID_HOME "set ANDROID_HOME to the agent's Android SDK"
fi
NDK=""
if [ -n "${ANDROID_NDK_HOME:-}" ]; then NDK="$ANDROID_NDK_HOME"
elif [ -n "${NDK_HOME:-}" ]; then NDK="$NDK_HOME"
elif [ -n "$ANDROID_HOME" ] && [ -d "$ANDROID_HOME/ndk" ]; then
  NDK="$(latest_dir "$ANDROID_HOME/ndk")"
fi
if [ -n "$NDK" ] && [ -d "$NDK" ]; then
  ver ndk "$NDK ($(sed -n 's/^Pkg.Revision *= *//p' "$NDK/source.properties" 2>/dev/null || echo '?'))"
else
  miss ndk "no NDK: ANDROID_NDK_HOME / NDK_HOME / \$ANDROID_HOME/ndk/<version> (sdkmanager, by the agent's owner)"
fi
BT=""
if [ -n "$ANDROID_HOME" ] && [ -d "$ANDROID_HOME/build-tools" ]; then
  BT="$(latest_dir "$ANDROID_HOME/build-tools")"
fi
for t in apksigner zipalign aapt2; do
  if [ -n "$BT" ] && [ -x "$BT/$t" ]; then ver "$t" "$BT/$t"
  else miss "$t" "no \$ANDROID_HOME/build-tools/<version>/$t (sdkmanager 'build-tools;<version>')"; fi
done
JAVA="java"
[ -z "${JAVA_HOME:-}" ] || JAVA="$JAVA_HOME/bin/java"
if command -v "$JAVA" >/dev/null 2>&1; then
  jv="$("$JAVA" -version 2>&1 | sed -n 1p)"
  ver java "$jv"
  jmajor="$(printf '%s' "$jv" | sed -n 's/.*version "\([0-9]*\).*/\1/p')"
  [ -n "$jmajor" ] && [ "$jmajor" -ge 17 ] || miss "java>=17" "the JDK found is '$jv' (set JAVA_HOME to a JDK 17+)"
else
  miss java "no java on PATH and no JAVA_HOME"
fi
for t in node npm cargo rustup; do
  if command -v "$t" >/dev/null 2>&1; then ver "$t" "$("$t" --version 2>/dev/null | sed -n 1p)"
  else miss "$t" "not on PATH (job tools dir ${COWORK_TOOLS_DIR:-}, scripts/ci/cowork-tools.sh)"; fi
done
if command -v rustup >/dev/null 2>&1; then
  installed_targets="$(rustup target list --installed 2>/dev/null || true)"
  for rt in aarch64-linux-android armv7-linux-androideabi; do
    # Here-string, not `printf | grep -q`: under pipefail grep stopping at the match sends printf SIGPIPE and an
    # installed target reads as missing (#3156).
    grep -qx "$rt" <<<"$installed_targets" || miss "rust-target-$rt" "rustup target add $rt (by a person, in the job's rustup)"
  done
fi
[ "${#missing[@]}" = 0 ] || die "tool_missing:${missing[0]} (${#missing[@]} missing, listed above; this job installs nothing)"
# The Gradle step gets PATH but not RUSTUP_HOME: put the toolchain's own bin first (as the iOS job does).
RUSTUP_CARGO="$(rustup which cargo)" && [ -n "$RUSTUP_CARGO" ] || die "tool_missing:cargo (rustup which cargo failed)"
TOOLCHAIN_BIN="$(dirname "$RUSTUP_CARGO")"
PATH="$TOOLCHAIN_BIN:$PATH"
export PATH ANDROID_HOME NDK_HOME="$NDK"
[ -z "${JAVA_HOME:-}" ] || export JAVA_HOME
# Gradle caches in the job's own tools dir, not in the ~/.gradle the mobile team's jobs use.
export GRADLE_USER_HOME="$COWORK_TOOLS_DIR/gradle"

mkdir -p "$OUT_DIR" "$SECRET_TMP"
chmod 700 "$SECRET_TMP"
rm -f "$OUT_DIR"/*.apk "$OUT_DIR"/android-build-evidence.json "$OUT_DIR"/appcenter-evidence.json

# ── build ────────────────────────────────────────────────────────────────────
VERSION="$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["version"])' "$TAURI_DIR/tauri.conf.json")"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "version_invalid: tauri.conf.json version '$VERSION' is not x.y.z"

(cd "$REPO_ROOT/services/ui-v2" && npm ci --no-audit --no-fund)
(cd "$APP_DIR" && npm ci --no-audit --no-fund)
(cd "$APP_DIR/../cowork-extension" && npm ci --no-audit --no-fund)

# The channel's package and versionCode = BUILD_NUMBER, for both `android init` and `android build`.
# beforeBuildCommand is emptied (tauri skips an empty hook): the front end is built below.
# productName = the channel's app name (ci: "RAI Cowork CI", scripts/cowork-product-name.sh).
OVERLAY="$SECRET_TMP/android-overlay.json"
PRODUCT_NAME="$(bash "$REPO_ROOT/scripts/cowork-product-name.sh" "$CHANNEL")" || die "product_name_invalid: channel $CHANNEL"
python3 -I -c 'import json,sys
json.dump({"productName":sys.argv[4],"identifier":sys.argv[2],"build":{"beforeBuildCommand":""},
           "bundle":{"android":{"versionCode":int(sys.argv[3])}}},open(sys.argv[1],"w"))' \
  "$OVERLAY" "$PACKAGE" "$BUILD_NUMBER" "$PRODUCT_NAME"

(cd "$APP_DIR" && npm run build && npm --prefix ../cowork-extension run build) \
  || die "frontend_build_failed: npm run build (apps/cowork, apps/cowork-extension)"

export CI=true
# The channel under both names: tauri-cli forwards only TAURI*/CARGO_*/RUST_*/WRY* to the Rust step (build.rs).
export COWORK_RELEASE_CHANNEL="$CHANNEL"
export TAURI_COWORK_RELEASE_CHANNEL="$CHANNEL"
# The App Center VersionCode the app reports when it checks for updates (#2747; build.rs reads TAURI_* on mobile).
export TAURI_COWORK_BUILD_CODE="$BUILD_NUMBER"

# gen/android is generated per run (not committed): same tauri-cli, same config, no stale project.
ANDROID_DIR="$TAURI_DIR/gen/android"
rm -rf "$ANDROID_DIR"
(cd "$APP_DIR" && npx tauri android init --ci --skip-targets-install --config "$OVERLAY") \
  || die "android_init_failed: tauri android init failed (see above)"
# The SDK is the agent's (R-21g): AGP must not download a missing platform / build-tools / NDK into it, it fails
# naming the package instead (AGP BooleanOption android.builder.sdkDownload).
[ -f "$ANDROID_DIR/gradle.properties" ] || die "android_init_failed: no $ANDROID_DIR/gradle.properties after tauri android init"
printf '\n# cowork-android-build.sh: never install into the shared SDK\nandroid.builder.sdkDownload=false\n' \
  >> "$ANDROID_DIR/gradle.properties"
(cd "$APP_DIR" && npx tauri android build --ci --apk --target aarch64 --target armv7 --config "$OVERLAY") \
  || die "android_build_failed: tauri android build exited $?"

UNSIGNED="$ANDROID_DIR/app/build/outputs/apk/universal/release/app-universal-release-unsigned.apk"
[ -f "$UNSIGNED" ] || die "apk_missing: no $UNSIGNED after tauri android build"

# ── sign: zipalign, then apksigner with the keystore copied into the 0700 temp dir ──────────────
ALIGNED="$SECRET_TMP/aligned.apk"
SIGNED="$SECRET_TMP/signed.apk"
# 16 KB page alignment for the native libraries when build-tools has it (35+), 4 KB (-p) otherwise.
BT_MAJOR="$(basename "$BT" | cut -d. -f1)"
if [ "$BT_MAJOR" -ge 35 ] 2>/dev/null; then ALIGN_OPT=(-P 16); else ALIGN_OPT=(-p); fi
"$BT/zipalign" -f "${ALIGN_OPT[@]}" 4 "$UNSIGNED" "$ALIGNED" || die "apk_align_failed: zipalign failed"

KS_COPY="$SECRET_TMP/release.p12"
trap 'rm -f "${KS_COPY:-}"' EXIT
(umask 077 && cp "$KS_SRC" "$KS_COPY") || die "keystore_missing: could not copy the keystore into $SECRET_TMP"
COWORK_ANDROID_KS_PASS="$KS_PASS" "$BT/apksigner" sign --ks "$KS_COPY" --ks-type PKCS12 \
  --ks-key-alias "$KEY_ALIAS" --ks-pass env:COWORK_ANDROID_KS_PASS --key-pass env:COWORK_ANDROID_KS_PASS \
  --out "$SIGNED" "$ALIGNED" || die "apk_sign_failed: apksigner sign failed (keystore, alias $KEY_ALIAS or password)"
rm -f "$KS_COPY"
unset KS_PASS
[ ! -e "$KS_COPY" ] || die "keystore_not_cleaned: $KS_COPY"

# ── verify what a user will install ──────────────────────────────────────────
CERTS="$("$BT/apksigner" verify --print-certs "$SIGNED" 2>&1)" \
  || die "apk_signature_invalid: apksigner verify failed: $(printf '%s' "$CERTS" | tr '\n' ' ')"
ACTUAL_CERT="$(printf '%s\n' "$CERTS" | sed -n 's/^Signer #1 certificate SHA-256 digest: *//p' | tr -d ':' | tr 'A-F' 'a-f')"
[ "$(printf '%s\n' "$CERTS" | grep -c '^Signer #[0-9]* certificate SHA-256 digest:')" = 1 ] && [ -n "$ACTUAL_CERT" ] \
  || die "apk_signature_invalid: expected exactly one signer in apksigner verify --print-certs"
say "signing certificate SHA-256: $ACTUAL_CERT"
CERT_VERIFIED=false
if [ "$CERT_SET" = 1 ]; then
  [ "$ACTUAL_CERT" = "$EXPECTED_CERT" ] \
    || die "android_cert_mismatch: the .apk is signed by $ACTUAL_CERT, COWORK_ANDROID_CERT_SHA256 is $EXPECTED_CERT"
  CERT_VERIFIED=true
fi
BADGING="$("$BT/aapt2" dump badging "$SIGNED" 2>&1)" \
  || die "apk_invalid: aapt2 dump badging failed: $(printf '%s' "$BADGING" | tail -n 3 | tr '\n' ' ')"
printf '%s\n' "$BADGING" | python3 -I -c 'import re,sys
pkg, version, code = sys.argv[1:4]
line = next((l for l in sys.stdin.read().splitlines() if l.startswith("package:")), "")
got = dict(re.findall(r"(\w+)=\x27([^\x27]*)\x27", line))
bad = [f"{k} {got.get(k)} != {v}" for k, v in (("name", pkg), ("versionName", version), ("versionCode", code))
       if got.get(k) != v]
if bad:
    print("apk_mismatch: " + "; ".join(bad), file=sys.stderr); sys.exit(1)' "$PACKAGE" "$VERSION" "$BUILD_NUMBER" \
  || die "apk_mismatch: see the reason above"

DEST="$OUT_DIR/rai-cowork-$VERSION-android.apk"
cp "$SIGNED" "$DEST"
rm -f "$ALIGNED" "$SIGNED"
python3 -I -c 'import json,sys,hashlib,datetime,os.path
a=sys.argv
json.dump({"channel":a[2],"package":a[3],"version":a[4],"build_number":int(a[5]),"apk":os.path.basename(a[6]),
           "apk_sha256":hashlib.sha256(open(a[6],"rb").read()).hexdigest(),"cert_sha256":a[7],
           "cert_verified":a[8]=="true","signing":"apksigner",
           "at":datetime.datetime.now(datetime.timezone.utc).isoformat()},
          open(a[1],"w"),indent=2)' "$OUT_DIR/android-build-evidence.json" "$CHANNEL" "$PACKAGE" "$VERSION" \
  "$BUILD_NUMBER" "$DEST" "$ACTUAL_CERT" "$CERT_VERIFIED"
say "apk: $(basename "$DEST") (package $PACKAGE, versionCode $BUILD_NUMBER, certificate verified: $CERT_VERIFIED)"
