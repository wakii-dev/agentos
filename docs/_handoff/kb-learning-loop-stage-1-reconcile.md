# kb-learning-loop — stage 1 · reconcile (T-4 backend, R-4) — done

> Spec `docs/specs/kb-learning-loop.html` (approved 2026-10-29). Agent: reconcile. No commit.

## What it is

The 2026-10-29 one-off `kb_close_fake_conflicts.py` (101 closed, 61 restored on CI) is now
product code. Harness: Validation (same predicate as the gate) + Governance (dry-run, then a
`kb.admin` applies — HITL) + Observability (`kb_job_run` per plan/apply, `kb_gate_log`
`restored` per fact).

- **Classification** = `fact_normalize.rescan_conflicts`' exact sequence (test asserts
  `fake/real` equal). The re-scan's private helpers are called through public wrappers in
  the new module (`classify_open_conflicts`, `keyed_conflict_count`) — no logic duplicated,
  `fact_normalize.py` untouched.
- **Dry-run** (`plan`) runs the whole close+restore in a transaction that is rolled back;
  no journal line and no gate metric are written in dry-run. The report is stored in the
  EXISTING table `kb_job_run` (`job = 'kb_conflict_reconcile.plan'`, `detail` JSONB) — **no
  new migration, no registry line needed.**
- **Apply** (`apply`) only for the LATEST, non-stale plan; re-verifies each conflict of the
  plan (closed meanwhile ⇒ `conflict_not_open`, real now ⇒ `no_longer_fake`); per-conflict
  SAVEPOINT; keyed-conflict guard (restores that grow the registry-key detection are rolled
  back ⇒ `rolled_back_new_keyed_conflict`); conflict closed via `resolve_conflict(actor=<human>)`;
  restores journalled `log_gate(decision='restored', actor=<human>)`. Stored as
  `job = 'kb_conflict_reconcile.apply'`, `detail.plan_id`. Second apply of the same plan ⇒
  the first apply's report + `already_applied: true`. Per-tenant `pg_advisory_xact_lock`.
- **Trigger**: `rules_version()` = `<AGENTOS_KB_GATE_VERSION>+sha256(fact_conflict_rules.py,
  fact_normalize.py, attribute_registry.py, attribute_registry.fixture.json)[:12]` — a deploy
  that changes the predicate or the vocabulary changes it even if nobody bumps the env.
  New daily-job step `kb_lifecycle_conflict_reconcile` (last step of `kb-lifecycle-daily`)
  calls `scheduled_plan`: plans only when `rules_version` ≠ the latest plan's. It never applies.

## Files

| File | Change |
|---|---|
| `services/runtime/knowledge/fact_conflict_reconcile.py` | NEW (479 LOC ≤ 500) |
| `services/api/routes_kb_conflict_reconcile.py` | NEW (70 LOC ≤ 400) |
| `services/api/_v2_bootstrap.py` | +4: include the router (app.py is at its 500-LOC budget; `_v2_bootstrap.include_tail_routers` is the existing overflow door) |
| `services/runtime/activities/kb_lifecycle.py` | +17: `conflict_reconcile_body`, `_BODIES` entry, activity `kb_lifecycle_conflict_reconcile` in `KB_LIFECYCLE_ACTIVITIES` (worker registers via `*KB_LIFECYCLE_ACTIVITIES` — no worker.py change) |
| `services/runtime/kb_lifecycle_daily_workflow.py` | `STEP_ACTIVITIES` + `"kb_lifecycle_conflict_reconcile"` (comment) |
| `contracts/openapi/agentos-core.yaml` | +3 paths, +10 schemas (`KbConflictReconcile*`) |
| `services/tests/test_kb_conflict_reconcile.py` | NEW, 14 tests (282 LOC) |
| `services/tests/test_kb_retire_status.py` | allowlist line: reconcile reads `kb_section` unfiltered on purpose (to report `section_retired`) — same as `fact_normalize.py` |

**Orchestrator TODO:** `contracts/generated/` NOT regenerated — the worktree has no contracts
toolchain (`scripts/contracts/node_modules` missing). Run `bash scripts/contracts/install.sh
&& make contracts-gen` (or `make contracts-check`) before commit. YAML parses, every `$ref`
resolves (checked).

## API contract (for the UI stage) — all `kb.admin`, tenant from the token, no `/api` prefix

| Method + path | Body | 200 | Errors |
|---|---|---|---|
| `GET /kb/conflicts/reconcile` | — | `{plan: Plan \| null, current_rules_version}` | 401, 403 |
| `POST /kb/conflicts/reconcile/plan` | none | `{plan: Plan}` | 401, 403 |
| `POST /kb/conflicts/reconcile/{plan_id}/apply` | none | `{result: ApplyReport}` | 401, 403, 404 `{detail:{error:"RECONCILE_PLAN_NOT_FOUND",plan_id}}`, 409 `{detail:{error:"RECONCILE_PLAN_STALE",plan_id}}` |

`Plan` (= `KbConflictReconcilePlan`):
```
plan_id:int  created_at:datetime  outcome:"ok"|"partial"  mode:"dry_run"
trigger:"manual"|"schedule"  actor:str  tenant:str
rules_version:str  current_rules_version:str  gate_version:str
stale:bool            # true ⇒ not the latest plan or rules changed ⇒ hide/disable "Áp dụng"
applied: null | {apply_id, applied_at, actor, outcome, counts}
counts: {open_fact_conflicts, fake, real_left_open, closed, restored_facts, rolled_back, failed}
outcomes: {closed|rolled_back_new_keyed_conflict|conflict_not_open|no_longer_fake|failed: n}
by_fake_reason: {junk_attribute|unmapped_attribute|different_subject|same_value_normalised: n}
skipped: {<reason>: n}   # per-fact/side skip reasons (document_not_live, section_retired,
                         # other_open_conflict, no_scope, would_conflict_with_published,
                         # sides_really_conflict, already_published, rival_fact_missing,
                         # rival_not_retracted_by_gate, new_fact_not_rejected_by_gate,
                         # unresolvable_subject)
real_conflict_ids:[int]  conflict_ids:[int]   # conflict_ids = what apply will act on
items:[{conflict_id, attribute, subject_a, subject_b, fake_reason, outcome,
        restored_fact_ids:[int], skipped:[{reason, subject?|fact_id?}], error?}]  # ≤ 1000
items_truncated:bool  rescan_before:{…}  rescan_after:{…}   # fact_normalize ConflictScanReport
```
`ApplyReport` = same report fields with `mode:"apply"`, plus `plan_id`, `apply_id`,
`already_applied`.

## Tests / numbers (PG 5434, under the mutex)

- `test_kb_conflict_reconcile.py` + `test_kb_lifecycle_job.py` + `test_kb_faq_routes.py`:
  **64 passed**. New file alone: **14 passed**.
- Fixture reproduces the script's CI shape: 3 open fact conflicts ⇒ fake 2, real 1, closed 2,
  restored 2 (fake-by-class with truly different values: closed, both facts stay down).

Red-on-revert (each revert run, then restored → 14 passed):

| Revert | Red |
|---|---|
| keyed guard (`if now > keyed` → `if False`) | `test_restore_that_forms_a_new_keyed_conflict_is_rolled_back` |
| dry-run rollback (`raise _DryRun` → `pass`) | 5 tests (plan writes nothing, apply, re-verify, daily job, HTTP) |
| idempotency (`if done is not None` → `if False`) | `test_apply_closes_restores_journals_and_is_idempotent`, `test_admin_plans_and_applies_over_http` |

`pytest services/tests/test_kb_*.py -n 4` (tree incl. other stage-1 agents' edits): 6 failed /
6118 passed. My routes are NOT in the openapi-coverage `missing` set (missing =
`/kb/chat/recheck` baseline + `/kb/quality/health` from the rerank agent). Attribution:
- `test_kb_openapi_route_coverage` ×2 — baseline (+ rerank's `/kb/quality/health`).
- `test_kb_retire_status::test_every_reader…` — was mine (unfiltered `kb_section` read);
  fixed by the allowlist line above, green on rerun.
- `test_kb_faq_lifecycle_invariant::TestOneClock::test_the_liveness_decision_reads_the_database_clock`
  — PRE-EXISTING: red on a clean worktree at `d27b281e` too (evening VN time: the UTC+14
  business zone is already the next day). Not touched; ledger it (orchestrator owns TECHDEBT).
- `test_kb_settings_admin::…variant…`, `test_kb_settings_readers::test_rerank_budget…` — red in
  the full run while the rerank agent was editing; green on my rerun (not my files).

## Autonomous decisions

1. Report storage = `kb_job_run` (existing, JSONB, RLS, audit-shaped) instead of a new table.
2. Trigger = daily job + code digest, not only the env gate version (the env default `v1`
   never changes on kind/CI). On-demand plan is the POST route.
3. Dry-run writes no journal and no metric (rolled-back rows must not count).
4. Only the latest plan can be applied; rules change ⇒ stale (409), plan again.
5. Per-conflict failures caught narrowly (`psycopg.Error`, `ValueError`, `LookupError`) ⇒
   savepoint rolled back, item `failed`, run `outcome=partial`; anything else aborts loud.
