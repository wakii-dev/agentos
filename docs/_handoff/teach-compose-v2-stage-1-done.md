# teach-compose-v2 — Stage 1 done (extract · assemble/validate/governance · compile · scorer · versioning · Portal)

> 2026-10-23 · Agent sections: `-stage-1-{t4,t5,t6,t7,t10,t11}.md` · AD-ORCH-1: T-10/T-11 ran in Stage 1 (they depend only on spec contracts D-6/D-20).

## Exit gate (orchestrator re-ran)
- pytest (PG 5434, private template) `test_process_ir_*.py`, `test_teach_compose_*.py`, `test_transform_run_date_select.py`, `test_guard_surfaces.py` → 332 passed.
- ui-v2 vitest 1228 passed; `make contracts-check` OK.

## Scope
| T | Status | Evidence |
|---|---|---|
| T-4 | ✅ | per-element extraction via gateway, schemas from contracts, 1 repair, consensus k=3, redaction, no nodes/edges (15 tests) |
| T-5 | ✅ | assemble (offsets on redacted text, data-span evidence dropped), validate, governance B/C/F/G, business checks (57 tests) |
| T-6 | ✅ | compile_rules + compile_dag via op_to_skill, pending nodes, deterministic; 47/47 phrasings execute after orchestrator fix |
| T-7 | ✅ | runner `--protocol v2 --repeat --run-date`, scorer draft/executable-strict, group D, report `--mean`; v1 MEAS5 re-scores 0.6957/0.6818 |
| T-10 | ✅ | `teach.compose_v2` flag (admin UI auto), `compose_version` stamp, all v1 doors guarded (32 tests) |
| T-11 | ✅ | Portal pending nodes, dry-run counts, activation gate on pending, guides VN/EN (1228 vitest) |

## Orchestrator fixes
- `operations/transform.py` derive: `col` dict alias over the `_cell` row map (same binding as `row_mask`/`derive_column`) — unblocks T-6's 12 derive cases; test `test_derive_addresses_spaced_headers_through_col_alias` red when reverted.
- api/worker Dockerfiles copy `contracts/schemas` (T-4/T-5 load schemas at runtime).

## Carry into Stage 2 (T-8, T-9)
- T-8: entry `process_ir.compose.propose_v2` (D-20) persists the draft itself (t10); calls `assemble.prepare_ir(...)` with dry-run `frames`; stamps `_param_clock` in dry-run; attaches `dry_run: {result}` + node fields `rows_before`/`rows_after`/`dry_run_status`; pending nodes in `current_graph.nodes` with id = IR element id (t11); channels registry for notify phrases (t5: `services/notifications/channels.py`).
- Files at LOC ceiling: routes_teams.py, routes_teams_propose.py, chat_worker_tools.py (500), teachApi.ts (500) — split before adding.
- Debt candidates: v1 redaction import in extract (t4 D1); duplicated SCHEMA_DIR in prompts/validate.
- T-13: chat rate limit 120/user/hour — run sets sequentially or raise it for the lane user (local data only).
