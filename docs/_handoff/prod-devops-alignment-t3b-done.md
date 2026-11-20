# prod-devops-alignment — lane t3b done (size split of the R-4 refs code)

Follow-up of lane t3, OPEN-1. Spec `docs/specs/prod-devops-alignment.html` R-4. Branch
`feat/2261-prod-devops-alignment`. No git writes made. No behaviour change.

## Files changed

| File | Change | LOC (t3 → now) |
|---|---|---|
| `scripts/data/_relay_refs.py` | **New.** Holds the object-store-ref code, moved verbatim. Only the module prefixes changed (`rb.`/`rr.` dropped inside the module; `BundleError` is now `rb.BundleError`). | — → **178** |
| `scripts/data/_relay_bundle.py` | Back to its `origin/ci` content, plus `"_relay_refs.py"` in `IMPORTER_FILES`. The refs section, the `psycopg.sql` import and the refs paragraph of the docstring moved to `_relay_refs`. | 534 → **491** |
| `scripts/data/relay_export.py` | `count_refs` moved out. It now calls `rr.count_refs` and `rr.check_bucket`. The unused `psycopg.sql` import is removed. | 402 → **385** |
| `scripts/data/relay_import.py` | Moved out: `Rewrite`, `rewrite_columns`, `_cast`, `rewrite_refs`, `remaining_refs`, `check_progress_bucket`, `print_refs`, **and `check_target_bucket`** (see the note below). It now calls them as `rr.*`. The unused `dataclasses` and `psycopg.sql` imports are removed. | 593 → **484** |
| `services/tests/test_relay_bundle.py` | Alias `rr`; `check_bucket` / `ref_prefixes` / `bundle_bucket` are called through `rr`. Line 233: the invalid-name case `"Agentos"` became `"Prod-b"` (see the note below). | 246 → 247 |
| `services/tests/test_relay_export.py` | Alias `rr`; `count_refs` is patched and called on `rr`. | 201 → 202 |
| `services/tests/test_relay_import.py` | Alias `rr`; `Rewrite`, `rewrite_refs` and `check_target_bucket` are called through `rr`. | 589 → 590 |
| `services/tests/test_ci_to_eks_mirror_relay.py` | Unchanged. It uses none of the moved symbols. | 237 |

No new test file. The moved tests stay where they were; only the module alias changed.

**Change from the OPEN-1 list: `check_target_bucket` also moved.** With only the listed symbols moved, `relay_import.py` came to 510 LOC, still over the 500 budget. `check_target_bucket` is refs logic (it builds the `Rewrite`), so I moved it as well. The call site is `run()` → `rr.check_target_bucket(args, manifest)`.

**Change outside the move: one test value.** The T-20 legacy-name gate in `scripts/lint-guardrails.sh` blocked `test_relay_bundle.py:233` because the string `"Agentos"` contains `Agent`. That line came from t3, and the gate would have blocked the commit. The case still tests an uppercase invalid bucket name; only the string changed.

## Contract / shape

The contract is unchanged: the manifest `db.refs` shape, the CLI flags, the output lines and the exit codes are all as in the t3 handoff.

I checked that the move is exact with an AST comparison against the t3 copies kept in `/tmp`, after normalising whitespace and the `rb.`/`rr.` prefixes:
- All 15 moved symbols are **SAME**.
- In the old modules, the only functions that changed are the call sites: `_export_db_snapshot` (`rr.count_refs`) and `run` (`rr.check_target_bucket`). The only other changed name is `IMPORTER_FILES`.

New import graph: `_relay_refs` imports `re`, `dataclasses`, `psycopg.sql`, `_mirror_catalog`, `_relay_bundle` and `mirror_config`. Nothing is circular, because `_relay_bundle` does not import `_relay_refs`.

## Tests run (real counts)

- **Pure, local:** `../agentos/.venv/bin/python -m pytest services/tests/test_relay_export.py services/tests/test_relay_import.py services/tests/test_relay_bundle.py -q -o addopts='' --noconftest` gives **97 passed**, the same as t3. This worktree has no `.venv`, so I used the main checkout's.
- **Real PG on dev EKS:** `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_ci_to_eks_mirror_relay.py services/tests/test_relay_export.py services/tests/test_relay_import.py services/tests/test_relay_bundle.py -n 2 -ra` gives **104 passed**, 0 skipped, the same as t3. Results are in `tmp/test-eks/20261118-152541-11313/`.
- **ruff:** `ruff check scripts/data services/tests/test_relay_*.py services/tests/test_ci_to_eks_mirror_relay.py` reports all checks passed.
- **Size and guardrails:** `bash scripts/lint-guardrails.sh` (whole repo) flags none of the lane files.
  - The run still has 1 error: `services/api/config_infra.py` at 501 LOC. It is not in this lane, is unchanged in the worktree, and is already 501 LOC on `origin/ci`. That makes it pre-existing.
  - The legacy-name block on `test_relay_bundle.py:233` is gone.

## Red-when-reverted proof

The behaviour this lane adds is that `_relay_refs.py` ships in the bundle importer.

- **Mutation:** I removed `"_relay_refs.py"` from `_relay_bundle.IMPORTER_FILES`.
- **Result:** 1 failed, 96 passed. The failure is `test_relay_bundle.py::test_importer_imports_only_stdlib_wheels_and_bundled_modules`: `relay_import.py imports {'_relay_refs'} — not in the bundle`.
- **Restore:** I restored the file from a `/tmp` copy, `diff` came back empty, and the suite went back to 97 passed.

Because `_relay_refs.py` is now in `IMPORTER_FILES`, the same test also checks the new module's own imports: stdlib, psycopg and bundled modules only.

## OPEN

1. **Pre-existing, not in this lane:** `services/api/config_infra.py` is 501 LOC on `origin/ci`. Whole-repo `lint-guardrails.sh` (CI mode) reports it. `--staged` only blocks it if a commit stages that file.
2. **Still open from t3:** OPEN-2 (runbook wording), OPEN-3 (coverage limit to state in the spec) and OPEN-4 (spec §Tasks T-3 and §Design bookkeeping) are unchanged. §Design could add that the refs code lives in `scripts/data/_relay_refs.py`, which is bundled with the importer.
3. **Shared worktree:** the EKS test image was built from this worktree, so it included other lanes' uncommitted edits at that moment. The 4 relay test files passed regardless.
