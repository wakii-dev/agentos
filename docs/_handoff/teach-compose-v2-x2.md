# teach-compose-v2 — x2 (m3 groups G-R2, G-A, G-X, G-O, G-N)

> 2026-10-23 · agent x2 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`) · nothing committed · no kind.
> Inputs: `teach-compose-v2-stage-3-m3.md` (groups + run dirs `scratchpad/tcv2m3/runs`), `-f15.md`.
> Rules §13.3: §1 (write-up) was done before any product edit. Scratch: `scratchpad/x2/` (`replay_ir.json`,
> `probe_plan.py`, `probe_compose.py`, `mutate.py`, `pt.sh`).

## 1. Write-up — failures → root cause by layer (before the fix)

| Group (m3 count g/h) | Evidence re-checked offline | Root (layer · file) | Why the design allowed it |
|---|---|---|---|
| **G-R2** reconcile keys / compare not on both files (spec_missing 6/0, dry-run fail 6/3, `column_missing 'Số tiền'` 5/0) | rc1 recorded answers replayed through the real extractor (`x2/replay_ir.json`): tc13 `compare_fields ["Số tiền"]` (ledger only; VAT list = `Doanh thu chưa thuế`); tc01 `keys` in the invoice spelling, `compare ["Thành Tiền"]` in the BI spelling. Same shape as the golden expectation `keys [[left],[right]]`, `compare [left, right]` | Context · `compile_dag._ops` / `business_checks._reconcile_issues` took the IR names as BOTH sides' names | the IR spec has one name list; nothing grounded "the column of the same meaning on the other side" on the samples (v1 `grounded_reconcile_columns` only pairs SAME names; `_intake_join_inference` gates on ≥20 distinct values — never fires on a 5-row sample) |
| **G-A** N-way join (`join cần 2 nguồn vào, nhận 3`, tc11 run-3) | tc11 "Ghép 3 bảng theo mã hàng" | Orchestration · `compile_dag._ops` arity `join: (2, 2)` | the compiler had no N-input join although the executor folds N frames on `join_key` (`operations/merge.py`) and chains two-frame `left_on/right_on` joins (the 1-input cases tc11/tc20/hv24 are G-S1 extraction, not this group) |
| **G-X** `mcp` source (3/0, tc05 `src_so_phu`) | IR `Source` has no `tool` field (contract `additionalProperties:false`) | Orchestration · `compile_dag.source` | the canonical system read `_mcp_compose.build_mcp_read_skill` needs a catalog tool the IR cannot carry ⇒ it was pending `rule_not_expressible` with RULE copy ("mô tả lại quy tắc") — the wrong reason and an unanswerable question |
| **G-O** output columns not in data (4/0, tc08 / tc23) | outputs listed `Ngày, Tài xế, Đơn giá, Trạm` / `Kỳ báo cáo, Tên cửa hàng, Số đơn` of a SUMMED stream; none is in the person's words | Validation · `validate.column_issues` asked every missing projection column; `compile_dag.outputs` passed them to the report op | a projection column the person never said is model invention; asking the person about it is unanswerable (m3's "fan-in header" guess was wrong: `stream_columns` is right, the columns were never there) |
| **G-N** notify extras (0/3 hv18) | hv18 sentence `…cho tôi và tổ bảo vệ bao.ve@example.test.` — `sentence_spans` split it into `…bao` / `ve@example` / `test`; the model listed only the label `tổ bảo vệ` | Context/Governance · `validate._SENTENCE_END_RE` split on a `.` inside a token; `governance.ground_notifications` took recipients only from the model list | the evidence sentence never contained the address, and the address written next to a label was never read from the instruction |
| **G-N** tolerance (0/3 hv21) | "chênh lệch số lượng không quá 5 sản phẩm" ⇒ `tolerance_not_stated 5` | Validation · `business_checks.read_amounts` | only currency / magnitude / % units were read; a count noun ("5 sản phẩm") is still a stated bound |

## 2. Fix (one per group, generic tier)

- **D-X2-1 (G-R2, Context)** new `process_ir/ground_columns.py`: per reconcile, each named key / compared column is
  resolved per side (exact → folded spelling → words); present on ONE side only ⇒ the other side's column whose sample
  values OVERLAP it most (keys; under the executor's own `_key_normalize` stages, the first stage that pairs is added to
  `key_normalize`) or AGREE with it most on the key-matched rows (compared columns, same value kind, within the
  tolerance); winner must reach `MIN_SHARE = 0.5` and beat the runner-up, else a typed question naming the candidates
  (`reconcile_key_missing` / `column_missing`, `detail.candidates`). The compiler bridges a pair spelled differently with a
  right-side `transform rename` op inside the reconcile skill (the executor compares the SAME name on both sides). The
  plan is computed by the compiler AND by the business checks from the same inputs (source sample frames walked back
  through single-input steps + stream headers) ⇒ no disagreement; recomputed on every compose (no IR mutation).
- **D-X2-2 (G-A, Orchestration)** `compile_steps.step_ops`: `join` arity `(2, None)`; links grounded in IR order
  (`plan_join`); one `merge join_key` op over all inputs when every link keys the same names, else a chain of two-frame
  `left_on/right_on` merges (`input_ref [prev op, next input]`).
- **D-X2-3 (G-X)** an `mcp`/`api` source is pending `schema_invalid` (the element lacks the tool) with a SOURCE question
  ("đọc qua hệ thống (mcp) nhưng chưa nêu công cụ nào … hay đây là file tải …"). Compiling through
  `_mcp_compose.build_mcp_read_skill` needs a contract field (REQUEST 2).
- **D-X2-4 (G-O)** `validate.column_issues`: a missing output column is asked only when written in the output's own
  evidence sentence; the rest is audited `output_column_unstated` (adjusted). The report projects
  `compile_dag.output_projection(output.columns, header)` — compile-time header, then `compose._project_reports` with
  the dry-run frame header of the output's input.
- **D-X2-5 (G-N)** `_SENTENCE_END_RE` needs whitespace/end after `. ! ? ;` (an address / file name is one token); a
  notification's recipients also include the addresses written in its own evidence sentence (instruction text, R-13;
  policy still applies). `read_amounts` also reads the bound after a comparison word / sign (`_CMP_RE`: quá, vượt,
  trên, dưới, hơn, tối đa/thiểu, over/above/below/under/than/most/least/within, `< > ≤ ≥ ±`).

## 3. Files changed (all in my slice)

| File | Change |
|---|---|
| `process_ir/ground_columns.py` (**new**, 400) | `source_frames` (moved from `compose._samples_by_source`), `stream_rows`, `side`, `key_counterpart`, `compare_counterpart`, `pair_keys`, `plan_reconcile`, `plan_join`, `plan_step`, `Pairing.right_renames` |
| `process_ir/compile_steps.py` (**new**, 212) | op building split out of `compile_dag` (499 → budget): `Stream`, `Pending`, `need`, `normalizers`, `after`, `step_ops` (+ `_join_ops`, `_reconcile_ops`); every op carries its own id + ref |
| `process_ir/compile_dag.py` (499 → 416) | uses `step_ops` + `_plan`; G-X source question (`_ACQUIRE_QUESTION`, `_pending(template=)`); G-O `output_projection` |
| `process_ir/business_checks.py` | plan-based reconcile / join issues (key coverage still uses the named keys); `_CMP_RE` + `_number` in `read_amounts` |
| `process_ir/validate.py` | `_SENTENCE_END_RE`; `column_issues(…, turns)` + `_stated`; `validate_ir` passes turns |
| `process_ir/governance.py` | recipients += addresses in the evidence sentence |
| `process_ir/compose.py` | `source_frames`; `_project_reports` after the dry run |
| tests | new `test_process_ir_ground_columns.py` (10); `test_process_ir_validate.py` tc01 expectation now "grounded, not asked" (`key_column_grounded`); `test_process_ir_compile.py` no-LLM check covers the 2 new modules |

`dryrun.py`, `compile_rules.py` unchanged. Contracts: none (IR / op schemas unchanged; ops used: `transform rename`,
`merge join` with `join_key` or `left_on/right_on`, `reconcile` — all existing). New issue codes: `key_column_grounded`,
`output_column_unstated` (both `adjusted`, audit only). Question codes reused (`reconcile_key_missing`,
`column_missing`, `join_key_missing`) with an extra `detail.candidates`. No new dependency (Context7 n/a).

## 4. Results

- **Plan on the real recorded answers** (`x2/probe_plan.py` on `replay_ir.json`): tc13 keys `[(Số hoá đơn, Số hoá đơn)]`,
  compare `[(Số tiền, Doanh thu chưa thuế)]`; tc01 keys `[(Ký hiệu hóa đơn, Ký hiệu HĐ), (Số hóa đơn, Số Hóa Đơn Đỏ)]`,
  compare `[(Tổng tiền thanh toán, Thành Tiền)]`, `key_normalize [trim, upper, strip_leading_zeros]` — identical to the
  golden `expect.executable.reconcile`. Composed replay: tc13 reconcile **dry-run pass** (was `column_missing`); tc01
  reconcile `skipped_upstream_pending` (upstream rule IR = G-R1, x1).
- Pinned on real frames: tc13 reconcile = 3 match / 1 mismatch (103) / 2 missing_right / 1 missing_left (= golden);
  tc11 3-table outer join pass, 6 rows.
- **Red-when-reverted** (`x2/mutate.py`, one at a time): G-R2 plan · G-A arity · G-X reason · G-O ask-only-said ·
  G-O projection · G-N written · G-N sentence · G-N tolerance ⇒ **8/8 RED**, all restored.
- **PG** (5434, private template `agentos_v2_x2_tmpl`, `-n 0`): `test_process_ir_{ground_columns,validate,compile,
  governance,derive,schema,metrics}.py` + `test_teach_compose_*.py` ⇒ **379 passed, 0 failed**. Template + worker DB
  (`agentos_v2_x2_tmpl`, `agentos_flip_v2_x2`) dropped. `ruff` clean, `lint-guardrails.sh` BLOCK 0 / no warning on my
  files, `secret-scan.sh` new files CLEAN.
- **Not mine, red at the time of my run**: `test_process_ir_{compose,extract,clarify,recorded_endpoint}.py` — 503
  `LLMUnavailableError: 'submit_rule_plan'` (x1's in-progress `rule_prompts.RULE_PLAN_TOOL`; the test doubles do not
  script that tool yet). Re-run them after x1 lands. Not measured on kind.

## 5. Decisions

- **AD-X2-1** the counterpart is decided by the SAMPLE (overlap / agreement, `MIN_SHARE` 0.5 + strict winner), never by a
  header vocabulary; ties ⇒ question. The intake value inference is not reused (its ≥20-distinct gates never fire on a
  sample) — a named-column pairing is a narrower problem.
- **AD-X2-2** the pairing is recomputed on every compose / business check (like derived questions), the IR keeps the
  person's names; the bridge is a visible op inside the reconcile skill, not a new node (structure unchanged).
- **AD-X2-3** a reconcile WITHOUT a spec still asks `spec_missing` (not derived from "theo …" text here): compile has no
  turns and the prepare-time question would hold anyway — REQUEST 3.
- **AD-X2-4** `mcp`/`api` source without a tool = `schema_invalid` (not `rule_not_expressible`).
- **AD-X2-5** an unstated output projection column is dropped (audited), a stated one is asked.

## 6. Debt (orchestrator → ledger)

- P2 compose: f15's "terminal pending with 2 inputs ⇒ ORPHAN_NODE ⇒ `COMPOSE_V2_NOT_RUNNABLE`" reproduced while
  mutating (G-R2 reverted, tc13): a pending reconcile right before a pending/absent output crashes the propose instead of
  degrading.
- P3 `_intake_join_inference` gates (`_MIN_OVERLAP 20`, `_MIN_DISTINCT 10`) make it unusable on sample frames; two
  value-overlap scorers now exist (intake inference vs `ground_columns.key_counterpart`) — converge when intake is
  revisited.
- P3 reconcile `key_type_mismatch` still checks the raw (un-normalised) value kinds.

## 7. Requests

1. **x1 / assemble owner**: `_QUESTION_TEXT` for `reconcile_key_missing`, `column_missing`, `join_key_missing` should render
   `{candidates}` when non-empty (e.g. "… — cột tương ứng là {candidates}?"); today the detail is carried but not shown.
2. **Contract owner / B**: an IR `Source` read through a system tool needs a `tool` (catalog id) to compile through
   `_mcp_compose.build_mcp_read_skill`; until then G-X stays a question. tc05's "tải sổ phụ … từ phần mềm kế toán (đã
   đăng nhập sẵn)" is a download — the source call should classify it `device_recording` (x1, extraction).
3. **x1 / derive owner**: when a reconcile / join step has NO spec, `derive_ir` may fill it from the step's evidence
   ("theo X + Y") with `ground_columns.pair_keys` (keys) — only when every mention resolves; else keep `spec_missing`.
4. **x1**: update the extract / compose / clarify test doubles for `submit_rule_plan`.
5. Orchestrator: deploy `api worker` and re-measure golden v2 / held-out v2 (expected movement: `column_missing 'Số
   tiền'`, reconcile dry-run fails, `join cần 2 nguồn`, `notify_extras` hv18, `tolerance_not_stated` hv21, tc08/tc23
   output questions); spec sync D-X2-1…5 / AD-X2-1…5.
