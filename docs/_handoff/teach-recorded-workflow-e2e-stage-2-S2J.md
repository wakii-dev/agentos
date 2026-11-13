# teach-recorded-workflow-e2e — Stage 2 · S2-J (T-10: R-1, R-6, R-8, R-16 Cowork side)

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` (uncommitted, nothing staged)
Scope: `apps/cowork/src/**` only. `src-tauri` was not edited.

## 0. Key finding — the webview cannot reach the new routes without host commands

The Cowork webview never builds an HTTP request: the host holds the bearer and makes
every call through a named IPC command (B-P0-5, `ipc.ts`). The desktop host currently has
only one of the commands this task needs: `runs_subscribe`, which serves
`GET /runs/{id}/events` with `Last-Event-ID`. It also has no handler for
`rai-cowork://teach?id=…` and sends no `X-AgentOS-Door`.

What I did:
- The whole webview side is built and tested against a named command contract,
  `ipcTeachLive.ts`.
- Until the host registers those commands, `invoke` rejects. The panels then show that
  error (fail-loud); they never render an empty "everything is fine".
- `IPC_COMMANDS` in `ipc.ts` was **deliberately left unchanged**.
  `src-tauri/tests/ipc_surface.rs::the_webview_door_lists_exactly_what_the_host_registers`
  parses that list and requires it to equal the host's surface exactly. Adding the names
  now would break the host gate (I verified this: `cargo test --test ipc_surface`
  → 19 passed with the list unchanged). The names go into `IPC_COMMANDS` in the
  same change that registers them on the host (§5).

## 1. Files (all under `apps/cowork/src`)

| File | Status | What |
|---|---|---|
| `sseEvents.ts` | new | Named-SSE reader that keeps `id`/`event`/`data` (the id is the resume point). `api.ts::parseFrames` stays for the chat's AI-SDK frames. |
| `liveStream.ts` | new | Follows a host-relayed stream (`StreamHandle` + `cowork://stream-chunk`). Queues chunks that arrive before the handle. Reconnects from the last id seen, with exponential backoff (500 ms → 15 s cap) plus jitter. |
| `ipcTeachLive.ts` | new | The 9 host commands requested (§5), plus the `cowork://teach-open` listener. Re-exported from `ipc.ts`, which stays the one door. |
| `teachLive.ts` | new | Pure reducer for the open session; it is the only writer of what the panel shows. Behaviour:<br>• hydrate from `GET /teach/{id}`;<br>• fold `TeachSessionEvent` in `seq` order, skipping `seq ≤ lastSeq`;<br>• chat lines keyed `turn_id:role`;<br>• this door's turn is shown pending, then replaced by its stored `chat_turn` (matched on `door=cowork`, else on equal text);<br>• the streamed answer is kept until its stored turn arrives (no gap);<br>• `draft_patch` / `recording.saved` → `reloadTick`;<br>• `test_replay.*` → latest verdict per step.<br>Also holds the readers for the page, the detail and the link. |
| `runLive.ts` | new | Pure reducer for the run stream (ADR-0005 envelope): `map_item` (i/N + `row_label`, kept when later frames omit it), `awaiting_login` (one box per step/row), `run_result`, `run.<status>`, `run.login_resolved`, `step.<status>`. A box closes on the server's word: `login_resolved`, its row moving on, `run.running`, or a terminal status. `summaryCard()` drops any narrative unless it is verified. |
| `deviceStep.ts` | new | Readers for the bound recordings, the read-only step list (sensitive values masked `••••`; unclassified ⇒ write; submit point, login boundary, noise hints) and the test replay (verdict copy using step N = `seq + 1`, plus the diff lines). |
| `cards.ts`, `test/samples.ts` | edit | `run_result` added to the card union as the **generated** type `Extract<ContractChatCard, {card:"run_result"}>`. `isChatCard` refuses a non-verified card that carries a narrative (the schema cannot encode this — D-27). |
| `ui/RunResultView.tsx` | new | Numbers first. The narrative shows only when verified. "held" ⇒ an explicit note. Lists the artifact names. |
| `ui/CardView.tsx` | edit | Adds the `run_result` case. `RunStatusView` gets an optional "Xem trực tiếp" button. |
| `ui/useTeachLive.ts` | new | Hook: hydrate, then `follow(teachEventsSubscribe, lastEventId=last_event_seq)`, reload on `reloadTick`, send through the existing `teachSend`. A send that fails drops its pending line. |
| `ui/TeachPanel.tsx` | rewritten (181 LOC) | Opens a session by id (`openRequest` from a deep link) or from "Phiên dạy của tôi". A newly started session goes through the same live path. Activation is unchanged. |
| `ui/TeachConversation.tsx` | new | Presentational shared conversation; renders the `run_result` card on stored turns. |
| `ui/TeachSessionList.tsx` | new | "Phiên dạy của tôi" (`GET /teach?mine=1`). |
| `ui/TeachDeviceSteps.tsx` | new | Machine steps with a bound recording; reloaded on a draft or recording change. |
| `ui/TeachDeviceStep.tsx` | new | One step: "Xem bước (N)" shows a read-only list with no inputs (INV-2 / ADR recording-step-list-not-opchain-surface). "Chạy thử" calls `POST /devices/test-replays`. When the stream reports `test_replay.done` for that step, the full result is read (from either door). |
| `ui/TestReplayResult.tsx` | new | Verdict, file, diff (✓/✗), and a 5-row preview table. |
| `ui/useRunLive.ts` | new | Hook: `follow(runsSubscribe)`. On `run_result` → `GET /runs/{id}/summary`. Resume → `deviceJobRetry(job_id)` (`POST /devices/jobs/{id}/retry`, the Portal's route). |
| `ui/RunLivePanel.tsx` | new | Phase, map items `[i/N] <row> — <status>`, and per-row boxes "Đăng nhập cho: <row_label>" with "Tôi đã đăng nhập" (no input field) and "Đã báo — đang chạy tiếp…". Shows the result card. |
| `ui/CoworkApp.tsx` | edit (247 LOC) | Listens for `cowork://teach-open` + `teach_open_take` → opens the "Dạy việc" tab on that id. A refused link ⇒ an error note. New aside tab "Lượt chạy", shown only while a run is being watched. Opened from the chat run card or a waiting job. |
| `ui/ChatPanel.tsx`, `ui/MachinePanel.tsx`, `machine.ts` | edit | `onOpenRun` is passed down. `WaitingJob.run_id` is read so a waiting job can open its run ("Xem lượt chạy"). |
| Tests | new / edit | New: `teachLive.test.ts` (14), `runLive.test.ts` (11), `deviceStep.test.ts` (7), `liveStream.test.ts` (3), `ui/liveViews.test.tsx` (8).<br>Edited `ui/panels.test.tsx` to mock the new commands; the "sends a turn" test now hydrates the first turn from the server; `readWaitingJobs` expects `run_id`. |

## 2. Contracts consumed (read both sides; generated TS types where the repo has them)

- **Types:** `contracts/generated/ts/openapi.ts` (`import type` only, erased at build), for `TeachSessionDetail`/`Summary`/`Event`, `DeviceTestReplay`(+`Diff`), `RecordingStepsView`, `RunMapItemEvent`, `RunAwaitingLoginEvent`, `RunResultEvent`, `RunSummary`. The chat card comes from `schemas.ts` `ChatCard`.
- **Teach event wire** (`routes_teach_events._frame`):
  ```
  id: <seq>
  event: <kind>
  data: {seq, kind, at, door, payload}
  ```
- **Run wire** (`sse_drain`):
  ```
  id: <bus id>
  event: <kind>
  data: {event, data, ts, …}
  ```
  The contract kinds are published with exactly their contract keys (`run_frames.py`).
- **Bound recordings:** `GET /devices/recordings/sessions/{id}` → `{steps:[{step_key, recording_id, name, step_count, effect}]}`. This is the same route the Portal uses (`lib/deviceStepApi.ts`).
- **Resume:** `RunAwaitingLoginEvent.job_id` → `POST /devices/jobs/{job_id}/retry` (the existing `device_job_retry`). With no `job_id`, the button is disabled and says why.

## 3. Decisions (for spec §D "Autonomous Decisions")

- **AD-S2J-1:** The host command contract is a separate module, `ipcTeachLive.ts`. `IPC_COMMANDS` is untouched until the host registers the commands, to keep the host's surface-parity gate green (§0).
- **AD-S2J-2:** Cowork has its own pure reducer (`teachLive.ts`) rather than the Portal's `teachReducer`, because the two are separate bundles. It applies the same rules: events in `seq` order, dedup by `turn_id:role`, reload on `draft_patch`. Cowork writes no draft field, so it never PATCHes and never meets 409 `draft_version_stale`. It does track `draftVersion` for a future writer.
- **AD-S2J-3:** "Chạy thử" sends no `sample` and no `param_set_row_key`. Runtime values fall back to their defaults, and a missing required one returns 422 `param_missing`, which is shown. The spec wireframe's row picker ("Thử với dòng") would need `GET /workflows/{wf}/param-sets/{step}` through the host → debt D-S2J-2.
- **AD-S2J-4:** A sign-in box closes only on server events. A local click only marks "Đã báo"; that is how a Portal click and a Cowork click converge (R-16, ≤ 2 s = SSE latency).
- **AD-S2J-5:** The live run view is a 4th aside tab, "Lượt chạy", visible only while a run is being watched. It is opened from a chat `run_status` card or a waiting job (D-3 "Cowork · Lượt chạy"); there is no empty tab. Deep-linking a run by id is not in the spec, so it was not built.
- **AD-S2J-6:** "Xoá hồ sơ" was **not built**: the host exposes no IPC for it (S1-G §7) → debt.

## 4. Tests / exit gate (run 2026-10-22, `apps/cowork`)

- `npx vitest run`: **19 files, 174 passed**. The baseline before this task was 14 files / 131.
- `npm run build` (= `tsc --noEmit && tsc -p tsconfig.e2e.json && vite build`): clean, built in 268 ms.
- `src-tauri cargo test --test ipc_surface`: **19 passed** (the host gate that parses `ipc.ts`).
- **Red-when-removed:** 8 mutations, each reverted afterwards; every one turned at least one test red.
  - resume from `last_event_seq`
  - `run.login_resolved` closes the box
  - own-turn de-dup
  - sensitive value mask
  - `liveStream` tracks the last id
  - `isChatCard` refuses an unverified narrative
  - replayed-event dedup
  - the row moving on closes its box
- **Size:** largest `.tsx` is `CoworkApp.tsx` at 247 (all ≤ 300). `ipc.ts` is 469, `api.ts` 483 (unchanged), `cards.ts` 279.
- `scripts/secret-scan.sh` on all 31 touched paths: `BLOCK=0 WARN=0 INFO=0 CLEAN`. The `tax|hoadon|reconciliation` grep over production files: none.
- **Versions:** no new dependency (react 19.3.0, vitest 5.0.5, typescript 7.0.2, `@tauri-apps/api` 2.12.4 — all unchanged). Context7: n/a, no new library API.

### Scope

| Deliverable | Webview code + tests | Usable E2E on desktop |
|---|---|---|
| R-1: open by id + "Phiên dạy của tôi" + live events | ✅ | ❌ needs host cmds 1–4 + door header |
| R-6: read-only step list + "Chạy thử" + result | ✅ | ❌ needs host cmds 5–8 |
| R-16 / R-8: live run, map i/N, per-row login box, resume | ✅ | ✅ live stream + resume use existing commands; ❌ `run_result` card needs host cmd 9 |
| "Xoá hồ sơ" | ❌ no host IPC (debt) | ❌ |

## 5. REQUESTS TO OTHER OWNERS

**src-tauri owner** (one change; add each name to `cowork::IPC_COMMANDS`, `build.rs`, the capability, **and** `apps/cowork/src/ipc.ts::IPC_COMMANDS` — spread `TEACH_LIVE_COMMANDS` there):

| # | Command (camelCase args) | Core call | Returns |
|---|---|---|---|
| 1 | `teach_sessions_mine {page}` | `GET /teach?mine=1&page=` | JSON |
| 2 | `teach_session_get {sessionId}` | `GET /teach/{id}` | JSON |
| 3 | `teach_events_subscribe {sessionId, lastEventId?}` | `GET /teach/{id}/events`, header `Last-Event-ID` | `StreamHandle`; relay the raw text exactly like `runs_subscribe` (`chat::relay`) |
| 4 | `teach_open_take` + emit `cowork://teach-open` | parse `rai-cowork://teach?id=<[A-Za-z0-9_-]{1,128}>` in `ipc_links.rs` | `{session_id}`, or `{error:<code>}` for a bad link (same rule as `record`) |
| 5 | `teach_step_recordings {sessionId}` | `GET /devices/recordings/sessions/{id}` | JSON |
| 6 | `recording_steps_get {recordingId}` | `GET /recordings/{id}/steps` | JSON |
| 7 | `test_replay_start {input:{teach_session_id, step_key, recording_id}}` | `POST /devices/test-replays` | JSON (202 body) |
| 8 | `test_replay_get {testReplayId}` | `GET /devices/test-replays/{id}` (`^etr_[0-9a-f]{8,32}$`) | JSON |
| 9 | `run_summary_get {runId}` | `GET /runs/{id}/summary` | JSON |
| 10 | — | Send `X-AgentOS-Door: cowork` on **every** `/teach/*` request, both existing ones (`teach_start`, `teach_send`, `teach_attach`, `teach_undo`, `teach_activate`) and the new ones (1–3). Without it the server stores `door=null` for Cowork turns; the webview then falls back to equal-text matching, which works, but the audit loses the door. | — |
| 11 | `profile_delete {key}` (optional, S1-G D-8) | local `ProfileStore::delete` | needed for "Xoá hồ sơ" |

**Portal (S2-I1/I2):**
- The "Mở trên Cowork" link must be exactly `rai-cowork://teach?id=<session_id>`.
- "Tôi đã đăng nhập" on a run should call `POST /devices/jobs/{job_id}/retry`, the same route, so both doors converge on `run.login_resolved`.

**T-11 (lane):**
- The two-door lane on Cowork needs the host commands above.
- The webview plain-web bundle has no aside, so it shows no teach or run panels; drive Cowork through the desktop host or the simulated host.

## 6. Debt (orchestrator: ledger)

| # | Sev | Area | Description | Proposed fix |
|---|---|---|---|---|
| D-S2J-1 | P1 | cowork host | T-10 is not usable on the desktop until host commands 1–10 land (§5); the webview side is done and tested. | Host change per §5, then add the names to `ipc.ts::IPC_COMMANDS`. |
| D-S2J-2 | P3 | cowork | "Chạy thử" has no "Thử với dòng" picker for param sets or sample values (AD-S2J-3). | A host command for param sets, plus a picker. |
| D-S2J-3 | P2 | cowork | No "Xoá hồ sơ" for isolated profiles (needs host `profile_delete`; same root as D-8). | Host IPC, plus a button on the run login box / settings. |
| D-S2J-4 | P3 | cowork | Result-file names on `run_result` are listed but not downloadable from Cowork (needs a host download command for the run-artifact route). | A host command. |
| D-S2J-5 | P3 | cowork | Edge case: a Portal assistant `chat_turn` that lands while this door's own answer is still streaming marks the draft as stored. The draft text can then vanish briefly until this door's own stored turn arrives. Nothing is lost. | Correlate by `turn_id` once `teach_send` returns it. |
