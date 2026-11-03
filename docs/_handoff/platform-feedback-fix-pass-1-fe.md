# platform-feedback (#1809) — fix pass 1, FE side

Scope: findings 7, 8 and the FE half of 9 and 10 from `platform-feedback-review-pass-1.md`, plus the contract changes agreed with the backend agent (`FeedbackSummary`, `limits.max_reply`). Only files under `services/ui-v2/src/components/feedback/`, `src/lib/feedbackTypes.ts`, `src/lib/feedbackApi.test.ts` and `src/pages/MyFeedback.test.tsx` were edited (`feedbackApi.ts` and `MyFeedback.tsx` needed no change: their types follow `FeedbackPage`). Nothing committed. G4.3 order: every new test below was written first and run red against the unfixed code, then the fix turned it green.

## Finding 7 — [P3] Diagnostics installed when the feature is off

- **Failure:** with `/feedback/settings` returning 404/403/a network error, `console.error`/`warn` were still wrapped, JSON-stringified and regex-redacted for the whole app.
- **Root:** `FeedbackButton.tsx` called `installDiagnostics()` in a mount-only effect placed before the `settings.isSuccess` early return, so it ran whatever the settings outcome. Nothing ever uninstalled it either.
- **Why it wasn't caught:** the test mocked `installDiagnostics` as a no-op, so no test could see the real console being wrapped.
- **Fix:** the effect is keyed on `enabled = settings.isSuccess`. It installs only when settings succeed and returns `uninstallDiagnostics` as cleanup. If settings later turn to error, or the widget unmounts, the original console and the window listeners are restored. Note: `uninstallDiagnostics` also clears the ring buffer, which is fine at teardown or when the feature is off. The doc comment no longer says it is "test only".
- **Tests (`FeedbackButton.test.tsx`):** the diagnostics mock now calls the real `installDiagnostics`, and `afterEach` uninstalls it.
  - `settings 404 ⇒ không bọc console.error/warn`: checks `installDiagnostics` was not called, `isDiagnosticsInstalled()` is false, and `console.error`/`console.warn` are still the originals.
  - `settings 200 ⇒ bọc; widget gỡ ⇒ trả console gốc`: checks console is wrapped while mounted, then the original is back after unmount.

## Finding 8 — [P3] Recording can outlive an unmounted widget

- **Failure:** if the widget unmounted while `startRecording` was still pending (share picker open), the handle arrived after the unmount cleanup had already run. The recording kept going until the 60 s cap.
- **Root:** `recordingRef` was set only when the promise resolved, and the cleanup only cancelled `recordingRef.current`. A handle that resolved late had no owner.
- **Why it wasn't caught:** no test unmounted with an in-flight `startRecording` (listed under "Not tested" in the review).
- **Fix:** added a `mountedRef`, set false in the unmount cleanup (which still cancels `recordingRef.current`). In `onRecord`'s `.then`, if `mountedRef` is false, the code cancels `started.recording` (when `ok`) and returns before touching state.
- **Test:** `widget gỡ trước khi startRecording xong ⇒ huỷ bản quay đến muộn`. The `startRecording` mock is deferred; the test clicks "Quay màn hình", unmounts, then resolves with a handle and checks `recording.cancel` was called once.

## Finding 9 (FE half) — list ships full `context`

- **Fix:** `feedbackTypes.ts` adds `FeedbackSummary = Omit<Feedback, "context">`, and `FeedbackPage.items` is now `FeedbackSummary[]`. `listMine` returns `FeedbackPage`, so it gets the new type. `submit` and the detail response keep `Feedback` with `context`. `MyFeedback.tsx` reads only code, category, status and updated_at, so no change was needed there.
- **Tests:** in `feedbackApi.test.ts`, the `FeedbackSummary` field list is compared to the generated contract, and a test checks that the generated `FeedbackPage.items` is `components["schemas"]["FeedbackSummary"][]`. `MyFeedback.test.tsx` list mocks now return `summary()` objects without `context`.

## Finding 10 — reply length duplicated on FE

- **Root:** `FeedbackReplyForm.tsx` hardcoded `MAX_REPLY = 4000`, while every other limit comes from settings.
- **Fix:** `FeedbackLimits` gains `max_reply`. The form uses `limits.max_reply` for both `maxLength` and the hint, and the constant is removed. The settings fixtures in the feedback tests now include `max_reply`.
- **Tests:**
  - `MyFeedback.test.tsx` `độ dài trả lời lấy từ settings.limits.max_reply…`: the fixture sets `max_reply: 1500`, and the test checks the textarea's `maxLength` is 1500 and the hint reads "Tối đa 1.500 ký tự".
  - `feedbackApi.test.ts` checks `max_reply` is in the generated `FeedbackSettings.limits`.

## Review note: captured blobs kept after Cancel

Behaviour is unchanged, by design (agreed).

## Exit gate

`npx vitest run src/components/feedback src/lib/feedbackApi.test.ts src/pages/MyFeedback.test.tsx`:

```
   × vốn từ ↔ hợp đồng sinh ra > trường của FeedbackSummary khớp hợp đồng
   × vốn từ ↔ hợp đồng sinh ra > FeedbackSettings.limits có đủ 6 giới hạn FE dùng; FeedbackPage.items là FeedbackSummary
AssertionError: expected '\n            /** @constant */\n     …' to match /\bmax_reply:/
 Test Files  1 failed | 9 passed (10)
      Tests  2 failed | 138 passed (140)
```

The only 2 failures are the generated-contract assertions for `FeedbackSummary` and `max_reply`. When this ran, `contracts/generated/ts/openapi.ts` did not contain `FeedbackSummary` or `max_reply` yet: the backend agent's regeneration had not landed, and `FeedbackPage.items` was still `Feedback[]`. All behavioural tests pass, including the 4 new ones for findings 7, 8 and 10. The orchestrator should rerun this after generation. If the generator emits `FeedbackSummary` as anything other than a plain `FeedbackSummary: { … }` block (for example `allOf` → `WithRequired<…> & {`), the `schemaBody` regex in `feedbackApi.test.ts` will need that shape.

`npm run check:fe`: pass (eslint 0, `[fe-tokens] OK`, `[fe-i18n] OK`, `tsc --noEmit` and the e2e tsc clean).
