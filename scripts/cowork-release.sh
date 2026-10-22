#!/usr/bin/env bash
# Build, sign, and publish a RAI Cowork release to the local update feed.
#
# The release CHANNEL (apps/cowork/release-channels/<channel>.json, spec
# cowork-windows R-4) decides the feed URL and the updater public key; neither
# lives in tauri.conf.json any more. The feed is the Tauri v2 updater "static
# JSON file" contract, per platform, hosted for `local` on the kind cluster:
#   https://agentos.test:8443/cowork/updates/darwin-aarch64/latest.json ← manifest
#   https://agentos.test:8443/cowork/updates/latest.json   ← legacy manifest for
#                                   clients <= 0.1.17 (endpoint compiled in)
#   https://agentos.test:8443/cowork/updates/<artifact>     ← the .app.tar.gz
# Both objects live in MinIO (bucket `cowork-releases`, prefix `updates/`) and
# are served read-only by infra/k8s/local/cowork-updates.yaml. Artifacts belong
# in the object store, never on a node filesystem (rules §5.1).
#
# USAGE
#   ./scripts/cowork-release.sh                       # build current version, publish
#   ./scripts/cowork-release.sh --channel local       # the default; ci/uat/prod: see below
#   ./scripts/cowork-release.sh --bump patch          # 0.1.0 → 0.1.1, then publish
#   ./scripts/cowork-release.sh --version 0.3.0       # set an exact version
#   ./scripts/cowork-release.sh --notes "fix leave UC"
#   ./scripts/cowork-release.sh --install             # also install into /Applications
#   ./scripts/cowork-release.sh --no-build            # re-publish the bundle already built
#   ./scripts/cowork-release.sh --dry-run             # build + show, upload nothing
#
# CHANNELS: only `local` publishes from this machine (kind MinIO). ci/uat/prod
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

KCTX="${KUBE_CONTEXT:-kind-agentos}"
INFRA_NS="${INFRA_NAMESPACE:-agentos-infra}"
BUCKET="${COWORK_RELEASE_BUCKET:-cowork-releases}"
PREFIX="updates"
CHANNEL="local"
CHANNELS_DIR="$APP_DIR/release-channels"
PLATFORM_KEY="darwin-aarch64"   # the {{target}}-{{arch}} this script builds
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
  [ "$KCTX" = "kind-agentos" ] || die "kube context must be 'kind-agentos', got '$KCTX'"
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

read_product_name() {
  python3 -c '
import json,sys
with open(sys.argv[1]) as f: print(json.load(f)["productName"])
' "$CONF_FILE"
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

# Rewrites ONLY the version number, in place, in the three files that carry it.
# A JSON round-trip would reformat and reorder the whole file, so each edit is a
# single anchored substitution, and every file is read back and asserted after.
write_version() {
  local v="$1"
  python3 - "$v" "$PKG_FILE" "$CONF_FILE" "$CARGO_FILE" <<'PY'
import re, sys
new, pkg, conf, cargo = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
if not re.fullmatch(r"\d+\.\d+\.\d+", new):
    sys.exit(f"refusing to write non-semver version {new!r}")

def sub_once(path, pattern, repl):
    src = open(path).read()
    out, n = re.subn(pattern, repl, src, count=1)
    if n != 1:
        sys.exit(f"{path}: expected exactly 1 version line, matched {n}")
    open(path, "w").write(out)

# package.json / tauri.conf.json: the first `"version": "x.y.z"` is the package's.
for path in (pkg, conf):
    sub_once(path, r'"version"(\s*):(\s*)"\d+\.\d+\.\d+"', rf'"version"\1:\2"{new}"')
# Cargo.toml: the first bare `version = "x.y.z"` belongs to [package]; dependency
# versions are all inline tables or appear after it.
sub_once(cargo, r'(?m)^version(\s*)=(\s*)"\d+\.\d+\.\d+"', rf'version\1=\2"{new}"')
PY

  # Read back — a silently-missed edit would ship a feed whose version does not
  # match the binary the user installs.
  local got_conf got_pkg got_cargo
  got_conf="$(read_conf_version)"
  got_pkg="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$PKG_FILE")"
  got_cargo="$(grep -m1 -E '^version[[:space:]]*=' "$CARGO_FILE" | sed -E 's/.*"(.*)".*/\1/')"
  [ "$got_conf" = "$v" ]  || die "tauri.conf.json version is $got_conf, expected $v"
  [ "$got_pkg" = "$v" ]   || die "package.json version is $got_pkg, expected $v"
  [ "$got_cargo" = "$v" ] || die "Cargo.toml version is $got_cargo, expected $v"
  ok "version set to $v in tauri.conf.json, package.json, Cargo.toml"
}

# ─── release channel + updater prerequisites ─────────────────────────────────
#
# The channel file is the single source of the feed URL and the updater key
# (R-4). build.rs refuses the same defects at compile time; checking here as
# well stops a `--bump` from mutating the tree for a release that cannot build.
load_channel() {
  local out
  out="$(python3 - "$CHANNELS_DIR/$CHANNEL.json" "$CHANNEL" <<'PY'
import json, sys
path, name = sys.argv[1], sys.argv[2]
suffix = "/{{target}}-{{arch}}/latest.json"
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
print(endpoint[: -len(suffix)])
print(key)
PY
)" || die "release channel '$CHANNEL' refused (see above)"
  FEED_BASE="$(sed -n 1p <<<"$out")"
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
if "tauri-plugin-updater" not in open(cargo_path).read():
    bad.append('tauri-plugin-updater is not a dependency in src-tauri/Cargo.toml')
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
# Either way `tauri build --config` gets the channel's public key, and the CLI
# refuses a private key that does not match it.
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

# ─── build ────────────────────────────────────────────────────────────────────

build_app() {
  # Prefer the stable local identity "RAI Cowork Local Signing" (self-signed,
  # created once in the login keychain). Ad-hoc (`-`) gives every build a new
  # cdhash, and macOS keychain ACLs trust the designated requirement — so with
  # ad-hoc each update re-asked for the keychain password. A fixed certificate
  # keeps "Always Allow" valid across updates. Falls back to `-` when absent.
  if [ -z "${APPLE_SIGNING_IDENTITY:-}" ] && \
     security find-identity -p codesigning 2>/dev/null | grep -q '"RAI Cowork Local Signing"'; then
    APPLE_SIGNING_IDENTITY="RAI Cowork Local Signing"
  fi
  export APPLE_SIGNING_IDENTITY="${APPLE_SIGNING_IDENTITY:--}"
  say "Building RAI Cowork (release, signed with: $APPLE_SIGNING_IDENTITY)"
  [ -d "$APP_DIR/node_modules" ] || (cd "$APP_DIR" && npm install --no-audit --no-fund)
  # The channel's public key goes in through --config (tauri.conf.json carries
  # none): the CLI then refuses a signing key that does not match the channel.
  local overlay rc=0
  overlay="$(mktemp -t cowork-channel)"
  python3 -c 'import json,sys; json.dump({"plugins":{"updater":{"pubkey":sys.argv[1]}}}, open(sys.argv[2],"w"))' \
    "$CHANNEL_PUBKEY" "$overlay"
  (cd "$APP_DIR" && COWORK_RELEASE_CHANNEL="$CHANNEL" npx tauri build --config "$overlay") || rc=$?
  rm -f "$overlay"
  [ "$rc" = 0 ] || die "tauri build failed (exit $rc) for channel $CHANNEL"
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
  [ -f "$ARTIFACT_PATH" ] || die "updater bundle not found: $ARTIFACT_PATH (run without --no-build)"
  [ -f "$SIG_PATH" ] || die "signature not found: $SIG_PATH — was TAURI_SIGNING_PRIVATE_KEY set during the build?"
  [ -s "$SIG_PATH" ] || die "signature file is empty: $SIG_PATH"
  # Object keys are English ASCII lowercase kebab-case (rules §13.1); the
  # product name has a space, so it is never used as a key.
  ARTIFACT_KEY="rai-cowork-${version}-aarch64.app.tar.gz"
  ok "artifact: $(basename "$ARTIFACT_PATH") ($(du -h "$ARTIFACT_PATH" | cut -f1)) → $ARTIFACT_KEY"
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
  python3 - "$version" "$sig_path" "$FEED_BASE/$key" "$notes" "$out" <<'PY'
import datetime, json, sys
version, sig_path, url, notes, out = sys.argv[1:6]
signature = open(sig_path).read().strip()
if not signature:
    sys.exit("signature file is empty — refusing to publish an unverifiable update")
manifest = {
    "version": version,
    "notes": notes or f"RAI Cowork {version}",
    # RFC 3339, which is what the contract requires for pub_date.
    "pub_date": datetime.datetime.now(datetime.timezone.utc)
                  .replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    # Only the platform we actually built: Tauri validates every entry in this
    # object before it even looks at `version`.
    "platforms": {"darwin-aarch64": {"signature": signature, "url": url}},  # = PLATFORM_KEY
}
with open(out, "w") as f:
    json.dump(manifest, f, indent=2)
    f.write("\n")
PY
}

publish() {
  local version="$1"
  local pod; pod="$(minio_pod)"
  [ -n "$pod" ] || die "MinIO pod not found in ns $INFRA_NS (context $KCTX)"
  say "MinIO pod: $pod"
  ensure_bucket "$pod"

  local manifest; manifest="$(mktemp -t cowork-latest)"
  # shellcheck disable=SC2064  # expand now: $manifest must be captured at trap time
  trap "rm -f '$manifest'" EXIT
  build_manifest "$version" "$SIG_PATH" "$ARTIFACT_KEY" "$NOTES" "$manifest"

  if [ "$DRY_RUN" = 1 ]; then
    warn "--dry-run: nothing uploaded. $PLATFORM_KEY/latest.json would be:"
    sed 's/^/     /' "$manifest"
    return 0
  fi
  [ "$CHANNEL" = "local" ] \
    || die "channel $CHANNEL: only the release pipeline writes that feed (OQ-3, D-1); use --dry-run here"

  # ORDER MATTERS: bundle first, manifests last (see the header). The legacy
  # manifest is written last of all and only for local: clients <= 0.1.17 poll
  # it with the endpoint compiled into them.
  say "Uploading artifact, then the manifests"
  upload_object "$pod" "$ARTIFACT_PATH" "$ARTIFACT_KEY" "application/gzip"
  upload_object "$pod" "$manifest" "$PLATFORM_KEY/latest.json" "application/json"
  upload_object "$pod" "$manifest" "latest.json" "application/json"
  verify_feed "$version" "$PLATFORM_KEY/latest.json"
  verify_feed "$version" "latest.json"
}

# The release is not done until the feed actually serves it through the ingress.
verify_feed() {
  local want="$1" path="$2" tmp meta code ctype got
  tmp="$(mktemp -t cowork-feed)"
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

  code="$(curl -sk --resolve "$FEED_RESOLVE" -o /dev/null -w '%{http_code}' "$FEED_BASE/$ARTIFACT_KEY")"
  [ "$code" = "200" ] || die "artifact not reachable: HTTP $code at $FEED_BASE/$ARTIFACT_KEY"
  ok "artifact reachable (HTTP 200)"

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

# ─── main ─────────────────────────────────────────────────────────────────────

while [ $# -gt 0 ]; do
  case "$1" in
    --channel) CHANNEL="${2:-}"; shift 2 ;;
    --version) NEW_VERSION="${2:-}"; shift 2 ;;
    --bump)    BUMP_PART="${2:-}"; shift 2 ;;
    --notes)   NOTES="${2:-}"; shift 2 ;;
    --install) DO_INSTALL=1; shift ;;
    --no-build) DO_BUILD=0; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) sed -n '1,57p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown argument: $1 (try --help)" ;;
  esac
done
[ -n "$NEW_VERSION" ] && [ -n "$BUMP_PART" ] && die "use either --version or --bump, not both"
case "$CHANNEL" in
  local|ci|uat|prod) : ;;
  *) die "unknown channel '$CHANNEL' (expected local|ci|uat|prod)" ;;
esac

assert_repo
assert_v3_target
assert_host

CURRENT="$(read_conf_version)"
say "current version: $CURRENT"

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
