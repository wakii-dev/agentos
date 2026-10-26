# cowork-sheet-row-enrich-o1b — Stage 1 · Agent C (contract + Cowork) — H11 §7

> Not committed, not deployed. Reads: `docs/_handoff/cowork-sheet-row-enrich-o1b.md` (H11 §7).

## Contract change
`run_result.diff[].new`: `number | null` → **`number | string | null`** (`old` already allowed string).
`approx` stays required boolean; for text it is always `false` (H11 §3) — Cowork ignores it for text anyway.

Sources edited (generated output only via `make contracts-gen`):
- `services/runtime/ai/chat_card_schema.py` — the real SoT: `contracts/schemas/chat-card.schema.json`
  is a DUMP of `chat_card_schema()` (pinned by `test_run_status_contract.py::…python_owners_output`).
  `_RUN_DIFF.new` now `_NUM_STR_OR_NULL` (new constant shared with `old`); comment updated.
- `contracts/schemas/chat-card.schema.json` — re-dumped (`json.dumps(…, indent=2, ensure_ascii=False)+"\n"`), diff = 1 line:
  ```
  "new": { "type": [ "number", "string", "null" ] }   // + "string"
  ```
- `contracts/openapi/agentos-core.yaml` — `RunSummaryDiffRow.new` same change + description. **Not in my
  original file list**, but it is documented as "Same shape as `run_result.diff[]`" and the Cowork live
  view builds the card from `RunSummary.diff` (`apps/cowork/src/runLive.ts:253`), so leaving it would be a
  boundary mismatch (§8.5). Now pinned by a new mirror test.
- `contracts/generated/**` via `make contracts-gen`: ts/schemas.ts, ts/openapi.ts, python/schemas.py,
  python/openapi_models.py, rust/schemas.rs (new untagged enum `ChatCardDiffItemNew {Null, Number, String}`).

## Cowork
- `apps/cowork/src/cards.ts` `isDiffRow`: accepts `typeof row.new === "string"` (was: card skipped).
- `apps/cowork/src/ui/RunResultView.tsx` (204 LOC ≤ 300): `cell()` returns text verbatim (never `~`, never
  number-formatted); new `NewCell` — number ⇒ unchanged `font-semibold` + `~` when approx; text ⇒
  `<span class="inline-block max-w-[14rem] truncate align-bottom font-semibold" title={full}>`
  (same `max-w-[14rem] truncate` pattern as `SheetPreviewView.tsx:72`; no palette colors).

## Python side checked
- `services/runtime/run_summary.py` (`bounded_diff`, `row_details`) and `intent/sheet_run_end.row_details`:
  pass cells through, no numeric assumption on `new` — no change.
- `services/tests/test_chat_cards_schema.py:425` pinned the OLD contract (`new="2346"` must fail). Changed
  that mutation to `new=True` (still malformed). **File outside my list** — a contract test of
  `chat_card_schema.py`, which H11 §7 deliberately changes; not a loosened assertion.

## Consumers checked
- `services/ui-v2/src`, `services/bff`: no use of `RunSummaryDiffRow` / chat-card diff item / `diff[].new` (grep empty).
- Rust: `apps/cowork/src-tauri/src/contracts.rs`, `services/edge-gateway/src/lib.rs` include generated schemas
  but never reference `ChatCardDiffItem` (grep empty) ⇒ the f64→enum type change breaks nothing.
- Cowork: `runLive.ts:253` (RunSummary → card, through `isChatCard`) — covered by the `isDiffRow` fix.

## Tests (real runs)
- vitest `src/cards.test.ts src/ui/rowEnrichCards.test.tsx`: **2 files, 30 passed** (+1 new test, +4 asserts).
- `npx tsc --noEmit -p .` (apps/cowork): exit 0.
- pytest `test_run_summary_row_enrich.py test_run_status_contract.py test_chat_cards_schema.py -n 0`: **105 passed**
  (+2 new: `test_a_text_new_value_passes_the_card_validator_and_the_published_schema`,
  `test_run_summary_diff_row_mirrors_the_run_result_diff_item_contract`).
- `make contracts-check`: `OK — contracts and generated clients are in sync.` (exit 0). Note: the gate diffs
  worktree vs INDEX, so it was run with a throwaway `GIT_INDEX_FILE` holding `contracts/`; the real index is untouched.
- Red-when-removed (verified): reverting `isDiffRow` ⇒ `cards.test.ts` 1 failed; reverting `cell`/`NewCell` ⇒
  `rowEnrichCards.test.tsx` 1 failed; reverting `_RUN_DIFF.new` ⇒ 2 pytest failed.

## Notes
- Worktree toolchain: `scripts/contracts/{node_modules,.venv}` were symlinked from `../agentos` for the run and
  removed afterwards. apps/cowork has no eslint config (eslint 10 found none) — eslint not run.
