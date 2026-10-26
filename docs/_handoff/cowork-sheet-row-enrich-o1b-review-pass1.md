# cowork-sheet-row-enrich O1b — Senior review pass 1 (2026-10-25)

> Scope: spec Rev 6 (R-14/R-15/R-16, T-20…T-24), contract H11, diff `origin/ci` + untracked on
> `feat/datnm11/page-reader-tiktok`. Reviewer patched in place; nothing staged/committed/deployed.
> E2E lane NOT re-run by the reviewer (orchestrator owns it); the patches touch the reader's
> text normaliser, the writer's text guard and the Cowork old-value cell ⇒ **redeploy api/worker
> + re-run SR-5 before B's Cowork test** (expected unchanged on the 3 real videos: no control chars).

## Findings

| Sev | file:line | Issue | Action |
|---|---|---|---|
| **P1** | `services/runtime/page_readers/engine.py:96` (`_WS_RUN_RE`) + `report_delivery/template_update.py:414` (`_safe_text`) | A caption holding a C0 control char (JSON `\u0000`, `\b`, `\u001b` … — `\s` does not cover `\x00-\x08`, `\x0e-\x1b`) passed `parse_text` and made openpyxl raise `IllegalCharacterError` on `cell.value = …` ⇒ the **whole updated copy** was lost for every row (reproduced: `parse_text('ab\x08c\x00d')` → write ⇒ `IllegalCharacterError`). | **Patched (root cause + boundary).** Reader: Unicode `Cc` (C0 + DEL + C1) folded with whitespace into one space (docstring = H11 §3 normalisation extended). Writer: drops openpyxl `ILLEGAL_CHARACTERS_RE` chars before the formula guard (so a hidden `\x01` cannot shield `=`); lazy openpyxl import per module pattern. Tests red-when-removed: `test_page_readers.py::test_text_control_characters_fold_into_one_space`, `test_template_update.py::test_text_field_drops_characters_a_worksheet_cannot_hold[2]` — verified 3 FAIL with fixes reverted, 3 PASS restored. |
| **P2** | `apps/cowork/src/ui/RunResultView.tsx:95-96` | `old` of a text column (a previous title, up to 500 chars) rendered raw inside a `whitespace-nowrap` cell ⇒ stretches the table / chat bubble; H11 §7 truncation was applied to `new` only (also the `new: null` "giữ nguyên" branch shows the long old text). | **Patched.** `OldCell`: string `old` cut with the same `max-w-[14rem] truncate` + full `title`; numbers unchanged. Test `rowEnrichCards.test.tsx` "a long OLD text … is cut by CSS too". |
| **P2** | spec R-15 ("cắt có dấu `…` **+ cờ**") vs H11 §3 | R-15 asks for a flag when a title is cut; H11 / code have no flag (only the `…` in the text), and no Autonomous Decision records the drop. | **Not patched (contract decision).** Recommend: record Autonomous Decision "the trailing `…` IS the cut marker; no extra column/note" (OQ-16 = 500 chars + `…`), or B asks for a note part. Orchestrator to settle in spec. |
| **P2** | `template_update.py` `_safe_text` / H11 §6 | Formula guard writes a literal `'` into the value: in **xlsx** Excel shows it (`'-giảm 50%`, `'+84 …`, `'@all`), and `diff[].new` / Cowork show it too. Only `=` is a live formula in openpyxl (`+ - @` already stored as `s`). Not a security gap — a cosmetic one on legitimate titles. Verified alternative: `cell.value=text; cell.data_type="s"; cell.quotePrefix=True` round-trips as string `=1+1`, `quotePrefix=True`, no visible `'`. | **Not patched** (user-facing output + H11 §6 wording + rules §8.6 step 5 says "prefix `'`") ⇒ B decides. Leading-whitespace-before-`=` and full-width `＝` checked: **no real risk** — the reader strips whitespace, openpyxl only treats a str starting with ASCII `=` as formula, and a stored string cell is never evaluated by Excel; CSV export is not a path here. |
| P2 (pre-existing, out of scope) | `RunResultView.tsx` table header "Dòng · Cột" vs `template_update.py:~188` diff `label`/`field` | Column "Dòng" shows `label` (= the COLUMN label, e.g. "Tiêu đề"), column "Cột" shows `field` (internal name `title`/`likes`); `row_key` is never shown. Same on `origin/ci` (O1). | Ledger line suggested (orchestrator to append to `docs/techdebt/TECHDEBT.md`): "run_result diff table shows column label under 'Dòng' and the internal field id under 'Cột'; show row number from `row_key` + label". |
| P3 | `scripts/e2e/sheet_row_enrich_sr5.py:39-41` | Real links include a non-corporate personal handle (`@vutruthienhaa`) in a tracked file. Spec says B authorised the 3 links; secret-scan CLEAN. | Flag for B before commit (keep, or swap for a second `@fptshop.official` video). |
| P3 | `sheet_row_enrich_sr5.py:44` | `FORMULA_START` duplicates `template_update.FORMULA_TRIGGERS` (standalone E2E CLI, acceptable). | None. |
| P3 | `engine.py` `parse_text` | Cut at `max_chars-1` code points can split a grapheme (ZWJ emoji / combining mark) before `…`. Cosmetic. | None. |
| P3 | approx display | 17000 shows `~17,0K` (existing R-8 format `0.0,"K"`), OQ-18 text says "~17K". Consistent with FB (R-8) as decided. | None. |

0 P0. 1 P1 (patched). No unpatched P1.

## Boundary table (read both sides)

| Boundary | Producer | Consumer | Result |
|---|---|---|---|
| Profile JSON ↔ validator ↔ engine | `profiles/tiktok-video.json` (`kind:"text"` on `title`; `rounded_from:10000` on 4 counts; `max_chars:500`) | `__init__._check_fields/_check_value_spec` (kind ∈ FIELD_KINDS; number needs `number`; text forbids `number`/`rounded_from`; `max_chars` 1…2000 int not bool; `rounded_from` int≥1 not bool) → `engine.field_kind/_read_value` | ✅ keys/defaults match; FB profile has no `kind`/`rounded_from` ⇒ same code path as before (`apply_rounded_from(None)` is identity). |
| FieldRead ↔ frame H4 | `value: int\|str\|None`, `approx` False for text | `frame.page_read_frame`: text col `object` (str/None), number `Int64`; `__reason` "" iff value; status `partial` when any None | ✅ |
| frame ↔ writer | text col object | `template_update._safe_text` (`_null_to_none` handles None/NA/NaN; non-str ⇒ None ⇒ reason) ; numbers `_number` unchanged | ✅ (+ illegal-char guard added) |
| plan `set[]` ↔ schemas ↔ normalize ↔ writer | `page_read_plan_sheet._set_item` adds `kind:"text"` only for text | `process-ir.schema.json` + `operation_kinds.schema.json` `kind: enum[number,text]` (additionalProperties false) → `capabilities._update_by_key_members` copies entries verbatim → `template_update._set_items` (default number, unknown ⇒ ValueError) | ✅ enums identical; FB items byte-identical (test `test_page_read_plan.py:319`). |
| `diff[].new` string | `template_update` (`new` = written str, escaped) | `chat_card_schema._RUN_DIFF` (`number\|string\|null`) → `intent/sheet_run_end.row_details` + `run_summary.bounded_diff` (pass-through, no numeric ops) → openapi `RunSummaryDiffRow.new` `[number,string,null]` → Cowork `isDiffRow` (string accepted) → `RunResultView.NewCell` (verbatim, no `~`) | ✅ |
| Generated Rust `ChatCardDiffItemNew` (untagged `Null\|Number\|String`) | `contracts/generated/rust/schemas.rs` | `services/edge-gateway` (`#[path]` include) and `apps/cowork/src-tauri` (`contracts.rs`) — no code names the type | ✅ `cargo check --offline` both crates exit 0 (edge-gateway 24 s, cowork 59 s). |
| Generated clients | `make contracts-gen` | `contracts/generated/**` | ✅ regen is stable (diff hash identical before/after). `make contracts-check` reports drift **only because the generated files are unstaged** (`check.sh` = `git diff --exit-code` vs index) — passes once staged with `contracts/`. |
| XSS (Cowork) | diff strings from page data | React text children + `title` attribute only; no `dangerouslySetInnerHTML` in `RunResultView.tsx`/`cards.ts` | ✅ |

## Scope

| Item | Status |
|---|---|
| R-14 TikTok profile (data only; engine has no site name — `grep -ri tiktok services/runtime/*.py` empty) | ✅ (unit + E2E SR-5 15/15 real ingress, 3 real videos) |
| R-15 text field (reader/frame/writer/plan/card) | ✅ except the "+ cờ" truncation flag (P2, needs a decision) |
| R-16 `rounded_from` | ✅ (17000 ⇒ ~17,0K + note in E2E) |
| T-20 threshold measurement | ✅ (`o1b-t20.md`, 13 videos) |
| T-21 reader | ✅ |
| T-22 writer + plan | ✅ |
| T-23 profile + fixtures + tests | ✅ (spec row still shows ⬜ — orchestrator to tick) |
| T-24 E2E lane | ✅ SR-5; **pending (not findings):** Cowork app real test by B, tracker + user guide, spec §Tasks/Reviewer Log update |

## §13 answers

- (a) Symptom vs root cause: the P1 is fixed at the producer (reader normaliser, Validation component) for every text field of every profile; the writer guard is the Excel-boundary contract (any frame producer), not a per-sample `if`. No special-case lists added.
- (b) Drift: every changed file traces to R-14/15/16 or T-20…24 (`run_summary` untouched; `sheet_row_enrich_e2e.py` only registers SR-5 + shared origin tuple). Reviewer additions: `OldCell` (H11 §7 truncation applied to the other half of the same cell) + 3 tests.
- (c) Unverified symbols: none — `openpyxl.cell.cell.ILLEGAL_CHARACTERS_RE` and `Cell.quotePrefix` verified in the venv (openpyxl 3.1.5); generated Rust compiled.
- (d) Patterns: follows module khuôn (number branch of `_apply_row`, `unverifiable` handling, lazy openpyxl import, `max-w-[14rem] truncate` from `SheetPreviewView.tsx`).

## Code health

- Sizes (budget): engine.py 477/500 (close — next addition must split), template_update.py 474/500, `__init__.py` 309, frame.py 127, page_read_plan_sheet.py 177, chat_card_schema.py 468, RunResultView.tsx 213/300, cards.ts 390 (.ts, 500), tests ≤ 706/800. None in baseline; all within budget.
- No `os.getenv`/`except Exception` in changed runtime files (only the E2E CLI, already `guardrail-ignore`/`noqa` with reasons). `ruff check` changed .py: All checks passed. Secret scan on new files: CLEAN (BLOCK=0 WARN=0).

## Test results (real output, after patches)

```
pytest (10 files, -n 0): 507 passed, 1 warning in 64.89s
red-when-removed check: 3 failed with fixes reverted → 3 passed restored
vitest src/cards.test.ts src/ui/rowEnrichCards.test.tsx: 2 files, 31 passed
tsc --noEmit -p apps/cowork: OK
cargo check --offline services/edge-gateway: Finished (exit 0)
cargo check --offline apps/cowork/src-tauri: Finished (exit 0)
make contracts-gen: stable (git diff hash e076af3f… unchanged)
```

## Verdict

**CHƯA SẴN SÀNG** to commit — code is ready (0 P0, P1 patched), remaining: redeploy api/worker +
re-run SR-5 with the patches; settle R-15 "+ cờ" (P2) and the `'` vs `quotePrefix` choice (P2) with
B; B's Cowork app test; tracker / user guide / spec §Tasks + Reviewer Log; ledger line for the
pre-existing diff-table column mapping.
