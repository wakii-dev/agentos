# wf-readiness — Senior review (G8), 2026-10-30

> Spec `docs/specs/wf-readiness.html` · branch `feat/hr-12-bhxh-decrease-resigned` · reviewer: senior architect (sub-agent). **Not committed.** Scope = the file list in the review brief only; the HR-12 working set and other-session files were not reviewed. Every claim below was checked by command (G12); nothing is taken from the stage handoffs' narrative.

## Verdict

**0 P0 · 0 P1 open.** Three P2 findings (silent-wrong at a boundary) patched in scope with one test each; `_wf_readiness_layers.py` stays at exactly **500 LOC** (budget). Four P3 left as listed. Offline tests after patch: **292 passed · 1 skipped · 2 failed (pre-existing, same list as baseline) · 18 errors (all `fixture 'pg_store' not found`, not run — no PG on this machine)**. Secret scan over the in-scope files: CLEAN.

## 1. Scope (R-n / T-n) — verified against code

| ID | Deliverable | Status | Evidence (command / file:line) |
|---|---|---|---|
| R-1 | One offline command, exit 0/1/2/3, fixed JSON | ✅ | `scripts/wf_readiness.py:131-157`; `--workflow wf_hr_12` → exit 1; `--workflow nope` → 3; `test_cli_*` (ready → 0 + JSON; not found → 3; malformed export → 4). Exit **4** = AD-5 (invocation/source), documented in module doc + README. |
| R-2 | 8 layers, one evidence each, owner ∈ closed set of 6 | ✅ | `_wf_readiness_report.py:23-34` (`LAYERS`, `OWNERS`, `LAYER_OWNER`); `Gap.__post_init__` raises on any value outside; `test_*_is_missing/unknown` break-one-layer tests for all 8 layers (`_one_layer` helper asserts exactly one layer/owner/status). |
| R-3 | Missing source ⇒ `unknown`, never a guess; every shipped pack runs | ✅ | `Sources` fields default `None`; `test_no_registry_gives_unknown_not_missing_and_exit_2`; `test_every_shipped_workflow_assesses_without_raising` (≥ 60 workflows, exit ∈ {0,1,2}). Patched this review: a provenance value outside `synthetic\|real` is now `unknown` (was `ok`) — F-1. |
| R-4 | `--endpoints <export>` / `--db`, same shape, deterministic | ✅ code · ⚠ PG test not run | One code path: `sources_from_db` → `import_mcp_endpoints.export_registry` → `sources_from_export` (`_wf_readiness_sources.py:154-190`). `test_json_is_deterministic_modulo_generated_at` green; **`test_db_and_endpoints_export_give_the_same_gaps` needs `pg_store` — not run here, must run before commit.** |
| R-5 | Schema fields + fixture `verified_against`; old packs/fixtures still valid | ✅ (Rust codegen stale) | `worker-pack.schema.json` (`WorkerPackTable.provenance/owner`, `$defs.WorkerPackWorkflowInput`, `$defs.WorkerPackDeclaredGap`, `WorkerPackWorkflow.declared_gaps`); all 57 shipped packs + every draft pass `check_schema` (ran `_pack_lint_checks.check_schema` over `packs/*.json` + `drafts/*.json`: 0 invalid); `test_dwf_worker_pack_schema.py` 7 new refusal cases + 1 round-trip; `test_mcp_mock_verified_against.py` (9) + 2 contract-break cases. Python/TS generated clients **regenerated from the bundle and byte-compared: identical** (datamodel-codegen + gen-ts-schemas.mjs, differences = banner blank line only). `rust/schemas.rs` still stale — `cargo-typify` absent on this machine (stage-1 note stands; pre-commit step G will block until `make contracts-gen` runs where cargo-typify exists). |
| R-6 | HR-12 golden: every stage-2 gap with the right layer + owner | ✅ | `test_wf_hr_12_reports_every_known_stage_2_gap` + `..._verified_inside_closes_only_the_endpoint_gap` green; CLI on `wf_hr_12`: 6 missing (5 declared_gaps: structure/builder, skill/agentos, table/data_owner ×2, file/business + `test/e2e_lane`) · 7 unknown · 15 ok · exit 1 — unchanged after the patches. |
| R-7 | Skill `wf-complete` | out of scope (T-7, another agent) | — |
| R-8 | Markdown by owner, Vietnamese, `fix_hint` per gap, stable snapshot | ✅ | `_wf_readiness_report.py:127-154`; `test_cli_md_report_is_vietnamese_grouped_by_owner_then_layer` (owner order, layer order within owner, byte-identical re-render). |
| R-9 | No gold-plating | ✅ | No UI/endpoint/deploy; `mcp_policy`/hub untouched; CLI flags = exactly the spec's (`--workflow --pack --endpoints --db --library --json --md`); no new dependency (imports: stdlib + `yaml` (PyYAML pinned) + repo modules; `services/requirements.txt` diff is the HR-12 `defusedxml` line, not this spec). |
| T-1 | Schema + contract + finish overlay key + tests | ✅ | as R-5; `_pack_from_template_finish.WF_KEYS` += `declared_gaps` (`:64-65`); `test_s1d_finish.py::test_the_overlay_provenance_and_declared_gaps_land_in_the_finished_pack`. |
| T-2 | `import_mcp_endpoints.py --export` read-only | ✅ code · ⚠ PG tests not run | `export_registry` is SELECT-only; `assert_no_url_like` walks dict/list/tuple recursively and names the path, never the value (`:163-174`); `--export` refuses `--apply/--actor` and any second mode (argparse exit 2, tested offline: 5 cases). PG tests `test_export_writes_identity_and_status_only`, `test_export_environment_is_null_when_unset` not run. See F-5 (P3) on the Store door. |
| T-3 | Tool: CLI + sources + 8 layers + report | ✅ | files present, sizes 165/298/500/161 LOC. |
| T-4 | Tests + fixtures | ✅ | `test_wf_readiness.py` 711 LOC (was 684; +3 tests this review), fixtures synthetic (`example.com` hosts, no PII; secret-scan CLEAN). |
| T-5 | HR-12 authoring provenance + 5 declared_gaps, regenerated pack | ✅ | authoring + finished pack both carry `hr_leave_type_codes.provenance=synthetic, owner="HR QHLĐ"` and the same 5 gaps (kinds structure/capability/data/data/file; owners builder/agentos/data_owner/data_owner/business); pinned by `test_s1d_finish.py`. |
| T-6 | README section + CLAUDE.md line | ✅ | README "How far is one workflow…" — exit codes 0/1/2/3/4, 8 layer names and 6 owner names match `_wf_readiness_report.py` verbatim; CLAUDE.md one key-command line. |
| T-7 / T-8 | Skill / close | out of scope for this review | — |

## 2. Boundary shape — both sides read field-by-field

| Boundary | Producer | Consumer | Result (one value traced) |
|---|---|---|---|
| Export JSON ↔ reader | `import_mcp_endpoints.export_registry`: `generated_at, environment (str\|null), endpoints[{server_key, environment, status, base_url_set: bool, cross_env_of: str\|null}], servers[{tenant_id, server_key, transport: str\|null, enabled: bool}], credentials[{tenant_id, server_key}]`, `sort_keys=True` | `_wf_readiness_sources.sources_from_export`: requires the 5 top keys, `endpoints` ⊇ {server_key, environment, status}, `servers` ⊇ {tenant_id, server_key, transport, enabled}, `credentials` ⊇ {tenant_id, server_key}; `base_url_set`/`cross_env_of` read with `.get` (optional); `environment` null → `"ci"` | ✅ Traced `endpoints[0].status="planned"` (fixture `export-planned.json`) → `_endpoint_gaps` evidence `status=planned, base_url_set=False` → `tool/mcp_team/missing mcp_endpoints[jira-confluence,ci]` (test asserts the exact string). Extra producer keys do not break the reader; missing required keys → `SourceError` → exit 4 (tested). |
| Schema `declared_gaps[]` ↔ layers ↔ fixture | `WorkerPackDeclaredGap`: `kind ∈ {capability,structure,data,file,other}` (required), `owner ∈ 6 owners` (required), `text` (required, minLength 1), `ref` (optional), `additionalProperties:false` | `_wf_readiness_layers._DECLARED_KIND_LAYER` covers exactly those 5 kinds (`capability→skill, data→table, file→file, structure→structure, other→structure`); owner validated by `Gap` against the same 6; `ref` optional → `item.get("ref")` wins over the generic hint | ✅ Traced HR-12 `declared_gaps[2]` (`kind=data, owner=data_owner, ref=docs/specs/hr-12-…html`) → `table/data_owner/missing declared_gaps[2]`, `fix_hint` = the ref. Generated `schemas.py` `Kind4`/`Owner` enums = same sets. **Gap closed (F-2/F-3):** a kind outside the map used to vanish silently; an owner outside the set used to traceback — both now exit 4 with the path named. |
| Fixture `verified_against` ↔ sources | `tools/mcp_mock/contract.check_verified_against`: absent/`null` ok; else must be `YYYY-MM-DD` **and** a real calendar date (`2026-13-45`, `30/10/2026`, `""`, `20261030`, `True` refused — tested); `tool_verified_against(tool) → str\|None` | `_wf_readiness_sources.tool_verified_against → (declared: key present, date)`; layer: absent → `unknown`, `null` → `missing`, date → `ok` | ✅ Traced fixture `jira-confluence.json` tool `jira_update_issue` `verified_against` → `ok` (ready pack) / `missing` (null) / `unknown` (absent), parametrised test. **Patched (F-4):** the reader's "raw key when the helper is missing" fallback removed — one rule, the contract's. |
| Gap JSON ↔ tests ↔ README | `Gap{layer, owner, status, step, subject, evidence, fix_hint}`; `summary{by_layer, by_owner, by_status, exit}`; `sources{endpoints: file\|db\|none, environment, env_ci_diffs, env_ci_files, e2e_files}` | `test_json_is_deterministic…` pins the key sets; README lists exit codes 0–4, the 8 layers and 6 owners | ✅ Names identical in all three. `sources.environment/env_ci_files/e2e_files` are additions beyond the spec's example JSON (accepted stage-1 deviation; spec §Design "Output JSON" should be refreshed at T-8). |
| Schema `WorkerPackTable.provenance/owner` ↔ `pack_tables.content_hash` ↔ installer | schema: optional, `provenance` enum, `owner` minLength 1 | `pack_tables.content_hash` hashes only `columns`+`rows` (`:155-158`); `_one_table` ignores unknown keys; install copies the dict | ✅ Adding provenance does not change a shipped table's hash (schema description says so; verified in code). |
| Overlay ↔ finished pack | `_pack_from_template_finish.WF_KEYS` carries `declared_gaps` as-is; tables/inputs pass through | finished `hr-h6-social-insurance.json` = overlay values (test pins both the `--finish` result and the shipped file) | ✅ |

## 3. Findings

| # | Sev | Where | What | Fix |
|---|---|---|---|---|
| F-1 | **P2** | `scripts/_wf_readiness_layers.py::_provenance_gap` (was `:273-277`) | A `provenance` value outside `synthetic\|real` (typo `"reall"`, or any string in a `--pack` file, which never passes the JSON schema) was reported **`ok`** with evidence `provenance=reall` — silent-wrong at the boundary (G0 inv. 4, R-3 "không đoán"). | **Applied.** `real` → ok; `synthetic` → missing; anything else → `unknown` with evidence `provenance='…' không hợp lệ (synthetic\|real)` and a fix_hint. Test `test_table_provenance_outside_the_enum_is_unknown_never_ok` (red when reverted). |
| F-2 | **P2** | `_wf_readiness_layers.py::_declared` (was `:121`) | A `declared_gaps[]` entry whose `kind` is outside the 5-value map matched **no** layer and was silently dropped from the report — an authored gap could disappear. | **Applied.** Unknown kind raises `ValueError` naming `…declared_gaps[i].kind=…`; the CLI maps it to **exit 4** (F-3). Test (parametrised) `test_cli_declared_gap_outside_the_vocabulary_is_4_not_a_traceback[kind]`. |
| F-3 | **P2** | `scripts/wf_readiness.py::main` (`:148-153` now) · `_wf_readiness_layers.Subject.tenants` | (a) A declared gap with an owner outside the closed set made `Gap.__post_init__` raise `ValueError` **uncaught** → Python traceback instead of a documented exit code. (b) `Subject.tenants()` swallowed `PackShapeError` into `[]`, so a pack whose tenant scope cannot be computed produced **no** `mcp_servers`/`mcp_credentials` gaps at all — could read as ready. | **Applied.** `main` wraps `assess` in `except ValueError` → stderr message + `EXIT_USAGE` (4) — `PackShapeError` is a `ValueError`, so (b) now fails loud through the same door; the `try/except` in `tenants()` removed. Module doc + README exit-4 wording cover "pack outside the schema". Test `…[owner]`; the all-shipped-workflows test proves no shipped pack hits it. |
| F-4 | P3 → fixed (trivial, removes a second path) | `scripts/_wf_readiness_sources.py::tool_verified_against` | `try: import helper / except ImportError: read the raw key` — T-1 landed, the fallback was dead code and a second rule for the same field (G4.1.3). | **Applied.** Always the contract helper (`VERIFIED_AGAINST_KEY`), 4 lines shorter. |
| F-5 | P3 (not patched) | `scripts/import_mcp_endpoints.py::_open_store` → `services/runtime/store.Store.__init__` → `migrations.ensure_schema` | `--export` and `wf_readiness --db` are row-read-only (SELECT only, no audit event — asserted by `test_export_writes_identity_and_status_only`), but opening the store runs the idempotent schema apply (DDL) once per process like every other script using this door (`--render-gateway`, `render_external_gateway_values.py`). "Read-only" in the README means no registry row/audit write. | Left: this is the one canonical store door (spec §Design names `_open_store` as the template); a migration-free connection would be a second path and needs an owner decision. Suggest an OQ / tech-debt issue. |
| F-6 | P3 (not patched) | `_wf_readiness_layers.py::check_env` (`:364-368`) | Without a registry, the `AGENTOS_MCP_AEGIS_BASE_URL` unknown gap is emitted once **per server** with a different evidence string, so a workflow calling two servers shows the same subject twice. Deterministic, counted twice in `by_status`. | Leave or collapse to one gap listing the servers (needs ~2 lines; file at budget). |
| F-7 | P3 (not patched) | `_wf_readiness_layers.py::check_test` (`:428`) · `_wf_readiness_sources.e2e_mentions` | Lane evidence is a substring match of the workflow id in e2e files — exactly what the spec says, but an id that is a prefix of another id would false-positive. Checked: no such pair among the 66 shipped ids today. | Note only; a word-boundary regex later if an id prefix ever appears. |
| F-8 | P3 (not patched) | `scripts/wf_readiness.py::main` (`:143-147`) | `--db` with an unreachable PostgreSQL raises `psycopg.OperationalError` (not a `RuntimeError`) → traceback, not exit 4. | Catch `psycopg.Error` in the `build_sources` guard (adds an import to the CLI). |
| F-9 | P3 (doc) | `docs/specs/wf-readiness.html` §Design "Output JSON" / "Export JSON" | Real shapes carry extra keys (`sources.environment/env_ci_files/e2e_files`, `summary.by_status`, `pack_version`, export `cross_env_of`) and exit 4; spec examples are the stage-0 sketch. | Refresh at T-8 together with §Tasks ✅ marks and the Reviewer Log entry for this pass. |

Must-answer questions (G8): symptom-patch / growing special case — **no** (every fix is at the vocabulary/boundary tier, no use-case name in the 4 tool files: `grep -iE "bhxh|inside|hr_|jira"` → 0 hits); drift — **no** file outside the §Tasks list touched by this review; unconfirmed symbol — none (every imported name grep-confirmed; `PackShapeError(ValueError)` confirmed at `pack_v2.py:42`); template/canonical path — pack_lint's `Finding` wrapping, `_open_store`, `validate_fixture`, `loader.published_definition` reused, no second path (F-4 removed one).

Other checks: no `os.getenv`/`os.environ` in the 7 in-scope `.py` files; no bare `except`; `except Exception` only at the pre-existing CLI edge in `import_mcp_endpoints.py:259` (annotated); `read_env_ci_diffs` uses `yaml.safe_load` (comments, quotes, non-string values → `str`), non-mapping → `SourceError` (tested); determinism: `sort_gaps` on (layer order, step, subject, status) after `dict.fromkeys` dedup, `describe()` sorts file names, export `sort_keys=True`; sizes: layers 500/500 · sources 298 · report 161 · cli 165 · contract.py 494/500 · finish 419 · test_wf_readiness 711/800 · test_mcp_mock_contract 796/800 (+2, under budget).

## 4. Tests

Command (no PG on this machine): `.venv/bin/python -m pytest --noconftest -p no:cacheprovider -o addopts="--import-mode=importlib" services/tests/test_wf_readiness.py services/tests/test_mcp_mock_verified_against.py services/tests/test_mcp_mock_contract.py services/tests/test_dwf_worker_pack_schema.py services/tests/test_env_importer.py services/tests/test_s1d_finish.py -q`

| | passed | skipped | failed | errors |
|---|---|---|---|---|
| Before patches | 289 | 1 | 2 | 18 |
| After patches | **292** (+3 new) | 1 | 2 (same two) | 18 (same) |

Pre-existing failures (identical before/after, not caused by this spec — do not fix here): `test_mcp_mock_contract.py::test_schemas_are_byte_identical_between_mock_and_pack[lc-leave-request]` (#1584) · `test_s1d_finish.py::test_an_omitted_last_step_is_dropped_and_nothing_else_moves`.

**Not run — need `pg_store` (run before commit):** `test_wf_readiness.py::test_db_and_endpoints_export_give_the_same_gaps` (R-4 parity) · `test_mcp_mock_contract.py::test_installed_registry_rows_deep_equal_the_mock_descriptors` · `test_env_importer.py` (16): `test_dry_run_shows_the_diff_and_writes_nothing`, `test_apply_writes_all_rows_with_audit_then_reruns_unchanged`, `test_refused_workbook_exits_2_and_writes_nothing` ×9, `test_missing_sheet_or_column`, `test_apply_requires_actor`, `test_render_gateway`, `test_export_writes_identity_and_status_only`, `test_export_environment_is_null_when_unset`.

Also run: `ruff check` on the 4 patched files — clean; `scripts/lint-guardrails.sh` (whole repo) — no line for any in-scope file; `scripts/secret-scan.sh` over the in-scope files + fixtures — `BLOCK=0 WARN=0 INFO=0 CLEAN`; `wf_readiness.py --workflow wf_hr_12` → same 6/7/15, exit 1; `--workflow nope` → 3; `make contracts-check` not runnable (no cargo-typify) — py/ts outputs regenerated to a temp dir and byte-compared to the committed files: identical.

## 5. Files changed by this review

- `scripts/_wf_readiness_layers.py` — F-1 (`_provenance_gap`), F-2 (`_declared`), F-3b (`Subject.tenants`); line-neutral compactions to stay at 500 (`check_table` computes `_referenced_tables` once, `run_layers` comprehension, `__all__`, constants, a walrus in `_step_at_index`) — no behaviour change in those.
- `scripts/wf_readiness.py` — F-3 (`except ValueError` → exit 4 around `assess`), module doc for exit 4.
- `scripts/_wf_readiness_sources.py` — F-4 (`tool_verified_against` via the contract helper only; module doc).
- `services/tests/test_wf_readiness.py` — +3 tests (F-1, F-2, F-3).
- `docs/_handoff/wf-readiness-review-2026-10-30.md` — this file.

Not touched: anything outside the brief's list (incl. `~/.claude/skills/wf-complete/`, `docs/_handoff/wf-hr-12-readiness-2026-10-30.md`, the HR-12 working set). Out-of-scope observation for the orchestrator: the working-tree change to `docs/devops-deployment/ci-factory-config-diffs/*.env.ci.add.yaml` (another session, 00:29) adds an internal host under `*.frt.local` — P7 asks to check that before the HR-12 commit.

---

## Pass 2 — 2026-10-30 (resumed review; append-only)

State at resume (checked by `diff` against snapshots in `tmp/wf-readiness/`): the in-scope files were exactly as pass 1 left them. Pass 2 re-checked the export/DB door against **AD-4** ("tool chỉ đọc; không ghi DB") and **R-4** (`--export` "mới, read-only"). Result: one pass-1 P3 is re-rated and fixed, one new P2 is fixed, and one P3 is fixed.

### Findings (pass 2)

| # | Sev | Where | What | Fix |
|---|---|---|---|---|
| F-5 | **P3 → P2, patched** | `scripts/import_mcp_endpoints.py` `--export` · `_wf_readiness_sources.sources_from_db` | Both opened the DB through `_open_store()` → `Store()` → `migrations.ensure_schema` → **DDL on the target DB** (the CI registry) on first use per process. That contradicts AD-4 + R-4: a readiness read that migrates the registry DB is a write. It is not just a doc nuance. | **Applied.** New `import_mcp_endpoints.read_only_conn()` uses `services.runtime.db_pool.direct_connect` (THE canonical unpooled connect, TD-0274, same kwargs/timeouts, so no second path) and sets `conn.read_only = True` (psycopg 3.3.6 property, checked). It always rolls back and closes. `write_export(path)` (signature: `store` dropped) and `sources_from_db()` both read through it, so `--export` no longer constructs `Store()` at all. A connect failure becomes `RuntimeError("cannot connect to AGENTOS_DB_URL (<ErrorClass>)")`, which names the class and never the DSN/host. Tests: PG `test_env_importer.py::test_export_session_is_read_only_and_never_migrates` (Store() → `pytest.fail`; a `CREATE TABLE` inside the session raises `ReadOnlySqlTransaction`). Offline `test_export_cli_without_a_postgres_url_is_1`. `--render-gateway`/workbook modes keep `_open_store()` unchanged (out of AD-4). |
| F-10 | **P2, patched (new)** | `import_mcp_endpoints.export_registry` credentials query | `SELECT DISTINCT tenant_id, server_key FROM mcp_credentials` counted **revoked** and **expired** rows. `check_env` then reported `mcp_credentials[tenant,server]` = `ok` for a tenant whose only credential is revoked/expired. That is silent-wrong (G0 inv. 4). | **Applied.** `WHERE status = 'active' AND expires_at > NOW()` (the same predicate `mcp_credentials._META_COLS` uses to derive `expired`). Docstring updated. PG test `test_export_lists_only_active_unexpired_credentials` (revoked + expired + active rows → only the active pair). |
| F-8 | P3 → **patched** | `scripts/wf_readiness.py::main` via `read_only_conn` | `--db` against an unreachable PG raised `psycopg.OperationalError` → traceback. | Mapped inside `read_only_conn` to `RuntimeError`, which the CLI already turns into **exit 4** (AD-5). `--export` already printed + exit 1. Offline test `test_cli_db_that_cannot_connect_is_4_and_never_prints_the_dsn`: **red when the mapping is reverted** (checked: 1 failed → restored → 1 passed). |
| F-6, F-7, F-9 | P3 | as pass 1 | unchanged | left (listed). |

Re-checked in pass 2 (no finding): py/ts generated clients regenerated from the bundle → identical to the working tree (datamodel-codegen; `gen-ts-schemas.mjs` run and the committed file restored byte-identical, `cmp` ok). All 57 shipped packs + all drafts pass `check_schema`. Date edge cases for `verified_against` (`"2026-10-30\n"`, `" 2026-10-30"`, `"2026-1-30"`) all refused. No shipped workflow id is a prefix of another (F-7 still theoretical). `grep -iE "bhxh|inside|hr_|jira"` over the 4 tool files → 0. No `os.getenv/os.environ` in the in-scope `.py`. No new dependency (`psycopg[binary]>=3.2` already in `services/requirements.txt`).

### Boundary update
- Export JSON ↔ reader: shape unchanged (`credentials[]` keys identical). Semantics now match the env layer's question ("is there a usable credential").
- `write_export` signature changed `write_export(store, path)` → `write_export(path)`. Both callers were updated: `import_mcp_endpoints.main` and `test_wf_readiness.py::test_db_and_endpoints_export_give_the_same_gaps` (grep: no other caller).

### Tests (pass 2)

Same command as §4.

| | passed | skipped | failed | errors |
|---|---|---|---|---|
| Pass-2 start | 292 | 1 | 2 | 18 |
| Pass-2 end | **294** (+2 offline: exit-4 on unreachable `--db`, `--export` without PG URL → 1) | 1 | 2 (same two pre-existing) | **20** (18 + 2 new PG tests) |

Not run, need `pg_store` (run before commit): the 18 listed in §4, **plus** `test_env_importer.py::test_export_session_is_read_only_and_never_migrates` and `::test_export_lists_only_active_unexpired_credentials`. With PG, also re-run `test_wf_readiness.py::test_db_and_endpoints_export_give_the_same_gaps` (it now goes through `read_only_conn`; the `db` fixture still sets `AGENTOS_DB_URL = pg_store.dsn`).

Other checks: `ruff check` on the 4 files touched → clean. `scripts/lint-guardrails.sh` → no line for them. `scripts/secret-scan.sh` on them → `BLOCK=0 WARN=0 CLEAN`. CLI `--workflow wf_hr_12` → still 6 missing / 7 unknown / 15 ok, exit 1. `--db` with unreachable PG → exit 4, `--export` → exit 1, and neither prints the host.

Sizes: `import_mcp_endpoints.py` 327 · `_wf_readiness_sources.py` 298 · `_wf_readiness_layers.py` **500 (untouched in pass 2)** · `test_wf_readiness.py` 721/800 · `test_env_importer.py` 283/800.

### Files changed in pass 2
- `scripts/import_mcp_endpoints.py`: `read_only_conn()` (new), `write_export(path)`, credentials `WHERE` filter, `--export` no longer opens the store.
- `scripts/_wf_readiness_sources.py`: `sources_from_db` via `read_only_conn` (same LOC).
- `services/tests/test_wf_readiness.py`: `write_export(export)` call; +1 offline test.
- `services/tests/test_env_importer.py`: +3 tests (2 PG, 1 offline).
- `docs/_handoff/wf-readiness-review-2026-10-30.md`: this section.

**Verdict after pass 2: 0 P0 · 0 P1 open.** For the orchestrator: `docs/_handoff/wf-readiness-stage-4-done.md` still quotes pass-1 counts and "1 P3 vá, 5 P3 ghi lại". Now F-5 + F-8 + F-10 are fixed and 3 P3 remain (F-6, F-7, F-9). The PG run before commit has 20 tests, not 18.
