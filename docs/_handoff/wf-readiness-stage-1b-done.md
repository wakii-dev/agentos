# wf-readiness — Stage 1, agent B (T-2 `--export`) — done 2026-10-30

> Spec: `docs/specs/wf-readiness.html` §Design "Data model / API changes → Export JSON", AD-2 · Issue #1583 · Branch `feat/hr-12-bhxh-decrease-resigned` · NOT committed.

## Files changed
| File | Change | LOC after |
|---|---|---|
| `scripts/import_mcp_endpoints.py` | new flag `--export PATH.json` (read-only, one connection/transaction, no audit event); helpers `ExportUnsafe`, `assert_no_url_like`, `_platform_environment`, `export_registry`, `write_export`; `main` exclusivity (exactly one of workbook / `--render-gateway` / `--export`; `--export` refuses `--apply`/`--actor`) | 293 (budget 500 — no new module needed; not in `scripts/.code-health-size-baseline.tsv`) |
| `services/tests/test_env_importer.py` | +6 test functions (10 cases) in the existing `_load()` / `db` (`pg_store`) style | 243 (budget 800) |

Nothing else touched (schema/contract and `scripts/wf_readiness*.py` belong to agents A/C).

## Final JSON contract (`--export`)
```json
{
  "credentials": [ {"server_key": "<str>", "tenant_id": "<str>"} ],
  "endpoints":   [ {"base_url_set": <bool>, "cross_env_of": "<str>|null", "environment": "ci|uat|prod",
                    "server_key": "<str>", "status": "planned|ready|verified"} ],
  "environment": "ci|uat|prod|null",
  "generated_at": "<ISO 8601 UTC, e.g. 2026-10-30T08:12:33.123456+00:00>",
  "servers":     [ {"enabled": <bool>, "server_key": "<str>", "tenant_id": "<str>", "transport": "<str>|null"} ]
}
```
- Written with `json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n"` (keys appear alphabetically as above; byte-stable apart from `generated_at`).
- `endpoints` sorted by `(server_key, environment)`; `servers` by `(tenant_id, server_key)`; `credentials` DISTINCT `(tenant_id, server_key)` sorted. Row order = `ORDER BY` in SQL + Python sort (deterministic).
- `environment` = `services.api.config_integrations.get_platform_environment()`; its `ValueError` (unset/unknown `AGENTOS_PLATFORM_ENVIRONMENT`) is caught ⇒ `null`. No raw env read in the script.
- Sources: `mcp_endpoints.list_endpoints(conn)` (only `server_key`, `environment`, `status`, `bool(base_url)`, `cross_env_of` are copied), `SELECT tenant_id, server_key, transport, enabled FROM mcp_servers`, `SELECT DISTINCT tenant_id, server_key FROM mcp_credentials` (every status — the export is a registry snapshot, not a readiness verdict; `wf_readiness.py` decides).
- AD-2 / P7: never writes `base_url`, `allowed_hosts`, headers, tokens, `vault_ref`, `notes`, `test_account`. Deterministic backstop `assert_no_url_like(doc)` walks every string in the document; any `://` ⇒ `ExportUnsafe` naming the JSON path (never the value) ⇒ CLI exits non-zero, no file written.
- CLI exit codes unchanged: 0 ok · 1 store cannot open · 2 argparse error.

## Functions added (`scripts/import_mcp_endpoints.py`)
- `class ExportUnsafe(ValueError)`
- `assert_no_url_like(value, path="$") -> None`
- `_platform_environment() -> str | None`
- `export_registry(conn) -> dict`
- `write_export(store, path: Path) -> dict`

## Tests (`services/tests/test_env_importer.py`)
Command: `.venv/bin/python -m pytest --noconftest -p no:cacheprovider -o addopts="--import-mode=importlib" services/tests/test_env_importer.py -q` → **6 passed, 16 errors** (every error = `fixture 'pg_store' not found`, no PG on this machine; nothing mocked, nothing skipped).

Ran (offline, PASSED):
- `test_export_guard_refuses_url_like_strings` — `://` guard raises `ExportUnsafe` with the path, message does not contain the value
- `test_export_is_exclusive_and_read_only[argv0..3]` — `--export`+`--render-gateway`, `--export`+`--apply`, `--export`+`--actor`, no mode ⇒ argparse exit 2
- `test_export_exclusive_with_workbook` — workbook + `--export` ⇒ exit 2

Not run — need PG (`pg_store`):
- NEW `test_export_writes_identity_and_status_only` — seeds 3 endpoint rows via `--apply`, one `mcp_servers` row (with a URL that must not leak, `transport='aegis'`) and two `mcp_credentials` rows; asserts exact `endpoints`/`servers`/`credentials` lists, `environment == "ci"`, file contains no `://`/host/`vault-ref`, output byte-equals the canonical dump, audit count unchanged (read-only)
- NEW `test_export_environment_is_null_when_unset`
- pre-existing: `test_dry_run_shows_the_diff_and_writes_nothing`, `test_apply_writes_all_rows_with_audit_then_reruns_unchanged`, `test_refused_workbook_exits_2_and_writes_nothing[×9]`, `test_missing_sheet_or_column`, `test_apply_requires_actor`, `test_render_gateway`

Run before commit (stage 4) with: `AGENTOPS_TEST_PG_URL=… .venv/bin/python -m pytest services/tests/test_env_importer.py -ra`.

## Gates
- `uvx ruff check scripts/import_mcp_endpoints.py services/tests/test_env_importer.py` → All checks passed (`.venv` has no ruff; `uvx ruff` 0.17.3 used).
- `.venv/bin/python scripts/import_mcp_endpoints.py --help` shows `--export PATH.json`.
- `bash scripts/lint-guardrails.sh` (whole repo): no line for either file.
- Freshness: no new dependency (stdlib `json`/`datetime`/`argparse` only) — nothing to verify; Context7 unavailable ⇒ n/a.

## Autonomous decisions (for spec §Design)
1. `credentials` includes rows of every status (active/expired/revoked) — identity snapshot only; readiness logic lives in `wf_readiness.py`. Change to `WHERE status='active'` if the tool needs "usable credential" semantics (one-line change in `export_registry`).
2. `cross_env_of` added to each endpoint row (task contract) so the tool can explain a `base_url_set=false` CI row that borrows UAT.
3. Export stays inside `import_mcp_endpoints.py` (293/500 LOC) rather than a new `scripts/_mcp_endpoints_export.py`.
