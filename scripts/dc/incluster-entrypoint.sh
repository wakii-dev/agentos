#!/usr/bin/env bash
# PID-1 command of a dc Job on dev EKS (infra/docker/dc.Dockerfile; spec dc-on-eks T-3). Launched by
# scripts/dc/run-eks.sh. bash 3.2-safe.
#
# In:  DC_ISSUE, DC_REPO_URL (https clone URL of this repo), DC_KIT_URL (https clone URL of the kit),
#      DC_TARGET (default ci), DC_GIT_NAME / DC_GIT_EMAIL (the operator's git identity),
#      $HOME/.kiro/ — written by the init container from the k8s Secrets, never mounted as a Secret here:
#        git-credentials (git store format), glab/config.yml, claude-token.
#      ~/.kiro is one of the kit's SECRET_DIRS: the check sandbox masks it and Claude Code's sandbox may not
#      read it, so agent-written code and the agent's own Bash never see a token.
# Out: /work/out — dc-run.log, report.json, status.json, _logs/, rc, results.tgz (contract of
#      scripts/lib/eks-job.sh); then waits for /work/out/collected.
set -u
OUT=/work/out
CRED="$HOME/.kiro"
mkdir -p "$OUT"
say() { echo "dc-eks: $*"; }
PATTERNS="$CRED/.result-scan"     # token values, one per line, for the scan of the results (made below)
SHOW=""                           # log files printed to the pod log only after a clean scan
finish() {  # <rc>
  # R-4: no token value may leave the pod, in the results or in the pod log. The values are read as a pattern
  # FILE, never as arguments. No pattern file once the tokens are in use = no scan = nothing leaves.
  local rc="$1" f
  if [ "${SCAN_REQUIRED:-0}" = 1 ]; then
    if [ ! -s "$PATTERNS" ]; then
      say "FAILED: token scan could not run — results withheld"
      find "$OUT" -mindepth 1 -delete; echo "token scan: NOT RUN" > "$OUT/WITHHELD.txt"; rc=3
    elif grep -rqF -f "$PATTERNS" "$OUT" 2>/dev/null; then
      say "FAILED: a token value is in the results — results withheld, rotate both tokens"
      f="$(mktemp)"; grep -rlF -f "$PATTERNS" "$OUT" > "$f" 2>/dev/null      # file names only
      find "$OUT" -mindepth 1 -delete; mv "$f" "$OUT/WITHHELD.txt"; rc=3
    else
      echo "token values in results: none" >> "$OUT/versions.txt"
      for f in $SHOW; do [ -f "$OUT/$f" ] && tail -c 4000 "$OUT/$f"; done
    fi
  fi
  local tgz; tgz="$(mktemp)"       # not inside the directory being archived
  ( cd "$OUT" && tar -czf "$tgz" --exclude=./rc . ) && mv "$tgz" "$OUT/results.tgz" || say "could not pack the results"
  echo "$rc" > "$OUT/rc"
  local waited=0
  while [ ! -f "$OUT/collected" ] && [ "$waited" -lt "${DC_EKS_COLLECT_WAIT:-900}" ]; do sleep 5; waited=$((waited + 5)); done
  exit 0
}
die() { say "FAILED: $*"; finish 2; }

for v in DC_ISSUE DC_REPO_URL DC_KIT_URL DC_GIT_NAME DC_GIT_EMAIL; do
  [ -n "${!v:-}" ] || die "$v is not set"
done
TARGET="${DC_TARGET:-ci}"
for f in git-credentials glab/config.yml claude-token; do
  [ -s "$CRED/$f" ] || die "credential file $f missing (init container did not write it)"
done
git config --global credential.helper "store --file $CRED/git-credentials" \
  && git config --global user.name "$DC_GIT_NAME" && git config --global user.email "$DC_GIT_EMAIL" \
  || die "cannot write the git configuration"
export GLAB_CONFIG_DIR="$CRED/glab"
# made now: git erases its credential line after a 401, and the scan must still know the value then
( umask 077; { cat "$CRED/claude-token"; echo; sed -nE 's#^https://[^:/]*:([^@]*)@.*#\1#p' "$CRED/git-credentials"
               if [ -s "$CRED/kiro-api-key" ]; then echo; cat "$CRED/kiro-api-key"; echo; fi; } \
    | grep -v '^$' > "$PATTERNS" )
want=2; if [ -s "$CRED/kiro-api-key" ]; then want=3; fi
[ "$(wc -l < "$PATTERNS" | tr -d ' ')" = "$want" ] || die "cannot build the token patterns for the result scan"
# the kit's kiro backend reads the key from this file and gives it to kiro-cli only (kit docs/ci-eks.md §4)
if [ -s "$CRED/kiro-api-key" ]; then export DC_KIRO_API_KEY_FILE="$CRED/kiro-api-key"; fi
SCAN_REQUIRED=1
# the Claude token becomes the CLI's own credential file (scripts/dc/claude-token-wrapper.sh), never an env value
mkdir -p "$CRED/claude" && ( umask 077; python3 - "$CRED/claude-token" "$CRED/claude/.credentials.json" <<'PY'
import json, sys, time
token = open(sys.argv[1], encoding="utf-8").read().strip()
json.dump({"claudeAiOauth": {"accessToken": token, "refreshToken": "", "scopes": ["user:inference"],
                             "expiresAt": int((time.time() + 300 * 86400) * 1000)}}, open(sys.argv[2], "w"))
PY
) || die "cannot write the Claude credential file"

KIT="$HOME/kit"
REPO="$HOME/.dc-fleet/repo"        # not under the temp dir: the sandbox may write there
mkdir -p "$(dirname "$REPO")"
if [ -n "${DC_KIT_REF:-}" ]; then
  git clone -q --depth 1 --branch "$DC_KIT_REF" "$DC_KIT_URL" "$KIT" || die "cannot clone the kit at $DC_KIT_REF"
else
  git clone -q --depth 1 "$DC_KIT_URL" "$KIT" || die "cannot clone the kit"
fi
git clone -q --branch "$TARGET" "$DC_REPO_URL" "$REPO" || die "cannot clone the repository"
say "kit $(git -C "$KIT" rev-parse --short HEAD) · repo $TARGET $(git -C "$REPO" rev-parse --short HEAD)"
{ echo "kit $(git -C "$KIT" rev-parse HEAD)"; echo "repo $TARGET $(git -C "$REPO" rev-parse HEAD)"
  echo "claude $(/usr/local/bin/claude --version 2>/dev/null)"
  echo "$(kiro-cli --version 2>/dev/null | head -1)"; } > "$OUT/versions.txt"

# node_modules of the image belong to the lock files of the commit it was built from
for d in services/ui-v2 services/bff scripts/contracts; do
  cmp -s "/opt/dc/deps/$d/package-lock.json" "$REPO/$d/package-lock.json" \
    || die "$d/package-lock.json changed since this image was built — rebuild the image (scripts/dc/run-eks.sh)"
  ln -s "/opt/dc/deps/$d/node_modules" "$REPO/$d/node_modules" || die "cannot link $d/node_modules"
done
cmp -s /opt/dc/deps/scripts/contracts/requirements.txt "$REPO/scripts/contracts/requirements.txt" \
  || die "scripts/contracts/requirements.txt changed since this image was built — rebuild the image (scripts/dc/run-eks.sh)"
ln -s /opt/dc/deps/scripts/contracts/.venv "$REPO/scripts/contracts/.venv" || die "cannot link scripts/contracts/.venv"

# From here on agent tools run. $HOME itself becomes read-only for this uid: the CLI's Write tool is not inside
# the Bash sandbox and would otherwise create files here (measured). What dc writes exists already.
# (Not for --kit-tests: no agent runs there, and the kit's tests make their scratch directories in $HOME.)
mkdir -p "$HOME/.dc-run" "$HOME/.npm" || die "cannot prepare the home directory"
if [ "${DC_EKS_DOCTOR_ONLY:-0}" != 3 ]; then chmod a-w "$HOME" || die "cannot lock the home directory"; fi

cd "$KIT" || die "kit directory missing"
# no token in this environment: `claude` is the image's wrapper, which reads the token file itself
SHOW="doctor.log"
python3 -m dc.doctor --repo "$REPO" > "$OUT/doctor.log" 2>&1 || die "dc doctor is not green (see doctor.log)"
if [ "${DC_EKS_DOCTOR_ONLY:-0}" = 1 ]; then say "doctor only"; finish 0; fi
if [ "${DC_EKS_DOCTOR_ONLY:-0}" = 3 ]; then
  # the kit's own sandbox tests on this Linux pod, real bubblewrap, no model call (kit docs/ci-eks.md §4 step 1)
  SHOW="doctor.log kit-tests.log"
  python3 -m unittest tests.test_dc_sandbox tests.test_dc_kiro_linux -v > "$OUT/kit-tests.log" 2>&1
  finish $?
fi
if [ "${DC_EKS_DOCTOR_ONLY:-0}" = 2 ]; then
  SHOW="doctor.log probe.log"
  PYTHONPATH="$KIT" python3 /work/src/agentos/scripts/dc/sandbox_probe.py "$REPO" > "$OUT/probe.log" 2>&1
  finish $?
fi

start=$(date +%s)
python3 -m dc.run --repo "$REPO" --from-issue "$DC_ISSUE" > "$OUT/dc-run.log" 2>&1
rc=$?
say "dc run exit $rc after $(( $(date +%s) - start )) s"
RUN_DIR="$(ls -dt "$HOME"/.dc-run/*/ 2>/dev/null | head -1)"
if [ -n "$RUN_DIR" ]; then
  cp "$RUN_DIR/report.json" "$RUN_DIR/status.json" "$OUT/" 2>/dev/null
  cp -R "$RUN_DIR/_logs" "$OUT/_logs" 2>/dev/null
fi
SHOW="doctor.log dc-run.log"
finish "$rc"
