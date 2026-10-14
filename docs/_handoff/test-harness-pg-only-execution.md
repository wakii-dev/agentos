# Test Harness PG-only — Execution Prompt

> Auto-generated from plan: `docs/plans/test-harness-pg-only-2026-06-17.html`
> Stages: 5 (Stage 0 DONE) | Total deliverables: ~20
> Branch: `fix/test-harness-pg-only` (off `fix/uc10-followup-234`) · MR #259 → `ci`
> Generated per `~/.kiro/steering/PROMPT_TEMPLATE.md` (Variant A — Kiro CLI).

---

## Workflow Principles (MANDATORY — inject into every stage)

- **W1 · Technology Validation (Context7):** each stage runs `resolve-library-id` + `query-docs` for every dependency it touches; prefer latest stable API; record results in the SDD. (Already verified: `pytest-postgresql` `/dbfixtures/pytest-postgresql`.)
- **W2 · SDD in parallel:** write design decisions into `docs/design/test-harness-pg-only.html` (Apple-2026, inline CSS, light/dark) *alongside* code — Context, Requirements, Design Decisions, File Changes, Verification, Autonomous Decisions.
- **W3 · Scope Completeness:** at each stage end, re-read the plan, check every deliverable ✅ (code + test + wired); implement any ❌ before proceeding. Verify real E2E, not just unit-green.
- **W4 · Senior Review (final stage):** dedicated reviewer sub-agent (highest model), self-patches, tags [P0]–[P3], loops patch→retest→review until 0 P0–P1, Context7 tech-freshness.
- **W5 · Security Scan (every commit/push):** repo `.githooks/pre-commit` runs secret/PII + code-health on each commit (no `--no-verify`); re-confirm full branch diff before push. [BLOCK]→stop.
- **W6 · Stay on Track:** re-read the plan before each stage; out-of-scope changes go to a handoff note, not silent drift; every change traces to a plan deliverable.

---

## TASK
Move the backend test suite onto **PostgreSQL via the kind cluster** (delete SQLite everywhere per `infrastructure.md`), fixing every PG-only defect the flip surfaces, close the remaining deep-pass findings, and finish with E2E + comprehensive UI on local kind.

## WORKING DIR
`/Users/koi/Documents/workspaces/frt-aix-bo`

## CONTEXT (≤ 5 lines)
- Prod is PostgreSQL-only; tests currently run on SQLite via `store.py:158-159` (prod factory imports `services.tests.test_store_fixture.TestStore`) + `conftest.py` default → ~382 files, masking PG bugs.
- PG access: `kubectl port-forward -n ho-agentops-infra pod/postgres-postgresql-0 5433:5432 &`; build DSN from the pod env (`kubectl exec deploy/agentops-api -- printenv AGENTOPS_DB_URL`, swap host→`127.0.0.1:5433`) into a gitignored `tmp/.test_pg_url`; never print it.
- Stage 0 (D1 fresh-DB migrate + C4 executor `%s` + cleanup + PG regression test + CI lane) is DONE on this branch.

## CONSTRAINTS
- PostgreSQL ONLY — no SQLite (dev/test/fallback). Everything via k8s local.
- File > 500 LOC (router/route > 400) → split. No `os.environ` outside config. No bare `except: pass`. Conventional commits, each traceable to a deliverable.
- Push to `origin fix/test-harness-pg-only`; keep MR #259 → `ci` updated. Pre-commit hook must pass (no bypass).

---

## STATUS — Stage 0 DONE (committed, pushed, in MR #259)
| Commit | Deliverable | Evidence |
|---|---|---|
| `7ab0de0` | D1 (P0) fresh-DB migrate order+guards · C4 (P1) executor `?`→`%s` | live: migrate exit 0, 64 tables, tenant_id present; `%s` valid |
| `cd3ee40` | Cleanup: neon-flow apps, orphan SQL, ~186MB junk, worktree | `git show --stat cd3ee40` |
| `de90862` | PG regression test `test_fresh_db_migrate_pg.py` | 3 passed vs cluster PG |
| `b70a60a` | CI `fresh-db-migrate-pg` lane + `make test-pg` | YAML valid |
| `cccc910` | Proposal HTML + this execution prompt + deep-pass handoffs | — |

E2E baseline on local kind (post Stage 0 deploy): smoke 26/26 · comprehensive UI 820 passed / 4 skipped.

---

## EXECUTION — 5-STAGE CHAIN

> ⚠️ Orchestrator prompt. Do NOT implement directly here. Run each stage as a blocking sub-agent DAG; verify the exit gate by command before proceeding.

---

### Stage 1: PG fixture + keystone flip
**Sub-agents**: 1
- Agent 1 (backend test-infra): D1.1 add `pg_store`/`postgresql` fixture · D1.2 add `pytest-postgresql` dep · D1.3 conftest opt-in PG default · D1.4 plan the `store.py:158-159` layering removal (gate behind Stage 2).

**Context7 validation** (before code):
- `resolve-library-id` + `query-docs` for `pytest-postgresql` (confirm `postgresql_noproc` + `load=` template-DB API — verified `/dbfixtures/pytest-postgresql`) and `psycopg` v3 connection/transaction API. Record in SDD.

**SDD**: write Stage-1 design decisions into `docs/design/test-harness-pg-only.html`.

**Key files to read**:
- `services/tests/conftest.py` · `services/tests/test_store_fixture.py` · `services/tests/pg_like_adapter.py`
- `services/runtime/store.py` (factory `:150-170`, `PgStore`) · `services/runtime/migrate.py` (apply order)

**Exit gate** (verify ALL):
- [ ] `AGENTOPS_TEST_PG_URL=$(cat tmp/.test_pg_url) pytest services/tests/test_fresh_db_migrate_pg.py -q` green
- [ ] `pg_store` fixture importable; `postgresql_noproc` points at cluster PG; template DB built via real `migrations.apply`+phase4b+phase3+phase4c
- [ ] Default suite still green on SQLite (no breakage yet)
- [ ] Scope: D1.1–D1.4 ✅ (code + test + wired)

**Handoff**: `docs/_handoff/stage-1-done.md` — fixture API, dep + version, conftest switch, files changed, test count.

---

### Stage 2: Sweep ~382 test files to PG (the long tail)
**Reads**: `docs/_handoff/stage-1-done.md`
**Assumes done**: `pg_store` fixture exists; PG lane runs; SQLite still default until cluster fully converted.

**Sub-agents**: ≤2 parallel, by directory cluster
- Agent 1 (shim importers): convert the 17 files importing `TestStore`(7)/`PgLikeConn`(10) → `pg_store` first.
- Agent 2 (route/store clusters): `test_routes_*`, `test_*store*`, `test_teams_*`, `test_runs*`, `test_phase4*` — convert DB-touching tests; pure-unit tests untouched.

**Context7 validation**: re-confirm any new test-helper lib; otherwise N/A (no new deps).
**SDD**: append "PG bugs surfaced + fixed" to `docs/design/test-harness-pg-only.html`.

**Key files to read**: `docs/_handoff/deeppass-migrations-tests.md` (blast-radius list) · the per-cluster test files.

**Exit gate** (per cluster, before next):
- [ ] Cluster green: `AGENTOPS_TEST_PG_URL=… pytest <cluster> -q`
- [ ] No `TestStore`/`PgLikeConn` import left in converted files (`grep`)
- [ ] Every surfaced PG bug (CHECK, JSONB `->>`/`::jsonb`, generated cols, `ON CONFLICT`, advisory lock, multi-col `RETURNING`, `gen_random_uuid`) has a fix + regression assertion
- [ ] 11 `skip("SQLite migration path removed")` tests re-enabled or deleted

**Handoff**: append to `docs/_handoff/stage-2-done.md` after EACH cluster (resumable): files converted, bugs found+fixed, running test count.

---

### Stage 3: Delete SQLite permanently + land layering fix
**Reads**: `docs/_handoff/stage-2-done.md`
**Assumes done**: all DB-touching tests on `pg_store`.

**Sub-agents**: 1 (backend test-infra)
- Remove `pg_like_adapter.py` · remove `TestStore`/`_SQLITE_SCHEMA` branch in `test_store_fixture.py` · remove SQLite default in `conftest.py` · `store.Store()` raises on non-`postgresql://` (layering fix fully lands).

**Context7 validation**: N/A (deletion).
**SDD**: record final harness shape + the layering fix in the SDD.

**Key files to read**: `services/runtime/store.py` · `services/tests/conftest.py` · `services/tests/test_store_fixture.py`.

**Exit gate**:
- [ ] `grep -rin sqlite services/ --include=*.py | grep -v '# historical'` = 0
- [ ] Full suite green on PG (`make test` uses PG)
- [ ] `services/runtime/store.py` has no `import` from `services.tests.*`

**Handoff**: `docs/_handoff/stage-3-done.md` — shims deleted, store factory final, full-suite pass/skip count on PG.

---

### Stage 4: Close remaining deep-pass findings + Senior Review + Security Scan
**Reads**: `docs/_handoff/stage-3-done.md` + `docs/_handoff/deeppass-{backend-core,api-contract}.md`

**Sub-agents**: 2 parallel + 1 senior reviewer
- Agent 1 (data/runtime): P2 `db_bulk_insert.py:~178` silent partial-write → surface failed rows · P2 dual-engine resolver dup `workflow.py:~1990`↔`executor.py:38` → extract shared resolver · P3 `dag_scheduler` WAITING dead branch · P3 `store._exec` blanket `?→%s` fragility · P3 `tenant_cost_ledger` decision.
- Agent 2 (contract/tests): P2 `Approval.id` / `/uploads` `upload_id`↔`id` / decide thin-payload + land **openapi-typescript** drift-check · P3 delete 23 UAT stubs + 5 `assert True` (`test_atlas_techniques.py`).

**Context7 validation**: `openapi-typescript` (v7 — `openapi-ts.dev`) verify before wiring the drift-check.
**SDD**: each fix recorded with before/after in the SDD.

**Key files to read**: `services/runtime/activities/db_bulk_insert.py` · `services/runtime/workflow.py` · `services/runtime/executor.py` · `services/api/app.py` · `services/ui/src/types/api.ts` · `services/ui/src/lib/api.ts`.

**Senior Review** (spawn a dedicated sub-agent — embed this verbatim):
```
TASK: Senior review + patch + scope completeness + technology freshness + boundary shape
ROLE: Senior architect / code reviewer (highest model available)
FILES TO REVIEW: all files changed across Stages 1–4 (git diff fix/uc10-followup-234...HEAD)
PLAN DOCUMENT: docs/plans/test-harness-pg-only-2026-06-17.html
SDD: docs/design/test-harness-pg-only.html
WORKING DIR: /Users/koi/Documents/workspaces/frt-aix-bo
REQUIREMENTS:
1. Read the PLAN — list every deliverable / exit criterion.
2. Read all changed files; for each deliverable verify code exists, is wired, has a PG test, user can use it.
3. Identify bugs, edge cases, cross-platform, missing error handling. Fix directly. Tag [P0]–[P3].
4. Scope gaps → implement or report SCOPE GAP.
5. Context7: verify each major dependency (pytest-postgresql, psycopg, openapi-typescript) — latest? deprecated?
6. Boundary shape: API↔portal, store↔ORM, migration↔schema — read BOTH sides, trace 1 value E2E.
7. Run PG tests after fixes. If code changed → rerun review (loop until 0 P0–P1).
8. Report: scope checklist, tech-freshness table, boundary table, issues+severity, fixes, test results.
DO NOT: add features beyond plan scope; refactor beyond scope; change public API signatures.
```

**Security Scan** (before push): branch diff scanned for secrets/PII/credentials/private-keys/internal-infra (pattern + semantic); [BLOCK]→stop+report, [WARN]→confirm, [INFO]→proceed. (Pre-commit hook already gates each commit.)

**Exit gate**:
- [ ] Each finding has a fix + test; ruff clean
- [ ] Senior review: 0 P0–P1 remaining (loop exited clean)
- [ ] Tech freshness: no deprecated APIs in new code
- [ ] Security scan: CLEAN / NEEDS_CONFIRMATION (no [BLOCK])
- [ ] SDD complete at `docs/design/test-harness-pg-only.html`

**Handoff**: `docs/_handoff/stage-4-done.md`.

---

### Stage 5: E2E + comprehensive UI (local kind)
**Reads**: `docs/_handoff/stage-4-done.md`

**Sub-agents**: 1 (E2E)
- `./scripts/deploy-fast.sh api ui worker` → verify per `deploy.md §11.2`.
- Auth: Keycloak seed users (`finance.lead`/`demo`); fallback `AGENTOPS_DEV_AUTH=1` then **REVERT** (deploy.md §11.3 — leaving it on is a P0).
- `cd services/ui && npx playwright test --project=smoke`, then `--project=comprehensive` + `--project=usecases`.

**Exit gate**:
- [ ] Pods Running; `/api/healthz` 200; boot logs error-clean
- [ ] smoke + comprehensive + usecases green
- [ ] `AGENTOPS_DEV_AUTH` reverted to 0 if toggled

**Handoff**: `docs/_handoff/stage-5-done.md` — deploy result, E2E pass/skip counts, dev-auth revert confirmation.

---

## ORCHESTRATOR INSTRUCTIONS (Variant A — Kiro CLI)
1. Re-read the plan + `docs/_handoff/deeppass-*.md` (W6 — stay on track).
2. Ensure port-forward up; rebuild `tmp/.test_pg_url`; `export AGENTOPS_TEST_PG_URL="$(cat tmp/.test_pg_url)"`.
3. Run each stage via the `subagent` tool (blocking, role `kiro_default`). Sub-agent prompts MUST include: "Use Context7 (resolve-library-id + query-docs) to verify dependencies before coding."
4. After each stage: verify the exit gate by running test/grep/build DIRECTLY + W3 scope check.
5. PASS → write `docs/_handoff/stage-N-done.md` → proceed. FAIL → fix in context, re-verify, do NOT skip.
6. Stage 4 includes the Senior Review sub-agent (W4) + Security Scan (W5) before push.
7. Commit per logical unit (hook scans each). Push `origin fix/test-harness-pg-only`; keep MR #259 → `ci` updated.

## ERROR RECOVERY
- PG flip surfaces a bug → fix in that stage before proceeding (that IS the work).
- Sub-agent partial output → read it, identify missing items, re-run the stage with narrowed scope.
- Context near limit → write resume-point to the stage handoff, continue next iteration (do NOT ask).
- Context7 unavailable → proceed with best-known version, flag "unverified" in the SDD.
- `pgcrypto`/`pgvector` `CREATE EXTENSION` perm error on a fresh DB → run `infra/helm/postgres/enable-pgvector.sql` (+ `pgcrypto`) as a privileged role once; flag as a fresh-env bootstrap dependency (NOT a code bug).
- Senior review finds P0/P1 → fix immediately, rerun PG tests, rerun review (loop).

## FINAL EXIT CRITERIA (from the plan — source of truth)
- [x] Fresh-DB migrate PG green + idempotent (D1); executor `%s` (C4) — **DONE + tested**.
- [ ] Real-PG test lane runs in CI and gates merge (Stage 1 fixture + Stage 3 full flip; lane added in Stage 0).
- [ ] `grep -rin sqlite services/ --include=*.py` = 0 (excl. historical); full suite green on PG.
- [ ] `store.Store()` raises on non-postgres URL (layering fixed); SQLite shims deleted.
- [ ] Contract drift fixed + openapi-typescript drift-check enabled.
- [ ] FK lineage / `task_id` UUID (D3/D4/D5) addressed or ADR; JSONB validated at boundary (D8).
- [ ] Dead tests/code removed (UAT stubs, assert-True, dead branches, `tenant_cost_ledger`).
- [ ] Regression + E2E + comprehensive UI green on local kind.

**Workflow gates (MANDATORY — add to exit criteria):**
- [ ] SDD complete at `docs/design/test-harness-pg-only.html` (not placeholder).
- [ ] Context7 tech-freshness verified — no deprecated APIs in new code.
- [ ] Senior review verdict: APPROVED (0 P0–P1, scope 100%).
- [ ] Security scan: CLEAN (no [BLOCK] in final diff).
- [ ] All PG tests pass after senior-review patches.
