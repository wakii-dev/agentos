# teach-recorded-workflow-e2e — final measure 5 (REV3-7 fix + MEAS5)

> Agent `teach_fin` · 2026-10-22 · HEAD 3a2f77d + the uncommitted diff below (nothing committed)

## 1. REV3-7: activation gated on open blocking `rule_questions` (R-9 / R-10)

**Rule, one definition on both sides.** A `rule_questions` card is *open* when:
- `blocking` is not `false`, **and**
- it names no `map_step_id`.

A rule held back as a question is a step that was not built, which is a missing node, so activation waits until the person answers it. Chat then re-proposes, and the re-propose drops the card.

Two kinds of card never block:
- **Notes** (`blocking: false`): the step was built.
- **A map's list question** (`map_items`, which carries `map_step_id`): the activation form supplies the list, and `_teach_activation_extras` already refuses a map with no rows (`rows_required`). Gating it here would block a person who has already filled the list.

The rule is structural (the card's own flags). There is no kind list.

| Side | Change |
|---|---|
| Server, `services/api/_teams_contract.py` | New `open_rule_questions(team_proposal)`. |
| Server, `services/api/routes_teams_activate.py` | `activate` is the one implementation behind `/teach/{sid}/activate` and the v2 facade. After the contract gate it now refuses with 422, code `WORKFLOW_CONTRACT_INVALID`, and nothing is published (the session stays `draft`). The response carries: `reason: "open_questions"`; `open_questions: [{op_index, kind, question}]`; `errors[]` with code `OPEN_RULE_QUESTION` per card; detail "Còn N câu hỏi về quy tắc chưa trả lời — bước đó chưa được dựng." The gate is always on, like the contract gate, not opt-in like the publish gate. |
| Portal, `services/ui-v2/src/components/teach/teachDraftModel.ts` | New `openRuleQuestions(draft)`, the same rule. `activationReadiness` returns `{ready:false, reason:"Còn N câu hỏi về quy tắc chưa trả lời."}` right after the "no steps" check, so Kích hoạt is disabled with that reason. |
| Portal, `services/ui-v2/src/lib/teachApi.ts` | `TeachRuleQuestion.map_step_id?` added (the producer, `_compose_sources._items_question`, already emits it). |
| Producer fix, `services/runtime/ai/_sample_sources.py` | The `sample_source` card now carries `blocking: False`. |

**Why the producer fix.** The `sample_source` card is a note: the team is built, and the file is read as the sample of a declared source. The card only says how the file was read, exactly like `write_target_cards`. Before this fix it was flagged as a question by default. With the new gate it would have blocked activation for every teach session that pastes a sample header.

**Side effects of the producer fix:**
- The Portal now lists it under notes, not questions.
- The golden extractor (`_asks`) no longer counts it as a clarification. The golden effect is measured in §3: there was no clarify regression.

**Contract.** `/teach/{session_id}/activate` is **not** in `contracts/openapi/agentos-core.yaml` (grep: no activate path). So the 422 shape is not contracted. Ledger row requested in §5.

## 2. Tests

All ran on PG :5434, `-n 0`, private worker `teach_teach_fin`.

**New file `services/tests/test_teach_rec_fin_question_gate.py`, 4 tests:**
- Two open questions + one note ⇒ 422 that names `op_index` [3, 5], `reason`, and the `OPEN_RULE_QUESTION` codes. The session stays draft with no activation.
- Note + map list question only ⇒ 200 with a `workflow_id`.
- Unit test of `open_rule_questions`.
- The `sample_source` card is `blocking: False`.

**RED when reverted (checked):**
- Server gate disabled ⇒ the 422 test fails.
- `blocking: False` dropped from `_sample_sources` ⇒ the note test fails.
- After restoring both: 4 passed.

**Regression run:**
- `test_routes_teams_activate`, `test_routes_teach`, `test_v2_setup_activate_owner`, `test_teach_rec_pa_compose`, `test_teach_rec_gi_wiring`, `test_routes_teams`: **142 passed**.
- All `test_teach_rec_*.py` + `test_routes_teams_trial_readiness` + `test_intake_column_check`: **821 passed, 5 skipped**.
- `ruff`: clean.

**Portal:**
- New `src/components/teach/teachRuleQuestionGate.test.ts`, 3 tests. It goes RED (1 failed) when the readiness check is neutralised.
- `vitest src/components/teach`: **20 files / 200 tests passed**.
- `npm run check:fe`: exit 0.

**File sizes:** `_teams_contract.py` 431, `routes_teams_activate.py` 368 (≤ 400), `teachDraftModel.ts` 384. All within budget.

## 3. MEAS5 on kind

The run used `scratchpad/meas5/kind.sh` with the kind mutex and a trap; the lock was released at 20:05.

**Deploy and image check:**
- Deployed api, worker, ui-v2, bff, edge-gateway.
- md5 is **OK for all 13 files** in api + worker. That covers every runtime file changed in 3a2f77d (`_compose_sources`, `_device_map`, `_device_params`, `_rule_evidence`, `team_compose`), plus `_sample_sources`, `_teams_contract` and `routes_teams_activate`.
- The ui-v2 bundle contains the new gate copy.
- `teach_compose_extract` runs locally, so it needs no image check.

**Golden ×1 vs MEAS4:**

| set | strict MEAS4 → MEAS5 | lenient |
|---|---|---|
| cases.json (23) | 0.6957 → **0.6957** (±0) | 0.9078 → 0.9305 |
| heldout.json (22) | 0.6364 → **0.6818** (+0.045) | 0.9026 → 0.9206 |

**Flips:**
- cases: tc06 ✅→❌ (node_count 7 vs 5, edges), tc17 ❌→✅.
- heldout: ho01 ✅→❌ (no notify node, node_count), ho05 ❌→✅, ho07 ❌→✅.
- clarify / ambiguous / injection categories stay at 1.0.

**Do the flips come from the `sample_source` change?** Neither regressed case (tc06, ho01) carries a `sample_source` card in either run. Cases with a card in MEAS5: tc09, tc14, tc22, ho07, ho11. Their failures are structural (graph shape), so I read both regressions as model variance at ×1, not this change. Not proven: one sample per run.

**Score exit 1** on both sets: still below the 0.9 R-2 threshold, unchanged.

**Report files:**
- `scratchpad/meas5/report_{g1,h1}.md`
- `scratchpad/meas5/cmp_meas4_{g1,h1}.md`
- runs in `scratchpad/meas5/runs/`

**Lanes (6/6 PASS):**

| lane | checks | time |
|---|---|---|
| teach_recorded | 55/55 | 384s |
| teach_recorded_generic | 55/55 | 419s |
| mcp_onboarding | 50/50 | 114s |
| device_recon | 26/26 | 21s |
| device2 | 60/60 | 12s |
| device1 | 48/48 | 130s |

Logs: `tmp/e2e-local/20261022-194700-17013/`.

The teach_recorded lanes still reach both activation outcomes they test:
- the early 422 that names `paramSets`;
- the scheduled activation with the list.

So their fixtures produce no open blocking question. The `map_items` card is correctly not counted. mcp_onboarding N-1 still gets `ERR_MCP_APPROVAL_REQUIRED`, which means the new gate does not shadow it.

## 4. Decisions (for the orchestrator to sync into the spec §Design)

- **AD-FIN1:** "open question" = `blocking !== false && !map_step_id`, the same rule server-side and in the Portal. The map list question is excluded because the activation form answers it and `rows_required` gates it.
- **AD-FIN2:** the `sample_source` card is a note (`blocking: false`), consistent with `write_target_cards`. Its producer was fixed rather than special-cased in the gate.
- **AD-FIN3:** the gate is always on and sits after the contract gate, before any persistence. Trial and `/validate` are deliberately **not** gated: a person may trial before answering. The "explicit skip this step" alternative from the review was not built (no-gold-plating; open question for B if wanted).

## 5. Debt rows (orchestrator writes the ledger)

| Sev | Area | Description | Proposed fix |
|---|---|---|---|
| P3 | api/contracts | The 422 of `POST /teach/{sid}/activate` (incl. `reason: open_questions`, `open_questions[]`) is not contracted: the activate route is absent from `agentos-core.yaml`. | Contract the activate route and its problem extensions. |
| P3 | ui | The Portal shows the readiness reason but does not render the server's `open_questions` extension from a 422 (only reachable on a stale or direct API call). | Map `OPEN_RULE_QUESTION` issues in the activate error presenter. |
| — | REV3-7 | Fixed (this handoff). | Status Done (evidence §2/§3). |

## 6. Files changed (uncommitted)

- `services/api/_teams_contract.py`
- `services/api/routes_teams_activate.py`
- `services/runtime/ai/_sample_sources.py`
- `services/ui-v2/src/components/teach/teachDraftModel.ts`
- `services/ui-v2/src/lib/teachApi.ts`
- new `services/tests/test_teach_rec_fin_question_gate.py`
- new `services/ui-v2/src/components/teach/teachRuleQuestionGate.test.ts`
- this handoff

**Not updated (docs owner):** the user guides (`docs/guide/user-guide.html`, `agentops-user-guide.html`) still need one line about the new reason text on the Kích hoạt button.
