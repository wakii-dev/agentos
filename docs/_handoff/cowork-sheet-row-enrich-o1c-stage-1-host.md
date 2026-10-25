# cowork-sheet-row-enrich O1c — Stage 1 HOST (T-32) done

> Contract: H12 (`cowork-sheet-row-enrich-o1c.md`). Deviations from H12: **none**. Two autonomous
> decisions are listed at the end; neither changes a wire shape. No commit, no deploy, app not run.

## Files
| File | Change |
|---|---|
| `src-tauri/src/jobs/native_capture.rs` (new) | `advertise`/`reads_page`, `Assembly` (chunk accumulator), `CaptureReport` + `read_report`, `verify`, constants + 6 unit tests |
| `src-tauri/src/bridge/capture.rs` (new, child of `bridge`) | **chunk routing**: `ExtensionBridge::request_capture_in`, `deliver_chunk` + 4 tests over the real `serve_connection` |
| `src-tauri/src/bridge/relay.rs` (new) | `run_bridge` + `serve_native_host` moved out of `bridge.rs` unchanged (size budget: bridge.rs was 499/500 code LOC), re-exported as `bridge::{run_bridge, serve_native_host}` |
| `src-tauri/src/bridge.rs` | `captures` map; `deliver_from` sends `replay.chunk` to `deliver_chunk`; `request_in` → `request_as(id)` split |
| `src-tauri/src/browser_job.rs` | `run` uses `request_capture_in`; `finish(…, capture, …)`; new `Captured` arm; `upload_download` refactored onto a shared tail: `download_dir` → `granted_destination` (resolve_write) → `upload_granted` (read_granted → result_ref → put_bytes); new `upload_capture` |
| `src-tauri/src/browser_job_tests.rs` (new) | 6 end-to-end tests through `runtime::execute` / `finish` |
| `src-tauri/src/jobs.rs` | `pub mod native_capture`; `ExtensionOutcome::Captured { report }`; `read_notice_code` moved to `jobs/notice.rs` (re-exported, size ceiling 706) |
| `src-tauri/src/jobs/form_result.rs` | `read_done`: `capture` parsed; capture next to download/result ⇒ refused |
| `src-tauri/src/jobs/notice.rs` | receives `read_notice_code` (unchanged) |
| `src-tauri/src/job_kinds.rs` | `extension_body` calls `native_capture::advertise`; test module `pub(crate)` |
| `src-tauri/src/job_kinds_tests.rs` | `fake_object_store` → `pub(crate)` (reused, not copied) |
| `src-tauri/src/test_replay.rs` | uses `request_capture_in`, passes the chunks to `finish` |
| `src-tauri/src/write_confirm_run.rs` | removes `capture` from its `replay.start`; passes `None` |
| `src-tauri/src/ipc_device.rs` | `Captured` in the "record_no_steps" arm |
| `src-tauri/src/native.rs` | `"replay.chunk"` appended LAST to `EXTENSION_MESSAGE_TYPES`; `MAX_FRAME_BYTES` doc (cap unchanged, 1 MiB) |
| `src-tauri/tests/native_capture_bridge.rs` (new) | two-sides pin of the capture surface (split from `native_bridge.rs`, which would exceed the 800-line test budget) |

## Which jobs get `capture: "native"`
`jobs::native_capture::reads_page`: `payload.steps` contains any step with `action == "capture_page"`
(broader than the extension's `isCaptureOnly`, on purpose: every page read gets the chunk path).
Added in `job_kinds::extension_body` (the `tab: "dedicated"` pattern), so it reaches:
- `replay_web` via `browser_job::run` — chunk-aware;
- `replay_test` via `test_replay` — chunk-aware (same `finish`);
- **NOT** the write-confirm replay (`write_confirm_run`): the flag is removed there, because a paused replay
  finishes under `replay.resume` and its page would not arrive under the `replay.start` id; that path keeps
  the download (R-19 compat path).
No allowed-keys list exists for `replay.start` on the host (only `EXTENSION_PAYLOAD_KEYS`, payload keys —
`capture` is not a payload key, so that list and its pins are unchanged).

## Where chunk routing lives
In the bridge (`src/bridge/capture.rs`) — the only place that sees frames. `deliver_from` hands
`replay.chunk` to `deliver_chunk` (never to the progress sink, never resolving a waiter). A chunk is taken
only when (a) its id is registered by `request_capture_in` (which inserts an empty `Assembly` under the id
BEFORE sending) and (b) that id is still pending and owed by the profile the chunk came from. Otherwise:
ignored, logged `agentos_cowork_native orphan_chunk type=… id=…`, counted in `orphan_replies`.
The assembly is removed when the request ends (answer / timeout / connection gone) and handed to the
caller with the `*.done` (`None` when no chunk came). A bad chunk never errors the connection; the
channel keeps serving (tested over the real `serve_connection`).

## Accumulator limits (`Assembly::push`)
- `index` u64 == number received; `total` u64 ≥ 1, constant across chunks; `index < total`;
- `data` string, `base64::engine::general_purpose::STANDARD` (padded, canonical; URL-safe / unpadded /
  whitespace refused);
- cumulative decoded bytes ≤ `MAX_CAPTURE_BYTES` = 12 582 912 (checked on the decoded-length estimate
  before decoding, then exactly);
- first violation ⇒ invalid for good (bytes dropped), later chunks ignored; `MAX_FRAME_BYTES` untouched
  (a full 716 800-byte chunk + envelope fits — pinned).

## Reason codes (job `error`, status Failed unless noted)
| Code | When |
|---|---|
| `capture_chunk_invalid` | any accumulator violation — overrides whatever the `replay.done` says |
| `capture_mismatch` | `capture` with `chunks ≠ total` / `≠ received`, `bytes ≠ len`, sha256 ≠ (lowercase 64-hex only), malformed `capture` object, `capture` with zero chunks / no assembly, **or** chunks received but the success has no `capture` |
| `capture_and_other_artifact` | `replay.done` carries `capture` with `download` or `result` (existing `result_and_download` unchanged) |
| `capture_write_failed` | writing the verified page into `download_dir` failed |
| `file:name_rejected` | `capture.filename` not a bare name (`jobs::capture::is_bare_filename` + `files::safe_file_name`, must equal itself) |
| `grant_miss` (Degraded) | `download_dir/<name>` outside the write grant — same as the download path (`resolve_write`), and the enforcer still refuses before dispatch |
| `payload:download_dir_missing` | as before |
Old `replay.done.download` path: unchanged (`accept_downloaded` → move → same tail).

## Tests
- Before (derived: lib − new tests): lib 480 · ipc_surface 21 · native_bridge 9 · native_install 12 = 522.
- After: lib **496** (+10 native_capture/bridge::capture, +6 browser_job_tests) · ipc_surface 21 ·
  native_bridge 9 (incl. `the_two_sides_agree_on_the_envelope` — green, the EXT agent's `native.ts`
  already has `"replay.chunk"` last) · native_capture_bridge **1** · native_install 12 = **539**, 0 failed.
- `cargo clippy --all-targets -- -D warnings`: exit 0. `cargo fmt` applied.
- Red-when-removed spot-checked by mutation: removing `advertise` ⇒ 2 browser_job tests red; removing the
  owner/registration filter in `deliver_chunk` ⇒ `a_chunk_from_another_profile_is_not_taken` red.
- `scripts/lint-guardrails.sh`: no BLOCK on src-tauri (bridge.rs 444, browser_job 386, jobs.rs 694/706,
  job_kinds 449, native 408 code LOC; browser_job_tests 394, native_capture_bridge ≈ 130 lines).

## Notes for the orchestrator / Stage 2
- `native_capture_bridge.rs` pins the EXT agent's exact text: `export const NATIVE_CAPTURE = "native";`
  (host-input.ts), `message.capture` + `"replay.chunk"` (sw.ts/replay-job.ts),
  `type CaptureChunk = { index: number; total: number; data: string };` and
  `type CaptureDescriptor = { filename: string; bytes: number; sha256: string; chunks: number };`
  (capture-native.ts), `export const CAPTURE_CHUNK_BYTES = …;`, `MAX_CAPTURE_BYTES = 12 * 1024 * 1024;`
  (capture.ts). If EXT reshapes those declarations the pin goes red by design.
- Risk: a recording with TWO `capture_page` steps under the native path — the extension restarts `index`
  at 0 for the second page, which this host (per H12 §5) rejects as `capture_chunk_invalid`. Server-made
  page-read recordings have one; flag to B if multi-capture recordings must be supported.
- `test_replay` chunk path is wired through the shared `finish`, but has no dedicated test of its own.
