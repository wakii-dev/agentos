# v3-teach-byot + v3-device-execution — Execution Prompt (orchestrator)

> Plans: `docs/specs/v3-teach-byot.html`, `docs/specs/v3-device-execution.html` (B duyệt 2026-10-17 18:21) · 2 spec song song · làm theo OUTCOME end-to-end
> Luật: `.kiro/steering/rules.md` · nhánh `feat/v3-golden2-leave-cowork`

## Stage 1 (song song — 5 agent, FILES TO WRITE không giao nhau)
| Agent | Outcome | Files |
|---|---|---|
| `perm` | TB O-3/O-4: worker_members, hàm quyền chạy dùng chung, duyệt theo người | `services/runtime/workers/membership.py`, `services/runtime/migrations/worker_members.py`, `services/api/routes_worker_members.py`, `services/api/_run_start_service.py`, `services/api/routes_approvals.py`, `services/runtime/intent/dispatch.py`, `services/runtime/intent/context.py`, tests `test_tb_perm_*.py` |
| `byot` | TB O-5/O-6: phiên của chính người chạy, cấp phép danh tính dịch vụ, awaiting_login | `services/runtime/session_vault.py`, `services/runtime/activities/mcp_call.py`, `services/runtime/tools/mcp_client_hub.py`, `services/runtime/tools/service_grants.py`, `services/runtime/migrations/worker_service_grants.py`, replay activity file(s) đọc phiên, tests `test_tb_byot_*.py` |
| `teach-fe` | TB O-1/O-2/O-7 (Portal) + màn thành viên | `services/ui-v2/src/pages/Teach*.tsx`, `services/ui-v2/src/components/teach/**`, `services/ui-v2/src/lib/teachApi.ts`, `services/ui-v2/src/components/workforce/WorkerMembers*.tsx`, `services/api/routes_teach.py` |
| `device-be` | DE O-1/O-3/O-4/O-5/O-6 phía server + gateway | `services/api/routes_devices.py`, `services/runtime/devices/**`, `services/runtime/activities/edge_dispatch.py`, `services/edge-gateway/**`, tests `test_de_*.py` |
| `cowork` | TB O-1 (Cowork) + DE O-1/O-2/O-3 phía máy | `apps/cowork/**`, `apps/cowork-extension/**` |

File dùng chung (CHỈ orchestrator áp qua INTEGRATION REQUEST): `services/runtime/migrations/__init__.py`, `services/api/_app_bootstrap.py`, `services/api/app.py`, `services/runtime/activities/__init__.py`, `services/runtime/workflow.py` (đúng ceiling 2547 LOC), `services/ui-v2/src/App.tsx`, `services/ui-v2/src/lib/nav.ts`, `services/ui-v2/src/lib/api.ts`, `contracts/**`, `infra/**`, `docs/techdebt/TECHDEBT.md`.

## Stage 2 (orchestrator)
Áp IR → migrate ×2 → deploy kind → E2E: luồng cũ (golden2, parity v2↔v3, Playwright parity, Cowork) + từng outcome + kịch bản vượt quyền → senior review → scan → commit/push → tracker.
