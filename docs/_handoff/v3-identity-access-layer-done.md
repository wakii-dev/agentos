# v3-identity-access-layer — DONE (M side) · 2026-10-22

> Spec `docs/specs/v3-identity-access-layer.html` (B duyệt 2026-10-22) · MR **!16** → `ci` (thay !15; chưa merge)
> Stages: [orchestrator](v3-identity-access-layer.md) · [stage 1](v3-identity-access-layer-stage-1-done.md) · [stage 2](v3-identity-access-layer-stage-2-done.md) · [stage 3](v3-identity-access-layer-stage-3-done.md)

## Scope
| T | R | Status | Evidence |
|---|---|---|---|
| T-1 | R-1 `tenant.member` baseline + converge migration | ✅ | pytest tenant_member/rbac/auth (323 passed, private template); kind: migration added role to 3 seed rows |
| T-2 | R-2 provisioner `ain-dev` | ✅ | unit tests; kind `--apply` ×2 → 2nd all `= ok` |
| T-3 | R-3 role migration (one-shot) | ✅ | unit tests (no DELETE, UNKNOWN exit 2, OQ-4) |
| T-4 | R-4 prompt=login, back-channel logout, IdP session ledger (T-4b) | ✅ | BFF 259 passed; kind case 4/5/6 green |
| T-5 | R-5 no-permission frame + structured 403 | ✅ | ui-v2 1051 passed; contracts-check OK; kind case 3 |
| T-6 | R-6 kind E2E + `sso-smoke.sh` | ✅ | `make e2e-sso` 16/16 ×3 (20261022-140529/-140827/-141039); smoke exit 0 on kind + CI |
| T-7 | R-7 runbook/checklist/K-3 superseded | ✅ | `identity-access-runbook.md`, checklist §11, README, TECHDEBT |
| T-8 | review → scan → MR | 🔄 | Review Pass 3: 0 P0–P1; scan BLOCK=0; MR !16 open. Waiting on IT (IA-1/IA-2 on ain-dev) + B CI check |

## CI facts (2026-10-22, before merge)
- `scripts/sso-smoke.sh https://ci-agentos.frt.vn` → both IdPs reach the company login page (exit 0).
- 4 test accounts (OQ-3) log in OK with the right tenant but `capabilities = 0` (F-2 reproduced; fixed by this MR + IA-1/IA-2).

## Next (not M)
1. Review + merge !16 (A), deploy CI. 2. IT: IA-1 → IA-2 (runbook; commands in MR description). 3. B: re-run smoke + test-account `/auth/me` check (expect `tenant.member`, `kb.read`). 4. Close !15.

## Open debt
TD-1000…TD-1013 (P2/P3). TD-1013 (P2): shared PG test template re-migrated across worktrees ⇒ flaky seed-dependent tests.
