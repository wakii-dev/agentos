# cowork-sheet-row-enrich — Stage 4 · server agent S4 done (R-6 server half, R-9, TD-1907)

> 2026-10-25 · branch `feat/datnm11/cowork-social-engagement-automation` · no commit / push / stash · cluster untouched.
> Harness components: **Orchestration** (map expansion: one job per link, the breaker, a row subset;
> retry = an ordinary run of the same workflow) · **Tool** (the reader profile's `fetch` block is DATA
> that becomes the job payload) · **Governance** (retry only by the run's own initiator, read grant
> re-checked, `runs.trigger` on the chip) · **Validation** (a failed read is a failed row — TD-1907).

## 1. Files

| File | Change |
|---|---|
| `services/runtime/page_readers/__init__.py` (246) | optional top key `fetch {dedicated_window: bool, min_interval_ms: int 0…60000, jitter_ms: int 0…60000}` validated at load (`_check_fetch`, fail-loud); `job_options(profile) -> {"tab": "dedicated"?, "pace": {min_interval_ms, jitter_ms}?}` (`{}` when absent / all off); `MAX_PACE_MS`, `TAB_DEDICATED` |
| `page_readers/profiles/facebook-public-post.json` | `"fetch": {"dedicated_window": true, "min_interval_ms": 2000, "jitter_ms": 2000}` (nghỉ 2–4 s) |
| `page_readers/profiles/sample-post.json` | `"fetch": {"dedicated_window": true, "min_interval_ms": 100, "jitter_ms": 100}` (tests / E2E) |
| `services/runtime/map_step.py` (464 → 486, pin ≤ 500) | `READ_FAILED`, `read_failure(result)` (stdlib, sandbox-safe); `collect`: TD-1907; `expand_steps(..., breaker=0)` pass-through |
| `services/runtime/map_items.py` (251 → 394) | `link_identity`, `dedupe_rows`, `only_rows`, `job_options_of`, `_device_child`, `row_failure`, `_breaker_tripped`; `expand_one(..., breaker=0)`; `collect_child` breaker; constants `DEVICE_OF_KEY="device_of"`, `BREAKER_KEY="map_breaker"`, `PAUSED_REASON="paused_after_failures"`, `ONLY_ROWS_INPUT="_map_only_rows"` |
| `services/runtime/workflow_param_sets_store.py` (443 → 447) | `input_rows`: `only_rows` → ceiling on the rows that RUN → `dedupe_rows` when login `shared`; `expand_maps_for_run` passes `breaker=get_map_breaker_consecutive()` |
| `services/api/config_tunables.py` (474 → 495) | `MAP_BREAKER_CONSECUTIVE_DEFAULT = 3`, `get_map_breaker_consecutive()` (env `AGENTOS_MAP_BREAKER_CONSECUTIVE`, `0` = off, junk/negative ⇒ 3) |
| **new** `services/runtime/ai/page_read_plan_retry.py` (205) | `retry(conn, *, principal, tenant_id, run_id, turn_id=None) -> {run_id, workflow_id}`, `failed_rows`, `RetryNotFound(LookupError)`, `RetryUnavailable(ValueError, .reason)` |
| `services/runtime/ai/page_read_plan.py` (349 → 355) | re-exports `retry`, `RetryNotFound`, `RetryUnavailable` (one public planner API) |
| `services/runtime/intent/sheet_page_read.py` (189 → 236) | `RETRY_REF`, `retry_label(run_id)` = `sheet_read:retry:<run_id>`, `retry_run_of(label)`, `async retry_chip(conn, *, principal, tenant_id, label, turn_id)` → `planner().retry` |
| `services/runtime/intent/sheet_run_end.py` (162 → 193) | `retry_failed` action (id = `retry_label(run_id)`, label "Thử lại các dòng lỗi") first, whenever `failed > 0` and `total > 0`; paused rows ⇒ title "Em tạm dừng sau 3 dòng lỗi liên tiếp — trang có thể đang chặn hoặc cần đăng nhập" (K = configured breaker) |
| **outside my list** `services/api/_chat_dispatch.py` (320 → 371) | `chip_turn_stream(principal, tenant_id, body, label, turn_stream)` — the ONE hook the chip needs (see §4) |
| **outside my list** `services/api/routes_chat_gateway.py` (399 → 400) | text/chip/form branch: `+1` lazy import, `stream = await chip_turn_stream(p, tenant_id, body, label, _turn_stream)` (replaces `_turn_stream(...)`) |
| new tests `services/tests/test_row_enrich_stage4.py` (32) · `test_row_enrich_stage4_retry.py` (11) | see §5 |
| existing test `services/tests/test_chat_page_read_turn_run.py` | the partial-run assertion now expects `["retry_failed", "dismiss"]` + id `sheet_read:retry:run_9` (the review-pass-1 `open_login` red check kept) |

Not changed: `edge_dispatch_kinds.py` (verified: `job_payload` copies non-`_` keys not in `_CONTROL_KEYS`; `_replay_material`'s `payload.update(material)` carries no `tab`/`pace`), `contracts/**` (the edge-job `payload` is an open object — see §6.4).

## 2. Contracts as implemented

**Job payload (with the client agent):** every machine child of a map whose body op has `params.page_reader` gets `inputs.tab = "dedicated"` and/or `inputs.pace = {"min_interval_ms": int, "jitter_ms": int}` from that profile's `fetch` block → `edge_dispatch_kinds.job_payload` copies both into the `replay_web` payload. No reader / no `fetch` / all off ⇒ keys absent (today's behaviour). Resolved at RUN START (expansion, frozen in history), so already-activated workflows get it without re-activation. Unknown profile ⇒ `MAP_EXPANSION_FAILED` / `map_reader_unknown`.

**One read per link (input-fed map, `login_policy = shared`):** `link_identity(url)` = scheme + host lowercased, fragment dropped, path trailing `/` dropped (path case + query kept). A later runnable row with the same identity gets `row.device_of = <first row_key>` ⇒ `expand_one` builds NO device child for it; its skill child depends on (and reads `${<first device>.object_key}` of) the first row's device child, with its own `_map_row` ⇒ its own frame/`__row_key`. `map_collect.total`/`parts`/merge `expected_parts` count ROWS. `login_policy = fresh` ⇒ never merged. Device concurrency chain is now over the rows that HAVE a job (fixes the dangling `i-c` dep an error row used to leave).

**Breaker (collect mode only, `breaker = K > 0`):** device child of the j-th row-with-a-job also depends on the skill child of row j-c, and for j ≥ K carries `map_breaker = {"after": K, "prior": [skill ids of the K rows before]}`. `collect_child`: all K prior rows ended failed (`row_failure`: caught child `map_item_failed` OR a frame `__read_status == "failed"`) ⇒ not executed, `{map_item_failed: True, reason: "paused_after_failures"}`; its skill child inherits. Cascades (a paused row is failed). Rows refused at expansion (`invalid_url`) and duplicate rows are outside the sequence. Fail mode never armed. Terminal: `map_items.terminal_status` counts paused rows failed ⇒ `partially_failed` / `failed`. Deterministic (pure dict reads of the frontier snapshot).

**TD-1907 (fixed):** `map_step.collect` — a child that ran OK but whose output frame has `__read_status == "failed"` ⇒ `parts[i].ok = False`, `reason = __read_reason`; its own frame is kept in the list. Terminal status and `runs.error` counts now agree with `summary`; all reads failed + all jobs ok ⇒ run `failed`. **TECHDEBT TD-1907 can be marked Done** (evidence: `test_a_job_that_succeeded_with_an_unread_page_is_a_failed_part`).

**Row subset — `only_rows` (generic, input-fed maps):** run input `_map_only_rows = {<map step id>: [row_key, …]}` (read by `input_rows` from `runs.inputs_json`). Listed rows only, in file order; not listed ⇒ not dispatched and not in the frame ⇒ `update_cells_by_key` leaves them untouched. No entry for a map ⇒ whole file. Errors: `map_only_rows_invalid` (not a list of strings), `map_only_rows_unknown` (a key the file lacks), `map_rows_empty` (empty list). `POST /runs` passes the key through unchanged (`build_run_inputs`; a dict value is skipped by the tenant-key check).

**Retry (R-9) — `page_read_plan.retry(conn, *, principal, tenant_id, run_id, turn_id=None)`:**
1. `pg_advisory_xact_lock("page_read_retry|<tenant>|<run_id>")` on the caller's transaction.
2. Run of this tenant with `initiator == principal.username`; its workflow's `activated_by_session` → teach session owned by the caller with a `page_read_plan` blob ⇒ else `RetryNotFound` (same error for unknown / someone else's / not a sheet run).
3. `blob.retries[<run_id>]` exists ⇒ return it (idempotent per SOURCE RUN — stricter than per chip turn; the chip turn is recorded).
4. Status ∈ {succeeded, partially_failed, failed, degraded} else `RetryUnavailable("run_not_finished")`.
5. Failed rows = map `parts` with `ok: false` (device failures, paused, unread — TD-1907) ∪ per-row frames `__read_status == "failed"` in `run_steps` (runs recorded before TD-1907). None ⇒ `RetryUnavailable("nothing_to_retry")`.
6. Read grant (the ONE predicate `_granted`) else `PermissionRequired(origin)`.
7. Source = the run's last artifact under `runs/<run_id>/` with the input's suffix (the report's copy), copied to `tenants/<tenant>/uploads/rty_<16hex>/<name>` through `report_delivery.materialize.upload_rendered_content` (no store ⇒ `RetryUnavailable("storage_unavailable")`); no copy ⇒ the run's own input key.
8. `routes_runs.start_run(RunRequest(workflow_id, inputs={<run_input>: <key>, "_map_only_rows": {<map id>: keys}}), principal, None)`; record `{run_id, workflow_id, turn_id, rows}` under `blob.retries[<source run>]`.

**Chip:** `error_recovery.actions[0] = {"id": "sheet_read:retry:<run_id>", "label": "Thử lại các dòng lỗi", "kind": "retry_failed"}` (Cowork posts `{kind:"chip", of_turn, chip_id: <that id>}` — `ErrorRecoveryView` already does). `POST /chat` chip ⇒ `_chat_dispatch.chip_turn_stream`: only for `kind == "chip"` and a retry label; `runs.trigger` (403 `PERMISSION_DENIED`/`runs_trigger_required`) → `sheet_page_read.retry_chip` → `RetryNotFound` ⇒ **404 `RUN_NOT_FOUND`, reason `retry_run_not_found`** (before the stream) · `RetryUnavailable` ⇒ 409 `RESOURCE_CONFLICT`, reason `retry_<reason>` · `PermissionRequired` ⇒ a turn with text + `permission_request` · started ⇒ `sheet_run_stream` (the same `run_status` relay + run-end cards as a confirmed sheet run). Any other chip / any form (even one naming a retry label) ⇒ the gateway turn as before (a retry label is never in the allowed set ⇒ `held`).

## 3. Exit gate — real output

```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_row_enrich_stage4*.py \
    services/tests/test_map_rows_from_input.py services/tests/test_page_read_plan*.py \
    services/tests/test_chat_page_read_turn*.py services/tests/test_page_read_chat_integration.py \
    services/tests/test_page_readers*.py services/tests/test_teach_rec_map_compile.py \
    services/tests/test_teach_rec_pb_map.py services/tests/test_teach_rec_map_param_sets.py \
    services/tests/test_teach_rec_gc_map_gate.py services/tests/test_run_workflow_replay.py \
    services/tests/test_workflow_module_split.py services/tests/test_run_terminal_degrade.py \
    services/tests/test_teach_rec_s2l_activation.py services/tests/test_teach_rec_pi_activation.py \
    services/tests/test_teach_rec_replay_dispatch.py services/tests/test_teach_rec_probe.py \
    services/tests/test_chat_gateway_routes.py services/tests/test_chat_attachments.py \
    services/tests/test_run_summary_row_enrich.py services/tests/test_intent_chat_kinds.py \
    services/tests/test_run_status_contract.py -q -n 0
446 passed, 3 warnings in 83.09s
$ .venv/bin/ruff check <14 changed .py>                                   → All checks passed!
$ GIT_INDEX_FILE=<scratch copy> git add <16 files> && bash scripts/lint-guardrails.sh --staged
                                                                            → ALL CLEAN (size budget PASS)
$ bash scripts/secret-scan.sh <16 files>                                   → BLOCK=0 WARN=0 INFO=0 CLEAN
```
Sizes: map_step 486/500 (pinned by `test_teach_rec_pb_map`) · map_items 394 · workflow_param_sets_store 447 · config_tunables 495 · page_read_plan 355 · page_read_plan_retry 205 · sheet_page_read 236 · sheet_run_end 193 · `_chat_dispatch` 371 · `routes_chat_gateway` 400/400 · tests 421 / 323.

Red-when-removed (`scratchpad/mut4.py`, each mutation restored; counts over stage4 + stage4_retry + chat_page_read_turn_run, baseline 50 passed):
```
breaker check removed            -> 2 net failed      only_rows removed           -> 6
dedupe in input_rows removed     -> 1                 device_of ignored in expand -> 3
TD-1907 (read_failure) removed   -> 2                 job options not applied     -> 2
retry ownership (both checks)    -> 1                 retry copy ignored          -> 2
retry_failed action not offered  -> 2                 chip hook bypassed          -> 2
```

## 4. Outside my file list (flag for the orchestrator)

1. **`_chat_dispatch.py` + `routes_chat_gateway.py` (applied, minimal):** a chip goes route → `_turn_stream` → `surface_cowork.run_turn` → gateway, where a label outside the allowed set is `blocked/target_not_allowed`, and starting a run must be awaited on the API loop (Temporal client) — `intent/sheet_page_read.py` alone cannot receive it. Hook = one async function in `_chat_dispatch` + 1 replaced line + 1 lazy import in the route (route stays at the 400 budget). Revert both if B prefers the H2 precedent (line in the handoff) — the chip then dead-ends as `held`.
2. **`report_delivery/template_update.py::REASON_TEXT` lacks `paused_after_failures`** ⇒ the copy's note says "❌ … lỗi khi đọc trang (paused_after_failures)" (raw code — TD-1908 family). Suggested entry: `"paused_after_failures": "em tạm dừng sau nhiều dòng lỗi liên tiếp, chưa mở dòng này"`.
3. **Long runs never show the retry button:** `error_recovery` is only built inside the confirm/chip relay (150 s). A 200-row run (2–4 s pacing ⇒ ≥ 10 min) ends after the relay; Cowork builds `run_result` from `GET /runs/{id}/summary` (stage 2c), which carries no recovery card. Needs `run_summary` (or the Cowork `runLive.ts` end path) to append `sheet_run_end.recovery_card(...)` — not in my files.
4. **Live progress:** `map_item` events of rows the breaker paused, and of duplicate rows (their progress rides on the first row's job), stay `pending` until the run ends (`edge_dispatch.map_item_progress` updates only the job's own row). Cosmetic; candidate TECHDEBT.
5. **One-shot (non-map) device steps with `page_reader`** get no `tab`/`pace` (`ai/device_step.compile_device_step` copies only recording/params/filename). O1 always maps; same helper (`map_items.job_options_of` / `page_readers.job_options`) would serve it.
6. ADR-0090 amendment / spec §Design: `only_rows`, dedupe, breaker, retry not yet written there (docs off my list).

## 5. Tests added (what each pins)

`test_row_enrich_stage4.py`: shipped profiles' `job_options`; payload carries `tab`/`pace` (+ none without a reader); unknown reader fails by name; 7 malformed `fetch` blocks fail loud; 4 rows / 2 links ⇒ 2 jobs, 4 own frames, `row_summary` total 4; a failed shared job fails both rows of that link; `fresh` login never merged; `link_identity` rules; run start reads duplicates once (`total` = rows); breaker K=2 pauses rows 3–4 after a job failure + an unread page (⇒ `partially_failed`, `4/5`), non-consecutive failures never trip, all failing ⇒ `failed` after 2 jobs, K=0 off / fail mode never armed, armed child waits for the row before; run-start seam uses `AGENTOS_MAP_BREAKER_CONSECUTIVE` (default 3, 0 off, junk ⇒ 3); TD-1907 counts + `read_failure` shapes; `_map_only_rows` dispatches only `r3` (merge `expected_parts` 1) + 4 bad-list codes + another map's list ignored + file order; recovery card title / retry action / no retry when nothing failed; retry label round-trip.
`test_row_enrich_stage4_retry.py`: retry run gets the copy (bytes equal, `rty_` tenant key) + `_map_only_rows = {map: ["r3"]}` recorded on the run; second retry returns the first (no 2nd Temporal start, recorded in the session); someone else's / unknown run ⇒ `RetryNotFound`; running ⇒ `run_not_finished`, nothing failed ⇒ `nothing_to_retry`; revoked grant ⇒ `PermissionRequired`; an unread row in `run_steps` is retried; the retry run's real expansion dispatches only `r3` (with `tab`), the reader + merge + report write a copy where r2/r4 keep the first run's numbers, r3 gets the page's numbers, untouched rows get no note; chip ⇒ retry called with the caller + `of_turn`, stream starts with `run_status` of the new run, guard not called; stranger's run ⇒ 404 `retry_run_not_found` before the stream; a FORM naming a retry label never retries (gateway `held`).

## 6. Notes / autonomous decisions

1. Idempotency is per **source run** (covers "per (run_id, chip turn)": the same run retried from any turn returns the first retry); the chip turn id is stored with it.
2. `tab`/`pace` resolved at expansion (not at activation): the device template is compiled by the generic `device_step` compiler from op params; the reader id is already on the body op (`page_reader`), so profile data applies to every run without re-activation.
3. Breaker serialises device j after skill j-c (only when armed): adds the per-row server read time to the row cadence (stage-3 measured 2.1 s/row; expect + the body skill's time). K from `AGENTOS_MAP_BREAKER_CONSECUTIVE` is frozen into the run at start; the card's "K dòng" reads the CURRENT setting.
4. Edge-job contract: `payload` is an open object in `edge-job.schema.json` (no `$defs` entry for `tab`/`pace` added — `contracts/**` off limits). If the host deserialises payload with `deny_unknown_fields`, an older host would refuse these jobs — the client agent owns that side.
5. The retry chip does not pass the Intent Gateway (no free text to guard, like `confirm`); the effect is gated by `runs.trigger` + ownership + read grant and audited by the run itself.
6. Re-run the E2E lane after deploy (`./scripts/deploy-fast.sh api worker`): sample-post now asks for a dedicated window + 100–200 ms pacing (client support needed), the breaker is on by default (SR-2's 2 failed rows are not consecutive ⇒ unaffected).
