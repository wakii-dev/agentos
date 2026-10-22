# teach-recorded-workflow-e2e — Stage 1 · S1-G (T-7: R-6, R-8, R-13, R-20 machine side)

Owner: KhoiPD@fpt.com · 2026-10-21 · branch `feat/v3-teach-recorded-workflow` (uncommitted, nothing staged)

Built against the job shapes in `teach-recorded-workflow-e2e-stage-1-S1D.md` §1 (read when it was marked FINAL). The deviations are listed in §4.

## 1. Files

| Area | File | Change |
|---|---|---|
| Gateway | `services/edge-gateway/tests/contracts_edge_job.rs` | The exhaustive kind match now covers `replay_test`, `session_probe` and `open_login`, which fixes the Stage-0 E0004. Two tests added: the run-less kinds round-trip with `profile`, `test_replay_id` and `probe_id` unchanged, and a `profile.key` that is not a sha256 is refused. |
| Gateway | `src/**` | **No change needed.** It parses the generated `EdgeJob` and forwards it, and it has no Temporal signal path at all (the core's internal report route doesn't signal either). `profile`, `test_replay_id` and `probe_id` already pass through. |
| Host | `src/profiles.rs` (new) + `profiles_tests.rs` | Covers: `job_profile`, which returns `profile_missing` when the profile is absent on a browser kind, when an isolated profile has no key or a key that isn't 64 lowercase hex, or when a default profile carries a key. `ProfileStore` keeps `<app data>/chrome-profiles/<key>`, creates it 0700 (root too) and supports ensure, delete, keys and `slot_of`. `ProfileHost` lives on `DeviceRuntime` and holds the root plus an injectable launcher. It also reads the parent process's `--user-data-dir` (see §3). |
| Host | `src/chrome.rs` (new) | The one Chrome launcher. The default profile uses `open -a "Google Chrome" [url]`. An isolated profile uses `open -n … --args --user-data-dir=<dir> --no-first-run …`. Linux uses `google-chrome`. Windows refuses a URL or a profile launch (`chrome_launch_unsupported`). `recording::launch_chrome` now goes through it. |
| Host | `src/job_kinds.rs` (new) + `job_kinds_tests.rs` | Holds everything after the enforcer, moved out of `runtime.rs`, plus the new kinds. Pieces: per-kind caps (`session_probe`/`open_login` must be L0 and read-only, `replay_test` ≤ L2); profile resolution; `ensure_connected`; `extension_body`, which turns `account_checks` into extension `checks`; and the `session_probe` and `open_login` runners. |
| Host | `src/test_replay.rs` (new) + `test_replay_tests.rs` | The `replay_test` runner: test mode, the stop point, `replay-report.json`, the screenshot upload and the stop-reached check. |
| Host | `bridge.rs` | One live connection per profile slot. `bridge.hello` handshake (`serve_registered`); `request_in`/`deliver_from` are slot-scoped. A waiter is resolved only by the profile that owes it. The connection sink follows the default profile. |
| Host | `enforcer.rs` | The new kinds join the browser arm (origin allowlist) and the `summarise` match. |
| Host | `runtime.rs` | `execute_inner` hands off to `job_kinds::run_allowed` (net −49 LOC); `profile_host` field added; `run_file_read` is now `pub(crate)`. |
| Host | `jobs.rs` | `is_supported` re-exported from `job_kinds`; `upload_target_at(job, key)` added. 787 → 784 LOC. |
| Host | `browser_job.rs`, `write_confirm_run.rs` | Take a slot and use `extension_body`. `finish` maps `account_mismatch` to degraded. |
| Host | `native.rs`, `lib.rs`, `supervisor.rs`, `recording.rs` | `probe.start`/`probe.done` frame types; 4 modules; the profiles root is set from `app_data_dir` in `spawn_bridge`; the launcher is shared. |
| Host tests | `write_confirm_tests.rs`, `runtime.rs` tests | Fixtures now carry `profile: {mode: default}`. The contract requires it on `replay_web`, so these tests would otherwise be refused with `profile_missing`. |
| Extension | `src/account-check.ts`, `probe.ts`, `screenshot.ts` (new) | The account check (R-8), `probe.start`, and the failure screenshot. |
| Extension | `replay.ts`, `replay-job.ts`, `host-input.ts`, `locate.ts`, `native.ts`, `sw.ts` | `readElementText` is shared with `read_text`. Also: test mode, checks in both the paused and resumed halves, `failed_step_seq`, `at_seq`, the probe frame types and the `probe.start` route. |
| Extension tests | `tests/teach-replay.test.ts` (new); `replay.test.ts` and `fake-chrome.ts` updated | Failed outcomes now carry `failed_step_seq` and `login_required` carries `at_seq`, so exact-shape expectations were updated. The fake gained `tabs.remove` and a screenshot answer. |

## 2. Contracts / shapes as implemented

**Job payload read by the host:**
- `replay_test` (S1-D §1a):
  - `stop_before_seq` must be present: an integer or `null`. If it is absent the job ends `failed payload:stop_before_seq_missing`.
  - Also read: `account_checks[{key, step_seq, expected}]`, `upload`, `report_upload`, `screenshot_upload`, `steps`, `dynamic_params` and `origin`.
- `session_probe` and `open_login`:
  - The page opened is `url` (falling back to `start_url`, then `origin`). It must be on the same origin as `payload.origin`, otherwise the job fails with `payload:start_url_origin`.
  - `open_login` also reads `label`; when present it is shown verbatim as the OS notice.

**Host → extension `replay.start`:**
- Existing members, plus:
  - `checks: [{step_seq, key, op: "equals", expected}]`
  - `test_mode: true` (test only)
  - `stop_before_seq` (test only, when not null)
  - `screenshot_on_failure: true` (when `screenshot_upload` is present)
- The extension refuses, before it attaches anything:
  - an unreadable `test_mode` or `checks` (`invalid_test_mode` / `invalid_checks`);
  - a check bound to a seq the recording doesn't have (`account_check_unbound:<seq>`).

**Extension `replay.done` additions:**
- `{status: "account_mismatch", step_seq, key}` — no values.
- `failed_step_seq` on any in-loop failure.
- `at_seq` on `login_required`.
- `stopped_before_seq` on a test that stopped.
- `screenshot: {format: "jpeg", data: <b64>}` or `screenshot_dropped`.

**`probe.start {job_id, url}` → `probe.done`:**
- `{status: ok}` — the tab is closed.
- `{status: login_required, system}` — the tab is left open.
- `{status: failed, reason}`.

**Terminal reports:**

| Kind / case | status | reason |
|---|---|---|
| test, step failed | failed | `error = step_failed:<seq>:<reason>` |
| test, wrong account | failed | `error = account_mismatch:<seq>:<key>` |
| test, success but `stopped_before_seq ≠ stop_before_seq` | failed | `test_replay:commit_point_not_reached` |
| test, success (file) | succeeded | `result_ref` |
| test, success at the boundary (no file) | succeeded | `result_ref` null |
| `replay_web`, wrong account | degraded | `degrade_reason = account_mismatch`, `error = account_mismatch:<seq>:<key>` |
| profile missing / unavailable (all kinds) | degraded | `profile_missing` / `profile_unavailable` |
| probe ok | succeeded | — |
| probe, login required | degraded | `login_required`, with no host notice (the server notifies) |
| `open_login` | succeeded | the notice is raised |

**`replay-report.json`** is always PUT to `report_upload` before the report frame, including on a profile refusal and on an unreachable extension. Its shape is exactly S1-D §1a. Each step row is one of:
- `skipped` for the sign-in phase (up to `__login_phase_end`) and for everything after the end;
- `ok` up to the end;
- `failed` for the step the run ended on, with `screenshot_object_key` equal to `screenshot_upload.object_key` only when that upload succeeded.

## 3. Decisions (for spec §D "Autonomous Decisions")

**AD-S1G-1 — how the host knows which profile an extension runs in (OQ-8 mechanism).**
1. Chrome launches the native-messaging host as a child of the browser process.
2. When Cowork started that browser for an isolated profile, the browser's command line carries `--user-data-dir=<root>/<key>`. Cowork puts that flag first.
3. The relay reads its parent's command line (`/proc/<ppid>/cmdline` on Linux, `ps -ww -o args=` on macOS). It then sends `bridge.hello {user_data_dir}` to the app before relaying anything.
4. The app maps the directory to `Isolated(key)` only if it is directly under its own profiles root with a valid key. Anything else is `Default`.
5. An extension frame cannot forge the hello: the relay forwards only valid extension frame types, and the app refuses a connection whose first frame isn't a hello.
6. "Extension present in that profile" therefore means a connection is registered for that slot. If none is registered, `ensure_connected` creates the directory (0700), launches Chrome on it, and waits up to 30 s. After that the job gets `profile_unavailable`; it never falls back to the default profile.

Not verified on a real Chrome: these steps are unit-tested only. A real-machine check is needed in the E2E stage — open an isolated profile with the extension installed, then confirm `bridge.hello` arrives with that directory.

**AD-S1G-2.** `open_login` needs no extension: it opens the URL in the profile's Chrome. In an isolated profile without the extension this is also where the person can install it once ("cài một lần mỗi hồ sơ").

**AD-S1G-3.** Test mode stops only at the server's `stop_before_seq`, never at a recorder `submits` marker. A search click after the date fields carries that marker, and stopping there would make a read test useless. A test never pauses: there is no `replay.resume` and the session isn't held. The host also keeps `replay_test` off the R-13 Confirm path (it clears `write_confirm`), so a `confirm` block or standing approval cannot lift it.

**AD-S1G-4.** The account check runs **before** the bound step acts, and is read from that step's own element. That guarantees nothing at or after the step runs (no download) in the wrong account. Comparison is trim + collapse internal whitespace + NFC; case counts.

**AD-S1G-5.** The failure screenshot is a JPEG at quality 60 of the viewport only. It is dropped when the base64 exceeds 900 000 characters (the frame cap is 1 MiB), and is uploaded with the content type the server signed.

**AD-S1G-6.** Per-kind host caps sit on top of the pack:
- `session_probe` and `open_login` must be L0 and may carry no path or download folder (`payload:read_only_kind`).
- `replay_test` may be at most L2.
- All three must be on an allowlisted origin.

**AD-S1G-7.** Password masking was checked, not changed:
- `sensitive.ts` scores a field; the recorder reports `value: null, sensitive: true`.
- The host drops such values too (`record.test.ts:89`, `sensitive.test.ts`).
- A screenshot shows password fields as dots, and only a test replay takes one.

## 4. Deviations from S1-D §1 (S1-D / orchestrator please align)
1. **Screenshot format:** S1-D names it `failed-step.png`; the host uploads **JPEG** bytes because PNG risks the 1 MiB native frame cap. Please mint `failed-step.jpg` and sign `Content-Type: image/jpeg`, or sign no type.
2. **Account check timing:** S1-D says it runs "after the step has run"; the host checks **before** the step acts (AD-S1G-4). The result is the same for a `read_text` step. Please author the check on the badge or `read_text` step that comes before the download.
3. **Account comparison:** S1-D says "trimmed, exact"; the host also collapses internal whitespace and applies NFC. That difference is page layout only, and case is still compared.
4. **`open_login`** shows `payload.label` verbatim (S1-D already words it "Đăng nhập cho: …"). Without it the host falls back to `profile.label` and then the host name.

## 5. Exit gate (run 2026-10-21)
- `services/edge-gateway`:
  - `cargo test`: **91 passed, 0 failed**.
  - `cargo clippy --all-targets -- -D warnings`: clean.
  - `cargo fmt --check`: clean.
- `apps/cowork/src-tauri`:
  - `cargo test`: **397 passed, 0 failed, 1 ignored** (`golden2_host_e2e` needs the live kind cluster). Breakdown: lib 370, ipc_surface 19, native_bridge 8.
  - `cargo clippy --all-targets -- -D warnings`: clean.
  - `cargo fmt --check`: clean.
- `apps/cowork-extension`:
  - `npm test` (vitest): **205 passed** in 11 files; the new `teach-replay.test.ts` has 19.
  - `npm run typecheck`: clean.
  - `npm run lint`: clean.
- **Red-when-removed**, mutation-checked:
  - Removing the account check from the replay loop: 3 extension tests go red.
  - Disabling the test-mode branch: 2 go red.
  - Not clearing `write_confirm` for `replay_test`: the confirm test goes red.
  - `ensure_connected` skipping isolated profiles: 2 go red.
  - `test_replay` using the default connection: 4 go red.
- **Size budget** (`scripts/rs-code-loc.awk`):

  | File | LOC | Limit |
  |---|---|---|
  | `bridge.rs` | 497 | 500 |
  | `enforcer.rs` | 499 | 500 |
  | `jobs.rs` | 784 | ceiling 787 |
  | `runtime.rs` | 643 | ceiling 692 |
  | `lib.rs` | 519 | ceiling 520 |
  | `job_kinds.rs` | 423 | — |
  | `test_replay.rs` | 342 | — |
  | `profiles.rs` | 334 | — |
  | `job_kinds_tests.rs` | 673 | ≤ 800 |
  | `sw.ts` | 499 | 500 |

  Note: `bridge.rs`, `enforcer.rs`, `sw.ts` and `lib.rs` are now at their limits.
- `scripts/secret-scan.sh` on every changed path: **BLOCK=0 WARN=0 INFO=0 CLEAN**.
- **Versions:** no new dependency. Uses existing `base64` 0.23, `tokio` 1.53 and `url` 2.5. Let-chains are within the MSRV 1.90 / edition 2024. Context7: n/a.

## 6. Debt (for the orchestrator to ledger)
- **P2:** There is no trigger yet that deletes a profile when its row or workflow is deleted. `ProfileStore::delete` exists but no job kind or IPC calls it; it needs a server-sent signal or a Cowork UI action (Stage 2 / OQ).
- **P2:** Windows has no isolated profiles or `open_login` (`chrome_launch_unsupported`), because the bridge itself is unix-only (DE O-7).
- **P2:** Lower the size baseline for `jobs.rs` from 787 to 784 and for `runtime.rs` from 692 to 643 (ratchet).
- **P3:** The parent-process command-line read on macOS depends on `ps` output. A real-Chrome E2E check of the hello path is needed (AD-S1G-1).

## 7. REQUESTS TO OTHER OWNERS
- **S1-D:** §4 items 1–3. Also, on `replay_web` inside a map, include `account_checks` (the host and extension already enforce it there, and a mismatch returns `degraded account_mismatch`).
- **Orchestrator:**
  - Record AD-S1G-1…7 in the spec's §Design.
  - Note OQ-8 as "mechanism built (parent `--user-data-dir` + bridge.hello); real-Chrome check pending".
- **T-10 (Cowork UI):** The OS notice for `open_login` comes through the existing `host.notify` path; no IPC change was needed. A "Xoá hồ sơ" action would need a new IPC command — not built.
