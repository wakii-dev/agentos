# teach-recorded-workflow-e2e — fix F1 (A1 string booleans · N1/N2 unevidenced notify) · agent `teach_f1`

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` @ b51d655 (uncommitted).
Inputs: `final-measure-2.md` groups A1, N1/N2 · review Pass 2 REV2-2 · `review-patch-teach_pa.md` (N, CMP-1/7).

## 1. §13.3 write-up (before any code)

### A1 — filter `keep` arrives as a JSON string ⇒ a stated direction is asked
* **Reproduce:** `_op_grounding._from_mapping({"type":"filter","columns":["X"],"operator":"eq","values":["v"],"keep":"true"})`
  → `keep: None` ⇒ `_rule_params._filter` → `None` ⇒ `rule_not_executable` (measure-2 repro, re-run here — §3).
* **All cases (measure-2):** tc06, tc07 (g1+g2), tc05 (`"false"`), ho01, ho10, ho20, ho22 — 3/3 g1, 2/2 g2, 4/4 h1 string-typed filters.
* **Root (layer · file:line):** Validation / schema boundary. openai_compat gets no `response_format`
  (rules §4.3), so the tool schema's `"type": "boolean"` (`_job_analyzer_schema_parts.py:341`, also
  `NOTIFY_PROPERTY.requested`) is NOT enforced by the endpoint. The analyzer's shape repair
  (`_job_analyzer_output.repair_shape`) normalises shape slips but has no typed coercion, and `_OUTPUT_SCHEMA`
  relaxes `rule` to `{"type":"object"}`, so a string boolean inside `rule` is neither repaired nor reported:
  it reaches `_from_mapping` (`_op_grounding.py:208`) which (correctly) refuses a non-bool.
* **Why not caught before:** REV2-2 added a new boolean field and its tests feed Python `True`; no test fed the
  wire shape an openai_compat model actually returns (a JSON string).
* **Fix (one, generic):** a JSON-schema-driven coercion at the analyzer output boundary: every field the
  analysis tool schema types `boolean` accepts the JSON literals `true`/`false` written as a string
  (case/space-insensitive) and becomes a bool; anything else (`"có"`, `"yes"`, `1`) is left as is — no schema
  field declares an enum of words, so no word is accepted — and stays a question downstream. Applied in
  `repair_shape` (per consensus sample, before the gate and the vote — the consensus key includes `keep`) and in
  `ground_analysis` (the boundary the chat-refine door also passes). `_from_mapping` stays strict.

### N1/N2 — a requested notify without a verbatim quote is silently dropped
* **Reproduce:** `_ground_notify({"requested":True,"recipients":[]}, <instruction text asking for an FPT Chat
  message>, "", RecipientPolicy(closed), {}, ev)` → `requested: False`, only an event (§3).
* **All cases (measure-2):** N1 g1 tc05/06/09/23, g2 tc03/05/06/09, h1 ho04/10/12/14/16/22; N2 tc15, tc17, ho02/05/08/15
  (refused outside address + no verbatim quote ⇒ no evidence left).
* **Root (layer · file:line):** Governance grounding `_analysis_grounding._ground_notify` (`:298`). The evidence
  rule (quote on an instruction line / allowed written address / carried prior) is right, but (1) a missing or
  paraphrased quote is a missing evidence FIELD the model can complete, and it is never sent to the ONE repair
  turn (`_job_analyzer_repair.gate_problems` lists only rule-op fields); (2) when still unevidenced the request is
  dropped with an event only — no question reaches the person: silent loss (violates §0 fail-loud /
  degrade-to-resolvable).
* **Why not caught before:** pass 1 (CMP-7) removed the channel-word shortcut that used to mask (1)/(2); its tests
  asserted the drop (`…_alone_is_no_evidence…`) but nothing asserted that the person is asked.
* **Fix (one, generic, no keyword list):** (a) `gate_problems` also lists `/notify: missing required 'quote'` /
  `/notify/quote: not the user's exact words` for a requested notify whose quote is not on an instruction line
  (same format, same ONE repair turn; a quote found only in pasted data is not listed — data is never a request);
  (b) `_ground_notify` still never composes an unevidenced message, but now asks: the clarification copy (owned by
  the labels module) joins `clarification_needed` (the Portal's open-questions surface), the record
  `grounding.notify = {"unevidenced": "asked"|"data_only"}` is stored with the analysis (audit) and
  `agentos_teach_notify_unevidenced_total{outcome}` counts it. A quote planted in pasted data is dropped +
  counted, not asked.

**Correction found while verifying (§13.3 step 2, all samples):** the stored MEAS2 analyses show the string
direction sits in the UNTYPED `params_sketch.rules[].keep` (tc05/06/07, ho01/04/10/20/22), not in `rule.keep`, so a
tool-schema walk alone cannot reach it (`params_sketch` is `{"type":"object"}`). The rule evidence projection
(`_op_grounding._from_mapping`, the ONE reader for gate, consensus key and `_rule_params`) now reads every item by
`RULE_EVIDENCE_SCHEMA` through the same coercion. Three remaining asks (tc05, ho04, ho22) are
`consensus_split` questions (verified: their `open_question` equals `question_for(op, consensus_split)`): the k
answers disagreed on the key because `"false"` read as `None` and `false` as `False` — the projection fix removes
that split class (test below; raw samples are not stored, so not provable on those exact runs).

## 2. Changes (uncommitted)
| File | Change |
|---|---|
| `services/runtime/ai/_job_analyzer_output.py` | new `coerce_booleans(value, schema=None)` (walks `properties`/`items`; only the JSON literals `true`/`false`, trimmed, case-insensitive; default schema = `job_analyzer.ANALYSIS_TOOL_SCHEMA.input_schema`, lazy import) and `coerce_rule_evidence(item)` (by `RULE_EVIDENCE_SCHEMA`); `repair_shape` applies `coerce_booleans` first and names each path (`… boolean written as text — read as a boolean`, no value). |
| `services/runtime/ai/_op_grounding.py` | `_from_mapping` reads its item through `coerce_rule_evidence` (still strict: a non-bool after that ⇒ `keep: None` ⇒ asked). 500/500 LOC (import paren folded). |
| `services/runtime/ai/_analysis_grounding.py` | `ground_analysis` coerces booleans (chat-refine door too); new `notify_quote_evidence()` (`said`/`data`/`none`/`""`); `_ground_notify` returns `unevidenced`: `asked` ⇒ `requested:false` + `skill_labels.NOTIFY_CONFIRM_QUESTION` appended (dedup) to `clarification_needed`; `data_only` ⇒ dropped, no question; both ⇒ `grounding.notify = {"unevidenced": …}`, event, metric `agentos_teach_notify_unevidenced_total{outcome}` (new). Docstring updated (no channel-name evidence). 445 LOC. |
| `services/runtime/ai/_job_analyzer_repair.py` | `gate_problems` also lists `/notify: missing required 'quote'` or `/notify/quote: must be the user's exact words` (same ONE repair turn, same format; a data-only quote is not listed). |
| `services/runtime/ai/skill_labels.py` | `NOTIFY_CONFIRM_QUESTION = "Anh/chị có muốn nhận tóm tắt qua FPT Chat không?"` (claimed as the copy owner; exported). |
| `services/tests/test_teach_rec_f1_grounding.py` | new, 12 tests. |
`job_analyzer.py`, `_job_analyzer_schema_parts.py`: not changed (default-schema resolution keeps `job_analyzer.py` at 498 LOC).

**Contracts:** analysis `clarification_needed[]` (existing; Portal `teachDraftModel.openQuestions`) may now carry the
notify question; `analysis.grounding.notify` new optional `{unevidenced: "asked"|"data_only"}`; repair prompt problem
strings above. No API/DB/schema change. No keyword or channel-name acceptance anywhere.

## 3. Tests (PG :5434, `-n 0`, worker `teach_f1`)
* New file: **12 passed**. Mutation (each fix reverted alone, file restored): repair_shape coercion → 1 red;
  ground_analysis coercion → 1 red; evidence projection coercion → 2 red; notify repair listing → 3 red; ask
  (clarification) → 3 red.
* Regression `test_teach_rec*.py` + `test_guard_surfaces.py` + 36 other files importing the changed/adjacent modules
  (`_op_grounding|_analysis_grounding|_analysis_consensus|_rule_params|team_compose|job_analyzer*|skill_labels|…`):
  **1462 passed, 6 failed, 3 errors** — all 9 are pre-existing and reproduce with my patch reverted
  (`pb_clock`, `s2l_runstart`×2, `s2l_schedule`×2, `pi_dispatch`×3 errors: `workflow_versions.tenant_id` NOT NULL on the
  :5434 DB; `test_teams_unified_flow_be::…analyzer_mode` 500 — same on baseline). An intermediate run showed
  `test_teach_rec_compose::test_second_domain…` and `pi_compose::test_operands…` red while F2 was mid-edit in
  `_rule_params.py`; both green on re-run.
* `ruff check` clean on all changed files; no env reads added.

## 4. Offline re-compose of stored MEAS2 analyses (structure only; `scratchpad/f1/recompose.py`, HEAD vs F1, F2's in-flight `_rule_params` present in both)
| Run·case | string `keep` | filter asked HEAD → F1 | skills HEAD → F1 |
|---|---|---|---|
| g1 tc06 / g2 tc06 | `"true"` | asked → **composed** | 5 → 6 |
| g1 tc07 / g2 tc07 | `"true"` | asked → **composed** | 3 → 4 |
| h1 ho01 | `"true"` | asked → **composed** | 4 → 5 |
| h1 ho20 | `"true"` | asked → **composed** | 4 → 5 |
| g1 tc05, h1 ho04, h1 ho22 | `"false"`/`"true"` | asked (consensus_split stored in the analysis) | — |
| h1 ho10 | `"true"` | asked: `between` filter (A3, F2's area) | — |
N1/N2: all 22 listed cases (g1 6, g2 6, h1 10) stored `notify` with **no quote at all**. Re-grounding each as
requested now yields **asked** (question card) instead of a silent drop; live, the repair turn first asks the model for
the quote. Stored analyses carry no raw answers, so the repair effect is verified through the analyzer with a fake LLM
(tests), not on those runs. **A live golden re-measure is required (orchestrator).**

## 5. Decisions (for §Design)
* AD-F1-1: boolean coercion is schema-driven, JSON literals only; a word (`có`/`yes`) is never accepted since no schema
  field declares a word enum.
* AD-F1-2: a requested notify still unevidenced after the one repair is asked (`clarification_needed`), never composed;
  a quote found only in pasted data is dropped + counted, not asked (data is never a request; keeps injection quiet).
* AD-F1-3: the clarification copy lives in `skill_labels` (persona/labels owner; "An Thông Báo" is there).

## 6. Requests / debt
* REQUEST (`_analysis_consensus.py` owner): `_vote_notify`'s inline split question "Anh chị có muốn gửi kết quả qua FPT
  Chat không?" should use `skill_labels.NOTIFY_CONFIRM_QUESTION` (one copy; P3).
* Debt P3: `_op_grounding.py` is at its 500-LOC budget (no headroom). Debt P3: the person's "có" answer to the question
  re-enters through chat refine and must quote ≥ 2 words (`MIN_QUOTE_WORDS`) — confirm in the live lane.
