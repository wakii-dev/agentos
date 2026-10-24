# teach-compose-v2 — Stage 1 · T-6 (agent t6) — deterministic compilers

> Spec R-2, R-4, R-5 · D-4, D-5, D-6 · 2026-10-22 · worktree `tmp/wt-golden` · nothing committed.

## Files (all new, only these)
| File | LOC | Role |
|---|---|---|
| `services/runtime/ai/process_ir/compile_rules.py` | 492 | Rule IR → executor ops (`transform` rules / `aggregate`), schema + type tracking |
| `services/runtime/ai/process_ir/compile_dag.py` | 406 | Process IR → `CompiledDag` (specs, nodes, edges, rule_questions, governance_cards, card_extra) |
| `services/tests/test_process_ir_compile.py` | 392 | 64 tests |

Harness: Validation + Tool (rule lowering), Orchestration (graph wiring). Templates: `team_compose._build_op_chain`, `_compose_sources` (source branches), `_chain_normal_form` (multi-op skill contract), `_rule_compilers` (read; not reused — its input is flat evidence, AD-T6-1).

## Contracts (for T-8 / T-9 / T-11)
- `compile_rule_ir(rule: dict, schema: Schema | None) -> CompiledRule{ops: [(kind, params)], schema}`; raises `RuleNotCompilable{reason: PendingReason, detail, step_index, node_kind}`.
- `schema_from_sample(columns, rows) -> Schema{columns|None, types, formats}` (types number/text/bool/date/date_text/unknown).
- `compile_ir(ir, samples: {source_id: {columns, rows}} | None) -> CompiledDag`. Pure, deterministic, no model.
- Step / pending / output-pending node id = IR element id; every node carries `data.ir_element`. Source + report + governance nodes keep the canonical factory ids (`slugify(name)`, `report_output[_i]`, `gate_i_approval`, `notify_0`) tagged with `data.ir_element` (AD-T6-4).
- Pending node (D-6): `{id, type:"pending", kind:"pending", status:"pending", reason, question, ir_element, evidence, expected_kind, data:{label, desc, ir_element}}`, no params; same in/out edges as the real node; downstream ops read `<id>_out` (= the real `op_to_skill` output name) so nothing re-wires when answered.
- Each pending ⇒ one `rule_questions` card `{op_index: None, kind:"pending", reason, rule, question, element_id}` (no `blocking:false` ⇒ `open_rule_questions` blocks activation — tested). An IR `Question` on an element forces that element pending with the question's reason + text.
- Map with no values ⇒ `map_items` card with `map_step_id` (non-blocking per REV3-7, as v1).
- Edges carry `id = e_<src>_<tgt>`. Display names NOT assigned (T-8 calls `assign_team_display_names` + `apply_names_to_nodes`, as `compose_team_from_analysis` does).

## Tests (real, PG 5434, private template `agentos_v2_t6_tmpl`, `-n 0`)
- `test_process_ir_compile.py`: **52 passed, 12 failed**. The 12 = every phrasing whose rule has a `derive` over a non-identifier header (rp19–22, 25–31, 45): transform `derive` has no `col[...]` alias → **REQUEST R-1** below. Kept red on instruction (no workaround). With the alias simulated in a scratch run (scratchpad only, not in repo) all **47/47** phrasings compile + execute to the expected rows.
- Covered: 47 phrasings (all 8 row kinds + 4 multi-step) compile and run through the real registered ops with a fixed run clock; determinism (compile twice → byte-identical JSON, both compilers); full IR → `build_workflow_definition` accepts it (device map + upload + clean + reconcile + report + notify); `op_to_skill` spy = exactly the steps; pending in place (same edges, no spec, `open_rule_questions` returns it); IR question + bad arity ⇒ pending; no Output ⇒ no report node; `agentos_teach_ir_pending_total` +1; `LLMService.__init__` patched to raise during compile; source text has no `llm|gateway`.
- `grep -n "llm\|gateway" services/runtime/ai/process_ir/compile_*.py` → no match (exit 1). `ruff` clean. Budgets OK. Private DBs dropped.
- Note: the modules still import `llm_service` TRANSITIVELY (any `services.runtime.operations` import registers `llm_generate`); the no-model guarantee is the constructor spy, not the import graph.

## Decisions (AD-*)
- **AD-T6-1** Clean re-implementation, not `_rule_compilers`: its input is the flat evidence shape v2 replaces; reused instead the executor-level pieces (`_conditions.col_ref`, `aggregate._AGG_FUNCS`, enums' normalizer tables).
- **AD-T6-2** Flat `and`/`or` of column-vs-plain-literal comparisons ⇒ `conditions[]` (vectorised); only when the vectorised semantics equal the predicate's (numeric literal on number/unknown column; non-numeric text literal for eq/ne; `in` without `,`/`;`; contains case-sensitive `ci:false`). Everything else ⇒ predicate.
- **AD-T6-3** Dates are typed, never guessed: a text column is date-capable only if ALL sample values parse in exactly one of `yyyy-MM-dd`, `dd/MM/yyyy` (+ `HH:mm:ss`). It is `cast` in place (sample format) right before the rule that uses it as a date; date−date ⇒ `dt_days_between`, date±n ⇒ `dt_add_days`, comparisons ⇒ `dt_*` (null-safe). Unknown format ⇒ `rule_needs_values`. A cast column stays a real date downstream (export shows a date, not the original text).
- **AD-T6-4** Source/report/governance nodes keep canonical factory ids (renaming would break `pending_recording_id`, `${ref}` output names); stability across clarify turns holds for steps (the elements that go pending). A pending SOURCE uses the IR id ⇒ its edges change when it becomes real.
- **AD-T6-5** `strip_leading_zeros` accepted in `normalize` as the executor's own alias `lstrip_zeros` (`_key_normalize` documents them as one op); `digits_only` refused by name (`rule_not_expressible`).
- **AD-T6-6** Multi-op step = one skill via `op_to_skill` for the head op, later ops chained by `input_ref` = previous op id (interpreter contract). `canonical_op_graph` is NOT run (it would fuse steps and change node ids).
- **AD-T6-7** `acquire: mcp|api` ⇒ pending `rule_not_expressible` (D-5 lists only device/upload; no IR field carries tool/url).
- **AD-T6-8** Approvals placed by `compose_tail` (after the reports, before notify); `Approval.before_step` is not used for placement (no IR write elements). Several notifications ⇒ one notify node, recipients = e-mails in the IR recipients (`emails_in`).
- **AD-T6-9** Map merge `expected_parts` = `map_over.expected_parts` else `len(values)` (schema default); run start may still re-set it.
- **AD-T6-10** Join output columns stated only when no non-key column is shared (pandas suffixes otherwise) — else unknown schema (honest `None`, later column checks skipped).

## Requests (cross-file)
- **R-1 (blocking 12 tests; executor, `operations/transform.py` derive branch):** bind the row as `{**row_map, "col": row_map}` with `row_map = {c: _predicate._cell(v) …}` — mirrors `_predicate.row_mask` and `derive_column`. (Sent to main; coordinator forwarded to orchestrator.)
- **R-2 (T-8):** trial/dry-run must stamp `_param_clock` (t2 R-a) — compiled `run_date` rules fail loud without it.
- **R-3 (T-8):** pass `samples` as `{source_id: {columns, rows}}` (binding uploaded slots → sources is T-8's job); without rows column types are unknown and date rules go pending.

## Debt (orchestrator → ledger)
- P3: transform `cast` to date uses `errors="coerce"` — a value not in the sample format becomes NaT silently at run time (executor, pre-existing behaviour).
- P3: `_device_params._key/_text` and `_compose_sources._items_question` are private; compile_dag rebuilt the items card dict (same shape) instead of importing a private helper.

Context7: not used — no new library; pandas/stdlib APIs already used by the executors (`unverified` n/a).
