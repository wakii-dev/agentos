# teach-compose-v2 — Stage 3 rc1 (root cause of "every v2 path fails on kind")

> 2026-10-23 · agent rc1 · worktree `tmp/wt-golden`, branch `feat/v3-teach-compose-golden` · nothing committed.
> Written BEFORE the fix (rules §13.3 steps 1–3); §Fixes / §Results are appended after.

## 1. Reproduction (evidence, all read-only)

| Surface | Symptom (flag `teach.compose_v2` ON) | Source |
|---|---|---|
| lane `teach_recorded`, `teach_recorded_generic` | `T-1 … top=[] maps={}` → "proposal shape wrong" | `tmp/e2e-local/20261023-031214-93496/teach_recorded*.log` |
| lane `device_recon` | `T propose` FAIL, then `RuntimeError: coroutine raised StopIteration` | `device_recon.log`; the StopIteration is the lane's own `next(k for k in keys …)` (`scripts/e2e/device_recon_e2e.py:166`) on an empty device-card set, raised inside `async scenario_teach` — a consequence, not an async bug in the product |
| lane `mcp_onboarding` | 5/7 — draft has no `[data-step-system="read"]` step | `mcp_onboarding.log` |
| golden v2 ×3 / held-out v2 ×3 | draft-strict 0.1594 / 0.0000, executable-strict 0.0000 / 0.0000 | `teach_compose_report --mean` on `tcv2s3/runs/{g,h}-v2v2/run-{1,2,3}` |
| rule phrasings (worker pod) | 47 × 3, rate 0.0 — every row `error: "no step frame"` | `tcv2s3/runs/phrasings.json` |

Golden proposals (all 6 v2 runs, `results.jsonl`): every proposal is the notify card alone plus pending
cards whose reason is **`schema_invalid`** on whole element kinds — per run e.g. step 21/23, source 20/23,
output 15, param 9, notification 8 (held-out: source 21–22/24, step 20–22, notification 13–16, output 10–12,
approval 2–3). No other pending reason occurs. Counter `agentos_teach_ir_extract_total` on the api pod:
source valid 61 / question 491; step valid 22 / question 159 / repaired 3; output 73/111; notification
282/270; param 433/119; approval 525/27 ("valid" here is mostly an empty `items` list — the 12-token answers
in `phrasings.err`).

api log (`services.runtime.ai.process_ir.extract`, "schema-invalid after repair") — the model's answers:
`evidence: "[0, '…']"` (a string), `turn: '0'`, `turn_index`, `index`, `source_type` / `acquire: {method:…}`,
`format: 'Excel/File'`, `name` missing, ids `hoa_don_file`, `date_range`, `summary_message`.

## 2. Live probe on kind (one synthetic request, real gateway → vLLM `google/gemma-4-26B-A4B-it`)

Script `scratchpad/rc1/probe.py` / `probe2.py` (under the kind lock, through `LLMService.complete_with_tool`,
the platform's own configured tier — no other credential used):

| wire `parameters` | tool_choice | param answer | source answer |
|---|---|---|---|
| as sent today (`{"items":{"$ref":"#/$defs/…"}}, "$defs":{…}`) | `"required"` | `{description,name,type}` — 4 problems | `{evidence:"[0, '…']", source_type}` — 4 problems |
| same | named function | identical garbage | identical garbage |
| **`$ref` inlined** (self-contained) | `"required"` | `{id, param:{key,label,type,…}, evidence:[{turn:0, quote}]}` — **1 problem: id pattern** | `{id, acquire, evidence, map_over{over_param,values,expected_parts}, name}` — **1 problem: id pattern** |

## 3. Failure groups → root cause by layer

### Group A — the model never sees the element's fields (≈ 100 % of `schema_invalid`)
- **Failure:** every element kind of every v2 request fails the schema twice (ask + repair) ⇒ whole kinds become
  `schema_invalid` questions ⇒ empty graph (lanes `top=[]`, device cards missing, no read step, golden 0.00,
  phrasings "no step frame").
- **Root (layer = Tool / gateway wire translation):** `services/runtime/ai/llm_openai_compat.py:51`
  `_wire_schema` (via `anthropic_tools_to_openai`, line 72) copies the tool `input_schema` to the OpenAI
  `parameters` **with its local `$ref`/`$defs` intact**. v2 is the first caller whose tool schema is a
  `$defs` graph (`process_ir/prompts.py::element_schema` / `rule_schema` wrap `{"items":{"$ref":…}}` around
  the contract defs). The vLLM endpoint (Gemma chat template + its tool-call path) renders/constrains only
  what is reachable without resolving `$ref`: the model sees an array of opaque items and guesses the shape
  from the prose of the system prompt ("the turn index and a VERBATIM quote" ⇒ `turn_index`). No grammar
  enforcement on these fields either (else `turn:'0'` could not occur).
- **Why not caught:** every v2 unit test (`test_process_ir_extract.py:86`, `test_process_ir_compose.py:122`,
  clarify) fakes `LLMService` at the `raw_response.tool_input` level with a schema-conformant dict, so the
  wire translation and the provider's view of the schema are never exercised; the gateway test
  (`test_llm_openai_compat_tool_choice.py`) only covers keyword stripping on flat schemas. No test crosses the
  boundary *tool schema → wire → model answer → extract* with a real answer.

### Group B — element ids that do not carry the contract prefix (residual after A)
- **Failure:** with A fixed the answers are shape-correct, but ids are free snake_case (`hoa_don_file`,
  `month_selection`) ⇒ `id … does not match '^src_[a-z0-9_]+$'` ⇒ schema_invalid again.
- **Root (layer = Validation / extract):** `process_ir/extract.py::_ask_once` validates the raw answer against
  a schema whose `id.pattern` makes the **model** responsible for a platform identifier. Ids are not facts
  (`extract._NOT_FACTS` already excludes them from the vote; `_unique_ids` already rewrites them) — the
  harness owns their form, but only de-duplicates instead of minting the prefix. The endpoint does not
  enforce `pattern` (probe: pattern ignored with an inlined schema).
- **Why not caught:** doubles hand-write `src_…` ids.

### Group C — not product: eval/lane harness
- `tc21` (g run-1): `401 invalid token: Signature has expired` mid clarify — runner token outlived its TTL.
- held-out run-2: `429 upload limit exceeded (50/day)` ×4 — the runner's quota reset (`kind.sh`) does not
  cover a case that uploads several files; and `503 DEPENDENCY_UNAVAILABLE` from the **v1** analyzer
  (`from-requirement`, `analyze_requirement` repair failures) — also present in `h-v1v2` (pre-existing,
  composer-independent).
- `device_recon` `StopIteration`: lane `next()` without default on an empty device set (consequence of A).

### Hypotheses checked and rejected
- Async/sync coroutine misuse in the compose path: no — the only StopIteration is the lane's `next()`;
  `propose_v2` returned HTTP 200 for every golden case.
- Persisted draft shape vs Portal/lane reader: the persisted proposal is consistent (notify card + pending
  cards); it is empty because extraction produced nothing (A/B). Re-checked after the fix (§Results).
- Dry run with no frames ⇒ everything empty: the dry run never got steps; not an independent cause.

## 4. Fix plan (one fix per group, generic tier)
- **A →** gateway: `_wire_schema` sends a **self-contained** schema — local `$ref` resolved from the root
  `$defs` (recursion cut at re-entry with a described placeholder; the in-app validator keeps checking the
  caller's full schema — guarantee moves to Validation, never disappears, same principle as the keyword strip).
  Every openai_compat tool caller benefits; anthropic path unchanged.
- **B →** extract: the harness mints element ids — an id that does not match its contract pattern is
  rewritten to `<prefix>_<ascii snake>` (fallback `<prefix>_<n>`) before validation, and references to a
  rewritten id inside the same answer (step `inputs`) follow; pattern stays in the contract (fail-loud check
  of the final IR unchanged).
- Test: real route `POST /teach/{sid}/propose` + real PG persistence + real gateway (`LLMService` →
  `invoke_openai_compat`) with the HTTP endpoint replaced by a **recorded cassette** of real vLLM answers
  (captured on kind, synthetic request) that, like the real endpoint, answers the `$ref` form with the
  recorded ref-blind answer — red when A or B is reverted.

---

## 5. Fixes (applied, not committed)

| Group | Layer | Change | Files |
|---|---|---|---|
| A | Tool / gateway | `_wire_schema` = `_inline_refs` (local `#/$defs/…` inlined from the root `$defs`, `$defs` dropped, recursion expanded once then a described placeholder) + the existing keyword strip (`_strip_keywords`). All openai_compat tool callers; anthropic path untouched; caller schema not mutated | `services/runtime/ai/llm_openai_compat.py` |
| B | Validation / extract | `prompts.id_prefix(element)` reads the prefix from the contract `id.pattern` (fail loud if the pattern form changes); `prompts.mint_ids` keeps a valid id, re-prefixes another from its ascii slug (else its position), step `inputs` follow a re-minted id of the same answer; called on the answer AND the repair answer in `extract._ask_once` before validation | `process_ir/prompts.py`, `process_ir/extract.py` |
| C-eval | eval harness | `TeachClient.sse` re-logins once on 401 like `call` (tc21 "Signature has expired") | `services/runtime/ai/eval/teach_compose_run.py` |

Decisions: **AD-RC1-1** the wire copy of a tool schema is self-contained (guarantee stays in the in-app validator, as with the keyword strip). **AD-RC1-2** element ids are minted by the harness, never a reason to fail an element kind (ids are not facts). **AD-RC1-3** the recorded-endpoint test answers the `$ref` form with the recorded ref-blind answer — that is the observed real behaviour, the reason the test turns red on revert.

## 6. Tests (PG 5434, private template `agentos_v2_rc1_tmpl`, `-n 0`; DBs dropped afterwards)

- New `services/tests/test_process_ir_recorded_endpoint.py` — real route `POST /teach/{id}/propose` + real gateway
  (`LLMService` → `invoke_openai_compat` → tool translation) + extract/assemble/compile/dry run + PG persistence; only
  the HTTP endpoint is a cassette of **real vLLM answers** (`services/tests/fixtures/teach_compose_v2_recorded/
  vllm_extract_answers.json`, tc13 + tc01, synthetic golden data, both wire forms, captured on kind via
  `scratchpad/rc1/capture_{old,new}.py`). **Red when reverted:** A reverted ⇒ `sources == []`; B reverted ⇒ `sources == []` (ids rejected).
- `test_llm_openai_compat_tool_choice.py`: new `test_wire_schema_is_self_contained_refs_inlined_recursion_cut_once`; the
  keyword-strip test now reaches its `$defs` entry through a `$ref` (its old `wire["$defs"]["x"]` assertion encoded the bug).
- `test_process_ir_extract.py::test_mint_ids_gives_the_contract_prefix_and_step_inputs_follow`.
- `test_teach_compose_golden_score.py::test_runner_sse_turn_logs_in_again_when_the_token_expires` (red when reverted: verified).
- Regression set (process_ir, teach_compose, teach_rec*, guard_surfaces, trial*, activate, chat_worker*, teams_chat, llm_*,
  ai_gateway, intake_fetch_columns): **7 failed, 1993 passed** — 6 × `test_intake_fetch_columns` (pre-existing, s2i baseline)
  + `test_llm_concurrency::test_stream_rejects_when_pool_full_before_first_event` (passes alone 7/7 and with
  `test_llm_service`; order/timing-dependent; NOT proven on a clean baseline — ledger candidate). `ruff` clean.

## 7. Results on kind (lock held 04:30:59–05:33:08; deploy api worker ui-v2 bff; MD5 OK on api+worker for the 4 changed runtime files)

Lanes (`tmp/e2e-local/20261023-043216-5973`, v2 ON fptshop): teach_recorded 9/11 · teach_recorded_generic 9/11 ·
mcp_onboarding 5/7 · device_recon 2/4 — **unchanged**. v2 OFF (`…-043413-6395`): teach_recorded **55/55**, generic **55/55**.

Golden v2 (`scratchpad/rc1k/runs/{g,h}/run-{1,2,3}`, `teach_compose_report --mean … --gate-composer v2`):

| set | draft-strict mean (min) | executable-strict mean (min) | lenient | rule coverage | gate |
|---|---|---|---|---|---|
| cases_v2 (before rc1) | 0.1594 | 0.0000 (0.0000) | 0.5724 | 0/0 | FAIL |
| cases_v2 (after) | 0.1884 (0.1739) | **0.0000 (0.0000)** | 0.6881 | 3/81 = 0.037 | FAIL |
| heldout_v2 (before) | 0.0000 | 0.0000 | 0.5937 | 0/0 | FAIL |
| heldout_v2 (after) | 0.1944 (0.1667) | **0.0000 (0.0000)** | 0.7699 | 1/80 = 0.0125 | FAIL |

Gate (mean ≥ 0.9 draft & executable, min ≥ 0.87 exec): **FAIL**. Phrasings (worker pod, 47 × 3): rate **0.0** — all 141 rows
`no step frame`. Kind-level `schema_invalid` questions went from ~100 % of cases to 2 (run 1); 37 element-level remain.
h-run-3: 3 × `429 sessions 100/h` (runner quota reset threshold, harness). `inv.csv` = 4590 rows (`rc1k/runs/inv.csv`).

## 8. Residuals (2-attempt rule ⇒ stop; each needs a decision, not another patch)

| # | Group | Evidence | Layer / root | Proposed owner/decision |
|---|---|---|---|---|
| R1 | **Rule IR answers malformed** (dominant: rule coverage 4/161; `pending_after_answers` 17/23, `questions_answered` 16/23 — the clarify re-extraction hits the same wall) | live probes (`rc1/probe3.py`): `{"drop_rows":{"drop_rows":…}}`, `{"drop_rows":{"arg":…}}`, `{"normalize":{"normalize":…}}`, invalid keys `"{normalize"` with tool_choice required, named, `oneOf→anyOf`, and `structured_outputs` in extra_body — **no grammar enforcement on this endpoint** (pattern/additionalProperties/oneOf all ignored) | Tool/Validation: a deep closed `oneOf` AST (26 kB inlined) is read by the model from prose only | OQ-2 (B / gateway owner): enable + route per-call structured outputs on the vLLM endpoint (verify version/backend), or a shallower Rule IR request shape (spec change) |
| R2 | **Sources not stated ⇒ steps without inputs** (tc10, phrasings: `inputs: [] should be non-empty`, `'rp47' does not match`) | sources `items: []` ×3 when the words never say where data comes from; phrasings never name a source | Context: R-13 forbids taking a source from a file name, so an attached sample with an unstated origin yields no source and no executable step | B: whether an attached sample may ground an `upload` source (spec R-13 amendment) |
| R3 | Structure vs golden (`roles` 22, `edges` 19, `node_count` 18, `device_map`/`map_items_not_observable` 9) | tc01: map source extracted as one source ⇒ `merge_concat` with 1 input ⇒ pending | model recall + assembly of map parts | analyse after R1/R2 (many are downstream of R1) |
| R4 | **Lanes fed by a v1 analysis double** | lane sessions' only words: `"dạy em quy trình gộp 3 tệp cổng thuế rồi đối soát với báo cáo hệ thống B"` / `"dạy em quy trình: Xuất tồn kho từng kho, gộp, …"`; the process lives in `seed_analysis` (v1 model text, ignored by v2 by design AD-S2I-3); graders expect v1 ids (`premerge`, `reconcile`, 8 v1 nodes) | lane protocol (T-12), not product | T-12 owner: v2 lane variants must type the person's description and grade by shape |
| R5 | **Empty extraction is silent** | lane sessions: IR all-empty, `questions = 0`, proposal 200 with an empty graph | Validation: no pending reason for "nothing extracted" (`PendingReason` ≡ schema) | B: add a reason/question (contract change) — degrade-to-resolvable |
| R6 | eval harness quotas | h3: 3 × 429 sessions/h | `rc1k/kind.sh` reset threshold | reset sessions with the same `+n` margin as uploads |

## 9. Debt / requests
- P2 test: `test_llm_concurrency::test_stream_rejects_when_pool_full_before_first_event` order-dependent red in the 120-file set.
- P3 perf: inlined Rule IR wire schema ≈ 26 kB per rule call (input tokens); revisit with R1.
- REQUEST (orchestrator): sync spec §Design (AD-RC1-1…3), §Tasks T-12/T-13 status, tracker, ledger; decide R1/R2/R5 with B.
