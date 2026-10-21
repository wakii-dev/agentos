# overnight-debt-burndown — S0 slice 6 (read-only triage)

> Spec `docs/specs/overnight-debt-burndown.html` (T-1) · branch `feat/v3-tax-recon-onboarding` (uncommitted tree) · 2026-10-20.
> Read-only: no repo file edited except this handoff. Each line was checked against current code with grep/read, plus cheap tests (PG on 5434 only, `-n 0`).

## Notes on the test DSN

- The prescribed DSN `postgresql://agentos:agentos@127.0.0.1:5434/agentos` works for harness tests: conftest swaps the DB name to a clone.
- But the DB `agentos` **does not exist** on 5434. Any test that connects to the raw env DSN fails with `FATAL: database "agentos" does not exist`. This is TD-0544, and it is still real.

## Device job lifecycle: one generic fix (I-2, TD-0596, TD-0601, TD-0605; prerequisite TD-0604)

**Root cause, verified in code.** An `edge_jobs` row has no link to its run's lifecycle, and its own deadline is enforced nowhere.

1. **Leasing ignores the run's status.** `devices/jobs.py:263-268` `lease_next` selects `status='queued' AND timeout_at > NOW()` and never reads `runs.status`. A queued job of a cancelled or failed run is still leased to the laptop (I-2).
2. **No transition fires when a run ends.** The cancel route `routes_runs.py:333` and `store.set_run_status` (`store.py:314`) never touch `edge_jobs`. `/devices/jobs/waiting` (`routes_devices.py:333-338`) filters only `status='degraded'`, so jobs of dead runs stay listed (TD-0601).
3. **The deadline is never enforced.**
   - `jobs.expire_overdue` (`jobs.py:463`) has **no caller**. grep finds only its definition and `__all__`.
   - `device_step.py:57-61` sets `DEVICE_RETRY_POLICY max_attempts: 0`, with the comment "the job's own `timeout_at` still bounds it". That claim is false.
   - Past `timeout_at`, the job stays `queued`. `edge_dispatch` (`edge_dispatch.py:421-428`) keeps raising the retryable `EdgeStepWaiting` forever. This is the unbounded retry in TD-0596.
   - TD-0605: after a revoke, `_assert_capability_reachable` (`edge_dispatch.py:247-249`) sees no linked machine and returns. That waiting is by design, but because of the same missing bound it lasts forever.

**One fix, at the Orchestration tier: the job's lifecycle follows its run, and `timeout_at` is enforced.**

1. **Split `devices/jobs.py` first.** It is at 500/500 lines (TD-0604). Move the transitions into a `jobs_transitions.py` module.
2. **Add one transition, `settle_for_run(run_id, reason)`.** It moves `queued/leased/running/degraded` jobs to `cancelled`. Call it from the single terminal write seam, `store.set_run_status`, when the new status is terminal and the row actually changed. This covers cancel, fail, success and degraded through one path.
3. **Make `lease_next` refuse dead runs.** It joins `runs` and skips any job whose run is terminal, settling it in the same transaction. Belt and braces for runs that were terminated in Temporal and never reached the store seam.
4. **Make `edge_dispatch` stop retrying a finished job.** On every attempt and every poll it checks:
   - run terminal ⇒ non-retryable `ApplicationError(type="EdgeRunEnded")`;
   - job past `timeout_at`, or degraded with reason `timeout` ⇒ call `expire_overdue`, then raise non-retryable `EdgeJobExpired`.

   `max_attempts: 0` is then bounded by data, so the `device_step.py` comment becomes true.
5. **Make `/devices/jobs/waiting` list only live work.** It joins the live run and also requires `timeout_at > NOW()`.

**Tests**, each red when its fix is removed:
- `test_de_dispatch_byot.py` gets two new cases:
  - "lease skips and settles a job whose run is cancelled";
  - "cancel route settles queued jobs".
- `test_edge_dispatch_device_step.py` gets two new cases:
  - an expired job raises non-retryable `EdgeJobExpired`;
  - a terminal run raises `EdgeRunEnded`.
- A new waiting-list test: the list excludes a cancelled run's job.
- Then device1 is re-run back to back through the ingress (the I-2 symptom).

**Size:** M–L, about 3h.

**Files:** `services/runtime/devices/jobs.py` (split) and the new `jobs_transitions.py`, `services/runtime/store.py`, `services/runtime/activities/edge_dispatch.py`, `services/api/routes_devices.py`, `services/runtime/ai/device_step.py` (comment only), plus the tests above.

TD-0598 (Cowork unlink keeps the old channel) is client-side and separate. See its row.

## Verdict table

| TD | Sev | Verdict | Evidence | Files (Fix-now) | Approach | Size | Owner (External) |
|---|---|---|---|---|---|---|---|
| I-2 | P1 | Fix-now | `jobs.py:263-268`: lease ignores `runs.status`; cancel `routes_runs.py:333` never settles jobs | see the lifecycle section | Lifecycle fix steps 2–3 (settle at the run-terminal seam + lease joins `runs`) | M | |
| TD-0539 | P3 | Fix-now | `routes_service_grants.py:64,117` still `HTTPException(403/422,{dict})` | `routes_service_grants.py`, `error_registry`, FE consumer | Move to `workflow_problem` + register codes; update the consumer in the same change | S | |
| TD-0540 | P3 | Fix-now | Ran `test_temporal_ai_generated.py`: 2 failed / 4 passed, same `frame_envelope` assert (`:317`) | `services/tests/test_temporal_ai_generated.py` | Unwrap `records` from the envelope via the shared helper; re-run as the IR-1 determinism gate | S | |
| TD-0541 | P3 | Fix-now | `workflow_owner_backfill.py:91-92`: `"123shop".capitalize()` gives a word with no capital letter, so `_SYSTEM_WORKER_PATTERN` (`registry.py:123`) rejects it | `runtime/migrations/workflow_owner_backfill.py` | Validate through the registry's name check before INSERT; prefix a letter when the word starts with a digit | S | |
| TD-0544 | P3 | Fix-now | `test_migration_ddl_guards.py:25` uses the raw DSN; ran it: `database "agentos" does not exist` on 5434 | `services/tests/test_migration_ddl_guards.py` | Use the harness clone DSN (`pg_store.dsn`) instead of the raw env | S | |
| TD-0545 | P2 | Done | `wc -l`: `_synth_params.py` 490 and `intake_column_check.py` 316, both under the 500 budget (ledger said 498 and 500) | | | | |
| TD-0547 | P3 | Done | `date` still in the enum (`_job_analyzer_schema_parts.py:84`) but now refused loudly with `ROLE_HAS_NO_NUMERIC_READING` (`_synth_params.py:269-271`, `test_g5_grounding_close.py`); the real grounding is tracked in TD-0585 | | | | |
| TD-0548 | P2 | Fix-now | OpenAPI `/workflows` GET parameters = `[]` (parsed yaml) | `contracts/openapi/agentos-core.yaml`, generated clients | Declare the 7 query params; `make contracts-gen` | S | |
| TD-0549 | P2 | Fix-now | `_session_revoke_service.py:131` has its own predicate, separate from `_sessions_owner.assert_session_owner:44` | `services/api/_session_revoke_service.py`, `_sessions_owner.py` | One predicate in `_sessions_owner`, with an explicit `blank_actor_admin_only` flag | S | |
| TD-0550 | P3 | Fix-now | `test_session_name_continuity.py:373` still names `_authorize_owner_or_403` | that test file | Fix the docstring | S | |
| TD-0551 | P1 | Fix-now | `conftest.py:778-806`: `pg_store` teardown drops the clone but never resets `services.api.app._store`. Tests rebind it by hand (`test_sessions_api_tenant.py:30`). The session family passed 151/151 at `-n 0`, but the repro needs `-n 2`, which this slice may not run | `services/tests/conftest.py` | In `pg_store` teardown: if `app._store` or `AGENTOS_DB_URL` points at this clone, restore the previous value, then close the pool and drop | S | |
| TD-0555 | P2 | Fix-now | `routes_workflows.py:444-445` assigns the owner before the mutability gate at `:474`; the file is 584/584 | `services/api/routes_workflows.py` (split first) | Split the PUT handler out, then assign the owner after the gate in the same transaction | M | |
| TD-0556 | P2 | Fix-now | `wc -l`: `routes_workflows.py` 584 (ceiling 584), `chat_worker_tools.py` 500, `routes_v2_setup_build.py` 400 | those 3 files | One file-split slice; `_synth_params.py` has since dropped to 490 | M | |
| TD-0557 | P3 | Fix-now | `_synth_params.py:274-280` takes `ranked[0]` even when both the `_left` and `_right` columns match | `services/runtime/ai/_synth_params.py` | Refuse with an "ambiguous" refusal when the top-ranked columns are a `_left`/`_right` pair | S | |
| TD-0558 | P3 | Fix-now | `conftest.py:258-263` sweeps only names with this run id | `services/tests/conftest.py`, `_pg_admin.py` | Put an epoch in the clone tag; also sweep `agentos_t_%`/`agentos_flip_%` clones older than N hours | S | |
| TD-0559 | P3 | Fix-now | `auth_keycloak.py:51` returns `f"keycloak unreachable: {exc}"` to the client | `services/api/auth_keycloak.py` | Fixed message; log the details on the server | S | |
| TD-0560 | P3 | Fix-now | `lint-guardrails.sh:413` cuts the list at `head -10` | `scripts/lint-guardrails.sh` | Print the exact total count, then the first 10 | S | |
| TD-0561 | P2 | Fix-now | Prefix still in `routes_marketplace.py:16` (`/api/marketplace`) and `routes_builder_v3.py:30` (`/api/ai`). Probed the ingress: `/api/marketplace/listings` → 404, `/api/api/marketplace/listings` → 401. The FE knowingly calls the double prefix (`ui-v2/src/lib/templatesApi.ts:10`) | both routers, `ui-v2/src/lib/templatesApi.ts`, builder-v3 FE callers, e2e | Drop the prefix and update both sides in one change | M | |
| TD-0562 | P1 | Fix-now | There is a fixed variant table (`bff/test/proxy.test.ts:342-370`) but no generator. `normalizedCorePath` (`proxy.ts:133-143`) does not resolve dot segments (`/./`, `%2e`), while the forwarded URL goes through `fetch` (WHATWG resolves them). This bypass is not reproduced | `services/bff/src/proxy.ts`, `services/bff/test/proxy.test.ts` | Variant generator test (encodings × case × `//` × `/./` × `%2e` × trailing `/`); normalise dot segments in `normalizedCorePath` if the generator finds a gap | S | |
| TD-0564 | P2 | Fix-now | `cowork runtime.rs:826-838`: `classify` calls `accept_in` before the journal write | `apps/cowork/src-tauri/src/runtime.rs`, `channel` caller | Separate the check (`would_accept`) from the commit (`commit_in`) and commit after the journal write; Rust test | M | |
| TD-0565 | P2 | Fix-now | `scripts/e2e/bank_statement_reconciliation_e2e.py:18,40,59` uses the v2 host `agentops.test` and gitignored `sample_data`; not wired into the Makefile or `e2e-local.sh` | that script | Delete it: superseded by `device_recon_e2e.py` (v3, synthetic fixtures) | S | |
| TD-0566 | P3 | Fix-now | No `aria-describedby` on the activation surfaces; `react-router-dom ^6.28.0`; the BFF `/auth/session` path never increments `authRejectionsTotal`; `dropExistingSession` (`authRoutes.ts:74-79`) resolves (and refreshes) before it destroys | `TeachActivatePanel.tsx`, `Step4ReviewSchedule.tsx`, `bff/src/authRoutes.ts` | One FE/BFF cleanup slice. Router 7 is a breaking upgrade ⇒ Open Question, not tonight | M | |
| TD-0567 | P3 | Fix-now | `routes_auth.py:35,48` (`/auth/login`, `/auth/refresh`) have no limiter; a canonical `rate_limit_redis.py` exists | `services/api/routes_auth.py` | Reuse `rate_limit_redis` for both routes; test the 429 | S | |
| TD-0569 | P3 | Fix-now | `test_temporal_governance_gate.py:312` uses a fixed `wait_for(..., 30)`; flake not reproduced | that test | Wait on the workflow event/handle instead of a fixed timeout | S | |
| TD-0570 | P2 | Fix-now | `routes_teams.py` refine (line ~597) calls `store.update(session_id, analysis=…)` directly | `services/api/routes_teams.py` | Go through `mutate_draft` | S | |
| TD-0571 | P3 | Fix-now | `_reground_ops.py` skips hand-edited ops; grep finds no refusal code for "rule changed but hand-edited step not updated" | `services/runtime/ai/_reground_ops.py`, `_op_check_refusal.py` | New refusal code for skipped hand-edited ops when the rules changed; surface it through the gate | M | |
| TD-0572 | P3 | Fix-now | `operation_kinds.schema.json` has 0 `synth` mentions; `_reground_ops.py:74 SYNTH_KEY` is in use | `services/runtime/specs/schemas/operation_kinds.schema.json`, source/report stamping | Describe `provenance.synth`; stamp it in the source/report skills | M | |
| TD-0573 | P3 | Fix-now | `_reground_ops.py:81 _WIRING_PARAM_KEYS = ("left_ref","right_ref")`, still missing `input_ref`/`from`; `contract_validator.py` at 634/634 | `_reground_ops.py`, `contract_validator.py` (split) | Add the keys, together with the split slice | M | |
| TD-0574 | P2 | Fix-now | No metric or golden counter for "rule has a threshold but `check` is missing"; the gate does fail loudly (by design) | teach golden scorer / `ai/metrics.py` | Count `CHECK_MISSING` per run in the teach golden report so the rate is measured, not watched by hand | S | |
| TD-0575 | P2 | Done | `scripts/e2e-local.sh:261-286` heals kindnet, then coredns, then the BFF automatically before or within lanes (`heal #N`, TD-0575) | | | | |
| TD-0576 | P2 | Done | `apps/cowork-extension/src/sw.ts:497-499` calls `connectHost()` on every service-worker start (idempotent), not only `onStartup`/`onInstalled` | | | | |
| TD-0577 | P3 | Fix-now | The real-Chrome lane `tests/e2e/record-e2e.mjs` uses `fake-host-port.ts`, not real `connectNative`/`allowed_origins` | `apps/cowork/src-tauri/tests/`, `apps/cowork-extension/tests/e2e/` | Move the stdio harness into an `#[ignore]` Rust test; add a lane against the installed native host manifest | M | |
| TD-0578 | P2 | Fix-now | `device_e2e_lib.py:175-211` already re-logs in when `exp` is near. `teach_byot_e2e.py:163` and `scripts/golden2-leave.sh:146` still log in once | `scripts/e2e/teach_byot_e2e.py`, `scripts/golden2-leave.sh` | Reuse the `device_e2e_lib` token-refresh helper (and a bash equivalent) | S | |
| TD-0580 | P2 | Fix-now | `services/runtime/workflow.py` is 2561 lines (ceiling 2561) | `services/runtime/workflow.py`, new `workflow_frontier.py` | Move `_run_frontier`/`_execute_step` out; replay-determinism suite must stay green | L | |
| TD-0582 | P3 | Fix-now | Flake, not reproduced here (needs the full vitest suite) | `services/ui-v2/src/pages/WorkflowRun.upload.test.tsx` | Add the missing `waitFor` / fake timers for the second case | S | |
| TD-0583 | P2 | Fix-now | `TeachActivatePanel.tsx:128-147` still has 6 `useState` | `TeachActivatePanel.tsx`, `teachReducer.ts`, panel tests | Fold them into `teachReducer.state.form` | M | |
| TD-0584 | P2 | Fix-now | `BUSINESS_RULE_CHECK_SCHEMA` (`_job_analyzer_schema_parts.py:96-110`) has no `column` property | `_job_analyzer_schema_parts.py`, `_synth_params.py` | Optional `check.column`, verified against the step's real input columns (refuse if absent) | M | |
| TD-0585 | P3 | Fix-now | `date` role is still refused (`_synth_params.py:269-271`) | `_job_analyzer_schema_parts.py`, `_synth_params.py`, intake format declaration | `value_kind:"days"` plus a declared date format at the boundary; this extends the schema, so it is low priority tonight | L | |
| TD-0586 | P3 | Fix-now | `reconcile.py:88,114` uses only `abs(l-r) > tolerance`; no diff column is emitted | `services/runtime/operations/reconcile.py`, contracts, `_synth_params.py` | `reconcile` emits a diff column; predicates read it; regen contracts + parity | L | |
| TD-0587 | P3 | External | Copy decision: append on every blocked turn, or only at the finalize phase | | | | B (product decision) |
| TD-0588 | P2 | Fix-now | `user-guide.html` and `agentops-user-guide.html` contain 0 matches for `/devices`, `Thiết bị` and `/workforce` | `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` | Rebuild the guide skeleton on the v3 IA; add Thiết bị and Nhân viên số (VN + EN) | L | |
| TD-0589 | P2 | External | `routes_device_grants.py:180` has only `PUT`; there is no GET | | | | B (endpoint vs add/remove verbs) |
| TD-0590 | P3 | Fix-now | `_synth_params.py:245-267` infers from `reconciled_pair_bases` (suffixes), not the real `compare_fields` | `_synth_params.py`, `_op_columns.py` | Read the upstream reconcile's `compare_fields` from the chain; test with `compare_fields=[]` | S | |
| TD-0591 | P3 | Fix-now | `_synth_params.py:345-347` emits `CHECK_MISSING` for every rule without a `check` | `_synth_params.py`, `_chat_contract_feedback.py` | Only for rules mapped to a detect step, or one aggregated item | S | |
| TD-0592 | P3 | External | `_chat_contract_feedback.py:164` "các điểm trên"; a change to user-facing copy needs B | | | | B (copy) |
| TD-0593 | P3 | Fix-now | `Workforce.tsx` and `WorkerLifecycle.tsx` have no `workers.write` gate (only `useCapability("workers.read")`, `:36`) | `pages/Workforce.tsx`, `components/workforce/WorkerLifecycle.tsx` | Gate with `can("workers.write")` plus an owner/manager check | S | |
| TD-0594 | P3 | Fix-now | `WorkerCreateDialog.tsx:74` and `WorkerLifecycle.tsx:39,49` invalidate only `["workers"]` | those 2 files | Also invalidate `["workforce","org-chart"]`; test counting `getOrgChart` calls | S | |
| TD-0595 | P3 | Fix-now | `WizardFlow.tsx:54-55,183-184` reteach surface; the only caller passes `initialFiles={null}` (`TeachWorkflow.tsx:61`) | `components/wizard/WizardFlow.tsx` | Delete the dead reteach surface | S | |
| TD-0596 | P1 | Fix-now | `device_step.py:57-61` sets `max_attempts:0`; `expire_overdue` has no caller; past the deadline `edge_dispatch.py:421-428` raises the retryable `EdgeStepWaiting` forever | see the lifecycle section | Lifecycle fix step 4: `timeout_at` and run end raise non-retryable errors | M | |
| TD-0597 | P3 | Fix-now | `teach_byot_scenarios.py:183` takes the plan through model chat (`leave_chat_plan`) | `scripts/e2e/teach_byot_scenarios.py` | Get the plan through the deterministic plan API; report `held` as infra-of-model | S | |
| TD-0598 | P2 | Fix-now | `ipc_device.rs:105-108` unlink only calls `forget()`; `supervisor.rs:50-53` has `RUNNING` guarded ⇒ re-enroll `spawn` is a no-op while the old channel runs | `apps/cowork/src-tauri/src/supervisor.rs`, `ipc_device.rs` | Cancellation token in the supervisor; unlink stops it and closes the socket; enroll respawns; Rust test | M | |
| TD-0599 | P3 | Fix-now | `spawn_bridge` (`supervisor.rs:260-276`) never calls `publish` on bridge connect/disconnect; `MachinePanel` already listens on `DEVICE_EVENT` | `supervisor.rs`, `bridge.rs` | Bridge state-change callback ⇒ `publish(app)` | S | |
| TD-0600 | P2 | External | 3 accounts (`keychain.rs:27,33`; `runtime.rs:32`). The separation is deliberate (`keychain.rs:387` red-test), so the fix is a stable signing certificate (OQ-39) | | | | IT/DevOps (Apple code-signing certificate) |
| TD-0601 | P2 | Fix-now | `routes_devices.py:333-338` filters only `status='degraded'`; no run join; nothing settles jobs at run end | see the lifecycle section | Lifecycle fix steps 2 and 5 | S (in bundle) | |
| TD-0602 | P3 | Fix-now | Cowork `runtime.rs:344-358` stats the file, then `std::fs::read` reads it whole into memory | `apps/cowork/src-tauri/src/runtime.rs` | Bounded streaming read+hash (`take(cap+1)`) | S | |
| TD-0603 | P3 | Fix-now | Gateway `core.rs:204-206` `SeqReply{seq:u64}`; core returns `{"seq": None}` (`_devices_internal.py:263`) | `services/edge-gateway/src/core.rs` + caller | `Option<u64>`; `None` ⇒ skip the push and log once; cargo test | S | |
| TD-0604 | P2 | Fix-now | `channel.rs` 1160 lines; `jobs.py` 500/500; `size_budget_for` in `lint-guardrails.sh:76` covers only py/ts/tsx | `edge-gateway/src/channel.rs`, `runtime/devices/jobs.py`, `scripts/lint-guardrails.sh` | Split `jobs.py` first (prerequisite of the lifecycle fix); split `channel.rs`; add `.rs` to the size guardrail with a baseline | M | |
| TD-0605 | P3 | Fix-now | `edge_dispatch.py:247-249`: with zero linked machines it waits by design (O-5), but nothing bounds the wait; with ≥1 active machine lacking the capability it already fails fast (`:251-254`) | see the lifecycle section | Covered by lifecycle step 4 (bounded by `timeout_at`); no separate per-case check | S (in bundle) | |
| TD-0606 | P3 | Fix-now | `record.ts:203-208` drops only `navigate` on `about:blank`; a click there is still recorded | `apps/cowork-extension/src/record.ts` | Drop every step while the current page is blank (before the first real navigate) | S | |
| TD-0607 | P3 | Fix-now | `sensitive.ts:123-126` stops at the first container holding another text field (logged after the last change, commit `32fbac6`) | `apps/cowork-extension/src/sensitive.ts` | Let the captcha-picture signal search the whole login-form scope (`:172`) when it contains a password field | S | |
| TD-0608 | P3 | Fix-now | `sw.ts:213-262` re-attach sends nothing to the app; `record.event` carries only steps (`:381`) | `cowork-extension/src/sw.ts`, cowork `useRecording.ts` | Emit `record.event{reattached, gap}`; the app shows a soft warning | M | |
| TD-0613 | P2 | Fix-now | `ui-v2/e2e/teach.spec.ts:174-176` `afterAll` only closes the page; the published `e2e-ui-*` workflow is left behind | `services/ui-v2/e2e/teach.spec.ts` (+ shared helper), `scripts/e2e/intent_chat_e2e.py` | Shared teardown that retires workflows by marker; intent golden runs on a dedicated tenant/fixture | M | |
| TD-0614 | P1 | Fix-now | `intent/router.py:173-174`: margin < `margin_clarify` ⇒ `DECISION_T1` (the model picks one); no deterministic clarify for twin `workflow:*` candidates | `services/runtime/intent/router.py` (+ `decision.py`) | When ≥2 `workflow:*` candidates fall within the margin ⇒ clarify listing them; red-when-removed test with two near-duplicate names | M | |

## Counts

| Verdict | Count |
|---|---|
| Done | 4 (TD-0545, 0547, 0575, 0576) |
| Obsolete | 0 |
| Fix-now | 55 (54 ledger lines + I-2) |
| External | 4 (TD-0587, 0589, 0592 → B; TD-0600 → IT/DevOps signing cert) |
| **Total** | **63** (62 ledger lines + I-2) |

**P1 Fix-now:** I-2, TD-0551, TD-0562, TD-0596, TD-0614.
