# overnight-debt-burndown — S0 slice 5 (read-only triage)

> Spec: `docs/specs/overnight-debt-burndown.html` · Orchestrator: `docs/_handoff/overnight-debt-burndown.md`
> Scope: TD-0457 … TD-0536 (62 lines). Branch `feat/v3-tax-recon-onboarding` (uncommitted work), checked 2026-10-20.
> Method: grep/read against current code + cheap tests. PG tests on `127.0.0.1:5434` only, `-n 0`.
> kubectl: read-only, `--context kind-agentos` only. No repo file edited except this handoff.

## Test evidence (run this pass)

`pytest -n 0` on test_activity_run_steps_per_node · test_intake_builder · test_recording_fetch · test_session_vault_characterization ·
test_routes_sessions_runs_characterization · test_report_output_validation · runtime_proof/test_proof_lifecycle_e2e → **6 failed, 238 passed**:
- FAILED test_intake_builder::test_three_report_specs_are_schema_valid ("An Khánh chưa được cấu hình đầy đủ") and ::test_batch_resolution_converges_to_zero_unresolved (1 == 3)
- FAILED test_session_vault_characterization::test_class_attribute_set_is_exactly_the_documented_surface (extra encrypt_bytes/decrypt_bytes)
- FAILED test_report_output_validation::test_classic_report_alias_stays_unsupported… (IndexError: 'excel' now normalizes to xlsx) and ::test_contract_summary_blocks_unknown_format… (lambda missing kwarg `source_store`)
- FAILED runtime_proof/test_proof_lifecycle_e2e::test_proof_create_then_run_reaches_succeeded_with_output ('published' != 'active')
- test_recording_fetch (all), test_routes_sessions_runs_characterization (all), test_activity_run_steps_per_node: **pass**

`pytest -n 0 test_routes_intake.py -k "Sample or zip or envelope"` → 6 failed TestSampleColumns (OBJECT_STORE_UNAVAILABLE), 10 passed.
`npx vitest run src/pages/TeamCreate.routing.test.tsx` → 7/7 pass. `cargo fmt --check` (apps/cowork/src-tauri, services/edge-gateway) → clean.
Live cluster (read): `agentos-api-config` / `agentos-worker-config` LLM_BASE_URL_* = `https://mkp-api.fptcloud.com/v1` (no llm-sim).

## Verdicts

| TD | Sev | Verdict | Evidence | Files (Fix-now) | Approach | Size | Owner (External) |
|---|---|---|---|---|---|---|---|
| TD-0457 | P2 | Fix-now | Main problem gone: overlay split exists (`infra/helm/agentos-{api,worker}/values-perf.yaml` = llm-sim; `values-local.yaml:125ff` = FPT Cloud); live ConfigMaps point at mkp-api. Missing part: no fail-loud assert — `grep llm-sim scripts/ services/runtime/ai/eval Makefile` = nothing | `scripts/e2e-local.sh`, `services/runtime/ai/eval/kb_golden_run.py` | Shared preflight in the golden/e2e entry: read pod env (`kubectl --context kind-agentos exec … env`) and exit non-zero if any `LLM_BASE_URL_*` host is `llm-sim` | S | — |
| TD-0458 | P3 | Fix-now | `contracts/openapi/agentos-core.yaml`: GET /workflows, GET/PUT/DELETE /workflows/{wf_id}, GET /versions, GET /versions/{ref} still `additionalProperties: true` | `contracts/openapi/agentos-core.yaml`, `contracts/generated/**`, contract-exception list | Derive real schemas from the route return shapes, set `additionalProperties: false`, `make contracts-gen`; together with TD-0450 | M | — |
| TD-0460 | P2 | Fix-now | `services/runtime/executor.py:124-128` `_eval_guard` still maps unevaluable → `False`; workflow uses strict/select_guard; `test_guard_evaluator_parity.py:81` still documents the divergence | `services/runtime/executor.py`, `services/tests/test_guard_evaluator_parity.py` | Step guards in the dev executor call `specs.guard.eval_guard_strict(raise_with=<executor-local error>)`; drop the divergence note | S | — |
| TD-0461 | P3 | External | `tools/mcp_user_token.py` has no aud/azp verification; needs company SSO metadata (OQ-41) + staging | — | — | — | B + company SSO/Keycloak admin (OQ-41) |
| TD-0462 | P3 | Done | `services/runtime/worker_activities.py:263` `task_id = payload.pop("_task_id") or name`, used at :347 and :426 for `step_started`; `test_activity_run_steps_per_node.py::test_two_nodes_of_one_unmapped_activity_get_two_run_steps_rows` passes (run on 5434) | — | — | — | — |
| TD-0463 | P3 | External | Root is kindnet/Docker Desktop resources on the local cluster; retries already in golden script | — | — | — | D (local kind/Docker Desktop infra) |
| TD-0464 | P3 | Fix-now | `services/runtime/ai/kb_answer_router.py:30,48` `INTENT_ACTION_LEAVE`, `SHORT_CIRCUIT_INTENTS` hardcode `action:leave_request`; `knowledge/intent_seed.py:73` | `ai/kb_answer_router.py`, `knowledge/intent_seed.py`, intent seed data | Mark short-circuit as a property of the intent label in seed data; router reads the set from the label store, no use-case constant | M | — |
| TD-0468 | P2 | Fix-now | `apps/cowork/e2e/golden2.spec.ts:19` still uses shared `finance.lead`; no held-due-to-LLM distinction | `apps/cowork/e2e/golden2.spec.ts`, Keycloak realm json (`infra/…realm`), `scripts/e2e-local.sh` | Dedicated e2e realm user; lanes run serially in one runner; assert classifies `held` with source=error as an explicit, counted skip | M | — |
| TD-0470 | P2 | Fix-now | Still red (see above). `report_delivery.capabilities.supported_formats()` = text,pdf,md,txt,xlsx,docx,csv,attachment — `json` NOT supported, so the builder refusal agrees with the SoT and the test is stale | `services/tests/test_intake_builder.py` (+ dead-end gate if (b) is a real bug: `ai/_intake_build_messages.py`) | (a) test uses formats from `supported_formats()`; (b) trace the dead-end gate on that fixture — if branches with one root are merged by design, update the count with the reason, else fix the gate | M | — |
| TD-0472 | P2 | Fix-now | `services/ui-v2/e2e/helpers/kb.ts:244-246` reads `localStorage["agentos-v2.token"]` | `services/ui-v2/e2e/helpers/kb.ts` | Call the API via `page.request` / in-page fetch on `/bff/api/*` using the BFF cookie session from `auth.setup.ts` storageState | S | — |
| TD-0473 | **P1** | Fix-now | `services/runtime/specs/worker_invocation_writes.py:80` `_UNATTRIBUTED_WORKER_ID = "__governance__"`; no `__unattributed__` anywhere; `api/_run_lifecycle_service.py:167` writes it; patch prepared in `docs/_handoff/v3-v2-parity-p7-done.md` §3.1 | new idempotent migration under `services/runtime/migrations/`, `specs/worker_invocation_writes.py`, `api/_run_lifecycle_service.py`, new test | Seed `__unattributed__` worker by migration FIRST, then switch the constant; migrate ×2 on a clean DB; test that dynamic-node invocations are not attributed to governance | M | — |
| TD-0474 | P2 | External | Needs a person logged in to report.frt.vn in v3 "Phiên đăng nhập" | — | — | — | B / KhoiPD (human session) |
| TD-0475 | P2 | External | Product decision (a)(b)(c) pending (OQ-D1…D5) | — | — | — | B |
| TD-0476 | P2 | Done | `services/runtime/activities/recording_fetch.py:51` defines `_resolved_recording_params`; `test_recording_fetch.py` all pass (5434) | — | — | — | — |
| TD-0477 | P3 | Fix-now | Still red; `session_vault.py:170,176` define `encrypt_bytes`/`decrypt_bytes`, live callers `unverified_payload_vault.py:11,16` | `services/tests/test_session_vault_characterization.py` | Add both to `_EXPECTED_SIGNATURES` with the caller as reason (methods are live, not dead) | S | — |
| TD-0478 | P3 | Fix-now | No `session_ready` signal; `session_resume.py:93,107` still rides `approve` with `login:<run_id>`; `workflow.py` 2561 LOC = ceiling 2561 | `services/runtime/workflow.py` (+ an extracted helper module), `session_resume.py`, `test_tb_byot_resume.py` | Extract a block out of workflow.py to make room, add `@workflow.signal session_ready`, keep `approve`+`login:` accepted for in-flight runs (replay-safe, patch-gated) | L | — |
| TD-0479 | P2 | Fix-now | `services/edge-gateway/src/auth.rs:115` `TokenVerifier` only used by its own tests; `config.rs:52-56` env still parsed | `services/edge-gateway/src/{auth,config}.rs`, edge-gateway chart values | Delete the unused verifier + 3 `AGENTOS_EDGE_KEYCLOAK_*` envs (re-add with the long-poll fallback when ADR-0066 §4 is built) | S | — |
| TD-0480 | P2 | Fix-now | `services/edge-gateway/src/channel.rs:1001` test `an_approval_request_is_answered_with_a_rejection…`; no human_task mirror | `edge-gateway/src/channel.rs`, `services/api/_devices_internal.py`, human_tasks writer | Gateway forwards approval_request to an internal API that creates a `human_tasks` row; decision posts back `approval_result` (T-12 scope — orchestrator may defer) | L | — |
| TD-0481 | P3 | Fix-now | `devices/pairings.py:220 expire_overdue`, `devices/denylist.py:88 purge_expired`, `devices/jobs.py:463 expire_overdue` — no caller outside tests | new `services/api/devices_gc.py` (pattern: `services/api/recording_gc.py`), `services/api/app.py` lifespan | Periodic best-effort reaper loop like `recording_gc.reaper_loop`, iterating tenants; metric per pass | S | — |
| TD-0484 | P2 | External | Native-messaging leg needs GUI + interactive PKCE + keychain | — | — | — | D / release QA (GUI-capable macOS runner) |
| TD-0485 | P3 | Done | `cargo fmt --check` in `apps/cowork/src-tauri` → clean (rc 0) | — | — | — | — |
| TD-0487 | P2 | Fix-now | `services/api/config.py` = 1178 LOC = baseline ceiling 1178 | `services/api/config.py`, new `config_*.py`, `scripts/lint-guardrails.sh::is_config_file`, size baseline | Split by domain following `config_llm.py`/`config_infra.py`, lower the ceiling | M | — |
| TD-0489 | P2 | Done | `test_routes_sessions_runs_characterization.py` all pass on 5434 (incl. `test_capture_then_get_reports_captured_status`) | — | — | — | — |
| TD-0490 | P3 | Fix-now | `services/runtime/session_resume.py:378 resolve_login_wait` — no `_session_worker_map` rebind in body | `services/runtime/session_resume.py`, `services/tests/test_tb_byot_resume.py` | On resume, rebuild the session→worker binding via `session_binding_resolver` before re-dispatch | M | — |
| TD-0491 | P3 | Fix-now | `services/runtime/etl_v2/plan_workforce.py:267` copies `session_ref` verbatim, no referential check | `services/runtime/etl_v2/plan_workforce.py` / `engine.py`, `test_etl_v2_migration.py` | Generic "soft reference" option in the ETL plan: NULL a ref whose target was not migrated, counted in ETL metrics; rerun ETL to clean the row (no kubectl write) | M | — |
| TD-0495 | P2 | Fix-now | 6 `TestSampleColumns` tests fail OBJECT_STORE_UNAVAILABLE; in-memory seam already exists in `test_draft_uploaded_samples.py::object_store` | `services/tests/conftest.py`, `services/tests/test_routes_intake.py` | Move the `object_store` byte-write fixture to conftest and use it in those tests (real MinIO stays covered by the kind `teach` lane) | S | — |
| TD-0496 | P3 | Fix-now | `e2e/helpers/kb.ts:244 authBearer()`; `e2e/auth.setup.ts:9,19` comments describe localStorage bearer | `services/ui-v2/e2e/helpers/kb.ts`, `services/ui-v2/e2e/auth.setup.ts` | Same change as TD-0472 + fix the comments | S | — |
| TD-0498 | P3 | Fix-now | `services/ui-v2/src/lib/teachApi.ts:315 workerMembersApi`; `lib/workforceApi.ts` exists | `lib/teachApi.ts`, `lib/workforceApi.ts`, `components/workforce/WorkerMembers.tsx`, `WorkerMembers.test.tsx` | Move the object, update imports/mocks | S | — |
| TD-0500 | P2 | Fix-now | Same 4 still red (see above). `normalize_report_format('excel')` → `xlsx`, so the "alias stays unsupported" test is stale vs capabilities; 2nd test lambda lacks `source_store` (`api/_teams_contract.py:308`) | `services/tests/test_report_output_validation.py` (intake half = TD-0470) | Align the alias test with `capabilities.normalize_report_format` (confirm intent in git log); give the stub the current `source_store` kwarg | S | — |
| TD-0501 | P2 | Fix-now | `services/runtime/ai/trial_activity.py:236-238` `resolve_dataset_period(step.config.get("period"), …)` unguarded in the `dataset_read` branch (only `dataset_store` branch catches ValueError) | `services/runtime/ai/trial_activity.py`, its trial test | Wrap config resolution of every sample-activity branch in one ValueError → step `error` envelope | S | — |
| TD-0503 | P3 | Fix-now | `ai/_synth_params.py:123` ranks all candidates by `_KEY_TOKENS` (`_op_columns.py:42` has `so`); no amount exclusion | `services/runtime/ai/_synth_params.py`, its test | Drop `is_amount_column` candidates from key ranking when a non-amount candidate remains | S | — |
| TD-0504 | P3 | Fix-now | `ai/sample_source_binding.py:186-190` still has `e2e`, `ui`, `test`, `demo` | `services/runtime/ai/sample_source_binding.py` | Remove test-vocabulary tokens; run binding tests | S | — |
| TD-0505 | P3 | Fix-now | Two stores still in use: `sample_columns` (≥15 api modules) and `upload_bindings` (`trial_fetch_inputs.py`, `sample_source_binding.py`, `routes_uploads.py`…) | api `_intake_*`, `_source_sample_writer.py`, `routes_uploads.py`, `ai/trial_fetch_inputs.py` | One sample store read by both trial and real run | L | — |
| TD-0506 | P3 | Fix-now | `ai/llm_thinking_markers.py` `ThinkingMarkerFilter.feed` re-strips `self._raw` each delta | `services/runtime/ai/llm_thinking_markers.py`, its test | Keep a settled offset; strip only from the last settled point; property test equal to full strip | M | — |
| TD-0507 | P3 | Fix-now | `services/ui-v2/e2e/teach.spec.ts:156,486` `test.describe.serial` | `services/ui-v2/e2e/teach.spec.ts` | `test.describe.configure({ mode: "serial" })` | S | — |
| TD-0508 | P3 | Fix-now | Installed vitest 3.2.7 (latest 5.0.5), typescript 5.9.3 (7.0.2), react 19.3.0 (19.3.1), @playwright/test 1.60.0 (1.64.1), react-query 5.102.8 (5.104.5) | `services/ui-v2/package.json`, lockfile | Batch: non-breaking bumps first; vitest 5 / TS 7 separately with check:fe + vitest | L | — |
| TD-0509 | P3 | Fix-now | `services/tests/test_orchestration_designer.py:8` `os.environ.setdefault("LLM_MOCK","1")` at import | `services/tests/test_orchestration_designer.py` | Autouse module fixture with `monkeypatch.setenv` | S | — |
| TD-0510 | P2 | Fix-now | Still red: route returns `published`; contract `WorkflowPublished.status enum: [published]` | `services/tests/runtime_proof/test_proof_lifecycle_e2e.py:149` | Assert `published` per contract | S | — |
| TD-0512 | P3 | Fix-now | `services/runtime/ai/chat_cards.py` = 500 LOC = budget | `ai/chat_cards.py` + new split module | Split by card family, lower size | M | — |
| TD-0513 | P3 | Fix-now | `services/runtime/browser_worker.py:151-158` `except Exception` maps everything incl. TypeError to SESSION_FETCH_ERROR | `services/runtime/browser_worker.py`, its test | Catch `httpx.HTTPError`/`OSError`/config errors only; programming errors propagate | S | — |
| TD-0514 | P3 | Fix-now | `runtime/workers/membership.py:326` `not_assigned` vs `api/_chat_dispatch.py:57` `worker_not_assigned` (no FE/BFF/contract consumer found by grep) | `services/api/_chat_dispatch.py`, its test | Build reason from `Decision.via` + `worker_id`, one vocabulary | S | — |
| TD-0516 | P3 | Fix-now | `apps/cowork-extension/src/record.ts:40,217` still `Runtime.addBinding("__raiCoworkStep")` | `apps/cowork-extension/src/record.ts` | Isolated world + nonce-signed payload (T-43 scope — orchestrator may defer) | L | — |
| TD-0517 | P3 | Fix-now | `apps/cowork/src-tauri/src/native.rs:322-333` uses `TMPDIR` else `/tmp`, no `XDG_RUNTIME_DIR`, no owner check | `apps/cowork/src-tauri/src/native.rs` | Prefer `$XDG_RUNTIME_DIR`, then tmp; verify dir owner uid before bind; unit test | S | — |
| TD-0518 | P3 | Fix-now | Rust sizes now larger: jobs.rs 1470, runtime.rs 1345, enforcer.rs 1142, http.rs 789; guardrail filters .py/.ts/.tsx only | `scripts/lint-guardrails.sh`, size baseline | Add `.rs` to the size gate counting non-`#[cfg(test)]` lines, baseline current values (ratchet) | M | — |
| TD-0519 | P2 | Fix-now | `infra/helm/agentos-api/values.yaml:129`, `agentos-worker/values.yaml:91` `AGENTOS_S3_EXTERNAL_URL: "http://s3.agentos.test"` | both `values.yaml` | Empty in `values.yaml` (local overlay keeps its value); prod https host set by DevOps `env.ci` | S | — |
| TD-0520 | P3 | Fix-now | `apps/cowork/src-tauri/Cargo.toml:5 rust-version = "1.85"`; comment `runtime.rs:393` cites 1.85; local rustc 1.99 | `Cargo.toml`, `runtime.rs` comment | Set rust-version 1.90 (tauri's real floor), fix comment, keep CAS loop | S | — |
| TD-0521 | P2 | Fix-now | Gateway `config.rs:38 AGENTOS_EDGE_INTERNAL_TOKEN`; api verifies `BROWSER_WORKER_INTERNAL_TOKEN` (`config_infra.py:171`, `auth.py:517`); no `verify_edge_token` | `services/api/{auth,config_infra}.py`, `_devices_internal.py`, api + gateway charts | Separate `AGENTOS_EDGE_INTERNAL_TOKEN` setting + `verify_edge_token` dependency for device-internal routes | M | — |
| TD-0522 | P2 | Fix-now | `DevicePatch.status → $ref DeviceStatus`; PATCH description still says widening returns device to `pending` | `contracts/openapi/agentos-core.yaml`, `contracts/generated/**` | `status: enum [revoked]`, drop the `pending` sentence, `make contracts-gen` | S | — |
| TD-0523 | P2 | Fix-now | `infra/helm/agentos-edge-gateway/templates/` has no `checksum/` annotation (api has it at `deployment.yaml:28`) | `infra/helm/agentos-edge-gateway/templates/deployment.yaml` | Add `checksum/secret` (and config) pod annotations | S | — |
| TD-0524 | P2 | Fix-now | `services/edge-gateway/Cargo.toml:61 jsonwebtoken 10.3.0`; crates.io 11.1.0 | `services/edge-gateway/Cargo.toml`, `Cargo.lock`, auth code | Upgrade in its own change; cargo test credential suite (smaller if TD-0479 deletes the verifier first) | M | — |
| TD-0525 | P2 | Fix-now | venv cryptography 48.0.1, index latest 50.0.2; `services/requirements.txt:74 cryptography>=42.0` | `services/requirements.txt` (+ lock) | Pin/upgrade, full PG suite + vault tests | M | — |
| TD-0526 | P3 | Fix-now | `devices/pairings.py:74 issue()` has no per-user open-pairing cap | `services/runtime/devices/pairings.py`, `routes_devices.py`, test | Count `issued` per user, refuse above a documented settings constant | S | — |
| TD-0527 | P3 | Fix-now | `routes_device_recordings.py:97` `target_url: str | None` no scheme check; `routes_recording.py` same | `services/api/_recording_shared.py`, `routes_device_recordings.py`, `routes_recording.py` | One shared http(s)-only validated type used by both writers | S | — |
| TD-0528 | P3 | Fix-now | `devices/jobs.py` now 500/500 (worse), `registry.py` 486/500 | `services/runtime/devices/jobs.py` → `jobs_read.py`/`jobs_write.py` + callers | Split read/write | M | — |
| TD-0529 | P3 | Fix-now | `services/edge-gateway/src/channel.rs` now 1160 LOC (was 868) | `channel.rs`, new `channel_pump.rs` | Move pump/handle_frame out | M | — |
| TD-0530 | P3 | Fix-now | `WorkerPanels.tsx:69`, `Workflows.tsx:24`, `Workforce.tsx:179` still say "Tạo quy trình"; nav label is "Dạy việc" (`lib/nav.ts:25`) | those 3 files + user guides VN/EN | Read the label from `NAV_ITEMS` instead of literal copy | S | — |
| TD-0531 | P3 | Fix-now | `components/teach/TeachChatPanel.tsx` transcript `<ul>` has no `role="log"`/aria-live (only toolNote/pending question do) | `TeachChatPanel.tsx`, its test | `role="log"` + polite announcement when a turn completes | S | — |
| TD-0532 | P3 | Fix-now | `components/workforce/WorkerMembers.tsx:143` `onClick={() => revoke.mutate(member)}` — no confirm | `WorkerMembers.tsx`, test | Design-system confirm dialog before revoke | S | — |
| TD-0533 | P3 | Fix-now | `components/wizard/ownerCandidates.ts:33 listWorkers({limit: 200})` silent cut | `ownerCandidates.ts` + owner picker | Search box (server query) + visible "truncated" note when `has_more` | M | — |
| TD-0534 | P3 | Fix-now | `lib/teachApi.ts:190 trial_status?` declared; no reader in `components/teach/` (grep only hits a test comment) | `teachReducerHydrate.ts`, `teachReducer.ts`, test | Read `trial_status.latest` in HYDRATE through the fail-closed allow-list | S | — |
| TD-0535 | P3 | Fix-now | `App.tsx:66 /workflows/:id/run` and `:78 /workflows/new/:sessionId` both match `/workflows/new/run`; `lib/sessionId.ts:9` accepts `run` | `lib/sessionId.ts`, `sessionId.test.ts` | Reject reserved route segments (`run`, `detail`, `new`, `drafts`) in `isValidSessionId` | S | — |
| TD-0536 | P2 | Done | `pages/TeamCreate.tsx:18-26` — no `isNew`/`WizardEntry`/`WizardFlow` branch left; `TeamCreate.routing.test.tsx:4` pins the real App.tsx table; vitest 7/7 pass | — | — | — | — |

## Counts

| Verdict | Count |
|---|---|
| Done | 5 (TD-0462, 0476, 0485, 0489, 0536) |
| Obsolete | 0 |
| Fix-now | 52 |
| External | 5 (TD-0461, 0463, 0474, 0475, 0484) |
| **Total** | **62** |

**P1 Fix-now:** TD-0473 (seed `__unattributed__` worker by migration, then switch the constant) — size M.

Notes for the orchestrator
- TD-0480 (T-12) and TD-0516 (T-43) are Fix-now L but sit inside planned features; defer if "no new features" applies.
- TD-0470 and TD-0500 overlap (the same 2 intake tests); fix once.
- TD-0472 + TD-0496 are one change; TD-0479 before TD-0524 shrinks the upgrade.
- Several size debts grew since logged (jobs.py 473→500, channel.rs 868→1160, cowork jobs.rs 1222→1470).
