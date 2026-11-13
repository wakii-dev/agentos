# debt-2026-10-28 — extension input read-back (TD-2211) — done

Branch `fix/extension-input-readback` (off `origin/ci` @ 1db0be82), worktree
`tmp/wt-extension-input-readback`. Nothing committed (the orchestrator commits).

## TD-2211 — MV3 replayer types into an input without clearing or reading it back (P1)

**Verdict:** fixed in code + unit tests. A real-browser check is still needed (see the end).

**Root cause:** `apps/cowork-extension/src/replay.ts` (old lines 439-441, `act()` case `"input"`):
click → CDP `Input.insertText` → `fireChange`. No clear, no read-back. A date picker that already
held a default date kept it (or got the new text appended at the caret), and the step reported
success. Nothing in the design checked that the field holds the requested value, so a wrong date
range could be searched/downloaded with no signal.

**Fix (generic tier: every `input` replay step, no per-portal code):**
- `src/input-fill.ts` (new) — `fillInput()`: for each candidate: trusted click → clear (native
  `value` setter + `input`/`change`, applied to the recorded control and to whatever the click
  focused, e.g. a picker's popup input; then `select()`) → `Input.insertText` → `input`/`change`
  → read the recorded control back (`value`, or `innerText` for contenteditable; a wrapper
  resolves to its first `input, textarea`).
  - Date value: semantic compare — the same day in another format passes, a trailing time is
    ignored, the typed format is tried first (dd/mm vs mm/dd). On mismatch the next format is tried
    (as given → ISO → dd/mm/yyyy → dd-mm-yyyy → yyyy/mm/dd). No candidate matched ⇒ the field is
    cleared and the step fails `step_<seq>_date_readback_mismatch`.
  - Free text: the trimmed read-back must equal the trimmed value, one attempt only; otherwise the
    field is cleared and the step fails `step_<seq>_input_readback_mismatch`. A field that cannot
    be read at all fails with the same code.
  - The reason never carries the value. A sensitive field is checked inside the page/extension the
    same way, and its value never leaves.
- `src/dates.ts` (new) — a pure port of `services/runtime/replay/dates.py` (TD-0237, worktree
  `wt-replay-date-readback`): the same parse order, render order, `readbackIsDate` rule and
  candidate ordering. Not ported: `prefer_fmt` (caching the format that won for the next field of
  a linked range picker). Proposed follow-up below.
- `src/replay.ts` — the `input` case calls `fillInput` and maps a refusal to
  `{status:"failed", reason}`. The existing loop adds `failed_step_seq`. `fireChange` moved to
  `input-fill.ts`, its only user. 491 → 478 LOC.

**Boundary (reason code → host → server → UI):** the failure travels through the existing
`ReplayOutcome.failed.reason` path. The host (`apps/cowork/src-tauri/src/test_replay.rs`
`REASON_PREFIXES`) passes any `step_`-prefixed code. The server
(`services/runtime/devices/replay_test_ingest.py::reason_code`) only checks the shape
`^[a-z0-9_:.-]{1,128}$`. `reason_code` in `contracts/` is a free string, not an enum. So **no
contract, host or server change was needed** and no regen was run. The only consumer-side change:
two Vietnamese labels in `services/ui-v2/src/lib/deviceTestReplayApi.ts` `FAILURE_CODE_LABELS`
(`date_readback_mismatch`, `input_readback_mismatch`). Without them the UI showed only the
generic "Lỗi trên máy … (mã: …)". This is label copy in a lib map, not a screen change. The user
guide has no list of failure codes (grep found none), so the guides were not touched.

**Files changed:**
- `apps/cowork-extension/src/input-fill.ts` (new, 143)
- `apps/cowork-extension/src/dates.ts` (new, 133)
- `apps/cowork-extension/src/replay.ts` (478)
- `apps/cowork-extension/tests/replay-input-readback.test.ts` (new, 138)
- `apps/cowork-extension/tests/fake-cdp.ts` (141): the fake now models the typed field. `insertText` appends, and the `input-fill` clear/read-back probes act on it. New `page({field:{keeps|shows}})` option.
- `apps/cowork-extension/tests/fake-chrome.ts` (218): same field model.
- `apps/cowork-extension/tests/replay-pause.test.ts` (231) and `tests/teach-replay.test.ts` (307): evaluator wrappers forward the field. No assertion changed.
- `services/ui-v2/src/lib/deviceTestReplayApi.ts` (198) and `.test.ts` (59)

All files are within budget (.ts ≤ 500, tests ≤ 800).

**Tests:**
- Extension: `npm run typecheck` clean. `npx vitest run`: **330 passed / 19 files** (was 319; +11 new).
- eslint `--max-warnings=0` on all changed extension files: clean. `npm run build`: OK.
- ui-v2: `vitest run src/lib/deviceTestReplayApi.test.ts`: 5 passed. `tsc --noEmit`: clean. eslint on both files: clean.
- New cases:
  - pre-filled default date ⇒ `step_3_date_readback_mismatch`, all 4 formats tried, field cleared last
  - same date shown in another format ⇒ pass
  - trailing time ⇒ pass
  - ISO-only picker ⇒ pass on the 2nd candidate
  - field cleared before typing (order `clear, type`; no append)
  - free-text mismatch ⇒ `step_3_input_readback_mismatch`, no retry, value not echoed
  - whitespace-only difference ⇒ pass
  - unreadable field ⇒ fail
  - `dates.ts` units: invalid day, dd/mm vs mm/dd, candidate order

**Red-when-reverted (run 2026-10-28):**
- Original `replay.ts` restored (type-only): `tests/replay-input-readback.test.ts` gives **5 failed | 6 passed**. The failures are default date, ISO-only retry, clear-before-type, free-text mismatch and unreadable field. The 6 that still pass are the cases where plain typing happens to work, plus the pure `dates.ts` units.
- Only the clear-before-type removed from `fillInput`: **2 failed** (clear-before-type, ISO-only retry), 9 passed.
- Restored: 330/330 green.

**Still needs a real-browser check (cannot be proven with the fake CDP):**
1. Ant Design date / range pickers on a real portal. Check that the native-setter clear plus `select()` empties a controlled React input, and that `Input.insertText` then commits without Enter. The Python replayer presses Enter; the extension deliberately does not, to avoid submitting forms. If a picker commits only on Enter or blur, the step now **fails loud** (`date_readback_mismatch`) instead of silently keeping the default. That is the intended behaviour, but such portals would then need an explicit commit step.
2. Ant v3 readonly trigger plus popup input. The clear covers `document.activeElement` after the click. Check that the trigger value reads back after commit.
3. Native `<input type="date">`: `insertText` probably does not fill it. It will now fail loud rather than pass.
4. Masked or formatting inputs (currency `1.000`, phone masks): the free-text exact compare fails them. B asked for exact ("cần kiểm chính xác"), but recordings that hit this will surface as `input_readback_mismatch`.
5. Linked range pickers where typing the wrong format into "to" resets "from". This is the case `prefer_fmt` covers on the server side and the extension does not port it.

## Proposed ledger text

- **TD-2211** → `Done (fix/extension-input-readback: src/input-fill.ts + src/dates.ts — clear → type → read back → verify for every input step; date semantic compare ported from dates.py; fail loud step_<seq>_date_readback_mismatch / input_readback_mismatch; 330/330 extension vitest, red-when-reverted 5/11; real-browser check of Ant pickers pending)`.
- **New P2 (proposed):** extension `fillInput` does not carry the winning date format to the next date field (`prefer_fmt` in `services/runtime/replay/dates.py`). A linked range picker may reset "from" when "to" is first typed in the wrong format. That case now fails loud rather than silently, but it is a false failure. Fix: return the winning format from `fillInput` and pass it through `runLoop` to the next `input` step.
