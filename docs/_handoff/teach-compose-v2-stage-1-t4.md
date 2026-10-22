# teach-compose-v2 — Stage 1 · T-4 (agent t4) — per-element extraction + consensus + repair

> Spec: docs/specs/teach-compose-v2.html (R-3, R-13, D-2, D-3, D-9, D-14, D-15, D-16, OQ-1, OQ-2) · 2026-10-22 · nothing committed.

## Files (all new)
| File | LOC | Role |
|---|---|---|
| `services/runtime/ai/process_ir/prompts.py` | 348 | request-time schemas narrowed FROM the contract files + prompts + platform question copy |
| `services/runtime/ai/process_ir/extract.py` | 454 | `extract_process_ir` — calls through the gateway, 1 repair, element-level consensus, redaction, metrics |
| `services/tests/test_process_ir_extract.py` | 378 | 15 tests |

Harness: Tool (one gateway, closed schemas) · Validation (JSON Schema + 1 repair + majority vote) · Security (redaction, instruction-lines only, sanitizer) · Observability (D-14 metrics, `ai_invocations`).
Template: `job_analyzer.analyze_requirement` / `_call_llm` (redact → defended_prompt → `complete_with_tool` at temperature 0 → validate → one repair → k samples). Canonical paths reused: `LLMService.complete_with_tool` (gateway + `llm_structured_fallback` recovery + `_audit`→`record_ai_invocation`), `job_analyzer.apply_redaction` (D-15), `injection_defense.defended_prompt/sanitize_input`, `_text_provenance.instruction_text/header_line`, `Redactor.unredact_obj`, `process_ir.enums` + `process_ir.metrics` (read-only).

## Contract for T-8 / T-5 (code against this)
```python
from services.runtime.ai.process_ir.extract import SampleFile, extract_process_ir, ExtractionResult
res = extract_process_ir(turns: Sequence[str], samples: Sequence[SampleFile] = (), *,
                         tenant_id: str, llm: LLMService | None = None) -> ExtractionResult
SampleFile(file: str, columns: tuple[str, ...], rows: tuple[tuple, ...] = ())
res.turns            # list[str] — per turn: instruction_text → redacted → sanitized = EXACTLY what the model saw.
                     #   T-5 computes evidence start/end on THIS text (quotes are left redacted).
res.partial_ir()     # {"ir_version":"2.0", sources, steps, outputs, notifications, approvals, params, questions}
                     #   evidence = [{turn, quote}] only (no start/end yet); every item already validated against
                     #   the UN-narrowed contract def (fail-loud ValidationError = code bug).
res.elements         # same arrays keyed by IR field name
res.questions        # [{id: "q_<element>_<element_id>", element_id, reason, text(vi)}]
res.split            # {element: #identities dropped by the vote}  (no question created — see AD-T4-6)
res.security_events  # injection-sanitizer detections
res.redaction_report # from apply_redaction
```
Raises `RedactionStrictError` (strict redaction cannot guarantee PII-free; no LLM call made) and `LLMUnavailableError` (every sample of one element failed at the gateway). Non-gateway exceptions inside a sample are re-raised (never swallowed).

Shapes filled deterministically (not by the model): `Source.columns` = header of its `sample_file`; `Step.rule` = result of the per-step Rule IR call; approvals with intent ≠ `approve` dropped (D-9).

Call order: params (k=3) → sources (k=3, `map_over.over_param` enum = param keys) → steps (k=1, inputs enum = source ids ∪ `^stp_` pattern) → in parallel {outputs (1), notifications (3), approvals (3), one Rule IR per `clean`/`aggregate` step (1)}. Happy path = 15 calls (test-verified).

## Request schemas (what the model may write) — built from `contracts/schemas/*.json`
- Evidence: `ProcessIrTurnEvidence` only, `turn ∈ [0..n-1]`, `start/end` removed; cell evidence removed (R-13).
- `ProcessIrColumnName` → enum of all known headers (uploaded samples + pasted header lines); `ProcessIrKeyNormalizer` → `enums.KEY_NORMALIZERS`; `ProcessIrElementRef` → known ids.
- Source: no `columns`; `sample_file` enum = file names. Step: no `rule`. Param: RecordingParam inlined without `bind`/`check`. Approval: `intent ∈ ApprovalIntent`.
- Rule call: `{"rule": RuleIr}` XOR `{"pending": "rule_not_expressible"|"rule_needs_values"}`; column-READ positions narrowed to the stream headers (inputs' sample headers, union; fallback all headers); NEW-column positions (`derive.as`, `measure.as`, `normalize.as`, `rename.to`) free text; `normalize.normalizer ∈ TRANSFORM_NORMALIZERS`.
- Unused `$defs` pruned. No `nodes`/`edges` anywhere (test walks every schema).

## Tests (real numbers, PG 5434, private template `agentos_v2_t4_tmpl`)
- `pytest -n 0 -p fi_private_template services/tests/test_process_ir_extract.py` → **15 passed**; with `test_process_ir_metrics.py test_process_ir_schema.py test_guard_surfaces.py` → **123 passed**.
- LLM double at the provider seam (`llm_openai_compat.invoke_openai_compat`) — the real gateway + `record_ai_invocation` run; the double asserts `response_format is None`, temperature 0, token cap. `ai_invocations` rows (PG) = 15 = calls; per-feature counts `teach_ir.<element>` match; `consensus_sample` 0,1,2 on the k=3 calls only.
- Covered: schema-valid elements; one repair with located problem (`items/0/kind: …`); still-invalid ⇒ question (`q_rule_stp_clean`, `schema_invalid`); `pending` answer ⇒ question with that reason; whole-kind invalid ⇒ kind question; consensus majority + split metric; vote order-independent (all permutations); enum constraint from sample columns (unknown column → located `…/col: 'Z' is not one of …`); redaction: one pass, model never sees the original, non-evidence fields unredacted, quote stays redacted and is a substring of `res.turns`; strict redaction ⇒ raise, 0 LLM calls; pasted header line not sent as a turn; sample values only in rule calls, sanitized; outage ⇒ `LLMUnavailableError` + `outcome=error` ×3.
- Red-when-reverted (mutation runs): no repair → 2 failed · redaction bypassed → 1 · vote removed → 1 · intent filter removed → 8 · `instruction_text` removed → 1.
- `grep -n "nodes\|edges" prompts.py extract.py` → no match (exit 1). ruff clean. `secret-scan.sh` on the 3 files → CLEAN. Budgets 454/348 (≤500), test 378 (≤800). No env reads. Private template + worker DB dropped (2).

## Decisions (AD-*)
- **AD-T4-1 (OQ-2 / D-18)** Context7 `/websites/vllm_ai_en_stable` (2026-10-22): per-call constraint is `extra_body={"structured_outputs": {"json": schema}}`; `guided_json` & co. **removed in vLLM v0.12.0**. Not used: the gateway has no per-call extra_body (only static `LLM_EXTRA_BODY_<TIER>`) and `llm_service.py` is outside my files ⇒ default path = narrowed schema as the forced tool's `input_schema` + validate + 1 repair + the gateway's lenient `recover_tool_input`. `response_format` never sent. The narrowed schemas are ready to be passed as `structured_outputs.json` once the gateway param exists (REQ-2).
- **AD-T4-2 (OQ-1)** `model_tier="auto"`, feature `teach_ir.<element>` ⇒ not in `FEATURE_TIER` ⇒ `standard` for all (safe default, tenant-overridable via `llm.feature_tier.teach_ir.<element>`). Light tier for notify/approval/output only after golden v2 shows no drop (REQ-3).
- **AD-T4-3** Consensus code NOT imported from v1 `_analysis_consensus` (brief: no v1 composer imports). Re-implemented at element level: identity = canonical JSON minus {id, name, label, key, evidence, approver, recipients, values} + occurrence; keep with ≥ valid//2+1; representative = smallest content digest; order from the most-agreeing answer. Concurrency via a small local `_parallel` (same contextvars pattern).
- **AD-T4-4** Redaction via `job_analyzer.apply_redaction` (the spec-named single policy entry, D-15) — ONE pass over turns + candidate values joined by a record separator (one token map ⇒ no token collisions); a part-count change ⇒ `RedactionStrictError`. Headers are NOT redacted (schema names, used as enums). Importing `job_analyzer` pulls v1 modules at import time (debt D1).
- **AD-T4-5** Evidence: model writes `{turn, quote}` against the redacted+sanitized instruction text; quotes are NOT unredacted so T-5's substring match on `res.turns` holds. Injection sanitizer (`[REDACTED]` replacement) runs before the model, so `res.turns` already reflects it.
- **AD-T4-6** Consensus split (no majority) ⇒ fact dropped, `agentos_teach_ir_consensus_total{result=split}` + `res.split`, **no question** (no D-6 reason fits "ambiguous"); T-8/T-9 decide whether to ask (REQ-5).
- **AD-T4-7** Kind-level failure (no valid answer for a whole element kind) ⇒ question with `element_id = <element kind value>` (e.g. `"output"`), id `q_<kind>_<kind>`; per-step rule failure ⇒ `element_id = <step id>`.
- **AD-T4-8** Rule IR enum = stream headers only (spec D-3); a rule that reads a column it derived earlier in the same rule fails the enum → repair → question. Revisit if golden v2 shows it (REQ-6 / watch).
- **AD-T4-9** Params are always extracted by the model; the D-9 "period reader first" (`_period_grammar.read_period`, R-8d) is T-5 governance — not duplicated here.
- **AD-T4-10** `metadata.dataset_kind="synthetic"` as `job_analyzer._call_llm` does (dataset gate). Question copy (vi) is platform-authored in `prompts.question_text` from the reason (D-15), never model text.
- Versions: `jsonschema` 4.26.0 (Draft202012Validator, `best_match`) — installed, matches D-16; vLLM API per Context7 above; no new dependency.

## Debt (orchestrator → ledger)
- D1 P3: `apply_redaction`/`RedactionStrictError`/`_ensure_policy_registered` live in v1 `job_analyzer.py`; v2 imports them (and transitively v1 analysis modules). Move to a neutral module (e.g. `ai/requirement_redaction.py`) before v1 removal (OQ-6).
- D2 P2: process_ir loads `contracts/schemas/*.json` at runtime but api/worker images do NOT copy `contracts/` (`infra/docker/{api,worker}.Dockerfile` copy only services/templates/policies/scripts) ⇒ `FileNotFoundError` (fail-loud) in pods. See REQ-1 — **blocking for T-12**.

## Requests (outside my files)
- **REQ-1 (T-12/orchestrator, blocking for kind)**: add `COPY contracts/schemas /app/contracts/schemas` to `infra/docker/api.Dockerfile` and `infra/docker/worker.Dockerfile` (`prompts.SCHEMA_DIR = parents[4]/contracts/schemas` ⇒ `/app/contracts/schemas`); same need for T-5's validator.
- **REQ-2 (OQ-2, gateway owner)**: per-call `schema_constraint` param in `LLMService.complete_with_tool` → `extra_body.structured_outputs.json` for tiers configured to support it (vLLM ≥ 0.12 verified on H100); not for FPT AI Marketplace until checked.
- **REQ-3 (OQ-1)**: if B decides, add `teach_ir.notification|approval|output → light` in `llm_feature_tier.py`.
- **REQ-4 (T-5)**: accept question `element_id` equal to an element-kind name (AD-T4-7) in the ref check; compute evidence offsets on `ExtractionResult.turns`; re-id/ref-check sources/steps (ids are model-chosen, deduped with `_2` suffixes).
- **REQ-5 (T-8/T-9)**: decide UX for `res.split` (dropped minority facts).
- **REQ-6 (T-13)**: watch `rule` schema_invalid questions caused by reading a derived column (AD-T4-8).
