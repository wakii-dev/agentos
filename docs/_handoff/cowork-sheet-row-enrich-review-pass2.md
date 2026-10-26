# cowork-sheet-row-enrich — Senior review pass 2 (rules §8.2–§8.8), outcome O1

> 2026-10-25 · branch `feat/datnm11/cowork-social-engagement-automation` (uncommitted tree vs `ci` @ 7093f7d0) · reviewer = senior architect, own reading + patching.
> Read: spec Rev 4.2, pass-1 review, handoffs stage-3 / 4-server / 4-client / 4b, orchestrator H1–H10; every Stage-4/4b file
> (`map_items.py`, `map_step.py`, `workflow_param_sets_store.py`, `config_tunables.py`, `page_readers/__init__.py`,
> `page_read_plan_retry.py`, `sheet_page_read.py`, `sheet_run_end.py`, `run_summary.py`, `_chat_dispatch.py`,
> `routes_chat_gateway.py`, `template_update.REASON_TEXT`, extension `cdp.ts` / `host-input.ts` / `replay-job.ts` / `sw.ts`
> release path, host `jobs/pace.rs` / `job_kinds.rs` / `runtime.rs`, Cowork `runLive.ts` / `useRunLive.ts` / `RunLivePanel.tsx` /
> `ErrorRecoveryView.tsx` / `CoworkApp.tsx`, ADR-0090 Amendment 2, READMEs, size baseline).
> No cluster touch, no redeploy, no process killed, no commit/push/stash. The E2E lane the orchestrator launched finished while I
> worked: **32/32 checks passed, EXIT=0** (log `…/scratchpad/e2e-run2.log`, read only) — on the images deployed before the patch below.

**VERDICT: INCOMPLETE** — 0 open P0–P1 code findings (one new P1 found and patched); **R-6 and R-9 have code + tests ✅ but no
E2E evidence** for the Stage-4 behaviours (breaker, link dedupe, dedicated window, pacing, retry chip): the lane has no scenario
for them (§8.3: ✅ needs E2E). Needs: redeploy `api` (patch below) + a lane scenario (SR-4, §5) + the human real-Chrome check.

## 1. Findings

| Sev | file:line | Description | Action |
|---|---|---|---|
| **P1** | `services/runtime/ai/page_read_plan_retry.py` `retry` (was: `_lock` + `_source` + checks + `_result_copy` inline in the coroutine) ↔ `services/api/_chat_dispatch.py::chip_turn_stream` (`with kb_connection(): await sheet.retry_chip(...)`) | **Event-loop deadlock on a double click / replayed chip.** Request A took `pg_advisory_xact_lock` with a SYNC psycopg call on the API loop thread, then `await start_run(...)` with its transaction (and the lock) open. Request B on the same uvicorn loop called the same sync lock ⇒ blocked the loop thread itself ⇒ A could never resume ⇒ the whole API process hangs until Postgres kills A's session (`idle_in_transaction_session_timeout`, 60 s default) — then A's commit fails. Also every DB read and the MinIO copy upload (≤ template max bytes) ran on the loop. | **FIXED** — `_prepare` (lock, ownership, status, failed rows, read grant, result copy) and `_record` run via `asyncio.to_thread`; only `start_run` stays on the loop. A waiting request now waits in a worker thread; after A's transaction commits it re-reads the session and returns A's run (idempotent). New test `test_two_concurrent_retries_start_one_run_without_blocking_the_event_loop` — **red when the lock step is moved back onto the loop** (verified: hung, then `1 failed in 63.79s`), green patched. |
| P3 | same file, `_lock` key `page_read_retry|<tenant>|<run_id>` + `retries` read before the lock | Lost update: retries of two DIFFERENT runs of one teach session read-modify-write the same proposal blob (`retries`) under different locks ⇒ one record can be lost ⇒ that run could later be retried twice. | **FIXED** with the P1 — lock per teach session (`…|<tenant>|<sid>`), `retries` re-read after the lock (`_held`) and again before writing (`_record`). |
| P2 (scope) | `scripts/e2e/sheet_row_enrich_scenarios.py` (SR-1/2/3 only) | No E2E for R-6 breaker ("checkpoint giả ⇒ lượt tạm dừng sau 3 dòng"), duplicate links, dedicated window ("người dùng mở tab khác không ảnh hưởng"), pacing, nor the R-9 retry chip. Lane 32/32 proves only what Stage 3 proved. | **OPEN** — next stage: SR-4 (see §5). |
| P2 (spec) | spec §Requirements R-6 vs code | Deviations not in the spec deviation table / Changelog: (1) breaker trips on ANY failed row (job failed or read `failed`), spec says "đăng nhập/checkpoint" — needed because `login_wall` cannot be seen yet (TD-1912), fail-safe; (2) "tạm dừng, hỏi người dùng" is implemented as "the remaining rows end `paused_after_failures` + the run ends with «Thử lại các dòng lỗi»", not a resumable pause; (3) "nghỉ 2–4 s" is a per-origin **start-to-start** spacing, so a row whose job takes ≥ 4 s gets no extra rest. All three are defensible; ADR-0090 Amendment 2 states (1)/(2) but the spec does not. | Orchestrator: spec Rev 5 Changelog + deviation rows + §Tasks Stage 4 + Reviewer Log pass 2 (reviewer did not edit the spec — single owner). |
| P2 (docs) | `docs/project/tracker.md` | No Nhật ký line for Stage 4 / 4b / review pass 2 (last line: Stage 0–3 + review 1). | Orchestrator, same commit (rules §1.10). |
| P3 | `services/runtime/intent/sheet_run_end.py:110-119` `_paused_after` | The title's "K dòng" reads the CURRENT `AGENTOS_MAP_BREAKER_CONSECUTIVE`, while the run used the K frozen at expansion (`map_breaker.after`) — wrong number after a config change. | Ledger TD-1934. |
| P3 | `page_read_plan_retry.failed_rows` | Rows refused at expansion (`invalid_url`, `param_*`) are offered for retry and fail again deterministically. | Ledger TD-1935. |
| P3 | `map_items.ONLY_ROWS_INPUT` via `POST /runs` (`_run_start_service.build_run_inputs` passes it through) | `_map_only_rows` is client-settable, unlike the server-owned `_execution_options` / `_param_clock`. Checked: it can only NARROW the rows of the input the same caller supplies (unknown key / bad shape fail loud, definition unchanged, other rows neither dispatched nor rewritten), so a run-form user gains nothing beyond what `runs.trigger` + their own file already allow; it cannot reach another user's file or run. Naming convention only. | Ledger TD-1936 (document as a public run input, or make it server-owned and set by the retry path only). |
| P3 | `page_readers.MAX_PACE_MS` ↔ `jobs/pace.rs::PACE_MAX_MS` | Same cap (60 000) on both sides but not pinned by a drift test (`DEDICATED_TAB` is, in `native_bridge.rs`). Server cap > host cap would fail every row `payload:pace`. | Ledger TD-1937. |
| P3 | `jobs/pace.rs::Pacer` | Reservation is taken on arrival: a job aborted or denied after reserving still pushes the next start; `jobs_in_flight` counts a waiting job; the job's `timeout_at` is not re-checked after the wait. Bounded (≤ 120 s per job, per origin, device concurrency 1). | Ledger TD-1938. |
| P3 | `cowork-extension/src/cdp.ts::attachJobWindow` | The window id lives only in the service-worker closure: a SW restart mid-job orphans the window; pop-ups/new tabs the page opens outlive the job window. No privilege issue (the window only runs the job's own steps, starts at `about:blank`, no new permission). | Ledger TD-1939. |
| P3 | `services/runtime/ai/page_read_plan_retry.py` | Other writers of the proposal blob (`page_read_plan.start`, …) do not take the session lock; a stale write after a retry would drop `retries` (then a second retry of the same run is possible). | Ledger TD-1940. |
| Note | breaker determinism | Checked: device j of an armed map depends on skill j-c; `_breaker_tripped` reads only the frontier snapshot of the K prior skill ids; an undecided prior row is "not failed" (never guesses) ⇒ replay-safe. Cancel / awaiting-login re-raised in `collect_child`; a paused device child never calls `execute`. Duplicate rows and rows refused at expansion are outside the sequence (as documented). | — |
| Note | dedupe × only_rows × breaker | `only_rows` runs before `dedupe_rows` (a retried duplicate gets its own job when its owner is not retried) and before the `max_rows` check; a failed shared job fails every row of that link (`map_item_source`). | — |
| Note | dedicated window / pacing security | Extension: `tab` other than absent/"dedicated" ⇒ `invalid_tab` before any tab is queried; window closed through the one release path (success, failure, cancel, resume end, expiry, `onSessionLost`, attach refused). Host: `tab` forwarded only as the validated literal, `pace` never forwarded; wait is per job task before `decide` (revoked grant honoured; other origins never wait). No cross-origin state beyond a per-origin `Instant`. | — |

### §8.2 step 5 answers
- (a) Symptom patch / special case for one sample? **No new one.** The breaker, dedupe, `only_rows`, `job_options` are generic (driven by profile DATA `fetch` and run inputs). Known: `REASON_TEXT["comments_restricted"]` (TD-1908) — unchanged.
- (b) File/line not traceable to the spec? None. `MapProgressLine` / remaining-time estimate traces to the spec's Executing state ("Đang đọc bài 37/200 · còn khoảng 28 phút"); `_chat_dispatch.chip_turn_stream` + 1 route line and `CoworkApp.tsx` 1 prop are the minimal R-9 wiring (flagged by their agents). Spec status drift → P2 row above.
- (c) Symbol possibly non-existent? None: `asyncio.to_thread`, `pg_advisory_xact_lock(hashtextextended(...))`, `teams_session_store.get/get_scoped/update`, `start_run(RunRequest, principal, None)`, `chrome.windows.create/remove`, `rand::fill`, `tokio::time::sleep_until` all grepped / exercised by the tests run below.
- (d) Khuôn + canonical path? Yes, with the one exception fixed: the retry coroutine did blocking work on the loop while the module's sibling (`_chat_dispatch._start_sheet_plan`) already offloads `page_read_plan.start` with `asyncio.to_thread` — now the same pattern. Runs start through canonical `routes_runs.start_run`; rows through `input_rows` → `expand_one`; cards through `sheet_run_end.recovery_card` (one builder for chat and summary).

## 2. Scope — O1 (R-1, R-2, R-5…R-9)

| Req | Status | Evidence |
|---|---|---|
| R-1 Attach + profile | ✅ | unchanged since pass 1; lane SR-1.1 PASS (this run) |
| R-2 work_plan | ✅ (deviation recorded Rev 4.2 / OQ-14 A) | unchanged |
| R-5 Q0–Q3 | ✅ | unchanged; lane SR-1.3/1.4 + SR-3 PASS (this run) |
| R-6 ≥200 rows | **⚠ code ✅ · tests ✅ · E2E partial** | ✅ E2E: 200 rows (SR-2.4 197/1/2, 438 s, 2.19 s/row, 199 host jobs), out-of-origin row ❌ with no job (SR-2.5). ✅ code+tests (red-when-removed in stage-4 handoffs): dedupe (`test_row_enrich_stage4.py` 4 rows/2 links ⇒ 2 jobs), breaker K (pauses after a job failure + an unread page, non-consecutive never trips, K=0 off), `tab`/`pace` payload + host checks + extension window (15 vitest, 11 + 1 cargo). ❌ E2E: breaker on a fake checkpoint, duplicate links, `tab: dedicated` / spacing asserted on the host record, real-Chrome "other tab unaffected" (human). |
| R-7 verify | ✅ (login_wall gap TD-1912) | unchanged |
| R-8 copy by cell | ✅ | lane SR-1.9…1.12, SR-2.6 PASS |
| R-9 partial errors | **⚠ code ✅ · tests ✅ · E2E partial** | ✅ E2E: `collect` + `partially_failed` (SR-2). ✅ code+tests: «Thử lại các dòng lỗi» from the chat relay (`end_cards`) and after it (`RunSummary.recovery`, 4b), retry = same workflow on the previous copy with `_map_only_rows` (12 retry tests incl. the new concurrency one; real expansion dispatches only the failed row; untouched rows keep the first run's numbers), chip 403/404/409 before the stream, TD-1907 counts. ❌ E2E: no lane step clicks the retry chip. `failed` runs after the relay get no card (TD-1933). |

## 3. Boundary table (new contracts; both sides read field by field)

| Contract | Side A | Side B | Match | Notes |
|---|---|---|---|---|
| profile `fetch {dedicated_window: bool, min_interval_ms, jitter_ms: int 0…60000}` | `page_readers/_check_fetch` (exact keys, fail-loud) | `job_options` → `{tab?: "dedicated", pace?: {min_interval_ms, jitter_ms}}` | ✅ | `pace` always carries BOTH members when any is non-zero |
| job payload `tab` | `map_items._device_child` (`inputs.update(options)`) → `edge_dispatch_kinds.job_payload` | host `jobs/pace.rs::read_tab` (absent \| `"dedicated"`, else `payload:tab`) | ✅ | pinned `native_bridge.rs` (`DEDICATED_TAB` both sides) |
| job payload `pace` | same | host `read_pace` (object of exactly 2 u64 ≤ 60 000, else `payload:pace`) | ✅ | caps equal but not pinned (TD-1937) |
| `replay.start.tab` | host `job_kinds::extension_body` (inserts only the validated literal; `pace` never sent) | extension `host-input.readTab` (`undefined` / `"dedicated"` / `null` ⇒ `invalid_tab`) → `replay-job.startReplay` → `attachJobWindow` | ✅ | `replay_start_carries_tab_when_dedicated_and_never_pace` |
| `_map_only_rows {<map id>: [row_key]}` | `page_read_plan_retry.retry` → `start_run` → `runs.inputs_json` | `workflow_param_sets_store.input_rows` → `map_items.only_rows` | ✅ | traced by `test_the_retry_run_reads_only_the_failed_row_and_the_copy_keeps_every_row` (real expansion + reader + merge + report) |
| `error_recovery.actions[0] = {id: "sheet_read:retry:<run_id>", label, kind: "retry_failed"}` | `sheet_run_end.recovery_card` (+ `retry_label` validity) | Cowork `ErrorRecoveryView` → `chat.pickChip(id)` → `POST /chat {kind: chip, chip_id}` → `_label_or_422` → `chip_turn_stream` → `retry_run_of` | ✅ | form naming the label never retries (test) |
| `RunSummary.recovery` (`RunSummaryRecovery {card: error_recovery, run_id?, title, reason_text, failed_rows?, actions[≥1]}`) | `run_summary.recovery` (same builder) + OpenAPI | Cowork `summaryRecovery` (`isChatCard`) → `RunLivePanel` → `ErrorRecoveryView` | ✅ | mirror of `chat-card.schema.json` pinned by a test; route body validated against the contract |
| `parts[].ok/reason` (TD-1907) | `map_step.collect` (`read_failure`) | `map_items.terminal_status`, `page_read_plan_retry.failed_rows`, `row_summary` | ✅ | SR-2 summary 197/1/2 consistent |
| `paused_after_failures` reason | `map_items.collect_child` | `template_update.REASON_TEXT` (note text), `sheet_run_end._paused_after` (title) | ✅ | K in title = current config (TD-1934) |
| Value traced E2E through the NEW contracts | — | — | ❌ | none yet (lane has no Stage-4 step) — see §5 |

## 4. Tests run (real output)

```
# Python (source tmp/test-env.sh, local PG 127.0.0.1:5435, -n 0)
pytest services/tests/test_row_enrich_stage4_retry.py                                   → 12 passed in 21.44s
red-when-removed (lock step moved back onto the loop, then restored + cmp):             → 1 failed in 63.79s (hung until the DB killed the session)
pytest test_row_enrich_stage4*.py test_map_rows_from_input.py test_page_read_plan*.py test_chat_page_read_turn*.py
  test_page_read_chat_integration.py test_page_readers*.py test_teach_rec_map_compile.py test_teach_rec_pb_map.py
  test_teach_rec_map_param_sets.py test_teach_rec_gc_map_gate.py test_run_workflow_replay.py test_run_terminal_degrade.py
  test_chat_gateway_routes.py test_run_summary_row_enrich.py test_run_status_contract.py test_chat_cards_schema.py
  test_template_update.py test_de_job_lifecycle.py                                      → 447 passed in 80.43s
ruff check page_read_plan_retry.py test_row_enrich_stage4_retry.py                      → All checks passed!
# Extension (Node 20.20.2)   npm test → Tests 285 passed (285) · npm run typecheck → clean
# Cowork webview (Node 24.15.0)  npx vitest run → Test Files 33 passed · Tests 309 passed · npx tsc --noEmit → clean
# Rust  cargo test --locked → lib 476 passed · ipc_surface 20 · native_bridge 9 · native_install 12 · golden2 1 ignored
# Rust code-LOC (scripts/rs-code-loc.awk): jobs.rs 706 (ceiling 706 ✓) · runtime.rs 649/692 · lib.rs 507/520 · ipc.rs 591/601 ·
#   job_kinds.rs 446 · pace.rs 146 · notice.rs 100 · enforcer.rs 490 — all within budget/ceiling
# Guardrails / scan — temporary GIT_INDEX_FILE (copy of the real index + `git add -A`), real index untouched
bash scripts/lint-guardrails.sh --staged   → PASSED WITH WARNINGS: 13 (all pre-existing broad excepts); size budget PASS
bash scripts/secret-scan.sh --staged       → BLOCK=0 WARN=0 INFO=1 (test fixture reel id, whitelisted; not an id of the customer sample) CLEAN
# E2E (orchestrator's lane, observed only): scripts/e2e/sheet_row_enrich_e2e.py → 32/32 checks passed, EXIT=0
```

## 5. Remaining work (not patched — needs a stage / the orchestrator / a human)

1. **Redeploy** `./scripts/deploy-fast.sh api` (the retry patch is API-side) — worker unchanged by this pass.
2. **SR-4 lane scenario** (`sheet_row_enrich_scenarios.py`, owner = orchestrator): a sheet with (a) two rows of one link + a fragment/trailing-slash twin ⇒ one host job for them, both rows get numbers; (b) ≥ 4 consecutive links to a fake checkpoint/blocked page then good links ⇒ exactly 3 host jobs on the bad run, the rest `paused_after_failures`, title "Em tạm dừng sau 3 dòng…"; (c) click the retry chip (`sheet_read:retry:<run>`) after making the pages good ⇒ new run dispatches only the failed rows, copy keeps every other row, a second identical chip returns the same run; (d) assert `HostRunner.handled[*].tab == "dedicated"` and per-origin `started_at` gaps ≥ `min_interval_ms`.
3. **Human (Stage-3 checklist)**: real Chrome — the job window opens unfocused behind the person's window, the active tab is untouched, the window closes after each row (macOS + Windows).
4. **Spec / tracker sync** (orchestrator): §1 P2 rows — Rev 5 Changelog, deviation rows (breaker trigger, stop-and-retry instead of resumable pause, start-to-start pacing), §Tasks Stage 4/4b ✅/❌, Reviewer Log pass 2, tracker Nhật ký.
5. Ledger lines below.

## 6. Patches made in this pass

| File | Change |
|---|---|
| `services/runtime/ai/page_read_plan_retry.py` (205 → 244) | `_prepare` / `_record` / `_held`; `retry` offloads both with `asyncio.to_thread`; lock per teach session; docstring |
| `services/tests/test_row_enrich_stage4_retry.py` | + `test_two_concurrent_retries_start_one_run_without_blocking_the_event_loop` (red-when-removed verified) |
| `docs/_handoff/cowork-sheet-row-enrich-review-pass2.md` | this report |

## 7. TECHDEBT lines (for the orchestrator to append — reviewer did not edit the ledger)

```
| TD-1934 | 2026-10-25 | P3 | worker | review cowork-sheet-row-enrich pass2 | `sheet_run_end._paused_after` says "sau K dòng" with the CURRENT `AGENTOS_MAP_BREAKER_CONSECUTIVE`, not the K frozen into the run (`map_breaker.after`) ⇒ wrong number after a config change | Read K from the run's expanded steps / the paused part, fall back to the setting | Open |
| TD-1935 | 2026-10-25 | P3 | api | review pass2 | `page_read_plan_retry.failed_rows` offers rows refused at expansion (`invalid_url`, `param_*`) for retry; they fail again deterministically | Exclude expansion-refusal reasons from the retry set (or say in the card that those links must be fixed in the file) | Open |
| TD-1936 | 2026-10-25 | P3 | api | review pass2 | `_map_only_rows` is a client-settable run input (`build_run_inputs` passes it through), unlike server-owned `_execution_options` / `_param_clock`; it only narrows rows (no privilege gain) but the `_` prefix suggests server-owned | Document it as a public run input in api-contract, or make it server-owned and set only by the retry path | Open |
| TD-1937 | 2026-10-25 | P3 | cowork | review pass2 | `page_readers.MAX_PACE_MS` and host `jobs::pace::PACE_MAX_MS` (both 60 000) are not pinned by a drift test; a larger server cap would fail every row `payload:pace` | Pin both in `native_bridge.rs` (like `DEDICATED_TAB`) or a contract constant | Open |
| TD-1938 | 2026-10-25 | P3 | cowork | review pass2 | `Pacer` reserves on arrival: an aborted/denied job still delays the next start; `jobs_in_flight` counts waiting jobs; `timeout_at` not re-checked after the wait | Release the reservation on abort/deny; report waiting separately; fail an expired job after the wait | Open |
| TD-1939 | 2026-10-25 | P3 | cowork-extension | review pass2 | `attachJobWindow` keeps the window id only in the SW closure: a service-worker restart mid-job orphans the window; pop-ups the page opens outlive the job window | Persist the job window id (`chrome.storage.session`) and close it on SW start; close tabs opened from the job window on release | Open |
| TD-1940 | 2026-10-25 | P3 | api | review pass2 | Proposal-blob writers other than the retry (`page_read_plan.start`, …) do not take the per-session lock; a stale write after a retry would drop `retries` ⇒ a second retry of one run possible | Take the same session lock (or a JSONB `jsonb_set` on `retries`) in every proposal writer | Open |
```
(IDs continue after TD-1933 as of this pass — re-number if the ledger moved.)
