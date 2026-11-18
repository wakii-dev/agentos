# prod-devops-alignment — lane t3 done (R-4 / T-3: relay rewrites object-store refs)

Spec: `docs/specs/prod-devops-alignment.html` R-4. Branch `feat/2261-prod-devops-alignment`. No git writes made.

## Files changed

| File | Change |
|---|---|
| `scripts/data/_mirror_catalog.py` | `is_text_like(type)` and `text_like_columns(columns)`. These cover the `format_type` spellings `text`, `character varying(n)`, `character(n)`, `bpchar`, `json`, `jsonb`, plus arrays of the string types. No existing helper fit: `_objects_keys.text_columns` reads information_schema, has no arrays or `char`, and is not in the bundle. |
| `scripts/data/_relay_bundle.py` | New "object-store refs" section: `BUCKET_RE` / `check_bucket` (S3 naming rule), `REF_SCHEMES`, `ref_prefixes(bucket)`, `has_ref_sql(column)` (a `strpos(col::text, %s) > 0` OR-pair, with the prefixes as parameters), and `bundle_bucket(manifest)` (objects bucket and/or refs bucket; refuses when they differ). Imports `psycopg.sql`, which is allowed in the bundle; the docstring is updated to say so. |
| `scripts/data/relay_export.py` | `export_db(link, root, only, bucket=None)`. Inside the same REPEATABLE READ READ ONLY snapshot, `count_refs` runs once per table that has text-like columns. It is one parameterized scan using `count(*) FILTER` per column, and no values leave the server. `build()` passes the bucket from `--source-bucket-env` when that flag is given. Without it, `db.refs` is absent and a line says so. |
| `scripts/data/relay_import.py` | `check_target_bucket` returns a `Rewrite` or `None`; the old refusal is removed. Also added: `rewrite_columns` (validates the manifest refs), `_cast`, `rewrite_refs`, `remaining_refs`, `_load_one`, `check_progress_bucket`, `print_refs`. `import_db(..., rewrite=)`, `verify_db(conn, db, rewrite=None)`. Objects go to `args.target_bucket or objects.bucket`. The bucket-exists check and the overwrite guard are unchanged and now apply to that bucket. |
| `services/tests/test_relay_bundle.py` | `make_bundle(..., refs=None)`, plus 2 tests. |
| `services/tests/test_relay_export.py` | 4 tests (19 cases). |
| `services/tests/test_relay_import.py` | Removed the old "refused" test. Added 11 tests (31 cases). |
| `services/tests/test_ci_to_eks_mirror_relay.py` | `_bundle(..., bucket=None)` and the `refs_pair` fixture, plus 4 real-PG tests. |

## Contract / shape

Manifest `db.refs` is present only when the export had `--source-bucket-env`:

```json
"refs": {"bucket": "agentos-ci",
         "columns": [{"table": "public.docs", "column": "path", "type": "text", "rows": 2}, ...],
         "notes":   [{"table": "public.docs", "column": "note", "rows": 1}, ...]}
```

- `columns` lists only non-zero entries: rows whose `col::text` contains `minio://<b>/` or `s3://<b>/`.
- `notes` lists only non-zero entries: rows that still contain `<b>` after those two prefixes are stripped. Notes are printed by the export and by import `--plan`/`--apply`, and never block.

Import with `--target-bucket T`:

- **T empty, or T equal to the bundle bucket:** returns `None`. Behaviour is unchanged: the code path is the same single `load_table` transaction (pinned by a test).
- **T differs and the db part is imported:** returns `Rewrite(source, target, {table: [{column, type, rows}]})`. Before any write, the following are refused:
  - an invalid T (BundleError, exit 2);
  - two different buckets in the bundle;
  - a refs entry that does not match a bundled text-like column with the same type and a positive int count;
  - a bundle with no `refs` (ConfigError "carries no ref counts", exit 2).
- **Per table, when it has listed refs:** an outer `conn.transaction()` wraps the work.
  - `load_table` runs inside it as a savepoint. Its `SET LOCAL session_replication_role = replica` lasts to the end of the outer transaction, so the UPDATE fires no user or FK trigger. The PG test proves this with a BEFORE UPDATE trigger that raises.
  - Then, for each listed column: `UPDATE ONLY t SET c = (replace(replace(c::text, 'minio://S/', 'minio://T/'), 's3://S/', 's3://T/'))<cast> WHERE has_ref`.
  - The cast is `::json` / `::jsonb` / `::text[]` for arrays, and nothing for scalars, so assignment to `varchar(n)` fails loudly if a value becomes too long. The cast fragments are fixed SQL and are never taken from the manifest.
  - If the rows changed differ from the manifest count, a `MirrorError` names `schema.table.column`, the whole table is rolled back (COPY included), and `main` exits 2.
- **Progress entries** get `"bucket": T` when a rewrite was applied. `--skip-done` refuses up front, before any write, when a done table's recorded bucket differs from this run's. Old entries without the key mean "bundle bucket".
- **`--verify` with a rewrite** also checks `remaining_refs(source) == 0` on every listed column. A mismatch line `schema.table.column: N row(s) still reference bucket S` makes it exit 1.
- **Plan output:** `refs: rewrite minio://S/ s3://S/ → bucket T on N column(s), M row(s)`, then one `REWRITE table.col (type): n row(s)` line per column, plus the `NOTE` lines.

## Tests run (real counts)

- **Pure, local:** `../agentos/.venv/bin/python -m pytest services/tests/test_relay_export.py services/tests/test_relay_import.py services/tests/test_relay_bundle.py -q -o addopts='' --noconftest` gives **97 passed**.
  - This worktree has no `.venv`, so I used the main checkout's.
  - `--noconftest` is needed because `services/tests/conftest.py` raises when `AGENTOPS_TEST_PG_URL` is unset.
- **Real PG on dev EKS:** `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_ci_to_eks_mirror_relay.py services/tests/test_relay_export.py services/tests/test_relay_import.py services/tests/test_relay_bundle.py -n 2 -ra` gives **104 passed, 0 skipped** (results in `tmp/test-eks/20261118-151209-74959/`).
  - That is 7 PG tests: the 3 existing ones plus `test_export_counts_the_refs_per_text_like_column`, `test_import_into_another_bucket_rewrites_every_counted_ref`, `test_same_target_bucket_imports_the_rows_unchanged` and `test_a_ref_count_other_than_the_manifest_rolls_the_table_back`.
  - The seeded refs sit in text, jsonb, text[], varchar(64) and json columns. There is also a near-miss bucket `agentos-ci-old` that must NOT be rewritten, and bare-name mentions that become notes.
- `ruff check scripts/data services/tests/test_relay_*.py services/tests/test_ci_to_eks_mirror_relay.py`: clean.

## Red-when-reverted proof

Each mutation was applied to the working file, the tests were run, and the file was restored from a `/tmp` copy. A `diff` against the copy came back empty, and the final suite was green again.

| Mutation | Red (pure) | Red (real PG, EKS) |
|---|---|---|
| M1: skip the UPDATE loop in `_load_one` | `test_the_rewrite_shares_the_tables_transaction…` ×3 | `test_import_into_another_bucket…` (old refs `[(2,)]`, expected 0), `test_a_ref_count_other…` (DID NOT RAISE) |
| M2: drop the rows-changed = manifest check | same test, cases 2 and 4 | `test_a_ref_count_other…` (DID NOT RAISE) |
| M5: drop the remaining-refs check in `verify_db` | — | `test_import_into_another_bucket…` (`--verify` returned 0, expected 1) |
| M3: export counts nothing | `test_export_counts_refs_inside_the_snapshot` ×2 | `test_export_counts_the_refs…`, plus the 2 import tests |
| M4: put the old "differs" refusal back | 12 tests (rewrite / plan / resume / objects) | — |
| M6: drop `check_progress_bucket` | `test_resume_refuses_tables_done_with_refs_to_another_bucket` | — |
| M7: objects go to the bundle bucket | `test_objects_go_to_the_target_bucket_with_keys_unchanged` | — |

## OPEN

1. **This blocks the commit: two files are over the size budget.** Pre-commit step C (`scripts/lint-guardrails.sh --staged`, `check_file_size`, budget 500, no baseline row) will block `relay_import.py` at **593 LOC** (454 on `origin/ci`) and `_relay_bundle.py` at **534 LOC** (491). The listed files have no room left for the split.
   - **Proposed split:** move the refs code into a new module `scripts/data/_relay_refs.py` and add it to `_relay_bundle.IMPORTER_FILES`. The existing self-containment test then covers it.
   - **What moves:** from `_relay_bundle`: `BUCKET_RE`, `check_bucket`, `REF_SCHEMES`, `ref_prefixes`, `has_ref_sql`, `bundle_bucket`. From `relay_export`: `count_refs`. From `relay_import`: `Rewrite`, `rewrite_columns`, `_cast`, `rewrite_refs`, `remaining_refs`, `check_progress_bucket`, `print_refs`.
   - **Result:** about 490 and 495 LOC. The move is mechanical; the tests only need the module alias changed.
2. **Runbook (lane R-8):** `docs/devops-deployment/prod-cutover-runbook.html:291` still says the two bucket names must be equal. It should say:
   - the export must pass `--source-bucket-env` (needed for `--db`, otherwise the import into `agentos-prod` is refused);
   - the import uses `--target-bucket agentos-prod`;
   - the operator reads the `NOTE` lines in `--plan`.
3. **Coverage limit (by design, worth stating in the spec):** only text-like columns are counted, rewritten and noted. Domains over text, `citext`, `jsonb[]`/`json[]`, composite fields and `bytea` are not scanned. If prod has such a column holding refs, it would keep `agentos-ci` silently. On current CI I did not check whether such columns exist (no cluster access in this lane).
4. **Spec bookkeeping:** §Tasks T-3 is still ⬜, and §Design should record two things: the `db.refs` shape, and the decision that a db import into another bucket from a bundle without ref counts is refused. The orchestrator owns the spec file.
5. **Shared worktree:** the EKS test image was built from this worktree, so it included other lanes' uncommitted edits at that moment. My 4 test files passed regardless.
