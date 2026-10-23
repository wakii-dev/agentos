# teach-compose-v2 — Stage 5 · T-17a (golden v3, independent author A3)

> Spec: docs/specs/teach-compose-v2.html (R-17…R-25, D-27, §Tasks T-17a). Worktree tmp/wt-golden,
> branch feat/v3-teach-compose-golden. No commit. No kind.

## Independence (rules §7.3)
Read only: the spec (R-17…R-25, D-21, D-26, D-27, OQ-9, AD-T1B-4, the T-17a row), the folder
`services/tests/fixtures/teach_compose_golden/` (README, cases_v2.json, tools/), and
`services/api/_intake_golden.py::compute_golden_diff`. I read the last one to learn how the exam
compares files (it is keyed, compares only the shared columns, and folds text). I did **not** read
`services/runtime/ai/**`, the composer or IR handoffs, the scorer, `heldout_v3.json`, or the T-17b
handoff.

## Files changed
| File | What |
|---|---|
| `services/tests/fixtures/teach_compose_golden/cases_v3.json` (new) | 23 cases, 107 expected skills, 305 KB |
| `services/tests/fixtures/teach_compose_golden/tools/build_cases_v3.py` (new, 229 LOC) | builder + `--check` (format + cross-check against the v2 `expect.executable`) |
| `tools/_v3_helpers.py` (new, 197) · `tools/_v3_cases_a.py` (new, 391; tc01–tc11) · `tools/_v3_cases_b.py` (new, 287; tc12–tc23) | plain-Python table ops + the per-case content. **Deviation from FILES TO WRITE:** I split the work into 3 sibling modules, the same pattern as `_v2_cases_*`, because one builder would be about 900 LOC (budget 500). No repo code is imported. |
| `services/tests/fixtures/teach_compose_golden/README.md` | a row in the file table + a "v3" section (fields, conventions for the student, commands) |

## Shape (D-27 plus the additions marked AD)
Per case: `expected_result {file, columns, rows, keys}`, `skills[] {ref, slot, match{kind, keywords}, expected_output{columns, rows, compare}, corrections[{when, text}], fallback}`, `add_missing[{ref, kind, text}]`, `wiring`, `wiring_edges`, `exam_fallback`, `budget{k}`.

## Decisions (AD-T17A-*) — the orchestrator syncs these to §D-18
- **AD-T17A-1** One expected skill per v2 `expect` slot (Source, merge, clean, join, reconcile, Output, Notification, following D-21). `budget.k = len(skills)`, and it matches the spec's "k median 4, max 8" (here k runs from 3 to 8). Optional v2 uploads become Source skills, because the test needs the sample.
- **AD-T17A-2** `match.kind` uses the IR words `source|clean|merge_concat|join|aggregate|reconcile|output|notification`, and it **may be a list**. A filter-then-sum stage is `["clean", "aggregate"]`, and a pure sum is `["aggregate", "clean"]`. This is an extension of D-27, which shows a string.
- **AD-T17A-3** Letters come from the system, so `wiring` uses the placeholders `{S1}…{Sk}`. The student substitutes the letter of the matched skill. Expected edges go in the new field `wiring_edges`, because D-27 says "cạnh kỳ vọng" but gives no field for it. The `any_of` form is the same as in v2. The sentences use only the D-26 forms. tc11 says "khi có {S1}, {S2} và {S3} thì {S4} ghép", so the T-20 grammar needs a list of 3.
- **AD-T17A-4** `expected_output.compare` ∈ `ordered` (row steps) | `unordered` (aggregate, join, report, notify) | `key_outcome` (reconcile). This follows AD-T1B-4. A reconcile test is the set of (normalised key `A|B`, outcome) pairs, with the R-18 words `khớp`, `lệch`, `thiếu bên phải` (left only) and `thiếu bên trái` (right only). Only the listed columns are compared, and extra actual columns are ignored. tc11's join test compares only `Mã hàng`, so null versus 0 cannot decide it, and the derive step carries the values.
- **AD-T17A-5** In a reconcile `expected_result`, the left key names hold the key, coalesced from either side and already normalised. The named amount columns stay empty when the key is missing on that side, and a `Kết quả` column carries the R-18 words. compute_golden_diff skips expected columns that the actual output lacks, so for reconciles the exam really checks the key set plus whichever of these columns exist (see Risks).
- **AD-T17A-6** A notification's expected_output is `Kênh` + `Người nhận`, with `(người dạy)` for the owner and the extra emails from v2 `notify.extras`.

## Verification (run, real output)
- `python -I tools/build_cases_v3.py --check` gives `OK: 23 cases, 107 skills, id/expect/samples ≡ cases_v2.json, v2 executable cross-checks pass`, exit 0.
- I ran 6 in-memory mutations: a flipped reconcile outcome, an aggregate value, a dropped filter row, the word "agent", a derived value, and an edited sample. Each one makes `check()` fail with a named error.
- `bash scripts/secret-scan.sh services/tests/fixtures/teach_compose_golden` gives BLOCK=0 WARN=0 INFO=0, CLEAN.
- `grep -ci agent cases_v3.json` gives 0. `ruff check` on the 4 new .py files passes.

## Risks / debt (for the ledger)
- P2: For reconcile cases, the exam's real oracle is the key set plus the `Kết quả` and amount columns, but only where the system output uses those names. compute_golden_diff skips the missing columns silently. T-21 should decide whether an expected column that the actual output lacks counts as a failure.
- P3: The student matches by kind + keywords. A system that splits one v2 stage into two skills (for example clean + aggregate) gets "Bước này không cần" for one of them. That is the intended pressure, but T-24 should report it separately.

## Requests
- T-24 (student): honour the `match.kind` list, `{Sn}` substitution, `wiring_edges`, `compare` and `add_missing[].ref` as described in the README v3 section.
- T-20: the grammar should accept a list of 3 inputs in "khi có P, Q và R thì Z" (tc11).
