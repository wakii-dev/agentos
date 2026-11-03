# platform-feedback (#1809) — fix pass 2, FE side

Scope: issue 3 [P3] from `platform-feedback-review-pass-2.md`. I edited only `services/ui-v2/src/components/feedback/FeedbackButton.tsx`, `useFeedbackSettings.ts` and `FeedbackButton.test.tsx`. `lib/http.ts` was read, not changed. Nothing is committed.

## Issue 3: a transient refetch error turns the widget off

- **Failure:** the widget used `enabled = settings.isSuccess`. One failed refetch of the shared settings query (5xx, gateway blip, network reconnect, expired-token 401) flipped `enabled` to false. That uninstalled diagnostics, which cleared the console ring buffer, and unmounted the widget along with any recording bar. A `MediaRecorder` that was already running kept recording while hidden, until the time cap or the browser's "Stop sharing".
- **Root:** `isSuccess` is false whenever the latest fetch failed, even though React Query keeps the previous `data`. It mixed up "the last request failed" with "the feature is off".
- **Fix:**
  - `useFeedbackSettings.ts` adds two exported helpers:
    - `isFeedbackOff(error)`: true only when the error is an `ApiError` with status 404 (`FEEDBACK_DISABLED`, the kill switch) or 403.
    - `isFeedbackEnabled(settings)`: `data !== undefined && !isFeedbackOff(error)`.
  - Effect on the first load: unchanged. With no data yet, any error still means no widget.
  - Effect on a later refetch:
    - A 5xx, network or 401 error leaves `enabled` true. The diagnostics effect does not re-run, so the console stays wrapped and the buffer is kept, and the recording bar stays up.
    - A 404 or 403 turns `enabled` false. The diagnostics cleanup restores the console.
  - `FeedbackButton.tsx`:
    - A new effect runs when `enabled` goes false. It calls `recordingRef.current.cancel()`, which stops the tracks and drops the data. `done` then resolves as `cancelled`, so `mode` returns to idle.
    - Disable while the share picker is still open: the new `enabledRef` is updated inside that effect, because writing a ref during render fails the `react-hooks/refs` lint. `onRecord`'s `.then` now cancels a recording that arrives late if `!enabledRef.current`, the same way it already did for `!mountedRef.current`.
    - `if (!enabled || !settings.data) return null`: the second check is redundant at runtime. It is only there so TypeScript narrows the type.
  - Doc comments in both files are updated.

## Tests (`FeedbackButton.test.tsx`, describe `refetch settings lỗi sau khi đã bật`)

`renderWith` now also returns the `QueryClient`. The helper `refetchSettingsWith(client, error)` calls `refetchQueries`, asserts that the query's `error` is the injected error, then waits one macrotask so the `notifyManager` re-render can land.

| Test | Covers | Unfixed code (`isSuccess`) | Naive `data !== undefined` rule |
|---|---|---|---|
| success → refetch 500 ⇒ button still visible, `console.error` still the same wrapper, buffer still has the earlier entry | (a) | red (button gone) | green |
| success → refetch network error ⇒ button visible, diagnostics installed | (a) extra | red | green |
| success → refetch 404 / 403 ⇒ button hidden, console restored | (b) | green (the old code hid on *every* error) | **red** |
| recording → refetch 404 ⇒ `recording.cancel` called once, timer gone | (c) | red (cancel not called) | red |
| recording → refetch 502 ⇒ no cancel, timer stays | (c) negative | red (timer gone) | green |
| share picker open → refetch 404 → handle resolves ⇒ cancelled | (c) late handle | red | red |

(b) could not be red against the original code, because that code already hid the widget on every error. I showed it red against the only plausible wrong fix instead: I temporarily set `isFeedbackEnabled` to `data !== undefined`, which made 4 tests fail (both 404/403 cases plus both 404-recording cases), then put the real rule back. Test (a) silences the original `console.error` before the widget wraps it, so the buffered entry goes through the real wrapper without printing to the test output.

## Not changed / for the owner

`FeedbackDetailModal.tsx` (outside my allowed files) shows the reply form whenever `settings.data` exists. So the detail view already tolerates a transient error. After a 404 refetch it still shows the form using the stale limits, and the server rejects the post. If the reply form should also follow the kill switch, switch it to `isFeedbackEnabled(settings)`. That is a one-line change.

## Exit gate

- `npx vitest run src/components/feedback src/lib/feedbackApi.test.ts src/pages/MyFeedback.test.tsx`: **10 files, 147 tests passed**. This includes the generated-contract assertions that failed in pass 1; the backend regeneration has landed since.
- `npm run check:fe`: exit 0 (eslint clean, `[fe-tokens] OK`, `[fe-i18n] OK`, `tsc --noEmit` and e2e tsc clean).
- `cd ../.. && bash scripts/lint-guardrails.sh | tail -1`: `PASSED WITH WARNINGS: 333 warning(s)`. I did not compare this count against a baseline without my change.
