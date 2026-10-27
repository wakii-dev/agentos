# pack-sync-after-deploy — Stage 1 done (T-1, T-2, T-3)

> Spec: `docs/specs/pack-sync-after-deploy.html` (§Design "Autonomous Decisions" AD-1…AD-10, §Tasks T-1/T-2/T-3 = ✅ code + PG test, E2E = T-6).
> Not committed, not pushed, not deployed. R-6 / T-4 / T-5 not built (đợt 2).

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/pack_sync.py` (new, 449 LOC) | fingerprint, manifest, plan, dependencies, one pass (`run`), advisory lock, `start_background`, `record_manual_install` (R-8) |
| `services/runtime/workforce_seed/pack_sync_db.py` (new, 103 LOC) | `pack_sync_state` read/upsert, audit via `store.audit`, metric, "published?" checks (split for §6.2) |
| `services/runtime/workforce_seed/packs/sync/manifest.json` (new, data) | ordered `libraries` (40) / `workers` (14) / `excluded` (2 demo) |
| `services/runtime/migrations/pack_sync_state.py` (new) | idempotent `CREATE TABLE IF NOT EXISTS pack_sync_state` |
| `services/runtime/migrations/__init__.py` | import + `_apply_pack_sync_state_postgres(conn)` right after `pack_tables` (500/500 LOC: the pack_tables comment moved inline) |
| `services/runtime/factory_metrics.py` | `PACK_SYNC` = `agentos_pack_sync_total{pack,outcome}` + `record_pack_sync` |
| `services/api/config_flags_extra.py` | `PACK_SYNC_MODES`, `pack_sync_mode()`, `pack_sync_maintainer()` |
| `services/api/_app_bootstrap.py` | `start_pack_sync(store, after=None)`; `seed_registries` starts it after the demo seed thread (500/500 LOC) |
| `scripts/seed_worker_pack.py` | `_record_sync_state` after a real install (R-8) |
| `services/tests/test_pack_sync_plan.py` (new, 15 tests) · `services/tests/test_pack_sync_run_pg.py` (new, 14 tests) | |
| `docs/specs/pack-sync-after-deploy.html` | §Design Autonomous Decisions + §Tasks T-1..T-3 status only |

`config_flags.py` NOT touched: it is at its size ceiling 507/507 (AD-3) — config lives in `config_flags_extra.py` (allowlisted) and boot imports it from there.

## Manifest location decision

`services/runtime/workforce_seed/packs/sync/manifest.json` — `available_packs()` globs `packs/*.json` (non-recursive), so a file at `packs/sync-manifest.json` would be discovered as a pack. A subfolder follows the `packs/trials/` precedent. Test `test_the_manifest_is_not_discovered_as_a_pack`.
Order: libraries = runbook S-1a LIBS (39) + `library-atlassian-aegis` last; workers = runbook S-1b WORKERS (W1 first); excluded = `hr-leave-request`, `device-sample`.

## Contracts (functions + shapes)

```python
# services/runtime/workforce_seed/pack_sync.py
MODES = ("off", "auto", "approve"); LOCK_NAME = "agentos-pack-sync"
MANIFEST_PATH = .../packs/sync/manifest.json; NO_MAINTAINER = "AGENTOS_PACK_SYNC_MAINTAINER chưa đặt"
fingerprint(pack_id, *, pack_dir=None) -> str               # sha256 hex
fingerprint_document(document: dict) -> str
read_pack(pack_id, *, pack_dir=None) -> dict                # raises PackSyncError
load_manifest(path=None) -> {"libraries": [...], "workers": [...], "excluded": [...]}
manifest_problems(manifest, shipped: tuple[str, ...]) -> list[str]   # [] = complete
plan(manifest, state: {pack_id: row}, *, pack_dir=None) -> list[PlanItem]
#   PlanItem(pack_id, kind "library"|"worker", fingerprint, action "skip"|"recheck"|"sync", document, error)
skill_refs(document) -> set[(skill_id, version)]; providers(items) -> {skill_id: library pack_id}
dependencies(document, providers) -> list[library pack_id]
run(store, *, mode, maintainer_sub, manifest_path=None, pack_dir=None, trial=None) -> list[dict]
#   [{"pack_id", "kind", "status": synced|pending_publish|waiting_library|failed|skipped,
#     "fingerprint", "detail"}]   ;  [] when mode off or the lock is held elsewhere
start_background(store, *, mode, maintainer_sub, after: Thread | None = None) -> Thread  # daemon "pack-sync"
record_manual_install(store, document, *, actor) -> status   # R-8
# trial(store, document, maintainer_sub) default = skills.contract_trial.trial_library_pack on tools.mcp_mock

# services/api/config_flags_extra.py
pack_sync_mode() -> "off"|"auto"|"approve"   # AGENTOS_PACK_SYNC_MODE, default off, other value ⇒ ValueError
pack_sync_maintainer() -> str                # AGENTOS_PACK_SYNC_MAINTAINER, "" when unset
# services/api/_app_bootstrap.py
start_pack_sync(store, after=None) -> Thread | None   # None when off / invalid mode (logged ERROR)
```

Table `pack_sync_state(pack_id TEXT PK, fingerprint TEXT NOT NULL, status TEXT NOT NULL CHECK IN (synced, pending_publish, waiting_library, failed), detail TEXT, actor TEXT, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())` — no tenant_id/RLS (platform-wide).
Audit (`audit_events` via `store.audit`): `pack.synced` / `pack.pending_publish` / `pack.waiting_library` / `pack.failed`, actor = maintainer (library) · `system` (worker) · CLI `--maintainer-sub`/`--owner-sub`/`manual`; payload `{pack_id, fingerprint, status, detail}`.
Metric: `agentos_pack_sync_total{pack, outcome}` outcome ∈ synced, pending_publish, waiting_library, failed, skipped.

## Status / fingerprint rules

- Fingerprint = sha256 over: canonical pack JSON (sort_keys, `(",", ":")`) + canonical JSON of `pack_tools.CONTRACT_DIR/<server>.json` for every server the pack uses (worker `mcp_servers[].server_key`, library `skills[].mcp_server`) + the trial case of each library entry (`packs/trials`, `contract_trial_cases.case_for`). Pack tables are inline in the pack. No version number involved.
- Plan: stored fingerprint == current AND `synced` ⇒ `skip`; `pending_publish` same fingerprint ⇒ `recheck` (only "published meanwhile?" → `synced`); anything else ⇒ `sync`.
- Library `sync`: install(owner_sub=M) → trial → (`auto`) publish(maintainer_sub=M); then from DB: all wanted definitions published ⇒ `synced`; else `auto` ⇒ `failed` ("phát hành chưa hoàn tất"), `approve` ⇒ `pending_publish`.
- Worker `sync`: a dependency library `failed` this pass ⇒ `waiting_library` ("thư viện lỗi — …"); a `skill_ref` not published in one of its tenants ⇒ `waiting_library` ("chờ thư viện phát hành — …"); else `seed_worker_pack` ⇒ `synced` (detail counts workflows kept `tested` by the owner-credential gate).
- Any exception in one pack ⇒ that pack `failed` with `Type: message`; the pass continues.
- Mode `auto`/`approve` without maintainer ⇒ nothing installed, every pack `failed` NO_MAINTAINER, log ERROR.
- State row + audit written when an install was attempted or (fingerprint, status, detail) changed.
- CLI (R-8): real install ⇒ worker `synced`; library `synced` iff all wanted definitions published, else `pending_publish`; `--dry-run` and `--tenant` record nothing; a record failure warns, exit 0.

## Test commands + counts (real output)

```
source tmp/test-env.sh
.venv/bin/python -m pytest -n 0 -q -p no:cacheprovider services/tests/test_pack_sync_plan.py   # 15 passed in 13.68s
.venv/bin/python -m pytest -n 0 -q -p no:cacheprovider services/tests/test_pack_sync_run_pg.py # 14 passed in 17.09s
# exit gate (new + required + tests of changed files):
.venv/bin/python -m pytest -n 0 -q -p no:cacheprovider services/tests/test_pack_sync_plan.py \
  services/tests/test_pack_sync_run_pg.py services/tests/test_workforce_seed_pack.py \
  services/tests/test_demo_pack_boot_seed.py services/tests/test_seed_worker_pack_cli.py \
  services/tests/test_migration_registry_split.py services/tests/test_migration_apply_once.py \
  services/tests/test_migration_advisory_lock.py services/tests/test_dwf_wire_handoff_metrics.py \
  services/tests/test_kb_governance_boot_wiring.py services/tests/test_ext_t13_c_vendor_seed.py \
  services/tests/test_config_import_order.py services/tests/test_dwf_debt_library_cli.py \
  services/tests/test_dwf_pack_from_template.py
# → 203 passed, 1 skipped in 65.04s
```

- Mutation check: lock check disabled ⇒ `test_a_held_lock_skips_the_pass` + `test_two_concurrent_passes_install_once` FAIL (then restored).
- Pre-existing red, NOT from this branch: `test_config_sot_p5_clean.py::test_no_raw_os_environ_outside_config_home` and `test_sot_guard.py::test_no_raw_os_environ_outside_config_home` fail on clean HEAD c8b66475 too (worktree run: 2 failed) — offenders `services/runtime/ai/eval/kb_faq_golden_{run,build}.py`. Ledger entry for the orchestrator (techdebt is not mine to edit).
- `ruff check` on every changed .py: All checks passed. `lint-guardrails.sh --staged` (scratch index, real index untouched): PASSED WITH WARNINGS (5 warnings, all pre-existing `except Exception` lines in `_app_bootstrap.py`). `secret-scan.sh --staged`: CLEAN.
- `wc -l`: pack_sync 449 · pack_sync_db 103 · migration 52 · migrations/__init__ 500 · factory_metrics 104 · _app_bootstrap 500 · config_flags_extra 493 · seed_worker_pack.py 198 · tests 245 / 302 — all within §6.2.

## Autonomous decisions

AD-1…AD-10 in the spec §Design (manifest location; fingerprint parts; config in `config_flags_extra`; maintainer required for approve too; dependency rule; library status from DB; when state/audit is written + metric outcome `skipped`; lock + wait for demo seed; CLI rules; table without tenant).

## Open items (for the orchestrator / T-6 / T-7)

1. **Owner of existing library rows on CI (important for T-7):** the CI library rows were installed by the runbook maintainer (`$M`). `mark_tested` only accepts the ROW OWNER, and a re-install keeps the existing owner. If `AGENTOS_PACK_SYNC_MAINTAINER` (OQ-1: `svc.pack-sync`) differs from `$M`, an unchanged already-published library still syncs (the trial skips published rows with the same signature), but a CHANGED library (new version) fails loud with the ownership refusal. Either set the maintainer to the subject that owns the CI rows, or move row ownership to `svc.pack-sync` once — decision for B/DevOps.
2. The first `auto` pass on a DB that was seeded by hand has no state rows ⇒ every manifest pack re-runs once (idempotent; minutes). After that only changed packs run.
3. Ledger: the 2 pre-existing `test_no_raw_os_environ_outside_config_home` failures above.
4. T-6 (kind E2E) and T-7 (env.ci/env.uat + runbook) not done (out of this stage).
