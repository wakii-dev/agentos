# cowork-sheet-row-enrich — Stage 1 · agent A done (extension: H1 `capture_page` + H2 effect + capture-only login exemption)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md` · reads `…-stage-0-done.md`.
> Date 2026-10-25 · branch `feat/datnm11/cowork-social-engagement-automation` · no commit / push / stash.
> Harness components: **Tool** (replay action `capture_page`), **Governance** (H2 read/write classification, login stop), **Validation** (the server checks the saved page instead of the extension's login stop).

## 1. Files changed (all under `apps/cowork-extension/`)

| File | Change |
|---|---|
| `src/steps.ts` | `capture_page` added to `RECORDED_ACTIONS` (same order as the Python enum). `Step.filename?`. New exports: `CAPTURE_DEFAULT_FILENAME = "page.html"`, `FILENAME_MAX_CHARS = 200`, `isBareFilename()`, `CAPTURE_ONLY_ACTIONS`, **`isCaptureOnly(steps)`** (next to `replayStartIndex`). `parseStep` validates `filename` on any step (schema property is top-level) ⇒ `step_<index>_filename`. |
| `src/capture.ts` | **new** (84 LOC) — `MAX_CAPTURE_BYTES = 12 * 1024 * 1024`, `capturePage(session, step, watcher, timeoutMs)`. Split out because `replay.ts` was at 477/500 LOC. |
| `src/replay.ts` | `capture_page` in `REPLAYABLE_ACTIONS`; `case "download": case "capture_page":` share one block (same watcher check, same `DOWNLOAD_TIMEOUT_MS`, same `step_<seq>_download_timeout`); login probe skipped when `isCaptureOnly(options.steps)`. Header doc updated. 491 LOC. |
| `src/record-report.ts` | `classifyRecording` = H2 (`READ_ACTIONS` exported); doc comment rewritten. `readReportedStep` now drops a page-reported `capture_page` (see §4). |
| `tests/replay-capture.test.ts` | **new** — 9 tests. |
| `tests/steps.test.ts` | +1 schema-pin test, +7 `filename` refusals, +1 accept test, +8 `isCaptureOnly` cases. |
| `tests/record-effect.test.ts` | classify table rewritten for H2 (18 cases). |
| `tests/record.test.ts` | +1 (page cannot report `capture_page`). |
| `tests/record-session.test.ts` | 1 existing plumbing test changed: its "read" recording was `click + download`, which is `write` under H2 — now `read_text + download` (the test's point, "the effect reaches the host", is unchanged). |
| `tests/e2e/browser-e2e.mjs` | Scenario C: public `/post` page with a password field + marker; `navigate → capture_page{filename}` in a REAL Chromium. |

## 2. Exact behaviour

### `capture_page` replay (H1)
1. `options.downloads` missing ⇒ `{status:"failed", reason:"download_watcher_missing"}` (checked BEFORE saving anything — same as `download`).
2. One `Runtime.evaluate` in the page: `new Blob([document.documentElement.outerHTML], {type:"text/html"})`.
   - `blob.size > MAX_CAPTURE_BYTES` (bytes, UTF-8; bound inclusive) ⇒ no link, no wait ⇒ **`step_<seq>_capture_too_large`**.
   - else `URL.createObjectURL`, temporary hidden `<a download="<filename|page.html>">` appended to `body` (or `documentElement`), `click()`, removed.
   - page answered nothing usable (no url, not over size) ⇒ **`step_<seq>_capture_failed`** (one extra code beyond the brief; avoids mislabelling and avoids waiting for a download nobody started).
   - page exception ⇒ existing `CdpError` path ⇒ `reason:"page_exception"` + `failed_step_seq`.
3. `watcher.waitForCompleted(DOWNLOAD_TIMEOUT_MS)` (180 s) — the very watcher `replay-job.ts` creates for `download`. `null` ⇒ **`step_<seq>_download_timeout`**.
4. `URL.revokeObjectURL(url)` in a `finally` (after success OR timeout), best effort.
5. Outcome on success: `download` = the same `CompletedDownload {id, path, bytes}` a `download` step reports. No new field, no new host message.

### Capture-only login exemption
`isCaptureOnly(steps)` ⇔ the steps after the login marker (`replayStartIndex`) are all in `{navigate, wait, capture_page}` **and at least one is `capture_page`**. Then `detectLogin` is not called at all in that replay. Every other recording: unchanged, byte-for-byte (same probe, same `login_required{system, at_seq}`).
- Autonomous decision: "≥1 `capture_page`" is stricter than the H1 sentence ("only navigate|wait|capture_page"). A navigate/wait-only recording saves nothing, so there is no server check to replace the stop — it keeps today's login stop (pinned by test). Server/host side deriving "capture-only" should use the same predicate.
- Account checks (`runAccountChecks`) still run on capture-only recordings.

### H2 `classifyRecording`
`read` ⇔ ≥1 replayed step, every replayed step ∈ `{navigate, wait, hover, read_text, download, capture_page}`, none `submits:true`; else `write`. Empty / marker-only ⇒ `write`.

## 3. What host / server must know

1. **[must, host — Stage 2 F2 / `jobs.rs`]** `apps/cowork/src-tauri/src/jobs.rs::RECORDED_ACTIONS` does NOT contain `capture_page`; `validate_steps` refuses it with `step_<i>_action:capture_page`, so a capture job never reaches the extension until that list gains it (and its pin test `tests/native_bridge.rs` will already be red since Stage 0 changed the Python enum). The outcome for `capture_page` is identical to a `download` outcome, so `bridge.rs`/`downloads::accept_downloaded` need no new shape. Check whether the host also matches `filename_pattern`/the file name — `capture_page` carries `filename`, not `filename_pattern`.
2. **[behaviour change, H2 — please confirm with B]** `click` now makes a recording `write`. The previous rule classified `navigate → click "Tải về" → download` as **read**; it is now **write** (fail-closed: such recordings pause for confirmation before their commit point). Only affects classification computed at record time (`sw.ts` `record.done.effect`); stored `skill_recordings.effect` values are untouched. The server side of H2 (`devices/recording_effect.py` / `_device_source.py::proposed_effect`) must use the same rule or the two disagree.
3. The saved file's name in the person's Downloads is the step's `filename` (default `page.html`); Chrome may uniquify it (`page (1).html`) — the host must use the reported `path`, not the name (as for `download`).
4. One replay = one download watcher, which stops after its first completed download (pre-existing). A recording with two `download`/`capture_page` steps only gets the first — the platform-made recording is `navigate ${url}` + ONE `capture_page`, so this is fine for O1.
5. `probe.ts` (session probe) still runs `detectLogin` unconditionally; if the host probes the session before a capture-only job, it must not treat `login_required` from the probe as blocking for capture-only jobs (not changed here — out of my file list).

## 4. Outside the brief (small, in my files)
- `readReportedStep` drops `{action:"capture_page"}` coming from the page during recording: otherwise any page could inject a step that makes the replay save and upload its HTML (and, alone, opt the recording out of the login stop). Test `record.test.ts` "never takes a capture_page from the page". Other actions a page may report are unchanged (pre-existing; e.g. a page can still report `download`/`navigate`) — orchestrator may want a TECHDEBT line for a page-reportable allowlist.

## 5. Evidence

Baseline before edits: `Tests 1 failed | 231 passed (232)` — the 1 = `steps.test.ts` enum pin, red since Stage 0 added `capture_page` to the Python schema.

Exit gate:
```
$ export PATH=$HOME/.nvm/versions/node/v20.20.2/bin:$PATH; cd apps/cowork-extension && npm test && npm run typecheck && npm run lint
 Test Files  15 passed (15)
      Tests  267 passed (267)
> tsc --noEmit                      (clean)
> eslint . --max-warnings=0         (clean)
```
+35 tests (232 → 267).

Red-when-removed (each change reverted temporarily, then restored and `cmp`-verified):
| Removed | Red |
|---|---|
| `capture_page` from `REPLAYABLE_ACTIONS` | 7 (replay-capture) |
| login exemption (`checkLogin = true`) | 1 ("not stopped by a password field") |
| in-page size check | 1 ("refuses a page above MAX_CAPTURE_BYTES") |
| old classifier | 6 (5 table rows + record-session plumbing) |
| `readReportedStep` capture_page guard | 1 |
| `filename` validation | 7 (refusal rows) |

Real browser (`bash scripts/e2e/device_browser_e2e.sh` lane; run via a scratchpad wrapper that points Playwright at the cached Chrome for Testing build 1248 because the ui-v2 Playwright pins build 1223, which is not downloaded on this machine — `npx playwright install` in `services/ui-v2` makes the plain script work):
```
[PASS] mất phiên giữa replay ⇒ báo login_required … "at_seq":2          (unchanged: scenario C placed after it)
[PASS] capture_page: trình duyệt tải tệp với ĐÚNG tên bước đặt (filename) — e2e-dev-post.html
[PASS] capture_page: trang có ô mật khẩu vẫn LƯU được (capture-only không dừng login) — {"status":"success","download":{"id":3,"path":"…","bytes":207},"steps_run":2,"steps_skipped":0}
[PASS] capture_page: tệp HTML trên đĩa chứa đúng nội dung trang (marker)
replay 20/20 · record 43/43
63/63 checks passed
```
This proves in real Chrome that a blob `<a download>` click from a `Runtime.evaluate` is seen by `chrome.downloads` (`onCreated` → `complete`) and reported with an absolute path + byte size the host can verify.

Sizes: `replay.ts` 491, `steps.ts` 315, `capture.ts` 84, `record-report.ts` 134 (budget 500); tests ≤ 444 (budget 800). No new dependency.

## 6. H2 correction (coordinator, 2026-10-25) — supersedes §2 "H2" and §3 item 2

The orchestrator's H2 ("no `click`") was too strict: it turned existing `navigate → click "Tải về" → download` recordings into `write`. Corrected rule, implemented in `src/record-report.ts::classifyRecording` only:

**`read` ⇔ (a) no `input`/`select` step, (b) no step with `submits === true`, (c) at least one of `download` / `read_text` / `capture_page`** (exported as `ARTIFACT_ACTIONS`; `READ_ACTIONS` removed). Clicks, navigate, wait, hover are allowed as before. Everything else `write`. Still over the steps after the login marker.

- click + download ⇒ **read** (as before this stage) · read_text-only ⇒ **read** (new, R-5) · capture-only ⇒ **read** (new) · click + read_text / click + capture_page ⇒ **read** · input + read_text ⇒ write · submit marker ⇒ write · navigate-only / clicks-only (nothing produced) ⇒ write · empty ⇒ write.
- Like the pre-stage rule, only `input`/`select`/`submits` exclude: a `new_page`/`close_page`/`wait_manual` step does not by itself make it `write` (it is refused at replay anyway). Taken literally from (a)–(c).
- `tests/record-session.test.ts` plumbing test restored to `click + download` ⇒ read — the file is now identical to HEAD (`git diff --stat` empty).
- `tests/record-effect.test.ts` table rewritten: 21 cases.
- §3 item 2 is void: no behaviour change for existing click+download recordings. The server side of H2 (`recording_effect.py` / `_device_source.py::proposed_effect`) must use this same corrected rule.
- Nothing else from §1–§5 changed (capture_page replay, capture-only login exemption, recorder guard, E2E scenario C all kept).

Exit gate (re-run):
```
$ export PATH=$HOME/.nvm/versions/node/v20.20.2/bin:$PATH; cd apps/cowork-extension && npm test && npm run typecheck && npm run lint
 Test Files  15 passed (15)
      Tests  270 passed (270)
> tsc --noEmit                      (clean)
> eslint . --max-warnings=0         (clean)
```
Red-when-removed (reverted temporarily, restored, `cmp` ok):
| Removed | Red |
|---|---|
| back to the pre-stage rule (download required, read_text ⇒ write) | 5 (read-back only, click + read-back, capture-only, click + capture_page, read-back + download) |
| (c) "produces something" | 4 (navigation only, clicks only, marker-only, empty) |
| (a) "fills nothing" | 4 (input + read-back, input + capture_page, select + download, fields + SPA "Lưu") |
