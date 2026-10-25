# cowork-sheet-row-enrich — Senior review pass 1 (rules §8.2–§8.8), outcome O1

> 2026-10-25 · branch `feat/datnm11/cowork-social-engagement-automation` (uncommitted tree vs `ci` @ 7093f7d0) · reviewer = senior architect (orchestrated 3 read-only slice reviewers + own reading/patching).
> Read: spec `docs/specs/cowork-sheet-row-enrich.html`, orchestrator `docs/_handoff/cowork-sheet-row-enrich.md` (H1–H10), every stage handoff (s0, 0, 1A–1F1, 2a, 2b-H1/H2/F2/I, 2c, 3), all changed files by slice.
> No cluster touch, no redeploy, no commit/push/stash. The E2E lane that ran in the background finished **32/32 checks passed, EXIT=0** — on the images deployed BEFORE the patches below (patches are not deployed).

**VERDICT: INCOMPLETE** — 0 open P0; the 3 code P1s found are patched; **1 P1 scope gap (R-10) + R-6 sub-items + R-3/R-4 status remain** and need an implementation stage or a B decision (see §5).

## 1. Findings

| Sev | file:line | Description | Action |
|---|---|---|---|
| **P1** | `services/runtime/page_readers/engine.py:54-58,89-94` | Polynomial ReDoS on a hostile captured page: `<script…application/json…>(.*?)</script>` and `<meta\b[^>]*>` rescan to the end per unclosed tag (256 KB ≈ 6.5 s, quadratic; 12 MiB cap ⇒ hours of worker CPU). Any granted origin can serve it. | **FIXED** — bounded opening-tag regexes (`<script\b([^>]{0,4096})>`, `<meta\b[^>]{0,8192}>`), body found by one `search` for `</script>`, stop when no close tag. Tests `test_hostile_page_is_read_in_linear_time[3 cases]` (512 KB < 1.5 s; old engine > 300 s — killed by timeout = red). |
| **P1** | `services/runtime/devices/jobs_transitions.py:39`, `services/api/_app_bootstrap.py:289` | `RUN_ENDED_STATUSES` / signal-reconciler terminal list lacked `partially_failed` ⇒ live/degraded jobs of a finished `partially_failed` run stay live (re-sent on resume, I-2 broken). | **FIXED** — added `partially_failed` to both. `test_de_job_lifecycle.py::test_lease_skips_and_settles_a_job_whose_run_was_cancelled[partially_failed]` (red without the fix — verified). |
| **P1** | `services/runtime/intent/sheet_run_end.py:108-113` ↔ `apps/cowork/src/ui/ErrorRecoveryView.tsx:38` | `error_recovery` offered `open_login` ("Mở <host> để đăng nhập") → UI opens the live-run panel, which only has a login box for `awaiting_login`; a capture-only reader replay never parks (H1) and the open-login door needs a session probe ⇒ dead-end button (and the host's `scope_of(OpenLogin)` has `read=false`, so a read-only-granted site would be `allowlist_miss` anyway). | **FIXED (server)** — no `open_login` action; the sentence names the site: "…cần anh chị đăng nhập <host> trên Chrome trước, rồi chạy lại." Test `test_chat_page_read_turn_run.py::test_a_partial_run_ends_with_the_diff_the_summary_and_a_way_out` updated (red if the action returns). UI keeps handling the kind (contract unchanged). |
| P2 | `services/runtime/ai/page_read_plan.py:149-153` vs `intent/sheet_page_read.py:111` | Two "granted" predicates: plan/`start` used personal grants only, the turn used catalog ∪ grants ⇒ a tenant-catalog origin showed badge `permission` + readiness missing + `start` → `PermissionRequired`, while no `permission_request` was shown (asks for a consent the pack ignores). | **FIXED** — `_granted` = `not needs_read_grant(...)` (one predicate). New `test_page_read_plan.py::test_a_tenant_catalog_origin_needs_no_personal_grant` (red without fix — verified). |
| P2 | `apps/cowork/src/ui/PermissionRequestView.tsx:93` | `scope: "write"` card still offered "Xem và cho phép", whose window only stores a READ grant (H9) — the scope shown ≠ what is granted. | **FIXED** — button only for `scope === "read"`; vitest `a write scope never offers the read-grant window`. |
| P3 | `apps/cowork/src/cards.ts:254-300` | Parser looser than renderers: `diff[].old` (object would crash `cell()`), `sheet_preview.sheets` (`card.sheets.length` throws), `columns[].filled`, `permission_request.level/scope` unchecked. | **FIXED** — guards added; 5 new assertions in `cards.test.ts`. |
| BLOCK (§6) | `services/runtime/store.py` | 957 LOC > legacy ceiling 956 (guardrail BLOCK). | **FIXED** — comment folded (956). |
| BLOCK (§6 T-20) | `services/tests/test_map_rows_from_input.py:74` | Legacy-name gate hit ("agent C's") in a now-dead H5 stand-in (`_fake_link_rows`, module monkeypatch). | **FIXED** — stand-in removed; fixture returns the real `sheet_profile`. |
| BLOCK (§9) | `docs/_handoff/cowork-sheet-row-enrich-stage-3-done.md:50-52` | secret-scan `pii-vn-phone` false positive inside a real Facebook reel id; the 3 real post ids of the customer sample file were in a tracked doc. | **FIXED** — replaced by `/reel/<id>`, `/share/p/<id>`, `/share/v/<id>`. |
| **P1 (scope)** | `services/api/routes_teams_activate.py` (no diff), `ai/_contract_session.py:62` | **R-10 not implemented**: canonical activate refuses neither `rec_pending_*` nor device steps without a passing `replay_test`; `_contract_session` skips pending recordings "the teach gate owns this" but no such gate exists ⇒ silent-until-run (D-4). O1 path is not exposed (platform provisions a real recording) but the R-10 deliverable is ❌. Not patched here: gate is always-on behaviour on the shared activate door, 13 existing test files activate drafts with `rec_pending_*`, route file 385/400 LOC ⇒ needs its own stage. | **OPEN** — design in §5. |
| P2 (F-2) | `services/runtime/map_items.py:234-235` / `map_step.py` collect | `terminal_status` counts `parts[].ok` (device child) — a row whose job succeeded but whose read is `failed` counts ok ⇒ `runs.error` "1/200" vs summary failed 2; all reads failed + all jobs ok ⇒ run `succeeded` with nothing written. | Ledger (Temporal workflow semantics; fix in `collect`: `ok=False` when the 1-row frame has `__read_status=="failed"`). |
| P2 (F-3) | `report_delivery/template_update.py:69-91`; `workflow_param_sets_store.py:300,304`; `map_items.py:196` | Reason vocabularies diverge: profile reasons (`replies_hidden`) have no text; `comments_restricted` text is hard-coded in Python (site-specific code in production table, §3.2 smell); producer `invalid_url`/`param_*` vs table `link_invalid`; `edge_job_expired` vs `expired` ⇒ raw codes reach the person. | Ledger. |
| P2 (F-4) | `ai/page_read_plan_sheet.py:105,116`, `sheet_profile.py:281`, `devices/replay_payload.py:96-106`, `devices/enrolment.py:150`, host `web_scope.rs:80,111` | Origin form not single: plan origin forced `https://<host>`; `replay_payload._origin` keeps `:443`/userinfo/Unicode; catalog origins raw netloc; host compares raw `payload.origin`. All fail CLOSED (no hole; `https://evil@facebook.com` → mismatch) but http/port/IDN/trailing-dot links deny every row. Not patched: touches the established catalog path (other device lanes). | Ledger: one `normalise_origin` for sheet profile origins, `_origin`, `tenant_origins`, host. |
| P2 (F-5) | `activities/_edge_outcome.py:161-163` | `degraded` + `device_revoked` (pinned machine) raises retryable `EdgeStepWaiting` ⇒ endless backoff, row never fails under `collect`. | Ledger. |
| P2 | `page_readers/frame.py:85` | `read_page` gets the sheet link, not the final URL (H1 returns none) ⇒ `login_wall` by `deny_final_paths` never fires; also blocks the R-6 breaker. No wrong number written. | Ledger (= stage-1B carry-over (a)). |
| P2 | `sheet_profile.py:212-216`, `template_update.py:152,362` | Loops to `worksheet.max_row` creating cells; one styled far cell ⇒ 200k-row scan (2.4 s measured), 1M rows ⇒ memory on the API turn. | Ledger (last row from valued cells; stop at `get_map_max_rows()+1`). |
| P2 | `apps/cowork/src-tauri/src/enforcer.rs:144-153` | `decision_hash` (evidence) does not cover `web.navigates` / `web.read` that now decide the outcome. | Ledger. |
| P2 | `cowork-extension/src/record-report.ts` `classifyRecording` + `web_scope.rs::steps_read` | H2 makes `click`(no `submits`)+`read_text` = read ⇒ an SPA `type=button` delete + read result skips confirm and may use `read_origins`; host re-check uses the identical rule. Spec-conformant residual risk. | Ledger + record in spec §Design. |
| P2 (F-1) | edge-gateway generated `PolicyPackAllowlist` | Additive pack field (`read_origins`) silently stops pack pushes on an older gateway build. | Ledger (forward raw / tolerate unknown fields; deploy order note). |
| P2 | spec §Requirements vs code | R-2 badges come from a fixed 4-step template + grant flag (`page_read_plan_cards.py:63-77`), `teach` never produced; R-3/R-4 (guided teach, self-test 2 rows) were superseded for profiled pages by OQ-14 A but the Requirements table still lists them O1 Must; §Tasks progress table stale (2a 🔄, 2b/3 ⬜); R-7 lists "2.346" as parseable while H3/code say `unparsed`. | Orchestrator: spec Changelog + deviation table + §Tasks (not edited by reviewer to avoid spec write conflict). |
| P2 (F-7) | `ai/chat_stream.py:149-170` (pre-existing file) | `_step_progress` counts map child rows `<base>[i]` ⇒ ~75 `run_status` cards / 150 s and `step_index > steps_total`. | Ledger. |
| P3 | `engine.py:48`, `sheet_profile.py:256` | `\d` matches non-ASCII digits (`'١٢'` → 12). | Ledger (`[0-9]`). |
| P3 | `engine.py` (`json.loads`) | `RecursionError` on deeply nested JSON escaped as an exception. | **FIXED** with the P1 (caught; test `test_a_hostile_deeply_nested_block_is_skipped_not_raised`). |
| P3 | `routes_uploads.py:34`, `ipc_chat_attach.rs:34`, `ChatAttach.tsx:44` | `.xls` accepted/advertised but `sheet_profile` always refuses it. | Ledger. |
| P3 | `cowork-extension/src/capture.ts:41,67` | Capture runs in the page main world (page can tamper Blob/click). Host 64 MiB cap + server checks bound it. | Ledger (`Page.createIsolatedWorld` or post-download size check). |
| P3 | `ai/chat_attachment_turn.py:128-136` | Second object reader (no `require_tenant_scoped_key`, no `max_bytes`) duplicating `page_read_plan._read_attachment`; key comes from owned row (safe). | Ledger (DRY). |
| P3 | `intent/gateway.py` S2 `propose()` | Durable side effects (session, recording, binding) during routing; `_stored` looks back 50 drafts only ⇒ duplicate sessions after 50 newer drafts. | Ledger. |
| P3 | `workflow_param_sets_store.py:339` | `resolve_artifact_bytes` without `max_bytes` before the 64 MB check. | Ledger. |
| P3 | `map_step.py`~437 / `frame.py:73-74` | `__url` read from literal `values["url"]` — another iterate key loses it. | Ledger. |
| P3 | `sheet_profile.py:82` / `template_writer.py:34` | Cell comments (`vmlDrawing*.vml`) refused as "images". | Ledger. |
| P3 | `policy_pack.py:340-351` | `read_origins=None` carry-forward uses the stored list (catalog-subtracted) — stale until next grant change. | Ledger. |
| P3 (F-6) | ingress/edge | Unauthenticated new routes 400 vs 401: in-process the route returns **401** (test `test_device_site_grants.py:132` passes); every `missing bearer token` raise uses 401 ⇒ the 400 comes from outside FastAPI. Fails closed. | Ledger (compare `curl -v` headers per hop). |
| P3 | `approval.json:4`, `web_scope.rs:9` | Two inaccurate comments (origin is passed by main window for site grant; extension does not substitute `${X}` in navigate). | Ledger. |
| P3 | Rust size | `ipc_chat_attach.rs` 513 lines incl. inline tests; `ipc.rs`/`lib.rs` grew — the guardrail (LOC excl. `#[cfg(test)]`) **passes**. | Note only. |
| P3 | `RunResultView.tsx` | `run_id` badge outside "Chi tiết" (pre-existing). | Ledger. |

### §8.2 step 5 answers (a)–(d)
- (a) Symptom-patch / special case for one sample? **Yes, one**: `template_update.REASON_TEXT` carries the site-specific `comments_restricted` text in production code (F-3 row, P2 → ledger, data should come from the profile). No other sample special-case found (no `facebook|engagement|social|uc01` in production names; only the data profile JSON).
- (b) Untraceable file/line? None found beyond the spec-status drift above (R-2 badge template, R-3/R-4) — recorded as P2 doc finding.
- (c) Possibly non-existent symbol/API? None — every symbol the patches use was grepped (`needs_read_grant`, `RUN_ENDED_STATUSES`, `PERMISSION_SCOPES`…); reviewers found none in the change.
- (d) Khuôn of each module followed? Yes (canonical paths: `compose_from_ir` → `op_to_skill` / `_device_map.build_map_group`, `csv_io`, `template_writer`, canonical `activate` + `start_run`, `guard_form_values` on the attachment turn). The exception was the dual grant predicate (fixed).

## 2. Scope (R-1…R-10)

| Req | Status | Evidence |
|---|---|---|
| R-1 Attach + profile | ✅ | store/`/uploads` branch/owned 404 (`test_chat_attachments.py`), profile `test_sheet_profile.py`, E2E SR-1 `sheet_preview` |
| R-2 work_plan | ✅ (deviation) | deterministic, no LLM; badges = fixed template + grant flag, `teach` never emitted — needs spec deviation row |
| R-3 guided teach | ⚠ superseded | OQ-14 A: profiled pages need no teaching; unprofiled ⇒ O3. Spec table not updated |
| R-4 self-test 2 rows | ❌ / superseded | no `replay_test` on 2 rows in the chat path; B to confirm it is O3 with R-3 |
| R-5 Q0–Q3 | ✅ | H2 rule ext/host/server, grants + pack + host origin rule, `Decision::Ask` native window, Q3 list; E2E SR-1/SR-3 (ask once, revoke ⇒ ask again, `allowlist_miss` before opening) |
| R-6 ≥200 rows | ❌ partial | ✅ rows from file column, cap 500 (`get_map_max_rows`), `shared`, `navigate ${url}` + origin after substitution, SR-2 200 rows. ❌ dedupe of duplicate links, ❌ 2–4 s pacing, ❌ dedicated tab/window (no `windows.create`), ❌ breaker after 3 consecutive login/checkpoint rows |
| R-7 verify | ✅ (login_wall gap) | grammar/id/drop rules tested; `login_wall` from final URL impossible (P2) |
| R-8 copy by cell | ✅ | `test_template_update.py`, SR-1 cell-by-cell |
| R-9 partial errors | ⚠ | `collect` + `partially_failed` ✅ (SR-2 197/1/2); "Thử lại các bài lỗi" not offered (`sheet_run_end.py:18`); F-2 counting |
| R-10 activate gate | ❌ | no gate on canonical activate (P1 scope) |

## 3. Boundary table (both sides read field-by-field)

| Contract | Side A | Side B | Match | Notes |
|---|---|---|---|---|
| H1 `capture_page{seq,action,filename?}` | `cowork-extension/src/steps.ts`, `capture.ts` | `skill_types/_schemas.py`, `jobs/capture.rs`, `replay_payload` (`download_target`) | ✅ | filename rule identical 3 sides, drift test `native_bridge.rs`; 12 MiB ⇒ `step_<seq>_capture_too_large` |
| capture-only rule | `steps.ts::isCaptureOnly` | `session_probe._capture_only` | ✅ | cut at first `__login_phase_end` |
| H2 effect | `record-report.ts::classifyRecording` | `web_scope.rs::steps_read`, `page_read_plan_recording.py` | ✅ | residual risk P2 |
| H3 `read_page`/`PageRead`/`FieldRead`/`PageReadError` | `page_readers/engine.py` | `page_readers/frame.py` | ✅ | `final_url` = sheet link (P2) |
| H4 frame `__row_key,__url,<f>,<f>__approx,<f>__reason,__read_status,__read_reason` | `frame.py:97-108` | `template_update._apply_row`, `report.row_summary` | ✅ | `__url` from literal `values.url` (P3) |
| H5 `profile_sheet`/`link_rows` `r<n>` | `sheet_profile.py` | `map_items.input_rows`, `update_cells_by_key.parse_row_key` | ✅ | same default sheet |
| H6 `over{input,column,key}`, `_map_row`, failed frame, `parts[].ok` | `map_items`, `map_step.collect` | `device_download` → `artifact_data`, merge, `terminal_status` | ⚠ | shapes ✅; `ok` ignores read status (F-2) |
| H7 `update_cells_by_key` + `diff{row_key,label,field,old,new,approx,note}` | `capabilities`, `renderers` | `template_update` | ✅ | schema if/then/else = capability check |
| H8 `/uploads` → `attachment_id`; `/chat {kind:"attachment",attachment_id,text?}`; IPC `chat_attach({token,conversationId})→{attachmentId,filename,bytes}` | `routes_uploads.py` (`size`), `_chat_dispatch`/OpenAPI | `ipc_chat_attach.rs` (maps `size`→`bytes`), `ipcChatAttach.ts` | ✅ | 404 `ATTACHMENT_NOT_FOUND` registered |
| H9 `device_site_grants` → pack `allowlist.read_origins` → host | `site_grants.py`, `policy_pack.py`, `enrolment.read_grant_origins` | `policy-pack.schema.json`, Rust `schemas.rs`, `web_scope.rs` (read jobs only) | ⚠ | origin normalisation differs per side (fails closed, F-4); gateway skew (F-1) |
| H9 job origin after substitution | `replay_payload.job_origin` | host `web_scope::allowed` (every navigate) | ✅ | only parametric navigates are origin-pinned server-side by design; host checks all |
| Site-grant IPC `{requestId,origin,granted}` | `ipcSiteGrant.ts` | `ipc_site_grant.rs` (camelCase) | ✅ | `site_grant_decide_native` only in `approval.json`, asserted absent from main (`ipc_surface.rs`) |
| H10 `work_plan`/`sheet_preview`/`permission_request`/`error_recovery` | `chat_card_schema.py` / `chat-card.schema.json`, `page_read_plan_cards`, `sheet_run_end` | `cards.ts` guards → views | ✅ after patch | guards tightened (P3 fixed); `plan_id`/`plan_hash` overwritten by turn id / intent hash for confirm binding (intentional) |
| `error_recovery.open_login` | `sheet_run_end.recovery_card` | `ErrorRecoveryView` → `RunLivePanel` | ✅ after patch | dead end removed (P1 fixed) |
| `run_result.diff/summary`, `partially_failed` | `run_summary.row_details`, `RUN_PHASES`, `store.py` terminal sets | `cards.ts::isRunResultExtras`, `runLive.ts::summaryCard`, `runStatus.ts` | ✅ after patch | `RUN_ENDED_STATUSES` + reconciler fixed (P1) |
| Value traced E2E | SR-1 row 2 reaction 2346 page → `FieldRead` → frame → `update_by_key` cell → summary diff → copy | — | ✅ | stage-3 lane (pre-patch images) |

## 4. Tech freshness (Context7 not available in this environment)

| Library | Version | Status | Note |
|---|---|---|---|
| openpyxl / pandas | ≥3.1 / ≥2.2,<3 | `unverified` | `pd.concat` with empty frames FutureWarning in `operations/merge.py:111` (pre-existing) |
| tauri / reqwest | 2.12.4 / 0.13.5 | `unverified` | no deprecated API recognised |
| react / vitest / @playwright/test | 19.3.0 / 5.0.5 / 1.64.1 | `unverified` | no deprecated API recognised |
| Chrome MV3 (`chrome.debugger`, CDP `Runtime.evaluate`) | min Chrome 136 | `unverified` | consider `Page.createIsolatedWorld` for capture (P3) |
| temporalio (Python) | as pinned | `unverified` | — |

## 5. Remaining work (not patched — needs a stage or B)

1. **R-10 gate (P1)** — in `routes_teams_activate.activate` next to `open_rule_questions` (helper module; route at 385/400): collect device steps of `contract_definition` whose recording is `rec_pending_*` (`derive_required_sessions(...)[].pending`) or has no `replay_test` pass since the last edit ⇒ 409 `WORKFLOW_CONTRACT_INVALID` with `errors[]` per step; Cowork readiness consumes the same list. Audit the 13 test files that activate drafts with `rec_pending_*` (`test_teach_device_steps.py`, `test_rc6_recording_bind_trial.py`, …). Test red-when-removed.
2. **R-6 sub-items** — dedupe duplicate links in `map_items.input_rows` (one job per URL, result fanned back to every row key); 2–4 s pacing between rows (dispatch side); dedicated tab/window in the extension replay (`chrome.windows.create`, D-7); breaker after 3 consecutive `login_wall`/checkpoint rows (needs the final URL from H1 first).
3. **R-9** "Thử lại các bài lỗi" (`retry_failed`) — needs a run input of only failed rows.
4. **Spec sync (orchestrator)** — Changelog Rev 5 + deviation table: R-2 badge template, R-3/R-4 status under OQ-14 A, R-7 "2.346" wording, §Tasks progress, this pass in §Reviewer Log; mention deploy order api + worker + **edge-gateway** (F-1).
5. **Redeploy before the next E2E**: `./scripts/deploy-fast.sh api worker` (patches are server-side + Cowork webview); rerun lane `sheet_row_enrich` (SR-2 now has the reader-engine change; SR-1/3 the recovery-card text).

## 6. Patches made in this pass (files)

| File | Change |
|---|---|
| `services/runtime/page_readers/engine.py` | linear-time JSON-block / meta scanning; `RecursionError` caught |
| `services/runtime/devices/jobs_transitions.py` | `RUN_ENDED_STATUSES` + `partially_failed` |
| `services/api/_app_bootstrap.py` | signal reconciler terminal list + `partially_failed` |
| `services/runtime/intent/sheet_run_end.py` | no dead-end `open_login`; site named in the sentence; docstring |
| `services/runtime/ai/page_read_plan.py` | `_granted` = the turn's `needs_read_grant` (one predicate) |
| `services/runtime/store.py` | comment folded to hold the 956 LOC ceiling |
| `apps/cowork/src/cards.ts` | guards: `diff[].old`, `sheets`, `columns[].filled`, `permission_request.level/scope` |
| `apps/cowork/src/ui/PermissionRequestView.tsx` | read-grant button only for `scope: "read"` |
| tests | `test_page_readers.py` (+4), `test_de_job_lifecycle.py` (+1 param), `test_page_read_plan.py` (+1), `test_chat_page_read_turn_run.py` (assert updated), `test_map_rows_from_input.py` (stand-in removed), `cards.test.ts` (+5 asserts), `rowEnrichCards.test.tsx` (+1) |
| docs | `docs/_handoff/cowork-sheet-row-enrich-stage-3-done.md` (real post ids redacted) |

## 7. Tests run (real output)

```
# Python (source tmp/test-env.sh, -n 0) — every touched module's tests
pytest test_page_readers.py test_page_readers_frame.py test_page_read_plan.py test_page_read_plan_run.py \
  test_page_read_plan_jobs.py test_chat_page_read_turn.py test_chat_page_read_turn_run.py \
  test_page_read_chat_integration.py test_map_rows_from_input.py test_de_job_lifecycle.py \
  test_run_summary_row_enrich.py                                   → 173 passed, 2 warnings in 40.32s
red-when-removed: catalog test → 1 failed without fix; lifecycle[partially_failed] → 1 failed without fix;
  hostile-page tests on the old engine → > 300 s (timeout) vs 4 passed in 4.28s patched
# slice reviewers (read-only, pre-patch): server chat/grant slice 237 passed; data-path slice 197 passed
# Cowork webview (Node 24)
npx vitest run                                                     → Test Files 33 passed · Tests 305 passed
npx tsc --noEmit                                                   → clean
# Extension (Node 20, reviewer, unchanged since): vitest 270/270. Rust: not re-run (no Rust patched).
# Guardrails / scan (temporary GIT_INDEX_FILE with the whole change set; real index untouched)
bash scripts/lint-guardrails.sh --staged   → before: FAILED 2 error(s) (store.py ceiling, T-20 legacy name);
                                              after: PASSED WITH WARNINGS 13 (all pre-existing broad excepts)
bash scripts/secret-scan.sh --staged       → before: BLOCK=1 (stage-3 handoff); after: BLOCK=0 WARN=0 INFO=1 CLEAN
ruff check <all changed .py>               → All checks passed!
# E2E lane (background, pre-patch images): .venv/bin/python -u scripts/e2e/sheet_row_enrich_e2e.py → 32/32 checks passed, EXIT=0
```

## 8. TECHDEBT lines (for the orchestrator to append — reviewer did not edit the ledger)

```
| TD-1907 | 2026-10-25 | P2 | worker | review cowork-sheet-row-enrich pass1 (F-2) | `map_items.terminal_status` counts device `parts[].ok`; a row whose job succeeded but read `failed` counts ok ⇒ `runs.error` undercounts, all-reads-failed run ends `succeeded` | In `map_step.collect` set `ok=False`, `reason=__read_reason` when the 1-row frame has `__read_status=="failed"` | Open |
| TD-1908 | 2026-10-25 | P2 | worker | review pass1 (F-3) | Reason vocabularies diverge: profile reasons (`replies_hidden`) lack text, site-specific `comments_restricted` text hard-coded in `template_update.REASON_TEXT`, `invalid_url`/`param_*` vs `link_invalid`, `edge_job_expired` vs `expired` ⇒ raw codes in notes | Profile `unverifiable.<field>.text` + `page_readers.reason_texts()`; rename producer codes; contract test "every emitted code has text" | Open |
| TD-1909 | 2026-10-25 | P2 | worker | review pass1 (F-4) | Origin form not single (`page_read_plan_sheet.match_sheet` forces `https://host`, `replay_payload._origin` keeps :443/userinfo/Unicode, `enrolment.tenant_origins` raw netloc, host compares raw `payload.origin`) ⇒ http/port/IDN/trailing-dot links deny every row (fails closed) | One `site_grants.normalise_origin` for sheet-profile origins, `_origin`, `tenant_origins`, host `web_origin` | Open |
| TD-1910 | 2026-10-25 | P2 | worker | review pass1 (F-5) | `_edge_outcome.raise_for`: `degraded`+`device_revoked` on a pinned job is retryable `EdgeStepWaiting` ⇒ endless backoff, row never fails under `collect` | Non-retryable `EdgeJobDenied` for collect-mode children on `device_revoked`/`grant_miss` | Open |
| TD-1911 | 2026-10-25 | P2 | infra | review pass1 (F-1) | edge-gateway generated `PolicyPackAllowlist` is closed ⇒ an additive pack field (`read_origins`) silently stops pack pushes on an older gateway | Gateway forwards the pack as raw JSON (host verifies signature) or tolerates unknown fields; deploy note api+worker+edge-gateway together | Open |
| TD-1912 | 2026-10-25 | P2 | worker | review pass1 / stage-1B (a) | H1 returns no final URL ⇒ `read_page` gets the sheet link; `login_wall` (`deny_final_paths`) never fires; blocks the R-6 breaker | Host reports final URL with the `capture_page` outcome; pass as `final_url` | Open |
| TD-1913 | 2026-10-25 | P2 | api | review pass1 | `sheet_profile` / `template_update` loop to `worksheet.max_row` creating cells — one styled far cell ⇒ 200k+ row scan / memory on the chat turn | Last row from valued cells; stop at `get_map_max_rows()+1` | Open |
| TD-1914 | 2026-10-25 | P2 | cowork | review pass1 | `enforcer.rs::decision_hash` does not cover `web.navigates`/`web.read` that now decide the outcome | Add both to the hash input | Open |
| TD-1915 | 2026-10-25 | P2 | cowork | review pass1 | H2: `click`(no `submits`)+`read_text` ⇒ read; an SPA `type=button` delete + read skips confirm and may use `read_origins`; host re-check uses the same rule | Record residual risk in spec/ADR or restrict `read_origins` to capture-only recordings | Open |
| TD-1916 | 2026-10-25 | P3 | worker | review pass1 (F-7) | `chat_stream._step_progress` counts map child rows `<base>[i]` ⇒ ~75 `run_status` cards / 150 s, `step_index > steps_total` | Skip ids matching `\[\d+\]$`; optional ≤1 card / 2–3 s unless phase changes | Open |
| TD-1917 | 2026-10-25 | P3 | api | review pass1 (F-6) | Unauthenticated new routes answer 400 through the ingress though FastAPI returns 401 in-process | `curl -v` both routes per hop; find the layer rewriting the status | Open |
| TD-1918 | 2026-10-25 | P3 | worker | review pass1 | `\d` in `page_readers/engine.py:48` and `sheet_profile.py:256` matches non-ASCII digits | Use `[0-9]` / `re.ASCII` | Open |
| TD-1919 | 2026-10-25 | P3 | api | review pass1 | `.xls` accepted (`routes_uploads.py:34`, `ipc_chat_attach.rs:34`, `ChatAttach.tsx:44`) but always refused by `sheet_profile` | Drop `.xls` from the lists or say so at upload | Open |
| TD-1920 | 2026-10-25 | P3 | cowork | review pass1 | `capture.ts` runs in the page main world (Blob/click tamperable); bounded only by host 64 MiB + server checks | `Page.createIsolatedWorld` or check `completed.bytes ≤ MAX_CAPTURE_BYTES` + basename after download | Open |
| TD-1921 | 2026-10-25 | P3 | api | review pass1 | `chat_attachment_turn._read_object` duplicates `page_read_plan._read_attachment` without `require_tenant_scoped_key`/`max_bytes` | Reuse `_read_attachment` | Open |
| TD-1922 | 2026-10-25 | P3 | api | review pass1 | Gateway S2 `propose()` persists session/recording/binding during routing; `_stored` looks back 50 drafts ⇒ duplicates later | Index proposals by (owner, attachment, plan_hash) or move persistence after S5 | Open |
| TD-1923 | 2026-10-25 | P3 | worker | review pass1 | `workflow_param_sets_store.py:339` `resolve_artifact_bytes` without `max_bytes`; `__url` read from literal `values["url"]` (`frame.py:73`); cell comments (`vmlDrawing*.vml`) refused as images; `policy_pack` `read_origins=None` carry-forward stale | Pass `max_bytes`; carry `url` in `_map_row`; exclude vmlDrawing; recompute via `read_grant_origins` | Open |
| TD-1924 | 2026-10-25 | P3 | cowork | review pass1 | Comments `approval.json:4` / `web_scope.rs:9` inaccurate; `RunResultView` `run_id` outside "Chi tiết" | Fix comments; move id into Chi tiết | Open |
```
(IDs assume the ledger's last id is TD-1906 at the time of writing — re-number if it moved.)
