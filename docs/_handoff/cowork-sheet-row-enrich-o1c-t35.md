# cowork-sheet-row-enrich O1c — T-35 done (R-20: a page that never opened)

> Spec R-20 / T-35. Branch `feat/datnm11/cowork-background-page-read`, worktree `wt-bg`. Built on the uncommitted Rev 7 (O1c) tree. No commit, no deploy.

## Problem (real app test)
The VPN blocked tiktok.com. Chrome showed its own network error page: `location.href` = `chrome-error://chromewebdata/`, title "www.tiktok.com", `ERR_TIMED_OUT`. Because the URL was not http(s), the capture had no `captured-url` line. The step still "succeeded" and uploaded that page. The server read it as `page_no_data` and wrote "trang không có dữ liệu (bị chặn hoặc yêu cầu đăng nhập)", which names the wrong cause.

## Detection rule (extension)
In the **same evaluate that reads the page**, `capture_page` checks `location.protocol === "chrome-error:"` (`UNREACHABLE_PAGE_PROTOCOL`). If it matches, the step is refused as `step_<seq>_page_unreachable`: no Blob, no `<a download>`, no chunk, no download wait.

- Only this one scheme is refused. **Other non-http(s) pages (`about:blank`, `file:`, `data:`) are captured exactly as before.** Existing tests pin that contract (`replay-capture.test.ts` "writes no first line for a page at %s"; the native empty page at `about:blank`).
- Why not "any non-http(s) page after an http(s) navigate": the capture step does not know the navigate target, and the contract above already allows those pages. `chrome-error:` is the scheme Chromium itself uses (Chrome and Edge) for every `net::ERR_*` load failure. That includes DNS failure, timeout, refused, reset, and VPN/proxy blocks. I confirmed it in real Chrome for Testing in Scenario E below.
- The rule lives once, in `CAPTURED_LINE_SOURCE` (`capture.ts:60-63`), which both paths already share. Each path returns early on `unreachable`.

## Traced path (each hop)
| # | Hop | file:line |
|---|---|---|
| 1 | Shared in-page source: declares `unreachable` | `apps/cowork-extension/src/capture.ts:60-63` |
| 2a | Download path: the evaluate returns `{unreachable:true}` before any Blob; refusal `step_<seq>_page_unreachable` | `capture.ts:111`, `capture.ts:83-88` |
| 2b | Native path: the by-reference evaluate returns `{unreachable:true}`; the size call reads `this.unreachable`; returns `"unreachable"` before any piece is read; refusal with no chunk | `capture-native.ts:123`, `:135-142`, `:64-66` |
| 3 | `saveArtifact` passes `{refused}` through unchanged | `artifact.ts:22-48` |
| 4 | Replay loop: `{status:"failed", reason: saved.refused}`; `replay.done` adds `failed_step_seq` | `replay.ts:305-307` |
| 5 | Host reads `replay.done` failed: `ExtensionOutcome::Failed{reason}` (raw code, no filter on this path) | `apps/cowork/src-tauri/src/jobs.rs:514` |
| 6 | Host `browser_job::finish`: `Outcome::failed(reason)` → `job.error`, status Failed, no `result_ref` | `browser_job.rs:148`, `jobs.rs:325` |
| 6' | (replay_test kind only) `reason_code` allow-list: the `step_` family already passes, so this is **not** collapsed to `reason_unparseable`. No change needed; now pinned by a test. | `test_replay.rs:66-80, 229-245` |
| 7 | Server: a failed edge job raises `"Bước chạy trên máy thất bại: <error>"` | `services/runtime/activities/_edge_outcome.py:148` |
| 8 | Map collect: `failure_reason` takes the code-shaped message tail ⇒ row `{map_item_failed, reason}` ⇒ `__read_reason` | `services/runtime/map_items.py:315-333, 359`; `map_step.py:462` |
| 9 | Breaker: `row_failure` counts any `FAILED_KEY` row (this code is not excluded) | `map_items.py:292-307` |
| 10 | Note text: `reason_text` tail-matches `step_<n>_<code>` ⇒ `REASON_TEXT["page_unreachable"]` | `services/runtime/report_delivery/template_update.py:104, 123-132, 251` |

The only production changes are in hops 1, 2a, 2b (extension) and 10 (the one new `REASON_TEXT` entry). The host and the server mapping were already generic. They are now pinned by tests.

## Files changed
| File | Change |
|---|---|
| `apps/cowork-extension/src/capture.ts` | `UNREACHABLE_PAGE_PROTOCOL`, `PAGE_UNREACHABLE`, `unreachable` in `CAPTURED_LINE_SOURCE`, download-path refusal |
| `apps/cowork-extension/src/capture-native.ts` | native-path refusal (no piece read, no chunk) |
| `apps/cowork-extension/tests/replay-capture.test.ts` | +1 test (download path: refused, no click, no download wait) |
| `apps/cowork-extension/tests/replay-capture-native.test.ts` | +1 test (native: refused, 0 chunks, 0 piece reads, object released) |
| `apps/cowork-extension/tests/e2e/native-capture-e2e.mjs` | + Scenario E `runUnreachableCaptureScenario` (closed local port, both paths) |
| `apps/cowork-extension/tests/e2e/browser-e2e.mjs` | calls Scenario E after D |
| `apps/cowork/src-tauri/src/browser_job_tests.rs` | +1 test: `step_1_page_unreachable` reaches `job.error` unchanged, Failed, nothing uploaded or written |
| `apps/cowork/src-tauri/src/test_replay_tests.rs` | `reason_code` keeps `step_2_page_unreachable` / `step_2_capture_too_large` |
| `services/runtime/report_delivery/template_update.py` | `REASON_TEXT["page_unreachable"]` = "không mở được trang (mạng/VPN chặn hoặc trang không phản hồi)" |
| `services/tests/test_template_update.py` | exact text for `step_1_page_unreachable` and `page_unreachable` |
| `services/tests/test_map_rows_from_input.py` | +1 test: `raise_for` → `failure_reason` → `reason_text` → `row_failure` |

## Tests (real output)
- Extension: `npx vitest run` gives **319 passed**. `tsc --noEmit -p .` OK. `eslint . --max-warnings=0` OK.
- Red-when-removed (extension): with detection disabled, both new tests fail (2 failed / 29 passed in the two capture files).
- Real-browser E2E: `bash scripts/e2e/device_browser_e2e.sh` gives **84/84** (replay 41/41, record 43/43), exit 0. Scenario E:
  - `E (native)`: `{"status":"failed","reason":"step_2_page_unreachable","failed_step_seq":2}` · 181 ms · chunks=0 · downloads +0 · files +0
  - `E (download)`: same reason · 183 ms · chunks=0 · downloads +0 · files +0
- Host: `cargo test` gives **499 passed** (lib), plus 21 + 9 + 1 + 12 integration tests, all ok. `cargo clippy --all-targets -- -D warnings` is clean.
- Red-when-removed (host): when the Failed arm collapses the reason to `reason_unparseable`, the new test FAILS.
- Server: `pytest test_template_update.py test_map_rows_from_input.py test_row_enrich_stage4.py -n 0` gives **102 passed, 1 skipped**. `ruff` is clean.
- Red-when-removed (server): with the `REASON_TEXT` entry removed, 2 tests fail.
- The extension is rebuilt (build-id `0871291cbf9a`) and rsynced to `agentos/apps/cowork-extension/dist/`. Reload the unpacked extension in Chrome to pick it up.

## Redeploy
- **worker** only: `REASON_TEXT` is used by `report_delivery/template_update.py` at run time in the Temporal worker. The api is unchanged by T-35.
- Cowork host: the binary only gained tests, so no host code changed for T-35.
- Extension: reload from the synced `dist/`.

## Not done / notes
- Spec §Tasks T-35 is left ⬜, like T-31..T-34. It becomes ✅ after B's real-app test (T-34 style: a VPN-blocked link should show "không mở được trang (mạng/VPN chặn hoặc trang không phản hồi)" with no `result_ref`).
- Timing: an unreachable page that ends in a timeout (like the VPN case, about 30 s) still waits for Chrome to give up. Only then does the capture see `chrome-error:`. This change does not shorten that wait.
