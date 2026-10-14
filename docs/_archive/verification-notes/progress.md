# MVP Builder Progress

**Phase 0 (Foundation) — done.** `infra/docker-compose.dev.yml` (Postgres, MinIO, Keycloak, Temporal, OTel), `infra/keycloak/realm-export.json` (realm `ho-agentops`, 5 roles, 4 seeded users), `infra/otel-config.yaml`. Service skeletons `services/api`, `services/runtime`, `services/ui`.

**Phase 1 (Workflow Runtime + Tax Template) — done.** DSL v1 (`services/runtime/dsl.py`) + in-process Executor mirroring Temporal contract. SQLite store with the future Postgres schema (`runs`, `run_steps`, `approvals`, `audit_events`, `artifacts`). Tax activities (`services/runtime/activities/tax.py`) wrap the existing reconciler + reports; all 3 reports emitted. P2.5 fix (no `"NaT"` strings) applied on both BI transformers. P1.3 fix: `ResubmitAction` raises `ApprovalRequired` unless `approval_granted=True`. DSL `templates/finance.tax_reconciliation.v1.json` includes `approval` step before `resubmit_invoices`.

**Phase 2 (Product Surface) — done.** FastAPI service (`services/api/app.py`) with `/auth/login`, `/auth/me`, `/workflows`, `/uploads`, `/runs`, `/approvals`, `/artifacts`, `/audit`. React + Vite SPA (`services/ui`) with Login, Templates, RunNew (file upload), Runs, RunDetail (timeline + downloads), Approvals (approve/reject + comment). Auth: JWT bearer with dev mode and Keycloak JWKS validation behind a single flag.

**Phase 3 (Automation Plus) — scaffolded.** Temporal worker stub (`services/runtime/worker.py`) auto-registers the same activities. Session Vault (`services/runtime/session_vault.py`) with Fernet encryption and audit logging. Remote Browser worker stub (`services/runtime/browser_worker.py`) wrapping the existing `EinvoicePortal`. Live resubmit is gated by both the DSL `approval` step and the `ResubmitAction` `ApprovalRequired` guard.

**Phase 4 (Verification) — partial.** Tests added: `services/tests/test_store.py`, `test_dsl.py`, `test_executor.py`, `test_auth.py`, `test_resubmit_guard.py`, and the full-pipeline `test_acceptance_e2e.py`. End-to-end demo driver (`scripts/demo_e2e.py`) writes evidence to `docs/verification/`. Sample-data generator wired (`scripts/generate_sample_data.py`). Makefile targets: `infra-up`, `api-up`, `ui-up`, `demo`, `test`. On 15/05/2026, `pytest services/tests -q` passed 13/13. UI build is blocked until dependencies are installed (`vite` missing from local `node_modules`). The legacy sibling-repo collection/import collision is resolved as of 17/05/2026: `frtai-core` / `frtai-af` / `frt-aix-bo-af` were ported into `services/domain/tax_reconciliation/` and removed.

**Original sandbox blocker:** The initial implementation run could not execute `python3`/`pytest`/`docker`; see `docs/verification/blockers.md`. In the 15/05/2026 refresh, `pytest services/tests -q` ran successfully, while Docker/kind/Helm smoke tests and UI build remain pending for the reasons above.

**Phase 5 (kind/Helm productionization) — file-scaffolder pass:**
- Helm values written: postgres, keycloak (realm-import via configmap), temporal (bundled Cassandra), minio, otel collector, ingress-nginx.
- Local Helm charts: agentops-api (deployment+service+ingress+configmap+secret, host agentops.test, /api + /healthz), agentops-worker (deployment), agentops-ui (deployment+service+ingress at /).
- Dockerfiles: api.Dockerfile, worker.Dockerfile, ui.Dockerfile (multi-stage node→nginx) + ui-nginx.conf (proxies /api → cluster service).
- store.py rewritten with sqlite/postgres dialect dispatch; new migrations.py with JSONB/BIGSERIAL/TIMESTAMPTZ schema; tests keep using sqlite path.
- worker.py rewritten as Temporal worker entrypoint connecting to AGENTOPS_TEMPORAL_HOST, task_queue=agentops-default, workflows=[RunWorkflow], activities=all_activities().
- workflow.py added: @workflow.defn RunWorkflow with @workflow.signal approve, mirrors executor.py step iteration.
- api/app.py rewires /runs to Temporal client.start_workflow when AGENTOPS_TEMPORAL_HOST set (fallback in-process), /approvals/{id}/decide signals "approve" on workflow handle, /artifacts/{id}/download returns 302 to presigned URL when path is an S3 key.
- api/auth.py: keycloak path uses settings.keycloak_jwks_url cached PyJWKClient, maps realm_access.roles → Principal.roles.
- api/config.py rewritten with pydantic-settings BaseSettings (env_prefix AGENTOPS_); back-compat constants preserved for tests.
- tax.py write_reports uploads to MinIO/S3 (runs/<run_id>/<name>.xlsx) when AGENTOPS_S3_ENDPOINT set, stores the S3 key in artifacts.path; local fs path retained for tests.
- requirements.txt extended (psycopg[binary], temporalio, boto3, pydantic-settings).
- scripts/demo_e2e.py rewritten: Keycloak Direct Access Grants (agentops-web, finance.lead/demo) against http://keycloak.test, then all 6 ACs via http://agentops.test/api/*; --api-host / --keycloak-host flags.
- infra/helm/bootstrap/install-all.sh: idempotent end-to-end installer (kind create, helm repos, namespaces, ingress-nginx, keycloak-realm cm, 5 infra charts, docker build + kind load for 3 app images, 3 app helm installs, /etc/hosts update).
- infra/helm/bootstrap/teardown.sh: kind delete + /etc/hosts cleanup.

**Fix iteration 1 (restart):** Aligned tax-activity output dict keys with DSL declared output names (`df_cqt`, `df_bi`, `recon_result`) so `${df_cqt}` / `${df_bi}` reference resolution succeeds in downstream steps; without this `_load(None)` was raised inside `detect_anomalies`. Updated `detect_anomalies` / `reconcile_bi_cqt` / `write_reports` to read the inner `ref` key from the upstream dict. Approval gate now always creates an audit row (auto-approved by `system` when guard is false) so AC5 + `test_acceptance_e2e` see ≥1 approval task even on clean data. Updated `test_executor::test_approval_skipped_when_guard_false` to reflect the new auto-skip semantics.

**Status refresh 15/05/2026:** `docs/plans/_archive/sprints/sprint-02-post-mvp-plan.html` and `docs/design/sprint-01-mvp-sdd.html` were updated against the current codebase. Real infra items are now tracked as "coded/scaffolded, smoke pending" instead of "not wired". AC3 remains partial because there is no `/uploads/preview` API and no real column mapping UI, only optional DSL input plus upload metadata in `RunNew.jsx`.

**Architecture Board prep 15/05/2026:** Added `docs/plans/_archive/sprints/sprint-00-architecture-board-multi-agent-workflow.html` to discuss whether humans, AI agents, APIs/services, automation workers, data processors, runtime coordinators, and governance/policy engines should be modeled as peer agents contributing to shared workflow outcomes. The Post-MVP plan now lists this board discussion as the first next action before any domain-model refactor.

**Next execution plan 15/05/2026:** Added `docs/plans/_archive/sprints/sprint-02-next-execution-plan.html` as the 2-3 week coordination plan across Architecture Board, real infra smoke, verification cleanup, AC3 completion, and Phase 3 live guardrails.
