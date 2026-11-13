# teach-compose-v2 — la3 (independent author E · R-RF1-1 lesson scripts)

> 2026-10-23 · agent la3 · worktree `tmp/wt-golden` · no kind · nothing committed.

## What
`v3_lesson` scripts (golden `cases_v3` dialect) for the `teach_recorded` lane variants `einvoice` and `warehouse`, plus a stdlib-only builder/checker.

| File | What |
|---|---|
| `scripts/e2e/mock_sites/build_v3_lessons.py` (new, 500 LOC) | Reads the 2 files the lane uploads (`sample_files`: portal account[0] file + report file) with stdlib xlsx/csv readers, applies the rules of each `rules.md`, writes the scripts. `--check` = rebuild in memory + dialect validation + cross-check vs fixture `expected/reconcile_result.csv` (pandas, other author) + `sites_config` reference; exit 1 when stale/invalid. No repo import. |
| `scripts/e2e/mock_sites/v3_lesson_einvoice.json` · `v3_lesson_warehouse.json` (new, generated) | One case per variant (lane loads the whole file as the case, `teach_recorded_v2.lesson_case`). |
| `scripts/e2e/mock_sites/sites_config.json` | +1 key per variant: `"v3_lesson": "scripts/e2e/mock_sites/v3_lesson_<variant>.json"` (only change). |

Deviation from the brief: one JSON per variant instead of one `v3_lessons.json`, because `lesson_case` reads `variant.v3_lesson` as a path whose content IS the case.

## Lesson shape (both variants, k = 8)
S1 source (portal) · S2 source (report) · S3 `merge_concat` (gộp 3 file) · S4 portal cleaning · S5 report cleaning · S6 `reconcile` (`key_outcome`) · S7 `output` · S8 `notification` (Kênh `FPT Chat`, `(người dạy)`). Wiring `{S1} rồi {S3}; {S3} rồi {S4}; {S2} rồi {S5}; khi có {S4} và {S5} thì {S6} …; {S6} rồi {S7}; {S7} rồi {S8}`; edges incl. notification `any_of` after S7 or S6. `answers` = the variant's `v2_answers` (checked equal).

| Variant | S4 | S5 | Exam keys | Exam rows (khớp/lệch/thiếu phải/thiếu trái) |
|---|---|---|---|---|
| einvoice | `clean`: E2 drop "hủy" · E3 keys trim/upper/lstrip 0 · E4 dedupe keep first · E5 `Ký hiệu HĐ` = mẫu số + ký hiệu (38 rows) | `[clean, aggregate]`: B1 Bán lẻ · B2 keys · B3 sum `Thành Tiền` per (Ký hiệu HĐ, Số Hóa Đơn Đỏ), no rename (101 rows) | Ký hiệu HĐ, Số hóa đơn | 102 = 36/1/1/64 |
| warehouse | `[clean, aggregate]`: W2 drop Ngừng · W3 Mã hàng trim/upper · W4 sum as `Số lượng` (25 rows) | `clean`: L1 rename Tồn sổ sách → Số lượng + Mã hàng trim/upper (91 rows) | Mã kho, Mã hàng | 92 = 26/1/1/64 |

Report columns (user labels): einvoice `Ký hiệu HĐ, Số hóa đơn, Tổng tiền thanh toán, Thành Tiền, Kết quả`; warehouse `Mã kho, Mã hàng, Tồn thực tế, Tồn sổ sách, Kết quả`. Tolerance: 1000 (> 1000 = lệch) / 0.

## Decisions
- **AD-LA3-1 · exam on the uploaded samples, not on the 3-file fixture.** The lane uploads ONE portal file (branch A / KHO-B) + the whole report, and the exam dry-runs on those samples. So `expected_result` is the reconcile of that pair: report rows of the other branches/warehouses are `thiếu bên trái` (64 each). The cross-check proves every row equals the fixture's `expected/reconcile_result.csv` (same outcome and amounts for sample-side keys; right amount + right-only for the rest).
- **AD-LA3-2 · granularity = the lane's own structure:** one cleaning skill per stream (`draft_structure` / `stream_steps_ok`: one step per stream with cleaning), merge collector and sources as skills.
- **AD-LA3-3 · `Kết quả` values** are the Portal labels `khớp / lệch / thiếu bên phải / thiếu bên trái` (R-18), not op words.
- **AD-LA3-4 · numbers by value:** padded invoice numbers (`"0000003 "`) are written as numbers, so a reader that keeps text or turns it into an int both compare equal; empty cells are `null`.
- **AD-LA3-5 · reading scope.** Besides the allowed files I read `services/runtime/ai/eval/teach_compose_student.py` (`normalize_case`, `classify`, `_match`) for the consumed field names and the `key_outcome` projection only — harness format, not product code; no `process_ir/**`, no prompts, no run outputs.

## Gates
- `build_v3_lessons.py --check` exit 0; a hand-mutated script ⇒ `FAIL … is stale` (verified, restored).
- Loaded through `teach_compose_student.Student`: dialect `cases_v3`, k = 8, wiring substitutes all `{Sn}`; `classify` of a reconcile table built from the exam rows = `None` (equal) for both variants.
- `py_compile` ok · `ruff` clean · `scripts/secret-scan.sh` on the 4 files: BLOCK 0 WARN 0 (CLEAN). Builder 500 LOC (budget 500).

## Risks / requests
- **Risk:** keyword matching needs ≥ 1 keyword hit in name/rule text/input names; source/merge skills scripted generically (hoá đơn, chi nhánh, BI, kho, sổ…). Unknown until the kind run.
- **Risk:** a skill test table cut by the product (`truncated`) never equals the expected table in the student (it pads). BI source = 112 rows.
- **Risk:** the output skill and exam need the reconcile amounts relabelled (warehouse: both sides `Số lượng` → `Tồn thực tế` / `Tồn sổ sách`); scripted in `columns_wrong` + `exam_fallback`.
- **R-LA3-1 (orchestrator):** rerun the v3 lanes on kind (R-RF1-2) with these scripts.
- Debt: none new.
