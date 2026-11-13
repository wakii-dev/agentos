#!/usr/bin/env bash
# Run a command on the Windows build machine against the CURRENT working tree.
#
# Spec docs/specs/cowork-windows.html §Design 6 (T-6). Used by the Windows exit
# gates of every stage: push the work tree, run e.g. `cargo test` there, and
# optionally pull one output file back.
#
# USAGE
#   scripts/cowork/win-remote.sh [--no-push] [--subdir <path>]
#                                [--pull <remote-file> <local-file>]
#                                -- <PowerShell 5 command>
#
#   --no-push       reuse what is already in the remote dir (no wipe, no copy)
#   --subdir <p>    run the command in <remote dir>\<p> (e.g. apps/cowork/src-tauri)
#   --pull <r> <l>  after the command SUCCEEDS, copy remote file <r> (relative
#                   paths resolve against the remote dir) to local file <l>,
#                   byte-exact (base64 over the SSH channel)
#   -- <command>    PowerShell 5 command line (no `&&`; use `;`)
#
# The script exits with the remote command's exit code (`exit N`, or
# $LASTEXITCODE of the last native program); any transport failure exits != 0.
#
# ENV
#   COWORK_WIN_SSH  REQUIRED. Executable that runs its single argument as a
#                   PowerShell command on the Windows machine over SSH (keep it
#                   outside the repo; this script never stores credentials).
#   COWORK_WIN_DIR  remote work dir (default C:\build\agentos-cowork\wt). Each
#                   push WIPES and recreates it. Build there with
#                   CARGO_TARGET_DIR=C:\build\agentos-cowork\target (a sibling,
#                   so the wipe keeps the cache). Never inside the Mutagen-synced
#                   tree C:\Users\<u>\OneDrive*\Documents\workspaces (B, spec
#                   R-14): such a dir is refused (mutagen_tree_refused).
#
# WHAT TRAVELS
#   `git ls-files -co --exclude-standard` — tracked + untracked, never
#   .gitignored files (keys, .env*, node_modules, target/ stay on the Mac).
#   Content and (Unicode) names arrive byte-exact; Unix modes and symlinks do
#   not (zip follows links) — irrelevant for a Windows build.
set -euo pipefail

die() { echo "win-remote: $*" >&2; exit 2; }

# Single-quoted PowerShell literal: '' escapes a quote.
ps_quote() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/''/g")"; }

[ -n "${COWORK_WIN_SSH:-}" ] || die "COWORK_WIN_SSH is not set (path to the SSH wrapper for the Windows machine)"
[ -x "$COWORK_WIN_SSH" ] || die "COWORK_WIN_SSH=$COWORK_WIN_SSH is not executable"
REMOTE_DIR="${COWORK_WIN_DIR:-C:\\build\\agentos-cowork\\wt}"
# Checked before the format rule: the real synced folder has spaces in its name.
if printf '%s' "$REMOTE_DIR" | grep >/dev/null -Ei '^[A-Za-z]:\\Users\\[^\\]+\\OneDrive[^\\]*\\Documents\\workspaces(\\|$)'; then
  die "mutagen_tree_refused: COWORK_WIN_DIR='$REMOTE_DIR' is inside the Mutagen-synced tree; use C:\\build\\agentos-cowork\\wt"
fi
# The dir is wiped on every push: accept only a plain path at least one level
# below a drive root, without spaces, quotes or `..`.
printf '%s' "$REMOTE_DIR" | grep >/dev/null -E '^[A-Za-z]:\\[A-Za-z0-9._-]+(\\[A-Za-z0-9._-]+)*$' \
  || die "COWORK_WIN_DIR='$REMOTE_DIR' must look like C:\\dir[\\sub] (no spaces/quotes)"
case "$REMOTE_DIR" in *..*) die "COWORK_WIN_DIR must not contain '..'" ;; esac

PUSH=1 SUBDIR="" PULL_REMOTE="" PULL_LOCAL=""
while [ $# -gt 0 ]; do
  case "$1" in
    --no-push) PUSH=0; shift ;;
    --subdir) [ $# -ge 2 ] || die "--subdir needs a path"; SUBDIR="$2"; shift 2 ;;
    --pull) [ $# -ge 3 ] || die "--pull needs <remote-file> <local-file>"
            PULL_REMOTE="$2"; PULL_LOCAL="$3"; shift 3 ;;
    --) shift; break ;;
    *) die "unknown argument '$1' (the remote command goes after --)" ;;
  esac
done
[ $# -gt 0 ] || die "missing remote command after --"
REMOTE_CMD="$*"

RUN_DIR="$REMOTE_DIR"
if [ -n "$SUBDIR" ]; then
  printf '%s' "$SUBDIR" | grep >/dev/null -E '^[A-Za-z0-9._/-]+$' || die "--subdir '$SUBDIR' has unsupported characters"
  case "$SUBDIR" in *..*|/*) die "--subdir must be relative and must not contain '..'" ;; esac
  RUN_DIR="$REMOTE_DIR\\${SUBDIR//\//\\}"
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/win-remote.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
PAYLOAD=".win-remote-payload.zip"

if [ "$PUSH" = 1 ]; then
  ROOT="$(git rev-parse --show-toplevel)" || die "not inside a git work tree"
  qdir="$(ps_quote "$REMOTE_DIR")"
  "$COWORK_WIN_SSH" "\$ErrorActionPreference='Stop'; if (Test-Path -LiteralPath $qdir) { Remove-Item -LiteralPath $qdir -Recurse -Force }; New-Item -ItemType Directory -Path $qdir | Out-Null" </dev/null \
    || die "could not recreate $REMOTE_DIR on the Windows machine"
  # Transport: zip on the Mac, carried inside a one-entry tar (ASCII name) so
  # Windows' own `tar` writes it to disk from stdin, then .NET ZipFile
  # extracts it with UTF-8 entry names. Plain tar is not enough: Windows
  # bsdtar 3.8.9 refuses some Vietnamese names ("Archive entry has empty or
  # unreadable filename", e.g. U+1EAD) and ustar names come out as mojibake;
  # streaming stdin into PowerShell stalls on large payloads.
  # Files deleted in the work tree are still listed by -c; skip them so zip
  # does not abort on a missing path. A name with a newline fails loud.
  ( cd "$ROOT" && git ls-files -co --exclude-standard -z \
      | while IFS= read -r -d '' f; do
          case "$f" in *$'\n'*) echo "win-remote: file name with a newline: $f" >&2; exit 1 ;; esac
          if [ -e "$f" ] || [ -L "$f" ]; then printf '%s\n' "$f"; fi
        done \
      | zip -q -X "$WORK/$PAYLOAD" -@ ) \
    || die "could not zip the work tree"
  COPYFILE_DISABLE=1 tar -cf - -C "$WORK" "$PAYLOAD" \
    | "$COWORK_WIN_SSH" "cmd /c \"tar -xf - -C $REMOTE_DIR\"" \
    || die "could not copy the payload to $REMOTE_DIR"
  zq="$(ps_quote "$REMOTE_DIR\\$PAYLOAD")"
  "$COWORK_WIN_SSH" "\$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.IO.Compression.FileSystem; try { [IO.Compression.ZipFile]::ExtractToDirectory($zq, $qdir, [Text.Encoding]::UTF8) } finally { Remove-Item -LiteralPath $zq }" </dev/null \
    || die "could not extract the payload in $REMOTE_DIR"
  echo "win-remote: pushed $(cd "$ROOT" && git ls-files -co --exclude-standard | wc -l | tr -d ' ') paths to $REMOTE_DIR" >&2
fi

# exit $LASTEXITCODE so a failing native program (cargo, npm, tar) fails the
# script; an explicit `exit N` inside REMOTE_CMD ends the session before that.
set +e
"$COWORK_WIN_SSH" "Set-Location -LiteralPath $(ps_quote "$RUN_DIR"); \$LASTEXITCODE = 0; $REMOTE_CMD; exit \$LASTEXITCODE" </dev/null
rc=$?
set -e
[ "$rc" = 0 ] || { echo "win-remote: remote command exited $rc" >&2; exit "$rc"; }

if [ -n "$PULL_REMOTE" ]; then
  tmp="$WORK/pull.b64"
  "$COWORK_WIN_SSH" "\$ErrorActionPreference='Stop'; \$p = $(ps_quote "$PULL_REMOTE"); if (-not [IO.Path]::IsPathRooted(\$p)) { \$p = Join-Path $(ps_quote "$REMOTE_DIR") \$p }; [Convert]::ToBase64String([IO.File]::ReadAllBytes(\$p))" </dev/null >"$tmp" \
    || die "could not read $PULL_REMOTE on the Windows machine"
  tr -d '\r\n' <"$tmp" | base64 --decode >"$PULL_LOCAL" || die "could not decode $PULL_REMOTE into $PULL_LOCAL"
  echo "win-remote: pulled $PULL_REMOTE -> $PULL_LOCAL" >&2
fi
exit 0
