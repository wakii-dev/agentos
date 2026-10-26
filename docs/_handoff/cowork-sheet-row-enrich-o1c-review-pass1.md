# cowork-sheet-row-enrich O1c — Senior review, Pass 1 (2026-10-25)

> Scope: spec Rev 7 (R-17, R-18, R-19; T-30 to T-34; H12). Diff: `git diff origin/ci` plus the untracked files in the
> `wt-bg` worktree, branch `feat/datnm11/cowork-background-page-read`. Not committed, not deployed, the app was not run.

**Verdict: SẴN SÀNG for T-34**, meaning B's test of the real app.
- 0 P0, 0 P1.
- 2 P2 found and patched, each with a test that goes red when the fix is removed.
- 6 P3: 5 are accepted, 1 is logged (TD-1935).

## Findings

| Sev | File:line | Issue | Action |
|---|---|---|---|
| P2 | `apps/cowork/src-tauri/src/bridge/capture.rs` `request_capture_in` | **Buffer leak when a job is aborted.** The assembly was removed only after `request_as(...).await` returned. A job dropped mid-request (unlink or revoke, via `channel::Running::abort_all` → `handle.abort()`) left its `captures[id]` in the bridge for the life of the app. The `pending[id]` entry also survives the abort (that part is on `ci` already), so the routing still treated the id as owed and the orphan buffer kept taking chunks, up to 12 MiB. | **Patched.** Added a `Registered` drop guard: the entry is removed once, either by `take()` when the request answers or on drop. Drop never panics on a poisoned lock. New test `an_aborted_request_leaves_no_buffer_behind`: it aborts mid-capture, then checks that the map is empty and that a late chunk is counted as an orphan. Proven RED with the drop body emptied (fails at `capture.rs:304`). |
| P2 | `apps/cowork/src-tauri/src/write_confirm_run.rs:80` | `body.remove(CAPTURE_KEY)` had no test. That removal keeps the confirm (pause/resume) path on downloads. If it were dropped, chunks would go under the start id while `capture` arrives under the resume id, and every confirmed page-read job would fail `capture_mismatch`. | **Patched.** New test in `write_confirm_run_tests.rs`: `a_confirmed_submit_reads_its_page_through_downloads_not_chunks` (a fixture with a `capture_page` step; the `replay.start` the extension receives has no `capture`). Proven RED with the removal commented out. |
| P3 | `bridge.rs` `request_as` | The `pending[id]` waiter is not removed when the future is dropped. This is on `ci` already and not part of R-17..R-19. | Ledger **TD-1935**: use the same drop guard. |
| P3 | `jobs/native_capture.rs` `Assembly::accept` | `Vec` doubling can reserve up to ~16 MiB of capacity for a 12 MiB page. The data held is still capped exactly at 12 MiB, and each frame is ≤ 1 MiB before allocation (`read_frame`). | Accepted. |
| P3 | `jobs/native_capture.rs` | Chunk flood: empty `data:""` chunks with a huge `total` are accepted one after another. Memory does not grow, and the flood is bounded by `REQUEST_TIMEOUT` (15 min) and by the frames of the pinned extension origin. | Accepted. |
| P3 | `native.rs:218` | A frame over 1 MiB still closes the connection (`TooLarge` breaks the `serve_connection` loop and makes the relay exit). This is on `ci` already. The new path never builds such a frame: a full chunk frame is 955 823 B, pinned by `native_capture_bridge.rs` and measured in E2E D. | Accepted (no change needed for R-18). |
| P3 | `artifact.ts` / `replay.ts` | In a recording that runs `capture_page` and then `download`, the download wins, so the host fails `capture_mismatch` (it got chunks but no `capture`). Before Rev 7 the same recording succeeded with the download. A recording with two `capture_page` steps fails `capture_chunk_invalid` (stage-1 known limit). Both fail loud. Server page-read recordings have exactly one capture. | Accepted. Recorded here. |
| P3 | `tests/native_capture_bridge.rs` | Text-matching pins (`type CaptureChunk = { … };`) break if a formatter rewraps the line. This is the same technique as `native_bridge.rs`, with `code_only` so comments cannot satisfy a pin. When it fails, it fails red, not silently. | Accepted (consistent with the existing pattern). |

## Security checklist (task item 1)

| Check | Result | Evidence |
|---|---|---|
| 12 MiB bound before allocate/decode | ✅ | `read_frame` checks the length against `MAX_FRAME_BYTES` before `vec!`. `accept` checks `decoded_len_estimate > room+2` before decoding, then the exact `decoded.len() > room`. Test `the_capture_may_not_assemble_past_twelve_mebibytes`. |
| Per-request isolation | ✅ | `deliver_chunk` needs `captures[id]` (registered only by `request_capture_in`) **and** `pending[id].owner == slot`. Tests: `a_chunk_from_another_profile_is_not_taken`, `a_chunk_for_a_request_that_did_not_ask_is_ignored_and_counted`. |
| Orphans | ✅ | Ignored, logged with no page bytes, counted in `orphan_replies`. |
| Path traversal | ✅ | `upload_capture` requires `safe_file_name(f) == f` **and** `is_bare_filename`. The destination goes through `resolve_write`, which canonicalises and checks containment. Test `a_capture_is_written_only_through_the_write_grant_and_as_a_bare_name`. |
| Write grant like downloads | ✅ | The same `granted_destination` (`resolve_write`, with `grant_miss` → degraded) and the same `upload_granted` tail (`read_granted` → `result_ref` → `put_bytes`). Both overwrite an existing file of the same name (rename vs `fs::write`), as before. |
| Presigned URL never to the extension | ✅ | `upload_target` is read only on the host. `extension_body` only adds `capture:"native"`. The existing pin `native_bridge.rs` is still green. |
| Bad chunk never kills the channel | ✅ | `a_bad_chunk_fails_the_capture_but_never_the_channel` runs through the real `serve_connection`. |
| Buffer on cancel / timeout / pause / disconnect | ✅ after the patch | Answer, timeout or disconnect: `request_as` returns, then `take()`. Abort: drop guard (P2 above). Pause: the host strips `capture`, so there are no chunks. Cancel: the extension answers `replay.done failed`, then `take()`. |

## Correctness (task item 2)

- **Verification.** `verify` requires all of the following, with tests for each check:
  - `received > 0`;
  - `total == received == report.chunks`;
  - `bytes == len`;
  - sha256 equal.
- **base64.** Standard alphabet, padded, strict: `"YQ"`, `"YWJj="`, the URL-safe alphabet and newlines are all refused.
- **No success without the page.**
  - `Done` + chunks ⇒ `capture_mismatch`.
  - `capture` with no assembly ⇒ `capture_mismatch`.
  - `capture` next to `download` or `result` ⇒ `capture_and_other_artifact`.
  - An invalid assembly overrides any `*.done` (it is checked first in `finish`).
- **Old download path is unchanged.** `upload_download` was only refactored into `download_dir` / `granted_destination` / `upload_granted`, with the same order (grant, then target, then move, then read). `the_old_download_report_still_takes_the_download_path` and the earlier runtime download tests are green. Extension Scenario C passes, plus the "no capture" check.
- **Version skew.** I traced each pairing in the code:

  | Host | Extension | Path | Outcome |
  |---|---|---|---|
  | new | old | `native.ts` checks only the envelope and passes the body through (`origin/ci` `replay-job.ts` never reads `capture`), so the old extension ignores the key and downloads | `request_capture_in` gets no chunk, so `None`, so `Done{download}` takes the old path ✅ |
  | old | new | no flag, so `readCapture` gives `undefined`, so the download path | (test `saves the page through Chrome Downloads and sends no chunk`) ✅ |
  | new | new | chunks, as in E2E D ✅ | |
  | old | old | unchanged ✅ | |

  The relay is the same binary as the app, so its `EXTENSION_MESSAGE_TYPES` always matches.
- **Minimized-window fallback.** If the first `create` throws, the window is created `focused:false` and then `update(state:minimized)`; if that also fails, it logs and the job continues behind the person's window. Test: `falls back to an unfocused window…`.
- **Window closed in every end path.** Success, failure, refused attach, missing tab, cancel, pause expiry, Chrome cutting the session: every path goes through `closingWindowOnDetach` / `closeJobWindow`. There are 8 `replay-window` tests for these, and E2E D checks `onRemoved`.

## Boundary table (task item 3), both sides field by field

| Contract | Extension | Host | Match |
|---|---|---|---|
| `replay.start.capture` | `host-input.ts::NATIVE_CAPTURE = "native"`, `readCapture(message.capture)`; any other value gives `invalid_capture` | `native_capture::{CAPTURE_KEY="capture", NATIVE_CAPTURE="native"}` and `advertise` (only for jobs with `capture_page`); removed for confirm jobs | ✅ (pinned in `native_capture_bridge.rs`) |
| `replay.chunk` | `{index:number,total:number,data:string}` (`CaptureChunk`), sent under the request `id`, in order, before done | `accept`: `index` u64 == received, `total` u64 ≥ 1 and constant, `data` str with strict base64 | ✅ (pin + a real chunk pushed into `Assembly`) |
| `replay.done.capture` | `{filename:string,bytes:number,sha256:string(lower hex),chunks:number}` | `read_report`: every member required, sha256 must be 64 lowercase hex | ✅ (pin + real parse + `verify`) |
| Message type lists | `EXTENSION_MESSAGE_TYPES` ends with `"replay.chunk"` | `native.rs` ends with `"replay.chunk"`, same order | ✅ (`the_two_sides_agree_on_the_envelope`) |
| Frame size | `CAPTURE_CHUNK_BYTES = 716_800` | `MAX_FRAME_BYTES = 1 MiB`; the pin encodes a full chunk with `encode_frame` | ✅ (E2E: 955 823 B) |
| Value traced end to end | E2E D: 2 520 368 B in 4 chunks; sha256 / bytes / chunks re-derived from the frames | host reassembly via cargo `browser_job_tests` | ✅ for the extension side in a real browser; the real native leg is T-34 |

## Code health (task item 4)

- **Size (guardrail LOC; `.rs` counted without tests).** All files are within budget:
  - `jobs.rs` is 694 against a ceiling of 706 (down from 1399 raw on `ci`);
  - `bridge.rs` 444, `native.rs` 408, `browser_job.rs` 386;
  - `replay.ts` 491 / 500, `cdp.ts` 320;
  - the new `capture.rs` is 332 raw.
- **Lint and format.** clippy `-D warnings` is clean, `cargo fmt --check` passes, eslint has 0 warnings, tsc is clean.
- **Rust error handling.** No `unwrap` / `expect` on untrusted input. The only `expect`s are the bridge's existing `"bridge poisoned"` mutex pattern. All parsing goes through `ok_or(BAD)`.
- **Dead code.** None. The `read_notice_code` move into `notice.rs` and the relay split into `bridge/relay.rs` are both justified by the size ratchet, and callers are re-exported unchanged.

## §13 answers

- **(a) Symptom vs root cause.** Root cause. The bubble comes from Chrome Downloads, so the fix removes Chrome Downloads from `capture_page` instead of hiding the bubble. The focus problem is fixed where the window is created. There is no per-site code.
- **(b) Drift.** Every changed file traces to R-17 (`cdp.ts`, `replay-window.test.ts`), R-18 (capture/chunk/host intake) or R-19 (flag and skew). The `bridge/relay.rs` split and the `notice.rs` move are size-budget splits with no behaviour change. My two patches trace to R-18 and R-19. TD-1935 is in the ledger, not fixed.
- **(c) Unverified symbols.** None. I confirmed by reading or grepping: `base64::decoded_len_estimate`, `Engine::decode`, `String.prototype.toWellFormed` (also checked by E2E in Chromium), `Runtime.callFunctionOn` / `releaseObject`, `chrome.windows.create({state})`, `Running::abort_all`.
- **(d) Patterns followed.** Yes:
  - the bridge keeps its routing/counting pattern (orphans);
  - the upload uses the shared tail;
  - tests sit next to the module tests in the same style;
  - the pin test copies `native_bridge.rs`.

## Scope

| ID | Status |
|---|---|
| R-17 | ✅ code, tests and E2E (minimized ≤ 1 s, window closed). Done only after T-34 on the real app. |
| R-18 | ✅ code, Rust and extension tests, E2E D. The real native leg, the 11 / 13 MiB check and the empty Downloads folder are proven at T-34. |
| R-19 | ✅ flag + fallback, tests on both sides; skew traced (table above). |
| T-30 | ⏳ FB half done; TikTok pending (VPN), by design. |
| T-31 | ✅ |
| T-32 | ✅ (+2 tests in this pass) |
| T-33 | ✅ (80/80 per `-o1c-t33.md`; not re-run, since this pass changed no extension source) |
| T-34 | ⏳ pending by design (B tests the app; version bump, tracker, user guide) |

## Files changed in this pass

- `apps/cowork/src-tauri/src/bridge/capture.rs`: `Registered` drop guard and test `an_aborted_request_leaves_no_buffer_behind`.
- `apps/cowork/src-tauri/src/write_confirm_run_tests.rs`: test `a_confirmed_submit_reads_its_page_through_downloads_not_chunks`.
- `docs/techdebt/TECHDEBT.md`: TD-1935.

## Real test output after the patches

```
cargo test        lib 498 passed · ipc_surface 21 · native_bridge 9 · native_capture_bridge 1 · native_install 12  (541, 0 failed)
cargo clippy --all-targets -- -D warnings   Finished (no warnings)
cargo fmt --check  OK
npx vitest run     Test Files 18 passed · Tests 317 passed
npx tsc --noEmit -p .   OK
npx eslint . --max-warnings=0   OK
RED proofs: drop guard removed → an_aborted_request_leaves_no_buffer_behind FAILED (capture.rs:304);
            write_confirm_run.rs:80 removal commented → a_confirmed_submit_… FAILED (write_confirm_run_tests.rs:357)
```

I did not re-run `scripts/e2e/device_browser_e2e.sh`, because no extension source changed in this pass.
