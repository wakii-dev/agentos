# kb-role-clarify-conflict-precision — stage 1 · agent `ctx` (R-1, R-2, R-4 · T-2, T-4)

> Spec: `docs/specs/kb-role-clarify-conflict-precision.html` (B duyệt 2026-10-29). Owner KhoiPD@fpt.com.
> No commit (per stage rules). Harness components: Context (R-1/R-2), Governance (R-4).

## Files

| File | Change | LOC |
|---|---|---|
| `services/runtime/ai/kb_branch.py` | **new** — the one definition of "branch" (grouping, headings, distinguishing terms, named branch, narrow, evidence documents) | 351 |
| `services/runtime/ai/kb_clarify.py` | `_Section`/`_group`/`_normalised` moved to kb_branch; `detect` built on kb_branch; new `Clarification` + `decide` | 429 |
| `services/runtime/ai/kb_answer.py` | `decide` (narrow / ask back) now runs BEFORE the conflict gate; gate gets `evidence_document_ids` | 500 |
| `services/runtime/knowledge/conflict_gate.py` | `blocking_conflicts(..., evidence_document_ids=None)`; `not_in_evidence` log | 181 |
| `services/tests/test_kb_branch.py` | **new** — 14 tests (12 pure + 2 PG cascade) | 232 |
| `services/tests/test_kb_conflict_gate_evidence.py` | **new** — 5 PG tests (3 gate + 2 cascade) | 151 |

Spec §Design "Autonomous Decisions": 8 bullets added (R-1 AD-1 … out-of-scope abbreviation).

## API (kb_branch)

```python
MIN_SECTIONS = 2; SCORE_RATIO = 0.9; HEADING_SEP = " › "     # re-exported by kb_clarify
heading_of(path: str, first_line: str) -> str
group(hits) -> list[Section] | None                           # None = never branch (a hit without section_id)
branches(hits, *, question, score_ratio: float | None = SCORE_RATIO,
         covers=covers_topic, row=is_row) -> Branches | None  # score_ratio=None: find a NAMED branch
named_branch(found: Branches | None, *, question) -> Branch | None
narrow(pool, branch: Branch) -> list[dict]                    # named sections + neutral hits, pool order
narrow_named(hits, *, question, covers=..., row=...) -> list[dict] | None
option_label(section, chosen) -> str
evidence_document_ids(hits, *, question) -> list[int]         # on-topic docs; none provable ⇒ whole pool
Section(section_id, document_id, score, path, document_title, text, first_chunk_id, first_line)
  .heading · .branch_heading ("title › heading") · .terms
Branches(top, rivals).candidates / .distinct(section)
Branch(section_ids: frozenset[int], competing: frozenset[str])
```

## Return contract

- `kb_clarify.detect(hits, *, question) -> tuple[ClarifyOption, ...]` — **unchanged shape**: options
  (+ R-4 escape) or `()`. Still `()` when the question names a case.
- `kb_clarify.decide(hits, *, question) -> Clarification` — new, used by the cascade:
  `Clarification(narrowed=tuple(hits))` when the question names a case (R-1);
  `Clarification(options=detect(...))` otherwise (`()` = no ambiguity). `decide` calls `detect` through the
  module namespace, so `monkeypatch.setattr(kb_clarify, "detect", …)` (test_kb_answer_cascade) still bites.
- `conflict_gate.blocking_conflicts(conn, tenant_id, *, document_ids, evidence_document_ids=None)` —
  `None` = old rule. Blocks iff a side of an open `document:`↔`document:` conflict is in
  `pool ∩ evidence` and both sides are `ready` (OQ-3: one side in evidence still blocks).
- Cascade order now: admission → section pin → scope → evidence gate → **decide (narrow / ask back)** →
  conflict gate (evidence = `kb_branch.evidence_document_ids(narrowed hits)`) → table plan → compose.

## Tests (PG 5434, mutex held only while pytest ran)

Exit gate (`test_kb_branch test_kb_conflict_gate_evidence test_kb_clarify test_kb_clarify_intent
test_kb_answer_cascade test_kb_golden_synth test_kb_answer_verify` + `test_kb_conversation
test_s26f_kb_tier_labels test_kb_scope_ancestry`, `-n 4`): **275 passed**, 0 failed. ruff clean on the 6 files.

Broader `services/tests/test_kb_*.py` in this worktree: 18 failed + 11 errors, all in files this agent did
not touch (`test_kb_doc_actions_matrix`, `test_kb_faq_provenance`, `test_kb_lifecycle_admin`,
`test_kb_settings_admin`, `test_kb_openapi_route_coverage`). Clean `HEAD` (5f9ae312) detached worktree:
only the 2 `test_kb_openapi_route_coverage` failures are pre-existing; the others come from OTHER
agents' uncommitted files in this shared worktree (modified `knowledge/__init__.py`,
`knowledge/faq_provenance.py`, ~30 untracked `services/runtime/knowledge/*.py`). Overlay run = clean HEAD +
ONLY this agent's 6 files, all `test_kb_*.py`: **5988 passed, 2 failed** (the 2 pre-existing openapi ones);
its 11 ERRORs were `caplog` tests broken by the `-p no:logging` flag of that run, not by this change.
Baseline worktree removed afterwards.

## Red-on-revert (each fix reverted alone, the 2 new test files run)

| Mutation | Red tests |
|---|---|
| M1 cascade does not apply `narrowed` | `test_named_branch_answer_cites_only_that_branch` |
| M2 `decide` never narrows | 4 (narrow pure ×3 + cascade cite) |
| M3 no set-aside of branch words in topic check | 7 |
| M4 branch heading without document title (no cross-doc) | 8 (incl. both PG cascade tests) |
| M5 "named" = any overlap instead of most overlap | `test_the_case_named_by_the_most_question_words_wins` |
| M6 cascade passes no evidence set | `test_off_topic_conflict_in_the_pool_does_not_block_the_answer` |
| M7 gate ignores evidence set | 2 |
| M8 evidence set without fail-closed fallback | `test_evidence_documents_fail_closed_to_the_whole_pool` |

## Decisions / notes for stage 2 + orchestrator

- R-6 metrics not added here (stage 2 owns): hook points are `kb_answer` (`branched.narrowed` /
  cross-document ask-back — options whose `document_title`s differ) and the `not_in_evidence` log in
  `conflict_gate.blocking_conflicts`.
- R-3 (`subject_mismatch`) can reuse `kb_branch.named_branch` + `Branch.competing` on the cited chunks.
- Bug caught during this stage: an edit misplaced `referenced.update(...)` so the gate never blocked; the
  new same-topic tests caught it before hand-off.
- Not done: abbreviations ("TVDVKH") do not name a branch (shorthand dictionary scope); E2E on kind,
  golden 60, review, scan → stage 3.
