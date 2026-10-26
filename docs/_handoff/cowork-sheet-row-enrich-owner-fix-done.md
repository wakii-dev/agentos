# cowork-sheet-row-enrich — owner fix (O1) done: page-read workflows always have an owner

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md`
> · fixes stage-2b-H1 deviation #6. 2026-10-25 · branch `feat/datnm11/cowork-social-engagement-automation` ·
> no commit / push / stash · no cluster.
> Harness: **Governance** (the ONE owner-binding activation door + O-7 publish gate) · **Orchestration**
> (no second activate path).

## 1. Problem → root cause
`page_read_plan.start` called the INNER `routes_teams_activate.activate` (it has no owner step), so every
Cowork page-read run published a workflow with `worker_id IS NULL` — the O-7 invariant (published ⇒
owner) broken at a second door, which later crashed a migration (fixed separately in
`workflow_owner_backfill.py`). Why it was not caught: the start tests asserted visibility/status/created_by
but never `worker_id`.

## 2. Files

| File | Change |
|---|---|
| `services/runtime/ai/page_read_plan.py` (368) | `start` activates through `routes_teach.activate_taught_workflow` (called directly — the same pattern as `routes_v2_setup_build.v2_activate`, no extraction needed) with `worker_id = personal_owner(principal)`; an activation without its run (run start failed earlier) gets the owner via `_workflow_owner.assign_workflow_owner` (as the v2 facade does). Docstring updated. |
| `services/runtime/ai/page_read_plan_owner.py` (new, 89) | `personal_owner(principal) -> worker_id`, `owner_name(principal)`, `NAME_PHRASE` |
| `services/runtime/workers/roster_store.py` (421→485) | `create_worker(..., conn=None)` (writes inside the caller's tx when given; body moved to `_insert_worker`, same SQL); new `ensure_personal_worker(store, *, tenant_id, owner_sub, display_name, disambiguator) -> (worker_id, created)` |
| `services/tests/test_page_read_plan_owner.py` (new, 216) | 8 tests |
| `routes_teach.py`, `_workflow_owner.py`, `page_read_plan_retry.py` | **not changed** |

## 3. Owner resolution (B decision 2026-10-25)
- `personal_owner`: gate `authz_evaluator.authorize(p, "workers.write")` (the permission `POST /workers`
  requires; deny ⇒ canonical `PERMISSION_DENIED`, nothing activated) → tenant
  `ho_access.writable_tenant(tenant_of(p))` (same as `POST /workers`) → `roster_store.ensure_personal_worker`.
- `ensure_personal_worker`, ONE transaction: `pg_advisory_xact_lock(hashtextextended('workers.personal_owner:<tenant>:<owner>', 0))`
  → oldest `workers WHERE tenant_id=… AND owner_sub=<caller> AND visibility='personal' AND status='active'
  ORDER BY created_at, worker_id` → else `create_worker(..., conn=c)` (same validation / persona rule /
  delegation level / dup check as `POST /workers`). Concurrency: the second caller waits on the lock, then
  finds the first one's row. No unique constraint was added (a person may hold several personal workers
  created by hand; the lock is the idempotency guard, same pattern as `workflow_param_sets_store`).
  `owner_sub` = `principal.username` — what `POST /workers` writes and the roster visibility predicate reads.
- **Name — deviation from the literal example (§13.1.5, flag for B):** "Trợ lý của <tên>" fails the roster's
  persona rule (`workers.persona_name`: "An " + 1..3 capitalised words, globally unique, case-insensitive),
  and the registry reader SKIPS such rows at boot. The phrase therefore goes through the rule's own
  deterministic mapping `normalise_persona_name("Trợ lý của <name or username>")`:
  `finance.lead` ⇒ **"An Trợ Lý CủaFinanceLead"**, "Nguyễn Văn A" ⇒ "An Trợ Lý CủaNguyễnVănA". Name held by
  another person ⇒ `disambiguate_persona_name(name, sha256(tenant|owner)[:6])`; still taken ⇒ roster error ⇒
  `DEPENDENCY_UNAVAILABLE` problem (`reason: personal_worker_unavailable`), nothing activated.
- `retry` (`page_read_plan_retry`): starts a run of the already-activated workflow through `start_run`, no
  activation ⇒ **no change needed** (verified by reading; its tests pass unchanged).

## 4. Exit gate (real output)
```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_page_read_plan.py \
    services/tests/test_page_read_plan_owner.py services/tests/test_page_read_plan_run.py \
    services/tests/test_page_read_plan_jobs.py services/tests/test_page_read_chat_integration.py \
    services/tests/test_row_enrich_stage4_retry.py services/tests/test_tb_owner_backfill.py \
    services/tests/test_routes_teach.py services/tests/test_workflow_owner_assign.py \
    services/tests/test_workforce_workers_api.py services/tests/test_tenant_id_not_blank_writers.py \
    services/tests/test_worker_persona_name_boundary.py services/tests/test_teach_rec_s2l_activation.py \
    services/tests/test_v2_setup_activate_owner.py -q -n 0
176 passed, 2 warnings in 59.53s
$ .venv/bin/ruff check <4 changed files>            → All checks passed!
$ bash scripts/secret-scan.sh <4 changed files>      → BLOCK=0 WARN=0 INFO=0 CLEAN
$ bash scripts/lint-guardrails.sh | grep -E 'page_read_plan|roster_store'  → (none)
LOC: page_read_plan 368 · page_read_plan_owner 89 · roster_store 485 · test 216 (all within budget)
```
Tests (`test_page_read_plan_owner.py`): oldest active personal worker owns the workflow (archived / shared /
someone else's / younger never picked) · none ⇒ one created (`personal`, `active`, tenant, owner = caller)
and owns it · two starts ⇒ one worker · two SIMULTANEOUS first calls ⇒ one worker · name taken by another
person ⇒ disambiguated · activation without its run ⇒ owner bound on the next start · no `workers.write` ⇒
`PERMISSION_DENIED`, nothing activated, no worker · `start` goes through the teach door with that worker.
Each owner test asserts `count(*) FROM workflows WHERE status='published' AND worker_id IS NULL AND tenant_id='fptshop'` = 0.

Red-when-removed (mutation, each restored — scratchpad `mut_owner.py`):
```
owner binding -> inner activate     -> 4 failed
advisory lock                       -> 1 failed
owner_sub filter                    -> 7 failed
visibility+status filter            -> 1 failed
prior-activation rebind             -> 1 failed
```

## 5. Notes for the orchestrator
1. B to confirm the persona-rule mapping of the auto name (§3) — changing it means changing `NAME_PHRASE`
   only, but any value must pass `validate_persona_name`.
2. The auto-created worker survives when a later activation gate refuses — it is the person's own and is
   reused by the next start (not an orphan).
3. Stage-2b-H1 handoff §6 #6 ("activation through `routes_teams_activate.activate` directly … no
   `worker_id`") is superseded by this fix.
