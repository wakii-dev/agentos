# teach-recorded-workflow-e2e — golden round 2 fix F2: rule compiler coverage · agent `teach_f2`

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` @ b51d655 (+ uncommitted F1/F3 work in the
tree). Nothing committed, no kind, no golden run (orchestrator measures). Inputs: final-measure-2 §2 groups A2/A3 + lane
`teach_recorded_generic` T-1; review-patch-done §1 #1 (PI `_rule_params`); ledger P2 "compiler covers filter/dedupe/rename only".

## 1. §13.3 write-up (reproduce → all samples → root cause by layer → fix once)

**Reproduce (offline, deterministic).** `scratchpad/f2_recompose.py` re-composes every stored MEAS2 analysis of the A2/A3
cases (g1, g2, h1) with HEAD's `rule_params` vs the F2 compiler (log `scratchpad/f2_recompose.log`). Lane T-1:
`compose_team_from_analysis(generic_warehouse/compose_analysis.json)` → the map stream's cleaning step = `['transform']`,
`rule_questions` = op 1 `rule_not_executable`.

**All samples, grouped by cause** (what the stored rule actually carries — read from `results.jsonl`):

| Group | Cases | Stored rule | Cause |
|---|---|---|---|
| A2-agg-no-group-by | tc02, tc04 (`{type: aggregate, columns:[measure]}`), ho09 (`values:["sum"]`), ho13, ho14 (`operator:"sum"`) | measure (+ sometimes function), **no group-by** | the evidence schema has no group-by field (`RULE_EVIDENCE_SCHEMA`, F1's file) — the group-by exists only in prose |
| A2-no-rule | tc03, tc08, tc11, tc16, tc23, ho03, ho06, ho12, ho15, ho22 | `rule: null` | the model gave no structured rule (Context / analyzer, not the compiler) |
| A2-derive-columns-only | ho02 `{type: derive, columns:[Tổng giờ công]}` | no function, no output name | schema has no function / output-name field |
| A2-normalize-no-normalizer | tc02, tc12, ho11 `{type: normalize, columns:[…]}` | no normalizer | schema has no normalizer field |
| A3-column-vs-column | tc09 `{filter, columns:[Doanh thu, Chỉ tiêu], operator: lt}` | complete | **compiler gap** — `_filter` refused 2 columns |
| A3-multi-column | tc14 (between over 2 columns), ho07 (`in` over 2 columns) | which value belongs to which column is not structured | correct refusal (ambiguous) |
| A3-run-date | ho21 (`lt RUN_DATE`) | complete | not in F2 scope (date compare) — still asked |
| Lane T-1 | generic_warehouse op 1 "cộng theo kho và mã hàng" | **no rule at all** in the fixture | fixture double untruthful vs its own `rules.md` W4 |

**Root cause by layer.** (1) Validation/Context compiler (`_rule_params._COMPILERS` = filter/dedupe/rename) had no
compiler for aggregate / derive / normalize / drop_empty / column-vs-column / `in`·`not_in` / unary filters, so even a
complete rule was asked. (2) A compiled reshape (aggregate, derive) is a DIFFERENT executor op than `transform`; the
params-only API `rule_params(kind,…)` cannot say that, so the callers can only run it when the analysis op kind is
already that kind. (3) The evidence schema (F1's) carries no group-by / function / output name / normalizers, so the
model has no structured slot for them — most A2 stored rules are incomplete *by schema*, not by compiler. Why not caught
before: the PI fix (review PA P1) deliberately shipped the 3 exact compilers and asked everything else; the old score
counted the no-op scaffolds as passes.

**Fix once, at the compiler tier (generic, no per-case).** New `_rule_compilers.py` (split of `_rule_params`): one
compiler per schema rule type, each building through the executor vocabulary that already exists —
`filter` (+ column-vs-column predicate from two `_conditions.col_ref`s: `num()` for ordering, `cell_text()` for (in)equality;
`in`/`not_in` → `in` condition with direction flipped for `not_in`; `is_empty`/`not_empty` on one column),
`normalize` (`_intake_normalize_rules.normalize_rules_or_issue`, normalizers ⊆ `KEY_NORMALIZERS` ∩ transform tokens),
`drop_empty` (`cell_text(col) == ''`, one column or every column of a KNOWN header),
`aggregate` (→ `aggregate` op via `_intake_agg_rules.aggregations_from_list`; group-by from `group_by`/`by`; function from
`function`/`func`/`aggregation`/`agg`, else `values`/operator word when they ARE functions of `operations.aggregate._AGG_FUNCS`;
operand objects `{column, func, as}`), `derive` (→ `derive_column` via `_intake_build_transforms._normalize_derivations`
`{as, kind, left, right}`; operands = 2 columns or 1 column + 1 number; a text expression is never parsed). `sort`
(no executor) and `flag` (a detect check) stay asked. Anything missing ⇒ `None` ⇒ the existing `is_uncompiled` →
`rule_questions` path (never a placeholder). `_rule_params.compile_rule(kind, op, header) -> (executor kind, params)`
is the new public API; `rule_params` = params only when the compiled kind IS the caller's kind (so a reshape never
rides a `transform` op as a silent no-op); `rule_items(op)` pairs raw items with the gate's own normalised evidence
(F1's string-boolean coercion applies).

**Re-measure (offline, same analyses, HEAD → F2):** asked→composed **tc09 g1 + g2** (A3 column-vs-column) — every other
A2/A3 stored analysis is unchanged because its stored rule lacks a part no compiler may guess (table above). Lane T-1:
cleaning step now `['transform','aggregate']` = want (`expected_draft` from analysis kinds), 0 `rule_not_executable`.
The A2 gain needs §4 REQUESTS 1 + 2 (schema slots + callers re-kind) — then the same compilers apply unchanged.

## 2. Files changed (all inside the F2 list)
| File | Change |
|---|---|
| `services/runtime/ai/_rule_params.py` (143 LOC) | public API: `compile_rule`, `rule_items`, `rule_params` (kind-checked view), unchanged `is_uncompiled` / `unbuilt_question` / `nth_of_kind` / `index_of` |
| `services/runtime/ai/_rule_compilers.py` (NEW, 275 LOC) | per-type compilers (split of `_rule_params`) |
| `services/tests/fixtures/teach_recorded/generic_warehouse/compose_analysis.json` | op 1 = `kind: aggregate` + `rule {type: aggregate, group_by: [Mã kho, Mã hàng], columns: [Số lượng tồn], function: sum, as: Số lượng}` = rules.md W4 exactly (test asserts equality). Einvoice fixture: no rule-less transform ⇒ unchanged |
| `services/tests/test_teach_rec_f2_rule_compile.py` (NEW, 34 tests) | every compiled op executed by the real executor on a frame; 19 asked shapes; kind check; W4 equality |
| `services/tests/test_teach_rec_compose.py` (edit — tests the fixture I changed) | `test_second_domain_has_the_same_structure`: step ops `['transform','aggregate']`, no rule question |
| `services/tests/test_teach_rec_pi_compose.py` (edit — tests my module) | column-vs-column now compiles as a COLUMN predicate (asserted), never a literal; `not_in`/`is_empty`/normalize-with-normalizer moved to compiled (covered in F2 file) |

`build_fixtures.py` rerun: `expected/*`, `rules.md` byte-identical (git status clean on them) — expected outputs unchanged.

## 3. Tests (PG 5434, `-n 0`, worker `teach_f2`)
* F2 file: **34 passed**. Mutation (each reverted alone, then restored, `cmp` clean): drop `_aggregate` → 5 red; `_derive`
  → 2; `_normalize` → 3; `_drop_empty` → 1; column-vs-column branches → 3; `rule_params` kind check → 1.
* Regression = every `test_teach_rec*.py` + every test importing `team_compose` / `_compose_sources` / `_rule_params` /
  `_intake_{agg,normalize}_rules` / `_intake_build_transforms` (100 files): **1435 passed, 7 failed, 3 errors** before the
  pi_compose update; after it pi_compose/compose/f2/r2y/s3k = 70 passed. The remaining **6 failed + 3 errors are
  pre-existing**: re-run with my 6 files reverted to HEAD (others' WIP left in place) ⇒ identical set
  (`test_teach_rec_{pb_clock,s2l_runstart×2,s2l_schedule×2}` (6 failed = my run minus pi_compose), `test_teams_unified_flow_be::TestAdminAnalyzerModeRoute`,
  `test_teach_rec_pi_dispatch` ×3 errors) — `workflow_schedules.tenant_id` NOT NULL / `audit_events` tenant CHECK on the
  shared 5434 DB; unrelated to rule compilation. Orchestrator: ledger "red before F2" (see §5).

## 4. REQUESTS TO OTHER OWNERS
1. **F1 (`_job_analyzer_schema_parts.RULE_EVIDENCE_SCHEMA`)** — add the structured slots the compilers read (one-line
   definitional descriptions, no prompt tuning): `group_by: string[]` (aggregate), `function: string` enum =
   `sorted(operations.aggregate._AGG_FUNCS)` ∪ derive kinds `add,sub,mul,div,concat`, `as: string` (aggregate/derive
   output column), `normalizers: string[]` enum = `_rule_compilers.NORMALIZERS`. `_from_mapping` already folds
   `group_by` into `columns` for grounding; `as` must NOT be grounded as a column (it names a new one). Without these,
   A2 stays asked (correctly).
2. **Owner of `team_compose.py` + `_compose_sources.py`** — adopt `compile_rule` so an aggregate/derive rule of a
   `transform` analysis op runs as its executor kind (the analyzer's kind enum has no `aggregate`). Ready patches:
   `scratchpad/f2_callers/{team_compose,_compose_sources}.patch` (≈4 lines each: `compiled = compile_rule(kind, dop, hdr)`;
   `"kind": compiled[0] if compiled else kind`; `"params": compiled[1] if compiled else synthesize_op_params(...)`).
   Validated in a scratch load (`scratchpad/f2_caller_check.py`): warehouse with op 1 as `transform` ⇒ step
   `['transform','aggregate']`, 0 questions; main chain derive→aggregate ⇒ `derive_column` → `aggregate`, executes,
   `build_workflow_definition` OK. Skill type / ids stay keyed on the analysis kind.
3. **Owner of `_op_columns.columns_after_op`** — model `aggregate` (`group_by + as`) and `derive_column` (input + `as`)
   so the op after a reshape keeps an exact header (today `None` ⇒ `[]` ⇒ reconcile params fall back to prose hints).

## 5. Debt (orchestrator writes the ledger)
| Sev | Area | Description | Fix direction |
|---|---|---|---|
| P1 | ai/teach | A2 stays asked until REQUESTS 1+2 land (schema slots + caller re-kind) | apply both; re-run golden |
| P2 | ai/teach | header unknown ⇒ a rule value naming a column is compiled as a LITERAL (pre-existing in `_filter`; F2 keeps it) | require a known header (or a grounded literal) before compiling a literal compare |
| P2 | ai/teach | `strip_leading_zeros` / `digits_only` (KEY_NORMALIZERS) have no transform normalize token ⇒ asked | alias `strip_leading_zeros→lstrip_zeros` in `_intake_normalize_rules`; add `digits_only` to `_normalize_series` |
| P3 | ai/teach | `sort` rule type has no executor; `flag` not compiled into detect checks | add a sort transform rule / compile flag via `detect_checks_from_rules` |
| P3 | ai/teach | an aggregate whose compiled params equal the synth scaffold (`group_by [id]`, `sum amount as total`) would read as uncompiled | compare by provenance instead of params equality |
| P3 | test | 6 failed + 3 errors pre-existing on 5434 (tenant_id NOT NULL on `workflow_schedules`, audit tenant CHECK) | red before F2 — investigate test DB schema/seed |

## 6. Decisions
* AD-F2-1 — a reshape rule is an op of its own: `compile_rule` returns the executor kind; `rule_params` never returns
  params for a different kind (no silent no-op on `transform`).
* AD-F2-2 — default aggregate output name = the canonical builder's `"{func}_{field}"` (`aggregations_from_list`), not
  an invented label; `as` only from the rule.
* AD-F2-3 — derive operands are structured only (columns / number literals + function + `as`); a `values` expression
  string is never parsed. Column-vs-column ordering uses `num()` (locale-aware; blank/non-number → 0, Excel semantics,
  same as the structured derive builder).
* AD-F2-4 — multi-column `drop_empty` / multi-column `in`/`between` are ambiguous (all? any? which value where?) ⇒ asked.
* AD-F2-5 — the warehouse fixture's aggregate op uses analysis kind `aggregate` (a chain kind the composer reads;
  `rules.md` W4 documents it as `aggregate`); with REQUEST 2 applied, kind `transform` composes identically.
* Context7: no new dependency or library API (pandas only through existing executors) — n/a.
