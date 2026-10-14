# PG-only Harness — Follow-up backlog (deferred from MR #259)

> MR #259 (`fix/test-harness-pg-only` → `ci`) is **PG-only complete**: SQLite deleted, every test lane
> PG-backed, full backend suite **5422 passed / 0 failed / 62 skipped** on real PostgreSQL, Stage 5 E2E
> green (smoke 26/26, comprehensive 820). The items below were **deliberately deferred** to keep #259
> focused (PG-only migration + the 4 prod bugs it surfaced). Open a follow-up MR off `ci` for these.

## Stage 4 deep-pass P2 (from the deepscan — latent, NOT PG-specific)

| # | Item | Why deferred | Priority |
|---|------|--------------|----------|
| 1 | **`db_bulk_insert` silent partial-write** — a bulk insert can partially fail and not surface the dropped rows | Same silent-data-loss class as the golden_e2e regression (data-integrity); **highest priority** of the P2 set | **P2-high** |
| 2 | **Dual-engine resolver duplication** — `services/runtime/workflow.py` (~1990) ↔ `services/runtime/executor.py` (~38) resolve specs via parallel code paths | Drift risk between dev/Temporal engines; refactor to one resolver | P2 |
| 3 | **Contract drift** — `Approval.id` shape + `/uploads` `upload_id` field naming between producer/consumer | Boundary-shape cleanup; no current test failure | P2 |
| 4 | **Dead UAT-stub / `assert True` tests** — placeholder tests that always pass | False-confidence; delete or implement | P3 |
| 5 | **openapi-typescript drift-check** — CI gate that the generated TS client matches the OpenAPI schema | New CI guard; nice-to-have | P3 |

## Senior-review follow-ups (flagged during MR #259 review, non-blocking)

| # | Item | Detail | Priority |
|---|------|--------|----------|
| 6 | **Blocked invocations left `status='running'`** | After the `_invoke_locked` / `gate_step` invocation-before-policy reorder, a policy-blocked/denied risky invocation records an `agent_invocations` row that is never transitioned to a terminal status (gate returns before `_record_invocation_finish`). **Non-breaking** (cache re-check keys on `status='succeeded'`; no stuck-running reaper; audit/display fidelity only). Mark blocked invocations terminal. | P2 |
| 7 | **`governance_agent.py` legacy `escalate`** | The legacy file-PolicyEngine `_persist_legacy_decision` binds `effect` raw (can be `escalate`) → PG `chk_policy_decisions_effect` rejects it, swallowed by `except → warning` (silent drop). Out of #259 scope (not in its diff). Apply the same `escalate→require_human` normalization used in `activities.governance` + `runtime._persist_policy_decision`. | P3 |

## Tech-debt observations (from #259)

- **`services/runtime/agents/runtime.py` is 601 LOC (>500 guardrail)** — pre-existing; split into invoke / gate / persistence modules.
- **Test-suite wall-clock ≈ 15 min** (per-test PG clone). A safer speedup than the reverted skip-boot-migrate flag: TRUNCATE transactional tables between tests (preserve the migrated+seeded template) or make the clone lazy (only for tests that touch the DB). The reverted `AGENTOPS_SKIP_BOOT_MIGRATE` approach broke 25 seed-dependent tests — do NOT reuse it.
- **`run_retrieval_eval.py`** (manual eval script) writes `eval_{domain}` rows to the real DB with no cleanup — fine for a manual tool, add cleanup if it ever runs in CI.

## Recurring hazard noted during #259
A sub-agent run **resurrected the deleted SQLite shims** (`services/tests/pg_like_adapter.py`, `services/tests/test_store_fixture.py`) as untracked files twice. They are unused (nothing imports them). If they reappear, `rm` them — the PG-only harness must never carry a SQLite shim.
