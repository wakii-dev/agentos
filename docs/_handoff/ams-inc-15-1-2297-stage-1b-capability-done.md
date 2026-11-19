# ams-inc-15-1-2297 — Stage 1b (generic capability) — DONE (not committed)

Harness component: Tool/Orchestration data shaping (shared library skills + `transform` / `report` ops). Generic tier, no use-case names in production code.

## Files changed
- `services/runtime/operations/_window_rows.py` — `group_by` on the `window` rule (`group_key` public helper).
- `services/runtime/specs/schemas/operation_kinds.schema.json` — window `group_by`; report deliverable `max_groups`, `header_key`; title/source_note `{column}` doc.
- `services/runtime/report_delivery/capabilities.py` — `DeliveryRequest.max_groups/header_key`, `_split_options`, `normalize_delivery_filename`.
- `services/runtime/operations/report.py` — per-group header row, per-group title/source_note, cap flag, split summary.
- `services/runtime/operations/base.py` — `ReportArtifact.split` (public only when set).
- `services/runtime/workforce_seed/packs/library-table.json` (1.26.0 -> 1.27.0), `library-report.json` (1.6.0 -> 1.7.0) + `packs/trials/library-{table,report}.json` (new contract cases).
- New tests: `services/tests/test_window_group_by.py` (11), `services/tests/test_report_png_group.py` (12).

## Skill table_row_window@1.1.0 (library key unchanged, 1.0.0 untouched)
New optional input/param `group_by` (column name, default ""). Window (match rows, before/after, fill_other_side, on_no_match incl. nearest) is computed per group value; groups in first-appearance order, rows of a group in input order, group column kept on every row; `row_number_column` still numbers the whole table; `flag_column` as before. group value compared as text (5.0 == 5, null == ""). Absent column => fail loud. Unset => byte-identical to 1.0.0. `match_value` is still ONE shared value list (`a,b` / `;`) applied to every group; `nearest_value` is shared by all groups (nearest is taken inside each group). Output: `rows_window` table.
Pack usage: sort the combined ledger, `match_column` = ledger order-code column, `match_value` = comma-joined order codes, `group_by` = the same ledger column that carries the order code (or a phone/order key column).

## Skill table_evidence_image@1.2.0 (library key unchanged, 1.0.0 / 1.1.0 untouched)
New optional inputs/params: `group_by` (column; one image per distinct value), `max_groups` (int 1..500, default 5), `header_key` (column of the `header` table holding the group value). Unset group_by => exactly the 1.1.0 image (max_groups ignored).
- Files: one png per group, first-appearance order. `filename` MUST hold `{column}` (e.g. `ledger-{order_code}.png`), filled with the group value reduced to a safe base name (existing `_name_part`: separators/`..` stripped, only the LAST path component of the value kept; empty value => fail loud; two groups with the same name => fail loud).
- `title` and `source_note`: `{column}` placeholders that are table columns are filled with the group value (others left literal).
- `header`: with `header_key`, the `header` table may have many rows; each image reads the ONE row whose `header_key` column equals the group (0 or >1 rows => fail loud). Without header_key the 1.1.0 rule stays (exactly one row).
- Output: `report.deliverables[i]` (channel/format/filename/media_type/ref) in group order; `report.ref` = first. New `report.split = {group_by, groups, max_groups, over_cap, values[]}` (present only for a grouped run). Over cap (`groups > max_groups`): NO file rendered, `split.over_cap = true` and `groups` states the real count — pack must surface it (no silent truncation, no exception). 
- Real bug fixed on the way: png + `split_by` could never run (the split path used the Portal-only format check `normalize_output_filename`; "unsupported report format 'png'"). Now `normalize_delivery_filename`.

## Replay / versioning
No Temporal workflow code touched: both changes run inside activities (transform / report ops); no `workflow.patched` needed. Existing pack versions bind to their own immutable library entries; `group_by` unset / absent paths are covered by back-compat tests (ungrouped output frame-equal, png bytes equal, `split` absent from the public dict). Skill bumps are minor (`infer_bump` asserted for 1.2.0). Pack `pack_version` bumped; no workflow pack JSON edited.

## Verification (run locally with `--noconftest`; the PG harness needs EKS, not run)
- `pytest test_report_png_group test_window_group_by test_report_png test_report_png_highlight test_transform_window test_transform_row_filter_parity test_check_pack_versions(+_gate) test_report_delivery* test_s1d_finish --noconftest`: 236 passed, 1 skipped, 4 failed. The 4 (`test_s1d_finish`: ams-w1-ticket-coordination draft/overlay) fail identically on a clean HEAD worktree (pre-existing, unrelated).
- Red when reverted: with the 4 core files reverted, 17 of the 24 new tests fail; restored: 24 pass.
- `ruff check` on changed py + new tests: clean. `scripts/lint-guardrails.sh` (whole repo): 3 errors / 342 warnings, none in the changed files (not baseline-compared). Sizes: report.py 393, capabilities.py 491 (<500), _window_rows.py 249.
- NOT verified: PG-only full suite / `scripts/test-eks.sh`; real wf run with the new skills (pack agent wires); DB-registered skill versions (seed load into DB not exercised).

## Autonomous decisions
1. Over-cap = result flag, not an exception (per brief); legacy `split_by` without `max_groups` keeps its 500-file hard error.
2. Reused existing `split_by` for png rather than adding a second grouping path; `group_by` is the skill-facing name.
3. `group_by` / `header_key` inputs have no default (unbound => key dropped, like `info`); `max_groups` default 5 is ignored without group_by.
4. Shared `match_value`/`nearest_value` across groups (per-group values from a column not built; ask if the pack needs per-order nearest times).
5. Dynamic index in refs (option B) NOT built — not required.
6. Group filename keeps only the last path segment of a value (existing `_name_part`); order codes without `/` are unaffected.
