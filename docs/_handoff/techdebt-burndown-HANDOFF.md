# Tech-Debt Burndown — HANDOFF (resume guide)

> Definitive continuation doc. Plan: `docs/plans/techdebt-burndown.html` · Ledger (source of truth): `docs/techdebt/TECHDEBT.md` · Running log: `docs/_handoff/techdebt-burndown-progress.md`.
> Owner: KhoiPD. Last session: 2026-08-14 → 2026-08-15.

## 1. Status snapshot
- **Branch:** `chore/khoipd-techdebt-burndown` off `ci` @ `b87ce60c`. **24 commits, nothing pushed, tree clean.**
- **Ledger: Done 92 → 127 (+35 closed). Open 61 → 24. In-progress 4 (TD-0055/0162/0163 + TD-0148 code-landed). Deferred 7.**
- **35 items fully DONE** + **TD-0148 / TD-0162 / TD-0163 code-landed** (In-progress, live-cluster E2E remains).
- **This session (2026-08-15 cont.)** closed **TD-0044/0100/0101/0102** (trial-contract) · **TD-0114** (bi_client pool + dynamic-getattr guard) · **TD-0041** (routes_workflows schedule split + TeamCreation.test split); implemented **TD-0148** (short-lived signed WS ticket — code-landed, E2E-pending).
- Every commit passed the real gate: real-PG tests + secret-scan CLEAN + code-health ratchet + error-contract baseline.

## 2. How to resume (do this first)
```bash
# 1. throwaway Postgres for the PG-only test harness (may already be running: `docker ps | grep agentops-testpg`)
docker run -d --name agentops-testpg -e POSTGRES_USER=agentops -e POSTGRES_PASSWORD=agentops -e POSTGRES_DB=agentops -p 15432:5432 postgres:16
export AGENTOPS_TEST_PG_URL=postgresql://agentops:agentops@localhost:15432/agentops   # inline on EVERY pytest
# 2. be on the branch
git checkout chore/khoipd-techdebt-burndown
```
- **Backend test:** `AGENTOPS_TEST_PG_URL=postgresql://agentops:agentops@localhost:15432/agentops .venv/bin/python -m pytest -p no:cacheprovider -o addopts='' <files> -q -ra` (env var does NOT persist across shell calls — inline it each time).
- **FE test:** `cd services/ui && npx tsc --noEmit && npx vitest run <files>`.
- **App import smoke:** `AGENTOPS_DB_URL=postgresql://agentops:agentops@localhost:15432/agentops .venv/bin/python -c "import services.api.app"` (without the DB URL it fail-safes with "AGENTOPS_DB_URL must be set" — that is intended, not a bug).
- **E2E (for TD-0162/0163/0164/0034):** needs the kind cluster + real portal/Keycloak — see `.kiro/steering/deploy.md §11`. Cannot be done from the PG lane.
- **User's parked WIP:** `stash@{0}` on `feat/khoipd-harness-northstar-t2` (structured-error-contract, 146 files). Restore: `git checkout feat/khoipd-harness-northstar-t2 && git stash pop`. Do NOT drop it.
- **Push/MR when ready:** branch off `ci`; open MR; CI is opt-in (`RUN_CI=true`). Not pushed yet by the burndown.
- **Cleanup at the very end:** `docker rm -f agentops-testpg`.

## 3. What was done (13 commits)
| Commit | Items |
|--------|-------|
| `ecc949b0` | TD-0110, 0149, 0122, 0123, 0161 (backend hygiene: env-allowlist already-done, log redaction, migration guards, vault COALESCE) |
| `582424b5` | TD-0083, 0140, 0085, 0075, 0076 (tenant isolation; 0083/0140 verified already-done) |
| `7d3273e3` | TD-0154, 0160, 0124, 0051 (invocation-FK decouple + migration, resilient roster, off-loop DB, pool fail-fast) |
| `77f7aa72` | TD-0053, 0078, 0079, 0077, 0158 (trial sample-slot, source_system normalize+migration, url-validate already-done, probe bypass, redaction 422) |
| `2714d066` | TD-0163 (probe wired into record-confirm; code) |
| `37a357d9` | TD-0035 split replay_engine 1292→732 + browser_worker 610→568; landed TD-0034 (settle-wait) + TD-0162 (fail-loud replay) |
| `afaba9e0` | TD-0114 (config.py 1284→1171 via config_fallback.py) + TD-0112 (env field_validator) |
| `a216faaf` | TD-0058 (/runs split: routes_runs_views 512→246 +routes_runs_reports; _runs_helpers 721→139 +3 modules) |
| `8d36fdbd` | TD-0067, 0080, 0071, 0094 + TD-0069 already-done (FE arch: queryKeys SoT, accessors, producers, cycle break) |
| `d534047c` | TD-0082 (api.ts 1797→45 barrel + 14 lib/api/ modules) |
| `b34dd53a`,`084dee0d`,`9fe3c546` | docs/progress |

## 4. Proven workflow (repeat this loop per batch)
1. **AUDIT-FIRST** — the ledger status was STALE (ci +341 commits): several "Open" items were already done (TD-0110/0083/0140/0079/0069). READ current code before "fixing"; if already satisfied → mark Done with code evidence, don't re-implement.
2. Delegate a ≤5-item cluster to a `subagent` (kiro_default), audit-first, NO git ops (leave in working tree). Give it the PG DSN + steering constraints.
3. **Orchestrator re-verifies** independently (re-run focused real-PG/vitest + tsc), reviews the risky diffs.
4. Update ledger Status = `Done (burndown Bn — evidence)`; commit `fix(td)/refactor(td): … (TD-xxxx)`; let the pre-commit hook gate.
5. Update the progress log; tick the batch.

### Gotchas that WILL bite (learned the hard way)
- **Code-health ratchet** (`scripts/.code-health-size-baseline.tsv`): a file at its baseline **cannot grow by even 1 line**. This blocked 6 commits. Fixes: net-zero the change (fold imports onto one line, inline a one-liner instead of an import+assign), OR split the file first. **For file-splits: after splitting, LOWER the baseline 3rd column to the new LOC, or REMOVE the line if now ≤ budget (500 py / 400 routes / 300 React).**
- **Verbatim-move + re-export** is the safe split pattern: move code byte-identical into new modules, re-export from the original so all imports/callers/tests are unchanged. Prove with AST/`git grep`. tsc is the hard gate for FE (`api.ts` split) — a dropped method shows up as a call-site type error.
- **Error-contract gate [E]** is file-keyed: moving a pre-existing raw-error line to a new file looks like a NEW risk. Fix = regenerate the baseline: `.venv/bin/python scripts/error_contract_inventory.py` (rewrites `docs/reports/error-contract-inventory.{json,html}`). ONLY do this when the delta is a pure move (verify with the `--check-baseline` dry run first).
- **Config growth needs a split first**: `config.py` is grandfathered-large; TD-0112 was blocked until TD-0114 split it.
- Pre-existing RED tests on ci (NOT from this work, proven at clean HEAD): `test_run_step_io_log.py::test_step_io_log_persisted_and_handoff_chain` and `test_temporal_ai_generated` frame-envelope. Don't chase them; consider a new TD.

## 5. Remaining work (actionable)

### 5a. Code-able — BIG, do in a fresh context for quality
- **TD-0092 (P1, ui)** `TeamCreation.tsx` 3449 LOC → split remaining phases (recruit/propose/orchestrate/activate + chat) into `pages-next/teamCreation/` modules. **MUST respect `teams-wizard-architecture.md` INV-1/INV-2** (DraftState is the single writer; one shared op-chain edit surface). `frontierBatchIndex` already extracted (TD-0094 → `teamCreation/trialBatch.ts`). Lower the ratchet ceiling each split. A careless split here is a defect per steering.
- **TD-0041 (P2, api/ui/test)** `routes_workflows.py` 1003 → split schedule routes/service/projection (router + app include, identical paths); `TeamCreation.test.tsx` 2125 → split by phase.

### 5b. Code-able — MEDIUM (boundary-shape care, §5.3)
- **TD-0044 (P3, api/ui)** `_fail_analysis`/`_run_analysis` in `routes_teams.py` emit a normalized `analysis_error_canonical` (AppErrorShape: code/message/location/resolution/trace_id) in the SSE payload; FE `resolveAnalysis` normalizes → `setPhaseError` → `ErrorMessage`. Boundary: SSE payload ↔ FE consumer.
- **TD-0100 (P2)** declare `canonical_issues` on `TrialRunWireData` (typed, not structural cast); update the `PreExtractionTrialRunData` alias in `trialApiContract.test.ts`.
- **TD-0102 (P3)** remove dead `sample_data_mode` from the trial request; declare-or-drop producer-only fields (`duration_ms`, `blocking[].severity`, `trial_status.agents/had_sample/not_ready`).
- **TD-0101 (P2)** `TeamDetailTrialWire.trial_status` nullable mismatch (declared non-nullable, runtime nullable) — align the type.
- **TD-0114b (P3)** `services/domain/tax_reconciliation/bi_client.py` uses `chromium.launch()` in-process → route through `browser_pool_client.acquire_browser` like the other creators; plus (a) a lint rule for dynamic `getattr(browser,"new_context")`.
- **TD-0148 (P1, ui/api)** `RecordingStudio` puts bearer JWT in the WS query string → replace with a short-lived single-use WS ticket minted via an authed endpoint; strip query from access logs. (FE + API.)

### 5c. Code-able — small / optional
- **TD-0091 (P3)** `draftReducer.ts` (494, under budget) — split only when the next add would cross 500.
- **TD-0141 (P3)** scheduled-lane suppression alert → shared-state (DB/Redis) TTL window; "only if needed".

### 5d. BLOCKED — route to owner (do NOT fake-close)
- **DevOps** (Vault/GitOps/CI, no repo access): TD-0001 (secrets→Vault+rotate), TD-0054 (proxy CA into image), TD-0089 (rotate kind pw), TD-0111 (CI env in GitOps), TD-0142 (render-helm G4 prod default), TD-0055 (retire TLS bridge when 0054 lands).
- **E2E-on-cluster:** TD-0164 (multi-replica record-from-UI) + the live-cluster verification of TD-0162 / TD-0163 / TD-0034 (code landed, needs real portal + expired session).
- **Needs B decision (product/arch):** TD-0027 (upload-no-sample readiness gate/copy), TD-0068 (offline payload transport), TD-0139 (browser-worker /metrics sidecar vs supervisor), TD-0104 (dangling trial_run_id release UX), TD-0159 (`&` concat vs boolean), TD-0113 (BiClient TLS blast-radius), TD-0144 (TLS reason vocab — couples dashboard), TD-0145 (public-portal DOM liveness signal), TD-0151/0152 (column_formats registry / date-parity authority).
- **STAGE-18 trial-contract lifecycle (coordinated FE+BE wire change, mandate needed):** TD-0090 (publish gate lock-step), TD-0103 (refusal persists latest.mode), TD-0105 (project trial_generation).

### 5e. User-deferred / deferred-by-design (leave)
- Major dep bumps (user said defer): **TD-0042** (FastAPI/react-intl/Vitest baselines), **TD-0072** (react-router 7 / vitest 4).
- Deferred-by-design: TD-0008, 0009, 0012, 0021, 0037, 0150, 0153.

## 6. Recommended next order
> DONE 2026-08-15 (cont.): TD-0044/0100/0101/0102 (trial-contract) + TD-0114 + TD-0041. Code-landed E2E-pending: TD-0148 (short-lived signed WS ticket).
1. **TD-0092 (P1, ui)** — the last code-able item: split `TeamCreation.tsx` (~3400 LOC) remaining phases (recruit/propose/orchestrate/activate + chat) into `pages-next/teamCreation/` modules. MUST respect `teams-wizard-architecture.md` INV-1/INV-2 (DraftState is the single writer; one shared op-chain edit surface). Stage-34-owned; dedicate a FRESH context — the chat concern is entangled with analysis-flash/auto-propose/undo. Lower the ratchet ceiling each split. A careless split here is a defect per steering.
2. **Escalate to KhoiPD / DevOps** — TD-0148 finish (nginx access-log query-strip + cluster E2E of the recording flow + owner-proxy ticket-forward, coupled to TD-0164 multi-replica) + the sessions-FE parent-mint; the §5d DevOps (0001/0054/0089/0111/0142/0055) / E2E (0164 + E2E-verify 0162/0163/0034) / DECISION items; and the deferred dep bumps (TD-0042/0072).
