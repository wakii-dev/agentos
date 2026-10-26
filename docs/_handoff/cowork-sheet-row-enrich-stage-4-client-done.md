# cowork-sheet-row-enrich — Stage 4 · client agent C4 done (R-6 client half: dedicated window + pacing)

> Spec `docs/specs/cowork-sheet-row-enrich.html` (R-6) · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md` · reads stage-1A, 2b-F2, 3.
> 2026-10-25 · no commit / push / stash · cluster untouched · `services/**` and `contracts/**` untouched.
> Harness components: **Orchestration** (per-origin spacing of a row fan-out) · **Governance** (a paced job is decided against the pack in force when it runs) · **Tool** (the replay's own browser window).

## 1. Files

| File | Change |
|---|---|
| `apps/cowork-extension/src/cdp.ts` | **new** `attachJobWindow()`: `chrome.windows.create({url: "about:blank", focused: false, type: "normal"})`, attach the debugger to that window's tab by id, return a session whose `detach()` also closes the window (once). Attach refused / no tab ⇒ window closed, error rethrown. 237 → 297 LOC |
| `apps/cowork-extension/src/host-input.ts` | `DEDICATED_TAB = "dedicated"`, `readTab(raw)` ⇒ `undefined` (absent) / `"dedicated"` / `null` (anything else, `null` included) |
| `apps/cowork-extension/src/replay-job.ts` | `startReplay` reads `message.tab`; `null` ⇒ `replay.done {failed, reason: "invalid_tab"}` before opening/attaching anything; `"dedicated"` ⇒ `attachJobWindow()`, absent ⇒ `attachTab(activeTabId())` (unchanged) |
| `apps/cowork-extension/tests/replay-window.test.ts` | **new**, 15 tests |
| `apps/cowork-extension/tests/fake-chrome.ts` | `windows.create` / `windows.remove` + `windowsCreated` / `windowsRemoved` |
| `apps/cowork/src-tauri/src/jobs/notice.rs` | **new** (split): `record_login_notice`, `login_notice`, `notice_params` + their constants moved verbatim from `jobs.rs`; re-exported `jobs::{login_notice, record_login_notice}` (callers unchanged) |
| `apps/cowork/src-tauri/src/jobs/pace.rs` | **new**: `DEDICATED_TAB`, `PACE_MAX_MS = 60_000`, `BAD_TAB = "payload:tab"`, `BAD_PACE = "payload:pace"`, `Pace`, `read_tab`, `read_pace`, `Pacer {reserve(origin, pace, now, jitter_draw), wait_for_turn(job)}`, `draw` (`rand::fill`) + 11 tests |
| `apps/cowork/src-tauri/src/jobs.rs` | split above; `pub mod notice; pub mod pace;`; `payload::TAB`, `payload::PACE`. Code LOC **787 → 706** (ceiling 787) |
| `apps/cowork/src-tauri/src/job_kinds.rs` | `extension_body`: `read_tab(job)?` ⇒ inserts `"tab": "dedicated"` (only the validated value — `tab` is NOT in `EXTENSION_PAYLOAD_KEYS`); `read_pace(job)?` (checked, never forwarded). 438 → 446 |
| `apps/cowork/src-tauri/src/runtime.rs` | `DeviceRuntime.pacer`; `execute_inner` calls `runtime.pacer.wait_for_turn(job).await` FIRST, before `decide` + 1 test. 643 → 649 (ceiling 692) |
| `apps/cowork/src-tauri/tests/native_bridge.rs` | pin: extension reads `message.tab`; `host-input.ts::DEDICATED_TAB` == `jobs::pace::DEDICATED_TAB`; `pace` not in `EXTENSION_PAYLOAD_KEYS` and never read by the extension |
| `scripts/e2e/teach_recorded_host.py` | mirrors `jobs/pace.rs`: `read_tab`, `read_pace`, `Pacer` (injectable clock + draw), `_origin`; `HostRunner.handle` paces `replay_web`, then fails `payload:tab` / `payload:pace`; `BrowserHost.replay(..., dedicated=)` always closes a dedicated job's page (even on a sign-in stop); handled record gains `tab`, `started_at`. 430 → 511 LOC (e2e budget 800) |

## 2. Contract as built

- **Job payload (server → host):** `tab` absent or exactly `"dedicated"`; else job **failed** `error = "payload:tab"`. `pace` absent or exactly `{min_interval_ms, jitter_ms}`, both JSON integers `0..=60000`, no other member; else **failed** `"payload:pace"` (both members required — the server contract names both). Failure is reported with the decision's policy version (from `extension_body`, like `payload:account_checks`). Absent ⇒ byte-for-byte the old `replay.start` body (pinned by `replay_start_carries_tab_when_dedicated_and_never_pace`).
- **Pacing:** only `replay_web`. Key = `web_scope::web_origin(payload.origin)` (empty string when absent). Start = `now` for the first job of an origin, else `max(now, last_start + min_interval + rand[0, jitter])`; reserved immediately, so two jobs that arrive together are spaced too. Memory per origin is pruned after 2 × `PACE_MAX_MS`. The wait is a `tokio::time::sleep_until` inside the job's own task ⇒ aborted with the task (`channel::Running::abort_all` on revoke); other origins never wait behind it. The wait is BEFORE `runtime.decide`, so a site grant revoked during the wait is honoured. A job with an invalid `pace` is not held (it is failed right after the decision instead). Note: `jobs_in_flight` counts a job while it waits.
- **`replay.start` (host → extension):** gains optional `tab: "dedicated"`; `pace` never sent.
- **Extension:** `tab: "dedicated"` ⇒ own window, unfocused, `about:blank`, normal type; the person's active tab is never queried, attached or sent a command. Window closed through the one release path ⇒ success, failure, `replay.cancel`, `replay.resume` end, `PAUSED_SESSION_MAX_MS` expiry, Chrome cutting the session (`onSessionLost`), attach refused. A paused dedicated job keeps its window until then. Debugger banner unchanged (it is per tab, shows on the job's tab). **No new manifest permission:** `chrome.windows.create/remove` need none in MV3 (only a tab's url/title would, neither is read); `manifest.json` untouched and still pinned to `["debugger","downloads","nativeMessaging"]` by `native.test.ts`.

## 3. Exit gate — real output

```
$ export PATH=$HOME/.nvm/versions/node/v20.20.2/bin:$PATH; cd apps/cowork-extension
$ npm test            →  Test Files 16 passed (16) · Tests 285 passed (285)
$ npm run typecheck   →  tsc --noEmit (exit 0, no output)
$ npm run lint        →  eslint . --max-warnings=0 (exit 0, no output)

$ export PATH=$HOME/.cargo/bin:$PATH; cd apps/cowork/src-tauri
$ cargo test --locked --lib -- jobs:: job_kinds runtime:: web_scope enforcer:: browser_job write_confirm test_replay
test result: ok. 138 passed; 0 failed; 0 ignored; 0 measured; 338 filtered out
$ cargo test --locked --test native_bridge --test ipc_surface
     Running tests/ipc_surface.rs     test result: ok. 20 passed; 0 failed
     Running tests/native_bridge.rs   test result: ok. 9 passed; 0 failed
$ cargo test --locked --lib          (whole lib — execute() is on every job's path)
test result: ok. 476 passed; 0 failed
$ cargo clippy --all-targets --locked -- -D warnings   →  Finished `dev` profile
$ cargo fmt -- --check                                 →  clean

$ python3 -m py_compile scripts/e2e/teach_recorded_host.py   → ok
$ .venv/bin/ruff check scripts/e2e/teach_recorded_host.py    → All checks passed!
$ scripts/secret-scan.sh <12 changed files>   → BLOCK=0 WARN=0 INFO=1 (pre-existing runtime.rs:184 `credential:` field) CLEAN
```
Python mirror self-checked with a throw-away script (readers, `reserve` timing, real `wait_for_turn` hold) — not a committed test; the lane itself was **not** re-run (no cluster use in this stage).

Red-when-removed (each mutation applied, run, restored, `cmp`-verified):
| Mutation | Red |
|---|---|
| ext: `detach` no longer closes the window | 6 (success, failure, cancel, resume, expiry, session cut) |
| ext: attach failure leaves the window | 1 |
| ext: invalid `tab` falls back to the active tab | 6 (`it.each` refusals) |
| ext: `tab` ignored | 7 |
| host: `execute_inner` without `wait_for_turn` | `runtime::…a_paced_replay_waits_for_its_origin_and_asks_for_its_own_window` |
| host: `tab` not forwarded | 2 |
| host: `pace` not checked in `extension_body` | 1 |
| host: no 60 s cap | 3 (incl. the async test — it then really sleeps ~1000 s) |
| host: reservation not stored | 4 |

## 4. Not done / for others

1. **`apps/cowork-extension/README.md` + `apps/cowork/README.md`** (not in my list): the extension README says jobs run "in the tab the person is looking at"; add the dedicated-window mode + that `chrome.windows` needs no permission. Cowork README: payload keys `tab`/`pace` and "a paced job waits before it is decided". `sw.ts` header comment says the same (sw.ts left untouched — 496/500 LOC).
2. **Lane timing order:** in `teach_recorded_host.py` the pacing happens AFTER `device_e2e_lib.Machine._admit` (the lane's enforcer mirror runs inside `Machine.expect`, a file not in my list), whereas the real host waits BEFORE deciding. Equivalent unless a grant changes during the wait.
3. **Ratchet ceiling:** `scripts/.code-health-size-baseline.tsv` still says 787 for `jobs.rs` (now 706); lowering it is the orchestrator's call (file not in my list).
4. Lanes that want to assert spacing can read `HostRunner.handled[*].started_at` (wall clock at replay start) per origin; no lane assertion was added (`sheet_row_enrich_scenarios.py` is not mine).

## 5. Not verified
- Real Chrome: that `windows.create({focused: false})` stays behind the person's window on macOS/Windows (window managers may still raise it), and the debugger bar on the new window — HUMAN at the Stage-3 checklist (run with the server sending `tab: "dedicated"`; watch that the active tab is untouched and the window closes after each row).
- The server half (whether `edge_dispatch` sends `tab`/`pace`, and their values) — parallel server agent.
