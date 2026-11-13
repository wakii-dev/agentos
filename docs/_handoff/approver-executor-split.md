# approver-executor-split — Execution Prompt
> Plan: docs/specs/approver-executor-split.html (approved 2026-11-05) · Stages: 3 · Deliverables: T-1…T-11

## TASK
Split approver (who decides) from executor (whose credential performs the gated write) at the generic tier; AMS department roles (`ams.operator|approver|lead|auditor`) + domain `ams`; decide gate on `approver_role` for every workflow.

## WORKING DIR
`agentos/tmp/wt-1837`, branch `feat/1837-approver-executor-split` (from `origin/ci` 5b54c1e0). Issues #1837, #1838 (milestone `approver-executor-split`).

## CONTEXT
- SR-10.1 pack `ams-w6-access-config-admin`: grants `jira-admin` (s04a, s04b), `confluence-admin` (s04c) on `approver_pat` today; comment `jira-write` (s05a, s05d) `approver_pat` (keep); reads `skill_owner_secret`.
- Owner credential: `tools/mcp_credentials_resolve.resolve_owner_credential` needs (workflow, usage_id, server); bind rule `mcp_credentials.bind_credential` = owner's own credential only.
- Realm: CI = `ci-keycloak.frt.vn/realms/ain-dev`, client roles of `agentos-api`.
- Tests: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <files> -n 4` (results `tmp/test-eks/<run>/`); FE `cd services/ui-v2 && npm run check:fe && npx vitest run <files>`.

## OWNER DECISIONS
- OQ-1: decide gate on `approver_role` for EVERY workflow (admin + O-4 assigned approvers still pass; no approver_role ⇒ unchanged).
- OQ-2: users thanhntq2, datnm11, dieppnn, duyendtt3, khaidd3, minhnlv2, ngannn10, vietnhb2 → `ams.operator` + `ams.approver` + `ams.auditor`; `ams.lead` → thanhntq2 (AD-1).
- OQ-3: do NOT change W6 owner. OQ-4 (whose PAT) open — blocks only T-9.
- Comment keeps `approver_pat`.

## CONSTRAINTS
G0, G4 (read module + callers + one example first; no second path; minimal scope), G5 budgets, P1.5, P2.3, P4 (i18n via `t()`; guide vi/en for screen changes), P8. No commit inside a stage (user confirms before commit). Agents never run `npm run i18n:extract` (orchestrator runs it once per stage — `vi.json` is shared).

## STAGES (DAG)
### Stage 1 — parallel
| Agent | T | FILES TO WRITE |
|---|---|---|
| A | T-1 owner identity via aegis (service JWT) | `services/runtime/tools/mcp_gateway_identity.py`, `services/runtime/tools/mcp_credentials_call.py`, new `services/tests/test_owner_identity_aegis_bearer.py` |
| B | T-2 approval options with owner credential | `services/api/_approval_options.py`, `services/runtime/tools/mcp_options.py`, new `services/tests/test_approval_options_owner_credential.py` |
| C | T-3 audit approved_by/approval_id + card executor | `services/runtime/activities/mcp_call.py`, `services/runtime/tools/approval_preview.py`, `services/ui-v2/src/components/approvals/*`, `services/ui-v2/src/lib/auditEventCatalog.ts`, `services/ui-v2/src/i18n/en/admin.json`, `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html`, tests beside them |
| D | T-4 AMS roles code + domain pack | `services/api/auth.py`, `services/api/legacy_role_map.py`, `services/runtime/domain_packs/builtin/ams.json`, `infra/keycloak/realm-export.json`, `infra/keycloak/agentos-realm.template.json`, `services/api/auth_seed_users.py` (if needed), `services/ui-v2/src/lib/roleLabels.ts`, `services/ui-v2/src/i18n/en/shell.json`, role/domain tests |
- Exit gate: each agent's tests green on EKS Job + `ruff check` on touched py; orchestrator: `npm run i18n:extract && npm run check:fe`.
- Handoff: `docs/_handoff/approver-executor-split-stage-1-done.md`.

### Stage 2 — reads stage-1-done
| E | T-5 decide gate | `services/api/routes_approvals.py`, new `services/tests/test_approval_decide_role_gate.py` |
| F | T-6 packs W6 strategies + W1–W7 `ams.approver` + versions + golden | `services/runtime/workforce_seed/packs/authoring/ams-w*.json` → built packs, `services/tests/fixtures/workflow_golden/wf_ams_*.jsonl`, W1–W7 pack tests |

### Stage 3 — full pytest Job vs baseline, FE checks, senior review (G8), secret scan, user confirm → commit → MR (`Closes #1837`, `Closes #1838`); T-8 Keycloak (`provision_ain_realm.py --plan/--apply`, `kc.py grant`, audit rows); T-9 owner binds; T-10 E2E on ci-agentos; T-11 RAI checklist.

## ORCHESTRATOR
Re-read spec each stage · verify gates by command · FAIL ⇒ G4.3 · write handoff · launch next.
## ERROR RECOVERY
Short agent ⇒ rerun the slice · infra down ⇒ restart, no mock · long jobs in background.
## FINAL EXIT
R/T 100% ✅ · E2E on ci-agentos · review 0 P0–P1 · scan CLEAN · user-confirmed commit.
