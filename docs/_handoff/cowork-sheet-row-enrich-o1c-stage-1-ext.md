# cowork-sheet-row-enrich O1c — Stage 1 EXT done (T-31)

> Contract: H12 in `cowork-sheet-row-enrich-o1c.md`. Branch `feat/datnm11/cowork-background-page-read`, worktree `wt-bg`. No commit, no deploy.

## Files
| File | Change |
|---|---|
| `apps/cowork-extension/src/capture-native.ts` | **new**: `capturePageNative`, `CAPTURE_CHUNK_BYTES = 716_800`, `READ_PIECE_UNITS = 262_144`, `encodeCapture` / `sliceCapture` / `base64`, types `CaptureChunk`, `CaptureDescriptor`, `ChunkSink` |
| `apps/cowork-extension/src/artifact.ts` | **new**: `saveArtifact`. This is the `download` / `capture_page` step body moved out of `replay.ts` (which is at 491/500 LOC). The download path inside it is unchanged. |
| `apps/cowork-extension/src/capture.ts` | First line pulled out into `CAPTURED_LINE_SOURCE`, which both paths share. The bytes the download path writes are unchanged. |
| `apps/cowork-extension/src/replay.ts` | `ReplayOptions.captureChunks`; `capture?` on the success outcome and on `ReplayPause`; `artifactOf()`, so an outcome never carries an `undefined` artifact key |
| `apps/cowork-extension/src/replay-job.ts` | Reads `capture` (`invalid_capture`); sends chunks with `replay.chunk`; the paused job keeps `nativeCapture` |
| `apps/cowork-extension/src/host-input.ts` | `NATIVE_CAPTURE = "native"`, `readCapture` |
| `apps/cowork-extension/src/native.ts` | `"replay.chunk"` appended last to `EXTENSION_MESSAGE_TYPES`, with no comment inside the list (see Notes) |
| `apps/cowork-extension/src/cdp.ts` | `attachJobWindow` → `createJobWindow`: minimized, with a fallback |
| `tests/replay-capture-native.test.ts` | **new**: 14 tests |
| `tests/replay-capture-host.test.ts` | **new**: 11 tests, driven through `handleHostMessage` |
| `tests/fake-page.ts` | **new**: fakes evaluate-by-reference, `callFunctionOn` and `releaseObject`. Values returned by value go through `toWellFormed()`, the way Chrome's UTF-8 transport treats them. |
| `tests/fake-chrome.ts` | `command` hook, `windowsUpdated`, `rejectWindowState` |
| `tests/replay-window.test.ts` | Line 76: assertion changed from "unfocused" to "minimized" (`state:"minimized"`, the one assertion change H12 allows). Added 1 fallback test. |
| `tests/native.test.ts` | `rustList` ignores `//` comments. Reason: the HOST agent put a comment inside the Rust list. No assertion changed. |

## Messages sent (extension → host)
- `replay.start` accepts `capture`:
  - absent ⇒ the old download path (R-19);
  - `"native"` ⇒ the chunk path;
  - any other value ⇒ `replay.done {status:"failed", reason:"invalid_capture"}`, sent before any window opens or debugger attaches.
- For each chunk: `{"index":i,"total":n,"data":"<std base64, padded>","v":1,"id":"<request id>","type":"replay.chunk"}`.
  - Sent in index order 0..n-1, all before `replay.done`.
  - `id` is the `replay.start` id. In the resume case it is the `replay.resume` id instead, because that `replay.done` is the one that carries `capture` (see Deviations).
- On success: `replay.done {"status":"success","capture":{"filename":"page.html"|step.filename,"bytes":N,"sha256":"<64 lowercase hex>","chunks":n},"steps_run":…,"steps_skipped":…}`. It has no `download` key. Tested via `"download" in done === false`.
- Page over 12 MiB (12 582 912 bytes) ⇒ no chunk is sent, and the step fails with `replay.done {status:"failed", reason:"step_<seq>_capture_too_large", failed_step_seq}`.
- **Frame size for a full 700 KiB chunk:** the base64 `data` is 955 736 chars (asserted in the test). The whole frame is about 955 820 bytes as JSON, under 1 MiB (1 048 576); the test asserts `< 1 MiB` on `JSON.stringify(frame)`.

## How the big string is read from the page
1. **One** `Runtime.evaluate` with `returnByValue:false`. It builds `text = (line + document.documentElement.outerHTML).toWellFormed()`, where `line` comes from the same `CAPTURED_LINE_SOURCE` as O1, and returns `{text, length, bytes: new Blob([text]).size}` **by reference** (`objectId`). Nothing is put on the page's globals.
2. `Runtime.callFunctionOn` reads `{length, bytes}` by value. If `bytes > MAX` ⇒ refuse right away; no piece is read (tested).
3. The text is read in pieces of at most `READ_PIECE_UNITS` (262 144) UTF-16 units with `callFunctionOn(PIECE_FUNCTION, [start, units])` and `returnByValue:true`. That is at most about 1.5 MB of JSON per answer.
   - A piece never ends on a high surrogate. Reason: Chrome's transport would turn the two halves of a split pair into two U+FFFD. The test reproduces this.
4. `Runtime.releaseObject` runs in `finally`.
5. In the extension:
   - join the pieces, apply `toWellFormed()`, `TextEncoder` to UTF-8;
   - check MAX again, fail closed;
   - compute `crypto.subtle` SHA-256 over all the bytes **before** any chunk is sent;
   - slice into 716 800-byte pieces (an empty page gives `[empty]`), base64 each one (`btoa` in 32 KiB blocks), and post.

   The hash is computed in the service worker, not in the page, because `crypto.subtle` is not available on http pages.

## Window (R-17)
- `chrome.windows.create({url:"about:blank", state:"minimized", type:"normal"})`.
- If that create rejects: log a warning, then `create({url, focused:false, type:"normal"})` and `windows.update(id, {state:"minimized"})`.
- If the update also fails: log a warning and run the job behind the person's window, not minimized.
- Closing the window is unchanged. `openRecordingTab` is unchanged.

## Tests
- Before: 16 files, 291 tests, all green.
- After: 18 files, **317 tests, all green**. That is 26 new: 14 native-capture, 11 host-level, 1 window fallback.
- Exit gate, all green (real output):
  - `npx vitest run` → 18 passed / 317 passed
  - `npx tsc --noEmit -p .` → OK
  - `npx eslint . --max-warnings=0` → OK
  - `npm run build` → `dist/sw.js 78.6kb`, build-id 0871291cbf9a
- Red-when-removed was checked by mutation; each mutation below made ≥1 test fail:
  - surrogate guard
  - empty-page chunk
  - chunk size (716 801)
  - page-side cap
  - sha
  - strict flag
  - native path
  - `state:"minimized"`
  - fallback `update`
  - resume sink
  - never-both
- The extension-side re-check of MAX is defence in depth. It cannot be isolated from the page-side check, because the page computes the size.
- Sizes are all under budget (500 LOC):
  - `replay.ts` 491
  - `capture-native.ts` 193
  - `cdp.ts` 320
  - `replay-job.ts` 274
  - none of these files is in `scripts/.code-health-size-baseline.tsv`

## Deviations / notes for orchestrator
- **Chunk id on resume:** the chunks use the id of the instruction whose `replay.done` carries `capture`. On a start that is the `replay.start` id, as H12 says. On a paused job's second half it is the `replay.resume` id.
  - Capture-only recordings never pause, so in practice this is always the start id.
  - The HOST should assemble per pending request id, which already covers both cases.
- **Several artifacts in one job:** the last one wins, as before (a capture after a download replaces it, and the other way round). `replay.done` never carries both (tested).
  - Edge case: two `capture_page` steps in one native job would send two chunk series. The host would reject the second `index:0` as `capture_chunk_invalid`. That is fail-loud, not silent. No current recording has two capture steps.
- **Cross-side pin:**
  - `native.ts` has no comment inside its list. The Rust `ts_list` parser does not strip comments.
  - The host's `native.rs` list has a `//` comment inside it. I made the TS `rustList` parser drop `//` comments, so `native.test.ts` is green.
  - The HOST agent's `ts_list` is fine with `native.ts` as it is now (checked by running the same split logic).
- No other deviation from H12.
