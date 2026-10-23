# teach-compose-v2 — xi (integration of x1 + x2 REQUESTS, full regression)

> 2026-10-23 · agent xi · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`) · nothing committed · no kind.
> Inputs: `teach-compose-v2-x1.md`, `-x2.md` (+ debt of `-stage-3-m3.md`, `-f15.md`, `-gw1.md`, `-r45.md`).
> Scratch (scripts, live captures, synthetic text only, endpoint needs no credentials):
> `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/xi/`
> (`probe_grammar.py`, `capture_rule.py`, `rule_capture.json`, `P_xi_1.json`, `iso-head/` = `git archive HEAD`).

## 1. Requests handled

| Request | Resolution |
|---|---|
| **x1 R1** (G-R1 — gateway inlining leaves nested Rule IR nodes unconstrained) | `llm_openai_compat._grammar_schema` (new): a schema whose local `$defs` contain a cycle is sent as the `response_format` grammar **with its `$defs`** (keyword-stripped by the existing `_strip_keywords`, not inlined); a non-recursive schema is inlined exactly as before (same constraint, wire unchanged). `llm_structured_fallback.json_schema_response_format` uses it; `complete_json_schema` validates against that grammar (now checks nested nodes) and still shows the **inlined, `$ref`-free** copy in the prompt (rc1: the model reads it). Tool path (`anthropic_tools_to_openai`) unchanged — still `_wire_schema` (rc1's fix). |
| x1 R2 (`test_tc10` call count) | `test_process_ir_compose.py::test_tc10…`: 15 → **16** calls / ai rows, plus `calls.count("submit_step") == 2` — the second step call is x1's G-S1 coverage recall round. |
| x2 "compose/extract/clarify red because of `submit_rule_plan`" | **Moot**: x1 rejected and reverted the per-kind rule plan (x1 §2); `grep submit_rule_plan\|RULE_PLAN_TOOL services` = 0 hits. extract/clarify tests are green with the current doubles. The real boundary red was `test_tc13_rule_that_changes_no_sample_row…`: it pinned the OLD behaviour (`stp_khop` pending `column_missing` for "Số tiền"); x2's D-X2-1 now grounds "Số tiền" ↔ "Doanh thu chưa thuế" on the samples (bridged by a rename). Wrong side = the test; updated to assert the reconcile compiles, runs (`dry_run_status pass`, `upstream_pending true`) and the matched rows carry equal `Số tiền_left/_right`. |
| **x1 R3 → x2 G-P** (period param typed `text`) | `governance.ground_period_params`: when NO param is date-typed, the non-iterate param whose located instruction evidence contains the period phrase read by `_period_grammar.read_period` is that date — re-typed `date` (`enum_values` cleared), `mode relative`, default from the grammar; audited `period_param_retyped` (adjusted, `was`=old type). Date-typed params keep the existing rule. |
| **x2 R1** (render `detail.candidates`) | `assemble.question_text`: variant `<code>.candidates` when `detail.candidates` is non-empty; templates for `column_missing`, `reconcile_key_missing`, `join_key_missing` ("— cột tương ứng là cột nào trong: {candidates}?"); empty list ⇒ base copy. |
| x2 R2 (IR `Source.tool` for mcp) · x2 R3 (derive reconcile spec from "theo X + Y") · x1 OQ-X1-1 ("5 gian hàng" unnamed) | Not done — contract/B decisions or new capability ⇒ Open Questions / debt below. |

## 2. Verification of R1 (Context7 + live)

- Context7 `/websites/vllm_ai_en_stable` (vLLM stable, structured outputs): `has_xgrammar_unsupported_json_features` lists `multipleOf`, `uniqueItems/contains/minContains/maxContains`, unsupported string `format`, pattern+length, `propertyNames` combos, `patternProperties` combos, multi-branch `allOf` — **`$ref`/`$defs`/recursion are not in it**, so xgrammar compiles them (otherwise vLLM auto-falls back to guidance). Version of the H100 server: `unverified` (not exposed).
- **Live H100** (`google/gemma-4-26B-A4B-it`, json_schema, no credentials): (a) `probe_grammar.py` — the real Rule IR schema through the new grammar (9.7 kB with `$defs`), synthetic VN rule with `or` inside `drop_rows` and `if/then/else` inside `derive` ⇒ HTTP 200, `finish_reason stop`, answer valid against the FULL schema (0 problems) at depth 3. (b) `capture_rule.py` — the real `LLMService.complete_with_tool(json_schema_output=True)` request (gateway-built) + answer ⇒ re-recorded as fixture `llm_json_schema_recorded/vllm_json_schema_answers.json` `gateway.rule` (`_about` amended).
- Phrasings ×2 live with the new grammar: see §4.

## 3. Tests (real numbers)

- New / changed: `test_llm_json_schema_output.py` (+3: recursive grammar keeps `$defs` = `_strip_keywords(schema)` and rejects a depth-2 wrong key; non-recursive still inlined; a nested answer the inlined copy let through is now `schema_mismatch`; capability test asserts `$defs` in the grammar and the inlined `$ref`-free copy in the prompt) · `test_process_ir_governance.py` (+3: tc04/tc07 text period param re-typed; a text param not quoting the period stays text) · `test_process_ir_derive.py` (+4 question-copy cases: candidates ×3, empty list) · `test_process_ir_compose.py` (tc10 count, tc13 expectation).
- **Red-when-reverted** (one at a time, restored): grammar → `_wire_schema` ⇒ 3 red · `_quoting_period` off ⇒ 2 red · candidates variant off ⇒ 3 red. **3/3 RED.**
- **PG 5434, private template `agentos_v2_xi_tmpl`, `-n 0`**, all `test_process_ir_*`, `test_teach_compose_*`, `test_llm_*`, `test_config_llm*`, `test_guard_surfaces`, `test_teach_rec*` (107 files): **1796 passed, 0 failed** (162 s).
- A full `services/` run happened by accident (argument expansion bug in my runner; 39 min): **45 failed / 18647 passed**; the last 29 failure ids were captured. Of those, 23 non-teach ids were re-run on `iso-head` (`git archive HEAD` + same harness) and on the branch: **identical 23 red on HEAD** ⇒ pre-existing, not this branch; `test_llm_concurrency::test_stream_rejects_when_pool_full_before_first_event` passes alone on both (order-dependent). The 3 `test_process_ir_clarify` chat tests red in the full run pass in isolation and in the 107-file set ⇒ order-dependent in the full suite (debt). The other 16 failure ids of that run were not captured (not measured).
- `ruff` clean on all changed `.py`; `lint-guardrails.sh` BLOCK 0, no warning on my files; `make contracts-check` OK (no contract change); `secret-scan.sh` on the gateway files + fixture CLEAN. ui-v2 not touched. Budgets: `llm_openai_compat` 431, `llm_structured_fallback` 295, `governance` 320, `assemble` 338, tests ≤ 312 (largest branch file `test_process_ir_compile.py` 515 < 800; `extract.py` 480 < 500).
- DB cleanup: dropped exactly `agentos_v2_xi_tmpl`, `agentos_flip_v2_xi`, `agentos_flip_v2_xib`, `agentos_flip_v2_xih` (explicit names).

## 4. Expected effect (offline replays + live)

- x2 replay (`x2/replay_ir.json`, real rc1 answers) re-composed on the integrated tree: tc13 reconcile **dry-run pass** (HEAD: pending `column_missing`); tc01 reconcile `skipped_upstream_pending` (its upstream rule is the G-R1 class the new grammar targets — fixes only at decode time, so it needs a live/kind run).
- G-R1: x1's in-process simulation of exactly this change on phrasings ×2: rule questions 7 → 1, repairs 5 → 1 / 98 calls. Live phrasings ×2 with the real change (H100, 47 phrasings, PG harness, `xi/P_xi_1.json`): pass rate **0.766 / 0.766** (x1 HEAD+x1: 0.766 / 0.745; HEAD: 0.723 / 0.745); rule calls **valid 94 · repaired 2 · question 2 / 98** (HEAD+x1: valid 86 · repaired 5 · question 7). 154 s.
- G-P: tc04 (2/3 samples) and tc07 (3/3) period params typed `text` now become `date/relative M-1:SOM` ⇒ typed_params gate should rise (x1 counted 6/13).
- Note (pre-existing on HEAD, seen in both replays): `build_workflow_definition(teach_v2)` warns "wiring is ambiguous (2 dep-specs, 0 sole-outputs)" for 2-input reconcile nodes and the report after them — debt below.

## 5. Decisions

- **AD-XI-1** recursive grammar keeps `$defs`; non-recursive stays inlined — minimum wire change for the same guarantee; the tool path keeps inlining (the model reads tool params, rc1).
- **AD-XI-2** the gateway validates against the grammar it sent (now complete), the prompt shows the inlined copy.
- **AD-XI-3** G-P re-typing only when no param is date-typed (a date param already carries the period; a second text param quoting it is not silently converted).
- **AD-XI-4** candidates are a template variant (`<code>.candidates`), same mechanism as `.field` / `.spec`; no new code paths.
- Docs synced: `.kiro/steering/rules.md` §4.3 (grammar sentence) and ADR-0092 decision text (amended 2026-10-23).

## 6. Consolidated debt (orchestrator → ledger)

| Sev | Area | Source | Item |
|---|---|---|---|
| P1 | infra | gw1 | Mirror `LLM_STRUCTURED_OUTPUT_{LIGHT,STANDARD,VISION,HEAVY}=json_schema` into DevOps `env.ci` (api + worker), verify 3 layers (rules §5.10). |
| P2 | perf | x1 | Recall round = +1 `teach_ir.step` call in most sessions (+≈0.66 s, +1 ai row); revisit if p95 nears the gate. |
| P2 | perf | gw1 | json_schema calls carry the schema twice (grammar + prompt; Rule IR ≈ 7.9k prompt tokens). |
| P2 | compose | f15, x2 | A terminal pending node with 2 inputs ⇒ orphan ⇒ `COMPOSE_V2_NOT_RUNNABLE` instead of degrading (reproduced by x2 while mutating). |
| P2 | compose | xi | `build_workflow_definition(teach_v2)` "wiring is ambiguous (2 dep-specs)" for 2-input nodes (pre-existing on HEAD; "interpreter will fail-closed") — verify a 2-input reconcile actually runs end-to-end on kind. |
| P2 | eval | m3 | Pending-node dry-run fail detail not in the run record (`compose.py` fallback copy); keep `process_ir.issues` in the record. |
| P2 | lanes | m3 | `device_recon`, `mcp_onboarding` lanes not v2-aware. |
| P2 | test | gw1, xi | Pre-existing reds on HEAD (23 re-proven by xi: `test_intake_fetch_columns`×6, `test_jwks_cache`×2, `test_workflow_update_owner_gate`×2, `test_kb_*` admin gates, `test_usecase2_*`, `test_spec_workflow::…divergent_input…`, `test_time_utils_sot`, `test_v2_setup_recording_contracts`, …; gw1: `test_config_owner_split_4p`×2). |
| P3 | test | xi | Order-dependent in the full suite: `test_process_ir_clarify` chat ×3, `test_llm_concurrency::…pool_full…` (green alone). |
| P3 | clarify | x1, f15 | Clarify re-extraction runs neither the recall round nor the per-input split; a re-extracted step keeps its validator question after compose resolves it. |
| P3 | copy | f15 | Question copy in 4 places (`assemble._QUESTION_TEXT`, `prompts._QUESTION_VI`, `compile_dag._QUESTION`, `compose._DRYRUN_QUESTION`). |
| P3 | ground | x2 | Two value-overlap scorers (`_intake_join_inference` vs `ground_columns.key_counterpart`); intake gates unusable on samples. `key_type_mismatch` checks raw values. |
| P3 | eval | x1, f15 | Endpoint flips valid/invalid under batching (≥ 2 runs per comparison); report (v1, protocol v2) executable cell as n/a. |
| P3 | DRY | r45 | `teach_compose_run_v2.upload_samples` could absorb `teach_recorded_v2.upload_files`. |

## 7. Open questions / requests

1. **OQ (B) — x1 OQ-X1-1**: "5 gian hàng" with no names ⇒ keep the `map_items` question (update golden tc04) or seed N placeholder rows?
2. **OQ (B / contract) — x2 R2**: IR `Source.tool` (catalog id) so an `mcp`/`api` source compiles via `_mcp_compose.build_mcp_read_skill`; tc05 "tải sổ phụ … từ phần mềm kế toán" is a download (source call should classify it `device_recording`).
3. **x2 R3** (derive a reconcile/join spec from "theo X + Y" via `ground_columns.pair_keys`) — new capability, needs a spec row.
4. Orchestrator: deploy `api worker` on kind and re-measure golden v2 / held-out v2 ×3 + phrasings (expected: rule questions/repairs ↓, tc13 reconcile pass, typed_params ↑); spec sync AD-XI-1…4; `git add` of: `services/runtime/ai/llm_openai_compat.py`, `llm_structured_fallback.py`, `process_ir/governance.py`, `process_ir/assemble.py`, tests `test_llm_json_schema_output.py`, `test_process_ir_governance.py`, `test_process_ir_derive.py`, `test_process_ir_compose.py`, fixture `llm_json_schema_recorded/vllm_json_schema_answers.json`, `.kiro/steering/rules.md`, `docs/roadmap/decisions/0092-structured-output-capability-per-tier.md`, this handoff.
