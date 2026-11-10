# ams-log-trace-worker — Execution Prompt
> Plan: docs/specs/ams-log-trace-worker.html (approved 2026-11-05, rev 2.1) · Issue #1846 · Branch feat/1846-ams-log-trace-worker

## TASK
Build the AgentOS side of digital worker "Truy vết thao tác" (pack `ams-log-trace`): MCP library + mock for
`ict-log-read`, a generic path-template lookup skill, the action catalog + index registry as pack tables,
workflow `wf_ams_log_trace`, goldens. aegis side (T-A1/T-A2) is a separate aegis MR, after this lands.

## WORKING DIR
tmp/wt-1846 (worktree of the AgentOS repo), branch feat/1846-ams-log-trace-worker, cut from origin/ci 760bd0eb.

## CONTEXT
- Packs: services/runtime/workforce_seed/packs/. Libraries `library-*.json`; finished packs `*.json`;
  manifest `packs/sync/manifest.json`. Small example pack: `hr-h4-payroll-data-control.json`.
- MCP tool skill shape: `library-ict-sales.json` (skill_id `mcp_<server>_<tool>`); mock fixtures
  `tools/mcp_mock/fixtures/<server>.json`; mock deploy `infra/eks/mcp-mocks.yaml`.
- Generic table skills: `library-table.json` (table_lookup exact join), `library-reconcile.json`
  (keyed_reconcile), `library-rules.json` (rule_table_decision@1.1.0). Condition ops: operations/_conditions.py.
- Raw research (outside repo): handoff/sr-02-1-fads-2026-11-05/reports/log-index-map.md.
- Local loop: ruff + lint-guardrails; pytest on EKS only at the pre-commit gate (local-overrides.md).

## OWNER DECISIONS
skill_owner_secret (admin binds key on Portal) · aegis extended with client-apikey (AD-8) · one-way
handoff, worker replies itself after shadow (AD-9) · no body strings into AgentOS (AD-10) · v1 = SR-02.1
FADS services, anchor order_code / payment_trans_code · retention per index as data.

## CONSTRAINTS
G0/G4 (no per-case code, reuse canonical paths), P1.2 (one skill = one job), P7 (no internal hosts in
repo — index names OK, hosts never), no commit inside a stage, no edits to W2 pack (MR !302 owns it; T-6
waits for spec ams-sr-02-1-aegis approval).

## STAGES
### Stage 1 (parallel)
| Agent | Tasks | Files |
|---|---|---|
| S1-A | T-2b generic `path_template_lookup` skill | services/runtime/operations/<new>.py, its registration, library-table.json entry, services/tests/test_path_template_lookup.py |
| S1-B | MCP library + mock for `ict-log-read` | library-ict-log.json, tools/mcp_mock/fixtures/ict-log-read.json, infra/eks/mcp-mocks.yaml, packs/sync/manifest.json (libraries), services/tests/test_ict_log_library_defs.py |
- Exit: ruff clean; new tests collected; `python -m json.tool` on every JSON touched.
- Handoff: docs/_handoff/ams-log-trace-worker-stage-1-done.md

### Stage 2
Pack `ams-log-trace.json` (worker, workflow s01–s08, tables: index registry, action catalog seed,
anomaly rules, params), manifest workers entry, catalog validator test. Reads stage-1 handoff.

### Stage 3
Goldens `wf_ams_log_trace.jsonl` (+ _broken) with synthetic PII-clean fixtures; wf_readiness.

### Final
EKS pre-commit gate (test-eks on touched tests) · senior review · secret scan · user test → commit.
