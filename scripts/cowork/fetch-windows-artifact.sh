#!/usr/bin/env bash
# Hand the Windows build artifact to the release step (spec cowork-windows R-14, T-16).
#
# Pulls `<productName>_<version>_x64-setup.exe` and its `.manifest.json`
# (written by scripts/cowork/build-windows.ps1) from the Windows build machine
# into a stage dir OUTSIDE ~/Documents/workspaces — never through the
# Mutagen-synced folder — and proves the bytes arrived intact before
# scripts/cowork-release.sh --windows-artifact is allowed to see them:
#   sha256(staged file) == manifest.sha256 == Get-FileHash on the build machine
# plus manifest.channel == --channel and manifest.artifact == the file name.
# On success the LAST line of stdout is the staged installer path.
#
# USAGE
#   COWORK_WIN_SSH=<wrapper> scripts/cowork/fetch-windows-artifact.sh --channel <local|ci|uat|prod>
#       [--remote-dir C:\build\agentos-cowork\target\release\bundle\nsis]
#       [--stage-dir <dir>]   default ${XDG_CACHE_HOME:-$HOME/.cache}/agentos-cowork/artifacts/<channel>/<version>
#
# The version is this tree's apps/cowork/src-tauri/tauri.conf.json version:
# build and release run on the same commit (cowork-release.sh enforces it too).
# Transport = scripts/cowork/win-remote.sh --no-push --pull (base64 over the
# SSH channel, byte-exact; scp/sftp is not enabled on the build machine).
#
# Named failures (exit 1): artifact_missing, artifact_sha256_mismatch,
# artifact_channel_mismatch, artifact_manifest_invalid, stage_dir_in_workspace.
set -euo pipefail

die() { echo "fetch-windows-artifact: $*" >&2; exit 1; }

CHANNEL="" STAGE_DIR=""
REMOTE_DIR='C:\build\agentos-cowork\target\release\bundle\nsis'
while [ $# -gt 0 ]; do
  case "$1" in
    --channel) CHANNEL="${2:-}"; shift 2 ;;
    --remote-dir) REMOTE_DIR="${2:-}"; shift 2 ;;
    --stage-dir) STAGE_DIR="${2:-}"; shift 2 ;;
    -h|--help) sed -n '2,/^set -euo pipefail/p' "${BASH_SOURCE[0]}" | sed -e '$d' -e 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown argument '$1' (try --help)" ;;
  esac
done
case "$CHANNEL" in local|ci|uat|prod) ;; *) die "--channel must be local|ci|uat|prod" ;; esac
[ -n "${COWORK_WIN_SSH:-}" ] || die "COWORK_WIN_SSH is not set (path to the SSH wrapper for the Windows machine)"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
conf() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' \
  "$ROOT/apps/cowork/src-tauri/tauri.conf.json" "$1"; }
PRODUCT="$(conf productName)"
VERSION="$(conf version)"
ARTIFACT="${PRODUCT}_${VERSION}_x64-setup.exe"

STAGE_DIR="${STAGE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/agentos-cowork/artifacts/$CHANNEL/$VERSION}"
# Resolved through symlinks of the existing part, so a link into the
# workspace is refused like the workspace itself.
STAGE_ABS="$(python3 -c 'import os, sys; print(os.path.realpath(os.path.expanduser(sys.argv[1])))' "$STAGE_DIR")"
WS_ABS="$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$HOME/Documents/workspaces")"
case "$STAGE_ABS/" in
  "$WS_ABS"/*) die "stage_dir_in_workspace: $STAGE_DIR is under $HOME/Documents/workspaces (Mutagen-synced); stage outside it" ;;
esac
mkdir -p "$STAGE_ABS"
LOCAL="$STAGE_ABS/$ARTIFACT"
rm -f "$LOCAL" "$LOCAL.manifest.json" "$LOCAL.sig"

export COWORK_WIN_DIR="$REMOTE_DIR"   # win-remote.sh checks the format + the Mutagen tree
REMOTE="$REMOTE_DIR\\$ARTIFACT"
qremote="'${REMOTE//\'/\'\'}'"
# Get-FileHash runs in the same SSH call as the pull, before it.
remote_sha="$("$ROOT/scripts/cowork/win-remote.sh" --no-push --pull "$ARTIFACT" "$LOCAL" -- \
  "if (-not (Test-Path -LiteralPath $qremote)) { [Console]::Error.WriteLine('missing: ' + $qremote); exit 3 }; (Get-FileHash -LiteralPath $qremote -Algorithm SHA256).Hash.ToLowerInvariant()" \
  | tr -d '\r' | tail -n 1)" || die "artifact_missing: could not read $REMOTE on the build machine"
"$ROOT/scripts/cowork/win-remote.sh" --no-push --pull "$ARTIFACT.manifest.json" "$LOCAL.manifest.json" -- 'exit 0' >/dev/null \
  || die "artifact_missing: no $REMOTE.manifest.json (built by build-windows.ps1?)"

# A refused artifact is removed from the stage dir, so nothing downstream can pick it up.
python3 - "$LOCAL" "$LOCAL.manifest.json" "$CHANNEL" "$VERSION" "$remote_sha" <<'PY' \
  || { rm -f "$LOCAL" "$LOCAL.manifest.json"; exit 1; }
import hashlib, json, os, re, sys
exe, manifest_path, channel, version, remote = sys.argv[1:6]
def fail(code, msg):
    print(f"fetch-windows-artifact: {code}: {msg}", file=sys.stderr)
    sys.exit(1)
try:
    m = json.load(open(manifest_path, encoding="utf-8-sig"))
except (OSError, ValueError) as e:
    fail("artifact_manifest_invalid", str(e))
if m.get("artifact") != os.path.basename(exe):
    fail("artifact_manifest_invalid", f"manifest describes {m.get('artifact')!r}, not {os.path.basename(exe)!r}")
if m.get("version") != version:
    fail("artifact_manifest_invalid", f"manifest version {m.get('version')!r}, this tree is {version}")
if m.get("channel") != channel:
    fail("artifact_channel_mismatch", f"built for channel {m.get('channel')!r}, fetching for {channel!r}")
h = hashlib.sha256()
with open(exe, "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
local = h.hexdigest()
want = str(m.get("sha256") or "").lower()
if not re.fullmatch(r"[0-9a-f]{64}", remote):
    fail("artifact_sha256_mismatch", f"no SHA-256 from the build machine (got {remote!r})")
if not (local == want == remote):
    fail("artifact_sha256_mismatch", f"staged {local} / manifest {want or '-'} / build machine {remote}")
print(f"fetch-windows-artifact: sha256 {local} (staged == manifest == build machine), "
      f"channel {channel}, version {version}, authenticode {(m.get('authenticode') or {}).get('status')}",
      file=sys.stderr)
PY
echo "$LOCAL"
