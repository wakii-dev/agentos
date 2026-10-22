# teach-compose-v2 — Stage 1 · T-5 (agent t5) — IR assembly · validation · governance · business checks

> Spec: docs/specs/teach-compose-v2.html — R-1, R-7, R-8, R-13 · D-2, D-6, D-8, D-9, D-15, D-20 · 2026-10-23
> Branch `feat/v3-teach-compose-golden` (worktree `tmp/wt-golden`) · nothing committed, nothing staged.

## Location (rules §13.1)
Harness: **Validation** (schema/refs/spans/columns, business checks) + **Governance** (approval/report/notify/period defaults, recipient policy) + **Context/Security** (evidence offsets on the redacted instruction text; pasted data never grounds an element).
Templates followed: `specs/validator.py` (schema by `$id` + `Registry`), `_analysis_grounding.py` (recipient grounding + `count_refused`), `_device_params.py` (period → params via the ONE param validator).
Reused (imported, not copied): `_text_provenance.text_provenance` (instruction/data split), `_op_grounding.fold`, `_analysis_grounding.emails_in`, `_period_grammar.read_period/readings`, `_device_params._period_range`, `notify_recipient_policy.RecipientPolicy/count_refused`, `enums.*`.

## Files (all new)
| File | LOC | Role |
|---|---|---|
| `services/runtime/ai/process_ir/validate.py` | 443 | `IrIssue`; span helpers (`turn_parts`, `locate`, `sentence_spans`, `clause_spans`, `evidence_sentences`); `schema_issues` · `reference_issues` · `span_issues` · `column_issues` (`rule_flow`, `stream_columns`) · `validate_ir` |
| `services/runtime/ai/process_ir/assemble.py` | 261 | `assemble_ir` (merge parts, ids, offsets, in-data drop), `attach_questions`, `question_text`, **`prepare_ir`** (pipeline entry for T-8) |
| `services/runtime/ai/process_ir/governance.py` | 289 | `apply_governance` = F → B → C → G (`ground_notifications/approvals/outputs/period_params`) |
| `services/runtime/ai/process_ir/business_checks.py` | 248 | `business_issues` (D-8 a–d), `read_amounts` |
| `services/tests/test_process_ir_validate.py` | 356 | 34 tests |
| `services/tests/test_process_ir_governance.py` | 272 | 23 tests |

## Contracts / shapes (for T-6, T-8, T-9)
**Entry (T-8):**
```python
from services.runtime.ai.process_ir.assemble import prepare_ir
prepared = prepare_ir(parts, turns=turns, channels=CHANNELS, samples=samples,
                      recipient_policy=policy, frames=dryrun_frames_or_None)
prepared.ir      # ProcessIr dict, schema-valid, offsets set, questions attached
prepared.issues  # list[IrIssue] — every finding incl. dropped/adjusted (audit)
```
- `parts` = per-section element lists as T-4 returns them; **`ExtractionResult.partial_ir()` is accepted as-is** (extra `ir_version` ignored). Optional key `"rules": [{"step": <id>, "rule": RuleIr}]` merges a separately extracted Rule IR into its step (unused if T-4 already sets `step.rule`).
- `turns` = the REDACTED chat turns exactly as sent to the model (T-4 `ExtractionResult.turns`). Offsets index `text_provenance(turn)["instruction"]` (idempotent on an instruction-only text). Pass the redacted FULL turn when available — only then can a quote planted in a pasted block be detected as `ir_evidence_in_data` (on instruction-only text it degrades to `evidence_missing` → question; never compiled).
- `samples` = `[{file, columns, rows}]` (golden v2 / `read_uploaded_samples` shape); `frames` = optional `{element_id: {columns, rows}}` from the dry-run (sample-based checks on non-source inputs).
- `channels` = channel registry `{channel_id: (phrases…)}` — **required, no default here** (see REQUESTS).
- `recipient_policy` `None` ⇒ closed (no extra recipient; owner always notified).

**`IrIssue`** `{code, element_id, reason: PendingReason|None, action: "question"|"dropped"|"adjusted", detail}`; `as_dict()` for audit. Only `question` issues become IR `Question{id: q_<element>_<code>, element_id, reason, text}` (deterministic id, dedup). **Contract for T-6/T-8: an element with ≥1 IR question compiles to a `pending` node with that `reason`** (D-6). `dropped`/`adjusted` are audit events (no metric emitted here — `record_pending` belongs to compile, to avoid double counting).

**Issue codes → reason:** `ir_evidence_missing`, `evidence_missing` → evidence_missing · `schema_invalid`, `duplicate_id`, `dangling_reference`, `forward_reference`, `spec_missing`, `input_arity`, `join_keys_unpaired`, `map_param_missing` → schema_invalid · `column_missing`, `reconcile_key_missing`, `join_key_missing` → column_missing · `reconcile_key_not_covered`, `tolerance_mismatch`, `tolerance_not_stated`, `tolerance_unit_percent`, `key_type_mismatch`, `concat_should_join`, `join_many_to_many` → business_check_failed · `normalizer_unknown` → rule_not_expressible. Dropped: `ir_evidence_in_data`, `approval_intent_not_approve`, `approval_not_in_instruction`, `approval_is_send_sentence`, `output_not_in_instruction`, `output_is_send_sentence`, `channel_unknown`, `channel_not_in_evidence`, `recipient_*`. Adjusted: `notification_from_channel_phrase`, `period_pair_from_grammar`, `period_default_from_grammar`.
`validate.IrInvalidError` is raised only for a broken document root (version / missing section) — fail loud.

## Rules implemented (group → rule)
- **R-1/D-15**: model `{turn, quote}` → `start/end` by `locate` (exact, then same words any whitespace/case, NFC); `quote` normalised to the exact slice. In data only ⇒ evidence item removed, element dropped if nothing else grounds it. Nowhere ⇒ element kept (position) + `evidence_missing` question. Cell evidence must name a real file/row/column.
- **B**: approval kept only if intent `approve`, has a turn span, and not every span is (a) exactly an output span or (b) related (⊆/⊇) to a notification span AND naming a registered channel.
- **C**: no default output anywhere; an output whose every span is the send request (same test) is dropped.
- **F**: notification kept only if its evidence sentence names its (registered) channel; a registered channel phrase in an instruction clause with no covering notification ⇒ one is composed from that clause (+ `adjusted` issue). Recipients: emails written on instruction lines AND allowed by `notify_recipient_policy` (`count_refused("compose")`); non-address labels dropped (owner implicit).
- **G**: `read_period` over the instruction texts; the sentence naming the period has a from–to construct (`từ … đến …` / `from … to …`) ⇒ params become the D-5 pair `date_from/date_to` (`_period_range`, relative `start/end`); otherwise 1 date param ⇒ default = period start, 2 ⇒ start/end, 0 ⇒ untouched (golden tc03/tc04/tc23 pickers expect ONE param, tc01/tc09 pairs).
- **D-8 (a)** reconcile: keys present on both sides; every "theo …"/"by …" mention that names an input column must be covered by `keys` (folded word-subset either way); key value kinds comparable on the sample. **(b)** amounts with a unit (`1.000đ`, `1,5 triệu`, `500k`, `%`) in the reconcile sentence vs `tolerance`: mismatch / not stated / percent ⇒ question. **(c)** `merge_concat` whose sentence says "theo <col>" with that column in every input ⇒ join question. **(d)** Rule IR normalizer ∉ `TRANSFORM_NORMALIZERS`, key_normalize ∉ `KEY_NORMALIZERS` ⇒ named question; join many-to-many on the sample ⇒ question.
- Columns: Rule IR walked in order (rename/derive/select/aggregate/normalize-as tracked); output projection ⊆ input columns.

## Tests (real)
`pytest -n 0 -p fi_private_template services/tests/test_process_ir_validate.py services/tests/test_process_ir_governance.py` (PG 5434, private template `agentos_v2_t5_tmpl`) ⇒ **57 passed in 9.63s**. Private DBs `agentos_v2_t5_tmpl`, `agentos_flip_v2_t5` dropped afterwards.
`ruff check` (4 modules + 2 tests) ⇒ All checks passed. `scripts/secret-scan.sh` on the 6 files ⇒ CLEAN. All files within budget (500 / 800).

**Red-when-reverted** (scratchpad `t5mut/mut.py`, each rule disabled in turn, file restored after; every run RED):
| Mutation | Red test |
|---|---|
| B rule off | `test_b_approval_quoting_the_send_sentence_is_not_an_approval[tc14…]` |
| C send-sentence rule off | `test_c_output_quoting_only_the_send_sentence_is_dropped` |
| C default report injected | `test_attach_questions_is_deterministic_and_schema_valid` (+ `test_c_no_output_named_means_no_output`) |
| F synthesis off | `test_b_approval_missed_notify_still_not_an_approval` (+ `test_f_notify_missed_by_the_model…`) |
| F channel check off | `test_f_notify_without_a_channel_phrase_is_dropped` |
| G pair off | `test_g_from_to_period_collapsed_into_one_param_becomes_the_pair` |
| tc01 key coverage off | `test_tc01_reconcile_key_missing_the_invoice_number_is_a_question` |
| tc01 tolerance off | `test_tc01_tolerance_zero_while_1000d_was_stated_is_a_question` |
| tc11 concat→join off | `test_tc11_concat_of_three_tables_said_by_item_code_is_a_join_question` |
| in-data drop off | `test_quote_only_in_pasted_data_drops_the_element` |

Note: "red on v1" for the 3 correctness errors is shown structurally — the v1-shaped IR (keys = `["Ký hiệu mẫu số"]`, tolerance 0, `merge_concat` for "ghép … theo mã hàng") raises the question; v1 itself had no such check (it composed those silently).

## Decisions (AD-*)
- **AD-T5-1** Element problems become IR `questions` (the IR stays schema-valid; the element keeps its DAG position); only pasted-data evidence and governance-rejected elements are dropped. An element arriving with no evidence at all is kept and named by `schema_issues` (`ir_evidence_missing`).
- **AD-T5-2** B/C "send sentence" test = span relation to a notification span AND the span's own words name a registered channel — without the channel condition a file / approval clause sharing the comma-clause with the message (tc14 "xuất file danh sách và nhắn em qua FPT Chat") would be dropped. Residual risk: an approval quote that itself contains the channel phrase ("trình sếp duyệt rồi nhắn FPT Chat" as ONE quote) is dropped; writes are still gated downstream by `compose_tail`.
- **AD-T5-3** F backup composes a notification from any instruction clause naming a registered channel when none covers it (grounded in the person's words; ho01 variance). Residual risk: a negated mention ("không cần nhắn FPT Chat") — no negation word list here by design; T-4's consensus + the person's review remain the guard.
- **AD-T5-4** G enforces the pair only for a from–to clause; otherwise grammar sets defaults on the person's own date params (keeps golden pickers at one param). Held-out hv05/hv19 expect pairs without a from–to clause — left to the model (not forced).
- **AD-T5-5** Tolerance absent ⇒ 0. Amount reader accepts only numbers WITH a unit (so "khớp 1-1" is not an amount); dot/comma groups of 3 = thousands.
- **AD-T5-6** Reconcile/join key mention ↔ column match = folded word-subset either direction ("số tham chiếu giao dịch" ↔ "Số tham chiếu"); a mention naming no input column is ignored (no false question).
- **AD-T5-7** Question copy lives in `assemble._QUESTION_TEXT` (platform-composed from the issue code, D-15 "câu hỏi do nền tảng soạn từ reason"); T-9 may move it if a shared copy home is chosen.
- Context7: not queried — `jsonschema` 4.26.0 / `referencing` 0.37.0 (installed, same API as `specs/validator.py` and T-0) ⇒ **unverified** vs latest docs. No new dependency.

## Debt (orchestrator → ledger)
- P3: `_device_params._period_range` is underscore-private but imported cross-module (same pattern as T-3's `_NORMALIZE_OP_ALIASES`) — expose a public name.
- P3: importing anything under `services.runtime.ai` loads `llm_service` (package `__init__`), so even pure modules (`_text_provenance`, `process_ir.*`) pull the gateway module into `sys.modules` — matters for T-6's "compile does not import the LLM gateway" grep only if checked via `sys.modules`; a source grep is unaffected.

## REQUESTS (outside my files)
1. **[P0 for T-12] Images must ship `contracts/schemas/`.** `validate._validator()` loads `contracts/schemas/{process-ir,rule-ir,recording-param-schema}.schema.json` relative to the repo root (`/app/contracts/schemas` in the image), but `infra/docker/api.Dockerfile` and `worker*.Dockerfile` only `COPY services templates policies scripts` — add `COPY contracts/schemas /app/contracts/schemas` (and keep `.dockerignore` from excluding it). Missing file ⇒ `FileNotFoundError` naming the path (fail loud). T-4's narrowed schema has the same dependency.
2. **Channel registry (data) for D-9/R-8c**: no phrase registry exists today (`services/notifications/service.py` only knows channel id `fptchat`). Proposal: `services/notifications/channels.py` → `CHANNEL_PHRASES = {"fptchat": ("FPT Chat", "fptchat")}` owned by notifications; T-8 passes it as `channels=` and T-4 injects its keys as the `Notification.channel` enum.
3. **T-6/T-8**: compile an element that has an IR question as `pending` with `reason` = the question's reason (multiple ⇒ first in IR order); call `metrics.record_pending` there.
4. **T-8**: pass dry-run frames as `frames=` to `prepare_ir` (or call `business_checks.business_issues` again after the dry-run) so key-kind / join-cardinality checks see cleaned inputs, not only source samples.
