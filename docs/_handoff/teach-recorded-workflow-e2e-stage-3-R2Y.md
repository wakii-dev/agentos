# teach-recorded-workflow-e2e — Stage 3 · R2-Y (golden round 2 — op grounding gate)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_r2y` · branch `feat/v3-teach-recorded-workflow` (uncommitted)

Harness components: **Context** (every analysis operation is backed by the person's own words) +
**Validation** (a rule op is built only when its parameters are concrete and grounded; otherwise it is
asked back — R-9). Independence kept: `cases.json` was not opened; the analysis below uses case ids,
`scores.json` verdicts and STRUCTURAL dumps of the round-1 runs (op kinds, key presence, rule-type
vocabulary, counts — no description text).

## 1. §13.3 write-up (written before the fix)

### Reproduce
Round-1 runs `scratchpad/teach_s3m/runs/{r2,r5}` (`results.jsonl` = raw analyses, `scores.json`).

### Groups (r5, cross-checked with r2)

| Group | Cases (r5) | r2 | Count | Symptom |
|---|---|---|---|---|
| **G4** ambiguous rule still becomes an op | tc18, tc21 | tc18, tc21 | 2 / 4 clarify cases (tc19 passes only because the model set `open_question`) | `forbidden_role` — a `transform` is composed for the vague rule |
| **G-extra** operations nobody asked for | tc12 (extra per-source cleaning), tc15 (extra `detect` after reconcile) | tc12, tc13 | 2 per run, varying set | `node_count` / `edges` — an extra cleaning / check node |

Structural evidence (all 46 analyses of r2 + r5):
* of 30 rule ops (transform/detect) per run, `params_sketch` is absent in 6 (r5) / 8 (r2) and carries
  only a type/op word, no column and no value, in 13 (r5) / 9 (r2); the rest use free-form shapes and
  rule-type words (`filter`, `drop_rows`, `replace`, `derive`, `column_value`,
  `filter_column_value`, `drop_rows_by_text`, nested `{"transform": {...}}`…);
* the vague rules of tc18/tc21 are `{"rules":[{"type":"drop_rows"|"filter"}]}` — exactly the shape the
  concrete rules of passing cases tc07/tc14/tc16 also have (type only, no column, no value);
* no op carries any pointer to the person's words.

### Root cause by layer
* **G4 — Validation**: `_compose_sources.py:125 hold_open_questions` holds a rule only when the MODEL
  sets `open_question`; the op schema (`job_analyzer.py:104-150`, `detailed_operations.items`) has no
  required evidence, and `params_sketch` is a free object — so nothing deterministic can separate a
  vague rule from a concrete one. *Why not caught before*: round 1 (S3-M cause 4) added the
  `open_question` channel and relied on the model to use it; the golden showed the model does not, and
  that the analysis is structurally indistinguishable.
* **G-extra — Context**: `_analysis_grounding.py:216 ground_analysis` grounds only the fields that ADD
  people-facing steps (notify, approvals, period); `detailed_operations` pass unverified into
  composition (`team_compose.py:331` → `compose_source_branches`). *Why not caught before*: round 1
  scoped grounding to notify/approval (the 14/14 cause) and treated ops as the model's rendering of the
  text.

### Rejected signal (measured, not adopted)
"Op listed in `clarification_needed` ⇒ hold": linking a clarification to a rule op by a quoted ≥2-word
fragment hits rule ops in PASSING concrete cases (r5 tc05 ×2, tc14 ×2; r2 tc10, tc14, tc19) and 0 rule
ops in the failing vague cases (tc18, tc21, both runs). It would hold concrete rules and still miss the
vague ones, so it is not used (the op's own `open_question` remains a hold signal).

### Fix (one mechanism, generic tier) — see §2
One deterministic **op grounding gate** in the Context/Validation tier, applied to MODEL analysis output
before composition — the generalisation of round 1's notify/approval quote check to every operation (one
mechanism: `_op_grounding.quote_in_text` is now also what `_analysis_grounding` uses for notify / gates).

## 2. What changed

| File | Change |
|---|---|
| `services/runtime/ai/_op_grounding.py` | **new** (343) — `fold` (case / diacritics / punctuation / spacing), `quote_in_text` (normalised substring, `…` segments), `ground_operations`, `rule_evidence`, `rule_issues`, `question_for`, `regate_rule_ops`; vocabularies `RULE_OP_KINDS`, `RULE_TYPES`, `OPERATORS`, `RUN_DATE`, `MIN_QUOTE_WORDS` |
| `services/runtime/ai/_analysis_grounding.py` | `ground_analysis(..., prior=None, headers=None)` runs `ground_operations` after the existing notify/gate/period/device grounding; the local word-bag `quote_in_text` is replaced by the strict one from `_op_grounding` (re-exported) |
| `services/runtime/ai/_job_analyzer_schema_parts.py` | `RULE_EVIDENCE_SCHEMA`, `OPERATION_ITEM_SCHEMA` (`quote` **required**, `rule`, `open_question`, the former inline op fields) — ONE item schema for every writer |
| `services/runtime/ai/job_analyzer.py` | tool schema uses `OPERATION_ITEM_SCHEMA`; `_OUTPUT_SCHEMA` (validation) tolerates a missing `quote` and a loose `rule` — an unquoted op is dropped by the gate, never a repair turn / 503 (439 LOC, was 463) |
| `services/runtime/ai/_job_analyzer_output.py` | `repair_shape` also drops a non-string `quote` / non-object `rule` (named in `security_events`) |
| `services/runtime/ai/analysis_refiner.py` | refine / chat tool schema (`_REFINE_TOOL`, reused verbatim by `chat_worker_tools`) gains `detailed_operations` items = `OPERATION_ITEM_SCHEMA` |
| `services/runtime/ai/chat_requirement_change.py` | `prepare_analysis` passes `prior=snapshot`: an op verified before keeps its verdict when unchanged, lends its quote when the model dropped it, and its columns count as known (the quote may sit in an uploaded document the chat text does not contain) |
| `services/tests/test_teach_rec_r2y_grounding.py` | **new** — 18 tests |
| tests edited (modules I own changed behaviour) | `test_analysis_confidence.py` (the wiring test's LLM double quotes the text), `test_spec_output_deliverable_exclusion.py` (tool-schema op carries `quote`), `test_teach_rec_s3m_routes.py` (repair-turn double quotes the text) |
| fixtures | `teach_recorded/compose_analysis.json`, `generic_warehouse/compose_analysis.json`: `quote` on every op, each a verbatim phrase of the fixture's own `_description` (asserted by a test). Doubles stay unstamped ⇒ the gate does not run on them (lanes unchanged). |

### Gate rules (structural only — no vague-word list)
1. **Evidence**: every op needs `quote` = a phrase (≥ 2 words) found in the person's text after
   normalisation. Missing / not found ⇒ op **dropped**, counted in `analysis.grounding.ops.dropped`
   `[{index, kind, reason: quote_missing|quote_not_in_text}]` + one `security_events` line (counts only).
2. **Rule params** (`transform` / `detect` / `aggregate`): evidence = `rule` object, else the structured
   items of `params_sketch` (`rules[]` / `checks[]`; keys `column(s)`, `column_role`, `group_by`,
   `old_name`, `op`/`operator`, `value(s)`, `type`). Issues: `rule_missing` (no evidence at all),
   `column_missing` (no column, except whole-row `dedupe`/`drop_empty`), `column_unknown` (column not in the
   text — pasted headers count — nor in the known headers; a check `column_role` is accepted),
   `operator_missing` (`filter`/`flag` without operator), `value_missing`, `value_not_literal` (a value
   that is neither in the quote — numbers compared as numbers: `1.000 đ`=1000, `1,5 triệu`=1500000,
   `5%`=0.05 — nor a known column, nor in that column's sample rows, nor `RUN_DATE`), `open_question` (model
   asked). Any issue ⇒ op **held**.
3. `analysis.clarification_needed` linkage was measured and **rejected** (§1).

## 3. Contracts (consumers: R2-X composer, T-9 Portal, golden extractor)

* `detailed_operations[]` (model analyses only, i.e. stamped `grounding`):
  * grounded op: `{..., "grounded": true}`;
  * held rule op: `{..., "grounded": false, "open_question": str, "question_by": "gate"|"model",
    "grounding_issues": [{"code", "column"?, "value"?}]}` — R2-X's `hold_open_questions` already holds on
    `open_question` **or** `grounded: false` (verified in the working tree);
  * dropped ops are absent.
* `analysis.rule_questions = [{op_index, kind, question, rule, reasons[]}]` (op_index into the gated list;
  same keys as `team_proposal.rule_questions` + `reasons`).
* `analysis.grounding.ops = {version: 1, sketched, kept, held, dropped: [{index, kind, reason}]}`.
* `_op_grounding.regate_rule_ops(analysis, *, headers, rows=None)` — compose-time re-check with the real
  sample (headers become definitive: a gate-held rule the sample grounds is released, a grounded rule on a
  column the sample lacks is held; model questions stay; unstamped analyses untouched).
* Tool schema: `detailed_operations[].quote` required; `rule {type, columns[], operator, values[]}`.
* Unchanged: mock / rule analyzer output and fixture doubles (no `grounding` stamp ⇒ no gate).

## 4. Tests / gates

* New `test_teach_rec_r2y_grounding.py`: **18 passed**.
* Red-when-reverted (scratchpad `r2y_mut.py`, each fix reverted in place then restored): **10/10 RED** —
  ground_operations call, rule_issues, diacritics fold, number reading, output-schema quote tolerance,
  repair_shape evidence slips, chat `prior=`, regate, value check, column check.
* Regression (PG 5434, `-n 0`, worker `teach_r2y`): 63 files = every test importing a module I changed +
  `test_teach_rec*.py` + `test_guard_surfaces.py` + chat-tool tests → **937 passed, 0 failed**. Baseline
  before my edits (same list minus new files): 902 passed, 0 failed ⇒ no pre-existing reds in this set.
  (R2-X edits `_compose_sources.py` concurrently; one intermediate run hit an ImportError in
  `test_teach_rec_compose.py` from their WIP — gone in the final run.)
* `ruff` clean on all changed files; sizes: `_op_grounding.py` 343, `job_analyzer.py` 439,
  `_job_analyzer_schema_parts.py` 385, tests 289 (budgets 500 / 800); no env reads;
  `secret-scan.sh` on all changed paths: BLOCK 0 WARN 0 — CLEAN. No `tax|hoadon|reconciliation` names.
* Golden / lanes: not run (per round-2 notes — orchestrator measures).

## 5. Decisions (autonomous, for §D-19)

* AD-R2Y-1 Every op (not only rules) needs a quote; quote-less ⇒ dropped, not asked (asking about a step
  nobody requested is noise). Rule ops with a valid quote but ungrounded params ⇒ asked (R-9).
* AD-R2Y-2 The quote check is a strict normalised substring (case, diacritics, punctuation, spacing;
  `…` segments) — the round-1 "all words present anywhere" fallback is removed (it let reordered /
  scattered words pass). This also applies to notify / approval quotes (one mechanism); notify keeps its
  other evidence paths (address written, channel named).
* AD-R2Y-3 Column grounding at analysis time = written in the person's text (pasted headers count); at
  compose time sample headers are definitive (`regate_rule_ops`). Value grounding = in the quote / a known
  column / that column's sample rows / `RUN_DATE`.
* AD-R2Y-4 Validation tolerates the evidence fields (missing quote, off-vocabulary `rule`): they lower
  the op's standing, never the analysis's (no extra repair turn, no 503).
* AD-R2Y-5 Chat turns keep verified ops (`prior`), so a requirement uploaded as a document does not
  lose its ops on the first chat turn.

## 6. Risks / debt (for the orchestrator's ledger)

| Sev | Area | Description | Fix |
|---|---|---|---|
| P1 | ai/teach | If the model omits `rule` on a CONCRETE rule (round-1 data: 6–8 of 30 rule ops had no sketch), the gate now asks about it (`rule_missing`) instead of building it — measure in the round-2 golden (clarify vs no_map deltas, `analysis.grounding.ops` counts) | if it regresses: compose-time `regate_rule_ops` with sample rows, or a refine turn on `rule_missing` only |
| P2 | ai/teach | Headers-only input cannot tell a vague value from a data value ("dòng lạ" → `contains "lạ"` on a real column passes analysis time); only sample rows (`regate_rule_ops(rows=...)`) can | R2-X calls `regate_rule_ops` with sample rows at compose |
| P2 | ai | `POST /teach/{id}/refine` (`routes_teams.refine_analysis` → `analysis_refiner.refine_analysis`) still does not ground its output (pre-existing; the chat doors do) | route it through `chat_requirement_change.prepare_analysis` |
| P3 | ai | When EVERY op of an analysis is dropped, `team_compose` sees `sketched = False` and derives the default chain (transform + detect) | R2-X: `sketched = bool(ops) or analysis.grounding.ops.sketched > 0` |

## 7. REQUESTS TO OTHER OWNERS

1. **R2-X (`team_compose.py`)**: compute `sketched` as `any(detailed_operations) or
   (analysis.get("grounding") or {}).get("ops", {}).get("sketched", 0) > 0` so an analysis whose ops were
   all dropped composes an EMPTY chain, not the invented default (P3 row above).
2. **R2-X (`_compose_sources.py`)**: before `hold_open_questions`, call
   `_op_grounding.regate_rule_ops(analysis, headers=<union of sample headers>, rows=<sample rows>)` when
   samples are bound (releases rules held only because the column was not in the typed text; holds rules
   on columns the sample lacks; catches vague values against real rows).
3. **T-9 Portal**: `analysis.rule_questions` is available right after analysis (before propose) — same
   item shape as `team_proposal.rule_questions` (+ `reasons`).
4. **Orchestrator**: ledger rows §6; record AD-R2Y-1…5; rerun the golden and compare with r5
   (`teach_compose_report --compare r5 <new>`), watching clarify (tc18/19/21) and no_map
   (tc12/13/15) plus any concrete rule now asked (`rule_missing`).

## 8. Versions

No new dependency. jsonschema (existing, used unchanged via `validate_output`). Context7 not queried (no
new library API) — `unverified` not applicable.
