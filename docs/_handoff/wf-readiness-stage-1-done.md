# wf-readiness — Stage 1 done (orchestrator aggregate, 2026-10-30)

> Spec `docs/specs/wf-readiness.html` · Issue #1583 · Not committed. Per-agent detail: `wf-readiness-stage-1a-done.md` (T-1), `-1b-done.md` (T-2), `-1c-done.md` (T-3).

## Verified by command (orchestrator, not agent narrative)

| Gate | Result |
|---|---|
| Offline pytest `test_dwf_worker_pack_schema.py test_mcp_mock_verified_against.py test_mcp_mock_contract.py` | 212 pass · 1 fail pre-existing (`[lc-leave-request]`, issue #1584) · 1 error needs PG |
| Offline pytest `test_env_importer.py` | 6 pass · 16 errors all `fixture 'pg_store' not found` (not run, needs PG) |
| `uvx ruff check` on every touched/new .py | clean |
| `make contracts-check` | **FAIL — `cargo-typify not found`** (no Rust toolchain on this machine). `contracts/generated/python/schemas.py` + `ts/schemas.ts` regenerated; `rust/schemas.rs` STALE → run `make contracts-gen` on a machine with cargo-typify 0.8.0 before commit (pre-commit step G blocks otherwise) |
| `wf_readiness.py --workflow wf_hr_12 --json` | exit 1 · 23 checks: 1 missing (`test/e2e_lane`), 7 unknown (no registry: endpoint/servers/credentials/aegis key, fixture `verified_against`), 15 ok |
| same with scratchpad export `inside/ci=planned` | tool gap `mcp_endpoints[inside,ci]` = missing |
| `--workflow nope` | exit 3 |
| loop over all shipped packs (66 workflows) | no traceback (agent C ran; orchestrator re-ran wf_hr_12 only) |
| Business names in tool | `grep bhxh|inside|hr_` over the 4 files → none |

## Contracts settled (for stage 2)
- Schema: `WorkerPackTable.provenance` (`synthetic|real`), `.owner`; `$defs.WorkerPackWorkflowInput` (`provenance`/`owner`, file inputs only); `WorkerPackWorkflow.declared_gaps[]` = `{kind: capability|structure|data|file|other, owner: agentos|mcp_team|data_owner|business|devops|builder, text, ref?}`. Overlay: `_pack_from_template_finish.WF_KEYS` += `declared_gaps`; tables/inputs already pass through.
- Fixture: tool `verified_against` `YYYY-MM-DD|null`; `tools.mcp_mock.contract.tool_verified_against(tool)`.
- Export: `scripts/import_mcp_endpoints.py --export PATH.json` → `{credentials[{server_key,tenant_id}], endpoints[{base_url_set,cross_env_of,environment,server_key,status}], environment, generated_at, servers[{enabled,server_key,tenant_id,transport}]}` (sort_keys). Guard: any `://` in output raises `ExportUnsafe`.
- Tool: `scripts/wf_readiness.py` (161) + `_wf_readiness_sources.py` (297) + `_wf_readiness_layers.py` (500 = budget) + `_wf_readiness_report.py` (161). Exit 0/1/2/3, **4 = invocation/source error** (fail loud; addition to spec). Gap JSON: `{layer, owner, status, step, subject, evidence, fix_hint}`; `summary.by_layer/by_owner/by_status/exit`; `sources`. Deviations (agent C, accepted): `mcp_credentials` reported in layer `env` (per spec table); `declared_gaps.kind=other` → layer `structure`; non-compiling definition → one `skill` gap and the other layers still run; env key must be present in every `*.env.ci.add.yaml`.

## Not ours (do not touch, do not revert)
Modified before this spec started (mtime 15:53–16:01, another session): `docs/techdebt/TECHDEBT.md`, `services/runtime/operations/{detect,_detect_partition}.py`, `services/runtime/specs/schemas/operation_kinds.schema.json`, plus the HR-12 working set listed in `wf-readiness.md`.

## Open for stage 2
- `_wf_readiness_layers.py` is exactly at the 500-LOC budget: T-4 fixes must not grow it — move helpers to `_wf_readiness_sources.py` if needed.
- `test_s1d_finish.py` has no case for the `declared_gaps` overlay key (file outside stage-1 list) → add in T-5's verification or T-4.
- `--db` path untested (no PG).
