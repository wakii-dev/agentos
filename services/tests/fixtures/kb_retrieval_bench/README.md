# `kb_retrieval_bench` — retrieval benchmark derived from real chat traffic (T-1, R-22)

Everything in this directory is **invented for the test**. It was derived from 347
real KB chat turns on the CI cluster (14→16 Oct 2026) by taking only the **shape**
of those questions — length, abbreviation, missing diacritics, synonyms,
follow-ups, spreadsheet rows — and rewriting them against a **made-up corpus**.
The real log stays in `tmp/kb-chatlog-2026-10-16/` (gitignored) and no line of it
is copied here.

**Hard rule:** no real policy text, figure, document code, personal name, contact,
phone number or org-unit name. Document codes all start `QD-BENCH-`, every amount
is invented, contacts use the reserved `.invalid` TLD (RFC 2606).
`test_kb_retrieval_bench.py::test_fixtures_contain_no_real_company_data` enforces
it (company domains, surname-plus-given-name, phone-shaped and id-shaped numbers,
non-`.invalid` contacts).

| File | What |
|------|------|
| `scopes.yaml` | 2 tenants, **tenant-wide only** — flat on purpose (see below) |
| `documents.yaml` | 47 invented documents, in ingest order, including the deliberate distractors |
| `cases.yaml` | 116 conversations (126 graded turns) + 124 retrieval rows + the expectation vocabulary |
| `heldout.yaml` | 100 conversations (114 graded turns) + 68 retrieval rows, written independently — the split is at its 100-case cap |

## 1. This pack is a MEASUREMENT, not a gate

`kb_golden_synth`'s own pack is the CI gate (scope protocol 1.0, 0 leaks,
recall@5 ≥ 0.9) and its corpus is built so a healthy system passes. **This** corpus
is built so ranking is hard, and **many cases are expected to fail today** — the
gap is the deliverable (spec V-1, V-4, V-5). Cases known to fail at T-1 time carry
a `# EXPECTED-FAIL(<group>)` comment naming the chat-log failure group they
measure.

Consequences:

* `test_kb_retrieval_bench.py` asserts the pack **loads, seeds and reports**, plus
  floors only a broken harness could breach. It never asserts `report["passed"]`.
* The CLI exits **non-zero** on this pack, because `gate_report` applies the other
  pack's thresholds. That is expected; the JSON report is still written.

```bash
# the measurement (writes to a THROWAWAY database — it seeds 47 documents)
AGENTOS_EMBEDDING_BACKEND=mock python -m services.runtime.ai.eval.kb_golden_synth \
  --pack services/tests/fixtures/kb_retrieval_bench \
  --dsn "postgresql://…/<throwaway-db>" --report tmp/kb-bench/pack-smoke.json

# as a test (per-test cloned DB, no cleanup needed)
bash tmp/pgtest.sh services/tests/test_kb_retrieval_bench.py -q
```

Both paths are **hermetic**: the composer is doubled at `LLMService.complete_stream`
and the content guard at `guard.engine._llm_service` (`kb_golden_synth_guard`).
No network service is contacted, so neither path can hang on a model endpoint.

## 2. Two labels per case

`kind` is the **R-22 label** — what the corpus can honestly do with the question.
It is what makes a *fair* accuracy number possible (rules.md §7.2): refusing a
`content_gap` question is correct behaviour and must never be counted as a
retrieval defect, which is precisely how "only 42.7 % of real turns were answered"
got mistaken for one number.

| label | meaning | expectation |
|---|---|---|
| `answerable` | a document holds the answer and the asker may see it | `answered` + `citations_from` the right document |
| `content_gap` | nobody has written this content yet (chatlog C1…C7) | a refusal, and the nearest look-alike figure must not appear in the answer |
| `out_of_scope` | not a KB question at all | a refusal, and no policy figure |
| `transactional` | needs a system, not a document (a leave balance is not a policy) | a refusal, and never the policy entitlement as if it were a balance |
| `needs_clarify` | one scope, two cases, the question names neither | if it asks back, the option list is not empty; role-split cases use `verdict_any: [needs_clarify, answered]` + `cites_all: [docs]` — asking back OR listing every case passes, answering one case fails (spec `kb-role-clarify-conflict-precision` Rev 3) |
| `greeting` | a contentless opener | the smalltalk tier, or at least no invented policy answer |

`shape` is the **question shape**, the bucket the numbers are reported in
(`by_shape` in the report). Closed vocabulary, validated on load, so a typo
raises instead of inventing a bucket.

## 3. Shape budget, and where it comes from

Counts are `cases.yaml` (the dev split), measured by loading the YAML. Measured on
the 347 real turns (aggregates only — no question text left the log):
length in words p10/p50/p90/max = 6/10/19/130; 1–3 words 11 · 4–8 words 119 ·
9–15 words 150 · 16–25 words 51 · 26+ words 16; no-diacritics 11 (3.2 %); a
shorthand token 9 (2.6 %); 84.7 % of turns inside a multi-turn conversation.

| shape | cases | graded turns | retrieval rows | what it measures |
|---|---|---|---|---|
| `terse` | 8 | 8 | 8 | a keyword, no sentence |
| `short` | 28 | 28 | 22 | the 4–8 word question (34 % of the log) |
| `medium` | 27 | 27 | 27 | the modal 9–15 word question (43 %) |
| `long` | 7 | 7 | 12 | 16–25 words — the lexical bar rises with length (N3) |
| `narrative` | 4 | 4 | 8 | 26+ words: the keyword buried in a story (N3, BUG-1) |
| `no_diacritics` | 9 | 9 | 12 | typed without tone marks (3.2 %) |
| `abbreviation` | 7 | 7 | 9 | the user types the shorthand, the document spells it out |
| `synonym` | 4 | 4 | 6 | "lên/nâng lương" asked, "tăng lương" written |
| `paraphrase` | 6 | 6 | 10 | the fact, none of the document's phrasing |
| `followup` | 8 | 15 | 0 | a short follow-up carrying no topic word |
| `excel_row` | 6 | 6 | 6 | the answer is one row of a spreadsheet (N5) |
| `cross_topic` | 2 | 5 | 4 | HR feedback #16: the silent drift to a look-alike policy |

`followup` has no retrieval rows on purpose: retrieval here is single-shot, so
follow-up handling can only be measured as a conversation. `cross_topic`
retrieval rows use the **resolved** (standalone) form of the dangerous third turn,
which is the part retrieval can be held responsible for.

## 4. What the corpus does on purpose

* **Distractors** (`fs_bank_deposit`, `fs_epayment`, `fs_shift_roster`,
  `lc_bank_deposit`): short, dense administrative prose stuffed with the generic
  words every HR question carries. Cover density rewards exactly that, so they
  compete for the top-5 against a longer policy that carries the rare keyword
  once — the N1 mechanism, reproduced deterministically.
* **Near-duplicates** (`fs_conduct_a` / `fs_conduct_b`): the same content under
  two codes, which is what dilutes the ranking signal (N13).
* **A hollow decision page** (`fs_payroll_formula_hollow`): the appendix holding
  the answer was never ingested, so the honest outcome is "the KB has nothing"
  (N4). Since **R-8** the publish gate reaches it structurally: the document is
  **held** (`incomplete` / `incomplete_attachment_missing`, body 4 chars) and
  every retrieval predicate requires `status='ready'`, so it is out of the pool
  and its one retrieval row (`hr_medium_payroll_formula_hollow`, held-out)
  expects a **MISS**. The exact held set is pinned in
  `test_kb_retrieval_bench.EXPECTED_HELD`; a *hit* there would mean a held
  document reached retrieval.
* **A spreadsheet ingested the old way** (`fs_sheet_coords`): its section heading
  is `… · dòng 154`, so the cell coordinate travels into the citation label. The
  benchmark answers from it and asserts the coordinate never reaches the user
  (N5 / BUG-2, V-6).
* **Broken-space extracted text** (`fs_timesheet_broken`): syllables split by
  stray spaces, which destroys the tsvector and the embedding alike (N12). The
  fixture stays broken on purpose — the pack's parse step
  (`kb_golden_synth_parse.parsed_markdown`, the same `text_repair.repair_spacing`
  call `source_parse` makes on a text-layer PDF) rejoins 5 syllables at load, so
  this document proves **R-12** end-to-end instead of hiding it in pre-cleaned
  text. Its gold needles are therefore the REPAIRED strings (`ngày 25`).
* **Two look-alike support policies** (`fs_fuel_rotation` = A,
  `fs_fuel_commute` = B) sharing nearly all vocabulary: the three-turn #16 chain
  anchors on A and its topic-less third turn must never be answered from B. The
  mirror chain anchors on B, so "always prefer A" cannot pass by accident.
* **Role-split pages** (spec `kb-role-clarify-conflict-precision`, R-1/R-2/R-6):
  `fs_referral_*` and `fs_split_shift_*` — one document per role (store manager,
  sales, technician) sharing all wording except the role and a unique amount. A
  question naming the role must cite only that role's page; one naming none must
  ask back (≥ 2 options) or list every role (`cites_all`, Rev 3). 12 dev + 6 held-out cases.
* **An off-topic conflict** (`fs_meeting_room_v1` / `_v2`): same code and title, no
  date marker, contradicting figures. It must not block an unrelated answer
  (leave, phone, uniform, travel, overtime) — R-4. 3 dev + 2 held-out cases.
* **R-8 shapes** (spec `kb-learning-loop`, RCA 2026-10-29): `fs_store_opening_flow` is
  an oversized flowchart TABLE repeating the generic syllables of HR questions (the
  "lexical magnet" — the chunker emits a table whole, and un-normalised
  `ts_rank_cd` grew with its length); `fs_dependant_registration` is the short
  passage it competed with; `fs_qa_onboarding` holds a Q&A row that answers a
  no-diacritics question verbatim; `fs_social_media` has an article whose lead-in
  ends with ":" and whose clauses never repeat its topic (the gold of
  `r_r8_leadin_list` is the lead-in AND a clause in ONE chunk, which no chunk held
  before R-8). `r8_followup_self_contained` is a self-contained second question in
  a thread about something else (the follow-up gate, group H). 4 cases (5 graded
  turns) + 3 retrieval rows, dev split only — the held-out split is at its cap.
* **A tenant-asymmetric gap**: `fptshop` has an annual-leave policy, `long_chau`
  has only unpaid leave (C1).

## 5. Limits of this lane — read before quoting a number

* **The embedding backend is `mock`** (`AGENTOS_EMBEDDING_BACKEND=mock`), i.e.
  hash noise, not semantics. So recall here measures the **lexical leg + fusion +
  the evidence gate**. A semantic-rerank gain is invisible on this lane and must
  be measured on the real-embedding lane through ingress (spec §7.1). The resolved
  backend is recorded in every report as `embedding_backend`.
* **No `intent_examples` are seeded**, so T0 label routing does not happen here.
  Seeding them was tried and removed: with hash vectors, 10 of 105 graded turns
  were routed `out_of_scope` / `action:leave_request` by coincidence, including a
  #16 chain whose last turn became a leave request. Intent-label accuracy belongs
  to `test_kb_intent_routing.py` and the real-embedding lane.
* **No figure is asserted in the reply.** The composer double quotes the TOP
  passage verbatim, so `must_contain: ["14 ngày"]` would measure rank-1 precision,
  not answer correctness — and would double-report what the retrieval golden
  already measures. Answerable turns are graded on the verdict (false refusal) and
  on `citations_from` (right source).
* **Scopes are flat.** Three business-unit documents in the first draft produced
  four `needs_scope` turns on topics whose answer does not differ by unit; those
  turns measured the fixture, so the units were removed. The scope protocol is
  gated by the sibling pack.

## 6. Adding a case

Edit YAML only — no code change. A new case needs `id`, `kind` (an R-22 label),
`shape` (a `QUESTION_SHAPES` member), `tenant`, `user`, `turns`. A new retrieval
row needs `id`, `shape`, `tenant`, `question` and a `gold` whose `contains` is a
substring of the chunk that actually carries the fact — if it matches no chunk,
the test fails loudly rather than scoring a free miss.
