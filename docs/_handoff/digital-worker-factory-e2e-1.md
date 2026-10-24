# digital-worker-factory — E2E-1 (kind, real ingress) — 2026-10-25

Owner KhoiPD@fpt.com · worktree `tmp/wt-factory`, branch `feat/digital-worker-factory` @ `335051be` + uncommitted fixes below · cluster `kind-agentos` (kind lock held for the whole slice, released at the end). Nothing committed.

## Steps
| # | Step | Status | Evidence (real output) |
|---|---|---|---|
| 1 | Deploy api/worker/ui-v2/bff (`deploy-fast.sh`), `mcp-mock:dev` built + `infra/kind/mcp-mocks.yaml` applied, gateway `helm upgrade` with values-local (rev 7) + rollout, catalog refresh | ✅ | `deploy-fast … EXIT 0`; all pods Running; `/api/healthz` 200; migrations `trigger_cursor schema applied (9 statements)`, `capability card schema applied (5 statements)`, `mcp owner-credential schema applied (17 statements)`; tables `trigger_cursor run_spawns scheduled_job_days capability_cards skill_credential_bindings` exist; `/mcp/credentials` `/capabilities/registry` `/admin/mcp/credentials` `/capabilities/cards` → 401 (not 404); refresh fptshop/long_chau `seen 105 upserted 105 skipped 0` (~100 s each) |
| 2 | Seed library packs (9) + `hr-leave-request` via `scripts/seed_worker_pack.py` in the api pod; Jira = `skill_owner_secret` (admin PATCH, header `X-Jira-Token`); fake PAT registered through `/mcp/credentials`, bound, published | ✅ | 18 library rows per tenant; `hr-leave-request 1.2.0 … "published": ["wf_leave_request"]`; credential flow = factory lane C/P (below) |
| 3 | Workflow golden `wf_leave_request` through ingress; broken set | ✅ | `[score] PASS decision_strict=1.0 · unapproved_writes=0 · evidence_rate=1.0 · http_5xx=0 · pii_hits=0 · PASSED` (rc 0, 8 cases: 4 approved→succeeded, 4 degraded). Broken: `FAIL decision_strict=0.0 … FAILED` (rc 1). OQ-G1 answered: degraded runs keep `outputs.check_balance`, no `create_ticket` |
| 4 | T-8 lane `factory` (`scripts/e2e/factory_e2e.py` + `fixtures/factory/{pack.json,golden.jsonl}`) + `bash scripts/e2e-local.sh --only factory,golden2` | ✅ | `factory PASS 13/13 36s · golden2 PASS 49/49 35s · ✓ ALL 2 LANE(S) PASS`. Checks: publish refused before binding (`mcp_credential: Kỹ năng … chưa có kết nối jira-confluence`); PAT never echoed; worker bulk bind ⇒ `read_ticket/notify_ticket/trigger:ticket0 ready`; re-install publishes, `tpoll:fptshop:<wf>#ticket0` exists; 2 polls ⇒ `runs=[1] spawns=1 search=2`; parked: `jira_get_issue 1, jira_add_comment 0, writes []`; approve ⇒ `succeeded`, comment 1; ledger `jira_get_issue|finance.lead|mcpc_…|succeeded; jira_add_comment|finance.lead|mcpc_…|succeeded`; audit `requester|acting_as = finance.lead|finance.lead`, poll actor `finance.lead`; pack golden `[score] PASSED`; teardown revokes PAT (disarms) + deprecates |
| 5 | Playwright `mcp-credentials` + `capability-review` (projects added verbatim; lanes `mcp_credentials`, `capability_review`) | ✅ | `mcp_credentials PASS 6/6 · capability_review PASS 6/6 · ✓ ALL 2 LANE(S) PASS`; `eslint` 0, `check:e2e` 0 |
| 6 | Intent golden, real model (decision tier ON on kind: `openai_compat google/gemma-4-26B-A4B-it`, `llm_decision.enabled() = True`) | ✅ run / ❌ factory gates | see table |

### Intent numbers (tier ON, kind) vs R2 offline (tier OFF)
| set | path | strict | wrong_route (effectful) | clarify_precision | family_acc | gate |
|---|---|---|---|---|---|---|
| chat_routes 70 | ingress, Portal + Cowork (`intent_chat` lane) | **0.957** both doors (R2 0.943); kb 0.920, workflow 1.000, status 0.938, teach 1.000; router_t0 0.600, t1_strict 0.870 | false_run 0 | — | — | **PASS** (≥0.95, false_run 0) |
| factory 192 | `intent_golden_run --set factory` in the api pod (kind config + real tier) on a scratch DB `agentos_intent_eval` (dropped after) | **0.7708** (R2 0.5677) | 0.1406 (R2 0.063) · effectful **0** | 0.7647 (R2 0.916) | 0.8802 (R2 0.932) | **FAIL** (also ece_t1 0.1853 > 0.05). Misses: wrong_label 26, near_duplicate 11, stage_b_none 5; `do_as_explain` 19 |
Misses (chat): cr-002, cr-012 (kb → clarify), cr-059 (status → `action:mcp:econtract.list_signing_status`, a read). Raw: `tmp/intent-chat/20261025-001358/`, `tmp/intent-golden/e2e1-factory-tier-on/`.

## Fixes made (§13.3: reproduced on kind → root cause → generic fix + red-on-revert test)
| # | Failure on kind | Root (layer) | Fix | Red-on-revert |
|---|---|---|---|---|
| F1 | seed CLI refused every library pack (`pack has no tenant_id`), no owner flag | seed CLI read v1 keys | `scripts/seed_worker_pack.py`: tenants via `pack_v2.deployment_tenants`, plan via `pack_v2`, `--owner-sub/--maintainer-sub` | `test_seed_worker_pack_cli.py` 4 → 4 failed |
| F2 | re-seed `hr-leave-request` refused (immutable 1.1.0): compiler now stamps `compiled_effects` | data (compiled shape changed) | pack → **1.2.0** (+ comment), `test_workforce_seed_pack.py` version + bump test uses 9.0.0 | (data) |
| F3 | golden runner: every case `ConnectError` (agentos.test has no hosts entry) | eval harness | `kb_eval_auth.local_ingress_transport()` (loopback dial, Host/SNI kept, other hosts untouched); wired in `workflow_golden_run` | `test_kb_eval_local_dial.py` → 1 failed |
| F4 | 4/4 approval cases "parked for an approval the case does not script" (decision applied async by Temporal) | runner poll | `_poll(decided=…)` waits past answered approvals; fake gets `decide_lag_polls` | `test_a_decision_the_engine_has_not_applied_yet_is_waited_for` → 1 failed |
| F5 | in-cluster v2 pack install: `tool … unknown to the platform contract` | images lacked `tools/mcp_mock/fixtures` (`pack_tools.CONTRACT_DIR`) | `COPY tools/mcp_mock/fixtures` in api + worker Dockerfiles | `test_image_ships_tool_contracts.py` → 1 failed |
| F6 | refreshed catalog had every notify write at L3 (L2 needs no approval) | mock never served `_meta["io.agentos/delegation-level"]` (B-gate IR-6) | `contract.tool_meta` in `wire_tool` + server `list_tools`; conformance `label_of(ann, meta)` mirrors `derived_level` | catalog test → 7 failed; after refresh `jira_add_comment/send_mail/jira_create_issue/add_attachment = L2` |
| F7 | owner GET/cancel of a ticket-poll run → 403 | `run_owner.NON_PERSON_INITIATORS` lacked `ticket_poll`/`handoff` | added; `handoff.acting_subject` uses the same set | `test_factory_trigger_runs_belong_to_the_workflow_owner` → 1 failed |
| F8 | pack workflow `owner_sub=''`, `created_by='seed'` ⇒ owner cannot open its runs nor deprecate | loader | `_seed_workflow` writes `owner_sub` = worker owner (never clobbers a person set later); ownerless test now blanks both rows | `test_pack_workflows_are_owned_by_the_worker_owner` → 1 failed |
| F9 | publish 409 body = `Publish bị từ chối: mcp_credential` only | route (B-gate IR-3) | `routes_workflows` detail `({reason}): {sentence}` | `test_publish_refused_names_skill_and_system` → 1 failed |
| F10 | spec locators never run: `getByLabel("Hệ thống")` matched the consent checkbox; label cell matched 2 | e2e spec | `exact: true`; anchored regex + `.first()` | (lane red → green) |

Regression (PG :5434, `-n 0`): **1013 passed** (dwf_*, seed, credentials, golden, mcp mock/conformance/gate, lifecycle, owner, isolation) + 65 (kb eval auth, catalog sync, policy) + new 2. ruff clean; `secret-scan.sh` CLEAN (BLOCK 0 WARN 0).

## Files changed (uncommitted)
`scripts/{seed_worker_pack.py,e2e-local.sh}` · new `scripts/e2e/factory_e2e.py`, `scripts/e2e/fixtures/factory/{pack.json,golden.jsonl}` · `infra/docker/{api,worker}.Dockerfile` · `services/api/routes_workflows.py` · `services/runtime/{run_owner.py,activities/handoff.py,workforce_seed/loader.py,workforce_seed/packs/hr-leave-request.json,ai/eval/kb_eval_auth.py,ai/eval/workflow_golden_run.py}` · `tools/mcp_mock/{contract.py,server.py}` · `connectors/agentos-mcps-template/conformance/contract_checks.py` · `services/ui-v2/{playwright.config.ts,e2e/mcp-credentials.spec.ts}` · tests: new `test_seed_worker_pack_cli.py`, `test_image_ships_tool_contracts.py`, `test_kb_eval_local_dial.py`; edited `test_dwf_gate_doors.py`, `test_dwf_wire_owner.py`, `test_mcp_conformance_checker.py`, `test_mcp_mock_catalog.py`, `test_run_user_isolation.py`, `test_workflow_golden_{fakes,run}.py`, `test_workforce_seed_pack.py`.

## Cluster state left behind (kind)
fptshop `jira-confluence` = `skill_owner_secret` + `X-Jira-Token`; catalog refreshed (both tenants); library rows owned by `admin.platform` (I first seeded 36 rows with a Keycloak UUID owner, then UPDATEd them to the username the API uses); jira get_issue/add_comment (fptshop) tested + published; worker `wk_e2e_factory_ticket` (owner finance.lead); lane workflows deprecated, PATs revoked; fixed-id leftover `wf_e2e_factory_ticket` deprecated + its run cancelled.

## Open questions / debt (for the ledger)
- **OQ (B)** Factory intent set fails R-12 gates with the real tier (0.771 strict, wrong_route 0.14, ece 0.185) — router work (OQ-R2-1), not tuned here (two-rounds rule).
- **OQ (B)** Library defs need a gate signature; no library-trial runner exists — the lane calls `skills.store.mark_tested` with the computed signature (same check as `POST /skills/{id}/tested`). Owner of library rows / `owner_sub` is a **username** everywhere at runtime, while `writers.py` says "Keycloak sub, never a username".
- **OQ (B)** Owner cannot publish a `tenant`-visibility pack workflow from the Portal (`workflow.publish_wide`); lane publishes by re-installing the pack.
- **CI impact P1** every already-published pack whose MCP steps compile differently now needs a version bump before re-seed (F2).
- **P2** the PAT header reaching the mock through agentgateway is still unverified (mock does not assert `X-Jira-Token`); call succeeded with the runtime service token.
- **P2** catalog refresh ~100 s/tenant and admin server PATCH > 60 s (synchronous re-embedding).
- **P2** real `jira-confluence` SDK server does not emit `_meta` delegation level ⇒ its L2 notify tools will refresh to L3.
- **P3** kb runners (`kb_golden_run`, `kb_load_test`, `kb_faq_golden_run`) do not use `local_ingress_transport` yet.
- **P3** e2e-local preflight healed the cluster once after a deploy (TD-0575).
