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

REF='(^|[^&[:alnum:]_])#[0-9]+([^0-9]|$)|[[:alnum:]_.-]+/[[:alnum:]_.-]+#[0-9]+|(^|[^[:alnum:]_])TD-[0-9]{4}([^0-9]|$)'
if printf '%s\n' "$BODY" | grep -qE "$REF"; then
  exit 0
fi
BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
if printf '%s' "$BRANCH" | grep -qE '(^|/)[0-9]+-[A-Za-z]|(^|[^[:alnum:]])TD-[0-9]{4}([^0-9]|$)'; then
  exit 0
fi

echo "  ✗ [ref] the commit message names no issue (rules G10, spec rules-global-gitlab-tracker R-4)."
echo "        Open/find the GitLab issue (glab issue create …) and add \"Refs #<IID>\" — or"
echo "        \"Closes #<IID>\" when this resolves it — to the message; a legacy ledger row may be"
echo "        cited as TD-NNNN. A branch named feat/<IID>-slug also satisfies it."
echo "        Genuinely no issue (typo/chore): AGENTOS_STATUS_SKIP=\"<reason>\" git commit …"
exit 1
