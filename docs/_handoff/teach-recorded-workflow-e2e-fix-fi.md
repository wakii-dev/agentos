# teach-recorded-workflow-e2e — fix FI: F1/F2 requests · 6+3 red investigation · offline re-score · agent `teach_fi`

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` @ b51d655 + uncommitted F1/F2/F3/FI work.
Nothing committed, no kind, no golden run. Inputs: `-fix-f1.md`, `-fix-f2.md`, `-fix-f3.md`, `-final-measure-2.md`.
Scratch: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/fi/`
(`recompose_score.py`, `no_rekind.py`, `mutate.py`, `plug/fi_private_template.py`, `{head,final}.json`).

## 1. Requests executed

| Request | Done | Where |
|---|---|---|
| F1 P3 — `_op_grounding.py` at 500/500: split first, no behaviour change | ✅ | NEW `services/runtime/ai/_rule_evidence.py` (159 LOC): the rule evidence vocabulary (`OPERATORS`, `UNARY`, `RULE_REQUIREMENTS`, `RULE_TYPES`, `KIND_RULE_TYPE`, `CREATE_KEYS`) + the ONE reader (`_from_mapping`, `requirement`, `rule_evidence`, `says_something`, `strings`). `_op_grounding.py` 500 → **399** LOC, re-exports every moved public name (all importers unchanged). |
| F2 #1 — schema slots `group_by` / `function` / `as` / `normalizers` | ✅ | `_job_analyzer_schema_parts.RULE_EVIDENCE_SCHEMA` (one-line definitional descriptions, no prompt prose): `group_by: string[]`; `function` enum = `_rule_compilers.RULE_FUNCTIONS` = `sorted(operations.aggregate._AGG_FUNCS)` + derive `add,sub,mul,div,concat`; `as: string`; `normalizers: string[]` enum = `_rule_compilers.NORMALIZERS`. **Reader**: `_rule_evidence._from_mapping` now returns `group_by`, `function`, `as`, `normalizers` (schema field first, then the alias spellings the builders accept — the key tuples `GROUP_KEYS/FUNCTION_KEYS/AS_KEYS/NORMALIZER_KEYS` now live there once and `_rule_compilers` imports them; `CREATE_KEYS = frozenset(AS_KEYS)`). `as` is never a grounded column (not in `_COLUMN_KEYS`); `group_by` still counts among `columns` (grounded). **Consensus key** (`_analysis_consensus._op_key`) adds group-by, function, output name, normalizers (so "group by A, sum B" ≠ "group by B, sum A"). **Coerce**: `coerce_rule_evidence` is schema-driven, so the new fields are covered with no code (none is boolean); arrays written as a single string are read by `strings()` — no extra coercion added (AD-FI-3). |
| F2 #2 — callers adopt `compile_rule` | ✅ reviewed, applied with one change | `team_compose.py` + `_compose_sources.py`: `compiled = compile_rule(kind, dop, header)`; `"kind": compiled[0] if compiled else kind`; params `compiled[1]` else synthesizer. **Change vs the scratch patch:** the hold test is `if not compiled and is_uncompiled(kind, …)` — a compiled rule is never judged by scaffold equality (closes F2 debt P3 "an aggregate whose compiled params equal the scaffold would read as uncompiled"). Skill type / skill id / `op_label` stay keyed on the analysis kind; `team_compose.py` = 500/500 LOC (net +1 line). |
| F2 #3 — `_op_columns.columns_after_op` models reshapes | ✅ | `aggregate` → `group_by + [as…]` (declared order, = `operations/aggregate.py` `as_index=False`); `None` when the executor would refuse (field / key absent, missing `as`, duplicate or key-colliding output). `derive_column` → input header + each `as` (`derivations` or `rules` alias; overwrite keeps position); `None` on a missing / duplicate `as`. |
| F1 — consensus notify split copy | ✅ | `_vote_notify` asks `skill_labels.NOTIFY_CONFIRM_QUESTION` (one copy; dedups with `_analysis_grounding`'s ask). |

Contracts: analysis tool schema (internal, not under `contracts/`) gains 4 optional rule fields; analysis `detailed_operations[].rule` may carry them; a composed op may now be `aggregate` / `derive_column` where the analysis op is `transform`. No API / DB / `contracts/**` change ⇒ `make contracts-check` not needed.

### Test edit outside `test_teach_rec*` (behaviour I changed)
`services/tests/test_column_flow_gate.py::TestNoFalseBlock::test_an_unmodelled_op_fails_open_for_its_branch_only` pinned
"aggregate output cannot be stated" — F2 #3 changes exactly that. The fail-open property is kept on a still-unmodelled
reshape (`pivot`, framed 2 / fail-open 1), and a new `test_an_aggregate_output_is_stated_exactly` pins the new behaviour
(consumer framed, its `as` column passes, a column the aggregate dropped is now CAUGHT instead of failing open).

## 2. Tests (PG :5434, `-n 0`)
* NEW `services/tests/test_teach_rec_fi_rule_slots.py` — **7 passed**. Mutation (`scratchpad/fi/mutate.py`, each change
  reverted alone, file restored byte-equal): schema slots → 1 red · reader parts → 2 · consensus key → 1 · notify copy → 1 ·
  team_compose re-kind → 1 · `_compose_sources` re-kind → 1 · `_op_columns` aggregate → 2 (incl. column-flow test) ·
  derive → 1.
* Regression — every `test_teach_rec*.py` + `test_guard_surfaces.py` + `test_teach_compose_golden_score.py` + every test
  importing a changed/adjacent module (`_op_grounding|_rule_*|job_analyzer*|_analysis_*|_op_columns|_synth_params|
  team_compose|_compose_sources|skill_labels|_column_ownership|_intake_column_flow|intake_column_thread|team_composer`),
  107 files: **1556 passed, 7 failed, 3 errors** — all 10 are environmental / pre-existing (§3).
* `ruff check` (10 changed files): clean. `scripts/lint-guardrails.sh --staged` and `scripts/secret-scan.sh --staged` on
  the FI files through a **temporary index** (`GIT_INDEX_FILE`, real index untouched): ALL CLEAN / BLOCK=0 WARN=0.
  Budgets: `_op_grounding` 399, `_rule_evidence` 159, `_rule_compilers` 277, `_job_analyzer_schema_parts` 413,
  `_analysis_consensus` 357, `team_compose` 500, `_compose_sources` 281, `_op_columns` 224, tests 181 / 699 — all ≤ budget.
* Context7: no new dependency / library API (pandas only through existing executors) — n/a.

## 3. The 6 failed + 3 errors F1/F2 saw — investigation with proof
**Reproduced** at HEAD+WIP: `test_teach_rec_pb_clock` ×1, `s2l_runstart` ×2, `s2l_schedule` ×2 (`NotNullViolation: null value
in column "tenant_id" of relation "workflow_schedules"`), `pi_dispatch` ×3 errors (same), `test_teams_unified_flow_be::
TestAdminAnalyzerModeRoute::test_put_sets_then_get_reflects_tenant` → 500 = `CheckViolation … "audit_events" violates
check constraint "chk_audit_events_tenant_not_blank"` (app boot also logs the same class on `workflow_versions`, `org_units`,
`workers`).

**Root cause: the SHARED clone template `agentos_flip_tmpl` on :5434 is polluted by another worktree's uncommitted
migration — not this branch.**
1. Read-only query of the shared template: 7 constraints `chk_<table>_tenant_not_blank` (audit_events, org_units, run_steps,
   worker_capabilities, workers, workflow_schedules, workflow_versions) and `tenant_id` has **no default** on
   `workflow_schedules` / `workflow_versions` / `audit_events`.
2. No such constraint exists anywhere in this branch nor in `origin/ci` (`git grep tenant_not_blank` empty); this branch's
   DDL declares `tenant_id TEXT NOT NULL DEFAULT ''` (`_core_ddl_lifecycle.py:135`, `_steps_core.py:187`). The constraint
   is defined by `tmp/wt-etl-ci` (branch `ops/v3-ci-etl`) in an **untracked** file
   `services/runtime/migrations/tenant_id_not_blank.py` (TD-1207/1208: backfill + `DROP DEFAULT` + `CHECK (tenant_id <> '')`).
3. Mechanism (harness gap): every worktree shares the one template name; `_pg_admin.ensure_template` re-runs THIS tree's
   idempotent migrations when the stamped fingerprint differs and re-stamps it — migrations only ADD, so another tree's
   `DROP DEFAULT` / `CHECK` survive under our fingerprint (the template is stamped `mig:353d11a3` = this tree's).
4. **This branch with a FRESH template** (pytest plugin `scratchpad/fi/plug/fi_private_template.py` redirects the template
   name to a private DB migrated by this tree only; fresh worker DB): the 4 failing files + the analyzer-mode route =
   **53 passed, 0 failed** (private template: 0 `tenant_not_blank` constraints, `tenant_id` default `''`).
5. **Clean detached worktree of `origin/ci` (77d9319)**: `TestAdminAnalyzerModeRoute` + `test_delete_workflow_unschedule`
   + `test_activate_flow` on a private COPY of the polluted shared template ⇒ **1 failed, 41 passed** (the same analyzer-mode
   500); on a FRESH ci template ⇒ **42 passed**. (The teach tests do not exist on ci.) ⇒ pre-existing / environmental,
   identical on ci. Worktree removed; all proof DBs dropped (only my normal worker DBs `agentos_flip_teach_fi{,2}` remain,
   like every agent's).

Verdict: **branch adds no net-new failure**; nothing to fix in product code. The schedule/tenant and run_stream_events review
patches are not involved (all their tests pass on a clean template).

**Also red, pre-existing at HEAD b51d655** (proved in a detached HEAD worktree, removed after):
`test_column_flow_gate::TestNoFalseBlockOnShippedFlows::test_shipped_templates_and_packs_carry_no_column_ops` —
`workforce_seed/packs/hr-leave-request.json` now carries ops (`fetch` via MCP, from the MCP merge `37e4362`); the test still
asserts packs carry none. Not touched (out of scope).

## 4. Offline re-compose of the stored MEAS2 sessions + S3-L score (composition side only)
Method (`scratchpad/fi/recompose_score.py`): for every stored record, `compose_team_from_analysis(stored analysis)` exactly as
`routes_teams_propose` calls it (no uploaded samples / recording binding offline), the record's proposal / graph / specs
replaced, then `teach_compose_score.score_run` (cases file read only by the scorer; numbers reported, not case content).
Faithfulness: `--asis` reproduces the stored scores, and a recompose with HEAD code (detached worktree) gives the **same**
numbers as the live MEAS2 runs.

| Run | MEAS2 live = HEAD offline (strict / lenient) | **Final code offline** | Δ passes |
|---|---|---|---|
| g1 | 0.3478 / 0.7452 | **0.3913 / 0.7534** | +tc07 |
| g2 | 0.3478 / 0.7640 | **0.3913 / 0.7722** | +tc07 |
| h1 (held-out) | 0.2273 / 0.7177 | **0.2727 / 0.7358** | +ho01 |

Attribution: the gains are the composition-visible part of F1 (string `keep` read as a boolean) — a variant with FI's
re-kind disabled (`no_rekind.py`) scores identically, because the stored rules were produced under the OLD schema (no
group-by / function / output-name / normalizer slot) and the analyzer kind enum has no `aggregate`. **Not visible offline:**
F1's notify ask + repair turn (analysis side: N1/N2 = 6 g1 / 6 g2 / 10 h1 cases fail `notify_present`), and the A2 gain the
new schema slots are meant to produce (needs the model to fill them). Expected live gate ≥ 0.9 is NOT reachable from
composition alone (remaining causes g1: edges 14, roles 14, node_count 11, notify_present 6, device_* 5). **A live golden
re-measure (orchestrator) is required.**

## 5. Decisions (for §Design)
* AD-FI-1 — the rule evidence reader is its own module (`_rule_evidence`) re-exported by `_op_grounding`; one key list per
  reshape part, shared by the reader and the compilers (no second alias table).
* AD-FI-2 — a compiled rule is never re-judged by scaffold equality (`not compiled and is_uncompiled`).
* AD-FI-3 — no string→array coercion for `group_by` / `normalizers`: the reader already accepts a single string
  (`strings()`), and the schema-driven boolean coercion needs no change.
* AD-FI-4 — `columns_after_op` states an aggregate / derive header only for params the executor accepts; anything it would
  refuse stays `None` (fail-open per branch, as before).

## 6. Ledger rows (consolidated F1 / F2 / F3 / FI — orchestrator writes `TECHDEBT.md`, ids from TD-0900)
| Sev | Area | Source | Description | Fix direction | Status |
|---|---|---|---|---|---|
| P1 | test/infra | FI §3 | Shared PG template `agentos_flip_tmpl` (:5434) is shared by all worktrees; a tree's migrations that DROP DEFAULT / add CHECK (wt-etl-ci `tenant_id_not_blank`, uncommitted) survive under another tree's fingerprint ⇒ 6 failed + 3 errors in teach tests + analyzer-mode 500 (same on ci) | name the template per migration fingerprint (`agentos_flip_tmpl_<fp8>`) or drop+recreate on fingerprint mismatch instead of re-migrating | Open |
| P2 | test | FI §3 | `test_column_flow_gate::test_shipped_templates_and_packs_carry_no_column_ops` red at HEAD: `hr-leave-request.json` pack carries MCP ops since `37e4362` | update the test to judge packs with ops through the gate (or exempt MCP fetch ops explicitly) | Open |
| P1 | ai/teach | F2 §5 | A2 stays asked until the model fills the new schema slots | slots + re-kind landed (FI); re-run golden | In-progress (FI) |
| P2 | ai/teach | F2 §5 | header unknown ⇒ a rule value naming a column is compiled as a literal (`_filter`) | require a known header or grounded literal before a literal compare | Open |
| P2 | ai/teach | F2 §5 | `strip_leading_zeros` / `digits_only` have no transform normalize token ⇒ asked | alias in `_intake_normalize_rules`; add `digits_only` to `_normalize_series` | Open |
| P3 | ai/teach | F2 §5 | `sort` has no executor; `flag` not compiled into detect checks | sort transform rule; compile flag via `detect_checks_from_rules` | Open |
| P3 | ai/teach | F2 §5 | compiled aggregate equal to the synth scaffold reads as uncompiled | `not compiled and is_uncompiled` (FI, AD-FI-2) | Done (FI test `test_main_chain…`; mutation) |
| P3 | ai/teach | F1 §6 | `_op_grounding.py` at 500/500 | split `_rule_evidence` (FI) → 399 | Done (FI) |
| P3 | ai/teach | F1 §6 | consensus notify split copy duplicated | `NOTIFY_CONFIRM_QUESTION` (FI) | Done (FI `test_a_split_notify…`) |
| P3 | ai/teach | F1 §6 | the person's "có" to the notify question re-enters via chat refine and must quote ≥ 2 words (`MIN_QUOTE_WORDS`) | confirm in the live lane; if refused, accept the answer to an asked question as evidence | Open |
| P3 | test/e2e | F3 | lanes other than device1 (`device_recon_e2e`, `mcp_onboarding_*`, `teach_recorded_host`) still take the first leased job | opt in `machine.accept_job = RunLedger(...).accept` if they show poisoning | Open |
| P1 | test/e2e | MEAS2 §5 / F2 | `teach_recorded_generic` T-1 expected a scaffold step for a rule-less aggregate | fixture now carries the W4 aggregate rule (F2); verify lane on kind | In-progress (F2) |
| P3 | ai/obs | MEAS2 §5 | propose 422 `WORKFLOW_CONTRACT_INVALID` logs no cause | log the contract issue list (no user text) with the trace id | Open |

## 7. Files (FI)
New: `services/runtime/ai/_rule_evidence.py`, `services/tests/test_teach_rec_fi_rule_slots.py`, this handoff.
Edited: `services/runtime/ai/{_op_grounding,_rule_compilers,_job_analyzer_schema_parts,_analysis_consensus,team_compose,
_compose_sources,_op_columns}.py`, `services/tests/test_column_flow_gate.py`.
Not edited: spec HTML, ledger, contracts.
