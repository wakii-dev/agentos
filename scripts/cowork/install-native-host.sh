#!/usr/bin/env bash
# Register RAI Cowork as the browser extension's native-messaging host
# (Chrome + Edge) — by asking the binary to do it.
#
# The binary is the only writer of the host manifest (and, on Windows, the
# registry keys): it knows its own path and the extension IDs of the release
# channel it was built for, so there is nothing to paste and nothing to drift
# (spec cowork-windows §Design 3, apps/cowork/src-tauri/src/native_install.rs).
#
# USAGE
#   bash scripts/cowork/install-native-host.sh               # register
#   bash scripts/cowork/install-native-host.sh --unregister  # remove it again
#
# ENV
#   COWORK_HOST_BIN  binary to register (default: the installed /Applications
#                    app; e.g. apps/cowork/src-tauri/target/debug/cowork)

set -euo pipefail

HOST_BIN="${COWORK_HOST_BIN:-/Applications/RAI Cowork.app/Contents/MacOS/cowork}"

case "${1:-}" in
  "")           FLAG="--register-native-host" ;;
  --unregister) FLAG="--unregister-native-host" ;;
  -h|--help)    sed -n '2,15p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
  *)            echo "usage: $0 [--unregister]" >&2; exit 2 ;;
esac

[ -x "$HOST_BIN" ] || { echo "host binary not found or not executable: $HOST_BIN" >&2; exit 1; }
exec "$HOST_BIN" "$FLAG"
