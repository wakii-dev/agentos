# platform-feedback (#1809) — FE fix pass 3

Scope: review pass 3, issue 4 (reply-form kill-switch gating untested). Test-only change; no production code touched, no bug found. Not committed.

## Change

`services/ui-v2/src/pages/MyFeedback.test.tsx` only:

- `renderAt` now returns its `QueryClient` so a test can refetch `FEEDBACK_KEYS.settings`.
- Helper `refetchSettingsWith(client, error)` makes the next `feedbackApi.settings` call reject, refetches inside `act`, and asserts the query holds both the new `error` and the stale `SETTINGS` data (the exact state the gate must handle).
- (a) `settings 200 rồi refetch 404 FEEDBACK_DISABLED ⇒ form trả lời ẩn`: the form is shown on the first load. After a refetch `ApiError(404, FEEDBACK_DISABLED)` the textarea and the "Gửi trả lời" button are gone, and the timeline is still rendered.
- (b) `settings 200 rồi refetch 500 ⇒ form trả lời vẫn hiện`: after a refetch `ApiError(500)` the form and the button are still there.

## Revert-red

I temporarily changed `FeedbackDetailModal.tsx:73` from `settings.data && isFeedbackEnabled(settings) ?` to `settings.data ?`. With that change, (a) fails (`expected <textarea> to be null`) and the other 11 pass. I then restored the file from a backup.

The file is untracked in the worktree, so plain `git diff` cannot show it. I checked it against the backup instead: `git diff --no-index --exit-code` reports no difference, and the shasum `125bb835d616307d3e8bd5e15623ec7c19f6ccb1` is the same before and after.

## Exit gate

- `npx vitest run src/components/feedback src/pages/MyFeedback.test.tsx src/lib/feedbackApi.test.ts`: 10 files, 149 tests passed.
- `npm run check:fe` (lint, tokens, i18n, tsc, e2e tsc): exit 0.
