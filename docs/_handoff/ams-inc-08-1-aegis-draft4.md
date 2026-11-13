# ams-inc-08-1-aegis (draft 4: explicit result) — Execution Prompt
> Plan: docs/specs/ams-inc-08-1-aegis.html (draft 4 approved by B 2026-11-03) · Stages: 3 · Deliverables: R-8, R-9, T-10…T-15
> Issue #1790 (also carries #1779: R-6/T-7 verification already written in the spec). Worktree `tmp/wt-1790`,
> branch `feat/1790-inc-08-1-explicit-result` (from origin/ci). No commit inside a stage; no push.

## TASK
INC-08.1 returns an explicit result AMS can read on `/runs/:id`: payment table, totals paid/owing, OMS ↔ gateway
reconciliation, conclusion with amounts. All numbers deterministic.

## CONTEXT
- Current flow (v1.2.0): s01a aegis `ict-order-read.getOrderByOrderCode` → s01b `rule_check_summary` → s03a
  `rule_table_decision` → s03b `workflow_handoff` W1-02. Mechanics: `docs/_handoff/ams-inc-08-1-aegis-ict-stage-{1,2,3}-done.md`.
- T-9 findings (spec §Design "Kết quả T-9"): `aggregate` with `group_by: []` = one total row; `derive_column` blocks
  `.join`/`.format` ⇒ new safe fn `join_text`; `num(remainingAmount)` turns null into "fully paid" (silent wrong) ⇒
  never wrap `remainingAmount` in `num()`; `keyed_reconcile` needs same column names ⇒ aegis renames
  `paymentAmount` → `total`; `/runs/:id` shows no step table ⇒ generic "Kết quả" card via `result_steps`.
- No `eks-agentos-dev` context on this machine ⇒ PG pytest cannot run here; gates use golden runner, direct op
  runs, pack lint, ruff, FE checks. Full pytest = MR pipeline later.

## OWNER DECISIONS (B 2026-11-03)
OQ-10 separate conclusion for OMS ↔ gateway mismatch (precedence over paid/not_paid) · OQ-11 generic UI card this
round · OQ-12 W1-02 writes the summary as a ticket comment (replaces manual screenshot) · AD-20 field allowlist
(spec) — no customer / bank account / card / staff fields, ever.

## CONSTRAINTS
G0 generic tier (no INC-08.1-specific code outside pack/test/fixture) · G4.1 read module + callers + one example
first · P1.2 no per-case hardcode · P4 FE tokens/router/typed client/i18n `t()` + both user guides · P7 no internal
host in this repo · contracts change ⇒ `make contracts-gen` + both sides tested.

## STAGES (DAG)
### Stage 1 (parallel, disjoint files)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| A aegis | T-10 patch (NOT pushed) | scratchpad only: aegis `kong-routes/apis/ict-be-rsa-v2-service/*` patch + MR description |
| B expr | T-14 `join_text` | `services/runtime/specs/expr_engine.py`, its test file |
| C contract | T-11 (tool side) | `tools/mcp_mock/fixtures/ict-order-read.json`, `services/runtime/workforce_seed/packs/library-ict-sales.json`, `docs/specs/_tools/dwf_catalog.py` (if it holds the schema), their tests |
| D result card | T-15 | `contracts/` (workflow + run summary schema), `services/runtime/run_summary.py`, `services/api/routes_run_summary.py`, workflow-definition validator, `services/ui-v2/src/{pages/RunResult.tsx,components/runs/*,lib/teachRunResultApi.ts,i18n/*}`, `docs/guide/{user-guide,agentops-user-guide}.html`, tests |
- Exit gate: each agent's commands in its handoff section; orchestrator re-runs them.
- Handoff: `ams-inc-08-1-aegis-draft4-stage-1-done.md`

### Stage 2 — reads stage 1
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| E workflow | T-11 (`table_totals` library skill), T-12 | `packs/library-table.json`, binding/drafts/authoring/finished W2 pack, golden `wf_ams_inc_08_1{,_broken}.jsonl`, `test_s3_w2_{pack,golden}.py` |
| F W1-02 | OQ-12 comment | W1 pack files for `wf_ams_w1_02` only + its tests |

### Stage 3 — senior review (G8) → security scan (G9) → hand back to B for test + commit; T-13 after aegis deliver.

## ORCHESTRATOR
re-read spec each stage · verify gates by command · FAIL ⇒ G4.3 · write handoff · launch next.
