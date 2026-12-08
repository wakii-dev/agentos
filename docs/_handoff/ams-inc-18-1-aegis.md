# ams-inc-18-1-aegis — Execution Prompt
> Plan: docs/specs/ams-inc-18-1-aegis.html (bản nháp 9, B duyệt 2026-11-19) · Issue #2307 · Stages: 3

## TASK
INC-18.1 (lệch trạng thái đơn RSA ↔ POS): bước 4.3 đọc DB POS chỉ đọc qua service mới agentos-mcps `ict-pos-order`, aegis đăng ký MCP, pack W4.

## WORKING DIR
- AgentOS: `~/Workspaces/work/agentos/wt-inc-18-1`, nhánh `feat/2307-ams-inc-18-1-aegis`.
- agentos-mcps: worktree `~/Workspaces/work/agentos/agentos-mcps-wt-pos-order`, nhánh `feat/2307-ict-pos-order` (từ origin/ci c77cc82).
  `servers/ict-pos-order/.env` (gitignore, chmod 600) chứa thông tin DB POS beta — tên biến `POS_ENV`, `POS_DB_HNI_{HOST,PORT,NAME,USER,PASSWORD}`.

## OWNER DECISIONS
Spec AD-17..AD-24 + OQ đã đóng: 2 câu SELECT cố định (SyncOms2PosLog theo OrderCode varchar(50) TOP 10 → ORDR theo DocEntry, fallback ORDR_BK_ARCHIVE);
không gọi sp_Search_SaleOrder; `POS_ENV` ∈ {ci, prod}, `config/pos-targets.<env>.yaml` chỉ tên biến env; chỉ cờ `doc_entry_present`; không thêm index;
tài khoản beta chỉ dùng từ máy local (sysadmin ⇒ guard allowlist + test âm), không deploy với nó; test chỉ dùng mock.

## CONSTRAINTS
G4, G5 (metric/error counter), G9 (không IP/user/mật khẩu/tên DB thật trong repo, không dãy ≥9 chữ số), P7. Không commit/push.

## STAGES
### Stage 1 — S1-SVC (agentos-mcps service, T-2)
Files: `servers/ict-pos-order/**` + đăng ký workspace/pyproject của repo nếu cần. Mẫu: `servers/ict-log-center`.
Exit gate: ruff check, pytest server xanh, openapi.json sinh + in sync, smoke chỉ đọc trên beta từ local (không in dữ liệu), grep không IP/mật khẩu.
Handoff: `docs/_handoff/ams-inc-18-1-aegis-stage-1-svc.md`.
### Stage 2 — aegis route `ict-pos-order-read` (T-3) · thư viện/mock AgentOS (sau !571 + #2302 vào ci)
### Stage 3 — pack W4 (T-5..T-7), golden, G8, G9, E2E ci (T-11)
