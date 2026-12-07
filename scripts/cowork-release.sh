#!/usr/bin/env bash
# Build, sign, and publish a RAI Cowork release to the local update feed.
#
# The release CHANNEL (apps/cowork/release-channels/<channel>.json, spec
# cowork-windows R-4) decides the feed URL and the updater public key; neither
# lives in tauri.conf.json any more. The feed is the Tauri v2 updater "static
# JSON file" contract, per platform, hosted for `local` on the former kind cluster
# (removed, GitLab #1579 — see CHANNELS below for what `local` can still do):
#   https://agentos.test:8443/cowork/updates/darwin-aarch64/latest.json ← manifest
#   https://agentos.test:8443/cowork/updates/latest.json   ← legacy manifest for
#                                   clients <= 0.1.17 (endpoint compiled in)
#   https://agentos.test:8443/cowork/updates/<artifact>     ← the .app.tar.gz
# Both objects live in MinIO (bucket `cowork-releases`, prefix `updates/`) and
# are served read-only by infra/k8s/local/cowork-updates.yaml. Artifacts belong
# in the object store, never on a node filesystem (rules §5.1).
#
# USAGE
#   ./scripts/cowork-release.sh                       # build + publish — REFUSED for `local` now
#                                                     # (kind removed): add --dry-run; see CHANNELS
#   ./scripts/cowork-release.sh --channel local       # the default; ci/uat/prod: see below
#   ./scripts/cowork-release.sh --bump patch          # 0.1.0 → 0.1.1, then publish
#   ./scripts/cowork-release.sh --version 0.3.0       # set an exact version
#   ./scripts/cowork-release.sh --notes "fix leave UC"
#   ./scripts/cowork-release.sh --install             # also install into /Applications
#   ./scripts/cowork-release.sh --no-build            # re-publish the bundle already built
#   ./scripts/cowork-release.sh --dry-run             # build + show, upload nothing
#   ./scripts/cowork-release.sh --channel ci --windows-artifact <setup.exe> --dry-run \
#                               --out-dir <dir>       # Windows: sign + feed, no build here
#   --out-dir <dir>   also write the feed objects to <dir>/<feed prefix>/... (what the
#                     release pipeline uploads, artifact first; see
#                     docs/devops-deployment/cowork-release-pipeline.md)
#
# RELEASE PIPELINE MODES (spec cowork-release-pipeline T-2; one mode per run). Every
# gate fails with a NAMED code `<code>: <detail>` on stderr, exit 1, except
# version_already_published = exit 3 ("nothing to publish", not an error):
#   --check-version             the 5 version files agree -> else version_mismatch:<file>
#   --bump-only <patch|minor|major|x.y.z>   write the 5 files, build nothing, no key
#   --build-only --out-dir D    npm ci x3 + tauri build with a THROWAWAY updater key; writes
#                               D/rai-cowork-<v>-aarch64.{app.tar.gz,dmg} + <tar.gz>.manifest.json
#                               (channel_key_in_build_job when TAURI_SIGNING_PRIVATE_KEY is set)
#   --version-gate              stage-2 gate only (public HTTP, no secret): 0 publish, 3 skip
#   --macos-artifact <tar.gz> --out-dir D [--verify-only] [--bridge-from <commit>]
#                               gate -> manifest vs bytes -> sign with the channel key (env only)
#                               -> key id -> independent minisign -V -> stage feed objects in D.
#                               --verify-only stops after the manifest check: no key, no signing.
#                               --bridge-from (key rotation, spec §18): sign the same bytes twice,
#                               old key for the old feed, new key for the new feed
#   --windows-release-artifact <rai-cowork-<v>-x64-setup.exe> --out-dir D [--verify-only] [--bridge-from <c>]
#                               the same chain as --macos-artifact for the windows-x86_64 feed (Jenkins job
#                               Windows-cowork-release-ci, spec cowork-app-builds §Design 7): gate -> manifest
#                               vs bytes (scripts/ci/cowork-windows-build.sh wrote it; commit must be HEAD) ->
#                               Authenticode must be Valid on every channel -> sign -> stage. The installer is
#                               staged at the feed prefix root, like the macOS bundle (feed-upload.sh layout).
#   --verify-feed <version>     smoke the feed that was written (add --bridge-from for both feeds)
#   --target <darwin-aarch64|windows-x86_64>   with --version-gate / --verify-feed: which platform's
#                               latest.json to read (default darwin-aarch64)
#   --print-feed-prefix         the bucket prefix derived from the channel's updater_endpoint
# Keys come from the environment only: TAURI_SIGNING_PRIVATE_KEY[_PASSWORD] (current key) and
# COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY[_PASSWORD] (old key, bridge only).
#
# WINDOWS (--windows-artifact, spec cowork-windows R-5, T-12): the NSIS
# installer is built on a Windows machine by scripts/cowork/build-windows.ps1,
# which writes <setup.exe>.manifest.json next to it (version, channel, sha256,
# Authenticode status). This script builds nothing for Windows: it checks the
# manifest against the artifact bytes, refuses uat/prod unless the installer is
# Authenticode-signed (Authenticode changes the bytes, so it always comes
# first), signs the final bytes with the channel's updater key
# (`tauri signer sign --app-version`) and writes the windows-x86_64 feed:
#   <feed>/windows-x86_64/latest.json  +  <feed>/windows-x86_64/<artifact>
# The installer itself is the update package (createUpdaterArtifacts=false;
# tauri-plugin-updater 2.x installs a raw NSIS .exe). No legacy root manifest
# is written for Windows: it is read by macOS clients <= 0.1.17 only.
# Getting the installer here (R-14): scripts/cowork/fetch-windows-artifact.sh
# stages it outside ~/Documents/workspaces after a three-way SHA-256 check
# (staged file == manifest == build machine). This script does not require the
# fetch step: the manifest-vs-bytes check below is the integrity gate (a fetch
# marker would be a second unsigned statement with the same trust), and a CI
# pipeline hands the artifact over by its own means.
#
# INSTALLER FIELDS (spec R-13/R-14): every platform entry also carries
#   `download_url`  what a person downloads to install (Portal "Tải RAI Cowork"):
#                   windows = the NSIS setup.exe (same as `url`);
#                   macOS   = the .dmg, uploaded next to the updater bundle;
#   `sha256`        hex SHA-256 of the file at download_url.
# Both are omitted when no installer exists (macOS build without a fresh .dmg),
# never pointed at the .app.tar.gz. The updater ignores them: in
# tauri-plugin-updater 2.14.0 (src/updater.rs) `ReleaseManifestPlatform` and the
# release struct derive `Deserialize` without `deny_unknown_fields`.
#
# CHANNELS: only `local` ever published from this machine — into the kind cluster's MinIO,
# and its channel file still names that cluster (agentos.test). Kind is gone (GitLab
# #1579/#1588) and no dev-EKS Cowork channel exists yet (GitLab #1594), so a
# `local` upload is REFUSED before the build; `--dry-run` / `--out-dir` still work. ci/uat/prod
# feeds are written by the release pipeline only (spec OQ-3, D-1); for them the
# script refuses a channel whose updater key is null (AD-1, D-3) or whose hosts
# are placeholders (OQ-9), needs the key CONTENT in TAURI_SIGNING_PRIVATE_KEY
# (handed over by the pipeline), and stops before uploading unless --dry-run.
#
# CONTRACT (verified on tauri.app via Context7 2026-10-17 — see
# docs/_handoff/v3-cowork-install-feed-done.md §Context7):
#   * required keys: `version`, `platforms.<OS-ARCH>.url`,
#     `platforms.<OS-ARCH>.signature`; `notes` / `pub_date` optional
#     (`pub_date` must be RFC 3339).
#   * `signature` is the CONTENT of the `.sig` file. A path or URL does not work.
#   * platform key is `OS-ARCH` → `darwin-aarch64` on this Apple-Silicon Mac.
#   * Tauri validates the WHOLE file before comparing versions, so the feed
#     carries only the platform it actually has an artifact for.
#   * macOS build output (bundle/macos/): `<name>.app`, `<name>.app.tar.gz`,
#     `<name>.app.tar.gz.sig`.
#
# PUBLISH ORDER IS LOAD-BEARING: the artifact is uploaded BEFORE latest.json, so
# the feed never advertises a version whose bundle is not downloadable yet. A
# client that polls mid-release sees the old version, never a broken new one.
#
# CREDENTIALS: MinIO root credentials are never read, printed, or copied to this
# machine. Every `mc` call runs INSIDE the MinIO pod, where the chart already
# mounts the credentials as files; this script only ever passes file paths.
#
# NOT SIGNED BY APPLE: T-21 (Developer ID + notarization) is out of scope. The
# build is ad-hoc signed (`APPLE_SIGNING_IDENTITY=-`), which tauri.app documents
# as the way to sign without an Apple-authenticated identity and which Apple
# Silicon requires for apps to run. Gatekeeper will still warn on a copy that
# travels off this machine.

set -euo pipefail

# ─── paths & config ───────────────────────────────────────────────────────────
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR="$REPO_ROOT/apps/cowork"
TAURI_DIR="$APP_DIR/src-tauri"
CONF_FILE="$TAURI_DIR/tauri.conf.json"
PKG_FILE="$APP_DIR/package.json"
CARGO_FILE="$TAURI_DIR/Cargo.toml"
BUNDLE_DIR="$TAURI_DIR/target/release/bundle/macos"
DMG_DIR="$TAURI_DIR/target/release/bundle/dmg"

KCTX="${KUBE_CONTEXT:-eks-agentos-dev}"   # the only v3 sandbox (scripts/lib/sandbox-targets.sh)
INFRA_NS="${INFRA_NAMESPACE:-agentos-infra}"
BUCKET="${COWORK_RELEASE_BUCKET:-cowork-releases}"
PREFIX="updates"                # bucket prefix of the feed; derived from the channel by load_channel
CHANNEL="local"
CHANNELS_DIR="$APP_DIR/release-channels"
LOCK_FILE="$TAURI_DIR/Cargo.lock"
NPMLOCK_FILE="$APP_DIR/package-lock.json"
PLATFORM_KEY="darwin-aarch64"   # the {{target}}-{{arch}} this run publishes
FEED_BASE=""                    # derived from the channel's updater_endpoint
CHANNEL_PUBKEY=""
# This machine has no `agentos.test` line in /etc/hosts and no sudo to add one,
# so verification resolves the name explicitly.
FEED_RESOLVE="${COWORK_FEED_RESOLVE:-agentos.test:8443:127.0.0.1}"
SIGN_KEY_FILE="${TAURI_SIGNING_KEY_FILE:-$HOME/.tauri/rai-cowork-updater.key}"

DO_BUILD=1
DO_INSTALL=0
DRY_RUN=0
NEW_VERSION=""
BUMP_PART=""
NOTES=""
WIN_ARTIFACT=""                 # --windows-artifact: a -setup.exe built on Windows
WIN_VERSION=""
OUT_DIR=""
INSTALLER_PATH=""               # what download_url serves ("" = no installer field)
INSTALLER_KEY=""
MODE=""                         # release-pipeline mode (see USAGE)
BUMP_ONLY=""; MAC_ARTIFACT=""; VERIFY_FEED_V=""; WIN_REL_ARTIFACT=""
VERIFY_ONLY=0; BRIDGE_SET=0; BRIDGE_FROM=""
TARGET_SET=0                    # --target given (version-gate / verify-feed only)
BUILD_ONLY=0                    # 1 = build_app uses a throwaway updater key (stage 3)
WORK_DIR=""                     # 0700 scratch dir for keys/copies; removed on exit
MANIFEST_COMMIT=""              # when set, build_manifest adds `commit` (macOS pipeline only)
STAGE_RELEASE_RECORD=0          # 1 = stage_feed also writes releases/<v>.json

say()  { printf "\033[1;36m==>\033[0m %s\n" "$*"; }
ok()   { printf "\033[1;32m ✓\033[0m %s\n" "$*"; }
warn() { printf "\033[1;33m !\033[0m %s\n" "$*" >&2; }
err()  { printf "\033[1;31m ✗\033[0m %s\n" "$*" >&2; }
die()  { err "$*"; exit 1; }

# ─── guards ───────────────────────────────────────────────────────────────────

# This repo is one of several checkouts on this machine; a sibling holds the v2
# product. Writing a v3 release out of the wrong tree has already happened once
# (see docs/_handoff/v3-chang1-wave1-brief.md), hence the refusal.
assert_repo() {
  local origin
  origin="$(git -C "$REPO_ROOT" remote get-url origin 2>/dev/null || true)"
  case "$origin" in
    *aix-bo/agentos.git) ok "repo: $(basename "$REPO_ROOT") (origin verified)" ;;
    *) die "refusing to run: origin must end with aix-bo/agentos.git, got '${origin:-<none>}'" ;;
  esac
}

# AgentOps v2 is live on this machine on its own cluster. Every v2 coordinate
# contains the token "agentops"; touching one would publish into, or restart,
# a running production-like system. Same guard shape as scripts/deploy-fast.sh.
assert_v3_target() {
  case "${KCTX}|${INFRA_NS}|${BUCKET}" in
    *agentops*) die "refusing to run: a target contains 'agentops' (v2) → ${KCTX}|${INFRA_NS}|${BUCKET}" ;;
  esac
  [ "$KCTX" = "eks-agentos-dev" ] || die "kube context must be 'eks-agentos-dev', got '$KCTX'"
}

assert_host() {
  [ "$(uname -s)" = "Darwin" ] || die "this script builds the macOS bundle; run it on macOS"
  [ "$(uname -m)" = "arm64" ] || die "expected Apple Silicon (arm64) for the darwin-aarch64 feed, got $(uname -m)"
  for bin in kubectl curl python3 tar ditto; do
    command -v "$bin" >/dev/null 2>&1 || die "missing required tool: $bin"
  done
}

# ─── version handling ─────────────────────────────────────────────────────────

read_conf_version() {
  python3 -c '
import json,sys
with open(sys.argv[1]) as f: print(json.load(f)["version"])
' "$CONF_FILE"
}

# The channel's app name (ci: "RAI Cowork CI"; else tauri.conf.json productName) — the build passes it to tauri
# as productName, so the .app / .dmg carry it (#2748).
read_product_name() {
  bash "$REPO_ROOT/scripts/cowork-product-name.sh" "$CHANNEL"
}

bump_semver() {
  local cur="$1" part="$2"
  python3 -c '
import sys
cur, part = sys.argv[1], sys.argv[2]
try:
    major, minor, patch = (int(x) for x in cur.split("."))
except ValueError:
    sys.exit(f"version {cur!r} is not a plain MAJOR.MINOR.PATCH; use --version")
if part == "major":   major, minor, patch = major + 1, 0, 0
elif part == "minor": minor, patch = minor + 1, 0
elif part == "patch": patch += 1
else:                 sys.exit(f"unknown bump part {part!r}")
print(f"{major}.{minor}.{patch}")
' "$cur" "$part"
}

# Rewrites ONLY the version number, in place, in the five files that carry it
# (tauri.conf.json is the source; spec cowork-release-pipeline R-6). A JSON
# round-trip would reformat and reorder the whole file, so each edit is a single
# anchored substitution, and every file is read back by check_version after.
write_version() {
  local v="$1"
  python3 - "$v" "$PKG_FILE" "$CONF_FILE" "$CARGO_FILE" "$LOCK_FILE" "$NPMLOCK_FILE" <<'PY'
import re, sys
new, pkg, conf, cargo, lock, npmlock = sys.argv[1:7]
if not re.fullmatch(r"\d+\.\d+\.\d+", new):
    sys.exit(f"refusing to write non-semver version {new!r}")

def sub(path, pattern, repl, expect=1):
    src = open(path).read()
    out, n = re.subn(pattern, repl, src, count=expect)
    if n != expect:
        sys.exit(f"{path}: expected {expect} version line(s), matched {n}")
    open(path, "w").write(out)

# package.json / tauri.conf.json: the first `"version": "x.y.z"` is the package's.
for path in (pkg, conf):
    sub(path, r'"version"(\s*):(\s*)"\d+\.\d+\.\d+"', rf'"version"\1:\2"{new}"')
# Cargo.toml: the first bare `version = "x.y.z"` belongs to [package]; dependency
# versions are all inline tables or appear after it.
sub(cargo, r'(?m)^version(\s*)=(\s*)"\d+\.\d+\.\d+"', rf'version\1=\2"{new}"')
# Cargo.lock: the `cowork` package block; package-lock.json: root + packages[""].
sub(lock, r'(?m)^(name = "cowork"\nversion = )"[^"]*"', rf'\1"{new}"')
sub(npmlock, r'("name": "cowork-webview",\s*"version": )"[^"]*"', rf'\1"{new}"', expect=2)
PY
  check_version >/dev/null || die "version files disagree after writing $v"
  ok "version set to $v in tauri.conf.json, package.json, Cargo.toml, Cargo.lock, package-lock.json"
}

# R-6: ONE version in five places. Red per file: version_mismatch:<file>.
check_version() {
  python3 - "$REPO_ROOT" "$CONF_FILE" "$PKG_FILE" "$CARGO_FILE" "$LOCK_FILE" "$NPMLOCK_FILE" <<'PY' \
    || return 1
import json, os, re, sys
repo, conf, pkg, cargo, lock, npmlock = sys.argv[1:7]
rel = lambda p: os.path.relpath(p, repo)
def read(p):
    try:
        return open(p, encoding="utf-8").read()
    except OSError:
        return None
want = json.loads(read(conf) or "{}").get("version")
if not (isinstance(want, str) and re.fullmatch(r"\d+\.\d+\.\d+", want)):
    sys.exit(f"version_mismatch:{rel(conf)}: version {want!r} is not MAJOR.MINOR.PATCH")
found = {}
t = read(pkg); found[pkg] = [json.loads(t).get("version")] if t else [None]
t = read(cargo); m = re.search(r'(?ms)^\[package\]\s.*?^version\s*=\s*"([^"]*)"', t or "")
found[cargo] = [m and m.group(1)]
t = read(lock); m = re.search(r'(?m)^name = "cowork"\nversion = "([^"]*)"', t or "")
found[lock] = [m and m.group(1)]
t = read(npmlock)
d = json.loads(t) if t else {}
found[npmlock] = [d.get("version"), (d.get("packages") or {}).get("", {}).get("version")]
bad = [(p, v) for p, vs in found.items() for v in vs if v != want]
for p, v in bad:
    print(f"version_mismatch:{rel(p)}: found {v!r}, {rel(conf)} says {want!r}", file=sys.stderr)
if bad:
    sys.exit(1)
print(f"version files agree: {want}")
PY
}

# --bump-only: the MR-bump tool. Writes the five files, builds nothing, needs no key.
bump_only() {
  local cur new
  check_version >/dev/null || die "refusing to bump from an inconsistent tree (run --check-version)"
  cur="$(read_conf_version)"
  case "$1" in
    patch|minor|major) new="$(bump_semver "$cur" "$1")" ;;
    *) new="$1" ;;
  esac
  [ "$(semver_cmp "$new" "$cur")" = "gt" ] || die "version_regression: $new is not greater than the tree's $cur"
  write_version "$new"
}

# ─── release channel + updater prerequisites ─────────────────────────────────
#
# The channel file is the single source of the feed URL and the updater key
# (R-4). build.rs refuses the same defects at compile time; checking here as
# well stops a `--bump` from mutating the tree for a release that cannot build.
# Feed base + bucket prefix of an updater_endpoint (spec §7): the base is the endpoint
# without /{{target}}-{{arch}}/latest.json; the prefix is whatever precedes the
# fixed /cowork/updates suffix, plus `updates` (https://h -> updates,
# https://h/feeds/ci-v2 -> feeds/ci-v2/updates). One function for every caller.
endpoint_parts() {
  python3 - "$1" <<'PY' || return 1
import sys
from urllib.parse import urlparse
ep, suffix = sys.argv[1], "/cowork/updates/{{target}}-{{arch}}/latest.json"
if not (ep.startswith("https://") and ep.endswith(suffix)):
    sys.exit(1)
root = ep[: -len(suffix)]
path = urlparse(root).path.strip("/")
print(root + "/cowork/updates")
print((path + "/" if path else "") + "updates")
PY
}

load_channel() {
  local out parts
  out="$(python3 - "$CHANNELS_DIR/$CHANNEL.json" "$CHANNEL" <<'PY'
import json, sys
path, name = sys.argv[1], sys.argv[2]
suffix = "/cowork/updates/{{target}}-{{arch}}/latest.json"   # build.rs FEED_SUFFIX
try:
    ch = json.load(open(path))
except (OSError, ValueError) as e:
    sys.exit(f"release_channel_unreadable: {path}: {e}")
if ch.get("name") != name:
    sys.exit(f"release_channel_invalid: {name}: name field is {ch.get('name')!r}")
for field in ("core_base_url", "oidc_issuer", "updater_endpoint"):
    value = str(ch.get(field) or "")
    if any(m in value.lower() for m in ("<", ">", "placeholder", "example", "todo", "change-me")):
        sys.exit(f"release_channel_placeholder: {name}: {field} = {value} has no real host yet (OQ-9)")
key = ch.get("updater_pubkey")
if not key:
    sys.exit(f"updater_not_configured: channel {name} has no updater key yet "
             f"(pending: {ch.get('updater_pending') or '?'}) - nothing could verify this release")
endpoint = ch.get("updater_endpoint") or ""
if not (endpoint.startswith("https://") and endpoint.endswith(suffix)):
    sys.exit(f"release_channel_invalid: {name}: updater_endpoint must be https://...{suffix}")
print(endpoint)
print(key)
PY
)" || die "release channel '$CHANNEL' refused (see above)"
  parts="$(endpoint_parts "$(sed -n 1p <<<"$out")")"
  FEED_BASE="$(sed -n 1p <<<"$parts")"; PREFIX="$(sed -n 2p <<<"$parts")"
  CHANNEL_PUBKEY="$(sed -n 2p <<<"$out")"
  ok "channel: $CHANNEL → $FEED_BASE/$PLATFORM_KEY/latest.json"
}

check_updater_prereqs() {
  local problems
  problems="$(python3 - "$CONF_FILE" "$CARGO_FILE" <<'PY'
import json, sys
conf_path, cargo_path = sys.argv[1], sys.argv[2]
conf = json.load(open(conf_path))
bundle = conf.get("bundle") or {}
updater = (conf.get("plugins") or {}).get("updater") or {}
bad = []
if not bundle.get("active"):
    bad.append('bundle.active is not true — `tauri build` will not bundle anything')
if bundle.get("createUpdaterArtifacts") not in (True, "v1Compatible"):
    bad.append('bundle.createUpdaterArtifacts is not set — no .app.tar.gz and no .sig')
# R-4: feed and key belong to the release channel; a second copy here is the
# pair that drifts (and would sign for a key the app does not trust).
if updater.get("endpoints"):
    bad.append('plugins.updater.endpoints is set — the feed comes from the release channel')
if updater.get("pubkey"):
    bad.append('plugins.updater.pubkey is set — the key comes from the release channel')
# The app no longer links tauri-plugin-updater (#2747 R-7): it checks App Center through the core API.
# The bundler still signs the feed artifacts until the feed is removed (AD-1).
print("\n".join(bad))
PY
)"
  [ -z "$problems" ] && { ok "updater prerequisites present"; return 0; }

  err "the app is not configured to produce/consume updates:"
  while IFS= read -r line; do [ -n "$line" ] && printf '     • %s\n' "$line" >&2; done <<<"$problems"
  exit 1
}

# The private key never reaches stdout, a log, or a process argument.
#   local: Tauri accepts a PATH in TAURI_SIGNING_PRIVATE_KEY, so only the path of
#          this machine's local-channel key is exported.
#   other: the release pipeline hands the key CONTENT over in
#          TAURI_SIGNING_PRIVATE_KEY (from Vault, D-3); no file is looked up.
# tauri-cli 2.12.3 only WARNS when a signing key does not match the configured
# pubkey (bundle.rs::sign_updaters), so the key id is compared by this script
# (sig_key_matches) after every signature, never left to the CLI.
load_signing_key() {
  if [ "$CHANNEL" != "local" ]; then
    [ -n "${TAURI_SIGNING_PRIVATE_KEY:-}" ] \
      || die "channel $CHANNEL: TAURI_SIGNING_PRIVATE_KEY must be provided by the release pipeline"
    export TAURI_SIGNING_PRIVATE_KEY_PASSWORD="${TAURI_SIGNING_PRIVATE_KEY_PASSWORD:-}"
    ok "signing key: provided by the pipeline (content never printed)"
    return 0
  fi
  if [ ! -f "$SIGN_KEY_FILE" ]; then
    err "updater signing key not found: $SIGN_KEY_FILE"
    cat >&2 <<EOF
   The local channel's public key is in $CHANNELS_DIR/local.json; its private
   half must be at $SIGN_KEY_FILE (outside the repo).
EOF
    exit 1
  fi
  export TAURI_SIGNING_PRIVATE_KEY="$SIGN_KEY_FILE"
  export TAURI_SIGNING_PRIVATE_KEY_PASSWORD="${TAURI_SIGNING_PRIVATE_KEY_PASSWORD:-}"
  ok "signing key: $SIGN_KEY_FILE (content never printed)"
}

# ─── Windows artifact (built by scripts/cowork/build-windows.ps1) ─────────────

# The Windows path only signs + writes the feed, so it needs neither macOS nor
# kubectl (a local publish still reaches MinIO through kubectl, checked there).
assert_windows_tools() {
  for bin in python3 curl npx; do
    command -v "$bin" >/dev/null 2>&1 || die "missing required tool: $bin"
  done
  [ -x "$APP_DIR/node_modules/.bin/tauri" ] \
    || die "tauri CLI not installed in $APP_DIR (run npm ci there)"
}

# The manifest is the build machine's statement about THESE bytes: the sha256
# binds it to the file, so an artifact swapped or re-signed after the build is
# refused. Authenticode status comes from Get-AuthenticodeSignature on the
# build machine (osslsigncode is not assumed on the release machine); as a
# cheap independent cross-check the PE's certificate table (security data
# directory) must be non-empty whenever the manifest claims a signature.
load_windows_artifact() {
  local manifest="$WIN_ARTIFACT.manifest.json" out
  [ -f "$WIN_ARTIFACT" ] || die "windows_artifact_missing: $WIN_ARTIFACT"
  case "$WIN_ARTIFACT" in
    *-setup.exe) : ;;
    *) die "windows_artifact_invalid: expected the NSIS <name>-setup.exe, got $(basename "$WIN_ARTIFACT")" ;;
  esac
  [ -f "$manifest" ] || die "windows_manifest_missing: $manifest (written by scripts/cowork/build-windows.ps1)"
  out="$(python3 - "$WIN_ARTIFACT" "$manifest" "$CHANNEL" "$(read_conf_version)" <<'PY'
import hashlib, json, os, re, struct, sys
exe, manifest_path, channel, tree_version = sys.argv[1:5]
try:
    m = json.load(open(manifest_path, encoding="utf-8-sig"))
except (OSError, ValueError) as e:
    sys.exit(f"windows_manifest_invalid: {e}")
def need(key):
    v = m.get(key)
    if not isinstance(v, str) or not v:
        sys.exit(f"windows_manifest_invalid: field {key!r} missing")
    return v
if need("artifact") != os.path.basename(exe):
    sys.exit(f"windows_manifest_invalid: manifest is for {m['artifact']!r}, not {os.path.basename(exe)!r}")
if need("target") != "windows-x86_64":
    sys.exit(f"windows_manifest_invalid: target {m['target']!r} is not windows-x86_64")
if need("channel") != channel:
    sys.exit(f"windows_channel_mismatch: artifact was built for channel {m['channel']!r}, "
             f"publishing to {channel!r} (the channel is compiled into the app)")
version = need("version")
if not re.fullmatch(r"\d+\.\d+\.\d+", version):
    sys.exit(f"windows_manifest_invalid: version {version!r}")
if version != tree_version:
    sys.exit(f"windows_version_mismatch: artifact is {version}, this tree is {tree_version} "
             f"(build and release must run on the same commit)")
h = hashlib.sha256()
with open(exe, "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
if h.hexdigest() != need("sha256").lower():
    sys.exit("windows_sha256_mismatch: the file is not the one build-windows.ps1 described")
status = (m.get("authenticode") or {}).get("status")
if not isinstance(status, str) or not status:
    sys.exit("windows_manifest_invalid: authenticode.status missing")
# PE: e_lfanew at 0x3c; the data directories start 112 bytes into a PE32+
# optional header (96 for PE32); entry 4 is the certificate table.
with open(exe, "rb") as f:
    head = f.read(4096)
try:
    pe = struct.unpack_from("<I", head, 0x3C)[0]
    if head[:2] != b"MZ" or head[pe:pe + 4] != b"PE\0\0":
        raise ValueError
    opt = pe + 24
    magic = struct.unpack_from("<H", head, opt)[0]
    dirs = opt + {0x20B: 112, 0x10B: 96}[magic]
    cert_size = struct.unpack_from("<II", head, dirs + 4 * 8)[1]
except (struct.error, KeyError, ValueError):
    sys.exit("windows_artifact_invalid: not a PE executable")
if status == "Valid" and cert_size == 0:
    sys.exit("authenticode_manifest_mismatch: manifest says Valid but the PE carries no certificate table")
print(version)
print(status)
print(cert_size)
PY
)" || die "Windows artifact refused (see above)"
  WIN_VERSION="$(sed -n 1p <<<"$out")"
  local status cert_size
  status="$(sed -n 2p <<<"$out")"; cert_size="$(sed -n 3p <<<"$out")"
  case "$CHANNEL" in
    uat|prod)
      [ "$status" = "Valid" ] \
        || die "authenticode_required: channel $CHANNEL ships only Authenticode-signed installers; $(basename "$WIN_ARTIFACT") is '$status' (OQ-39, D-4)"
      ;;
  esac
  ok "windows artifact: $(basename "$WIN_ARTIFACT") v$WIN_VERSION, built for $CHANNEL, sha256 verified, Authenticode: $status (PE cert table $cert_size bytes)"
}

# Signs the final installer bytes with the channel's updater key. `tauri signer
# sign` writes <file>.sig next to the file. The key is never on argv:
#   local: the key FILE via TAURI_SIGNING_PRIVATE_KEY_PATH (load_signing_key put
#          the path in TAURI_SIGNING_PRIVATE_KEY, which `signer sign` would read
#          as key content, so it is unset for this one call);
#   other: TAURI_SIGNING_PRIVATE_KEY carries the content (pipeline, Vault D-3).
# stdin is /dev/null so a password prompt fails instead of hanging.
sign_windows_artifact() {
  ARTIFACT_PATH="$WIN_ARTIFACT"
  SIG_PATH="$WIN_ARTIFACT.sig"
  rm -f "$SIG_PATH"
  say "Signing $(basename "$ARTIFACT_PATH") for the $CHANNEL updater (version $WIN_VERSION)"
  if [ "$CHANNEL" = "local" ]; then
    (cd "$APP_DIR" && env -u TAURI_SIGNING_PRIVATE_KEY TAURI_SIGNING_PRIVATE_KEY_PATH="$SIGN_KEY_FILE" \
      npx tauri signer sign --app-version "$WIN_VERSION" "$ARTIFACT_PATH" </dev/null >/dev/null) \
      || die "tauri signer sign failed for $ARTIFACT_PATH"
  else
    (cd "$APP_DIR" && npx tauri signer sign --app-version "$WIN_VERSION" "$ARTIFACT_PATH" </dev/null >/dev/null) \
      || die "tauri signer sign failed for $ARTIFACT_PATH"
  fi
  [ -s "$SIG_PATH" ] || die "signature not written: $SIG_PATH"
  # A key of another channel would sign fine and be rejected by every client
  # of this one; compare the minisign key ids (stdlib only, no crypto needed).
  sig_key_matches "$CHANNEL_PUBKEY" "$(cat "$SIG_PATH")" \
    || die "updater_key_mismatch: $SIG_PATH was not made with the $CHANNEL channel key"
  # Object keys are English ASCII lowercase kebab-case (rules §13.1); the
  # installer sits next to its manifest.
  ARTIFACT_KEY="$PLATFORM_KEY/rai-cowork-${WIN_VERSION}-x64-setup.exe"
  # The setup.exe is both the update package and the installer people download.
  INSTALLER_PATH="$ARTIFACT_PATH"; INSTALLER_KEY="$ARTIFACT_KEY"
  ok "signed with the $CHANNEL updater key → $ARTIFACT_KEY"
}

# ─── build ────────────────────────────────────────────────────────────────────

build_app() {
  # Prefer the stable local identity "RAI Cowork Local Signing" (self-signed,
  # created once in the login keychain). Ad-hoc (`-`) gives every build a new
  # cdhash, and macOS keychain ACLs trust the designated requirement — so with
  # ad-hoc each update re-asked for the keychain password. A fixed certificate
  # keeps "Always Allow" valid across updates. Falls back to `-` when absent.
  if [ -z "${APPLE_SIGNING_IDENTITY:-}" ] && \
     security find-identity -p codesigning 2>/dev/null | grep >/dev/null '"RAI Cowork Local Signing"'; then
    APPLE_SIGNING_IDENTITY="RAI Cowork Local Signing"
  fi
  export APPLE_SIGNING_IDENTITY="${APPLE_SIGNING_IDENTITY:--}"
  say "Building RAI Cowork (release, signed with: $APPLE_SIGNING_IDENTITY)"
  local pubkey="$CHANNEL_PUBKEY" overlay rc=0
  if [ "$BUILD_ONLY" = 1 ]; then
    # Stage 3 (spec §5): clean installs of ALL THREE trees (the webview imports ui-v2
    # through the `@` alias), and a THROWAWAY updater key: tauri build refuses an
    # updater artifact without one, the real key never reaches this machine.
    (cd "$REPO_ROOT/services/ui-v2" && npm ci --no-audit --no-fund)
    (cd "$APP_DIR" && npm ci --no-audit --no-fund)
    (cd "$APP_DIR/../cowork-extension" && npm ci --no-audit --no-fund)
    (cd "$APP_DIR" && npx tauri signer generate --ci -p "" -w "$WORK_DIR/build.key" </dev/null >/dev/null) \
      || die "tauri_build_failed: could not generate the throwaway build key"
    pubkey="$(cat "$WORK_DIR/build.key.pub")"
  else
    [ -d "$APP_DIR/node_modules" ] || (cd "$APP_DIR" && npm install --no-audit --no-fund)
    # The app embeds the built extension (spec cowork-extension-assist R-1); its
    # beforeBuildCommand builds it, which needs the extension's own dependencies.
    [ -d "$APP_DIR/../cowork-extension/node_modules" ] \
      || (cd "$APP_DIR/../cowork-extension" && npm ci --no-audit --no-fund)
  fi
  # The updater public key goes in through --config (tauri.conf.json carries none).
  # The CLI does NOT check the signing key against it (it only warns); the channel
  # key id is verified on the final signature by --macos-artifact (updater_key_mismatch).
  overlay="$(mktemp "${TMPDIR:-/tmp}/cowork-channel.XXXXXX")"
  python3 -c 'import json,sys; json.dump({"productName":sys.argv[3],"plugins":{"updater":{"pubkey":sys.argv[1]}}}, open(sys.argv[2],"w"))' \
    "$pubkey" "$overlay" "$(read_product_name)"
  if [ "$BUILD_ONLY" = 1 ]; then
    (cd "$APP_DIR" && TAURI_SIGNING_PRIVATE_KEY="$WORK_DIR/build.key" TAURI_SIGNING_PRIVATE_KEY_PASSWORD="" \
      COWORK_RELEASE_CHANNEL="$CHANNEL" npx tauri build --config "$overlay") || rc=$?
  else
    (cd "$APP_DIR" && COWORK_RELEASE_CHANNEL="$CHANNEL" npx tauri build --config "$overlay") || rc=$?
  fi
  rm -f "$overlay"
  [ "$rc" = 0 ] || die "tauri_build_failed: tauri build exited $rc for channel $CHANNEL"
}

# Locates exactly one updater bundle + its signature, or fails loudly. A stale
# second bundle in the directory is the kind of ambiguity that ends with the
# feed pointing at the wrong binary.
resolve_artifacts() {
  local product version
  product="$(read_product_name)"; version="$(read_conf_version)"
  ARTIFACT_PATH="$BUNDLE_DIR/$product.app.tar.gz"
  SIG_PATH="$ARTIFACT_PATH.sig"
  APP_PATH="$BUNDLE_DIR/$product.app"
  [ -f "$ARTIFACT_PATH" ] || die "artifact_missing: updater bundle not found: $ARTIFACT_PATH (run without --no-build)"
  [ -f "$SIG_PATH" ] || die "signature not found: $SIG_PATH — was TAURI_SIGNING_PRIVATE_KEY set during the build?"
  [ -s "$SIG_PATH" ] || die "signature file is empty: $SIG_PATH"
  # Object keys are English ASCII lowercase kebab-case (rules §13.1); the
  # product name has a space, so it is never used as a key.
  ARTIFACT_KEY="rai-cowork-${version}-aarch64.app.tar.gz"
  ok "artifact: $(basename "$ARTIFACT_PATH") ($(du -h "$ARTIFACT_PATH" | cut -f1)) → $ARTIFACT_KEY"

  # The installer for the download card: the .dmg Tauri bundles after the .app
  # (bundle.targets app,dmg). One older than the .app belongs to another build
  # (--no-build after a partial rebuild), so it is not advertised.
  local dmg="$DMG_DIR/${product}_${version}_aarch64.dmg"
  if [ -f "$dmg" ] && [ ! "$dmg" -ot "$APP_PATH" ]; then
    INSTALLER_PATH="$dmg"; INSTALLER_KEY="rai-cowork-${version}-aarch64.dmg"
    ok "installer: $(basename "$dmg") → $INSTALLER_KEY"
  else
    INSTALLER_PATH=""; INSTALLER_KEY=""
    warn "no .dmg from this build at $dmg — the feed carries no download_url/sha256 for $PLATFORM_KEY"
  fi
}

# ─── MinIO (every mc call runs inside the pod) ────────────────────────────────

minio_pod() {
  kubectl --context "$KCTX" get pod -n "$INFRA_NS" -l app.kubernetes.io/name=minio \
    -o jsonpath='{.items[0].metadata.name}' 2>/dev/null
}

# Runs `mc` in the MinIO pod with the alias already configured from the
# credential FILES the chart mounts. Output is passed through untouched; the
# credentials are only ever dereferenced inside the pod's shell.
#
# shellcheck disable=SC2016
# SC2016 is the POINT here: `$MC`, `$MINIO_ROOT_USER_FILE` and
# `$MINIO_ROOT_PASSWORD_FILE` must expand in the POD, not on this machine. Had
# they expanded locally they would be empty — and passing them in expanded would
# put the MinIO root credentials into this machine's process list.
mc_exec() {
  local pod="$1" script="$2"
  kubectl --context "$KCTX" exec -n "$INFRA_NS" "$pod" -- sh -c '
set -e
MC=/opt/bitnami/minio-client/bin/mc
$MC alias set loc "http://127.0.0.1:9000" \
  "$(cat "$MINIO_ROOT_USER_FILE")" "$(cat "$MINIO_ROOT_PASSWORD_FILE")" >/dev/null 2>&1
'"$script"
}

# Idempotent: safe to run on every release.
# shellcheck disable=SC2016  # as in mc_exec: $MC must expand inside the pod
ensure_bucket() {
  local pod="$1"
  say "Ensuring bucket $BUCKET with anonymous read on $PREFIX/ only"
  mc_exec "$pod" '
MC=/opt/bitnami/minio-client/bin/mc
$MC mb --ignore-existing loc/'"$BUCKET"' >/dev/null
$MC anonymous set download loc/'"$BUCKET"'/'"$PREFIX"' >/dev/null
$MC anonymous list loc/'"$BUCKET"'
'
}

# local file → pod /tmp → bucket, with an explicit Content-Type, then the pod
# copy is removed. The staging hop exists because `mc` lives in the pod, which
# is also what keeps the credentials there.
# shellcheck disable=SC2016  # as in mc_exec: $MC must expand inside the pod
upload_object() {
  local pod="$1" local_path="$2" key="$3" ctype="$4"
  local base staged
  base="$(basename "$key")"
  staged="/tmp/cowork-upload-$$-$base"
  kubectl --context "$KCTX" cp "$local_path" "$INFRA_NS/$pod:$staged" >/dev/null
  mc_exec "$pod" '
MC=/opt/bitnami/minio-client/bin/mc
$MC cp --attr "Content-Type='"$ctype"'" "'"$staged"'" loc/'"$BUCKET"'/'"$PREFIX"'/'"$key"' >/dev/null
rm -f "'"$staged"'"
'
  ok "uploaded $key ($ctype)"
}

# ─── publish ──────────────────────────────────────────────────────────────────

build_manifest() {
  local version="$1" sig_path="$2" key="$3" notes="$4" out="$5"
  python3 - "$version" "$sig_path" "$FEED_BASE/$key" "$notes" "$out" "$PLATFORM_KEY" \
    "$INSTALLER_PATH" "${INSTALLER_KEY:+$FEED_BASE/$INSTALLER_KEY}" "$MANIFEST_COMMIT" <<'PY'
import datetime, hashlib, json, sys
version, sig_path, url, notes, out, platform, inst_path, inst_url, commit = sys.argv[1:10]
signature = open(sig_path).read().strip()
if not signature:
    sys.exit("signature file is empty — refusing to publish an unverifiable update")
entry = {"signature": signature, "url": url}
if inst_path:
    h = hashlib.sha256()
    with open(inst_path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    entry["sha256"] = h.hexdigest()
    entry["download_url"] = inst_url
manifest = {
    "version": version,
    "notes": notes or f"RAI Cowork {version}",
    # RFC 3339, which is what the contract requires for pub_date.
    "pub_date": datetime.datetime.now(datetime.timezone.utc)
                  .replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    # Only the platform we actually built: Tauri validates every entry in this
    # object before it even looks at `version`.
    "platforms": {platform: entry},
}
if commit:   # macOS pipeline only (spec §7); the Windows/local manifests are unchanged
    manifest["commit"] = commit
with open(out, "w") as f:
    json.dump(manifest, f, indent=2)
    f.write("\n")
PY
}

# Writes the objects exactly as they go under the bucket's feed prefix, so the
# release pipeline uploads <out>/<prefix>/* verbatim (artifact first). An empty
# $manifest stages the bytes only (--verify-only: nothing is signed yet).
stage_feed() {
  local manifest="$1" prefix="${2:-$PREFIX}" dest
  dest="$OUT_DIR/$prefix"
  mkdir -p "$dest/$PLATFORM_KEY" "$(dirname "$dest/$ARTIFACT_KEY")"
  cp "$ARTIFACT_PATH" "$dest/$ARTIFACT_KEY"
  local objects="$ARTIFACT_KEY"
  if [ -n "$INSTALLER_KEY" ] && [ "$INSTALLER_KEY" != "$ARTIFACT_KEY" ]; then
    cp "$INSTALLER_PATH" "$dest/$INSTALLER_KEY"
    objects="$objects and $INSTALLER_KEY"
  fi
  if [ -z "$manifest" ]; then
    ok "feed bytes staged under $dest (no $PLATFORM_KEY/latest.json: nothing signed)"
    return 0
  fi
  if [ "$STAGE_RELEASE_RECORD" = 1 ]; then   # a copy of latest.json at release time (§7)
    mkdir -p "$dest/$PLATFORM_KEY/releases"
    cp "$manifest" "$dest/$PLATFORM_KEY/releases/$TREE_VERSION.json"
  fi
  cp "$manifest" "$dest/$PLATFORM_KEY/latest.json"
  ok "feed objects staged under $dest (upload $objects, then releases/, before $PLATFORM_KEY/latest.json)"
}

publish() {
  local version="$1"
  local manifest; manifest="$(mktemp "${TMPDIR:-/tmp}/cowork-latest.XXXXXX")"
  # shellcheck disable=SC2064  # expand now: $manifest must be captured at trap time
  trap "rm -f '$manifest'" EXIT
  build_manifest "$version" "$SIG_PATH" "$ARTIFACT_KEY" "$NOTES" "$manifest"
  if [ -n "$OUT_DIR" ]; then stage_feed "$manifest"; fi

  # Decided before touching the cluster: a dry run reads nothing from it.
  if [ "$DRY_RUN" = 1 ]; then
    warn "--dry-run: nothing uploaded. $PLATFORM_KEY/latest.json would be:"
    sed 's/^/     /' "$manifest"
    return 0
  fi
  [ "$CHANNEL" = "local" ] \
    || die "channel $CHANNEL: only the release pipeline writes that feed (OQ-3, D-1); use --dry-run here"

  local pod; pod="$(minio_pod)"
  [ -n "$pod" ] || die "MinIO pod not found in ns $INFRA_NS (context $KCTX)"
  say "MinIO pod: $pod"
  ensure_bucket "$pod"

  # ORDER MATTERS: bundle first, manifests last (see the header). The legacy
  # manifest is written last of all and only for local macOS: clients <= 0.1.17
  # poll it with the endpoint compiled into them.
  say "Uploading artifact, then the manifests"
  if [ "$PLATFORM_KEY" = "windows-x86_64" ]; then
    upload_object "$pod" "$ARTIFACT_PATH" "$ARTIFACT_KEY" "application/octet-stream"
    upload_object "$pod" "$manifest" "$PLATFORM_KEY/latest.json" "application/json"
    verify_feed "$version" "$PLATFORM_KEY/latest.json"
    return 0
  fi
  upload_object "$pod" "$ARTIFACT_PATH" "$ARTIFACT_KEY" "application/gzip"
  [ -z "$INSTALLER_KEY" ] || upload_object "$pod" "$INSTALLER_PATH" "$INSTALLER_KEY" "application/x-apple-diskimage"
  upload_object "$pod" "$manifest" "$PLATFORM_KEY/latest.json" "application/json"
  upload_object "$pod" "$manifest" "latest.json" "application/json"
  verify_feed "$version" "$PLATFORM_KEY/latest.json"
  verify_feed "$version" "latest.json"
}

# The release is not done until the feed actually serves it through the ingress.
verify_feed() {
  local want="$1" path="$2" tmp meta code ctype got
  tmp="$(mktemp "${TMPDIR:-/tmp}/cowork-feed.XXXXXX")"
  # One request for both status and content-type: two requests could straddle a
  # concurrent change and "verify" a state that never existed.
  meta="$(curl -sk --resolve "$FEED_RESOLVE" -o "$tmp" -w '%{http_code} %{content_type}' "$FEED_BASE/$path")"
  code="${meta%% *}"; ctype="${meta#* }"
  [ "$code" = "200" ] || { rm -f "$tmp"; die "feed returned HTTP $code"; }
  case "$ctype" in
    application/json*) : ;;
    *) rm -f "$tmp"; die "feed content-type is '$ctype', expected application/json" ;;
  esac
  got="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$tmp")"
  rm -f "$tmp"
  [ "$got" = "$want" ] || die "feed advertises $got but we published $want"
  ok "feed serves $got ($ctype) at $FEED_BASE/$path"

  local key keys=("$ARTIFACT_KEY")
  [ -z "$INSTALLER_KEY" ] || [ "$INSTALLER_KEY" = "$ARTIFACT_KEY" ] || keys+=("$INSTALLER_KEY")
  for key in "${keys[@]}"; do
    code="$(curl -sk --resolve "$FEED_RESOLVE" -o /dev/null -w '%{http_code}' "$FEED_BASE/$key")"
    [ "$code" = "200" ] || die "artifact not reachable: HTTP $code at $FEED_BASE/$key"
    ok "$key reachable (HTTP 200)"
  done

  # The feed must stay read-only; a regression here is a security regression.
  code="$(curl -sk --resolve "$FEED_RESOLVE" -X PUT --data-binary 'x' -o /dev/null -w '%{http_code}' "$FEED_BASE/$path")"
  [ "$code" = "403" ] || die "PUT through the feed returned $code, expected 403 (read-only guarantee broken)"
  ok "writes refused through the feed (PUT → 403)"
}

install_app() {
  local app_name dest
  app_name="$(basename "$APP_PATH")"
  dest="/Applications/$app_name"
  say "Installing $app_name → $dest"
  if pgrep -qx "cowork" 2>/dev/null || pgrep -qf "$app_name/Contents/MacOS" 2>/dev/null; then
    warn "RAI Cowork looks like it is running — quit it first, or the copy may be refused"
  fi
  rm -rf "$dest"
  # ditto, not cp: it preserves the bundle's extended attributes and the ad-hoc
  # signature, which `cp -R` can strip and leave an app macOS refuses to launch.
  ditto "$APP_PATH" "$dest"
  ok "installed: $dest"
  printf '     open it with:  open -a %s\n' "'$dest'"
}

# ─── release pipeline (spec cowork-release-pipeline T-2) ──────────────────────
#
# Order of a macOS publish (§5): version gate (public HTTP, no secret) -> manifest
# vs bytes -> key from the environment -> sign -> key id -> independent signature
# check -> stage. Nothing is staged before every check has passed.

cleanup_work() { [ -z "$WORK_DIR" ] || rm -rf "$WORK_DIR"; }
make_work_dir() { WORK_DIR="$(mktemp -d "${WORKSPACE:-${TMPDIR:-/tmp}}/cowork-release.XXXXXX")"; chmod 700 "$WORK_DIR"; trap cleanup_work EXIT; }

semver_cmp() { # a b -> lt|eq|gt
  python3 -c '
import sys
a, b = ([int(x) for x in v.split(".")] for v in sys.argv[1:3])
print("lt" if a < b else "gt" if a > b else "eq")' "$1" "$2"
}

# minisign data from a Tauri-style value (stdlib only). kind=pub: the channel's
# base64 pubkey; kind=sig: the CONTENT of a .sig file. Line 1 = key id (as minisign
# prints it); for sig, line 2 = the trusted comment.
ms_info() {
  python3 - "$1" "$2" <<'PY'
import base64, sys
kind, b64 = sys.argv[1], sys.argv[2].strip()
try:
    lines = base64.b64decode(b64).decode().splitlines()
    print(base64.b64decode(lines[1])[2:10][::-1].hex().upper())
    if kind == "sig":
        print(next((l for l in lines if l.startswith("trusted comment:")), ""))
except Exception as e:
    sys.exit(f"unparseable minisign {kind}: {e}")
PY
}

# The ONE key-id comparison (Windows and macOS): a key of another channel signs
# fine and is then rejected by every client of this one.
sig_key_matches() { # <pubkey-b64> <sig-content>
  local a b
  a="$(ms_info pub "$1" | sed -n 1p)" || return 1
  b="$(ms_info sig "$2" | sed -n 1p)" || return 1
  [ -n "$a" ] && [ "$a" = "$b" ]
}

# Full check of the signature over <file> by an implementation other than Tauri's
# (the minisign CLI, as the client would do it) + the version in the trusted comment.
verify_sig_independent() { # <pubkey-b64> <sig-content> <file> <version>
  local d tc
  d="$(mktemp -d "${TMPDIR:-/tmp}/cowork-ms.XXXXXX")"
  python3 - "$1" "$2" "$d" <<'PY' || { rm -rf "$d"; return 1; }
import base64, sys
for b64, name in ((sys.argv[1], "pub"), (sys.argv[2], "sig")):
    open(f"{sys.argv[3]}/{name}", "wb").write(base64.b64decode(b64.strip()))
PY
  if ! minisign -V -q -p "$d/pub" -x "$d/sig" -m "$3" >/dev/null 2>&1; then rm -rf "$d"; return 1; fi
  rm -rf "$d"
  tc="$(ms_info sig "$2" | sed -n 2p)" || return 1
  python3 -c '
import re, sys
sys.exit(0 if re.search(r"(?<![0-9.])" + re.escape(sys.argv[2]) + r"(?![0-9.])", sys.argv[1]) else 1)' "$tc" "$4"
}

# Signs <file> with the key CONTENT in $2 (password $3). Key and password travel
# in the environment of one subshell, never on a command line. Leaves <file>.sig.
tauri_sign() {
  local file="$1" key="$2" pw="$3"
  rm -f "$file.sig"
  ( export TAURI_SIGNING_PRIVATE_KEY="$key" TAURI_SIGNING_PRIVATE_KEY_PASSWORD="$pw"
    cd "$APP_DIR" && npx tauri signer sign --app-version "$TREE_VERSION" "$file" </dev/null >/dev/null ) \
    || die "tauri signer sign failed for $(basename "$file")"
  [ -s "$file.sig" ] || die "signature not written: $file.sig"
}

# ── feed reads (public HTTP; the local channel resolves its test host) ──
curl_feed() {
  if [ "$CHANNEL" = "local" ]; then curl -sk --resolve "$FEED_RESOLVE" "$@"; else curl -sS --max-time 60 "$@"; fi
}
http_get() { # <url> <out-file> -> "<code> <content-type>"
  local m; m="$(curl_feed -o "$2" -w '%{http_code} %{content_type}' "$1" 2>/dev/null)" || true
  echo "${m:-000 -}"
}
http_head() { curl_feed -I -o /dev/null -w '%{http_code}' "$1" 2>/dev/null || true; }

# latest.json of a feed -> FEED_VERSION, FEED_KEYID (rc 1: missing or unusable).
feed_latest() { # <feed-base>
  local tmp code info=""
  tmp="$(mktemp "${TMPDIR:-/tmp}/cowork-feed.XXXXXX")"
  code="$(http_get "$1/$PLATFORM_KEY/latest.json" "$tmp")"
  if [ "${code%% *}" = 200 ]; then
    info="$(python3 - "$tmp" "$PLATFORM_KEY" 2>/dev/null <<'PY' || true
import base64, json, re, sys
m = json.load(open(sys.argv[1]))
sig = m["platforms"][sys.argv[2]]["signature"]
raw = base64.b64decode(base64.b64decode(sig).decode().splitlines()[1])
assert re.fullmatch(r"\d+\.\d+\.\d+", m["version"])
print(m["version"]); print(raw[2:10][::-1].hex().upper())
PY
)"
  fi
  rm -f "$tmp"
  [ -n "$info" ] || return 1
  FEED_VERSION="$(sed -n 1p <<<"$info")"; FEED_KEYID="$(sed -n 2p <<<"$info")"
}

# Normal publish gate (spec §5 step 1). exit 3 = nothing to publish (not an error).
gate_normal() {
  local tree="$1" pubid
  if ! feed_latest "$FEED_BASE"; then
    # A feed with no latest.json has no release to compare with. Bridge mode needs an OLD feed, so the very
    # first release of an empty feed is a separate, explicit choice: COWORK_FIRST_RELEASE=1 (the Jenkins job
    # sets it by itself only for a rehearsal, which writes nothing).
    if [ "${COWORK_FIRST_RELEASE:-0}" = 1 ]; then
      warn "first_release: $FEED_BASE/$PLATFORM_KEY/latest.json is not a usable feed; treating the feed as EMPTY because COWORK_FIRST_RELEASE=1. Before a real publish make sure it really is empty (a feed that exists but cannot be read would be overwritten)."
      ok "version gate: first release of this feed, tree $tree, nothing to compare"
      return 0
    fi
    die "feed_latest_missing: $FEED_BASE/$PLATFORM_KEY/latest.json is not a usable feed (an EMPTY feed needs COWORK_FIRST_RELEASE=1; a feed with earlier releases goes through bridge mode, §18)"
  fi
  case "$(semver_cmp "$tree" "$FEED_VERSION")" in
    eq) err "version_already_published: the feed already serves $tree"; exit 3 ;;
    lt) die "version_regression: tree $tree is older than the feed's $FEED_VERSION" ;;
  esac
  if [ "$(http_head "$FEED_BASE/$PLATFORM_KEY/releases/$tree.json")" = 200 ]; then
    err "version_already_published: releases/$tree.json exists on the feed"; exit 3
  fi
  pubid="$(ms_info pub "$CHANNEL_PUBKEY" | sed -n 1p)"
  [ "$FEED_KEYID" = "$pubid" ] \
    || die "bridge_required: the feed's latest.json is signed by key $FEED_KEYID, the channel key is $pubid (machines on that feed trust the old key; run bridge mode)"
  ok "version gate: tree $tree > feed $FEED_VERSION, no release record, key id $pubid"
}

# --bridge-from: read what the OLD feed's last release was built with (§18).
bridge_load() { # <commit>
  local c="$1" ch conf parts
  [ -n "$c" ] || die "bridge_from_missing: bridge mode needs COWORK_BRIDGE_FROM (the commit of the last release on the old feed)"
  { git -C "$REPO_ROOT" rev-parse --verify -q "$c^{commit}" >/dev/null \
      && git -C "$REPO_ROOT" merge-base --is-ancestor "$c" HEAD; } \
    || die "bridge_from_invalid: '$c' is not a commit that is an ancestor of HEAD"
  ch="$(git -C "$REPO_ROOT" show "$c:apps/cowork/release-channels/$CHANNEL.json")" \
    || die "bridge_from_invalid: $c has no release channel file for $CHANNEL"
  conf="$(git -C "$REPO_ROOT" show "$c:apps/cowork/src-tauri/tauri.conf.json")" \
    || die "bridge_from_invalid: $c has no tauri.conf.json"
  OLD_ENDPOINT="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("updater_endpoint") or "")' "$ch")"
  OLD_PUBKEY="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("updater_pubkey") or "")' "$ch")"
  OLD_VERSION="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["version"])' "$conf")"
  [ -n "$OLD_PUBKEY" ] || die "bridge_from_invalid: $c has no updater key for $CHANNEL"
  parts="$(endpoint_parts "$OLD_ENDPOINT")" || die "bridge_from_invalid: $c has an unusable updater_endpoint"
  OLD_FEED_BASE="$(sed -n 1p <<<"$parts")"; OLD_PREFIX="$(sed -n 2p <<<"$parts")"
  OLD_KEYID="$(ms_info pub "$OLD_PUBKEY" | sed -n 1p)"
}

# Bridge gate (spec §18): public HTTP + git only.
gate_bridge() {
  local tree="$1" newid
  newid="$(ms_info pub "$CHANNEL_PUBKEY" | sed -n 1p)"
  [ "$OLD_KEYID" != "$newid" ] \
    || die "bridge_key_unchanged: $BRIDGE_FROM has the channel's current key $newid; there is no rotation, use the normal mode"
  [ "$OLD_PREFIX" != "$PREFIX" ] \
    || die "bridge_target_not_old_feed: the old and the new endpoint share the bucket prefix $PREFIX/; one feed cannot carry two keys"
  if [ "$(http_head "$OLD_FEED_BASE/$PLATFORM_KEY/releases/$tree.json")" = 200 ]; then
    die "bridge_already_done: the old feed already has releases/$tree.json"
  fi
  feed_latest "$OLD_FEED_BASE" \
    || die "bridge_target_not_old_feed: $OLD_FEED_BASE/$PLATFORM_KEY/latest.json is not a usable feed"
  case "$(semver_cmp "$tree" "$FEED_VERSION")" in
    eq) die "bridge_already_done: the old feed already serves $tree" ;;
    lt) die "version_regression: tree $tree is older than the old feed's $FEED_VERSION" ;;
  esac
  { [ "$FEED_VERSION" = "$OLD_VERSION" ] && [ "$FEED_KEYID" = "$OLD_KEYID" ]; } \
    || die "bridge_target_not_old_feed: the old feed serves $FEED_VERSION signed by $FEED_KEYID; $BRIDGE_FROM is $OLD_VERSION signed by $OLD_KEYID"
  if feed_latest "$FEED_BASE" && [ "$(semver_cmp "$FEED_VERSION" "$tree")" != "lt" ]; then
    die "bridge_already_done: the new feed already serves $FEED_VERSION (>= $tree)"
  fi
  ok "bridge gate: old feed $OLD_VERSION (key $OLD_KEYID) -> $tree; new feed (key $newid) not seeded yet"
}

run_gate() { # <tree-version>
  if [ "$BRIDGE_SET" = 1 ]; then bridge_load "$BRIDGE_FROM"; gate_bridge "$1"; else gate_normal "$1"; fi
}

# ── --build-only (stage 3, the shared Mac) ──
preflight_build() {
  [ "$(uname -s)" = "Darwin" ] || die "this mode builds the macOS bundle; run it on macOS"
  [ "$(uname -m)" = "arm64" ] || die "expected Apple Silicon (arm64) for the darwin-aarch64 feed, got $(uname -m)"
  for bin in python3 tar ditto npm npx; do
    command -v "$bin" >/dev/null 2>&1 || die "missing required tool: $bin"
  done
  case "$(node -v 2>/dev/null)" in v24.*) : ;; *) die "toolchain_node: Node 24.x is required, found '$(node -v 2>/dev/null || echo none)'" ;; esac
  python3 -c '
import re, subprocess, sys
try:
    v = re.search(r"(\d+)\.(\d+)", subprocess.check_output(["rustc", "--version"], text=True)).groups()
except Exception:
    sys.exit(1)
sys.exit(0 if tuple(map(int, v)) >= (1, 90) else 1)' || die "toolchain_rust: rustc >= 1.90 (the crate's rust-version) is required"
  xcode-select -p >/dev/null 2>&1 || die "toolchain_xcode: Xcode Command Line Tools are not installed"
}

# What Apple says about the built .app (values defined by cowork-macos-signing).
detect_apple_signature() { # <.app> -> notarized|developer-id|development|adhoc
  local info; info="$(codesign -dvv "$1" 2>&1 || true)"
  case "$info" in
    *"Authority=Developer ID Application"*)
      if xcrun stapler validate "$1" >/dev/null 2>&1; then echo notarized; else echo developer-id; fi ;;
    *"Authority=Apple Development"*) echo development ;;
    *) echo adhoc ;;
  esac
}

build_only() {
  [ -n "$OUT_DIR" ] || die "--build-only needs --out-dir"
  [ -z "${TAURI_SIGNING_PRIVATE_KEY:-}" ] \
    || die "channel_key_in_build_job: TAURI_SIGNING_PRIVATE_KEY is set; the build job never receives an updater key"
  preflight_build
  load_channel
  check_updater_prereqs
  TREE_VERSION="$(read_conf_version)"
  check_version >/dev/null || exit 1
  make_work_dir
  build_app
  resolve_artifacts
  local out_art="$OUT_DIR/rai-cowork-${TREE_VERSION}-aarch64.app.tar.gz" status inst_name=""
  mkdir -p "$OUT_DIR"
  cp "$ARTIFACT_PATH" "$out_art"
  rm -f "$SIG_PATH"      # signed by the throwaway key: meaningless, never shipped
  if [ -n "$INSTALLER_PATH" ]; then inst_name="$(basename "$INSTALLER_KEY")"; cp "$INSTALLER_PATH" "$OUT_DIR/$inst_name"; fi
  status="$(detect_apple_signature "$APP_PATH")"
  python3 - "$out_art" "$OUT_DIR/$inst_name" "$CHANNEL" "$TREE_VERSION" \
    "$(git -C "$REPO_ROOT" rev-parse HEAD)" "$status" "$inst_name" <<'PY'
import hashlib, json, os, sys
art, inst, channel, version, commit, status, inst_name = sys.argv[1:8]
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()
m = {"artifact": os.path.basename(art), "version": version, "channel": channel, "sha256": sha(art),
     "commit": commit, "target": "darwin-aarch64", "apple_signature": {"status": status}}
if inst_name:
    m["installer"] = {"name": inst_name, "sha256": sha(inst)}
with open(art + ".manifest.json", "w") as f:
    json.dump(m, f, indent=2); f.write("\n")
PY
  ok "built $(basename "$out_art") (apple_signature: $status) + manifest → $OUT_DIR"
}

# ── --macos-artifact (stage 4, Linux, holds the keys) ──
# Manifest <-> bytes (spec §5 step 2). Prints the installer path, or an empty line.
check_macos_manifest() { # <artifact>
  python3 - "$1" "$1.manifest.json" "$CHANNEL" "$TREE_VERSION" "$(git -C "$REPO_ROOT" rev-parse HEAD)" <<'PY'
import hashlib, json, os, sys
art, mpath, channel, version, commit = sys.argv[1:6]
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()
if not os.path.isfile(mpath):
    sys.exit(f"artifact_manifest_missing: {mpath} (written by --build-only)")
try:
    m = json.load(open(mpath, encoding="utf-8"))
    for k in ("artifact", "version", "channel", "sha256", "commit", "target"):
        if not isinstance(m.get(k), str) or not m[k]:
            raise ValueError(f"field {k!r} missing")
    status = m["apple_signature"]["status"]
except (OSError, ValueError, KeyError, TypeError) as e:
    sys.exit(f"artifact_manifest_invalid: {e}")
if m["artifact"] != os.path.basename(art) or m["target"] != "darwin-aarch64":
    sys.exit(f"artifact_manifest_invalid: manifest is for {m['artifact']!r}/{m['target']!r}")
if sha(art) != m["sha256"].lower():
    sys.exit("artifact_sha256_mismatch: the file is not the one --build-only described")
if m["channel"] != channel:
    sys.exit(f"artifact_channel_mismatch: built for {m['channel']!r}, publishing to {channel!r} (the channel is compiled into the app)")
if m["version"] != version:
    sys.exit(f"artifact_version_mismatch: artifact is {m['version']}, this tree is {version}")
if m["commit"] != commit:
    sys.exit(f"artifact_commit_mismatch: artifact was built at {m['commit']}, this checkout is {commit}")
if status not in ("notarized", "developer-id"):
    sys.exit(f"apple_signature_required: channel {channel} ships only Developer ID builds; the artifact is '{status}'")
inst = m.get("installer")
if inst:
    name = inst.get("name") if isinstance(inst, dict) else None
    path = os.path.join(os.path.dirname(art), name) if isinstance(name, str) and name == os.path.basename(name) else ""
    if not path or not os.path.isfile(path):
        sys.exit(f"artifact_missing: installer {name!r} listed in the manifest is not next to the artifact")
    if sha(path) != str(inst.get("sha256", "")).lower():
        sys.exit("artifact_sha256_mismatch: the installer is not the one --build-only described")
    print(path)
else:
    print("")
PY
}

macos_artifact() {
  local art="$MAC_ARTIFACT" inst
  [ "$CHANNEL" != "local" ] || die "release_channel_invalid: --macos-artifact publishes ci/uat/prod feeds, not the local one"
  [ -f "$art" ] || die "artifact_missing: $art"
  art="$(cd "$(dirname "$art")" && pwd)/$(basename "$art")"
  [ -n "$OUT_DIR" ] || die "--macos-artifact needs --out-dir"
  load_channel
  check_updater_prereqs
  TREE_VERSION="$(read_conf_version)"
  check_version >/dev/null || exit 1
  run_gate "$TREE_VERSION"                       # no secret has been read yet
  inst="$(check_macos_manifest "$art")" || die "macOS artifact refused (see above)"
  ARTIFACT_PATH="$art"; ARTIFACT_KEY="rai-cowork-${TREE_VERSION}-aarch64.app.tar.gz"
  INSTALLER_PATH="$inst"; INSTALLER_KEY=""
  [ -z "$inst" ] || INSTALLER_KEY="rai-cowork-${TREE_VERSION}-aarch64.dmg"
  ok "manifest matches the bytes: $(basename "$art") v$TREE_VERSION, channel $CHANNEL, commit $(git -C "$REPO_ROOT" rev-parse --short HEAD)"
  if [ "$VERIFY_ONLY" = 1 ]; then
    stage_feed "" "$PREFIX"
    say "--verify-only: no key read, nothing signed"
    return 0
  fi
  sign_and_stage_release
}

# The signing half shared by --macos-artifact and --windows-release-artifact: ARTIFACT_PATH/KEY and
# INSTALLER_PATH/KEY are set, the gate and the manifest check have passed, no key has been read yet.
sign_and_stage_release() {
  local key_old sig_new sig_old="" mf_new mf_old newid
  assert_windows_tools
  command -v minisign >/dev/null 2>&1 || die "missing required tool: minisign"
  load_signing_key
  make_work_dir
  cp "$ARTIFACT_PATH" "$WORK_DIR/$ARTIFACT_KEY"
  newid="$(ms_info pub "$CHANNEL_PUBKEY" | sed -n 1p)"
  if [ "$BRIDGE_SET" = 1 ]; then
    # Old key first: a forged bridge (signed with the new key) must stop here.
    key_old="${COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY:-}"
    [ -n "$key_old" ] || die "bridge_previous_key_missing: COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY is not provided"
    tauri_sign "$WORK_DIR/$ARTIFACT_KEY" "$key_old" "${COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY_PASSWORD:-}"
    sig_old="$WORK_DIR/old.sig"; mv "$WORK_DIR/$ARTIFACT_KEY.sig" "$sig_old"
    { sig_key_matches "$OLD_PUBKEY" "$(cat "$sig_old")" \
        && verify_sig_independent "$OLD_PUBKEY" "$(cat "$sig_old")" "$WORK_DIR/$ARTIFACT_KEY" "$TREE_VERSION"; } \
      || die "bridge_previous_key_mismatch: the signature for the old feed is not valid under the old channel key $OLD_KEYID (machines on the old version would refuse it)"
    ok "old-feed signature: key $OLD_KEYID, verified independently"
  fi
  tauri_sign "$WORK_DIR/$ARTIFACT_KEY" "$TAURI_SIGNING_PRIVATE_KEY" "$TAURI_SIGNING_PRIVATE_KEY_PASSWORD"
  sig_new="$WORK_DIR/new.sig"; mv "$WORK_DIR/$ARTIFACT_KEY.sig" "$sig_new"
  sig_key_matches "$CHANNEL_PUBKEY" "$(cat "$sig_new")" \
    || die "updater_key_mismatch: the signature was not made with the $CHANNEL channel key $newid"
  verify_sig_independent "$CHANNEL_PUBKEY" "$(cat "$sig_new")" "$WORK_DIR/$ARTIFACT_KEY" "$TREE_VERSION" \
    || die "signature_verify_failed: minisign -V rejected the signature (or its version) under the channel key $newid"
  ok "signature: key $newid, verified independently (minisign -V, version $TREE_VERSION)"

  MANIFEST_COMMIT="$(git -C "$REPO_ROOT" rev-parse HEAD)"; STAGE_RELEASE_RECORD=1
  mf_new="$WORK_DIR/latest.new.json"
  build_manifest "$TREE_VERSION" "$sig_new" "$ARTIFACT_KEY" "$NOTES" "$mf_new"
  if [ "$BRIDGE_SET" = 1 ]; then
    mf_old="$WORK_DIR/latest.old.json"
    FEED_BASE="$OLD_FEED_BASE" build_manifest "$TREE_VERSION" "$sig_old" "$ARTIFACT_KEY" "$NOTES" "$mf_old"
    stage_feed "$mf_old" "$OLD_PREFIX"
  fi
  stage_feed "$mf_new" "$PREFIX"
  [ "$BRIDGE_SET" = 0 ] || say "bridge: upload the NEW feed ($PREFIX/) first, then the old one ($OLD_PREFIX/)"
}

# ── --windows-release-artifact (Jenkins job Windows-cowork-release-ci, stage 4) ──
# The manifest is cowork-windows-build.sh's statement about THESE bytes. load_windows_artifact checks
# name, target, channel, version, sha256 and the PE certificate table; here the commit must be this
# checkout and Authenticode must be Valid on every channel (the pipeline never ships an unsigned installer).
windows_release_artifact() {
  local art="$WIN_REL_ARTIFACT"
  [ "$CHANNEL" != "local" ] || die "release_channel_invalid: --windows-release-artifact publishes ci/uat/prod feeds, not the local one"
  [ -n "$OUT_DIR" ] || die "--windows-release-artifact needs --out-dir"
  [ -f "$art" ] || die "windows_artifact_missing: $art"
  WIN_ARTIFACT="$(cd "$(dirname "$art")" && pwd)/$(basename "$art")"
  PLATFORM_KEY="windows-x86_64"
  load_channel
  check_updater_prereqs
  TREE_VERSION="$(read_conf_version)"
  check_version >/dev/null || exit 1
  [ "$(basename "$WIN_ARTIFACT")" = "rai-cowork-${TREE_VERSION}-x64-setup.exe" ] \
    || die "windows_artifact_invalid: expected rai-cowork-${TREE_VERSION}-x64-setup.exe (written by cowork-windows-build.sh), got $(basename "$WIN_ARTIFACT")"
  run_gate "$TREE_VERSION"                       # no secret has been read yet
  load_windows_artifact
  python3 - "$WIN_ARTIFACT.manifest.json" "$(git -C "$REPO_ROOT" rev-parse HEAD)" <<'PY' || die "Windows artifact refused (see above)"
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8-sig"))
if m.get("commit") != sys.argv[2]:
    sys.exit(f"artifact_commit_mismatch: artifact was built at {m.get('commit')!r}, this checkout is {sys.argv[2]}")
status = (m.get("authenticode") or {}).get("status")
if status != "Valid":
    sys.exit(f"authenticode_required: the release pipeline ships only Authenticode-signed installers; the artifact is {status!r}")
PY
  ARTIFACT_PATH="$WIN_ARTIFACT"; ARTIFACT_KEY="$(basename "$WIN_ARTIFACT")"
  INSTALLER_PATH="$WIN_ARTIFACT"; INSTALLER_KEY="$ARTIFACT_KEY"   # the setup.exe is both (see INSTALLER FIELDS)
  ok "manifest matches the bytes: $ARTIFACT_KEY v$TREE_VERSION, channel $CHANNEL, Authenticode Valid, commit $(git -C "$REPO_ROOT" rev-parse --short HEAD)"
  if [ "$VERIFY_ONLY" = 1 ]; then
    stage_feed "" "$PREFIX"
    say "--verify-only: no key read, nothing signed"
    return 0
  fi
  sign_and_stage_release
}

# ── --verify-feed (stage 5 smoke, and the drill) ──
smoke_fail() { rm -rf "${SMOKE_DIR:-}"; die "feed_smoke_failed:$1: $2"; }

smoke_feed() { # <version> <feed-base> <pubkey-b64> <prefix>
  local want="$1" base="$2" pub="$3" prefix="$4" d meta ctype info sig url dl_url dl_sha got have
  SMOKE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/cowork-smoke.XXXXXX")"; d="$SMOKE_DIR"
  meta="$(http_get "$base/$PLATFORM_KEY/latest.json" "$d/latest.json")"
  ctype="${meta#* }"
  [ "${meta%% *}" = 200 ] || smoke_fail latest "GET $base/$PLATFORM_KEY/latest.json returned HTTP ${meta%% *}"
  case "$ctype" in application/json*) : ;; *) smoke_fail latest "content-type is '$ctype', expected application/json" ;; esac
  info="$(python3 - "$d/latest.json" "$PLATFORM_KEY" <<'PY'
import json, sys
m = json.load(open(sys.argv[1])); e = m["platforms"][sys.argv[2]]
print(m["version"]); print(e["signature"]); print(e["url"]); print(e.get("download_url", "")); print(e.get("sha256", ""))
PY
)" || smoke_fail latest "latest.json is not a feed for $PLATFORM_KEY"
  got="$(sed -n 1p <<<"$info")"; sig="$(sed -n 2p <<<"$info")"; url="$(sed -n 3p <<<"$info")"
  dl_url="$(sed -n 4p <<<"$info")"; dl_sha="$(sed -n 5p <<<"$info")"
  [ "$got" = "$want" ] || smoke_fail latest "the feed advertises $got, expected $want"
  if [ -n "$OUT_DIR" ] && [ -f "$OUT_DIR/$prefix/$PLATFORM_KEY/latest.json" ]; then
    cmp -s "$d/latest.json" "$OUT_DIR/$prefix/$PLATFORM_KEY/latest.json" \
      || smoke_fail latest "the feed's latest.json is not the one staged in $OUT_DIR"
  fi
  case "$url" in "$base"/*) : ;; *) smoke_fail artifact "url $url is outside the feed $base" ;; esac
  [ "$(http_get "$url" "$d/artifact" | cut -d' ' -f1)" = 200 ] || smoke_fail artifact "GET $url did not return 200"
  if [ -n "$dl_url" ]; then
    case "$dl_url" in "$base"/*) : ;; *) smoke_fail installer "download_url $dl_url is outside the feed $base" ;; esac
    [ "$(http_get "$dl_url" "$d/installer" | cut -d' ' -f1)" = 200 ] || smoke_fail installer "GET $dl_url did not return 200"
    have="$(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$d/installer")"
    [ "$have" = "$dl_sha" ] || smoke_fail installer "SHA-256 of $dl_url differs from the feed's sha256"
  fi
  verify_sig_independent "$pub" "$sig" "$d/artifact" "$want" \
    || smoke_fail signature "minisign -V rejected the artifact served at $url under the key this feed's machines trust"
  [ "$(curl_feed -X PUT --data-binary x -o /dev/null -w '%{http_code}' "$base/$PLATFORM_KEY/latest.json" 2>/dev/null || true)" = 403 ] \
    || smoke_fail readonly "PUT through the feed did not return 403 (read-only guarantee broken)"
  ok "feed smoke $base: $want, key $(ms_info pub "$pub" | sed -n 1p), artifact/installer/signature verified, PUT -> 403"
  rm -rf "$SMOKE_DIR"
}

verify_feed_mode() {
  command -v minisign >/dev/null 2>&1 || die "missing required tool: minisign"
  load_channel
  smoke_feed "$VERIFY_FEED_V" "$FEED_BASE" "$CHANNEL_PUBKEY" "$PREFIX"
  if [ "$BRIDGE_SET" = 1 ]; then
    bridge_load "$BRIDGE_FROM"
    smoke_feed "$VERIFY_FEED_V" "$OLD_FEED_BASE" "$OLD_PUBKEY" "$OLD_PREFIX"
  fi
}

run_mode() {
  case "$MODE" in
    check-version) check_version ;;
    print-feed-prefix) load_channel >/dev/null; echo "$PREFIX" ;;
    bump-only) assert_repo; bump_only "$BUMP_ONLY" ;;
    version-gate) load_channel; TREE_VERSION="$(read_conf_version)"; check_version >/dev/null || exit 1; run_gate "$TREE_VERSION" ;;
    build-only) assert_repo; build_only ;;
    macos-artifact) assert_repo; macos_artifact ;;
    windows-release-artifact) assert_repo; windows_release_artifact ;;
    verify-feed) verify_feed_mode ;;
  esac
}

# ─── main ─────────────────────────────────────────────────────────────────────

MODE_REQ=""
while [ $# -gt 0 ]; do
  case "$1" in
    --channel) CHANNEL="${2:-}"; shift 2 ;;
    --version) NEW_VERSION="${2:-}"; shift 2 ;;
    --bump)    BUMP_PART="${2:-}"; shift 2 ;;
    --notes)   NOTES="${2:-}"; shift 2 ;;
    --install) DO_INSTALL=1; shift ;;
    --no-build) DO_BUILD=0; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --windows-artifact) WIN_ARTIFACT="${2:-}"; shift 2 ;;
    --out-dir) OUT_DIR="${2:-}"; shift 2 ;;
    --check-version) MODE_REQ="$MODE_REQ check-version"; shift ;;
    --print-feed-prefix) MODE_REQ="$MODE_REQ print-feed-prefix"; shift ;;
    --version-gate) MODE_REQ="$MODE_REQ version-gate"; shift ;;
    --build-only) MODE_REQ="$MODE_REQ build-only"; BUILD_ONLY=1; shift ;;
    --bump-only) MODE_REQ="$MODE_REQ bump-only"; BUMP_ONLY="${2:-}"; shift 2 ;;
    --macos-artifact) MODE_REQ="$MODE_REQ macos-artifact"; MAC_ARTIFACT="${2:-}"; shift 2 ;;
    --verify-feed) MODE_REQ="$MODE_REQ verify-feed"; VERIFY_FEED_V="${2:-}"; shift 2 ;;
    --windows-release-artifact) MODE_REQ="$MODE_REQ windows-release-artifact"; WIN_REL_ARTIFACT="${2:-}"; shift 2 ;;
    --target)
      case "${2:-}" in
        darwin-aarch64|windows-x86_64) PLATFORM_KEY="$2"; TARGET_SET=1 ;;
        *) die "--target must be darwin-aarch64 or windows-x86_64, got '${2:-}'" ;;
      esac
      shift 2 ;;
    --verify-only) VERIFY_ONLY=1; shift ;;
    --bridge-from) [ $# -ge 2 ] || die "--bridge-from needs a value"; BRIDGE_SET=1; BRIDGE_FROM="$2"; shift 2 ;;
    -h|--help) sed -n '2,/^set -euo pipefail/p' "${BASH_SOURCE[0]}" | sed -e '$d' -e 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown argument: $1 (try --help)" ;;
  esac
done
[ -n "$NEW_VERSION" ] && [ -n "$BUMP_PART" ] && die "use either --version or --bump, not both"
case "$CHANNEL" in
  local|ci|uat|prod) : ;;
  *) die "unknown channel '$CHANNEL' (expected local|ci|uat|prod)" ;;
esac

# Release-pipeline modes: one per run, none of them touches kubectl/MinIO.
if [ -n "$WIN_ARTIFACT" ]; then MODE_REQ="$MODE_REQ windows-artifact"; fi
# shellcheck disable=SC2086  # MODE_REQ is a space-separated list of mode names
set -- $MODE_REQ
[ $# -le 1 ] || die "use one mode at a time (got:$MODE_REQ)"
if [ $# -eq 1 ] && [ "$1" != "windows-artifact" ]; then
  MODE="$1"
  { [ "$VERIFY_ONLY" = 0 ] || [ "$MODE" = "macos-artifact" ] || [ "$MODE" = "windows-release-artifact" ]; } \
    || die "--verify-only belongs to --macos-artifact or --windows-release-artifact"
  { [ "$BRIDGE_SET" = 0 ] || [ "$MODE" = "macos-artifact" ] || [ "$MODE" = "windows-release-artifact" ] \
      || [ "$MODE" = "version-gate" ] || [ "$MODE" = "verify-feed" ]; } \
    || die "--bridge-from belongs to --macos-artifact, --windows-release-artifact, --version-gate or --verify-feed"
  { [ "$TARGET_SET" = 0 ] || [ "$MODE" = "version-gate" ] || [ "$MODE" = "verify-feed" ]; } \
    || die "--target belongs to --version-gate or --verify-feed"
  [ -z "$NEW_VERSION$BUMP_PART" ] || die "--version/--bump do not combine with --$MODE (use --bump-only)"
  run_mode
  exit 0
fi
[ "$VERIFY_ONLY" = 0 ] || die "--verify-only belongs to --macos-artifact or --windows-release-artifact"
[ "$BRIDGE_SET" = 0 ] || die "--bridge-from belongs to --macos-artifact, --windows-release-artifact, --version-gate or --verify-feed"
[ "$TARGET_SET" = 0 ] || die "--target belongs to --version-gate or --verify-feed"

if [ -n "$WIN_ARTIFACT" ]; then
  # The installer is already built (on Windows); anything that would rebuild,
  # re-version or install here would publish bytes the manifest does not describe.
  [ -z "$NEW_VERSION$BUMP_PART" ] || die "--windows-artifact publishes a built installer; --version/--bump do not apply"
  { [ "$DO_INSTALL" = 0 ] && [ "$DO_BUILD" = 1 ]; } || die "--windows-artifact does not take --install or --no-build"
  [ -f "$WIN_ARTIFACT" ] || die "windows_artifact_missing: $WIN_ARTIFACT"
  WIN_ARTIFACT="$(cd "$(dirname "$WIN_ARTIFACT")" && pwd)/$(basename "$WIN_ARTIFACT")"
  PLATFORM_KEY="windows-x86_64"
fi

assert_repo
assert_v3_target
# Refused BEFORE a long build (see CHANNELS in the header): the `local` feed lived on kind.
if [ "$CHANNEL" = "local" ] && [ "$DRY_RUN" = 0 ]; then
  die "channel local publishes to the removed kind cluster (agentos.test) and there is no dev-EKS Cowork channel yet (GitLab #1594) — use --dry-run [--out-dir DIR]"
fi
if [ -n "$WIN_ARTIFACT" ]; then assert_windows_tools; else assert_host; fi

CURRENT="$(read_conf_version)"
say "current version: $CURRENT"

if [ -n "$WIN_ARTIFACT" ]; then
  # Authenticode is checked first: uat/prod refuse an unsigned installer
  # whatever else is (not yet) configured for the channel.
  load_windows_artifact
  load_channel
  check_updater_prereqs
  load_signing_key
  sign_windows_artifact
  publish "$WIN_VERSION"
  say "Done — windows-x86_64 version $WIN_VERSION ($CHANNEL)"
  printf '     feed:     %s/%s/latest.json\n' "$FEED_BASE" "$PLATFORM_KEY"
  printf '     artifact: %s/%s\n' "$FEED_BASE" "$ARTIFACT_KEY"
  exit 0
fi

# Gate BEFORE mutating anything. If the app is not update-capable yet, or the
# signing key is missing, a `--bump` must not leave the tree carrying a version
# number for a release that was never built.
load_channel
check_updater_prereqs
load_signing_key

if [ -n "$BUMP_PART" ]; then
  NEW_VERSION="$(bump_semver "$CURRENT" "$BUMP_PART")"
fi
if [ -n "$NEW_VERSION" ] && [ "$NEW_VERSION" != "$CURRENT" ]; then
  write_version "$NEW_VERSION"
else
  NEW_VERSION="$CURRENT"
fi

# NOT `cond && build_app || warn`: with that form a FAILED build takes the `||`
# branch, the statement succeeds, `set -e` does not fire, and the script happily
# publishes the previous bundle under the new version number. Stale binary,
# new version string, no error — exactly the silent-wrong this must not do.
if [ "$DO_BUILD" = 1 ]; then
  build_app
else
  warn "--no-build: publishing whatever is in $BUNDLE_DIR"
fi
resolve_artifacts
publish "$NEW_VERSION"
if [ "$DO_INSTALL" = 1 ]; then
  install_app
fi

say "Done — version $NEW_VERSION"
printf '     feed:     %s/%s/latest.json\n' "$FEED_BASE" "$PLATFORM_KEY"
printf '     artifact: %s/%s\n' "$FEED_BASE" "$ARTIFACT_KEY"
