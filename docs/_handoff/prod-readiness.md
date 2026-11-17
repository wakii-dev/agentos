# prod-readiness — Execution Prompt
> Plan: docs/specs/prod-readiness.html (B duyệt 2026-11-17, v2) · Issue #2216 · Stages: 4

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos-wt-prod-readiness`, branch `feat/2216-prod-readiness` (from `ci` @ 7b955442). Never touch `/Users/koi/Documents/workspaces/agentos` (main checkout, dirty, on `ci`) except running its `.venv` binaries.

## INVARIANTS (all stages)
- Dev EKS behaviour unchanged: every new value defaults to today's behaviour.
- No secret values in values files/Git; prod secrets only via ExternalSecret.
- One source per fact: helm args built once (`scripts/deploy/lib/helm-args.sh`), probe table once, S3 client via `get_s3_client_for`.
- Unknown prod values → `required` (fail loud), never a guessed default.
- No cluster/registry/network calls in stages 1–3 (render/lint/tests only). Never read secret files.
- Tests: pytest with `--noconftest` for pure tests (conftest needs PG URL); BFF `npm run check`.

## STAGES
| Stage | Agent | T | FILES TO WRITE |
|---|---|---|---|
| 1 | A | T-1 | services/api/config_infra.py, services/api/config_fallback.py (+ config.py if the getter lives there), services/infra/s3_client.py, services/runtime/ai/eval/kb_faq_golden_source.py, api/worker boot check site, tests |
| 1 | B | T-2 | infra/helm/agentos-{api,worker,bff,edge-gateway,mcp-external-gateway}/templates/*secret*.yaml + minio-*.yaml + values.yaml (+ api deployment.yaml S3 secretKeyRef) |
| 1 | C | T-3 | infra/helm/agentos-ui-v2/** (probe+PDB), NEW infra/helm/agentos-{bff,edge-gateway}/templates/pdb.yaml only (no values.yaml edits there) |
| 1 | D | T-4 | infra/keycloak/** |
| 1 | E | T-5 | infra/helm/agentos-public-route/probes.yaml (new), services/tests/test_public_route_render.py |
| 2 | F | T-6 | infra/helm/*/values-prod-eks.yaml, scripts/deploy/lib/helm-args.sh, scripts/deploy/render-helm.sh, services/tests/test_deploy_render_helm.py |
| 2 | G | T-7 | scripts/data/ci_to_eks_*.py, mirror_config.py, _mirror_copy.py, tests |
| 2 | H | T-8a | scripts/deploy/promote-images.sh |
| 3 | I | T-8b | scripts/deploy/{deploy-prod,rollback-prod,smoke-prod,preflight}.sh, tests |
| 4 | orchestrator | T-9..T-11 | runbook, docs, dev EKS check |
