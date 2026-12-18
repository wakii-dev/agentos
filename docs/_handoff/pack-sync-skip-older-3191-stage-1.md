# pack-sync-skip-older #3191 — stage 1 (T-7, T-8, T-9)

## Files
- `services/runtime/migrations/pack_tables.py` — `ALTER TABLE pack_tables ADD COLUMN IF NOT EXISTS pack_rows_json JSONB` (NULL = installed before #3191).
- `services/runtime/workforce_seed/pack_tables_merge.py` (new, pure) — `merge3`, `key_columns`, `default_for`.
- `services/runtime/workforce_seed/pack_tables.py` — `_install` merges when a newer version is written (`_merged_rows`), stores the pack rows in `pack_rows_json`, hashes the MERGED rows; same-version idempotency compares the stored PACK rows (`_pack_hash`); `row_key` validation (`_row_key_problems`); `merge_note`, `NOTE_OVERWRITTEN`, `NOTE_NO_BASE`; `install_tables(..., merge_notes=)`.
- `services/runtime/workforce_seed/pack_tables_admin.py` — `save_version` copies `pack_rows_json` of the edited version.
- `services/runtime/workforce_seed/loader.py` — instance summary key `table_merge`.
- `services/runtime/workforce_seed/pack_sync_db.py` — `merge_items`, `merge_detail`, `count_merge` (WARNING + metric).
- `services/runtime/workforce_seed/pack_sync.py` — `_sync_worker` adds merge detail to `pack_sync_state.detail` and counts.
- `services/runtime/factory_metrics.py` — `agentos_pack_sync_table_cells_overwritten_total{pack}`.
- `contracts/schemas/worker-pack.schema.json` + `contracts/generated/*` — optional `row_key`.
- `services/tests/test_pack_tables_merge3.py` (new, 15 cases).

## Algorithm (A = stored pack rows of the newest DB version, B = new pack, C = newest DB rows)
Per B row, match by key in A and C. No A match ⇒ B row added (C row with same key is consumed).
A match, no C match (admin deleted) ⇒ dropped unless the pack changed the row. Both match ⇒ per column:
column new or A≠B ⇒ B (if C∉{A,B} ⇒ note `overwritten`), else C. Remaining C rows: kept (shaped to the
pack's columns, new column = type default) unless their key is an A row missing from B **and** the table
declares `row_key` (pack removed it). No stored A ⇒ A := B (C kept entirely; note `no_base`).
Merged rows go through `table_problems` (fail loud). Example: Portal sets c1.mail_to=[portal.team];
pack 1.1.0 changes c1.mail_body_template ⇒ 1.1.0 = Portal mail_to + new template.

## row_key fallback (autonomous decision)
No `row_key` ⇒ key = every string/number/integer/boolean column of the earlier (DB) columns, exact match.
Under the fallback an unmatched A row may be an edited row, so it is NEVER removed (AD-8 "only added").
Consequence: a pack that edits a scalar key cell without `row_key` produces a new row next to the old one —
tables like `ams_data_export_chains` should declare `row_key` (not done here: pack data is out of scope; follow-up).

## Tests (EKS, `-o addopts='' -n 4`)
- branch: run `tmp/test-eks/20261215-042635-212073/` — 286 passed, 2 failed.
- origin/ci (same files minus the new one): `tmp/test-eks/20261215-042854-215068/` — 271 passed, same 2 failed:
  `test_pack_sync_plan.py::test_the_manifest_lists_every_shipped_pack_exactly_once` (mail-worker not in manifest),
  `test_ams_2333_table_owner_pg.py::test_an_already_installed_tenant_takes_the_new_w1_and_w2_tables` (version pin 1.37.0 vs 1.53.0). Pre-existing.
- red-when-reverted (merge disabled): `tmp/test-eks/20261215-043157-218958/` — 4 failed (cases 1–4).
- `make contracts-check` OK once contracts/ is staged (checked with a temp index; nothing staged in the worktree).

## Unverified
- Not run against the dev DB / real pack bump on EKS (no deploy). Existing dev rows have `pack_rows_json` NULL ⇒ first bump keeps DB and notes `no_base`.
- Merge notes are not in the `pack.synced` audit payload (only detail + WARNING + metric).
