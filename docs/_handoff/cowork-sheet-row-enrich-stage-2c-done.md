# cowork-sheet-row-enrich — Stage 2c done (agent R: long-run results, IR contract, folder readiness, README, H1↔H2 boundary test)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md` · reads 2b-H1, 2b-H2, 2b-I, 2b-F2, 1F1.
> 2026-10-25 · no commit / push / stash.
> Harness: **Validation** (run-end numbers from step outputs only; IR inside a closed contract) · **Governance** (readiness names every grant the run needs; platform-composed IR keys never offered to a model) · **AgentOps** (a result read after the chat relay = the chat's result).

## 1. Files

| File | Change |
|---|---|
| `services/runtime/run_summary.py` (422→461) | `SUMMARY_STATUSES` += `partially_failed`; `DIFF_MAX_ROWS = 200`; `bounded_diff(diff)` (cells of the first 200 distinct `row_key`s, order kept); `row_details(steps)` = `intent/sheet_run_end.row_details` (the SAME reader the chat run-end uses — DRY) + bound; `load()` adds `diff` / `summary` when the run has them (computed from `list_steps` at read time — no new column, works for summaries stored before); `run_result_card` carries them (pushed teach-chat card too). |
| `contracts/openapi/agentos-core.yaml` | `RunSummary.diff?` (`RunSummaryDiffRow[]`), `RunSummary.summary?` (`RunSummaryRowCounts`) — same shapes as `run_result.diff[]` / `.summary` in `chat-card.schema.json`. |
| `contracts/schemas/process-ir.schema.json` | additive optional: `ProcessIrSource.page_reader` (`^[a-z0-9-]{2,64}$`), `ProcessIrMapSpec.{from_input (ElementRef), column (ColumnName), on_item_error (fail\|collect)}` + `dependentRequired {from_input:[column]}`, `ProcessIrOutput.template` → new closed defs `ProcessIrOutputTemplate {source*, mode fill\|update_by_key, sheet, sheet_pattern, key, set[], stamp, note}`, `ProcessIrTemplateKey/Set/Stamp/Note` (mirror `operation_kinds.schema.json` deliverable template; `source` replaces `input`). No `default` keywords (they broke the generated-pydantic round trip). |
| `contracts/generated/**` | `make contracts-gen` (run 3×, last two no-op). Rust regenerated ⇒ `cargo check` cowork crate + edge-gateway: OK. |
| **(outside list, needed by 2)** `services/runtime/ai/process_ir/prompts.py` (+10) | `PLATFORM_COMPOSED_FIELDS = {ProcessIrSource:(page_reader,), ProcessIrMapSpec:(from_input,column,on_item_error), ProcessIrOutput:(template,)}` stripped from every extraction request schema (`element_schema`) — without it the amendment would have OFFERED these platform keys to the model. Contract (`contract_element_schema`, `validate.schema_issues`) keeps them. |
| `services/runtime/ai/page_read_plan.py` (316→345) | `_folder_missing(store, tenant_id, user_sub)` = `devices.replay_payload.download_target(..., device_id=None, job_kind="replay_web")` (the run's own dispatch check) → `MACHINE_STATE_REASONS` code or `None`; passed to both `work_plan` builds (fresh + stored re-derive). Dispatch unchanged. |
| `services/runtime/ai/page_read_plan_cards.py` (76→91) | `work_plan(..., folder_missing=None)` appends `readiness.missing {step_key: "download_folder", text}`: `download_grant_missing` → "Chọn thư mục tải về trên máy để Cowork lưu trang"; `download_write_capability_missing` → "Cho phép Cowork ghi tệp vào thư mục tải về trên máy (trang Thiết bị)". `step_key` is deliberately NOT a step key: `WorkPlanView.openItems` ticks an item off when the site of ITS step is granted — a site grant must never tick the folder item. |
| `apps/cowork/src/runLive.ts` (247→257) | `summaryCard` passes `diff` / `summary` from `RunSummary` and runs the card through `isChatCard` (malformed extra ⇒ no card, never a wrong number). `RunResultView` / `RunLivePanel` unchanged — they already render `card.diff` / `card.summary` (agent I). |
| `apps/cowork/README.md` | invariant 4 rewritten: the approval window holds exactly THREE decision commands — `approvals_decide_native`, `write_confirm_decide_native`, `site_grant_decide_native` (read one site, Q1; answers only a question the host asked via `site_grant_review`; host posts `/devices/site-grants`; read grants only for `effect=read` jobs). The old text ("approval holds no `allow-…` permission") was stale. |
| `services/api/_chat_dispatch.py` | docstring only (`_bare_result` said `partially_failed` is not a summary status — no longer true). |
| tests (new) | `services/tests/test_run_summary_row_enrich.py` (8), `services/tests/test_page_read_chat_integration.py` (2) |
| tests (edited) | `services/tests/test_page_read_plan.py`: readiness now has the folder item when the person has no machine (test 1 expectation +1 item); "readiness follows the grant" seeds a writer machine + `read_write` folder through `PUT /devices/{id}/grants`; +1 test (folder missing / capability missing / ok). `apps/cowork/src/runLive.test.ts` (+1), `apps/cowork/src/ui/liveViews.test.tsx` (+1). |

## 2. Contracts (as built)
- `GET /runs/{id}/summary` → `RunSummary` + optional `diff[{row_key,label,field,old,new,approx,note}]` (≤ cells of 200 sheet rows) + `summary{ok,partial,failed,total}`; both absent for runs without a row-by-row report. A `partially_failed` run now gets a summary (worker hook + route backfill + `run_result` event ⇒ Cowork `useRunLive` fetches it).
- Chat confirm path unchanged: `sheet_run_end.end_cards` still overrides the base card with the unbounded diff for runs ending inside the 150 s relay; after the relay the summary path is bounded (200 rows). The downloaded copy always holds every row.
- `work_plan.readiness.missing[]` may contain `{step_key:"download_folder", text}` — no client change needed (stays open until re-propose; fail-closed).

## 3. H1↔H2 boundary test — what it covers, mismatches found
`test_page_read_chat_integration.py` drives the REAL `services.api.app.app` with dev tokens: `POST /uploads (conversation_id)` → `POST /chat {attachment}` (real gateway + real `page_read_plan.propose`) ⇒ cards `thinking, sheet_preview, work_plan, confirm, permission_request` (all `validate_card`), work_plan readiness = [site item, `download_folder`], `plan_id == confirm.turn_id`, same `plan_hash`; persisted IR passes `validate.schema_issues` (red without the amendment: 2 issues on `sources/1`, `outputs/0`) → same confirm without grant ⇒ only `permission_request`, no run, Temporal untouched → `POST /devices/site-grants` 201 → **same confirm + same Idempotency-Key** ⇒ `run_status`, ONE `runs` row (initiator, tenant) whose `<slug>_upload` input = the attachment's object key, `RunWorkflow` started with that run id.
Doubles: `InMemoryS3` (upload + planner read-back), `routes_runs._get_temporal_client`, guard verdict, and `chat_stream.relay_run_status(max_seconds=1)` (nothing executes the queued run in this lane — otherwise the response is held 150 s).
**No H1↔H2 mismatch found** — the orchestrator's `routes_chat_gateway.py:377` line is what makes step 3 stream the permission card; `sheet_page_read.py` / `_chat_dispatch.py` logic not changed.

## 4. Exit gate (real output)
```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_run_summary_row_enrich.py \
  services/tests/test_page_read_chat_integration.py services/tests/test_page_read_plan.py \
  services/tests/test_page_read_plan_run.py services/tests/test_page_read_plan_jobs.py \
  services/tests/test_chat_page_read_turn.py services/tests/test_chat_page_read_turn_run.py \
  services/tests/test_teach_rec_summary.py services/tests/test_teach_rec_events.py services/tests/test_teach_rec_narrative.py \
  services/tests/test_teach_rec_m3_tenant_stamp.py services/tests/test_teach_rec_pc_notify.py services/tests/test_teach_rec_pi_access.py \
  services/tests/test_guard_surfaces.py services/tests/test_process_ir_schema.py services/tests/test_process_ir_extract.py \
  services/tests/test_process_ir_context.py services/tests/test_teach_skill_loop_schema.py services/tests/test_teach_lesson_api.py \
  services/tests/test_run_status_contract.py services/tests/test_chat_cards_schema.py services/tests/test_chat_attachments.py \
  services/tests/test_process_ir_compile.py services/tests/test_process_ir_validate.py -q -n 0 -p no:warnings
746 passed in 143.45s
$ make contracts-gen  (×2 after the edit; shasum of every generated file identical) → contracts-gen x2: no-op
$ cargo check --locked --all-targets (apps/cowork/src-tauri) → Finished;  cargo check --locked (services/edge-gateway) → Finished
$ Node 24: cd apps/cowork && npx tsc --noEmit → exit 0
$ npx vitest run src/runLive.test.ts src/ui/liveViews.test.tsx src/ui/rowEnrichCards.test.tsx src/cards.test.ts src/ui/views.test.tsx
  Test Files 5 passed (5)   Tests 63 passed (63)
$ ruff check <7 changed .py> → All checks passed!     (+ _chat_dispatch.py → All checks passed!)
$ scripts/secret-scan.sh <13 changed files> → BLOCK=0 WARN=0 INFO=1 CLEAN
$ scripts/lint-guardrails.sh | grep <my files> → (none)
```
Red-when-removed (each mutation applied, run, restored byte-identical):
| Mutation | Red |
|---|---|
| `partially_failed` out of `SUMMARY_STATUSES` | 4 (row_enrich) |
| `load()` without `row_details` | 4 |
| diff not bounded | 1 |
| card without diff/summary | 1 |
| `PLATFORM_COMPOSED_FIELDS` not stripped | 1 |
| `_folder_missing` always `None` | 3 (plan + integration) |
| process-ir schema reverted to HEAD | integration (`schema_issues` 2 issues) + composed-keys test |
| Cowork `summaryCard` drops `diff` | 2 (runLive + liveViews) |

Sizes: run_summary 461 · page_read_plan 345 · _cards 91 · prompts 469 (≤500); tests 167 / 262 / 384 (≤800); runLive.ts 257.

## 5. Gaps / notes for the orchestrator
1. `prompts.py` edited outside my list (deliverable 2 would otherwise widen the model's extraction surface) — 10 lines + covered by a test.
2. `load()` reads `list_steps` on each call (finalize calls it twice + `compute_numbers` once). Fine for one GET per run end; a stored column would need a migration — candidate TECHDEBT if summary reads get hot.
3. Diff bound 200 rows on the summary path only; a 201–500-row run shows "Xem tất cả 200… thay đổi" for the first 200 rows after the relay (the copy has all) — no "more rows" marker in the contract (not asked); candidate polish.
4. The folder readiness item is not ticked live in the webview (no event for a folder grant): the person re-sends the file/sentence (re-propose re-derives readiness) — fail-closed by design; the run itself would refuse `download_grant_missing` at dispatch anyway.
5. Not verified: kind / ingress E2E (Stage 3).
