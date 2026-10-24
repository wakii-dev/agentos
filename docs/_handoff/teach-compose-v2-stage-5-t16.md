# teach-compose-v2 — Stage 5 · T-16 (agent t16) — teaching-loop contracts

> Spec `docs/specs/teach-compose-v2.html` R-17…R-27, D-21…D-31 (amendment 2026-10-23), §Tasks T-16.
> Worktree `tmp/wt-golden`, branch `feat/v3-teach-compose-golden`. Not committed. `contracts/` staged
> (`git add contracts`, needed by `make contracts-check`); nothing else staged.

## Files changed (all inside FILES TO WRITE)

| File | Change |
|---|---|
| `contracts/schemas/process-ir.schema.json` | IR **2.1**: `ir_version` enum `["2.0","2.1"]` (was const 2.0); optional `letter` + `review` on Source/Step/Output/Notification only; new defs `ProcessIrDigest`, `ProcessIrSkillLetter`, `ProcessIrSkillState`, `ProcessIrSkillStaleReason`, `ProcessIrSkillReview` |
| `contracts/schemas/teach-skill-loop.schema.json` | **new** — root `TeachSkillLoop` = LoopView + 25 `TeachSkillLoop*` defs |
| `contracts/generated/{python/schemas.py, ts/schemas.ts, rust/schemas.rs}` | regenerated (`make contracts-gen`) |
| `services/runtime/ai/process_ir/enums.py` | `IR_VERSION="2.1"`, `READABLE_IR_VERSIONS`, `SKILL_SECTIONS` + 13 loop enums (below). 346 LOC |
| `services/runtime/ai/process_ir/metrics.py` | 5 D-28 metrics + recorders. 234 LOC |
| `services/runtime/ai/process_ir/assemble.py` | `IR_VERSION` now imported from enums (was literal at :50); **added** `skill_letter`, `letter_index`, `skill_order`, `upgrade_ir` (AD-T16-1). 452 LOC |
| `services/runtime/ai/process_ir/extract.py` | `partial_ir()` uses `enums.IR_VERSION` (was literal "2.0" at :102). 480 LOC (unchanged count) |
| `services/tests/test_process_ir_schema.py` | +2.1 accept/reject, upgrade/topo/letters, generated round-trip 2.1 |
| `services/tests/test_teach_skill_loop_schema.py` | **new** |
| `services/tests/test_process_ir_metrics.py` | +D-28 metrics/labels/rejection |

## Exact shapes for Stage 6

### IR 2.1 additions (process-ir.schema.json)

```
Source|Step|Output|Notification += {
  letter?: ProcessIrSkillLetter      # ^[A-Z]{1,3}$  (A…Z, AA…ZZ, AAA…)
  review?: ProcessIrSkillReview      # closed
}
ProcessIrSkillReview = { state: "proposed"|"testing"|"locked",          # required
                         test_digest?: ProcessIrDigest,                  # ^[0-9a-f]{64}$
                         locked_at?: date-time string, locked_by?: str(min 1),
                         stale_reason?: "unlocked"|"upstream_changed"|"wiring_changed" }
ir_version: "2.0" | "2.1"   (writers emit 2.1)
```
Approval / Param / Question do NOT get letter/review (D-21). The invariant
"state=locked ⇒ test_digest+locked_at+locked_by" is NOT in the schema (if/then is not safe for
all three generators) — T-19 `skill_loop`/`ir_edit` must enforce it (AD-T16-4).

### Python helpers (process_ir)

```python
enums.IR_VERSION == "2.1";  enums.READABLE_IR_VERSIONS == {"2.0","2.1"}
enums.SKILL_SECTIONS == ("sources","steps","outputs","notifications")
assemble.skill_letter(i:int)->str      # 0→A, 25→Z, 26→AA, 702→AAA
assemble.letter_index(s:str)->int      # inverse; ValueError otherwise
assemble.skill_order(ir)->list[str]    # D-22 proposal order: Kahn topo over Step.inputs /
     # Output.input / Notification.after; tie = (turn, start) of first turn evidence, then
     # compile order; Notification without `after` last; cycle never loops (earliest released)
assemble.upgrade_ir(ir)->dict          # pure, idempotent: version→2.1; skill elements without
     # letter get the next letter AFTER the max present, in skill_order; never invents review;
     # IrInvalidError for any version not in READABLE_IR_VERSIONS
```

### Enums (enums.py — each equals its contract enum, asserted)

| Python | Contract def | Values |
|---|---|---|
| `SkillState` | `ProcessIrSkillState` | proposed, testing, locked |
| `SkillStaleReason` | `ProcessIrSkillStaleReason` | unlocked, upstream_changed, wiring_changed |
| `SkillKind` | `TeachSkillLoopSkillKind` | source, clean, merge_concat, join, aggregate, reconcile, output, notification |
| `LoopPhase` | `TeachSkillLoopPhase` | plan, skills, wiring, exam, ready |
| `SkillTransitionCause` | (metric label) | test, confirm, correction, unlock, upstream_changed, wiring |
| `SkillTestResult` | `TeachSkillLoopTestResult` | pass, fail, no_rows, pending, no_effect, explain_mismatch |
| `RowOutcome` | `TeachSkillLoopRowOutcome` | kept, dropped, changed, added, match, mismatch, missing_left, missing_right (last 4 = reconcile `_match` verbatim) |
| `WiringSource` | `TeachSkillLoopWiringSource` | grammar, llm, tim |
| `WiringOutcome` | `TeachSkillLoopWiringOutcome` | applied, proposed, rejected, unparsed |
| `WiringCheckCode` | `TeachSkillLoopWiringCheckCode` | no_cycle, columns_available, join_keys_present, reconcile_sides, reaches_output, approval_target |
| `ExamVerdict` | `TeachSkillLoopExamVerdict` | pass, fail, key_error |
| `IrEditOp` | `TeachSkillLoopIrEditOp` | replace_element, add_element, remove_element, set_inputs, set_name, lock, unlock, invalidate |
| `IrEditSource` | `TeachSkillLoopIrEditSource` | teacher_turn, wiring_grammar, wiring_llm_confirmed, tim_proposal, upstream_change, runtime_adaptation |

### Metrics (metrics.py, default registry; unknown label ⇒ warning, no series)

| Metric | Labels | Recorder |
|---|---|---|
| `agentos_teach_skill_transition_total` | from, to (SkillState), cause (SkillTransitionCause) | `record_skill_transition(from_state, to_state, cause)` |
| `agentos_teach_skill_test_total` | result (SkillTestResult) | `record_skill_test(result)` |
| `agentos_teach_skill_corrections` (histogram, buckets 0,1,2,3,4) | step_kind (SkillKind) | `observe_skill_corrections(step_kind, n)` — call at lock time |
| `agentos_teach_wiring_parse_total` | source (WiringSource), outcome (WiringOutcome) | `record_wiring_parse(source, outcome)` |
| `agentos_teach_exam_total` | result (ExamVerdict) | `record_exam(result)` |

### teach-skill-loop.schema.json (root = LoopView; generated names TS/Py/Rust identical)

```
TeachSkillLoop (LoopView) = { phase, cursor: str(min1)|null, ir_digest: ProcessIrDigest,
    draft_version: int≥0, skills: [TeachSkillLoopSkillView],
    wiring?: TeachSkillLoopWiringProposal, exam?: TeachSkillLoopExamResult }
TeachSkillLoopSkillView = { element_id, letter, name(min1), kind: SkillKind, state: ProcessIrSkillState,
    stale_reason?, corrections: int≥0, explanation: TeachSkillLoopExplanation,
    test?: TeachSkillLoopSkillTest, question?: ProcessIrQuestion }
TeachSkillLoopExplanation = { inputs: [{letter, name, columns:[str]}], rule_text: str, output: [str] }
TeachSkillLoopSkillTest = { result, test_digest, rows_before:int≥0, rows_after:int≥0,
    truncated: bool, table: { columns:[str], rows:[TeachSkillLoopTestRow] } }
TeachSkillLoopTestRow = { row:int≥1, outcome: RowOutcome, cells:[Cell], reasons:[RowReason] }
TeachSkillLoopRowReason = { code: ^[a-z][a-z0-9_]{0,63}$, text: str(min1),
    values: {<name>: Cell | [Cell]} }
TeachSkillLoopCell = string|number|boolean|null
TeachSkillLoopWiringProposal = { proposal_digest, edges: [[letter, letter]], source: WiringSource,
    confirmed: bool, readback: str, checks: [{code: WiringCheckCode, ok, letters:[letter], text}] }
TeachSkillLoopExamResult = { result: ExamVerdict, ir_digest, match_pct: number[0..100]|null,
    missing:[RowKey], extra:[RowKey], value_differs:[{key:RowKey, col, actual:Cell, expected:Cell}],
    suspects:[letter], keys?:[str], truncated?: bool, key_error?: str }
    # RowKey = {<key col>: Cell}; missing/extra/value_differs are compute_golden_diff's own lists
TeachSkillLoopIrEdit = { seq:int≥1, op: IrEditOp, element_id, patch:[{op:add|remove|replace|move|copy|test,
    path, from?, value?:any}], before_digest, after_digest, source: IrEditSource, turn:int≥0|null,
    evidence:[ProcessIrTurnEvidence], actor:str(min1), at: date-time }   # all required
```
Test-asserted: every object closed except the value maps `RowReason.values` / `RowKey`; nothing
reachable from the LoopView root is an IR element, Rule IR, evidence or IrEdit (D-27/D-31, R-27).

## Autonomous decisions

- **AD-T16-1** `upgrade_ir` + `skill_order` + letter helpers live in `assemble.py` (owner of
  `IR_VERSION`; no other T-16 file fits). T-19 must reuse `skill_order` (proposal order) and
  `skill_letter` — no second ordering. `IR_VERSION` single home = `enums.py`; assemble re-exports it.
- **AD-T16-2** Letter high-water across REMOVALS is not in the IR: `upgrade_ir` only continues
  after the max letter present. T-19 must keep a high-water mark in `process_ir.loop` so a removed
  letter is never reused (D-21).
- **AD-T16-3** `RowReason.code` is a pattern string, not an enum: the vocabulary + copy are owned
  by T-18 `explain_copy.py`; the FE renders `text`. Wiring check codes ARE an enum (R-22 names them).
- **AD-T16-4** No `if/then` in schemas (locked ⇒ digest/actor/time) — typify/datamodel-codegen
  support is not reliable; enforced in code (T-19).
- **AD-T16-5** `stale_reason` = {unlocked, upstream_changed, wiring_changed}: the three D-22 edges
  locked→proposed. The 4th-correction gap (D-25) is a `question`/pending, not a stale reason.
- **AD-T16-6** LoopView root type name is `TeachSkillLoop` (bundle rule title == filename);
  SkillView/SkillTest/… are `TeachSkillLoop<Name>`.
- **AD-T16-7** ExamResult keeps compute_golden_diff's lists (not counts) + `keys/truncated/key_error`
  so the FE can show which rows differ; `suspects` are letters.
- Generated **Python** coerces integer cells to float (`1500 → 1500.0`, union `str|float|bool|None`);
  values compare equal, but server code should build the LoopView as plain dicts (or format from
  the frame) rather than round-trip through the pydantic model before display.

## Tests (real numbers, PG 5434 private template `agentos_v2_t16_tmpl`, `-n 0`)

- `test_process_ir_schema.py` + `test_teach_skill_loop_schema.py` + `test_process_ir_metrics.py`:
  **219 passed** (14.2 s).
- `test_process_ir_*.py` + `test_teach_compose_outcome.py`: **418 passed, 1 failed** — the failure is
  the expected consequence of the bump: `test_process_ir_compose.py:203` asserts the literal
  `state["ir"]["ir_version"] == "2.0"` (file outside my FILES → REQUEST R1).
- `make contracts-gen && git add contracts && make contracts-check` → `OK — contracts and generated
  clients are in sync.` (bundle: 10 files → 152 types; tsc, pydantic construct, rustfmt OK).
- `cargo check --offline`: `services/edge-gateway` ✅, `apps/cowork/src-tauri` ✅ (both include the
  generated Rust).
- `ruff check services/runtime/ai/process_ir/` clean; `secret-scan.sh` on my 9 files: BLOCK=0 WARN=0.
- Private DBs dropped by exact name: `agentos_v2_t16_tmpl`, `agentos_flip_v2_t16`.
- Context7: no new library; jsonschema/pydantic/prometheus_client usage unchanged — `unverified` n/a.

## REQUESTS (orchestrator)

- **R1 (gate)** `services/tests/test_process_ir_compose.py:203`: `"2.0"` → `"2.1"` (or import
  `enums.IR_VERSION`). One line; makes `test_process_ir_*.py` fully green.
- **R2 (P1, before T-19 ships)** `process_ir/prompts.py::element_schema` (T-4 owner) now exposes
  `letter` and `review` to the model (checked: source/step/output/notification request schemas list
  both). Pop them there (`props.pop("letter", None); props.pop("review", None)`) so a model can never
  write a skill letter or `review.state=locked`; add a test asserting they are absent from every
  `element_schema`. Same request schema is used by `clarify.reextract` (D-25 correction path).
- **R3** Readers that load a persisted IR (T-19 `skill_loop.view`, T-22 lesson routes, compose
  resume) must call `assemble.upgrade_ir` before use; digests (D-22) must drop `letter` + `review`.

## Debt / notes for the ledger

- (observed, not mine) `lint-guardrails.sh` full run: 2 BLOCK in
  `services/tests/fixtures/teach_compose_golden/tools/build_cases_v3.py:201,203` (word "agent",
  T-20 legacy-name check) — T-17a's file.
