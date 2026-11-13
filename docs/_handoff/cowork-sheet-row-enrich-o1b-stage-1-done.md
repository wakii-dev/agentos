# O1b Stage 1 — done (2026-10-25)

Agents A (reader), B (writer + plan) and C (contract + Cowork) each wrote a handoff:
`cowork-sheet-row-enrich-o1b-stage-1-{A,B,C}.md`. The orchestrator then made 3 additions:
- **Schema gap (reported by B):** `set[].kind` (`enum number|text`) is added to
  `contracts/schemas/process-ir.schema.json` (`ProcessIrTemplateSet`), followed by `make contracts-gen`, and to
  `services/runtime/specs/schemas/operation_kinds.schema.json` (report template `set.items`).
  - Tests: `test_process_ir_schema.py::test_template_set_item_kind` and `test_operation_kinds_row_enrich.py`
    (`text-kind`, `set-bad-kind`).
  - Red when the key is removed: 1 failed.
- **Text-column note wording:** `template_update.TEXT_REASON_TEXT` makes `missing` / `unparsed` read "trang không
  hiển thị nội dung này" / "không đọc được nội dung này" for a `kind: text` item. Number items and page-level reasons
  are unchanged, so the FB notes are byte-identical.
- **T-20 threshold** (`cowork-sheet-row-enrich-o1b-t20.md`): `rounded_from: 10000` on views, likes, comments and
  shares.

## Contract as built (= H11, no deviation)
- Profile `fields[].kind` is `number|text`.
  - Number value spec: `path|paths`, `number`, `rounded_from?`.
  - Text value spec: `path|paths`, `max_chars?` (default 500).
- `FieldRead.value` is `int|str|None`. A text field gets an `object` column in the frame.
- Plan `set[]` items carry `kind: "text"` only for text fields.
- The writer formula-guards text and skips the number rules for it. `diff[].new` is `number|string|null`, and
  Cowork renders a text value verbatim.

## Exit gate (orchestrator rerun)
- pytest (14 files: readers, frame, writer, plan, plan_run, stage4, stage4_retry, operation_kinds, process_ir,
  run_summary, run_status, chat_cards, chat integration, page_read_turn): **548 passed, 1 skipped**.
- vitest Cowork `cards`, `rowEnrichCards` and `runLive`: **48 passed**. `tsc --noEmit` is clean.
  `make contracts-gen` is in sync.

## Stage 2 inputs
- Real TikTok page structure: `__UNIVERSAL_DATA_FOR_REHYDRATION__` → `__DEFAULT_SCOPE__["webapp.video-detail"]`
  → `{statusCode, itemInfo.itemStruct{id, desc, statsV2{playCount, diggCount, commentCount, shareCount,
  collectCount}, stats{…ints}}}`.
- `og:url` = `https://www.tiktok.com/@<user>/video/<id>`.
- Logged-out pages work. The company VPN blocks tiktok.com.
