# wf-readiness — Stage 1, agent A (T-1 schema + contract) — DONE (one gate blocked by toolchain)

> Spec: `docs/specs/wf-readiness.html` §Design "Schema pack" + §Tasks T-1 · Orchestrator: `docs/_handoff/wf-readiness.md`
> Branch `feat/hr-12-bhxh-decrease-resigned` · nothing committed · 2026-10-30

## Files changed

| File | Change |
|---|---|
| `contracts/schemas/worker-pack.schema.json` | `WorkerPackTable.provenance/owner`; new `$defs.WorkerPackWorkflowInput` (provenance/owner, open object) pinned as `WorkerPackDefinition.inputs[]`; new `$defs.WorkerPackDeclaredGap` as `WorkerPackWorkflow.declared_gaps[]`. All optional. |
| `contracts/generated/python/schemas.py` | regenerated (datamodel-codegen, pinned version from `scripts/contracts/requirements.txt`, Python 3.12 venv) |
| `contracts/generated/ts/schemas.ts` | regenerated (json-schema-to-typescript via `gen-ts-schemas.mjs`) |
| `contracts/generated/rust/schemas.rs` | **NOT regenerated** — see "Left undone" |
| `scripts/_pack_from_template_finish.py` | `WF_KEYS += "declared_gaps"`; module doc names the three new overlay keys. No other code change (see evidence below). |
| `tools/mcp_mock/contract.py` | `VERIFIED_AGAINST_KEY`, `check_verified_against(tool, where)` (called from `validate_fixture` after `check_fixture_filter`), `tool_verified_against(tool) -> str \| None`; all three exported in `__all__`. |
| `services/tests/test_dwf_worker_pack_schema.py` | +7 invalid cases in `INVALID`, +1 positive test (`test_provenance_fields_and_declared_gaps_validate`, schema **and** generated Python). This is the file the repo already uses for `worker-pack.schema.json` (not `test_workforce_seed_pack.py`, which is DB-centric). |
| `services/tests/test_mcp_mock_contract.py` | +2 refusal lambdas in `test_each_fixture_contract_break_is_caught` (`"30/10/2026"`, `"2026-13-45"`). |
| `services/tests/test_mcp_mock_verified_against.py` | **new** (59 LOC): date ok, null ok, absent ⇒ None, 6 bad values refused (both via `validate_fixture` and the helper), every shipped fixture passes. |

Not in my file list but created: `services/tests/test_mcp_mock_verified_against.py` — reason: `test_mcp_mock_contract.py` was at 794/800 LOC (test budget, no legacy baseline row), so the positive/helper cases could not fit there without a refactor; the two refusal cases that fit went into its existing contract-break table. Orchestrator may fold it elsewhere.

## Exact schema shape added

```json
"WorkerPackTable": { "properties": { "...": "...",
  "provenance": {"type": "string", "enum": ["synthetic", "real"]},
  "owner":      {"type": "string", "minLength": 1}   // "team/role, never a person"
}},
"WorkerPackDefinition": { "additionalProperties": true, "properties": {
  "steps": {"...": "unchanged"},
  "inputs": {"type": "array", "items": {"$ref": "#/$defs/WorkerPackWorkflowInput"}}
}},
"WorkerPackWorkflowInput": { "type": "object", "additionalProperties": true, "properties": {
  "provenance": {"type": "string", "enum": ["synthetic", "real"]},   // "only meaningful for file inputs"
  "owner":      {"type": "string", "minLength": 1}
}},
"WorkerPackWorkflow": { "properties": { "...": "...",
  "declared_gaps": {"type": "array", "items": {"$ref": "#/$defs/WorkerPackDeclaredGap"}}
}},
"WorkerPackDeclaredGap": { "type": "object", "required": ["kind", "owner", "text"],
  "additionalProperties": false, "properties": {
  "kind":  {"type": "string", "enum": ["capability", "structure", "data", "file", "other"]},
  "owner": {"type": "string", "enum": ["agentos", "mcp_team", "data_owner", "business", "devops", "builder"]},
  "text":  {"type": "string", "minLength": 1},
  "ref":   {"type": "string", "minLength": 1}
}}
```

Where the file-input fields live: the schema had **no** input item schema at all — `WorkerPackDefinition` is `additionalProperties: true` and inputs were unpinned ("owned by the definition compiler"). I added `inputs[]` as an *open* object (`additionalProperties: true`, nothing required) carrying only the two new fields, so every existing input attribute (`name, type, label, required, advanced, note, handoff_only, max_length, pattern, values, required_with, x-agentos-*, default`) stays valid. Checked: all 56 packs under `services/runtime/workforce_seed/packs/*.json` still validate (0 errors) against the edited schema.

Fixture key: `tools/<server>.json → tools[i].verified_against: "YYYY-MM-DD" | null` (absent = valid = never verified). Regex + `date.fromisoformat` — `2026-13-45` is refused as "not a calendar date".

## Loader / pack_tables / finish — what needed a change, with evidence

- `services/runtime/workforce_seed/pack_tables.py` — **no change**. `_one_table` validates only `name/version/columns/rows` (never rejects extra keys); `_install` writes explicit columns (`description, columns_json, rows_json, content_hash`) and `content_hash` hashes `{"columns","rows"}` only — so `provenance`/`owner` never reach the DB row and never change the hash (a re-seed with the new keys stays idempotent).
- `services/runtime/workforce_seed/loader.py` — **no change**: tables go through `pack_tables.install_tables` (line 428) only.
- `scripts/_pack_from_template_finish.py` — only `WF_KEYS` needed `declared_gaps` (copied onto the workflow by the generic `wf[key] = deepcopy(value)` branch). `pack.tables` from the overlay is already `deepcopy`-appended with no key whitelist; `_merge_inputs` merges authored input attrs by name with no whitelist — so `provenance`/`owner` on tables and file inputs already pass through. Structural rule (unknown key ⇒ `FinishError`) intact.
- `tools/mcp_mock` — no other place refuses tool keys: `wire_tool` projects a fixed set (name/description/inputSchema/outputSchema/annotations/_meta), `answers.py` reads `fixture_by_argument` by name, nothing enumerates tool keys strictly. `grep -rn fixture_by_argument tools/mcp_mock services/runtime scripts` → only `answers.py:72`, `contract.py`, fixtures.

## Tests (offline: `.venv/bin/python -m pytest --noconftest -p no:cacheprovider -o addopts="--import-mode=importlib"`)

| Files | Result |
|---|---|
| `test_mcp_mock_contract.py` + `test_mcp_mock_verified_against.py` + `test_dwf_worker_pack_schema.py` | **212 passed, 1 failed, 1 error** — fail = pre-existing `test_schemas_are_byte_identical_between_mock_and_pack[lc-leave-request]` (same on baseline); error = `test_installed_registry_rows_deep_equal_the_mock_descriptors` → **not run (needs PG, `pg_store`)** |
| `test_mcp_mock_records.py test_mcp_mock_list_tools.py test_mcp_mock_credentials.py test_ext_t5_vendor_data.py test_dwf_pack_lint.py test_mcp_mock_catalog.py` | **392 passed, 1 error** — `test_ext_t5_vendor_data.py::test_all_seven_profiles_load_into_the_store` → **not run (needs PG, `pg_conn`)** |
| `test_s1d_finish.py test_dwf_pack_from_template.py` (callers of the finish module) | 88 passed, 2 skipped, 3 failed — **all 3 pre-existing**: proven by restoring `HEAD:scripts/_pack_from_template_finish.py` and re-running → identical 3 failures (`test_an_omitted_last_step_is_dropped_and_nothing_else_moves`, `test_builder_is_deterministic_and_matches_snapshot`, `test_generator_code_names_no_use_case` — the HR-12 working tree, not T-1). |

Not run (needs PG): `test_workforce_seed_pack.py` (all `store` tests), the two above.

- `uvx ruff check` on the 5 Python files touched → **All checks passed** (no `ruff` in `.venv`; `uvx` used, same `pyproject.toml` config).
- `bash scripts/lint-guardrails.sh` (whole repo) → exit 0, 0 findings on the touched files. Sizes: `contract.py` 494/500, `_pack_from_template_finish.py` 419/500, `test_mcp_mock_contract.py` 796/800, `test_dwf_worker_pack_schema.py` 358, new test 59.

## Left undone / blocked

1. **`make contracts-check` cannot pass on this machine**: `[contracts/gen] ERROR — cargo-typify not found` — there is no Rust toolchain at all (`cargo`, `rustup`, `~/.cargo` absent; `brew` has no rust). I ran the TS + Python halves of `gen.sh` by hand with the pinned toolchain (`npm ci` + a Python 3.12 venv in `scripts/contracts/`, both gitignored); the committed `openapi.ts` / `openapi_models.py` came out byte-identical, so the generator is deterministic here. **`contracts/generated/rust/schemas.rs` is stale** — a machine with `cargo-typify 0.8.0` + `rustfmt` must run `make contracts-gen` before commit (pre-commit step G will refuse otherwise). The `.venv` under `scripts/contracts/` was first created with the system `python3` (3.10) and rebuilt on `.venv/bin/python` 3.12 — the generated bytes were the same both times.
2. No test for the finish overlay carrying `declared_gaps` / table `provenance` through (`test_s1d_finish.py` is outside T-1's file list); the code path is the generic `WF_KEYS` branch. Stage 2 (T-5 HR-12 authoring) exercises it for real.
3. `tools/mcp_mock/__init__.py` does not re-export `tool_verified_against` (file not in list); import it as `from tools.mcp_mock.contract import tool_verified_against`.
