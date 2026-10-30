#!/usr/bin/env bash
# scripts/check-commit-ref.sh <commit-msg-file> — rules G10 / spec rules-global-gitlab-tracker R-4.
#
# Called by .githooks/commit-msg. Open work lives in GitLab Issues, not in tracker.md, so every
# commit must name the issue it serves: `#<IID>` (or `group/project#<IID>`) or a legacy ledger id
# `TD-NNNN`, in the message OR in the branch name (`feat/<IID>-slug`, `fix/TD-1234-slug`).
# Same rule as the global Claude hook ~/.claude/hooks/commit-ref-guard.sh.
#
# Passes: no forge `origin` (a local-path clone) · merge / rebase / cherry-pick / revert in
# progress · fixup!/squash!/amend! messages · "Merge …" messages.
# Skip once: AGENTOS_STATUS_SKIP="<reason>" git commit …  — the reason is printed.
#
# bash 3.2 safe.
set -u
MSG_FILE="${1:-}"
[ -n "$MSG_FILE" ] && [ -f "$MSG_FILE" ] || { echo "  [ref] no message file — skipped"; exit 0; }

if [ -n "${AGENTOS_STATUS_SKIP:-}" ]; then
  echo "  [ref] issue reference skipped: ${AGENTOS_STATUS_SKIP}"
  exit 0
fi

ORIGIN="$(git remote get-url origin 2>/dev/null || true)"
if ! printf '%s' "$ORIGIN" | grep -qE '^(https?|ssh|git)://|^[A-Za-z0-9._-]+@[A-Za-z0-9._-]+:'; then
  exit 0   # no forge remote → nothing to reference
fi

GIT_DIR_ABS="$(git rev-parse --absolute-git-dir 2>/dev/null || echo .git)"
for f in MERGE_HEAD rebase-merge rebase-apply CHERRY_PICK_HEAD REVERT_HEAD; do
  [ -e "$GIT_DIR_ABS/$f" ] && exit 0
done

# git comment lines ("# Please enter…") never count; a message line "#12 fix" does.
BODY="$(grep -v '^# ' "$MSG_FILE" | grep -v '^#$' || true)"
FIRST="$(printf '%s\n' "$BODY" | sed -n '/[^[:space:]]/{p;q;}')"
case "$FIRST" in
  "Merge "*|"fixup! "*|"squash! "*|"amend! "*) exit 0 ;;
esac

REF='(^|[^&[:alnum:]_])#[0-9]+([^0-9]|$)|[[:alnum:]_.-]+/[[:alnum:]_.-]+#[0-9]+|(^|[^[:alnum:]_])TD-[0-9]{4}([^0-9]|$)'
if printf '%s\n' "$BODY" | grep -qE "$REF"; then
  exit 0
fi
BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
if printf '%s' "$BRANCH" | grep -qE '(^|/)[0-9]+-|(^|[^[:alnum:]])TD-[0-9]{4}([^0-9]|$)'; then
  exit 0
fi

echo "  ✗ [ref] the commit message names no issue (rules G10, spec rules-global-gitlab-tracker R-4)."
echo "        Open/find the GitLab issue (glab issue create …) and add \"Refs #<IID>\" — or"
echo "        \"Closes #<IID>\" when this resolves it — to the message; a legacy ledger row may be"
echo "        cited as TD-NNNN. A branch named feat/<IID>-slug also satisfies it."
echo "        Genuinely no issue (typo/chore): AGENTOS_STATUS_SKIP=\"<reason>\" git commit …"
exit 1
