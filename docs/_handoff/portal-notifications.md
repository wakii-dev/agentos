# portal-notifications — Execution Prompt
> Plan: docs/specs/portal-notifications.html (approved 2026-11-17) · Stages: 3 · Deliverables: T-1..T-6 · Issue #2243

## TASK
Chuông + toast góc phải trong portal: phiếu duyệt mới (người được giao duyệt) + ca làm tự động (chủ workflow).

## WORKING DIR
tmp/wt-2243, branch feat/2243-portal-notifications (cut from origin/ci a807bca8)

## CONTEXT
- Feed dựng LÚC ĐỌC từ audit_events + approvals; lọc bằng membership.visible_approvals (decide-twin) + run_owner.
- OQ-1 resolved: workflow.py ghi set_run_status(run_id,"awaiting_approval") → audit run.awaiting_approval có thật.
  "Ca bắt đầu" = audit run.created (run.running lặp lại khi resume từ trạng thái chờ ⇒ không dùng).
  Chờ đăng nhập = run.awaiting_login (KHÔNG dùng audit `awaiting_login` riêng ⇒ tránh trùng).
- Lỗi/dừng = run.failed | run.cancelled | run.partially_failed | run.degraded.
- href: approval → /approvals?id=<approval_id> (FE thêm deep-link); run → /runs/<run_id>.
- Test BE: scripts/test-eks.sh (PG-only, Job trên EKS). FE: npm run check:fe && npm run test.

## OWNER DECISIONS
B2 (feed lúc đọc) · toast 2 mức · người nhận phiếu = can_decide · cửa sổ 7 ngày · poll 30s · toast 6s · tối đa 3 toast.

## CONSTRAINTS
G0, G4 (no hallucination, canonical path), G5 (size budget, env chỉ trong config), P1.5, P3.2/P3.3, P4. Không commit trong stage.

## STAGES (DAG)
### Stage 1 (song song)
| Agent | T | FILES TO WRITE |
| BE | T-1, T-4(BE) | services/runtime/notification_feed.py · services/runtime/migrations/user_notification_reads.py (+ đăng ký registry) · services/api/routes_me.py (hoặc routes_me_notifications.py nếu vượt budget, mount trong app.py) · services/api/config_tunables.py (hằng số) · services/tests/test_notification_feed.py |
| FE | T-2, T-3(i18n), T-4(FE) | services/ui-v2/src/lib/notificationsApi.ts · src/components/notifications/* · src/components/AppShell.tsx · src/pages/Approvals.tsx (+ hook deep-link) · src/i18n/en/notifications.json · src/i18n/vi.json (sinh) |
- Exit gate BE: ruff + `bash scripts/test-eks.sh services/tests/test_notification_feed.py -o addopts=''` xanh + migration chạy 2 lần.
- Exit gate FE: `npm run check:fe && npm run test` xanh.
- Handoff: docs/_handoff/portal-notifications-stage-1-done.md
### Stage 2: user guides VN/EN (T-3 docs) + deploy EKS (api ui-v2 bff worker) + E2E Playwright qua ingress (T-5)
### Stage 3: senior review (G8) → patch → security scan (G9) → CHỜ user test rồi mới commit (P8.1)

## ERROR RECOVERY
agent short ⇒ rerun slice · infra down ⇒ restart, no mock · freshness tool unavailable ⇒ `unverified`.
## FINAL EXIT
R/T 100% ✅ · E2E pass · review 0 P0–P1 · scan CLEAN · user xác nhận → commit.
