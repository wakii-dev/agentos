# teach-recorded-workflow-e2e — GI: requests of GA/GB/GC + final measurement 4 · agent `teach_gi`

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` @ a7beeea + uncommitted GA/GB/GC/GI work.
Nothing committed. No case texts (cases.json / heldout.json) opened.
Scratch: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/`
`gi/` (tests.txt, regress.log, lint.txt) · `meas4/` (kind.sh, kind.log, notify_domain.py, runs/{g1,h1}, report_*.md, cmp_meas3_*.md).

## PART 1 — code (REQUESTS of fix-ga / fix-gb / fix-gc)

| Request | Done | Where |
|---|---|---|
| GC — `drop_write_targets` before `fold_sample_sources` (team_compose at 500/500 — make room first) | ✅ | `team_compose.py`: `_card_from_spec` moved verbatim to NEW `services/runtime/ai/_team_cards.py::card_from_spec` (40 LOC, with its 3 imports; `team_compose` imports it as `_card_from_spec` — no behaviour change; `_deliverables` stays because tests import it from `team_compose`). Then `analysis = drop_write_targets(analysis)` right before the sample fold. 500 → **477** LOC. |
| GA 1 — `analysis.rule_notes` surfaced as non-blocking cards | ✅ | `team_compose`: `rule_questions = br.questions + mcp.questions + sample_questions + chain_analysis.rule_notes` (the regated notes when the uploaded header re-decided, numbering = analysis `op_index`). Cards keep GA's shape `{op_index, kind, reason: "model_note", blocking: false, question, rule}`. `rule_questions` is passthrough in the OpenAPI (`TeachTeamProposal additionalProperties: true`); no FE consumer reads it today ⇒ no contract change. |
| GA 2 — consensus ask marked structurally | ✅ | `_analysis_consensus._ask` stamps `question_by: "consensus"` (`_op_grounding.CONSENSUS_BY`). `_op_grounding`: `_model_question_holds` holds on the marker (copy-equality line removed from `names_missing_part`); `_hold` keeps `question_by: consensus`; the hold issue code is `consensus_split` (was `open_question`); `regate_rule_ops` never re-decides a consensus hold (it would have reached `_release`). `_op_grounding.py` = 500/500. |
| GA 3 / GB — one canonical aggregate before the vote (GB's merge, one implementation) | ✅ | NEW `_rule_params.merged_aggregate(op)` = `compile_rule(op kind, op, header=[])` when it compiles to ONE `aggregate` (GB's `_one_aggregate`, names as written). `_analysis_consensus._op_key`: a rule op that has it votes on `("aggregate", group-by set, sorted [field, func, as] measures)`; anything else keeps the evidence detail. Per-measure items / measures in one item / sketch-level group-by / operand objects ⇒ same detail. |

Test file edited because its module's behaviour changed: `test_teach_rec_ga_gate.py::test_a_consensus_split_ask_on_a_complete_rule_still_holds`
now builds the op as `_ask` does (`question_by: consensus`) and asserts the marker + `consensus_split` issue (docstring line updated).

### Tests
* NEW `services/tests/test_teach_rec_gi_wiring.py` — **6 passed**. Red-when-reverted, each verified by reverting that one piece:
  `drop_write_targets` call → 1 fail · `rule_notes` term → 1 fail · `_ask` stamp → 1 fail · `merged_aggregate` branch in
  `_op_key` → 1 fail (3 layouts with pairwise-different evidence ⇒ 1:1:1 split) · gate marker in `_model_question_holds` → 1 fail.
* PG regression (`-n 0`, :5434, worker `teach_gi`): 106 files = all `test_teach_rec*.py` + `test_guard_surfaces.py` + every
  test importing a changed module (list `gi/tests.txt`) → **1489 passed, 6 failed, 3 errors** (256 s, `gi/regress.log`).
  The 9 reds = the known 8 `workflow_schedules.tenant_id` NOT NULL (pb_clock 1, s2l_runstart 2, s2l_schedule 2, pi_dispatch 3E)
  + `test_teams_unified_flow_be::TestAdminAnalyzerModeRoute::test_put_sets_then_get_reflects_tenant`
  (`chk_audit_events_tenant_not_blank`) — the same shared-template pollution FI proved.
  **Proof:** FI's plugin (`fi/plug/fi_private_template.py`) on a FRESH private template `agentos_gi_tmpl` + fresh worker DB:
  those 4 files + `TestAdminAnalyzerModeRoute` → **53 passed, 0 failed**. Both proof DBs dropped after.
  Branch adds no net-new failure.
* `ruff check` on every changed/new .py: clean. Budgets: team_compose 477, _team_cards 40, _op_grounding 500, _analysis_consensus 366,
  _rule_params 154, test 166. `lint-guardrails.sh` whole repo: 1 BLOCK, pre-existing and not code (`fixtures/teach_compose_golden/heldout.json:3`
  legacy word "agent" — same as GB reported), 325 warnings.
* Context7: no external library API used — n/a.

### Autonomous decisions
* **AD-GI-1** Notes ride in `rule_questions` (GA's suggestion) with `blocking: false` rather than a new proposal key (no contract change);
  the golden scorer counts any `rule_questions` entry as "a question surfaced", which only matters for cases that expect one.
* **AD-GI-2** The canonical aggregate detail includes the output names (`as`, default `func_field` when unnamed): a different
  output name is a real difference and still splits.
* **AD-GI-3** `drop_write_targets` runs after `compose_mcp_part` (MCP reads only MCP sources) and before the sample fold, as GC asked.

## PART 2 — measurement: **BLOCKED (environment drift — needs `origin/ci` merged into the branch)**

Procedure of final-measure-3 run as `meas4/kind.sh` (mutex `/private/tmp/claude-501/kind-lock`, trap-released).
* Lock acquired 18:20:53 (after `approval-fix` released it), HEAD a7beeea, `git diff a7beeea -- infra/helm` empty ⇒ plain
  `./scripts/deploy-fast.sh api worker ui-v2 bff edge-gateway`.
* bff, ui-v2, edge-gateway, worker (+ worker-browser) built, loaded, rolled out ✓. **api rollout timed out (300 s)** ⇒
  `DEPLOY_FAILED`, script exited, lock released by the trap. No md5 check, no tenant config, no golden, no lanes ran
  (nothing was measured; no Redis key touched; the `example.test` domain was NOT set).
* **Cause (reproduced, read-only):** new api pod `Init:CrashLoopBackOff`, init container `seed-db`:
  `Seed failed: null value in column "tenant_id" of relation "workers" violates not-null constraint`.
  The shared kind DB now carries `origin/ci`'s migration `services/runtime/migrations/tenant_id_not_blank.py`
  (TD-1207, commit 5e7b661 on ci): `workers / workflow_schedules / audit_events … tenant_id` NOT NULL, no default, plus
  `chk_*_tenant_not_blank` (checked via `information_schema` / `pg_constraint` from the worker pod with its own env).
  It was applied by a ci-based deploy of another session between MEAS3 (17:44) and now. This branch is **13 commits behind
  `origin/ci`** and its `scripts/seed_db.py::seed_workers` still inserts workers without `tenant_id`; ci fixed exactly that
  writer (`tenant_id = HO_TENANT`). Same root as the PART 1 test-template reds (another tree's tenant hardening).
* Not fixed here: the fix is the ci merge (orchestrator stage, needs a commit — not allowed to me), and altering the shared
  kind DB would break the ci-based sessions.
* **Cluster left in a mixed state:** worker / worker-browser / ui-v2 / bff / edge-gateway run this branch's images; api still
  serves from the previous owner's ReplicaSet (`agentos-api-bfb55f7d8-*`, Running) next to the crash-looping new RS. I tried
  `rollout undo` for api but the lock was already held by `iam-fix` (18:26:59) — not touched; their deploy replaces it.

### To run MEAS4 (orchestrator)
1. Merge `origin/ci` into `feat/v3-teach-recorded-workflow` (brings `tenant_id_not_blank` + the fixed seed writers; re-run
   the PART 1 regression after the merge — the 9 template reds should then pass on the shared template too).
2. Re-run `bash scratchpad/meas4/kind.sh` unchanged (it deploys, checks md5 for the 10 changed runtime files, sets the golden
   tenant's notify domains via `meas4/notify_domain.py` — GET, then PUT current effective ∪ {`example.test`} so the tenant's
   own domains are kept, as admin.platform through the runner's own login — runs g1/h1, compares vs MEAS3, runs the 6 lanes).

## Debt (orchestrator writes the ledger)
| Sev | Area | Description | Fix direction |
|---|---|---|---|
| P1 | branch/infra | Branch 13 commits behind `origin/ci`; kind DB has ci's `tenant_id_not_blank` ⇒ this branch's api `seed-db` init crashes; measurement blocked | merge `origin/ci` before the next kind deploy |
| P2 | test | 9 reds on the shared :5434 template (`workflow_schedules` / `audit_events` tenant constraints from another tree) — pass on a fresh private template | merge ci; harness: template name keyed by migration fingerprint, not shared |
| P3 | ai/teach | `_op_grounding.py` at 500/500 again | split step 2b helpers (`names_missing_part`, `_compiles`, `_model_question_holds`, `_release_noted`, `rule_notes`) into `_op_question_gate.py` |
| P3 | ai/teach | rule notes ride in `rule_questions` (`blocking: false`); Portal shows no `rule_questions` today | FE card for non-blocking notes when the proposal UI lists questions |

## Files (this agent)
`services/runtime/ai/team_compose.py`, NEW `services/runtime/ai/_team_cards.py`, `services/runtime/ai/_op_grounding.py`,
`services/runtime/ai/_analysis_consensus.py`, `services/runtime/ai/_rule_params.py`, NEW `services/tests/test_teach_rec_gi_wiring.py`,
`services/tests/test_teach_rec_ga_gate.py` (one test), this handoff. Nothing committed.
