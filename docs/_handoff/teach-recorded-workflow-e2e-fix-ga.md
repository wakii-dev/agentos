# teach-recorded-workflow-e2e — fix GA (MEAS3 groups S1 + R1) · agent `teach_ga`

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` (worktree `tmp/wt-teach`, base a7beeea).
Nothing committed, no kind used, no case texts (cases.json / heldout.json) opened.
Scratch: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/ga/`
(`recompose.py`, `recompose.log`, `recompose_all.log`, `regress.log`, `regress2.log`).

## 1. §13.3 write-up

### S1 — a sample file named only in a source's description becomes a data source (P1, tc22)
* **Reproduce.** `fold_sample_sources(stored MEAS3 g1 tc22 analysis)` at a7beeea → 0 questions, 3 sources; offline
  `compose_team_from_analysis` → 5 nodes `fetch, form_upload, transform, transform, report` (form_upload + merge of the sample).
* **All samples.** Re-compose of all 45 stored MEAS3 analyses (g1 + h1): tc22 is the only case whose sample source is
  declared outside `name` / `filename` (1 case, 1 group).
* **Root (layer · file:line).** Context / source folding, `_sample_sources._names_file` (`_sample_sources.py:46` at a7beeea):
  a source "declares" a header file only when its `filename` / `name` IS that label. The model wrote
  `{name: "File danh sách máy chủ mẫu", description: "… (may_chu.csv)", access_method: upload}`. Why not caught before:
  the R-2 rule was written against the field the model *usually* uses; identification depended on the model's choice of field.
* **Fix (generic, once).** A source declares a file when its name fields are that label (unchanged) OR any of its text fields
  writes that file name, read by ONE file-token parser `_text_provenance.file_tokens` (same shape as a header label: name +
  extension with a letter; `1.25` / `3.5` are numbers). The *sample* half of the decision stays provenance: the header file's
  `instructed` flag (the person never named it on an instruction line — `text_provenance`), plus the existing acquiring-source
  guards (≥1 acquiring source, ≥2 when the analysis merges/reconciles). A bare label without extension is never matched as a
  word of a description. No keywords.
* **Re-measure (offline, all 45 MEAS3 analyses, HEAD decisions patched back for BEFORE).** Exactly 1 case changes: tc22
  5 nodes → 3 `fetch, transform, report` + card `sample_not_source` (the MEAS2 passing shape). 44 unchanged.

### R1 — a model question holds a complete rule (P2; tc08, tc23 + h1 ho22)
* **Reproduce.** Stored ops: tc08 op2 / tc23 op2 / ho22 op1 `grounded:false, question_by:model, grounding_issues:[open_question]`.
* **All samples / grouping (11 held-by-model cases in MEAS3).** (a) genuinely incomplete or ungrounded — tc01, tc05, tc13,
  tc19, tc21, ho04, ho12, ho17, ho18 (step-2 issues: `rule_missing`, `column_missing`, `repair_not_grounded`, …) — correctly
  asked; (b) a real model question naming a part the rule lacks — ho19 (“gần giống nhau”, column “Sức chứa”) — correctly
  asked; (c) **tc08, tc23, ho22: NOT a model question.** Their text is `question_for(op, {"code": "consensus_split"})` and
  `grounding.consensus.asked = 1` in all three: the k=3 analyzer samples SPLIT on the rule's detail
  (`_analysis_consensus._ask`, :321 — "never guessed: the person decides"). `_op_grounding._hold` labels any pre-existing
  `open_question` `question_by: "model"`, which is why MEAS3 read them as model questions.
* **Root (layer).** (c) is the Context/consensus layer: the samples' rule evidence differs in SHAPE (one measure per item vs
  one item with two measures; `group_by` per item vs at sketch level — exactly MEAS3 group R2), so the vote sees a split.
  Releasing them in the op gate would pick the representative's rule = decide by vote, overriding the consensus governance
  rule. The right tier is the evidence normaliser the consensus votes on (`_rule_evidence.rule_entries`, owned by the R2 agent):
  once same-group-by aggregate items normalise to one canonical detail the samples agree and no ask is produced.
* **Fix (generic, once) — step 2b of `_op_grounding`.** A model question on a rule op holds it only for a reason of the gate's
  own: step-2 issues (incomplete / ungrounded), the rule does not compile (`_rule_params.compile_rule`, lazy import), the
  question names a part the rule lacks (`names_missing_part`: a word that is not the op's own — quote, description, rule values,
  the gate's specific copy for this op — a quoted term, a known header column or a number not in the rule), or it is the
  consensus ask. Otherwise the op is released (`grounded: true`) and the question kept as a non-blocking `note`, listed in
  `analysis.rule_notes = [{op_index, kind, reason: "model_note", blocking: false, question, rule}]`. Applied both at analysis
  time (`ground_operations`) and with the definitive uploaded header (`regate_rule_ops`, for a hold whose only issue is the
  model question). Structural; no word lists.
* **Re-measure.** Offline replay of step 2b on the recorded verdicts of all 45 MEAS3 analyses: 0 cases change (tc08 / tc23 /
  ho22 stay asked — consensus split, see AD-GA-2; ho19 stays asked — names parts). Before AD-GA-2 the same replay released
  tc08 and tc23 (aggregate composed, with the R2 agent's working-tree compiler) — that was the vote-override, reverted.
  Measurable effect therefore lands with the R2 normaliser (consensus agreement) and on live genuine stray questions;
  golden numbers need the orchestrator's next measurement.

## 2. Files changed (exclusive list respected)
| File | Change |
|---|---|
| `services/runtime/ai/_text_provenance.py` | `file_tokens(text)` + `_FILE_TOKEN_RE` (136 → 148 LOC) |
| `services/runtime/ai/_sample_sources.py` | `_declared_files`, `_names_file` reads every field via `file_tokens`; docstring (93 → 108) |
| `services/runtime/ai/_op_grounding.py` | step 2b: `names_missing_part`, `_compiles`, `_model_question_holds`, `_release_noted`, `rule_notes`, `NOTE_KEY`/`NOTE_REASON`; `ground_operations` + `regate_rule_ops` use it; `stats.noted`; `note` in `_VOLATILE` (399 → 494, budget 500) |
| `services/tests/test_teach_rec_ga_gate.py` | new, 12 tests |

## 3. Contracts / shapes
* Analysis op (released by step 2b): `{…, grounded: true, note: str≤300}` — no `open_question` ⇒ `_compose_sources.hold_open_questions` composes it.
* `analysis.rule_notes: [{op_index, kind, reason: "model_note", blocking: false, question, rule}]` (also from `regate_rule_ops`).
* `analysis.grounding.ops.noted: int` (new count).
* `_text_provenance.file_tokens(text) -> list[str]` (casefolded, ordered, unique).

## 4. Tests (PG :5434, `-n 0`, `PYTEST_XDIST_WORKER=teach_ga*`)
* `test_teach_rec_ga_gate.py`: **12 passed**. Red-when-reverted, each verified in place: S1 token branch → 1 fail;
  `ground_operations` 2b → 1 fail; `regate_rule_ops` 2b → 1 fail; word-level check → 1 fail; consensus line → 1 fail.
* Existing `test_teach_rec_r2y_grounding::test_the_models_own_question_holds_even_a_grounded_rule` still green (its question adds words of its own).
* Regression — see §7.

## 5. Autonomous decisions
* **AD-GA-1** — a released rule's model question is a non-blocking `note` + `analysis.rule_notes` card (not dropped).
* **AD-GA-2** — the consensus-split ask is NEVER released by step 2b (governance "never the vote"); it is identified by equality
  with the generator's own copy `question_for(op, consensus_split)`, which equals the generic fallback copy, so an echoed generic
  gate copy also holds (fail toward the person). Specific gate copies (column/operator/value) echoed by a turn are stray.
* **AD-GA-3** — "uploaded sample slot" provenance is not used for folding: `fold_sample_sources` sees only the analysis
  (`team_compose` passes no samples), and an uploaded sample is bound to its upload source by `sample_source_binding`; folding
  there is out of this file set. Written header lines (`grounding.headers` + `instructed`) are the provenance used.
* **AD-GA-4** — compile check at analysis time uses the known headers (none for written-only headers ⇒ names kept as written);
  compile is only defined for `transform` / `aggregate`, so a `detect` op with a model question stays held (unchanged behaviour).

## 6. Requests to other owners
1. **team_compose owner** — surface `analysis.rule_notes` in `team_proposal.rule_questions` (e.g. append after `sample_questions`
   in `team_compose.py:496`), cards are `blocking: false`; until then a note is stored on the op/analysis but not shown on the proposal.
2. **_analysis_consensus owner** — `_ask` should also stamp `question_by: "consensus"` (or a `grounding_issues` code
   `consensus_split`) so the gate identifies a split structurally instead of by copy equality; `_op_grounding._hold` would then keep it.
3. **R2 owner (`_rule_evidence` / `_rule_params`)** — normalise same-`group_by` aggregate items (and sketch-level `group_by`) into one
   canonical evidence detail in `rule_entries`, which the consensus votes on: this is what ends the tc08 / tc23 / ho22 split (true root of
   MEAS3 "R1"). Add a consensus test: 3 samples differing only in aggregate shape ⇒ `asked == 0`.

## 7. Regression
90 files = every `services/tests/test_teach_rec*.py` + tests importing `_op_grounding` / `_sample_sources` /
`_text_provenance` / `_analysis_grounding` / `team_compose` / `_compose_sources` / `_job_analyzer_repair` (list: `ga/tests.txt`).
Final code: **1166 passed, 5 failed, 3 errors** (`ga/regress2.log`). The 8 reds are all schedule / dispatch fixtures:
`test_teach_rec_pb_clock::test_a_scheduled_firing_freezes_its_clock_in_the_schedule_zone`,
`test_teach_rec_s2l_runstart::{test_a_scheduled_firing_with_valid_params_mints_its_run, test_schedule_now_uses_the_schedule_zone_and_refuses_a_bad_one}`,
`test_teach_rec_s2l_schedule::{test_activate_explicit_timezone_drives_schedule_row_and_next_run, test_activate_without_timezone_keeps_tenant_zone}`,
errors in `test_teach_rec_pi_dispatch` (3) — `NotNullViolation: tenant_id of workflow_schedules` (seed rows insert NULL tenant).
**Pre-existing:** same 5F + 3E with my three runtime files restored to HEAD (other agents' WIP untouched) — branch adds no net-new
failure. Not mine to fix (schedule area) → ledger row requested: P2 test, "workflow_schedules seed rows omit tenant_id".

## 8. Debt (orchestrator writes the ledger)
| Sev | Area | Description | Fix direction |
|---|---|---|---|
| P2 | ai/teach | MEAS3 R1 mis-diagnosed: consensus-split asks are labelled `question_by: model` by `_hold` | request 2 above |
| P3 | ai/teach | `rule_notes` not yet shown on the proposal | request 1 above |
| P3 | ai/teach | `_op_grounding.py` at 494/500 LOC | split step 2b helpers into `_op_question_gate.py` next time it grows |
