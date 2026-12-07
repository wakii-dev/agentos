# run-rerun — Execution Prompt
> Plan: docs/specs/run-rerun.html (approved 2026-12-03) · Stages: 3 · Deliverables: R-1…R-9

## TASK            Nút "Chạy lại" + "Sửa dữ liệu rồi chạy" ở màn chi tiết ca làm (GitLab #2684, Jira AIN-1763).
## WORKING DIR     <repo-root>, branch feat/2684-run-rerun (cut from origin/ci)
## CONTEXT         Input ca cũ ở runs.inputs_json (record_inputs, gồm _param_clock). Cửa chạy duy nhất
##                 POST /v2/workflows/{wf}/run → start_run. Pytest chỉ chạy trên EKS (scripts/test-eks.sh).
##                 FE: cd services/ui-v2 && npm run check:fe && npm run test.
## OWNER DECISIONS OQ-1 bản mới nhất · OQ-2 giữ mốc ca cũ (cả 2 nút) · OQ-3 mọi ca kết thúc, ca mới dưới tên
##                 người bấm · OQ-4 runs.trigger + xem được ca · OQ-5/OQ-6 không làm.
## CONSTRAINTS     G0, G4, G5 (size budget routes 400 / tsx 300), P1.5, P3.3 (route không prefix /api),
##                 P4 (token, i18n t(), typed client), no commit inside a stage.

## STAGES (DAG)
### Stage 1: implement (parallel, no shared files)
| Agent | T | FILES TO WRITE |
| backend | T-1, T-2, T-3, T-4 (viết test) | services/runtime/run_param_check.py, services/runtime/session_runner_gate.py,
  services/api/{_run_rerun_service.py(new), _run_start_flow.py(new), routes_v2_runs_inputs.py(new), routes_runs.py,
  routes_v2_workflows.py, _run_start_service.py, _v2_shapes.py, app.py}, contracts/openapi/agentos-core.yaml +
  contracts/generated/**, services/tests/test_run_rerun.py(new) |
| frontend | T-5, T-6 | services/ui-v2/src/{pages/RunResult.tsx, pages/WorkflowRun.tsx, components/runs/RunRerunActions.tsx(new)
  + tests, components/runs/RunFileField.tsx, components/runs/runFormModel.ts, lib/api.ts, lib/types.ts,
  lib/auditEventCatalog.ts, i18n/**}, docs/guide/user-guide.html, docs/guide/agentops-user-guide.html |
- Exit gate: ruff + py_compile sạch; test-eks.sh services/tests/test_run_rerun.py xanh + test start_run cũ xanh;
  npm run check:fe && npm run test xanh; make contracts-check.
- Handoff: docs/_handoff/run-rerun-stage-1-done.md
### Stage 2: deploy dev EKS + E2E Playwright qua ci-agentos.frt.vn (T-7) — Reads stage-1-done
### Stage 3: senior review (G8) → scan (G9) → B test → commit + MR Closes #2684 (T-8)

## ORCHESTRATOR    re-read spec each stage · verify exit gates by command · write handoff · launch next
## ERROR RECOVERY  agent short ⇒ rerun slice narrowly · infra down ⇒ restart, no mock
## FINAL EXIT      R 100% ✅ · E2E pass · review 0 P0–P1 · scan CLEAN · commit after B confirms
