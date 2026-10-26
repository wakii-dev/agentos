# digital-worker-factory — senior review (rules §8.8), Pass 2

> Owner KhoiPD@fpt.com · 2026-10-25 · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` @ `762156cd` vs `origin/ci` (merge-base `7093f7d0`, 31 commits, 878 files) · **not committed** · no kind run (another agent holds it).
> Specs read: `digital-worker-factory.html`, `mcp-enabler.html`, `capability-registry-orchestrator.html`; handoffs wave-l-*, stage-3*, x1, mcp-requirements. Review split across 4 read-only reviewer sub-agents (gate/loader, generator/lint/mock, GOV2/H2/H7, API/UI/triggers/intent). X1 was reviewed directly. Every finding was re-checked in code before it was patched.

## Verdict

**0 open P0–P1.** 1 P0 and 10 P1 were patched, along with 3 P2. Each patch has a test that goes red when the patch is reverted; every revert was run. 20 P2/P3 are ledgered as TD-2035..TD-2054, plus 2 test-debt rows (TD-2055/2056).

**Not ready to ship yet.**
- Kind E2E (lane factory + golden) has not been re-run since these patches.
- The **B decision TD-2035** is open: an L2 notification that carries PII has no approval step.
- **T-90** is still ⬜.

## Scope (spec §Tasks; ✅ = code + wired + tested + usable)

| Task | Status | Evidence / gap |
|---|---|---|
| T-0a, T-0b, T-1 | ✅ | Stage 0A suites green; `test_workforce_seed_pack.py` green |
| T-0c, T-2, T-3, T-4, T-5, T-6, T-7 | ✅ | Stage 0B/0C suites green; ticket poll gained the full-page rule (below) |
| T-8 | ✅ (stage) | lane factory green in E2E-1/2; **not re-run after this pass** |
| T-10..T-13 (AMS pilot) | 🟡 | packs + golden green offline; kind E2E-3 handoff; real tickets OQ-6 |
| T-14, T-22 | 🟡 | RAI/DPIA signed; CI load (D) open |
| T-20, T-21 | 🟡 | synthetic rules/OCR golden green; real data pending |
| T-30, T-32, T-33 | ✅ | published, golden + lint green |
| T-31 | 🟡 | 2 published, 6 tested with reasons (external MCPs) |
| T-40 | 🟡 | H5/H7/H8 partly published; H1/WF-HR-06 waiting on HR data |
| T-41 (H2) | 🟡 | `tested`; this pass closed two R-16 gaps (below); waiting on HR data |
| T-42 | ⬜ | separate spec |
| T-90 | ⬜ | this review = the §8 step; kind E2E + scan + B test + commit remain |
| X1 (OQ-E3-1) | ✅ | rule in `mcp_credentials_shared.may_act_in_tenant`; routes 404 otherwise; API↔UI matches; 8 tests green |

## Findings and fixes

| Sev | Where | Finding | Fix (test red on revert) |
|---|---|---|---|
| **P0** | `services/runtime/tools/mcp_gate.py` `assert_mcp_gate` | R-9: any approval with a guard counted as the gate. A guard that is cleanly false auto-approves the barrier (decided by `system`, `specs/guard.barrier_skip`) while an unguarded L3 write still runs. | `_enforces`: an approval counts only when its guard is `True` or equals the write's own guard. All 6 conditional approvals in the shipped packs pass this rule. `test_mcp_gate.py::test_a_false_guard_on_the_only_gating_approval_is_refused`, `…author_guard_the_write_does_not_share…` |
| P1 | same | An approval with `amount_expr` is auto-approved by the governance policy below a threshold, yet it counted as the gate. | Excluded from `_enforces`. `…policy_may_auto_approve…` |
| P1 | same | An `mcp_call` / `edge_dispatch` inside `on_approve` / `on_reject` was invisible to levels, the gate and the credential readiness check. `on_reject` runs after a human said no. | `_assert_no_hidden_governed_calls`. `…hidden_in_an_approval_branch…` (2 cases) |
| P1 | `activities/mcp_call.py:227`, `workflow.py:1712` | An authored `inputs.tenant_id` won over the run's chain, and an authored `_tenant_id` won over the engine stamp, so the call reached another tenant's server and credential. | The gate refuses `RESERVED_CALL_INPUTS` on governed steps. The activity takes the run's tenant and refuses a different one. `…authored_platform_key…` (6), `test_mcp_call_activity.py::…naming_another_tenant…` |
| P1 | `services/api/routes_runs.py` | R-13: `POST /runs` was the only run door without the owner-credential readiness gate. | `_run_start_service.assert_credentials_ready` refuses with 409 `RESOURCE_CONFLICT` before any run row exists. `test_start_run_session_required.py::test_owner_credential_not_ready…` |
| P1 | `workforce_seed/pack_tools.py`, `tools/mcp_mock/fixtures/tool-87333.json`, `scripts/_pack_lint_context.py` | R-11: only the lint knew the person-only servers, and only by matching a phrase in the catalog text. A pack seeded without lint (api boot) installed tool-87333's L4 writes. | Structured flag `"human_only": true` in the contract; `tool_index` refuses the server; lint reads the same flag. `test_dwf_lib2_loader_servers.py::test_a_person_only_server…` |
| P1 | `operations/extract.py` + `ai/job_analyzer.apply_redaction` | R-15: the default policy skipped redaction of uploaded documents ("UI disclaimer"), so CV and birth-certificate text reached the model raw. | A run that declares personal data forces the strict branch (`force_strict`). The strict branch now registers the analyzer policy itself: it had never been registered on the worker path, so every strict tenant's extraction failed closed. `test_structured_field_extraction.py::test_a_run_declaring_personal_data…` and `test_s1c_data_pilot::test_w1_01…` |
| P1 | `specs/run_skill_spec_exec.py:276` | GOV2: a correction re-run (`persist=False`, `resolution_backend`) got no store, so no data classes were bound and every LLM call skipped the tier check. | Always pass the store. `test_gov2_llm_guard.py::test_a_correction_rerun…` |
| P1 | `runtime/data_classes.py` | 8 classes declared in Stage 3 packs were unclassified, so `test_every_class_the_shipped_packs_declare_is_classified` was **red on HEAD**. Unclassified classes fail closed as personal, which also sets retention. | Classified (reviewed): `labor_contract` sensitive; `group_membership` and `supplier_account` personal; `hr_ticket_metadata`, `headcount_aggregate`, `org_unit`, `shop_master_data`, `purchase_order` business. |
| P1 | `library-hr.json` `group_pass_rate` | R-16: a single measured group (or no group of enough sample) read as impact 1.0, meaning "no disparity", and the shortlist was produced unmeasured. A candidate with no monitoring group was not flagged. | `group_pass_rate@1.2.0` (library-hr 1.4.0) adds `groups_enough` plus checks `khong_du_nhom` and `chua_gan_nhom`. H2 regenerated through the generator; trial case and golden expectations updated (only the new column and the new reason text). `test_wl_hr_library_defs.py::test_a_single_measured_group…`, `…without_a_monitoring_group…` |
| P1 | `scripts/_pack_lint_sensitive.py` | R-16: a sensitive attribute renamed upstream of the scorer (`{"field":"gioi_tinh","as":"c7"}`) passed the lint. | Lint now scans every step feeding the scorer (`depends_on` ancestors). The measurement step after the scorer may name the monitoring group. `test_wl_gen.py::test_a_sensitive_attribute_aliased_upstream…` |
| P1 | `triggers/ticket_poll.py` | R-6c: when an `updated_since` tool returned its newest `top_k` tickets (order unknown), the watermark jumped past the tickets it did not return, and they were lost. | A full page in unknown order holds the watermark; the audit records `saturated`. JQL is ordered oldest-first, so it still advances. `test_dwf_trigger_ticket_poll.py::test_a_full_page_in_an_unknown_order…` |
| P1 | `activities/handoff.py` | R-12: `_*` keys in the handoff step's inputs skipped the input contract and were spread into the child run, which trusts `_run_chain` / `_session_worker_map`. | Stripped before stamping. `test_dwf_handoff.py::test_platform_keys…` |
| P2 | `workforce_seed/writers.py` | A re-seed (every api boot with demo packs) set `enabled = TRUE` on servers and v1 tools, undoing an admin's kill switch. A v1 tool without `effects` was stored as `read` while the gate proved it as a write. | Keep `enabled`; default `write`. `test_dwf_lib2_loader_servers.py` (2 tests) |
| P2 | `triggers/targets.py:117` | A target with no tenant passed the tenant check (`'' == ''`). | Refused. `…test_a_tenantless_target…` |
| P2/P3 | — | Ledgered: TD-2035..TD-2054 (L2 notification with PII but no approval — **needs a B decision**; lint `anyOf`, R-10 level of L3 reads, R-21 placeholder hash, per-case data in the generator config, pinned vs live definition at the run doors, retention caps, leak in the strict-error text, `dataset_kind` default, H7 upload filter, R-16 publish hook, admin republish tenant, keyless ticket, pack-table 409, intent margin, OpenAPI gaps, JQL time zone, polish). TD-2055 (3 tests red on HEAD), TD-2056 (order-dependent flake). | — |

### Must-answer (§8.2.5)
- **(a) Symptom patches:** none added. The patches sit at the generic tier: the one gate, the one activity, the one door helper, the one loader index and the definition library. No case-specific `if`.
- **(b) Drift:** none traced in this pass. Data that resembles per-case routing in the generator config is ledgered (TD-2039).
- **(c) Unconfirmed symbols:** every symbol used was grep- or run-confirmed. The R-3 grep finds 1 hit, a comment only (`loader.py:245`, TD-2054).
- **(d) Template / canonical path:** new code reuses `assert_mcp_gate`, `assert_run_ready`, `tool_index`, `apply_redaction`, `run_scope` and library semver. Nothing bypasses them.

## Boundaries (both sides read)

| Contract | A | B | Match |
|---|---|---|---|
| X1 API ↔ UI | `GET /mcp/credentials` `tenant_id`/`tenants`; worker `instances[{worker_id,tenant_id}]`; `?tenant=` / body `tenant` | `lib/mcpCredentialsApi.ts` `MyCredentials`, `WorkerReadiness`, `foreignTenant` | ✓ |
| pack ↔ loader | `mcp_servers[].server_key/allow_tools` | `pack_tools.tool_index` (+ `human_only` now) | ✓ |
| generator ↔ lint | drafts + finished packs | `pack_lint` 55/55 OK, `--check` rc 0 | ✓ |
| catalog ↔ mock ↔ gateway | fixture effects/level/annotations | `dwf_catalog` (pinned by `test_mcp_mock_catalog.py`) | ✓; argument combinators ✗ (TD-2036) |
| effective level (R-10) | lint: catalog writes | runtime `derived_level`: every call | ✗ for L3 reads (TD-2037) |
| binding ↔ definition | `skill_owner_secret` usages | `assert_run_ready` at chat/schedule/ticket/handoff/**POST /runs** | ✓ (pinned vs live: TD-2040) |
| approval ↔ engine | gate `_enforces` | `barrier_skip` / policy auto-approve | ✓ now |
| library ↔ trial case ↔ golden | `group_pass_rate@1.2.0` outputs | `trials/library-hr.json`, `wf_hr_04.jsonl` | ✓ |

## Freshness

No dependency file changed on the branch (`git diff --stat` of requirements, package.json, pyproject and lock files is empty). Versions checked with `pip index versions` and `npm view`:

| Dep | Used | Latest | Note |
|---|---|---|---|
| psycopg | 3.3.6 | 3.3.6 | ✓ |
| jsonschema | 4.26.0 | 4.26.0 | ✓ |
| pydantic | 2.14.1 | 2.14.1 | ✓ |
| fastapi | 0.115.2 | 0.162.0 | outdated, pre-existing; not touched |
| temporalio | 1.30.0 | 1.34.0 | outdated, pre-existing |
| pandas | 2.3.3 | 3.1.0 | major behind, pre-existing |
| react | ^19.3.1 | 19.3.1 | ✓ |
| @tanstack/react-query | ^5.104.5 | 5.104.5 | ✓ |
| vite / react-router-dom | ^7.1 / ^6.28 | 8.3.5 / 7.18.4 | majors behind, pre-existing |

## Tests (PG :5434, `-n 0`, mutex)

- **Factory suites:** `test_wl_* test_dwf_* test_s1* test_s2* test_s3* test_mcp_mock* test_x1_* test_mcp_requirements_doc.py` plus the touched neighbours (`test_mcp_gate`, `test_mcp_call_activity`, `test_start_run_session_required`, `test_gov2_*`, `test_structured_field_extraction`, `test_extraction_validation_grounding`, `test_workforce_seed_pack`).
  - First run: 2105 passed, 1 failed (`s1c_data_pilot`, the unregistered strict policy). Fixed.
  - Final run: 2106 passed, 1 skipped, 0 failed.
- **Neighbour batch** (225 files that touch the gate, publish, redaction, handoff, triggers or data classes): 4381 passed, 6 failed.
  - 3 of the failures are **red on HEAD** in a detached worktree (TD-2055).
  - The other 3 (`test_process_ir_clarify`) pass when run alone, so they are order-dependent (TD-2056).
  - The branch adds no net-new failure.
- **Red-on-revert:** run for every patch. Each new test fails against the HEAD version of its file.
- **Generator:** `scripts/pack_from_template.py --check` with both templates: rc 0. `pack_lint` on `packs/*.json`: 55/55 OK, rc 0.
- **Ruff** on every changed `.py`: clean. The size budget holds (`job_analyzer.py` 500, `_run_start_service.py` 499, `routes_runs.py` 398).
- **FE:** untouched in this pass.

**Final factory-suite run after all patches: 2106 passed, 1 skipped, 0 failed (346.8 s).**

## Files changed in this pass

- **Code:**
  - `services/runtime/tools/{mcp_gate.py, mcp_credential_gate.py}`
  - `services/runtime/activities/{mcp_call.py, handoff.py}`
  - `services/api/{routes_runs.py, _run_start_service.py}`
  - `services/runtime/workforce_seed/{pack_tools.py, writers.py}`
  - `services/runtime/{data_classes.py, operations/extract.py, ai/job_analyzer.py, specs/run_skill_spec_exec.py}`
  - `services/runtime/triggers/{ticket_poll.py, targets.py}`
  - `scripts/{_pack_lint_context.py, _pack_lint_sensitive.py}`
- **Data:**
  - `tools/mcp_mock/fixtures/tool-87333.json`
  - `packs/library-hr.json`
  - `packs/trials/library-hr.json`
  - `packs/authoring/hr-h2-candidate-screening.json`
  - regenerated: `packs/drafts/hr-h2-candidate-screening.json`, `packs/hr-h2-candidate-screening.json`, `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md`
  - `services/tests/fixtures/workflow_golden/wf_hr_04.jsonl`
- **Tests:**
  - `test_mcp_gate.py`
  - `test_mcp_call_activity.py`
  - `test_start_run_session_required.py`
  - `test_dwf_lib2_loader_servers.py`
  - `test_structured_field_extraction.py`
  - `test_extraction_validation_grounding.py` (stub signature only)
  - `test_gov2_llm_guard.py`
  - `test_wl_hr_library_defs.py`
  - `test_wl_gen.py`
  - `test_dwf_trigger_ticket_poll.py`
  - `test_dwf_debt_triggers.py`
  - `test_dwf_handoff.py`
- **Docs:**
  - spec Reviewer Log Pass 2
  - `docs/techdebt/TECHDEBT.md` TD-2035..TD-2056
  - `docs/project/tracker.md` (log line)
  - this file
- **Not mine, left untouched:** the untracked `docs/_handoff/digital-worker-team-test-guide.md` and `docs/guide/digital-worker-team-test-guide.html`.

## Next (orchestrator / B)

1. B decides TD-2035: should an L2 notification that carries PII require an approval?
2. Re-run kind lane factory + golden (T-8/T-90) after `deploy-fast`. The gate is stricter now: Dạy việc or PUT definitions with a conditional-only approval in front of a write are refused at build or publish time.
3. Secret scan, then B tests, then commit.
