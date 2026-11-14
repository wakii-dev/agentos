# fix-2076 chat slot cue — stage 1 done

Issue: GitLab #2076 · branch `fix/2076-capability-registry-orchestrator` · harness component:
**Context** (slot grounding) + **Validation/Governance** (an ambiguous stated value is asked).

## Failure → root → why not caught

- Turn «truy vết thao tác log center cho đơn 312811048811794648221253 ticket TEST-3» on
  `wf_ams_log_trace.fptshop`: `order_code` and `payment_trans_code` share ONE loose pattern
  `^[A-Za-z0-9_-]{4,40}$`. Measured before the fix (`fill_deterministic` on the pack inputs):
  `order_code` readings = `truy, thao, center, 3128…, ticket, TEST-3`, same for
  `payment_trans_code`; `log_chain` read `truy, thao, log, center, cho, ticket` ⇒ all three
  ambiguous, only `ticket_key` filled.
- Root 1 — `services/runtime/intent/slots.py::fill_deterministic`: nothing tied a value to the
  slot the sentence names («đơn …»); `_exclusive` only separates values that fit ONE slot.
- Root 2 — `services/runtime/intent/plan.py::compile_plan`: `missing` = required-only, so an
  ambiguous OPTIONAL slot was never asked ⇒ the run went without it (silent).
- Not caught: slot tests only covered patterns tight enough to tell codes apart.

## Design (generic tier, no LLM, no per-workflow case)

1. **Cue** (`services/runtime/intent/slot_cues.py`, new): a slot's cue = head of its label
   (folded; parenthesised note and leading generic words `mã/số/code/id` dropped; name split on
   `_`/`-` when no label). A value is *named* for a slot when the ≤4 words right before it (after
   ≤2 fillers `số/là/mã/code/id`) equal the first k words of the cue. A value named for exactly
   ONE of the slots reading it belongs to that slot (removed from the others' readings; that slot
   drops its bare-word readings). Named for two slots (same label head) ⇒ stays ambiguous.
   Another code-like reading of the slot is kept (`đơn A và B` stays ambiguous).
2. **Caller-given code** is no longer a reading of another pattern slot (one stated value fills
   one slot) — prevents the form answer `order_code=X` from filling `payment_trans_code=X`.
3. **Ask** (`SlotFill.ask`): an ambiguous slot whose readings include a *stated* value (not a
   letters-only word a loose pattern accepts; or a named value; dates/numbers/enums/quoted always)
   is asked. `compile_plan(..., ask=)` adds it to `missing` (optional ones too) ⇒ the existing
   ask path (gateway `missing_params` → `chat_card_form.missing_form`) shows it as a field
   (not required). `gateway_turn` passes `ask` only when the caller gave no inputs, so a form
   answer is not asked again (no loop: the FE drops blank optional fields).
4. `slot_derive` settle passes (`Derived.settle`, `FromSlots.settle`) now use
   `dataclasses.replace` so `ask` survives; `slots.fill` likewise.

### Autonomous decisions

- Cue derived from the existing `label`, not a new input keyword (`x-agentos-cue`): every pack
  input already has a label; a keyword would leave existing inputs unfixed. Name words are used
  only when an input has no label (name-derived prefixes like `log` of `log_chain` would cue
  «log center» wrongly).
- "Bare word" = letters-only token (`str.isalpha`). Letters-only codes (e.g. Confluence space
  `XYZ`) still fill when they are the single reading (unchanged; test
  `test_a_link_that_cannot_be_read_is_not_replaced_by_a_word` relies on it), but an ambiguous
  optional slot whose readings are all letters-only is NOT asked (as before).
- Pre-existing hazard NOT changed (out of scope, would break the space-key case): a loose
  pattern slot whose only remaining reading is a plain word (e.g. `ticket`) can be filled with
  it when no other slot reads that word.

## Files changed

| File | Change |
|---|---|
| `services/runtime/intent/slot_cues.py` | new — `cue_of`, `resolve`, `stated`, `bare_word` |
| `services/runtime/intent/slots.py` | cue resolve before `_exclusive`; given-code exclusion; `SlotFill.ask`; docstring (448 LOC) |
| `services/runtime/intent/plan.py` | `compile_plan(ask=)` → `missing` |
| `services/runtime/intent/gateway.py` | passes `filled.ask` when the caller gave no inputs (500 LOC = budget) |
| `services/runtime/intent/slot_derive.py` | settle keeps `ask` (`replace`) |
| `services/tests/test_intent_slot_cues.py` | new — 6 tests (pure) |
| `services/tests/test_r3_gateway_slots.py` | +1 PG test through `gateway_turn` (cue fills; bare code asked; form answer not re-asked) |

## Verification

- `ruff check` (ruff 0.17.4) on the 7 files: All checks passed.
- `bash scripts/lint-guardrails.sh --staged` (the 7 files staged temporarily): ALL CLEAN.
- Local pure run (`--noconftest`, PG fixtures error out by design): 209 passed in the slot /
  plan / derive / options files + 6/6 new cue tests.
- Red when reverted (runtime files stashed, tests kept): 5 of 6 new tests fail
  (`test_the_cue_is_the_head_of_the_label` only tests the new module).
- Slot golden (`fixtures/intent_golden/slots.jsonl`) before = after:
  filled 68 / correct 68 / silent 0 / expected 69.
- EKS Job (PG harness), 26 files (slot/plan/gateway/derive/options/chat cards/kb chat routes/
  intent golden/mcp gate/s3_w6/ams_log_trace pack…), run `tmp/test-eks/20261114-150132-2535408`:
  **18 failed, 760 passed, 1 skipped**. All 7 new tests pass. The 18 reds are all SR-10.1
  (`test_handoff_only_inputs.py`, `test_s3_w6_golden.py`, `test_s3_w6_pack.py`) and are
  pre-existing: the same 3 files with the runtime changes stashed gave **18 failed, 102 passed**,
  identical FAILED list (`diff` empty). Not caused by this branch; to be logged as a red-on-ci issue.

Not checked: deploy + real chat E2E through ingress (local-overrides: done at the pre-MR gate).
