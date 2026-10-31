#!/usr/bin/env bash
# scripts/check-commit-ref.sh <commit-msg-file> — rules G10 / spec rules-global-gitlab-tracker R-4.
#
# Called by .githooks/commit-msg. Open work lives in GitLab Issues, not in tracker.md, so every
# commit must name the issue it serves: `#<IID>` (or `group/project#<IID>`) or a legacy ledger id
# `TD-NNNN`, in the message OR in the branch name (`feat/<IID>-slug`, `fix/TD-1234-slug`).
# Same rule as the global Claude hook ~/.claude/hooks/commit-ref-guard.sh.
#
# Passes: no forge `origin` (a local-path clone) · merge / rebase / cherry-pick / revert in
# progress · fixup!/squash!/amend! messages · "Merge …" messages · `commit --amend` that keeps
# HEAD's message unchanged (the message is already in history).
# Never counted: lines starting with "#" (git strips them as comments → write "Refs #12", not a
# bare "#12" line) and everything below the `commit -v` scissors line (the diff).
# Claim check (rules G10 "claim before you start", P8.2; issue #1571): the commit's issue — the
# number in the branch (`feat/<IID>-slug`), else the first same-project `#<IID>` in the message —
# must be assigned to the committer (glab). Unassigned / someone else's ⇒ block + print the claim
# command. Closed issue ⇒ pass. glab missing / not logged in / timeout ⇒ warn, never block.
# Metadata check (P8.2; spec rules-global-gitlab-tracker Rev 4, issue #1623 — the #1485 case), on
# the commit's OPEN issue once it is yours (rules: scripts/gitlab/issue_meta.py, shared with
# scripts/gitlab/claim.sh): exactly one kind:: / P1-P3 / area:: label from scripts/gitlab/labels.json
# (shape only when the repo has none); a milestone that is `backlog` or the slug of an existing
# docs/specs/<slug>.html; and when the commit adds/edits docs/specs/<slug>.html the milestone must
# be <slug>. Each block prints the one fix command (usually bash scripts/gitlab/claim.sh <n> --spec <slug>).
# Test seam: COMMIT_REF_GLAB=<path to a glab stand-in>.
# Skip once: AGENTOS_STATUS_SKIP="<reason>" (or COMMIT_REF_SKIP, same as the global Claude hook)
# git commit …  — the reason is printed and appended to <git-dir>/agentos-skips.log.
#
# bash 3.2 safe.
set -u
MSG_FILE="${1:-}"
[ -n "$MSG_FILE" ] && [ -f "$MSG_FILE" ] || { echo "  [ref] no message file — skipped"; exit 0; }

GIT_DIR_ABS="$(git rev-parse --absolute-git-dir 2>/dev/null || echo .git)"
SKIP_REASON="${AGENTOS_STATUS_SKIP:-${COMMIT_REF_SKIP:-}}"
if [ -n "$SKIP_REASON" ]; then
  echo "  [ref] issue reference skipped: ${SKIP_REASON}"
  printf '%s\tcommit-ref\t%s\t%s\n' "$(date +%Y-%m-%dT%H:%M:%S)" \
    "$(git rev-parse --abbrev-ref HEAD 2>/dev/null)" "$SKIP_REASON" \
    >> "$GIT_DIR_ABS/agentos-skips.log" 2>/dev/null || true
  exit 0
fi

ORIGIN="$(git remote get-url origin 2>/dev/null || true)"
if ! printf '%s' "$ORIGIN" | grep -qE '^(https?|ssh|git)://|^[A-Za-z0-9._-]+@[A-Za-z0-9._-]+:'; then
  exit 0   # no forge remote → nothing to reference
fi

for f in MERGE_HEAD rebase-merge rebase-apply CHERRY_PICK_HEAD REVERT_HEAD; do
  [ -e "$GIT_DIR_ABS/$f" ] && exit 0
done

# Only text git keeps counts: stop at the `commit -v` scissors line, drop "#"-comment lines.
BODY="$(sed '/^# -\{1,\} >8 -\{1,\}$/,$d' "$MSG_FILE" | grep -v '^#' || true)"
FIRST="$(printf '%s\n' "$BODY" | sed -n '/[^[:space:]]/{p;q;}')"
case "$FIRST" in
  "Merge "*|"fixup! "*|"squash! "*|"amend! "*) exit 0 ;;
esac

# `commit --amend --no-edit`: the message is HEAD's, already accepted (or older than this hook).
if ps -o args= -p "$PPID" 2>/dev/null | grep -q -- '--amend' \
  && [ "$(printf '%s\n' "$BODY" | sed '/[^[:space:]]/,$!d')" = \
       "$(git log -1 --format=%B HEAD 2>/dev/null | grep -v '^#' | sed '/[^[:space:]]/,$!d')" ]; then
  exit 0
fi

# claim_check <IID> — 0 when the issue is claimed by the committer with valid labels + milestone
# (or closed, or the forge cannot be asked); 1 otherwise. One python3 call: both API reads, the
# metadata rules, a hard timeout, no token or body ever printed. Output: line 1 = verdict,
# further lines = details.
claim_check() {
  local iid="$1" glab="${COMMIT_REF_GLAB:-glab}" out rc verdict detail root staged
  if ! command -v "$glab" >/dev/null 2>&1 || ! command -v python3 >/dev/null 2>&1; then
    echo "  ⚠ [claim] glab/python3 not found — cannot check that #$iid is assigned to you (rules G10)."
    return 0
  fi
  root="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
  staged="$(git diff --cached --name-only --diff-filter=AM -- 'docs/specs/*.html' 2>/dev/null || true)"
  out="$(GLAB="$glab" IID="$iid" ROOT="$root" STAGED="$staged" \
    LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/gitlab" python3 - <<'PY'
import json, os, subprocess, sys
def api(path):
    r = subprocess.run([os.environ["GLAB"], "api", path], capture_output=True, text=True, timeout=8)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1:] or ["glab failed"])
    return json.loads(r.stdout)
try:
    me = api("user")["username"]
    issue = api("projects/:id/issues/" + os.environ["IID"])
except Exception as exc:  # unreachable forge / not logged in / timeout: warn, never block
    print("WARN\t%s" % (str(exc)[:160] or type(exc).__name__)); sys.exit(0)
names = [a.get("username", "") for a in issue.get("assignees") or []]
if issue.get("state") == "closed":
    print("OK\tclosed"); sys.exit(0)
if names and me not in names:
    print("OTHER\t%s" % ", ".join(names)); sys.exit(0)
if not names:
    print("FREE\t"); sys.exit(0)
try:
    sys.path.insert(0, os.environ["LIB"])
    import issue_meta
except ImportError:
    print("WARN\tscripts/gitlab/issue_meta.py missing — labels/milestone not checked"); sys.exit(0)
root, iid = os.environ["ROOT"], os.environ["IID"]
problems = issue_meta.label_problems(iid, list(issue.get("labels") or []),
                                     issue_meta.load_vocab(root))
problems += issue_meta.milestone_problems(
    iid, (issue.get("milestone") or {}).get("title"), root,
    issue_meta.staged_spec_slugs(os.environ.get("STAGED", "").splitlines()))
print("META\t" if problems else "OK\tmine")
for line in problems:
    print(line)
PY
)"; rc=$?
  [ $rc -eq 0 ] || { echo "  ⚠ [claim] claim check crashed (rc=$rc) — not blocking."; return 0; }
  verdict="$(printf '%s\n' "$out" | sed -n 1p)"
  detail="$(printf '%s\n' "$out" | sed 1d)"
  case "$verdict" in
    OK*) return 0 ;;
    WARN*) echo "  ⚠ [claim] cannot ask GitLab whether #$iid is yours (${verdict#WARN?}) — not blocking."; return 0 ;;
    OTHER*)
      echo "  ✗ [claim] #$iid is assigned to ${verdict#OTHER?} — someone else is on it (rules G10 \"claim before you start\")."
      echo "        Talk to them / B first. If they handed it over: glab issue update $iid --assignee @me"
      return 1 ;;
    FREE*)
      echo "  ✗ [claim] #$iid is not assigned to anyone — claim it before working on it (rules G10, P8.2):"
      echo "        bash scripts/gitlab/claim.sh $iid --spec <slug>   (unscheduled work: drop --spec, milestone backlog)"
      return 1 ;;
    META*)
      echo "  ✗ [claim] #$iid is yours but its labels / milestone are not right (rules G10, P8.2):"
      printf '%s\n' "$detail" | sed 's/^/        /'
      return 1 ;;
  esac
  echo "  ⚠ [claim] unexpected claim-check output — not blocking."; return 0
}

finish() {  # $1 = the commit's own issue (empty: only TD-/cross-project refs → nothing to claim)
  [ -n "$1" ] || exit 0
  claim_check "$1" || {
    echo "        One-off override with a reason: AGENTOS_STATUS_SKIP=\"<reason>\" git commit …"
    exit 1; }
  exit 0
}

REF='(^|[^&[:alnum:]_])#[0-9]+([^0-9]|$)|[[:alnum:]_.-]+/[[:alnum:]_.-]+#[0-9]+|(^|[^[:alnum:]_])TD-[0-9]{4}([^0-9]|$)'
BRANCH="$(git symbolic-ref --short -q HEAD 2>/dev/null || git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
BRANCH_IID="$(printf '%s' "$BRANCH" | sed -nE 's#(^|.*/)([0-9]+)-[A-Za-z].*#\2#p')"
# First same-project "#n" (not "group/project#n", not "&#n").
MSG_IID="$(printf '%s\n' "$BODY" | grep -oE '(^|[^&[:alnum:]_./-])#[0-9]+' | head -1 | grep -oE '[0-9]+$' || true)"
if [ -n "$BRANCH_IID" ]; then
  finish "$BRANCH_IID"
fi
if printf '%s\n' "$BODY" | grep -qE "$REF"; then
  finish "$MSG_IID"
fi
if printf '%s' "$BRANCH" | grep -qE '(^|[^[:alnum:]])TD-[0-9]{4}([^0-9]|$)'; then
  exit 0
fi

echo "  ✗ [ref] the commit message names no issue (rules G10, spec rules-global-gitlab-tracker R-4)."
echo "        Open/find the GitLab issue (glab issue create …) and add \"Refs #<IID>\" — or"
echo "        \"Closes #<IID>\" when this resolves it — to the message; a legacy ledger row may be"
echo "        cited as TD-NNNN. A branch named feat/<IID>-slug also satisfies it."
echo "        Genuinely no issue (typo/chore): AGENTOS_STATUS_SKIP=\"<reason>\" git commit …"
exit 1
