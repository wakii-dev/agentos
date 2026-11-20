# prod-data-relay — review pass 1 done (uncommitted)
> Input `docs/_handoff/prod-data-relay-review-1.md` · same worktree + HARD LIMITS · 2026-11-18 · kiro-cli.
> Orchestrator edits kept as-is (one REPEATABLE READ snapshot in export, preflight/mcp-gateway comments, `_run` fake).
> Nothing committed. No cluster/cloud/DB/bucket contact.

## Items → code → test → red proof
"Red proof" = I replaced the fix in the file with the old behaviour, ran the named tests, restored the file, and checked its sha256 was unchanged.

| # | Fix (file:line) | Test | Reverted ⇒ |
|---|---|---|---|
| 1 [P1] | `_relay_bundle.py:484 verify_image` (OK only at the manifest digest, otherwise a FAIL line); `relay_import.py:305 import_images(verify=True)` returns the count of bad images; `run` ORs it into rc | `test_relay_import.py::test_verify_images_fails_unless_every_tag_is_at_the_manifest_digest`, `::test_run_verify_images_returns_rc_1` | 2 failed |
| 2 [P2] | `relay_export.py:99`: `if args.db or args.objects` classifies the DSN and sets `zones["dsn"]` | `test_relay_guard.py::test_export_objects_alone_classifies_and_sets_the_dsn` | 1 failed |
| 3 [P2] | `relay_import.py:98 resolve_parts` (called from `check_zones` and `run`): a part named explicitly but missing from the bundle ⇒ ConfigError, exit 2; no part flag ⇒ the manifest's parts. `_parse` no longer defaults to all | `test_relay_import.py::test_named_part_absent_from_the_bundle_exits_2`, `::test_no_part_flag_defaults_to_the_manifest_parts` | 1 failed |
| 4 [P2] | `_mirror_copy.py:114 assert_local_target` now uses `guard.dsn_hosts` (host + hostaddr) and `guard.is_loopback`. No import cycle: the guard does not import `_mirror_copy`. A parse error is still a MirrorError | `test_relay_guard.py::test_hostaddr_of_a_target_dsn_is_checked` | 1 failed |
| 5 [P2] | `ci_to_eks_mirror.py:89` and `ci_to_eks_objects.py:275 check_zones`, run in every mode: the context's cluster must be nonprod; source DSN, keys DSN and every named endpoint must be nonprod (unknown is refused, loopback takes the context's zone). `refuse_prod` removed from `_mirror_guard.py`. Docstrings of the guard and both tools updated | `test_ci_to_eks_mirror_guards.py::test_mirror_plan_refuses_a_non_nonprod_source_host[prod,unknown]`, `::test_mirror_plan_runs_the_context_check`, `::test_objects_refuses_a_non_nonprod_endpoint_before_anything_connects[plan/apply × prod/unknown]`, `::test_objects_refuses_a_non_nonprod_keys_dsn`, `::test_objects_plan_runs_the_context_check` | unknown accepted again: mirror 1 failed, objects 2 failed (the prod cases still pass, as expected); context check removed: mirror 1 failed, objects 1 failed (see note) |
| 6 [P2] | `relay_import.py check_db` prints `ledger (latest schema_migrations.version): bundle X, target Y`; `relay_export.py plan_db` prints `source ledger (latest schema_migrations.version) X`. Spec §Design "Autonomous Decisions": R-6 "list equal" is implemented as "latest version equal", with the reason | `test_relay_import.py::test_plan_prints_the_ledger_of_bundle_and_target` | (output only) |
| 7 [P2] | Runbook §7/§12: `"$HOME/relay-venv/…"` everywhere (5 occurrences); `grep '"~/\|~/relay-venv'` returns 0 lines | — | — |
| 8 [P3] | Runbook §7: `sha256sum -c --quiet SHA256SUMS` runs before the venv is built. §12.1: `--target-bucket $AGENTOS_S3_BUCKET`, with why the bucket names are equal (refs in the rows name the source bucket). The export reads the dev EKS clone of CI (`eks-agentos-dev`), and prod must be deployed with the IMAGE_TAG whose ledger `--plan` printed | — | — |
| 9 [P3] | `relay_import.py:207 verify_db`: a target next value below the manifest's, or a sequence missing on the target, is a mismatch | `test_relay_import.py::test_verify_fails_when_a_sequence_is_behind_the_manifest` | 1 failed |
| 10 [P3] | `_relay_bundle.py:170 bundle_path` (uses `_safe_rel`) + `check_manifest_paths`, called in `run` before any write; every join of `t["file"]`, `it["file"]` and `im["layout"]` goes through `bundle_path` | `test_relay_import.py::test_manifest_path_outside_the_bundle_is_refused[db,objects,images]` | 3 failed |
| 11 [P3] | `docs/techdebt/TECHDEBT.md` TD-2342: only that row changed (`git diff --stat`: 1+/1−); it now points to `mirror_config.DEFAULT_IMAGES` / `--image-list` | — | — |

**Note on item 5.** In the first proof run, removing the context check from the objects tool did not turn its test red. The keys DSN is loopback, so it inherits the "unknown" zone and raised a similar message. I tightened both context tests to assert the exact `context eks-agentos-dev (cluster …) is …` text and re-ran the revert: both now fail (1 failed each).

## Gate outputs
```
ruff check scripts/data services/tests/test_relay_*.py services/tests/test_ci_to_eks_mirror*.py services/tests/test_deploy_prod_plan.py
All checks passed!
pytest -q -p no:cacheprovider --noconftest services/tests/test_relay_*.py services/tests/test_ci_to_eks_mirror_guards.py
90 passed in 2.44s
pytest … services/tests/test_deploy_prod_plan.py -n0      27 passed (some runs: 1 failed, see below)
pytest --collect-only test_ci_to_eks_mirror.py test_ci_to_eks_mirror_relay.py   16 tests collected
scripts/secret-scan.sh <changed files>                    BLOCK=0 WARN=0 INFO=1 CLEAN
```
- **Flaky deploy test.** `test_deploy_prod_plan.py::test_apply_runs_the_steps_in_order_with_ownership` is the same flake reported in the first handoff. It failed 7/12 on a clean HEAD copy. This pass does not touch `scripts/deploy` or that test.
- **File sizes.** `_relay_bundle.py` is 491 lines (budget 500), `relay_import.py` 440, `relay_export.py` 357, `test_relay_import.py` 396.

## PG tests (orchestrator reruns on EKS)
- `test_ci_to_eks_mirror_relay.py` should still pass by design:
  - `_import` passes `--db`, which the bundle carries.
  - `verify_db` now also compares sequence next values against the manifest. After the import and the test's `nextval` calls, the target sequences are at or above it.
- `test_ci_to_eks_mirror.py` should also still pass:
  - The mirror now runs the context check in every mode. `_run` already fakes `resolve_cluster` as nonprod.
  - The test DSN is `127.0.0.1` in the EKS Job (`scripts/test-eks/incluster-entrypoint.sh:16`), so loopback via the dev context classifies as nonprod.
  - `test_remote_target_is_refused_before_connecting` still reaches `Links`, so it still gets "refusing a remote target".

## Open questions
- **OQ-1.** The mirror tools now require CI hosts reached over VPN to be listed in `AGENTOS_ZONE_NONPROD_HOSTS`, because unknown hosts are refused. Operators who run the CI→dev mirror against a VPN host must set that variable. Should the dev-env-eks runbook mention this? That doc is outside FILES.
- **OQ-2.** The importer does not compare `--target-bucket` with the manifest bucket. The runbook says the two must be equal. Should a difference be refused?
