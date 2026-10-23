# teach-compose-v2 — Stage 5b · T-29 (agent c5b) — long-lesson contracts

> Spec `docs/specs/teach-compose-v2.html` R-28…R-34, D-32…D-37, §Tasks T-29. Worktree
> `tmp/wt-golden`, branch `feat/v3-teach-compose-golden`. Not committed. `contracts/` staged
> (`git add contracts`, needed by `make contracts-check`); nothing else staged. No kind.

## Files changed (all inside FILES TO WRITE)

| File | Change |
|---|---|
| `contracts/schemas/teach-skill-loop.schema.json` | +17 defs (LessonState and parts, Grounding ×4, ExamGrounding, Resume, PendingRoute/Unlock, RouteKind, LeafKind, GroundingBy, ErrorCode); SkillView += `element_digest`, `open_questions`; LoopView += `resume`, `pending_route`, `pending_unlock`; IrEdit += `grounding`; ExamResult += `grounding` (all required) |
| `contracts/generated/{python/schemas.py, ts/schemas.ts, rust/schemas.rs}` | regenerated (`make contracts-gen`; bundle 10 files → 171 types) |
| `services/runtime/ai/process_ir/enums.py` | `LESSON_SCHEMA`, `RouteKind`, `LeafKind`, `GroundingBy`, `GroundingAudit`, `UNGROUNDED_SOURCES`, `ContextCallKind`, `ContextPart`, `LessonErrorCode`. 445 LOC |
| `services/runtime/ai/process_ir/metrics.py` | 7 D-33…D-36 metrics + recorders; `agentos_teach_skill_corrections` buckets opened to `0,1,2,3,4,6,10,20` (v3 has no cap). 352 LOC |
| `services/runtime/ai/process_ir/refs.py` | **new** — the one reference resolver (D-26 + D-36). 252 LOC, imports only `_op_grounding.fold`, `assemble.{letter_index, skill_order}`, `enums.SKILL_SECTIONS` |
| `services/tests/test_teach_skill_loop_schema.py` | lesson state accept/reject/required, resume members, grounding oneOf partition, generated round-trip of LessonState, enum twins |
| `services/tests/test_process_ir_metrics.py` | D-33…D-36 registration, vocabularies, recorders, label rejection, open corrections bucket |
| `services/tests/test_process_ir_refs.py` | **new** — 54 cases |
| `services/tests/test_process_ir_compose.py` | **not touched**: R1 was already closed by s5i (`ir_version == IR_VERSION`, line 203) |

## Exact shapes for Stage 6+

### Lesson state — `TeachSkillLoopLessonState` (= `team_sessions.data.process_ir.loop`, D-32)

Every member is required; the object is closed.
```
{ lesson_schema: "1"                                  # enums.LESSON_SCHEMA
  phase: TeachSkillLoopPhase
  cursor: str(min1) | null
  focus_stack: [ElementRef]
  turn_index: [TurnIndexEntry]
  skills: { <element_id>: LessonSkill }               # value map
  letter_high_water: ProcessIrSkillLetter | null      # AD-C5B-1 (AD-T16-2)
  pending_route: PendingRoute | null
  pending_unlock: PendingUnlock | null
  wiring: { proposal_digest?: Digest, confirmed_digest?: Digest }
  exam: { result: ExamVerdict, ir_digest: Digest, at: date-time } | null
  resume: Resume }
TurnIndexEntry = { turn: int≥0, message_id: ^tcm_[0-9a-z]+$ | null, at: date-time,
                   route: RouteKind, skill_ids: [ElementRef] }       # no text member (R-29)
LessonSkill    = { element_digest: Digest, open_questions: [^q_[a-z0-9_]+$],
                   corrections: int≥0, last_test: {test_digest, result: TestResult, at} | null }
PendingRoute   = { turn: int≥0, proposed: ElementRef, candidates: [ElementRef] }
PendingUnlock  = { element_id: ElementRef, turn: int≥0 }
Resume         = { updated_at: date-time, updated_by: str(min1) | null, draft_version: int≥0 }
```
A v2 session upgraded by `lesson_state.load` (T-33) validates as:
`{lesson_schema:"1", phase:"plan", cursor:null, focus_stack:[], turn_index:[], skills:{},
letter_high_water:null, pending_route:null, pending_unlock:null, wiring:{}, exam:null,
resume:{updated_at, updated_by:null, draft_version}}` (pinned by a test).

### LoopView additions (D-29 + T-29)
```
TeachSkillLoop += { resume: Resume, pending_route: PendingRoute|null, pending_unlock: PendingUnlock|null }  # required
SkillView      += { element_digest: Digest, open_questions: [ProcessIrQuestion] }                       # required
                   # `question?` stays = the one Tím asks now; open_questions = all (resume, R-28)
ExamResult     += { grounding: { value_leaves: int≥0, ungrounded: int≥0 } }                            # required
```
Nothing new is reachable from the LoopView root that is IR, rule, evidence or an edit (test still green).

### IrEdit.grounding (D-34) — required, `[]` for lock/unlock/invalidate
```
TeachSkillLoopGrounding = oneOf (discriminated by `by`):
  GroundingTurn       { path: JSON-pointer, leaf: LeafKind, by: "turn", turn: int≥0 }
  GroundingCell       { path, leaf, by: "cell", file: str(min1), row: int≥0 (0-based, as ProcessIrCellEvidence), column: str(min1) }
  GroundingVocabulary { path, leaf, by: "enum" | "schema" }
```
Generated: Python `TeachSkillLoopGrounding` RootModel union (`.root` is the variant); TS union type;
Rust `enum TeachSkillLoopGrounding { Turn, Cell, Vocabulary }`.

### Enums (`process_ir.enums`, each equal to its contract enum — asserted)

| Python | Contract | Values |
|---|---|---|
| `RouteKind` | `TeachSkillLoopRouteKind` | cursor, explicit, classifier_confirmed, wiring, general, ambiguous |
| `LeafKind` | `TeachSkillLoopLeafKind` | value, ref, structure |
| `GroundingBy` | `TeachSkillLoopGroundingBy` | turn, cell, enum, schema |
| `LessonErrorCode` | `TeachSkillLoopErrorCode` | CONTEXT_BUDGET_EXCEEDED, LOCKED_ELEMENT_TOUCHED (wire: 409 SKILL_LOCKED), IR_UNGROUNDED (409) |
| `ContextCallKind` | (metric label only) | plan_element, skill_correct, rule_correct, skill_add, wiring_fallback, route_classify |
| `ContextPart` | (metric label only) | other_skill_lines (O4), skill_turns (O2), sample_rows (O3), neighbour_summaries (O1) — declared in the cut order O4→O2→O3→O1; `context.py` applies it |
| `GroundingAudit` | (metric label only) | plan_exit, exam |
| `UNGROUNDED_SOURCES` | frozenset | `IrEditSource` values ∪ `GroundingAudit` values |
| `LESSON_SCHEMA` | `LessonState.lesson_schema` enum | "1" |

Budgets/output caps (D-33 table) are NOT in enums — they are documented constants of `context.py`
(AD-SPEC4-3).

### Metrics (`process_ir.metrics`, default registry; unknown label ⇒ warning, no series)

| Metric | Labels | Recorder |
|---|---|---|
| `agentos_teach_context_tokens` (histogram 250…16000) | kind (ContextCallKind) | `observe_context_tokens(kind, tokens)` |
| `agentos_teach_context_trimmed_total` | kind, part (ContextPart) | `record_context_trimmed(kind, part)` |
| `agentos_teach_context_budget_exceeded_total` | kind | `record_context_budget_exceeded(kind)` |
| `agentos_teach_lesson_state_bytes` (histogram 1 KiB…4 MiB) | — | `observe_lesson_state_bytes(size:int≥0)` (rejects non-int) |
| `agentos_teach_ungrounded_field_total` | source (UNGROUNDED_SOURCES), leaf (LeafKind) | `record_ungrounded_field(source, leaf)` |
| `agentos_teach_locked_edit_rejected_total` | source (IrEditSource) | `record_locked_edit_rejected(source)` |
| `agentos_teach_route_total` | route (RouteKind) | `record_route(route)` |

### `process_ir/refs.py` (for T-20 wiring, T-34 topic_router, T-19)

```python
refs.skill_entries(ir) -> tuple[SkillEntry(element_id, letter|None, name|None, section), ...]  # skill_order
refs.resolve(text, ir) -> Resolution(refs: tuple[SkillRef], ambiguous: tuple[AmbiguousRef])
    SkillRef(element_id, letter, by: RefBy.LETTER|NAME|ID, start, end, group)  # spans in ORIGINAL text
    AmbiguousRef(text, start, end, candidates: tuple[element_id])
    Resolution.element_ids  # distinct, first-appearance order
    Resolution.groups       # (("src_a","src_b"), ("stp_c",)) — "AB và C"
refs.resolve_token(token, ir) -> tuple[element_id, ...]   # whole-operand match or ()
refs.letters_of(element_ids, ir) -> tuple[letter, ...]    # KeyError if a skill has no letter
```
Rules: precedence id → longest folded name → letters (a letter inside a matched name belongs to
the name). Upper-case standalone letter = ref; lower-case only after a cue (`bước`, `kỹ năng`,
`skill`). Consecutive capitals (`AB`, `BCD`) = group when no skill holds that letter and each
letter exists. A letter in quotes / `«»` or right after `= < > ≠ ≤ ≥` is a data value (not a
ref); `->` / `=>` / `→` are arrows. Same folded name on 2 skills, or one letter on 2 elements ⇒
`ambiguous`, never guessed. Callers pass an IR read through `assemble.upgrade_ir`.

## Autonomous decisions

- **AD-C5B-1** `loop.letter_high_water` added (not in the D-32 sketch): the loop object is closed
  and AD-T16-2 requires T-19 to keep the high-water mark in `process_ir.loop` so a removed letter
  is never reused. Required, nullable.
- **AD-C5B-2** Letter groups only for **consecutive** letters (`AB`, `BCD`): `CK` (chuyển khoản),
  `VAT`, `OK`, `HCM` would otherwise read as skill groups once a lesson has enough skills. A
  non-consecutive set is written `A, C` / `A và C` (each a ref).
- **AD-C5B-3** Data-value exclusion (quotes, comparison operator before) so "giữ loại = 'A'" never
  routes to skill A (the D-37 trap turns).
- **AD-C5B-4** `IrEdit.grounding` uses `oneOf` with a single-value `by` enum (the edge-frame
  discriminator style) instead of if/then (AD-T16-4): the shape is enforced by the contract in all
  three generators; `TeachSkillLoopGroundingBy` stays a standalone def (equality-tested with
  Python, and the variants are tested to partition it exactly).
- **AD-C5B-5** `resume`, `pending_route`, `pending_unlock`, `element_digest`, `open_questions`,
  `IrEdit.grounding`, `ExamResult.grounding` are **required** (null = explicit "none"): the Portal
  resume (R-28) and the integrity scorer (R-34 a/b) must never read "absent" as "fine". No producer
  of these shapes exists yet (T-19/T-21/T-22 are later stages), so nothing breaks.
- **AD-C5B-6** `ContextCallKind`, `ContextPart`, `GroundingAudit` are Python-only (metric labels;
  no client reads them). `LessonErrorCode` IS in the contract (Portal handles the 409 codes).
- **AD-C5B-7** `ungrounded_field.leaf` uses `LeafKind` (closed); finer value classes (tolerance,
  amount, …) are T-32's knowledge and not invented here.
- **AD-C5B-8** `agentos_teach_skill_corrections` buckets extended to 6/10/20 (v3 no cap,
  AD-SPEC4-1); `SkillView.corrections` description no longer says "cap 3".

## Gates (run, real output)

- `make contracts-gen && git add contracts && make contracts-check` →
  `[contracts/check] OK — contracts and generated clients are in sync.` (tsc, pydantic construct,
  rustfmt OK). `cargo check --offline`: `services/edge-gateway` ✅, `apps/cowork/src-tauri` ✅.
- PG 5434 private template `agentos_v2_c5b_tmpl`, `-n 0`:
  - my 3 test files: **240 passed** (15.3 s);
  - `test_process_ir_*.py` + `test_teach_skill_loop_schema.py`: **626 passed, 0 failed** (50.3 s).
- Red-when-reverted (checked by monkeypatching the rule off): value exclusion off ⇒
  `loại = "A"` resolves to A (red); consecutive rule off ⇒ `AC` resolves to two skills (red);
  arrow handling was found red first (`A->C` lost C) and fixed.
- `ruff check services/runtime/ai/process_ir/` + my 3 tests → clean; all lines ≤ 100 chars.
- `bash scripts/lint-guardrails.sh` (whole repo) → rc 0, 0 BLOCK, T-20 "No v2 identifiers" PASS.
- `bash scripts/secret-scan.sh` on my 7 non-generated files → BLOCK=0 WARN=0 INFO=0 CLEAN.
- refs.py purity: AST test — no import of llm/gateway/teams_chat_store/psycopg/http; ≤ 500 LOC.
- DBs dropped by exact name: `agentos_v2_c5b_tmpl`, `agentos_flip_v2_c5b`.
- Context7: no new library (jsonschema / pydantic / prometheus_client / unicodedata usage
  unchanged) — n/a.

## REQUESTS (orchestrator)

- **R1 (gate for T-32, before Stage 6 g6 needs it) — `PendingReason.IR_FIELD_UNGROUNDED`.**
  The spec puts it in T-29, but `PendingReason` must equal `ProcessIrPendingReason` in
  `contracts/schemas/process-ir.schema.json` (not in my files), which is also pinned by
  `test_process_ir_schema.py:233` and the FE copy test `teachPendingModel.test.tsx:65`. Adding it
  only on my side would turn 3 tests red. Ready patch (5 files, `git apply --check` OK, **not
  applied, not run**):
  `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/c5b/req/T-29-pending-reason.patch`
  — `enums.PendingReason.IR_FIELD_UNGROUNDED = "ir_field_ungrounded"`, process-ir enum + description,
  both enum pins, FE copy `ir_field_ungrounded: "Có một giá trị trong bước này chưa thấy bạn nói
  hay có trong file mẫu — cần bạn xác nhận."`. Then: `git apply -p1 <patch> && make contracts-gen
  && git add contracts && make contracts-check`, pytest `test_process_ir_schema.py
  test_process_ir_metrics.py`, `cd services/ui-v2 && npx vitest run teachPendingModel`. The
  question text itself (`assemble._QUESTION_TEXT["ir_field_ungrounded"]`) is T-32's.
- **R2 (T-19/T-22/T-33)**: build LessonState / LoopView as plain dicts and validate against the
  schema; `letter_high_water` must be advanced by every letter assignment (T-19) and initialised
  by `lesson_state.load` from the max letter present (T-33).

## Debt (orchestrator → ledger)

- P3: `refs.CUE_WORDS` is a small closed list (`bước`, `kỹ năng`, `skill`); widen only from
  long-lesson (T-26) misses, measured — not by guessing.
