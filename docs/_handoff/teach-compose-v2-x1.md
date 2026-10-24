# teach-compose-v2 — x1 (m3 groups G-S1, G-R1, G-P)

> 2026-10-23 · agent x1 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`, HEAD 3cc488f9) · nothing committed · no kind.
> Inputs: `teach-compose-v2-stage-3-m3.md` (groups), `-f15.md`, `-gw1.md`. Rules §13.3: §1 (measurement + root cause) was
> written from evidence BEFORE the kept fix; two hypotheses were built, measured and **rejected** (§2).
> Scratch (scripts + raw live results, synthetic text only, endpoint needs no credentials):
> `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/x1/`
> (`live_tmp.py` phrasings, `live_struct.py` golden+lanes structure, `probe_rec.py` endpoint probe, `rejected/` code of §2).

## 0. How it was measured (no kind)

Live H100 vLLM (`http://10.206.137.95:8090/v1`, `google/gemma-4-26B-A4B-it`, `json_schema` mode — gw1's endpoint; no credentials)
through the REAL extractor + `prepare_ir` (+ `compose_from_ir` for phrasings), run as a PG-harness pytest. **A/B in isolated
copies of HEAD** (`git archive HEAD` → `iso-base`; `iso-base` + my files → `iso-mine`) because x2 was editing
`compile_dag/compose/governance/validate/business_checks` in the shared worktree at the same time (a run in the worktree measures
both agents). The endpoint is **not deterministic under batching**: the same request flips valid↔invalid between runs (tc13 rule
in base: valid run 1, question run 2), so every comparison is ≥ 2 runs.

## 1. Failure groups → root cause (evidence first)

| # | m3 hypothesis | What the evidence showed | Root (layer · file:line) |
|---|---|---|---|
| G-S1 | step `inputs` enum = sources the source call returned ⇒ a missed source drops downstream steps | **Not reproduced.** Lane + golden texts: the source call found every source in 100 % of runs (golden ×2: src exact 38/38; lanes ×10). The real failure: the ONE step call (k=1) drops clauses depending on prompt context — `lane_generic` text gives 3 steps without the sample listing (5/5) and **1 step with it (3/3)** (`rename`, `reconcile` silently missing, m3's lane result). Second shape (`lane_teach_recorded`): "Làm sạch hai bên" ⇒ ONE `clean` with 2 inputs ⇒ `input_arity` + a 1-input reconcile (3/3). | Context/Validation · `extract.py` step call (HEAD :409) — nothing compares the instruction clauses with the extracted elements (silent-wrong: a dropped clause is a missing step); a one-table kind (validator arity clean/aggregate = 1, `validate.py` `_kind_rules`) reading N streams has no completion, only a question. |
| G-R1 | Rule IR structurally wrong after one repair | **All** residual rule misses (phrasings ×2: 7 questions + 5 repairs / 98 rule calls; golden tc13/tc18 captures) sit at a NESTED position: `derive/expr/args/0`, `derive/expr/if/arg`, `drop_rows/not/cmp`, `drop_rows/not/not/or/0/not/cmp`, `else/if`. | Tool · `llm_openai_compat._inline_refs` (via `llm_structured_fallback.json_schema_response_format` → `_wire_schema`): the grammar sent in json_schema mode is the INLINED copy, where a recursive def (RuleIrExpr/RuleIrCond) is expanded once and the nested occurrence becomes an **unconstrained placeholder** (53 placeholders in today's rule wire schema). The validator then checks the full schema ⇒ answer rejected. Probe: the endpoint **does** enforce recursive `$defs` and `prefixItems` (`probe_rec.py`: a prompt pushing a wrong nested key was forced to the schema at depth 2). |
| G-P | relative date missing / map items not enumerated | tc04/tc07 param answers (3 samples each): the period param is extracted, but typed `text` (tc04 2/3, tc07 3/3) ⇒ governance rule G only re-modes `type in _DATE_TYPES` (`governance.py` `ground_period_params`), so "tháng trước" never becomes `date/relative`. Map items: tc08 = 12 values (this run); tc04 "5 gian hàng" names NO values (model wrote `['gian hàng']`). Consensus did NOT drop a date param (minority answer only). | Governance (x2's file) for the type; the unnamed-count case is not derivable without inventing account names (degrade-to-resolvable = the existing `map_items` question) ⇒ OQ for B. |

## 2. Rejected (built, measured, reverted — code kept in scratch `rejected/`)

| Attempt | Result (same session, live) | Why rejected |
|---|---|---|
| G-S1 as m3 proposed: free `src_` step references + one targeted source call for referenced-but-missing ids (`rejected/freeref/`) | phrasings 0.702 vs base 0.723; `lane_generic` without samples **1 step in 3/5 runs** (base 0/5, temp 0 stable) | no gain; the overlapping `anyOf` (enum ∪ `src_` pattern) regressed the step call; the "missing source" mechanism does not occur |
| G-R1 per-kind two-call rule (plan = row-step kinds, body = `prefixItems` of exactly those kinds; `rejected/rule_*.py`) | phrasings **0.617** vs 0.745 (plan with pending branch) and 0.617 (pending in body) | the plan call over-triggers `rule_needs_values` (rp05/06/14/15/30) and plans the WHOLE sentence's kinds into the first step (rp44/46/47 ⇒ duplicated aggregate ⇒ `column_missing`); kind-mixing is not an observed failure in json_schema mode (the top level is already key-discriminated) — the nested placeholders are |

## 3. Fix (one per group at the owning tier)

- **D-X1-1 (G-S1, Validation + Context) — instruction coverage recall round.** New pure `process_ir/coverage.py`:
  `uncovered_clauses(turns, elements)` = instruction clauses (`validate.clause_spans` of each turn's instruction part — pasted data
  is never a clause; < 3 words skipped) that no element's located evidence overlaps; `answering(more, gaps, turns)` keeps only
  supplemental steps whose evidence lies IN an uncovered clause (a restated covered clause or an unlocated quote is not a new step);
  `merge_in_order` places them by evidence position. `extract.py`: after the step call, if any clause is uncovered by
  params/sources/steps ⇒ **one** more step call listing exactly those clauses (`prompts.user_prompt(uncovered=…)`; the note only
  restates the element definitions — what a step is not); runs BEFORE the rule calls.
- **D-X1-2 (G-S1, Context) — one-table kind per input.** `derive.split_per_input(steps, kinds, labels)`: a step of a Rule IR kind
  (`extract.RULE_STEP_KINDS` = clean, aggregate — validator arity exactly 1) reading N > 1 streams ⇒ N steps (one per input, id
  `<step>_<input>`, name "<name> — <input label>", same evidence), later steps reading it read all of them. Applied at extraction
  time so each side gets its own Rule IR over its own columns.
- **G-R1 ⇒ REQUEST R1** (the root is the gateway wire, not my tier; a per-caller unroll of the recursion would be a second path).
- **G-P ⇒ REQUEST R3 (x2) + OQ-X1-1 (B).**

Contracts: none changed. Request shape: step call user prompt gains an optional "uncovered parts" block; schemas unchanged.

## 4. Results (live H100, isolated A/B)

| Measure | HEAD | HEAD + x1 |
|---|---|---|
| `lane_generic` (with its sample files) — 3-step shape clean→clean(rename)→reconcile | 0/3 (1 step) | **5/5** (3/3 + 2/2) |
| `lane_teach_recorded` (with samples) — clean per side, reconcile 2 inputs | 0/3 (1 clean, 2 inputs; reconcile 1 input) | **2/2** (`stp_clean_data_stp_merge_invoices`, `stp_clean_data_src_bi_report` → reconcile 2 inputs) |
| golden cases_v2 ×2 — sources exact / steps exact (vs expected roles) | 38/38 · 32/38 (2 under, 4 over) | 38/38 · 32/38 (identical — no regression) |
| rule phrasings 47 ×2 (pass rate) | 0.7234 / 0.7447 (separate runs) | 0.7660 / 0.7447 (noise band; phrasings have one source and are not where G-S1 bites) |
| G-R1 simulation (in-process monkeypatch of `json_schema_response_format` keeping `$defs`, = REQUEST R1) on phrasings ×2 | rule question 7 · repaired 5 / 98 calls | **question 1 · repaired 1 / 96** (the one left = not JSON at all) |
| cost | — | +1 `teach_ir.step` call when any clause is uncovered (output/notify clauses usually are): golden 50 sessions 109 s → 142 s (≈ +0.66 s/session) |

Remaining lane gaps are other groups: reconcile spec (G-R2), `sample_unbound` locally (lanes upload by slot on kind).

## 5. Tests

- New `services/tests/test_process_ir_extract_recall.py` (9): clause coverage, pasted data / short clauses, answering filter,
  order, split + rewire + purity, unique ids, wiring (recall before rule calls, prompt lists the clause, no recall when covered,
  one rule call per split stream).
- `test_process_ir_extract.py`: happy path / repair test count the recall call (step calls 1→2 / 2→3, ai rows 15→16) and assert
  the restated step is not duplicated.
- **Red-when-reverted** (one mutation at a time, extract + recall files): recall off → 3 red · `answering` unfiltered → 5 red ·
  merge appends → 1 red · split off in extract → 1 red. **4/4 RED**, restored.
- PG 5434, private template `agentos_v2_x1_tmpl`, `-n 0`: `test_process_ir_*` + `test_teach_compose_*` + `test_llm_json_schema_output`
  on **HEAD + x1 isolated: 443 passed, 1 failed** = `test_process_ir_compose.py::test_tc10…` call count 15 → 16 (my recall call;
  REQUEST R2). HEAD isolated: 435 passed. In the shared worktree, `test_tc13_rule_that_changes_no_sample_row…` also fails —
  **not mine** (passes on HEAD + x1 isolated; comes from x2's in-flight edits). Template + worker DB (`agentos_v2_x1_tmpl`,
  `agentos_flip_v2_x1`) dropped (names containing `x1` only).
- `ruff` clean; `lint-guardrails.sh` no BLOCK; `secret-scan.sh` new files CLEAN. Budgets: extract 480, derive 243, coverage 94,
  prompts 420, new test 126.

## 6. Files (mine)

`services/runtime/ai/process_ir/coverage.py` (new) · `extract.py` (recall round + split call, docstring order) · `derive.py`
(`split_per_input`) · `prompts.py` (`user_prompt(uncovered=…)`, `_UNCOVERED_NOTE`) · `services/tests/test_process_ir_extract.py` ·
`services/tests/test_process_ir_extract_recall.py` (new). `assemble.py` unchanged.

## 7. Decisions

- **AD-X1-1** a recall answer counts only inside an asked clause (no duplicate step, no unlocated step) — the model can add a
  missed step, never restate or invent one.
- **AD-X1-2** coverage is computed over params/sources/steps only (outputs/notifications are extracted after and reference step
  ids); the recall note says what a step is not, so output/notify clauses answer empty.
- **AD-X1-3** the split is extraction-time only (a combined Rule IR cannot be divided afterwards); `derive_ir` does not split.
- **AD-X1-4** G-R1 is fixed at the gateway (R1), not by a caller-side depth-bounded unroll (exponential schema size through the
  inliner, and a second path beside the gateway's wire translation).

## 8. Debt (orchestrator → ledger)

- P2 perf/R-16: the recall round adds one step call in most sessions (+≈0.66 s, +1 `ai_invocations` row) — revisit if p95 nears
  the gate (e.g. exclude clauses an output/notification later covers, which needs outputs before steps).
- P3 clarify: a clarify re-extraction of steps does not run the recall round nor the per-input split (`clarify.py`, not mine).
- P3 eval: the endpoint flips valid/invalid on identical requests under batching — golden/phrasing comparisons need ≥ 2 runs.

## 9. Requests

1. **R1 (gateway owner — `llm_structured_fallback.json_schema_response_format` / `llm_openai_compat`)**: in json_schema mode send
   the grammar schema WITH its local `$defs` (keyword-stripped, not inlined); keep the inlined copy only for the prompt suffix
   (rc1's finding was about the model reading `$ref` in tool params, not about the grammar). Evidence: `probe_rec.py` (endpoint
   enforces recursive `$defs` + `prefixItems`), phrasings ×2 rule questions 7→1 / repairs 5→1. Re-measure golden after.
2. **R2 (owner of `services/tests/test_process_ir_compose.py`)**: `test_tc10_composes_dry_runs_and_persists_one_draft` lines 205/206/209:
   `15` → `16` (one G-S1 recall step call; comment `params×3 sources×3 steps×2 rule output notify×3 approval×3`).
3. **R3 (x2, `governance.py::ground_period_params`)**: the parameter that carries the period phrase is the period parameter
   whatever type the model gave it — a `text` param whose evidence/label holds the read period (tc04 `period`/"Tháng", tc07
   `period`) is re-typed `date` + `relative` default (audit `adjusted`); today rule G filters `type in _DATE_TYPES` first, so
   "tháng trước" never yields `date/relative` (typed_params 6/13).
4. **OQ-X1-1 (B)**: "5 gian hàng" with no names — the platform cannot list accounts it was not told; today ⇒ `map_items` question
   (correct, degrade-to-resolvable) but golden tc04 expects 5 items + no clarification. Accept the question (update the golden) or
   seed N placeholder rows the person fills at activation?
5. Orchestrator: spec sync (D-X1-1/2, AD-X1-1…4, rejected attempts in §Reviewer Log); `git add` of my files.
