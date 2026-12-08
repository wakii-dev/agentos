#!/usr/bin/env bash
# scripts/ci/cowork-windows-build.sh — stage '2 · build Windows' of the Jenkins jobs Windows-cowork-release-{ci,prod}
# (agent MacStudio-iOS-Agent). Spec cowork-app-builds R-6, T-5, T-9, §Design 7, 7b. The Windows NSIS installer is
# CROSS-BUILT on the Mac (no Windows agent): tauri build --runner cargo-xwin --target x86_64-pc-windows-msvc
# --bundles nsis. Authenticode signing uses the SafeNet USB token plugged into the Mac (SafeNet Authentication
# Client for macOS, PKCS#11) through jsign.
#
#   cowork-windows-build.sh [--channel ci|prod]   build + Authenticode-sign (cowork.exe and the setup.exe) + verify;
#                                           the channel is the release-channels/<c>.json baked in (default ci)
#   cowork-windows-build.sh --unsigned      build only, NOT signed (a build check; App Center refuses it)
#   cowork-windows-build.sh --sign-file F   Tauri's bundle.windows.signCommand: sign one PE file with the token
#   cowork-windows-build.sh --cleanup       post { always }: remove temp files, check nothing secret is left
#
# Output: out/rai-cowork-<v>-x64-setup.exe + <same>.manifest.json — the shape of scripts/cowork/build-windows.ps1
# plus `commit` and `build_number` (BUILD_NUMBER = the App Center VersionCode; null outside Jenkins), read by
# cowork-appcenter.sh (COWORK_APPCENTER_ARTIFACT=windows) and cowork-release.sh --windows-release-artifact.
#
# ENV (names only):
#   COWORK_WINDOWS_TOKEN_PIN     token PIN — Jenkins credential cowork-windows-token-pin-<channel> (one PIN, one
#                                credential per channel like macOS, B 2026-12-08), build stage ONLY.
#                                Handed to jsign as `--storepass env:COWORK_WINDOWS_TOKEN_PIN`: never on argv or in a file.
#   COWORK_WINDOWS_CERT_LABEL    PKCS#11 label of the code-signing certificate on the token (job environment; public).
#   COWORK_PKCS11_LIB            default /usr/local/lib/libeTPkcs11.dylib (SafeNet Authentication Client).
#   COWORK_PKCS11_SLOT           default 0.
#   COWORK_WINDOWS_TSA_URL       default http://timestamp.globalsign.com/tsa/r45standard (GlobalSign support, 2026-12-03).
#
# A wrong PIN locks the token after a few tries, so a run tries the PIN at most ONCE: the first failed
# --sign-file leaves a marker and every later call in the same run stops before touching the token.
# Never `set -x`; no value read from the environment is echoed.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SELF="$REPO_ROOT/scripts/ci/cowork-windows-build.sh"
APP_DIR="$REPO_ROOT/apps/cowork"
TAURI_DIR="$APP_DIR/src-tauri"
OUT_DIR="${COWORK_OUT_DIR:-$REPO_ROOT/out}"
SECRET_TMP="$REPO_ROOT/.cowork-build-tmp"
# Public GlobalSign chain of the token certificate. Not committed (.gitignore blocks all certificate material,
# MR!394): fetched from GlobalSign's AIA URLs at run time and PINNED by SHA-256 — a different file stops the build.
# The root is in the Windows root store but not in the Homebrew TLS bundle, so the Mac-side verify needs it.
CA_INTER_URL=http://secure.globalsign.com/cacert/gsgccr45codesignca2020.crt   # GlobalSign GCC R45 CodeSigning CA 2020
CA_INTER_SHA256=74:D4:99:A7:2D:0B:A5:D4:DD:EC:55:80:5E:CF:15:7C:89:1E:45:E5:D4:90:A1:9D:C5:FD:44:76:95:4E:77:4B
CA_ROOT_URL=http://secure.globalsign.com/cacert/codesigningrootr45.crt         # GlobalSign Code Signing Root R45 (to 2045)
CA_ROOT_SHA256=7B:9D:55:3E:1C:92:CB:6E:88:03:E1:37:F4:F2:87:D4:36:37:57:F5:D4:4B:37:D5:2F:9F:CA:22:FB:97:DF:86
CHANNEL=ci
TARGET_TRIPLE=x86_64-pc-windows-msvc
PKCS11_LIB="${COWORK_PKCS11_LIB:-/usr/local/lib/libeTPkcs11.dylib}"
PKCS11_SLOT="${COWORK_PKCS11_SLOT:-0}"
TSA_URL="${COWORK_WINDOWS_TSA_URL:-http://timestamp.globalsign.com/tsa/r45standard}"
SIGN_FAILED_MARK="$SECRET_TMP/sign-failed"

die() { printf ' ✗ %s\n' "$*" >&2; exit 1; }
say() { printf ' · %s\n' "$*"; }

MODE=build SIGN=1 SIGN_FILE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --cleanup) MODE=cleanup; shift ;;
    --unsigned) SIGN=0; shift ;;
    --channel) CHANNEL="${2:-}"; [ $# -lt 2 ] || shift; shift ;;
    --sign-file) [ $# -ge 2 ] || die "--sign-file needs a path"; MODE=sign-file; SIGN_FILE="$2"; shift 2 ;;
    *) die "unknown argument: $1" ;;
  esac
done
# Tauri runs --sign-file without --channel; the build exports COWORK_RELEASE_CHANNEL for it.
[ "$MODE" != sign-file ] || CHANNEL="${COWORK_RELEASE_CHANNEL:-$CHANNEL}"
case "$CHANNEL" in
  ci|prod) ;;
  *) die "build_channel_invalid: --channel must be ci or prod, got '$CHANNEL'" ;;
esac
if [ "$MODE" = build ] && [ -n "${COWORK_RELEASE_CHANNEL:-}" ] && [ "$COWORK_RELEASE_CHANNEL" != "$CHANNEL" ]; then
  die "build_channel_mismatch: --channel $CHANNEL but the job's COWORK_RELEASE_CHANNEL is $COWORK_RELEASE_CHANNEL"
fi
PIN_CRED="cowork-windows-token-pin-$CHANNEL"   # one PIN, one credential per channel (B 2026-12-08, ITBU-13214)

# Cross-build tools from Homebrew (llvm: clang-cl/llvm-lib, lld: lld-link, nsis: makensis, jsign, osslsigncode,
# opensc: pkcs11-tool) — added for this process only; the job's own Rust/Node come first (cowork-env.sh).
with_tools() {
  . "$REPO_ROOT/scripts/ci/cowork-env.sh"
  local brew="${HOMEBREW_PREFIX:-/opt/homebrew}"
  PATH="$brew/opt/llvm/bin:$brew/opt/lld/bin:$PATH:$brew/bin"
  export PATH
}

# ── --cleanup ────────────────────────────────────────────────────────────────
if [ "$MODE" = cleanup ]; then
  rm -rf "$SECRET_TMP" 2>/dev/null || true
  if [ -d "$OUT_DIR" ]; then
    find "$OUT_DIR" -type f \( -name '*.sig' -o -name '*.key' -o -name '*.p12' -o -name '*.pfx' -o -name '*.pem' \) -delete 2>/dev/null || true
  fi
  left=""
  [ ! -e "$SECRET_TMP" ] || left="$SECRET_TMP"
  if [ -d "$OUT_DIR" ]; then
    f="$(find "$OUT_DIR" -type f \( -name '*.sig' -o -name '*.key' -o -name '*.p12' -o -name '*.pfx' -o -name '*.pem' \) | head -n1)"
    [ -z "$f" ] || left="$f"
  fi
  [ -z "$left" ] || die "secret_file_left: $left"
  say "cleanup: no secret file left"
  exit 0
fi

# ── --sign-file (called by Tauri for each PE it signs) ───────────────────────
if [ "$MODE" = sign-file ]; then
  [ -n "$SIGN_FILE" ] && [ -f "$SIGN_FILE" ] || die "authenticode_sign_failed: --sign-file needs an existing file, got '$SIGN_FILE'"
  [ ! -e "$SIGN_FAILED_MARK" ] \
    || die "authenticode_sign_failed: an earlier signature in this run failed; not trying the token PIN again (a wrong PIN locks the token)"
  with_tools
  [ -n "${COWORK_WINDOWS_TOKEN_PIN:-}" ] || die "windows_token_pin_missing: COWORK_WINDOWS_TOKEN_PIN is not set (credential $PIN_CRED)"
  [ -n "${COWORK_WINDOWS_CERT_LABEL:-}" ] || die "windows_cert_label_missing: COWORK_WINDOWS_CERT_LABEL is not set (job environment)"
  [ -f "$SECRET_TMP/chain.pem" ] && [ -f "$SECRET_TMP/pkcs11.cfg" ] \
    || die "authenticode_sign_failed: chain/pkcs11 config missing in $SECRET_TMP (--sign-file runs inside the build only)"
  say "Authenticode: signing $(basename "$SIGN_FILE")"
  if ! jsign --storetype PKCS11 --keystore "$SECRET_TMP/pkcs11.cfg" \
        --storepass env:COWORK_WINDOWS_TOKEN_PIN \
        --alias "$COWORK_WINDOWS_CERT_LABEL" --certfile "$SECRET_TMP/chain.pem" \
        --alg SHA-256 --tsaurl "$TSA_URL" --tsmode RFC3161 --tsretries 3 --tsretrywait 10 \
        --name "RAI Cowork" "$SIGN_FILE" </dev/null; then
    : > "$SIGN_FAILED_MARK"
    die "authenticode_sign_failed: jsign could not sign $(basename "$SIGN_FILE") (see its message above; on a PIN error check credential $PIN_CRED BEFORE any rerun)"
  fi
  exit 0
fi

# ── gates (before any build) ─────────────────────────────────────────────────
# The updater key and the S3 credential belong to stage 4 (publish) only.
for v in TAURI_SIGNING_PRIVATE_KEY TAURI_SIGNING_PRIVATE_KEY_PASSWORD COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY \
         COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY_PASSWORD AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY; do
  [ -z "${!v:-}" ] || die "channel_key_in_build_job: $v is set in the Windows build stage (publish stage only)"
done
if [ "$SIGN" = 0 ] && [ -n "${COWORK_WINDOWS_TOKEN_PIN:-}" ]; then
  die "signing_mode_ambiguous: --unsigned was given but COWORK_WINDOWS_TOKEN_PIN is bound; choose one"
fi
# The PIN stays a shell variable but leaves the environment: npm ci (third-party install scripts), git,
# pkcs11-tool and openssl never see it. Only the `tauri build` process gets it back, because Tauri runs the
# signCommand (--sign-file -> jsign) as its child.
export -n COWORK_WINDOWS_TOKEN_PIN 2>/dev/null || true

with_tools
missing=""
for t in cargo rustup node npm npx python3 makensis cargo-xwin clang-cl lld-link llvm-lib osslsigncode; do
  command -v "$t" >/dev/null 2>&1 || missing="$missing $t"
done
rustup target list --installed 2>/dev/null | grep -x "$TARGET_TRIPLE" >/dev/null || missing="$missing rust-target:$TARGET_TRIPLE"
if [ "$SIGN" = 1 ]; then
  for t in jsign java pkcs11-tool openssl 7zz; do command -v "$t" >/dev/null 2>&1 || missing="$missing $t"; done
fi
[ -z "$missing" ] || die "windows_toolchain_missing:$missing (install once on the agent: brew install nsis llvm lld jsign osslsigncode opensc sevenzip; rustup target add $TARGET_TRIPLE; cargo install --locked cargo-xwin)"
say "cross toolchain present (cargo-xwin $(cargo-xwin --version 2>/dev/null | awk '{print $2}'), $(makensis -VERSION 2>/dev/null))"

VERSION="$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["version"])' "$TAURI_DIR/tauri.conf.json")"
PRODUCT="$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["productName"])' "$TAURI_DIR/tauri.conf.json")"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "version_invalid: tauri.conf.json version '$VERSION'"
TARGET_DIR="${CARGO_TARGET_DIR:-$TAURI_DIR/target}"
BUILT_SETUP="$TARGET_DIR/$TARGET_TRIPLE/release/bundle/nsis/${PRODUCT}_${VERSION}_x64-setup.exe"
OUT_SETUP="$OUT_DIR/rai-cowork-${VERSION}-x64-setup.exe"

mkdir -p "$OUT_DIR"
rm -rf "$SECRET_TMP"; mkdir -p "$SECRET_TMP"; chmod 700 "$SECRET_TMP"
# One workspace for the whole job (no stash): drop the previous build's outputs so the publish stage can
# never pick up a stale installer, manifest or evidence file.
rm -f "$OUT_DIR"/*-x64-setup.exe "$OUT_DIR"/*-x64-setup.exe.manifest.json "$OUT_DIR"/release-evidence.json "$BUILT_SETUP"

# fetch_ca <url> <sha256 pin> <out.pem>: public CA certificate, refused unless its fingerprint is the pinned one.
fetch_ca() {
  curl -fsS --max-time 30 --retry 3 -o "$3.der" "$1" || die "authenticode_chain_fetch_failed: GET $1"
  local got
  got="$(openssl x509 -inform der -in "$3.der" -noout -fingerprint -sha256 2>/dev/null | cut -d= -f2)"
  [ "$got" = "$2" ] || die "authenticode_chain_pin_mismatch: $1 has SHA-256 ${got:-<not a certificate>}, pinned $2"
  openssl x509 -inform der -in "$3.der" -out "$3"
}

# ── token + certificate (no PIN needed to read public objects) ───────────────
LEAF_SERIAL=""
if [ "$SIGN" = 1 ]; then
  [ -n "${COWORK_WINDOWS_TOKEN_PIN:-}" ] || die "windows_token_pin_missing: COWORK_WINDOWS_TOKEN_PIN is not set (credential $PIN_CRED)"
  [ -n "${COWORK_WINDOWS_CERT_LABEL:-}" ] || die "windows_cert_label_missing: COWORK_WINDOWS_CERT_LABEL is not set (job environment)"
  [ -f "$PKCS11_LIB" ] || die "safenet_client_missing: $PKCS11_LIB not found (install SafeNet Authentication Client for macOS on the agent)"
  pkcs11-tool --module "$PKCS11_LIB" -L 2>/dev/null | awk -v s="Slot $PKCS11_SLOT " 'index($0,s)==1{f=1;next} /^Slot /{f=0} f&&/token label/{ok=1} END{exit !ok}' \
    || die "safenet_token_absent: no token in PKCS#11 slot $PKCS11_SLOT (is the USB token plugged into this Mac?)"
  pkcs11-tool --module "$PKCS11_LIB" --slot "$PKCS11_SLOT" --read-object --type cert \
      --label "$COWORK_WINDOWS_CERT_LABEL" -o "$SECRET_TMP/leaf.der" >/dev/null 2>&1 \
    || die "safenet_cert_missing: no certificate labelled '$COWORK_WINDOWS_CERT_LABEL' on the token"
  openssl x509 -inform der -in "$SECRET_TMP/leaf.der" -out "$SECRET_TMP/leaf.pem"
  openssl x509 -in "$SECRET_TMP/leaf.pem" -noout -checkend 0 >/dev/null \
    || die "authenticode_cert_expired: the token certificate expired on $(openssl x509 -in "$SECRET_TMP/leaf.pem" -noout -enddate | cut -d= -f2)"
  openssl x509 -in "$SECRET_TMP/leaf.pem" -noout -checkend $((30 * 86400)) >/dev/null \
    || say "WARNING: the token certificate expires within 30 days ($(openssl x509 -in "$SECRET_TMP/leaf.pem" -noout -enddate | cut -d= -f2)): renew it"
  fetch_ca "$CA_INTER_URL" "$CA_INTER_SHA256" "$SECRET_TMP/ca-inter.pem"
  fetch_ca "$CA_ROOT_URL" "$CA_ROOT_SHA256" "$SECRET_TMP/ca-root.pem"
  openssl verify -CAfile "$SECRET_TMP/ca-root.pem" -untrusted "$SECRET_TMP/ca-inter.pem" "$SECRET_TMP/leaf.pem" >/dev/null 2>&1 \
    || die "authenticode_chain_invalid: the token certificate does not chain to GlobalSign Code Signing Root R45 (renewed under another CA? update the CA_* pins)"
  { cat "$SECRET_TMP/leaf.pem"; cat "$SECRET_TMP/ca-inter.pem"; } > "$SECRET_TMP/chain.pem"
  printf 'name=SafeNet\nlibrary=%s\nslot=%s\n' "$PKCS11_LIB" "$PKCS11_SLOT" > "$SECRET_TMP/pkcs11.cfg"
  LEAF_SERIAL="$(openssl x509 -in "$SECRET_TMP/leaf.pem" -noout -serial | cut -d= -f2 | tr 'A-F' 'a-f')"
  say "token certificate: $(openssl x509 -in "$SECRET_TMP/leaf.pem" -noout -subject -nameopt utf8,sep_comma_plus | sed 's/^subject=//') (serial $LEAF_SERIAL)"
fi

# ── build ────────────────────────────────────────────────────────────────────
for dir in services/ui-v2 apps/cowork apps/cowork-extension; do
  say "npm ci in $dir"
  (cd "$REPO_ROOT/$dir" && npm ci --no-audit --no-fund >/dev/null) || die "npm_ci_failed:$dir"
done

BUILD_ARGS=(tauri build --runner cargo-xwin --target "$TARGET_TRIPLE" --bundles nsis)
if [ "$SIGN" = 1 ]; then
  # Object notation: Tauri runs `bash <this script> --sign-file <path>` for cowork.exe and the installer.
  python3 -I -c 'import json,sys
json.dump({"bundle":{"windows":{"signCommand":{"cmd":"bash","args":[sys.argv[1],"--sign-file","%1"]}}}},open(sys.argv[2],"w"))' \
    "$SELF" "$SECRET_TMP/sign-overlay.json"
  BUILD_ARGS+=(--config "$SECRET_TMP/sign-overlay.json")
  export COWORK_WINDOWS_CERT_LABEL COWORK_PKCS11_LIB="$PKCS11_LIB" COWORK_PKCS11_SLOT="$PKCS11_SLOT" COWORK_WINDOWS_TSA_URL="$TSA_URL"
fi
say "tauri build → $TARGET_TRIPLE nsis (channel $CHANNEL, $([ "$SIGN" = 1 ] && echo "Authenticode via token" || echo UNSIGNED))"
export CI=true
(cd "$APP_DIR" && { [ "$SIGN" = 0 ] || export COWORK_WINDOWS_TOKEN_PIN; } \
   && COWORK_RELEASE_CHANNEL="$CHANNEL" npx "${BUILD_ARGS[@]}") || die "tauri_build_failed (see the output above)"
[ ! -e "$SIGN_FAILED_MARK" ] || die "authenticode_sign_failed: a signature failed during the build"
[ -f "$BUILT_SETUP" ] || die "artifact_missing: expected installer not produced: $BUILT_SETUP"

# ── verify + manifest ────────────────────────────────────────────────────────
# Authenticode verified on the Mac against the pinned GlobalSign root fetched above.
TSA_CAFILE="${HOMEBREW_PREFIX:-/opt/homebrew}/etc/ca-certificates/cert.pem"   # GlobalSign TSA roots (public TLS bundle)
verify_pe() {  # verify_pe <file> → 0 when signed by the token certificate, chain + timestamp valid
  local out; local -a tsa=()
  [ ! -f "$TSA_CAFILE" ] || tsa=(-TSA-CAfile "$TSA_CAFILE")
  # The signature carries leaf + intermediate (jsign --certfile chain.pem); the root is the trust anchor.
  out="$(osslsigncode verify -in "$1" -CAfile "$SECRET_TMP/ca-root.pem" ${tsa[@]+"${tsa[@]}"} 2>&1)" \
    || { printf '%s\n' "$out" | tail -n 8 >&2; return 1; }
  printf '%s' "$out" | grep -F "Signature verification: ok" >/dev/null || { printf '%s\n' "$out" | tail -n 8 >&2; return 1; }
  ! printf '%s' "$out" | grep -F "Timestamp is not available" >/dev/null || { echo "no RFC 3161 timestamp in the signature" >&2; return 1; }
  printf '%s' "$out" | tr 'A-F' 'a-f' | tr -d ':' | grep -F "$LEAF_SERIAL" >/dev/null || { echo "signer serial is not $LEAF_SERIAL" >&2; return 1; }
}
STATUS=NotSigned SIGNER=""
if [ "$SIGN" = 1 ]; then
  # What ships is the installer and the files packed in it. Tauri signs a copy of cowork.exe and packs that copy;
  # target/…/release/cowork.exe is rewritten afterwards and stays unsigned (measured 2026-12-03), so the payload is
  # checked from the installer itself.
  verify_pe "$BUILT_SETUP" || die "authenticode_verify_failed: $(basename "$BUILT_SETUP") is not validly signed by the token certificate"
  rm -rf "$SECRET_TMP/payload"; mkdir -p "$SECRET_TMP/payload"
  7zz x -y -o"$SECRET_TMP/payload" "$BUILT_SETUP" cowork.exe uninstall.exe >/dev/null \
    || die "authenticode_verify_failed: could not unpack cowork.exe / uninstall.exe from the installer"
  for f in cowork.exe uninstall.exe; do
    [ -f "$SECRET_TMP/payload/$f" ] || die "authenticode_verify_failed: $f is not in the installer"
    verify_pe "$SECRET_TMP/payload/$f" || die "authenticode_verify_failed: $f inside the installer is not validly signed by the token certificate"
  done
  STATUS=Valid
  SIGNER="$(openssl x509 -in "$SECRET_TMP/leaf.pem" -noout -subject -nameopt RFC2253,-esc_msb | sed 's/^subject=//')"
  say "Authenticode verified: installer + cowork.exe + uninstall.exe inside it (chain GlobalSign R45, RFC 3161 timestamp)"
fi
cp "$BUILT_SETUP" "$OUT_SETUP"
python3 -I - "$OUT_SETUP" "$VERSION" "$CHANNEL" "$(git -C "$REPO_ROOT" rev-parse HEAD)" "$STATUS" "$SIGNER" \
  "${BUILD_NUMBER:-}" <<'PY'
import hashlib, json, os, sys
path, version, channel, commit, status, signer, build_number = sys.argv[1:8]
h = hashlib.sha256()
with open(path, "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
m = {"artifact": os.path.basename(path), "version": version, "channel": channel, "target": "windows-x86_64",
     "sha256": h.hexdigest(), "commit": commit, "authenticode": {"status": status, "signer": signer},
     "build_number": int(build_number) if build_number.isdigit() else None}
with open(path + ".manifest.json", "w", encoding="utf-8") as f:
    json.dump(m, f, indent=2, ensure_ascii=False); f.write("\n")
PY
say "build done → $OUT_SETUP (Authenticode: $STATUS)"
