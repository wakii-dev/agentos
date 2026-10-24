#!/usr/bin/env bash
# RAI Cowork — Windows verification lane, driven from the Mac (L0–L10).
#
# Spec docs/specs/cowork-windows.html R-7, §Design 9 (T-13). Pushes
# scripts/cowork/win-verify.ps1 (and, if it is a Mac file, the installer under
# test) to the Windows machine over the same SSH wrapper as win-remote.sh, runs
# it, and prints one line per step: PASS / FAIL / HUMAN / BLOCKED. L7 (update
# feed precondition) is checked from here. Exit 0 only when no step FAILed.
#
# USAGE
#   scripts/cowork/win-verify.sh --channel <local|ci|uat|prod> --installer <path>
#       [--steps L0,L1,L2,L2b,L2c,L3,L4,R6,L5,L6,L7,L8,L9,L10]
#       [--extension-dir <Windows path of the unpacked extension dist>]   (L3c)
#       [--source-dir <Windows path of a pushed tree>] [--sandbox-ingress <MacIP>:8443]  (L9)
#
#   --extension-dir  omitted => the lane builds the extension of THIS checkout's
#                HEAD (git archive of apps/cowork-extension, npm ci + build on
#                Windows) into <lane>\extension-dist. Either way L3c FAILs with
#                extension_version_mismatch unless the dist's build-id.txt is
#                HEAD's short sha (TD-1161: a stale dist measured old code).
#
#   --installer  a file on the Mac (pushed, with its .manifest.json if present)
#                or a Windows path (C:\...) already on the machine. Its
#                <installer>.manifest.json must name the same channel.
#
# ENV
#   COWORK_WIN_SSH  REQUIRED. Executable that runs its single argument as a
#                   PowerShell command on the Windows machine (see win-remote.sh).
#   COWORK_WIN_LANE remote lane dir (default C:\build\agentos-cowork\lane);
#                   removed by L10. Never inside the Mutagen-synced tree
#                   C:\Users\<u>\OneDrive*\Documents\workspaces (spec R-14):
#                   refused here (mutagen_tree_refused), and win-verify.ps1
#                   refuses --source-dir there too.
#
# Facts about the channel (extension IDs, store IDs, core URL, updater feed)
# come from apps/cowork/release-channels/<channel>.json — never repeated here.
set -euo pipefail

die() { echo "win-verify: $*" >&2; exit 2; }
ps_quote() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/''/g")"; }

[ -n "${COWORK_WIN_SSH:-}" ] || die "COWORK_WIN_SSH is not set (path to the SSH wrapper for the Windows machine)"
[ -x "$COWORK_WIN_SSH" ] || die "COWORK_WIN_SSH=$COWORK_WIN_SSH is not executable"
LANE="${COWORK_WIN_LANE:-C:\\build\\agentos-cowork\\lane}"
if printf '%s' "$LANE" | grep >/dev/null -Ei '^[A-Za-z]:\\Users\\[^\\]+\\OneDrive[^\\]*\\Documents\\workspaces(\\|$)'; then
  die "mutagen_tree_refused: COWORK_WIN_LANE='$LANE' is inside the Mutagen-synced tree; use C:\\build\\agentos-cowork\\lane"
fi
printf '%s' "$LANE" | grep >/dev/null -E '^[A-Za-z]:\\[A-Za-z0-9._-]+(\\[A-Za-z0-9._-]+)*$' \
  || die "COWORK_WIN_LANE='$LANE' must look like C:\\dir[\\sub] (no spaces/quotes)"
case "$LANE" in *..*) die "COWORK_WIN_LANE must not contain '..'" ;; esac

CHANNEL="" INSTALLER="" STEPS="L0,L1,L2,L2b,L2c,L3,L4,R6,L5,L6,L7,L8,L9,L10"
EXT_DIR="" SOURCE_DIR="" INGRESS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --channel) CHANNEL="${2:-}"; shift 2 ;;
    --installer) INSTALLER="${2:-}"; shift 2 ;;
    --steps) STEPS="${2:-}"; shift 2 ;;
    --extension-dir) EXT_DIR="${2:-}"; shift 2 ;;
    --source-dir) SOURCE_DIR="${2:-}"; shift 2 ;;
    --sandbox-ingress) INGRESS="${2:-}"; shift 2 ;;
    *) die "unknown argument '$1'" ;;
  esac
done
case "$CHANNEL" in local|ci|uat|prod) ;; *) die "--channel must be local|ci|uat|prod" ;; esac
printf '%s' "$STEPS" | grep >/dev/null -E '^(L[0-9]+[a-c]?|R6)(,(L[0-9]+[a-c]?|R6))*$' || die "--steps '$STEPS' is not a list like L1,L2"
for v in "$EXT_DIR" "$SOURCE_DIR"; do
  [ -z "$v" ] || printf '%s' "$v" | grep >/dev/null -E '^[A-Za-z]:\\[^"'"'"']*$' || die "Windows path expected, got '$v'"
done
[ -z "$INGRESS" ] || printf '%s' "$INGRESS" | grep >/dev/null -E '^[0-9.]+:[0-9]+$' || die "--sandbox-ingress must be IPv4:port"

ROOT="$(git rev-parse --show-toplevel)" || die "not inside a git work tree"
CHANNEL_JSON="$ROOT/apps/cowork/release-channels/$CHANNEL.json"
[ -f "$CHANNEL_JSON" ] || die "no channel file $CHANNEL_JSON"
# One reader for the channel facts; fails loud on a missing field.
read_channel() {
  python3 - "$1" "$2" <<'PY'
import json, sys
c = json.load(open(sys.argv[1]))
q = sys.argv[2]
if q == "ids":
    print(",".join(e["id"] for e in c["extension_ids"]))
elif q == "store_ids":
    print(",".join(e["id"] for e in c["extension_ids"] if e["source"] == "store"))
elif q == "core":
    print(c["core_base_url"])
elif q == "feed":
    print(c["updater_endpoint"].replace("{{target}}", "windows").replace("{{arch}}", "x86_64"))
elif q == "pubkey":
    print(c["updater_pubkey"] or "")
else:
    sys.exit("unknown query " + q)
PY
}
IDS="$(read_channel "$CHANNEL_JSON" ids)"
STORE_IDS="$(read_channel "$CHANNEL_JSON" store_ids)"
CORE="$(read_channel "$CHANNEL_JSON" core)"
LOCAL_CORE="$(read_channel "$ROOT/apps/cowork/release-channels/local.json" core)"
[ -n "$IDS" ] || die "channel $CHANNEL has no extension_ids"

WORK="$(mktemp -d "${TMPDIR:-/tmp}/win-verify.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
mkdir "$WORK/push"
cp "$ROOT/scripts/cowork/win-verify.ps1" "$WORK/push/"

# The extension the lane loads must be HEAD's (TD-1161): its build id is checked.
BUILD_ID="$(git -C "$ROOT" rev-parse --short=12 HEAD)" || die "cannot read HEAD"
if [ -z "$EXT_DIR" ] && printf '%s' ",$STEPS," | grep >/dev/null ',L3,'; then
  mkdir "$WORK/push/ext-src"
  git -C "$ROOT" archive --format=tar HEAD apps/cowork-extension | tar -xf - -C "$WORK/push/ext-src" \
    || die "could not export apps/cowork-extension at HEAD"
  [ -z "$(git -C "$ROOT" status --porcelain -- apps/cowork-extension)" ] \
    || echo "win-verify: note: uncommitted changes in apps/cowork-extension are NOT in the lane build (HEAD $BUILD_ID)" >&2
fi

REMOTE_INSTALLER=""
if [ -n "$INSTALLER" ]; then
  if [ -f "$INSTALLER" ]; then
    cp "$INSTALLER" "$WORK/push/setup.exe"
    [ ! -f "$INSTALLER.manifest.json" ] || cp "$INSTALLER.manifest.json" "$WORK/push/setup.exe.manifest.json"
    REMOTE_INSTALLER="$LANE\\setup.exe"
  else
    printf '%s' "$INSTALLER" | grep >/dev/null -E '^[A-Za-z]:\\[^"'"'"']*$' || die "--installer '$INSTALLER' is neither a Mac file nor a Windows path"
    REMOTE_INSTALLER="$INSTALLER"
  fi
fi

qlane="$(ps_quote "$LANE")"
"$COWORK_WIN_SSH" "\$ErrorActionPreference='Stop'; New-Item -ItemType Directory -Force -Path $qlane | Out-Null; foreach (\$f in 'setup.exe', 'setup.exe.manifest.json', 'ext-src', 'extension-dist') { \$p = Join-Path $qlane \$f; if (Test-Path -LiteralPath \$p) { Remove-Item -Recurse -Force -LiteralPath \$p } }; exit 0" </dev/null \
  || die "could not create $LANE on the Windows machine"
COPYFILE_DISABLE=1 tar -cf - -C "$WORK/push" . \
  | "$COWORK_WIN_SSH" "cmd /c \"tar -xf - -C $LANE\"" \
  || die "could not copy the lane files to $LANE"

# L7 is decided here; everything else runs on the machine.
REMOTE_STEPS="$(printf '%s' "$STEPS" | tr ',' '\n' | grep -vx 'L7' | paste -sd, - || true)"
OUT="$WORK/out.txt"
set +e
if [ -n "$REMOTE_STEPS" ]; then
  cmd="& powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $(ps_quote "$LANE\\win-verify.ps1")"
  cmd="$cmd -Channel $CHANNEL -Steps $(ps_quote "$REMOTE_STEPS") -ExtensionIds $(ps_quote "$IDS")"
  cmd="$cmd -CoreBaseUrl $(ps_quote "$CORE") -LocalBaseUrl $(ps_quote "$LOCAL_CORE") -LaneDir $qlane"
  [ -z "$STORE_IDS" ] || cmd="$cmd -StoreIds $(ps_quote "$STORE_IDS")"
  [ -z "$REMOTE_INSTALLER" ] || cmd="$cmd -Installer $(ps_quote "$REMOTE_INSTALLER")"
  cmd="$cmd -ExpectedBuildId $(ps_quote "$BUILD_ID")"
  if [ -n "$EXT_DIR" ]; then cmd="$cmd -ExtensionDir $(ps_quote "$EXT_DIR")"
  elif [ -d "$WORK/push/ext-src" ]; then cmd="$cmd -ExtensionSource $(ps_quote "$LANE\\ext-src\\apps\\cowork-extension")"; fi
  [ -z "$SOURCE_DIR" ] || cmd="$cmd -SourceDir $(ps_quote "$SOURCE_DIR")"
  [ -z "$INGRESS" ] || cmd="$cmd -SandboxIngress $(ps_quote "$INGRESS")"
  "$COWORK_WIN_SSH" "\$ProgressPreference='SilentlyContinue'; $cmd; exit \$LASTEXITCODE" </dev/null 2>&1 | tr -d '\r' >"$OUT"
  rc=${PIPESTATUS[0]}
else
  : >"$OUT"; rc=0
fi
set -e

if printf '%s' ",$STEPS," | grep >/dev/null ',L7,'; then
  feed="$(read_channel "$CHANNEL_JSON" feed)"
  pubkey="$(read_channel "$CHANNEL_JSON" pubkey)"
  got="$(curl -s -o /dev/null -m 20 -w '%{http_code} %{content_type}' "$feed" || echo "curl_failed")"
  echo "EVID L7 GET $feed (no credentials) -> $got; channel updater_pubkey=$([ -n "$pubkey" ] && echo set || echo null)" >>"$OUT"
  if [ -z "$pubkey" ]; then
    echo "STEP L7 BLOCKED updater not configured for $CHANNEL (D-3 key)" >>"$OUT"
  elif ! printf '%s' "$got" | grep >/dev/null 'application/json'; then
    echo "STEP L7 BLOCKED no release published on the feed yet (403/404 = empty bucket or feed not deployed, D-1): $got" >>"$OUT"
  else
    echo "STEP L7 HUMAN feed + key present: release N+1 through the pipeline, then rerun with the app installed" >>"$OUT"
  fi
fi

if printf '%s' ",$STEPS," | grep >/dev/null ',L10,'; then
  if "$COWORK_WIN_SSH" "if (Test-Path -LiteralPath $qlane) { Remove-Item -LiteralPath $qlane -Recurse -Force }; if (Test-Path -LiteralPath $qlane) { exit 1 }" </dev/null; then
    echo "EVID L10 lane dir $LANE removed" >>"$OUT"
  else
    echo "STEP L10 FAIL lane dir $LANE could not be removed" >>"$OUT"
  fi
fi

echo "== raw lane output ($CHANNEL) =="
cat "$OUT"
echo
echo "== steps =="
grep '^STEP ' "$OUT" | awk '{ id=$2; st=$3; $1=$2=$3=""; sub(/^ +/, ""); printf "%-5s %-8s %s\n", id, st, $0 }'

steps=$(grep -c '^STEP ' "$OUT" || true)
fails=$(grep -c '^STEP [^ ]* FAIL ' "$OUT" || true)
[ "$steps" -gt 0 ] || { echo "win-verify: no step reported (remote exit $rc)" >&2; exit 1; }
if [ "$fails" -gt 0 ]; then echo "win-verify: $fails step(s) FAILED" >&2; exit 1; fi
# A crash after the last STEP line leaves rc != 0 without a FAIL.
[ "$rc" = 0 ] || { echo "win-verify: lane script exited $rc without a FAIL step (crashed?)" >&2; exit 1; }
echo "win-verify: no FAIL ($steps steps)"
