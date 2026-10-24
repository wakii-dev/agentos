# teach-compose-v2 — gw1: structured output as a per-tier capability (OQ-2 resolved, ADR-0092)

> 2026-10-23 · agent gw1 · worktree `tmp/wt-golden`, branch `feat/v3-teach-compose-golden` · nothing committed, no kind deploy
> (orchestrator measures). Input: rc1 handoff R1 (Rule IR malformed — no grammar enforcement on forced tool calls).

## 1. Location (rules §13.1)
- Harness: **Tool** (gateway wire) + **Validation** (validate answer vs sent schema) + **Observability** (metric).
- Canonical path reused: `LLMService.complete_with_tool` (the structured entry every caller uses) →
  `llm_structured_fallback` (TD-0310 module) → `llm_openai_compat._wire_schema` (the same self-contained wire copy as
  tool `parameters`, rc1 AD-RC1-1). Config in `config_llm.get_llm_tier_config` beside `extra_body`. No second path.

## 2. Files changed
| File | Change |
|---|---|
| `services/api/config_llm.py` | `LLM_STRUCTURED_OUTPUT_<TIER>` → `get_llm_tier_config(...)["structured_output"]` ∈ `none` (default) \| `json_schema`; unknown ⇒ `ValueError` (private `_llm_structured_output`, so the config-split re-export contract is untouched). 364 LOC |
| `services/runtime/ai/llm_structured_fallback.py` | `complete_json_schema` (json_schema mode), `json_schema_response_format`, `wire_response_format`, `tool_path_input` (TD-0310 path + `mode=tool` metric), `_record`. 292 LOC |
| `services/runtime/ai/llm_service.py` | `complete()` passes `response_format` to `_invoke_openai_compat`, which sends it only via `wire_response_format` (json_schema + capable tier, else stripped as before); `complete_with_tool(json_schema_output=False)` new opt-in; body uses the helpers + `dataclasses.replace`. 500 → **480** LOC |
| `services/runtime/ai/metrics.py` | `agentos_llm_structured_output_total{feature,mode,outcome}` (fallback counter unchanged) |
| `services/runtime/ai/process_ir/extract.py` | `_call` passes `json_schema_output=True` (only opted-in caller) |
| `infra/helm/agentos-{api,worker}/values-local.yaml` | `LLM_STRUCTURED_OUTPUT_{LIGHT,STANDARD,VISION,HEAVY}: "json_schema"` (H100; not guard/decision) — needs `--helm` deploy |
| `.kiro/steering/rules.md` + `rules.en.md` | §4.3 rewritten + §4 gate item 3 |
| `docs/devops-deployment/agentos-v3-environment.{md,html}` | env key row + paragraph + key index (DevOps doc) |
| `docs/roadmap/decisions/0092-structured-output-capability-per-tier.md` | new ADR (0092 free locally, on remotes and in sibling worktrees) |
| `docs/specs/teach-compose-v2.html` | one appended D-18 row **AD-GW1-1** (task-mandated; no other spec edit) |
| `services/tests/test_llm_json_schema_output.py` (new, 16 tests) · `services/tests/fixtures/llm_json_schema_recorded/vllm_json_schema_answers.json` (new) | |
| v3 `CLAUDE.md` | not changed — it does not state the rule (grep) |

## 3. Contract / shapes
- Wire (json_schema mode): `{"response_format":{"type":"json_schema","json_schema":{"name":<[A-Za-z0-9_-]{1,64}>,"strict":true,"schema":<_wire_schema(tool.input_schema)>}}}`, **no `tools`/`tool_choice`**, user prompt + `_schema_prompt_suffix` (same JSON-only instruction as the TD-0310 retry, with the wire schema).
- Engaged only when: caller `json_schema_output=True` AND tier provider `openai_compat` AND `structured_output == "json_schema"` AND exactly one tool. Otherwise: byte-identical forced-tool path (+ `mode=tool` metric).
- Result: `LLMResponse.tool_input` = parsed object iff it parses AND validates (`Draft202012Validator`) against the sent schema; else `None` with outcome `unparseable` | `truncated` (finish_reason=length) | `schema_mismatch`, warning log with problem paths only (no content). No fallback to tools.
- `wire_response_format` never forwards `json_object` (scoring judge unchanged on a capable tier).

## 4. Probe on the H100 vLLM (synthetic prompts, no credentials; scripts `scratchpad/gw1/probe*.py`, `capture_gw.py`)
| request | result |
|---|---|
| source, response_format only | valid, 0.5 s |
| Rule IR, response_format only | **constrained but runaway**: reaches required `measures[].as` it did not plan, grammar forbids `}`, pads `\n   ` to max_tokens (2500, finish=length) |
| + `structured_outputs.disable_any_whitespace` / `whitespace_pattern` (per request) | 400 when combined with response_format; ignored when put in `structured_outputs.json` — not controllable per request on this server |
| **Rule IR, response_format + schema in prompt** | **valid & semantically right** (`drop_rows Trạng thái == 'Huỷ'`, `aggregate sum … as`), 0.5 s, 79 output tokens, 7921 prompt tokens |
| through the gateway (`LLMService.complete_with_tool(json_schema_output=True)`) source + rule | both valid; recorded in the fixture (`gateway.*`), plus the runaway (`runaway_without_schema_in_prompt`) |

Context7: `/websites/vllm_ai_en_stable` — `response_format.json_schema` maps to `StructuredOutputsParams(json=…)`; `disable_any_whitespace` is an engine-config option (xgrammar/guidance). Server version: not exposed (`/version` 404) — `unverified`.

## 5. Tests (PG 5434, private template `agentos_v2_gw1_tmpl`, `-n 0`)
- New `test_llm_json_schema_output.py`: **16 passed**. Red-when-reverted (verified by temporary edits): wire stripping always → 2 red; schema-in-prompt removed → 1 red; validation removed → 1 red; extract opt-in removed → 1 red; config tests red without the config key.
- Gate set (`test_llm_*`, `test_process_ir_*` incl. rc1 recorded-endpoint, `test_guard_*`, `test_kb_table_planner`, `test_kb_structure*`, `test_ai_gateway`, `test_scoring_llm_dispatch`, `test_intake_extractor`, `test_teach_rec_r4c/r6i*`, `test_teach_compose_*`, `test_config_sot*`, `test_sot_guard`, `test_analysis_refiner_gateway`): **1421 passed, 0 failed**.
- Extra (`test_config_owner_split_4p`, `test_scoring_vision`, `test_builder_copilot`, `test_directive_parser`, `test_spec_edit_proposer`, `test_onboarding_analyzers_llm`, `test_intake_semantic_coverage`): 269 passed, **2 failed — pre-existing at HEAD** (`git show HEAD:`): `get_mcp_transport` (config_integrations) not re-exported by `config_infra`; `config_infra.py` = 442 LOC > 400 headroom test. Not caused by gw1.
- `ruff` clean; `lint-guardrails.sh` (whole repo) no BLOCK; `secret-scan.sh` on the fixture CLEAN. Budgets: all files under budget (llm_service 480/500).

## 6. Decisions
- **AD-GW1-1** (spec row added): OQ-2 = per-tier capability + per-call opt-in; standard `response_format` json_schema, not vLLM `structured_outputs` extra_body.
- **AD-GW1-2** schema also shown in the prompt in json_schema mode (grammar constrains, prompt informs) — measured necessity (runaway above).
- **AD-GW1-3** a mismatch/unparseable/truncated answer is dropped (None) and counted; no silent fallback to the tool path (the caller's repair/question flow handles it — degrade-to-resolvable).
- **AD-GW1-4** getter kept private (`_llm_structured_output`); public surface = the tier-config dict key.
- **AD-GW1-5** guard/decision tiers not flagged (no opt-in caller; capability on E4B not measured).

## 7. Debt / requests (orchestrator writes the ledger)
- **TD (P1, infra/DevOps): mirror `LLM_STRUCTURED_OUTPUT_{LIGHT,STANDARD,VISION,HEAVY}=json_schema` into DevOps `env.ci` for api AND worker** (`ci-configuration/bo/{api,worker}.git`); until then CI runs as `none` (unchanged v2 R1 behaviour). Verify the 3 layers per rules §5.10.
- TD (P2, test): pre-existing reds `test_config_owner_split_4p::{test_every_carved_name_is_re_exported_by_the_owner (get_mcp_transport), test_the_owner_keeps_headroom_for_package_4a (442>400)}` — red at HEAD.
- TD (P3, perf): json_schema calls carry the schema twice in effect (grammar + prompt; Rule IR ≈ 7.9k prompt tokens) — revisit with a shallower Rule IR (rc1 R1 alt).
- REQUEST: orchestrator deploy `--helm api worker` on kind (overlay keys) and re-measure golden v2 + phrasings; watch `agentos_llm_structured_output_total{mode="json_schema",outcome!="ok"}`.
- REQUEST: sync tracker/ledger/spec §Tasks for OQ-2 (spec OQ table row still says "Đề xuất" — I did not edit it).
- **Incident to report:** cleanup query matched `%gw1%` and also dropped `agentos_flip_gw1`, `agentos_flip_gw10…gw14` (generic xdist worker DBs, possibly another session's), after terminating their backends. Any concurrent `-n` run on 5434 using those workers may have failed; they are re-cloned from the template on the next run.
