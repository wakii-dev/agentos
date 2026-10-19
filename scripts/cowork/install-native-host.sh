#!/usr/bin/env bash
# Register RAI Cowork as the native messaging host of the unpacked extension.
#
# Chrome only talks to a native host **it launched itself**, and it finds that
# host through a JSON manifest in a per-browser directory. The manifest names
# (a) the host, (b) the absolute path of the binary to launch, and (c) the
# extension origins allowed to connect. Only the extension id is unknown until
# the extension is loaded, which is why this is a script and not a checked-in
# file: `chrome://extensions` → *Load unpacked* prints the id, and that id goes
# into `allowed_origins`.
#
# USAGE
#   bash scripts/cowork/install-native-host.sh <extension_id>
#
#   <extension_id>  the 32-character id Chrome shows under the loaded extension
#                   (Chrome's own alphabet is a–p; anything else is a typo or a
#                   whole origin pasted by mistake).
#
# ENV OVERRIDES (both exist so this can be exercised without touching the real
# browser profile — see the DEST test in docs/_handoff/cowork-0.1.9-build-done.md)
#   DEST             target directory (default: Chrome's NativeMessagingHosts)
#   COWORK_HOST_BIN  binary to register (default: the installed /Applications app)
#
# WHAT THIS DOES NOT DO
#   * It does not load the extension — Chrome has no command line for that, so
#     *Load unpacked* stays a human step.
#   * It does not touch the app's own code or config. Pinning the extension id
#     inside the host is an ENVIRONMENT setting; the command is printed at the
#     end rather than applied, because it affects the whole login session.
#
# UNINSTALL: printed at the end (one `rm`), so the exact path is never guessed.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TEMPLATE="$REPO_ROOT/apps/cowork-extension/native-messaging/vn.frt.raicowork.host.json"
NATIVE_RS="$REPO_ROOT/apps/cowork/src-tauri/src/native.rs"
DEFAULT_BIN="/Applications/RAI Cowork.app/Contents/MacOS/cowork"
DEFAULT_DEST="$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts"

HOST_BIN="${COWORK_HOST_BIN:-$DEFAULT_BIN}"
DEST="${DEST:-$DEFAULT_DEST}"

say()  { printf "\033[1;36m==>\033[0m %s\n" "$*"; }
ok()   { printf "\033[1;32m ✓\033[0m %s\n" "$*"; }
warn() { printf "\033[1;33m !\033[0m %s\n" "$*" >&2; }
die()  { printf "\033[1;31m ✗\033[0m %s\n" "$*" >&2; exit 1; }

[ $# -eq 1 ] || die "usage: bash scripts/cowork/install-native-host.sh <extension_id>"
case "$1" in -h|--help) sed -n '2,31p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;; esac
EXT_ID="$1"

# ─── the id ───────────────────────────────────────────────────────────────────
# A whole origin is the most likely paste, so it is named rather than rejected
# as "invalid". Chrome ids are exactly 32 characters from a–p.
case "$EXT_ID" in
  chrome-extension://*) die "paste only the id, not the origin: $EXT_ID" ;;
esac
printf '%s' "$EXT_ID" | grep -qE '^[a-p]{32}$' \
  || die "not a Chrome extension id (expected 32 characters a–p, got ${#EXT_ID}): $EXT_ID"
ok "extension id: $EXT_ID"

# ─── the binary Chrome will launch ───────────────────────────────────────────
# Fail loud when it is missing: Chrome reports a manifest pointing at a missing
# binary as a generic "native host has exited", which is a long way from the
# real cause ("the app was never installed").
[ -f "$HOST_BIN" ] || die "host binary not found: $HOST_BIN
   Build and install it first:  ./scripts/cowork-release.sh --install"
[ -x "$HOST_BIN" ] || die "host binary is not executable: $HOST_BIN"
if ! grep -qa 'vn\.frt\.raicowork\.host' "$HOST_BIN"; then
  warn "$(basename "$HOST_BIN") does not carry the native-host name — it may predate"
  warn "the bridge (0.1.8 and earlier). Rebuild with ./scripts/cowork-release.sh --install."
fi
ok "host binary: $HOST_BIN"

# ─── the manifest ─────────────────────────────────────────────────────────────
# The host NAME and the file name must agree, and the repo template is the one
# source of that string (it is also pinned against the Rust constant by
# src-tauri/tests/native_bridge.rs). Reading it here keeps a third copy from
# existing in this script.
[ -f "$TEMPLATE" ] || die "manifest template not found: $TEMPLATE"
HOST_NAME="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["name"])' "$TEMPLATE")"
[ -n "$HOST_NAME" ] || die "template has no \"name\": $TEMPLATE"
TARGET="$DEST/$HOST_NAME.json"

# Rendered with python, not sed: the binary path contains a space and would have
# to be escaped into a sed replacement, and JSON string escaping is python's job.
RENDERED="$(python3 - "$TEMPLATE" "$HOST_BIN" "$EXT_ID" <<'PY'
import json, sys
template, host_bin, ext_id = sys.argv[1], sys.argv[2], sys.argv[3]
manifest = json.load(open(template))
manifest["path"] = host_bin
manifest["allowed_origins"] = [f"chrome-extension://{ext_id}/"]
print(json.dumps(manifest, indent=2, ensure_ascii=False))
PY
)"

mkdir -p "$DEST"
if [ -f "$TARGET" ] && [ "$(cat "$TARGET")" = "$RENDERED" ]; then
  ok "already registered, unchanged: $TARGET"
else
  [ -f "$TARGET" ] && say "replacing the existing manifest (id or path changed)"
  # Write-then-move: Chrome must never read a half-written manifest.
  STAGED="$DEST/.$HOST_NAME.json.$$"
  printf '%s\n' "$RENDERED" > "$STAGED"
  chmod 0644 "$STAGED"
  mv -f "$STAGED" "$TARGET"
  ok "registered: $TARGET"
fi

# Read back what Chrome will read, not what we think we wrote.
python3 - "$TARGET" "$HOST_NAME" "$HOST_BIN" "$EXT_ID" <<'PY'
import json, sys
path, name, host_bin, ext_id = sys.argv[1:5]
m = json.load(open(path))
assert m["name"] == name, m["name"]
assert m["type"] == "stdio", m["type"]
assert m["path"] == host_bin, m["path"]
assert m["allowed_origins"] == [f"chrome-extension://{ext_id}/"], m["allowed_origins"]
print(f"     name={m['name']}  type={m['type']}")
print(f"     path={m['path']}")
print(f"     allowed_origins={m['allowed_origins'][0]}")
PY
ok "manifest verified by reading it back"

# ─── what the human still has to do ──────────────────────────────────────────
# The optional pin lives in the environment of the process CHROME launches, so
# it has to be visible to Chrome — not to the app. `run_bridge` is the only
# caller of `check_origin` (apps/cowork/src-tauri/src/bridge.rs), and that runs
# in the browser-launched process.
PIN_ENV="$(grep -oE 'EXTENSION_ORIGIN_ENV: &str = "[A-Z_]+"' "$NATIVE_RS" 2>/dev/null \
            | sed -E 's/.*"([A-Z_]+)".*/\1/' || true)"
say "Next"
cat <<EOF
     1. Reload the extension on chrome://extensions (↻) so its service worker
        opens the native port — it connects on install/startup, and the port it
        tried before this manifest existed is gone. If the app still says the
        extension is not connected, quit Chrome completely and reopen it.
     2. Open RAI Cowork, sign in, link this machine, then "Bắt đầu ghi".
EOF
if [ -n "$PIN_ENV" ]; then
  cat <<EOF

     Optional, stricter — refuse every other extension id. The variable is read
     by the process Chrome launches, so it must be set for CHROME's session:
         launchctl setenv $PIN_ENV $EXT_ID     # then quit and reopen Chrome
         launchctl unsetenv $PIN_ENV           # to drop the pin again
     Without it, Chrome's own allowed_origins list above is the only gate — which
     is already one extension, so this is defence in depth, not a requirement.
EOF
else
  warn "could not read the pin variable name from $NATIVE_RS — skipping that hint"
fi
cat <<EOF

     Uninstall (removes only this manifest; the app stays installed):
         rm -f "$TARGET"

     Other browsers: same file, different directory — replace
     "Google/Chrome" with "Microsoft Edge", "BraveSoftware/Brave-Browser" or
     "Chromium", or run this script with DEST=<that directory>.
     Linux:   ~/.config/google-chrome/NativeMessagingHosts/
     Windows: any path, plus a registry key
              HKCU\\Software\\Google\\Chrome\\NativeMessagingHosts\\$HOST_NAME
              whose default value is the full path of the JSON file.
EOF
