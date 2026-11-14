# cross-tenant-staff — Execution Prompt
> Plan: docs/specs/cross-tenant-staff.html (approved 2026-11-14, "approve spec cross-tenant-staff") · ADR-0106 · Issue #2056 · Stages: 4 (+ stage 5 deploy/E2E by B/Claude on EKS) · Deliverables: T-1..T-11

## TASK
Lead đơn vị gốc cấp/gỡ quyền "làm việc ở đơn vị khác" (bảng `cross_tenant_staff_grants`); lượt chạy ở đơn vị đích dùng lại PAT/phiên ở đơn vị gốc; fail-closed + lý do; audit; sửa 2 lỗi (lượt tự động không kèm vai trò; đăng nhập sai đơn vị không gỡ awaiting_login); backfill PAT nhóm; màn `/department-staff`.

## WORKING DIR
`~/agentos/tmp/wt-2056`, branch `feat/2056-cho-chung-ams-lead` (rebased on origin/ci). No commit, no push, no branch switch.

## CONTEXT
- pytest is PG-only and cannot run on this machine; tests run later as an EKS Job (`bash scripts/test-eks.sh …`). Local gates: `ruff check <files>`, `~/agentos/.venv/bin/python -c "import <module>"`, `python -m py_compile`, FE `npm run check:fe` + `npx vitest run`.
- Files at the 500-LOC budget with no baseline: `workers/membership.py`, `migrations/__init__.py`, `api/_app_bootstrap.py` (+ `mcp_person_pat.py` 496, `routes_admin_users.py` 400, `routes_mcp_credentials.py` 399). Net growth there ⇒ extract into a sibling module.

## OWNER DECISIONS
D-1..D-12 and OQ answers in spec §Design/§Open Questions (OQ-1 a: backfill source='migration' + hide tick box + 422 on tenants; OQ-2: dept = lead-role prefix; OQ-7: FPT Chat via notifications.service.send_text; OQ-9: active_tenants minus home minus frt; OQ-11 accepted as proposed).

## CONSTRAINTS
G0, G4 (read module + callers + one example; no hallucinated symbols), G5 (size, env reads only in config modules), P1.5 canonical paths, P3.2 (PG only, idempotent migrations), P4 (tokens/router/typed client/i18n), P5 none (no LLM). No commit inside a stage.

## STAGES (DAG)
### Stage 1 — parallel
| Agent | Tasks | Files to write |
|---|---|---|
| core | T-1 | migrations/cross_tenant_staff.py (new), migrations/__init__.py, workers/cross_tenant_staff.py (new), api/_people_permissions.py (new), api/permissions.py, tools/mcp_credentials_group.py, metrics/ops_metrics.py, tests/test_cross_tenant_staff.py (new), tests/test_cross_tenant_person_pat.py, RBAC pin tests if any |
| repro | T-2 | tests/test_cross_tenant_staff_regressions.py (new), docs/_handoff/cross-tenant-staff-stage-1-t2.md |
Gate: ruff + import clean; handoffs written.

### Stage 2 — parallel (reads stage-1 handoffs)
| Agent | Tasks | Files |
|---|---|---|
| identity | T-3 | tools/mcp_person_pat.py, tools/mcp_person_pat_home.py (new), tools/mcp_person_pat_reason.py, tools/mcp_item_actor_sso.py, tests/test_cross_tenant_staff_identity.py (new) |
| resume | T-4 | tools/mcp_person_session.py, api/routes_sessions_resume.py, api/_mcp_credentials_view.py, tests/test_cross_tenant_staff_resume.py (new) |
| auto | T-5 | workers/membership.py, workers/auto_subject.py (new, if budget), schedule_identity.py, triggers/targets.py, triggers/arming.py, tests/test_cross_tenant_staff_auto.py (new) |
| backfill | T-11 | workers/cross_tenant_staff_backfill.py (new), tools/mcp_credentials_group.py, tests/test_cross_tenant_staff_backfill.py (new) |

### Stage 3 — T-6 API + contracts + 422 on tenants
routes_people_cross_tenant.py (new), _people_cross_tenant_*.py helpers (new), _mcp_credentials_group.py, routes_mcp_credentials.py, _app_bootstrap.py, error_registry (if codes), contracts/openapi/agentos-core.yaml + contracts/generated/*, tests/test_routes_people_cross_tenant.py (new), tests/test_cross_tenant_person_pat.py.

### Stage 4 — parallel
| Agent | Tasks | Files |
|---|---|---|
| fe | T-7 | ui-v2 nav.ts, App.tsx, pages/DepartmentStaff.tsx (+test), lib/peopleApi.ts, i18n en/admin.json, en/work.json, vi.json, connections/CredentialRegisterForm.tsx, connections.test.tsx, lib/mcpCredentialsApi.ts, docs/guide/user-guide.html, docs/guide/agentops-user-guide.html |
| docs | T-8 | docs/specs/cross-tenant-person-pat.html, ADR-0106 |

### Stage 5 (not in this run) — T-9 deploy + backfill + E2E on dev EKS; T-10 review loop done here, commit by B after test.

## ORCHESTRATOR
Re-read spec each stage · verify gates by command · write handoff · spec §Tasks updated by orchestrator only (single owner).

## ERROR RECOVERY
Agent short ⇒ rerun the missing slice narrowly · freshness tool unavailable ⇒ `unverified`.

## FINAL EXIT
T-1..T-8, T-11 code complete + lint/import/FE gates green · senior review 0 P0–P1 · scan CLEAN · handoff `docs/_handoff/cross-tenant-staff-stage-1-done.md`.
