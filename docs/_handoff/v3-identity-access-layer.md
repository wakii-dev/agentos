# v3-identity-access-layer — Execution Prompt
> Plan: docs/specs/v3-identity-access-layer.html (B duyệt 2026-10-22, OQ-1..4 chốt trong §Changelog) · Stages: 4 · Deliverables: 8 (T-1..T-8)

## TASK
Biến "mọi nhân viên có tenant" thành quyền nền `tenant.member` (dữ liệu RBAC, admin sửa được, có audit),
có desired state realm v3 + công cụ chuyển role v2→v3 một lần cho IT, vệ sinh phiên Keycloak, khung
"chưa có quyền" trên Portal, E2E kind + smoke SSO chỉ đọc cho CI.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-iam`, nhánh `feat/v3-identity-access-layer` (tách từ `origin/ci` b69feb8).
`.venv` + `node_modules` symlink từ checkout chính — KHÔNG commit.

## CONTEXT
- CI (realm dùng chung `ain-dev`): SSO chạy, tenant đúng, nhưng `capabilities: []` ⇒ KB 403 (F-2).
- Gốc: `kb.read` = `_ALL_ROLES` (permissions.py) ⇒ cần ≥1 app role; không ai gán client role `agentos-api`.
- Test PG: chỉ cổng **5434**, `-n 0`; DSN lấy bằng grep từ `docs/_handoff/overnight-debt-burndown-s0-1.md` (không in).
- Kind dùng chung: mutex `/private/tmp/claude-501/kind-lock` chỉ khi deploy + lane; `--context kind-agentos`.

## QUYẾT ĐỊNH B (2026-10-22)
- OQ-1: baseline `tenant.member` = `kb.read`, `intent.route`, `intent.confirm` (KHÔNG `workers.read`); là DATA trong ma trận RBAC; loại khỏi `_ALL_ROLES` / open_to_all.
- OQ-2: v2 đóng ⇒ chuyển role `agentops-api`→`agentos-api` là công cụ chạy MỘT LẦN (vẫn idempotent, có `--dry-run`).
- OQ-3: kiểm CI bằng tài khoản test trong `.env.ci/account-login-ci` (chỉ đăng nhập qua login thường ở `https://ci-agentos.frt.vn`; không in).
- OQ-4: `platform.admin` chỉ gán theo từng user.

## CONSTRAINTS
rules §0 (fix tầng generic), §3.7 (FE token/router/typed-api), §5 (PG-only, kind E2E qua ingress), §6, §8, §9, §13.
CẤM ghi vào `ci-keycloak` / realm `ain-dev` (IT chạy). Tool phải từ chối realm/URL không-local trừ khi người truyền tường minh.
Không probe endpoint bằng secret. Không commit trong stage. TD mới bắt đầu từ TD-1000.

## STAGES (DAG)

### Stage 1: lõi (song song, không trùng file)
| Agent | Deliverables | FILES TO WRITE | Khuôn / canonical path |
|---|---|---|---|
| A | T-1 (R-1) | services/api/auth.py, auth_claims.py, permissions.py, legacy_role_map.py, services/runtime/rbac_permissions_store.py, services/tests/test_tenant_member_baseline.py (mới), test_rbac_open_to_all.py, test_rbac_matrix.py, test_auth_chain_roles.py, test_rbac_role_reconciliation.py | `principal_from_claims` (một đường claims→Principal); `rbac_permissions_store.get_roles` (DB SoT) |
| B | T-2 (R-2) | infra/keycloak/provision_ain_realm.py, services/tests/test_provision_ain_realm.py | class KC hiện có; role list = `VALID_ROLES − IMPLICIT_ROLES` (hợp đồng T-1) |
| C | T-3 (R-3) | infra/keycloak/migrate_client_roles_v2_to_v3.py (mới), services/tests/test_migrate_client_roles.py (mới) | khuôn `migrate_users_ho_to_ain.py` |
| D | T-4 (R-4) | services/bff/src/authRoutes.ts, services/bff/src/oidc.ts, services/bff/test/sso.test.ts (+ test logout cùng thư mục nếu cần, file riêng) | openid-client 6.x `buildAuthorizationUrl` / end_session |
- Exit gate: pytest PG (5434, -n 0) các file T-1/T-2/T-3 + `test_rbac*.py` xanh; `ruff check`; `scripts/lint-guardrails.sh --staged`-tương đương trên file đổi; `cd services/bff && npm run check && npm run build`.
- Handoff: `docs/_handoff/v3-identity-access-layer-stage-1-done.md`

### Stage 2: FE + smoke script — Reads stage-1-done
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| E | T-5 (R-5) | services/ui-v2/src/components/NoPermission.tsx (+test), App.tsx/AppShell.tsx (guard route), lib/http.ts (map 403), docs/guide/user-guide.html, docs/guide/agentops-user-guide.html |
| F | T-6b | scripts/sso-smoke.sh (mới, chỉ đọc) + services/tests/test_sso_smoke_script.py (mới) |
- Exit gate: `cd services/ui-v2 && npm run check:fe && npm run test`; `bash -n scripts/sso-smoke.sh` + test giả lập chuỗi redirect.
- Handoff: `docs/_handoff/v3-identity-access-layer-stage-2-done.md`

### Stage 3: E2E kind (R-6a) — Reads stage-2-done
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| G | T-6a | infra/keycloak/provision-idp-sim.py (sim.newhire), services/ui-v2/e2e/sso.spec.ts (+ helpers riêng nếu cần) |
- Mutex kind → `./scripts/deploy-fast.sh api bff ui-v2` → provision idp-sim → `provision_ain_realm.py --realm agentos --allow-realm agentos --plan/--apply ×2` → `make e2e-sso` ×3 → `make e2e-local-quick` so baseline → nhả mutex.
- Handoff: `docs/_handoff/v3-identity-access-layer-stage-3-done.md`

### Stage 4: docs + review + ship
- T-7: runbook `docs/devops-deployment/identity-access-runbook.md`, production-readiness-checklist, infra/keycloak/README.md, tracker (+ HTML regen), TECHDEBT (TD-0634 Done), spec §Tasks/§OQ/§Autonomous Decisions.
- T-8: senior review (model mạnh nhất) loop → 0 P0–P1; `scripts/secret-scan.sh --staged`; commit (author KhoiPD); `git merge origin/ci`; push; MR vào `ci` (glab, mô tả VN + bước IT + bước kiểm CI). KHÔNG merge.

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage bằng sub-agent · tự verify exit gate bằng lệnh · FAIL ⇒ §13.3 · ghi handoff · stage kế.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu · hạ tầng chết ⇒ khởi động lại (CoreDNS / pod phụ thuộc Keycloak), không mock · việc lâu ⇒ nền · Context7 không có ⇒ `unverified`.

## FINAL EXIT
R/T 100% ✅ · `make e2e-sso` ×3 xanh · review 0 P0–P1 · scan CLEAN · commit + MR vào `ci`.
