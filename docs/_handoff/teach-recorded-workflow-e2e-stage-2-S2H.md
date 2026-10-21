# teach-recorded-workflow-e2e — Stage 2 · S2-H (T-8: R-2 composer, R-9 rules by chat, R-14 narrative; TD-0931, TD-0932)

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` (uncommitted, nothing staged)

Harness components: **Orchestration + Context** (composer emits the S1-C map DSL; the per-item
list and typed params are proposals = data), **Validation** (rule check + dry run; narrative
number verifier; every param proposal passes `recording_params.validate_schema`), **Security /
Governance** (narrative: redaction fail-closed, guard in+out fail-closed; person confirms a rule
on measured numbers), **Observability** (`ai_invocations` feature `run.summary`,
`agentos_run_summary_total` via `attach_narrative`).

## Files

| File | Change |
|---|---|
| `services/runtime/ai/_device_map.py` | **new** (196) — `iterate_of` (repair, never guess), `build_map_group` (body device fetch + `map` node + `merge` concat consumer), `param_proposals` (date range ⇒ `date` + `relative` `M-1:SOM`/`M-1:EOM`; iterate key ⇒ `enum`/`iterate`; each checked by the ONE validator with a placeholder bind), `param_set_proposal` (`WorkflowParamSetPut` body) |
| `services/runtime/ai/_compose_sources.py` | **new** (196) — source branches: one-shot source or map group, then the source's own prep ops (`detailed_operations[].applies_to`, kinds transform/aggregate/detect) via `op_to_skill` + `synthesize_op_params`; `headers_by_output_ref` moved here from `team_compose` |
| `services/runtime/ai/team_compose.py` | uses `compose_source_branches`; main chain composes the analysis WITHOUT prep ops; cards carry branch proposals (`_card_from_spec(extra=)`) — 471 → 439 LOC |
| `services/runtime/ai/_mcp_compose.py` | `NOTIFY_CONFIG = {channel: fptchat, recipients: [owner]}` on the notify node `data.config` + card `config_draft` |
| `services/runtime/ai/_device_source.py` | `device_card_config` + `proposed_effect` (`read` for download-only, `write` for a form submit) — TD-0931 |
| `services/runtime/ai/_job_analyzer_schema_parts.py` | data source `iterate {key,label,values[{label,value}]}` + `params[{key,label,type,format,range}]` (device_recording only) |
| `services/runtime/ai/job_analyzer.py` | `detailed_operations[].applies_to` |
| `services/runtime/ai/teach_rule_check.py` | **new** (175) — `check_rule(op, frame)`: kind ∈ {transform, derive_column, aggregate} → `validate_skill_spec` → `referenced_columns` ⊆ sample header → run on the real `operations` registry → non-empty → changes something; returns rows before/after + ≤ 3 affected rows; failures named (`kind_unsupported, op_invalid, column_missing, op_failed, result_empty, no_effect`) |
| `services/runtime/ai/teach_rule_tool.py` | **new** (198) — chat tool `check_rule` (read-only on the draft): `ready` (dry run) / `ask` / `gap`; ask-backs counted per (skill, sentence) in session `rule_clarify`; > 3 ⇒ `rule_gaps[]` entry `status: "chưa biểu diễn được"` |
| `services/runtime/ai/chat_worker.py`, `chat_worker_tools.py`, `chat_worker_contract.py`, `_chat_worker_prompt.py` | tool offered (`+ RULE_TOOLS`), dispatched (`TOOL_EXECUTORS.get(name) or RULE_TOOL_EXECUTORS.get(name)`), PII-bearing (sample rows redacted with the turn map), VN summary line, 2 prompt rules (iterate / applies_to; check_rule before applying) — `chat_worker_tools.py` 497 ≤ 500 |
| `services/runtime/ai/run_summary_narrative.py` | **new** (219) — see R-14 below |
| `services/runtime/ai/guard/__init__.py` | `SURFACE_RUN_SUMMARY = "run_summary"` → `services.runtime.ai.run_summary_narrative` in `CONVERSATIONAL_SURFACES` |
| `services/runtime/ai/llm_feature_tier.py` | `"run.summary": "light"` |
| `services/runtime/run_summary.py` | `finalize` calls `narrate(...)` after the deterministic row is published (only line added) |
| `services/runtime/skills/recording_lifecycle.py` | TD-0932: `_keep_stored_effect` |
| tests (new) | `test_teach_rec_compose.py` (9), `test_teach_rec_compose_effect.py` (6), `test_teach_rec_rules.py` (11), `test_teach_rec_narrative.py` (12) |
| tests (existing, edited — behaviour of a module I own changed) | `test_guard_surfaces.py` (`OUTPUT_GUARD_MODULES` + `run_summary`); `test_teach_rec_steplist_api.py` (param case `({}, None)` → `({}, "read")`, TD-0932) |
| fixtures (new, synthetic) | `services/tests/fixtures/teach_recorded/compose_analysis.json` (8-step, e-invoice-shaped — TEST ONLY), `…/generic_warehouse/compose_analysis.json` (second domain) |

No route change (`routes_teach*.py` untouched): the rule turn rides the existing teach chat.

## Contracts / shapes for consumers (T-9 Portal, T-10 Cowork, T-11/T-12)

- **Draft graph** (`current_graph`): a map is `{"id": "<body>_map", "type": "map", "data": {label, desc, body: "<body>", concurrency: 1, collect: "list", on_item_error: "fail"}}` (no `over` ⇒ `param_set_id: null`, resolved by the active list at run start, AD-S1C-2). Edges: `<map> → <body>` (containment, dropped by the compiler) and `<map> → <body>_merge`. The body node is still in `nodes` — **render it inside the map**, not as a top-level step.
- **Body card** `config_draft` (device step of a map): `step_key`, `access_method: device_recording`, `proposed_effect`, `recording_id: rec_pending_…`, `map_step_id`, `param_set_proposal {map_step_id, login_policy: "fresh", rows: [{label, values: {<iterate key>: value}}]}` (= `WorkflowParamSetPut` minus row_key — PUT it to `/workflows/{wf}/param-sets/{map_step_id}` once the workflow exists; the map fails `MAP_EXPANSION_FAILED` at run start without an active list), `param_proposals[]`.
- **`param_proposals[]`** items = v2 param shape (`key,label,type,format,enum_values,required,mode,default,min,max`) WITHOUT `bind`/`check` — the editor adds `bind {step_seq, field}` after recording, then `PUT /recordings/{id}/params`. Date range ⇒ `mode: relative`, `default: {"relative": "M-1:SOM" | "M-1:EOM"}`; iterate key ⇒ `type: enum, mode: iterate, enum_values`.
- **`proposed_effect`** (`read` | `write`) on every device card: a proposal for the "Loại thao tác" field; nothing writes `skill_recordings.effect` until the person confirms (TD-0931).
- **Notify card** `config_draft = {channel: "fptchat", recipients: ["owner"]}`; node `data.config` same ⇒ compiles to `notify_send` with that config.
- **Chat tool `check_rule`** input `{skill_id, sentence, operation?|question?, sample?}` → `{status: ready, rule_key, sentence, operation (+description = sentence), ok, rows_before, rows_after, affected_rows[≤3], missing_columns}` | `{status: ask, reason, detail, attempt, max_attempts: 3, …}` | `{status: gap, …}`. Session keys `rule_clarify {key: n}`, `rule_gaps [{key, skill_id, sentence, reason, status: "chưa biểu diễn được", at}]` (top-level draft keys ⇒ a `draft_patch` event). Applying stays `apply_requirement_change`.
- **Narrative**: tenant_config `run_summary.narrative_enabled` (`true|1|yes|on`; default OFF). `run_result` card / `RunResultEvent.narrative_status` ∈ `none|held|verified`; text only when verified (unchanged contract).

## R-2 acceptance (unit, no LLM)

`test_r2_eight_step_description_gives_eight_nodes_wired_correctly`: the 8-step description's
analysis double ⇒ **8 top-level nodes** = 1 map (wrapping a device fetch body) + 1 one-shot
device fetch + 6 server nodes (merge, transform ×2 per source, reconcile, report, notify);
edges map→merge→prepA→reconcile←prepB←single, reconcile→report→notify; reconcile compares the
two prepared branches; merge reads the body output by name, `on_missing_part: fail`. Counting
rule: a map's body runs inside the map, so it is not a top-level node (the graph has 9 node
objects). Compile + run-start expansion from the proposed list ⇒ 3 device children with the
row values, merge `expected_parts = 3`. Same skeleton from `generic_warehouse`.

## R-14 narrative flow (`run_summary_narrative.compose`)

off ⇒ nothing · facts = workflow name + deterministic table only · redact (`generic/run.summary`,
regex identity, no NER; fault ⇒ `none`) · `guard.check_input` (block/fault ⇒ `none`, no model
call) · `LLMService.complete(feature="run.summary", model_tier="light", max_tokens=300,
timeout=20 s, temperature 0.2)` — no `response_format`, fault ⇒ `none` · verifier: every
number (shared `eval.grounding` parser; dotted thousands, ranks; ANY percentage) ∈ table numbers,
else `held` · unresolved token ⇒ `held` · `guard.check_output` (block/fault ⇒ `held`) ⇒
`attach_narrative(verified|held)`.

## Tests (PG 5434, `-n 0`, worker `teach_s2h`)

- New: 38 passed (compose 9, effect 6, rules 11, narrative 12).
- Mutation (15 mutations, each restored): iterate branch, prep split, notify config, relative
  defaults, column check, no-effect check, empty check, gap counter, verifier, output guard,
  input guard, tenant switch, finalize hook, `_keep_stored_effect`, `proposed_effect` → **15/15 red**.
- Regression: every test importing a module I changed (team_compose/composer, `_mcp_compose`,
  `_device_source`, job analyzer, chat_worker*, guard, run_summary, recording_lifecycle,
  step_recordings, teams propose/chat) + `test_teach_rec*`, `test_teach_device*`,
  `test_device_action_step`, `test_mcp*` = 103 files, 3 chunks: **1759 passed, 8 skipped,
  0 failed** (incl. `test_guard_surfaces.py`, `test_coherence_p2b/p6a/p6b`, `test_team_composer`,
  `test_platform_context`, `test_teach_rec_summary`, `test_teach_rec_steplist_api`). No
  pre-existing red hit in this set.
- `ruff check` clean on all changed files; `lint-guardrails.sh --staged` (temporary index of my
  files): PASSED, 1 warning on a pre-existing line (`job_analyzer.py:178`); `secret-scan.sh
  --staged` CLEAN.

## Decisions (autonomous, for spec §D-19)

- **AD-S2H-1** Map signal = `iterate` on a device_recording source (new analysis field). The
  legacy N-source `recording_group` shape still composes N device steps: the `device_recon`
  lane (`scripts/e2e/fixtures/device_recon/analysis.json`) depends on it — debt D-S2H-1.
- **AD-S2H-2** Per-source rules = `detailed_operations[].applies_to` (single-input kinds only);
  anything else stays on the main chain (never dropped).
- **AD-S2H-3** Map list + typed params are proposals on the body card (`config_draft`), not DSL
  — the stored map node keeps exactly the S1-C shape; the list lives in `workflow_param_sets`
  once the person saves it.
- **AD-S2H-4** `check_rule` is read-only; the confirmed op is applied through the existing
  `apply_requirement_change` door (no second edit path). Rule kinds checked by dry run:
  transform / derive_column / aggregate (fan-in merge/reconcile are composer structure).
- **AD-S2H-5** "max 3 turns" = 3 ask-backs per (skill, sentence); the 4th miss records the gap.
- **AD-S2H-6** Narrative default OFF per tenant (`run_summary.narrative_enabled`) — sending run
  facts to a model is a data decision (ADR-0057; local overlay still points at an external
  endpoint, TD-0306). Metadata `dataset_kind: synthetic` + redacted input, as every other
  platform conversational feature (`chat_worker`, `kb_answer_progressive`).
- **AD-S2H-7** New guard surface `run_summary` (both directions, fail-CLOSED). Rule turns are
  `teams_chat` turns — already guarded, no new surface.
- **AD-S2H-8** TD-0932: keep the stored class when no kept step carries a mark; a stored `write`
  that lost its commit point stays NULL (write, fail-closed) instead of raising in
  `save_step_list` (the route only maps `prepare_step_list` errors to 422).

## Debt (orchestrator: ledger)

| # | Sev | Area | Description | Proposed fix |
|---|---|---|---|---|
| D-S2H-1 | P2 | ai/teach | `recording_group` (N copied device steps) still composes alongside `iterate` (map) | migrate the `device_recon` lane fixture to `iterate` + a param-set PUT, then fold `recording_group` onto the map |
| D-S2H-2 | P2 | ai/teach | `apply_requirement_change` does not verify the op was `check_rule`-ready (the confirm is a conversational HITL step) | bind apply to a stored `rule_key` + re-check at apply |
| D-S2H-3 | P3 | ai/teach | ask-back counter keys on the sentence text: a paraphrased sentence restarts the count | key on (skill, rule slot) once the Portal shows a rule draft |
| D-S2H-4 | P3 | config | `run_summary.narrative_enabled` has no admin UI (memory: admin UI for config) | admin settings panel |
| D-S2H-5 | P3 | ai | `teach_rule_tool` reuses private api helpers `_teams_trial_fixtures._slot_frames_and_index` / `_v2_setup_derive._slot_map` | promote to a public sample-rows reader |
| D-S2H-6 | P3 | ai | `chat_worker_tools.py` at 497/500 LOC | split the mutating executors out when next touched |

## REQUESTS TO OTHER OWNERS

1. **T-9 Portal (S2-I1/I2)**: render a `type: "map"` node with its `data.body` inside it (body
   is not a top-level step); pre-fill the param-set form from `config_draft.param_set_proposal`
   and PUT it after activation; pre-fill the param editor from `param_proposals` (add `bind`);
   pre-select "Loại thao tác" from `proposed_effect` (still the person's click); show
   `rule_gaps[]` ("chưa biểu diễn được") on the teach rules panel.
2. **T-10 Cowork**: same map rendering in the draft view if it shows the graph.
3. **T-11 lane**: to see a narrative, `tenant_config run_summary.narrative_enabled=true` for the
   lane tenant; the "wrong number ⇒ held" acceptance needs a model double or a tolerant check.
4. **T-12 golden (independent agent)**: the analyzer schema now has `iterate`, `params`,
   `applies_to` — structural scoring can count top-level nodes as here (map body inside the map).

## Versions

No new dependency. pandas 2.3.3, jsonschema 4.26.0, prometheus_client 0.26.0 (unchanged).
Context7: n/a (no new library API) — `unverified` not needed.
