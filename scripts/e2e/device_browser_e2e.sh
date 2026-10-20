#!/usr/bin/env bash
# device_browser_e2e.sh — E2E 2: the extension replaying AND recording in a real browser.
#
# Builds the test-only harness extension from the production `src/` modules,
# then drives a real Chromium (Playwright's Chrome for Testing) against a local
# portal that needs a sign-in before it hands over the file.
#
# Playwright is not a dependency of `apps/cowork-extension` (that lane is vitest
# only), so it is borrowed from the one install the repo already has in
# `services/ui-v2` via NODE_PATH — no new dependency, no second browser download.
#
# Two lanes, one browser, one command: REPLAY (tests/e2e/browser-e2e.mjs) and
# RECORD (tests/e2e/record-e2e.mjs — the production src/sw.ts driven by
# record.start/record.stop frames over a fake native port). Exit != 0 on any
# failed check.
#
# What this does NOT cover: the native-messaging leg (Chrome → `cowork` bridge →
# the running Tauri app). That needs a GUI app, the OS keychain and an
# interactive PKCE sign-in; see docs/_handoff/v3-e2e-device-done.md for the
# manual steps and the evidence. The relay's lifetime is pinned by
# `cargo test the_relay_exits_when_the_app_socket_closes` (apps/cowork/src-tauri).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
EXT="$REPO/apps/cowork-extension"
UI="$REPO/services/ui-v2"

# Node 20 is the repo's default lane; override by exporting NODE_BIN.
NODE_BIN="${NODE_BIN:-$HOME/.nvm/versions/node/v20.20.2/bin}"
export PATH="$NODE_BIN:$PATH"

if [ ! -d "$UI/node_modules/@playwright/test" ]; then
  echo "error: @playwright/test not found in $UI/node_modules" >&2
  echo "       run: (cd services/ui-v2 && npm install)" >&2
  exit 2
fi

# Resolve Playwright's real entry point from that install. ESM ignores
# NODE_PATH, so the driver imports this absolute path instead of a bare
# specifier.
PLAYWRIGHT_MODULE="$(cd "$UI" && node -e 'console.log(require.resolve("playwright"))')"
export PLAYWRIGHT_MODULE
echo "── playwright: $PLAYWRIGHT_MODULE"

echo "── building the test-only harness extension"
(cd "$EXT" && node tests/e2e/build-harness.mjs)

echo "── running the real-browser E2E"
cd "$EXT"
exec node tests/e2e/browser-e2e.mjs "$@"
