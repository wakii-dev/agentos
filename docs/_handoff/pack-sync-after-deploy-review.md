# pack-sync-after-deploy — Senior review, Pass 1 (đợt 1: R-1..R-5, R-7, R-8)

> Spec: `docs/specs/pack-sync-after-deploy.html` (Reviewer Log Pass 1 appended; AD-4 / AD-6 amended).
> Scope reviewed: the uncommitted working tree on `feat/pack-sync-after-deploy`. Not committed, not deployed.
> R-6 / T-4 / T-5 deferred (đợt 2) and T-6 (kind E2E) / T-7 (env.ci) not done, so they were not reviewed.

## Findings

| Sev | file:line | Finding | Action |
|---|---|---|---|
| P1 | `services/runtime/workforce_seed/pack_sync.py` `_pass` | In `auto`, a library that is `pending_publish` with the same fingerprint was only re-checked and never published. That state comes from an earlier `approve` pass or a manual `seed_worker_pack.py --owner-sub` (runbook S-1a step 1, which R-8 records as `pending_publish`). The library stayed pending forever and its workers stayed `waiting_library`, which breaks R-2 ("auto: thư viện tới published"). | **Patched:** `auto` turns `recheck` into `sync` (install → trial → publish). Test `test_auto_publishes_a_library_left_pending_by_approve_or_a_manual_install`. |
| P2 | `pack_sync.py` `_pass` (no-maintainer branch) | With the maintainer missing, every manifest pack was written `failed`, including unchanged packs that were already `synced`. The state was false (the content is installed), the pass wrote about 54 `pack.failed` audit rows, and fixing the config forced a full re-run. | **Patched:** an unchanged `synced` pack stays `skipped`; only packs that need work fail with `NO_MAINTAINER`. Test `test_a_missing_maintainer_keeps_an_unchanged_synced_pack_synced`. AD-4 updated. |
| P2 | `pack_sync.py` `_single_runner` | If `pg_advisory_unlock` failed, the code only logged a warning and the pooled connection went back to the pool still holding the session lock. Every later pass, on every replica, would then skip. The comment "closing the session frees it" was wrong because the pool does not close it. | **Patched:** on unlock failure the code calls `conn.close()` (psycopg_pool 3.3.3 discards a closed connection: `_return_connection` sees `UNKNOWN` status). Test `test_a_failed_unlock_closes_the_session_so_the_lock_is_not_leaked`. |
| P2 | `docs/devops-deployment/ci-factory-test-handoff.md` D-3b | The owner check query filtered `visibility='library'`, but library rows have `visibility='ho'` (`skill_library.LIBRARY_VISIBILITY`). The command returned nothing, so the operator could not pick the right maintainer. | **Patched** to `visibility='ho'`. |
| P3 | `pack_sync.fingerprint_document` | The fingerprint covers content only (pack, contracts, trial cases), not the loader code version. A loader change that alters what an unchanged pack installs is not re-applied. This matches R-1 as written. | Noted. Ledger candidate if B wants a code-version component. |
| P3 | `pack_sync._finish` on `recheck`→`synced` | The audit actor is the configured maintainer, not the person who actually published. That person's publish has its own audit in the skill library. | Noted. |
| P3 | `pack_sync._finish` | A pack that keeps failing (for example an immutable-version violation) writes one state and audit row per boot, because `attempted` is true. | Noted (it is loud on purpose). |
| P3 | `services/api/_app_bootstrap.py` `start_pack_sync` | Only catches `ValueError`. Imports are static and the thread start is trivial, so the risk is negligible. The file is at its 500/500 size ceiling. | Noted. |

### Verified, no finding
- **Fingerprint completeness (R-1).** I traced the loader to find every repo file an install or trial reads. Sources: `loader.seed_worker_pack`, `pack_files`, `pack_tools.CONTRACT_DIR` (`_contract_file`, `contract_zone`), `contract_trial.trial` → `contract_trial_cases.case_for` (`packs/trials`), and `pack_tables`.
  - Every one of those files is covered. Pack tables, intent examples and `deployment` are inline in the pack.
  - `packs/authoring` and `packs/drafts` are generator sources; only tests read them.
  - No library entry and no worker step names a server outside `skills[].mcp_server` or `mcp_servers[].server_key` (checked by script over all shipped packs).
  - The worker fingerprint does not need library content: `resolve_step` embeds the spec of the EXACT pinned version, and published versions are immutable.
  - Every shipped pack's `pack_id` equals its file stem.
- **Status transitions.**
  - approve → `pending_publish` → manual `--maintainer-sub` publish → `synced`, through either the R-8 record or the next recheck.
  - `waiting_library` → re-evaluated on every pass → `synced` once published.
  - `failed` → retried on every pass.
  - Unchanged waiting or pending writes nothing.
- **Lock.** A session lock is taken on one pooled connection and unlocked in `finally` on every path, including when the pass raises. The holder runs no other SQL, so it is never left in an aborted transaction. The pool `reset` (`_reset_role`) does not touch advisory locks.
- **Boot.** The thread starts after the demo seed via `after.join()`. Mode `off` does nothing. An invalid mode logs ERROR and the api keeps booting. Any exception from the pass is logged in the thread.
- **Migration.** Idempotent `CREATE TABLE IF NOT EXISTS`. It is registered in `_apply_all`, which `apply` runs once per process on fresh and existing databases alike.
- **Audit.** Goes through `store.audit` into `audit_events`, the one canonical writer.
- **Metric.** `agentos_pack_sync_total{pack,outcome}` uses `_id_label` (registry-id alphabet, else `other`) and a closed outcome enum. That is 54 packs × 5 outcomes, so cardinality is bounded.
- **§6.** Sizes are within budget: pack_sync 463/500, pack_sync_db 103, tests 354 and 245 against 800. Env vars are read only in `config_flags_extra.py`, which is allowlisted. Every broad `except` carries a justification.

### Questions §8.2.5
- (a) Symptom-patching or special cases: none. The fixes sit in the generic pass, keyed on mode and state, with no pack-specific branches.
- (b) Drift not traceable to the spec: none. Every file maps to T-1, T-2, T-3 or T-7. The D-3b runbook text is the T-7 preparation the spec names.
- (c) Uncertain symbols: none. I checked `seed_worker_pack`, `trial_library_pack`, `case_for`, `library_row_id`, `resolve_step` (the published rule matches `_published`), `store._conn` / `_fetchone` / `audit`, `_id_label` / `_enum`, and the psycopg_pool closed-connection path in the installed 3.3.3 source.
- (d) Module canon: yes. The code reuses the runbook's install and trial functions, the store's pooled door, `factory_metrics` label hygiene, the migration registry, and the background thread follows the pattern of `start_demo_pack_seed`.

## Patches (files touched by this review)
- `services/runtime/workforce_seed/pack_sync.py`:
  - auto recheck becomes sync;
  - a new `_skipped` helper, used in both branches;
  - the no-maintainer branch keeps unchanged synced packs skipped;
  - a failed unlock closes the connection.
- `services/tests/test_pack_sync_run_pg.py`: 3 new tests.
- `docs/devops-deployment/ci-factory-test-handoff.md`: D-3b query changed to `visibility='ho'`.
- `docs/specs/pack-sync-after-deploy.html`: AD-4 and AD-6 amended, Reviewer Log Pass 1 appended.

## Tests (real output)

```
source tmp/test-env.sh
.venv/bin/python -m pytest -n 0 -q -p no:cacheprovider services/tests/test_pack_sync_plan.py \
  services/tests/test_pack_sync_run_pg.py services/tests/test_workforce_seed_pack.py \
  services/tests/test_demo_pack_boot_seed.py services/tests/test_seed_worker_pack_cli.py
67 passed in 26.50s
ruff check (all changed .py) → All checks passed!
```

Mutation check: I reverted each fix in turn and ran its new test. Each one failed (3/3: `1 failed` each). The file was then restored and diff-checked as identical.

## Open (unchanged, for orchestrator / B / DevOps)
1. T-7 ownership: `AGENTOS_PACK_SYNC_MAINTAINER` must be the subject that owns the CI library rows, or ownership must move to `svc.pack-sync` once (OQ-1). Without that, a changed library fails loud with the ownership refusal.
2. Pre-existing red on clean `ci` (from stage 1): `test_no_raw_os_environ_outside_config_home` ×2, which belongs in the ledger.
3. T-6 kind E2E is still to do before done.

## Verdict
**Đợt 1 ready for T-6 at the code level:** 0 P0, P1 fixed, 0 actionable P0–P1 left, scope T-1, T-2 and T-3 ✅ (code + PG tests). This is NOT "SẴN SÀNG" for merge until T-6 (kind E2E) and T-7 are done.
