# ams-log-trace-multi-chain — Execution Prompt
> Plan: docs/specs/ams-log-trace-multi-chain.html (approved by B 2026-11-12) · issue #2034 · Stages: 4 · Deliverables: T-0..T-13

## TASK
Make the log-trace worker multi-chain (one aegis Log Center API per chain, keys separated per chain, one
workflow driven by `log_index_registry`) and selective (window from order creation, profile → time slices
→ tiered fetch A/B, no partial results, budgets as data, journal by session).

## WORKING DIR
`agentos/tmp/wt-2034`, branch `feat/2034-ams-log-trace-multi-chain` (from origin/ci). aegis repo
(`mcp-hub-aegis/aegis`) only in stage 4, after AgentOS (AD-9).

## CONTEXT
- Pack `services/runtime/workforce_seed/packs/ams-log-trace.json` (wf 1.10.x, bản 2.14), library skills
  `library-ict-log.json` (one MCP tool = one skill, op `fetch` source `mcp`, server/tool literal).
- `for_each` exists (`services/runtime/step_for_each.py`); only `arguments` vary per item today.
- Precedent for run-time target + allowlist: `workflow_call.target_workflow` + `allowed_targets`
  (`operation_kinds.schema.json` params_workflow_call, `activities/handoff.py`).
- No EKS on this machine: local checks = `ruff check`, `scripts/lint-guardrails.sh`, pure pytest with
  `--noconftest`, offline golden. PG pytest / deploy / E2E = "Chưa kiểm — tạm miễn G13 (local-overrides)",
  verified after merge on ci-agentos (user's chosen flow).

## OWNER DECISIONS
OQ-1..OQ-9 resolved in spec §Open Questions (2026-11-12). OQ-2 (keys LC/VAC) waits on ITBU/DevOps LC:
LC/VAC run on mocks until then.

## CONSTRAINTS
G0, G4 (read module + callers + one example first; no gold-plating), P1.2 (no per-case code), P5 n/a,
P7 (no internal hosts in repo). No commit inside a stage. Commit only after user tests and confirms.

## STAGES (DAG)

### Stage 1 (parallel)
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| A engine | T-1 (+ T-0 check: `for_each.over` on a filtered table ref) | `services/runtime/specs/schemas/operation_kinds.schema.json`, `services/runtime/ai/mcp_step.py`, `services/runtime/activities/mcp_call.py`, `services/runtime/tools/mcp_gate.py`, `services/runtime/tools/mcp_credentials_resolve.py`, `services/runtime/tools/mcp_credentials.py`, new `services/tests/test_mcp_bound_target.py` | `workflow_call` + `allowed_targets` |
| B slices | T-9 op `plan_time_slices` (schema entry handed to orchestrator, NOT written by B) | new `services/runtime/operations/plan_time_slices.py`, `services/runtime/operations/__init__.py`, `services/runtime/skill_types/__init__.py`, `services/runtime/ai/intake_mapper.py`, `services/tests/test_op_family.py`, new `services/tests/test_plan_time_slices.py` | `operations/path_template_lookup.py` |
| C mocks | T-4 fixtures + mock deployments for new servers/tools | `tools/mcp_mock/fixtures/{ict-log-read,ict-log-errors,lc-log-read,lc-log-errors,vac-log-read,vac-log-errors}.json`, `infra/eks/mcp-mocks.yaml` | `tools/mcp_mock/fixtures/ict-log-read.json` |
- Exit gate: ruff clean on touched py; `pytest --noconftest` of new + neighbouring tests green;
  orchestrator inserts B's schema entry and reruns A's + B's tests.
- Handoff: `docs/_handoff/ams-log-trace-multi-chain-stage-1-done.md`

### Stage 2: workflow 2.0.0 (T-2, T-3 data, T-11, T-12) — one agent (one pack file)
Reads stage-1 handoff. Files: `ams-log-trace.json`, `library-ict-log.json` (+ new library pack for bound
log skills if needed), `packs/sync/manifest.json`, golden fixtures `services/tests/fixtures/workflow_golden/wf_ams_log_trace*.jsonl`,
`services/tests/test_ams_log_trace_*.py`, `test_ict_log_library_defs.py`.
- Exit gate: pack tests + offline golden green; grep: no step / column named after a source.

### Stage 3: docs + UI label (T-5 if needed, T-7) · spec §Tasks/§Design sync
### Stage 4: aegis (T-6, T-10) in the aegis repo — after AgentOS is merged (AD-9)

### Final: R-9 comparison (saved CI runs, after merge) · senior review (G8) · secret scan (G9) · user test → commit

## ORCHESTRATOR
Re-read spec each stage · verify exit gates by command · write handoff · launch next.
## ERROR RECOVERY
Agent short ⇒ rerun the missing slice narrowly. Tool unavailable ⇒ record `unverified`.
## FINAL EXIT
R/T ✅ or explicitly deferred (OQ-2 external) · review 0 P0–P1 · scan CLEAN · user confirms → commit.
