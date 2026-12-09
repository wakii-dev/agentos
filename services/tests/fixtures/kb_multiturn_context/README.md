# `kb_multiturn_context` — multi-turn context golden (spec `kb-faq-generation-coverage` R-16, T-13)

Everything here is **invented for the test** and safe to track: no real policy
text, figure, person, contact or org unit. Org units are the fictional `Khối
Orion / Vega / Lyra / Draco`; every amount, deadline and form code (`HS-01`,
`GMT-…`) is made up. Written by an agent that had not read the rewrite code or
prompts (R-16), so the chains measure behaviour, not the implementation.

| File | What |
|------|------|
| `documents.yaml` | the 5 synthetic HR documents: key · tenant · title · doc_code · file |
| `documents/*.md` | their text — upload each one to the KB of `tenant`, tenant-wide, with exactly the listed title and doc code |
| `conversations.jsonl` | 34 chains of 2–3 turns, the `kb_golden_build` conversation format |

## Chain kinds (`kind`)

| kind | chains | what must happen |
|------|-------:|------------------|
| `switch_subject` | 6 | keep topic + conditions, change ONLY the subject/audience (incl. the #2817 shape `mt_switch_subject_01`) |
| `switch_unit` | 5 | keep the topic, change ONLY the unit |
| `followup_dossier` | 6 | dossier / deadline of the topic just answered |
| `calc_prior` | 6 | compute from a figure of the previous answer (`expect.derivation` shows the sum). While showing computed totals is switched off (`AGENTOS_KB_CALC_DISPLAY`, default OFF, #2871) a turn that carries `derivation` is scored on the intended behaviour instead (`eval/kb_golden_computed.py`): the reply must say the "chưa tính được" gap line and must NOT state the computed total; set the same variable when scoring a run made with the display on, and the total is required again |
| `unrelated_new` | 6 | a new, unrelated question — nothing of the old topic may carry over |
| `ambiguous` | 5 | genuinely ambiguous turn — the bot must ask back |

Units switch **inside one tenant**: a conversation runs as one account in one
tenant, so a tenant switch mid-conversation is not a reachable state.

## Turn `expect` (extends the `kb_golden_build` shape)

`verdict` · `accept` · `key_facts` (verbatim from the documents, or derived —
then `derivation` says how) · `must_not` (compared diacritic-folded, so only
multi-word phrases) · **`outcome`** `answer | ask_back | abstain` · **`cited_docs`**
(titles an on-topic answer may cite; empty for ask_back / abstain). No
`reference_answer`, so every turn stays in the `excl_qa_sheet` cohort.

## Run (through the real ingress, R-16 / §Verification)

```bash
python -m services.runtime.ai.eval.kb_golden_run \
    --golden services/tests/fixtures/kb_multiturn_context/conversations.jsonl \
    --out tmp/kb-golden-runs/multiturn-<ts>/ --user-for fptshop=<account>
python -m services.runtime.ai.eval.kb_golden_score --no-similarity \
    --golden services/tests/fixtures/kb_multiturn_context/conversations.jsonl \
    --run tmp/kb-golden-runs/multiturn-<ts>/
python -m services.runtime.ai.eval.kb_golden_report \
    --compare tmp/kb-golden-runs/multiturn-baseline tmp/kb-golden-runs/multiturn-<ts>/
```

Chain metrics land in `scores.json` → `chains.overall` / `chains.by_kind`
(`services/runtime/ai/eval/kb_golden_chain.py`). The fixture test is
`services/tests/test_kb_multiturn_context_fixture.py`.
