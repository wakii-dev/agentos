# digital-worker-factory — W3 slice W3-debt (TD-1956…TD-1961 + generator text) — 2026-10-24

> Worktree `tmp/wt-factory-w3`, branch `feat/digital-worker-factory-w3` @ `335051be`. Nothing committed.
> Harness: **Validation** (contract trial → `mark_tested`; distinct descriptions fail-loud at build) ·
> **Observability** (poll calls in `tool_invocations`) · **Orchestration/Governance** (dev handoff parity,
> deprecate/archive disarm pack triggers).

## Files
| File | Change |
|---|---|
| `services/runtime/skills/contract_trial.py` (**new**, 235) | Production contract trial (moved out of the test support): `contract_trial`, `rule_trial`, `trial`, `bind_usage`, `decide`, `example_value`, `trial_library_pack(store, pack, *, tenants, maintainer_sub, mock, record=True)`. Raises `ContractTrialError` (no `assert`). Trials EVERY entry before recording any verdict. |
| `services/runtime/skills/maintainer_cli.py` (**new**, 90) | `python -m services.runtime.skills.maintainer_cli trial --pack <library> --maintainer-sub <sub> [--tenant T] [--dry-run]`. Exit 0 ok · 1 config/DB/refused (owner, signature) · 2 invalid pack / trial failed. Dry-run opens no DB. Runs from a repo checkout (`tools/mcp_mock` fixtures). |
| `scripts/seed_worker_pack.py` | `--owner-sub` / `--maintainer-sub` (library packs); tenants via `pack_v2.deployment_tenants` (override → deployment → tenant_id); plan printer generic over library / worker v1+v2 (`pack_workflows`). A library pack with no subject, or a subject on a worker pack ⇒ exit 2 before any DB. |
| `services/runtime/triggers/ticket_poll.py` | `_search` claims a `tool_invocations` row BEFORE the hub call and closes it (succeeded + identity + latency, or failed + reason, committed before the raise) through `activities.mcp_call._claim_or_reuse/_finish/_redact`. New `poll_invocation_key(trigger_key)` = `trigger:<trigger_key>:<uuid hex>`. |
| `services/runtime/executor_handoff.py` (**new**, 67) + `executor.py` (+2 branch lines, comment trimmed; 619 = ceiling) | Dev executor runs `handoff`: `activities.handoff.start_handoff` (same decision body as Temporal) → child started detached on the same executor from the target's stored definition → `mark_dispatched`; result `{run_id, target_workflow, handoff: True}`. A refusal fails the step loud. |
| `services/api/_workflows_lifecycle_grace.py` (**new**, 81) | Split out of `_workflows_lifecycle_state.py` (499→444): `GRACE_DAYS`, `deprecated_at`, `grace_deadline`, `_grace_until`, `active_blockers` — re-exported by the state module (one import surface). TD-1961: `active_blockers` ignores `trg_` (pack-owned) schedule rows. |
| `services/api/_workflows_lifecycle_state.py` | Split (no behaviour change) + `deprecate_workflow` calls `arming.resync_triggers(store, [wf_id])` after the write (never raises; boot reconcile heals). |
| `scripts/_pack_from_template_source.py` / `_build.py` / `_config.json` | `description` config per template (sheet, key, `workflow_prefix`, `summary` columns, `details` `{column,label}`); `describe_workflow()`; `build_all` fails loud (`BuildError`) when two workflows share a description. AMS: summary = Sub use case + Từ khoá; details = Đầu vào, Kết quả. HR: summary = Nghiệp vụ + Đề xuất ứng dụng AI; details = Kết quả mong đợi; trigger text kept. No use-case row (WF-W1-*), or a summary equal to the name ⇒ name + the workflow's own steps. |
| `services/runtime/workforce_seed/packs/drafts/*.json` (15) + `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` | Regenerated; only `description` lines changed. |
| `services/tests/_dwf_library_support.py`, `test_dwf_library_defs.py` (minimal) | Support re-exports the production trial; `mark_tested_everywhere` goes through `trial_library_pack`; the drift test expects `ContractTrialError` (+ `match="delegation_level"`). |
| Tests (**new**) | `test_dwf_debt_library_cli.py` (7), `test_dwf_debt_triggers.py` (6), `test_dwf_debt_handoff_executor.py` (2), `test_dwf_debt_generator.py` (4) |
| `docs/techdebt/TECHDEBT.md` | TD-1956…TD-1961 → `Done (feat/digital-worker-factory-w3, <test>)` |

## Contracts / shapes
- `tool_invocations` poll row: `idempotency_key='trigger:<wf>#ticket<i>:<32 hex>'`, `tenant_id`, `run_id=NULL`, `step_id=<trigger_key>`, `server_key`, `tool_name`, `status running→succeeded|failed`, `request_redacted` (args), `response_redacted`, `principal_sub=<worker owner>`, `identity_kind/identity_sub/credential_id` from the hub identity, `latency_ms`, `error_reason`. A read is never collapsed into an earlier answer (unique per call).
- `trial_library_pack` → `[{skill_id, version, signature, tenants}]`; `mark_tested(actor_sub=maintainer, is_admin=False)` — only the row owner records.
- Dev handoff step result = Temporal shape `{run_id, target_workflow, handoff: True}`; child inputs = spawn inputs + `initiator='handoff'`, `run_id`.
- `active_blockers(...)["schedules"]` excludes `workflow_schedules.id` starting `arming.SCHEDULE_ROW_PREFIX` (`trg_`).

## Tests (real output)
- New + touched: `test_dwf_debt_*` 19 passed; `test_dwf_library_defs` + `test_dwf_debt_library_cli` → `52 passed in 16.05s`.
- Regression (dwf_* 33 files, skills_*, workforce_seed, workflow_lifecycle_*, executor*, ma3b/ma4, mre_risk, pre_action_audit, run_step_io_log, temporal_fail_loud, dataset_persist, intake_archive, mcp_mock_contract, mcp_call, mcp_gate) → **`906 passed, 9 skipped, 5 warnings in 118.49s`**.
- ruff clean on every changed `.py`; `secret-scan.sh` on new files → CLEAN; `legacy_name_gate.py` rc 0.

## Red-on-revert (one fix reverted at a time, then restored — `scratchpad/revert.sh`)
| Revert | Result |
|---|---|
| TD-1958 `ticket_poll.py` → HEAD | 2 failed (`…ledgered_under_a_trigger_scoped_key`, `…ledgered_as_failed`) |
| TD-1960 drop `resync_triggers` call | 1 failed (`test_deprecating_a_workflow_disarms_its_pack_triggers`) |
| TD-1961 drop `NOT starts_with(id, 'trg_')` | 1 failed (`test_a_pack_owned_schedule_does_not_block_the_archive`); the person-made schedule test still passes |
| TD-1959 drop the executor `handoff` branch | 1 failed (`test_the_dev_executor_runs_a_handoff_step`) |
| TD-1957 `seed_worker_pack.py` → HEAD | 3 failed (seed CLI tests) |
| TD-1956 remove `maintainer_cli.py` | 3 failed (trial tests) |
| generator (build/source/config → HEAD) | 3 failed (incl. `test_checked_in_drafts_match_a_fresh_run`, `describe_workflow` tests) |

## Generator / drafts
- Regenerated with both templates; `--check` → exit 0. 68 workflows: 68 distinct descriptions, 68 distinct description-derived intent examples (`intent.examples.workflow_example_texts`, first sentence), 0 "Tenant theo template".
- `pack_lint` over the 15 drafts, before → after: **873 → 873** (`todo 440, skill_ref 174, intent 136, golden 68, loader 28, mcp_tools 19, rai 8`) — unchanged (drafts keep their TODO markers by design).

## Versions
No new dependency. jsonschema / pandas / psycopg as pinned (`services/requirements.txt`); Context7 not used (no new library API) — `unverified` vs latest.

## Integration requests
- **W3-router (intent owner):** `services/tests/fixtures/intent_golden/factory_scenario.json` copied the old draft descriptions verbatim ("Tenant theo template…"). Refresh its `description` fields from the regenerated drafts and re-run the factory golden (the shared-sentence example is gone; expect the factory set to move). No test ties the fixture to the drafts, so nothing is red today.

## Open questions / new debt (for the ledger)
- P3: `test_mcp_mock_contract._example` duplicates `contract_trial.example_value` (test-local copy kept to avoid editing a file outside this slice) — point it at the production helper.
- P3: `ticket_poll._search` imports `_claim_or_reuse` / `_finish` / `_redact` (underscore names) from `activities.mcp_call`; promote them to a public ledger helper module when `mcp_call.py` is next touched.
- P3: the maintainer trial targets the MCP mock only; trialling against a registered real server waits on mcp-enabler OQ-1 (real metadata).
- P3: `executor.py` is exactly at its ratchet ceiling (619); the next branch there needs a split first.
