# v3-stage3-unblock — Execution Prompt (orchestrator)
> Plan: docs/specs/v3-stage3-unblock.html (B duyệt 2026-10-18 18:02) · Stages: 4 · Deliverables: T-1…T-13
> Câu trả lời B: 1C 2A 3A 4A 5A 6B 7A 8B 9B (MR !1 merge sau)

## TASK
Gỡ các chặn của v3-teach-byot / v3-device-execution: O-1 kích hoạt sau sửa-bằng-lời (G-5), O-2 tải tệp trên máy,
O-3 gán chủ cho /workflows, O-4 chủ phiên cho capture, O-5 file mẫu khi mở lại phiên, O-6 refresh token BFF,
O-7 đổi API /teams → /teach, O-8 máy bền vững (reconnect giãn + ack sau khi ghi đĩa).

## WORKING DIR  /Users/koi/Documents/workspaces/agentos · nhánh feat/v3-golden2-leave-cowork (MR draft !1)
## CONTEXT
- Cụm kind-agentos, ingress https://agentos.test:8443 (curl --resolve agentos.test:8443:127.0.0.1)
- Test PG: container agentos-test-pg 127.0.0.1:5434 (pool harness đã sửa — `-n 4` tin được)
- E2E: scripts/e2e/teach_byot_e2e.py (cần port-forward PG 5435), scripts/golden2-leave.sh, Playwright --project=teach|parity, scripts/e2e/device_e2e.py, device_browser_e2e.sh (headed)
- Nhiễu hạ tầng đã biết: kindnet/CoreDNS hỏng ⇒ restart pod kindnet/coredns/BFF; không phải lỗi sản phẩm

## CONSTRAINTS  rules §0 §3 §4 §5 §6 §13 · KHÔNG commit trong stage · contracts/generated chỉ sinh bằng `make contracts-gen`

## STAGES (DAG)
### Stage 1 — T-1 · T-2 · T-3 · T-4 · T-5 (+ devops-doc, việc riêng B giao, chỉ docs/devops-deployment/**)
- T-4 KHÔNG sửa contracts/ (delta OpenAPI ghi vào handoff); orchestrator áp + `make contracts-gen` ở cổng.
- Exit gate: lệnh trong spec §Tasks từng T-x · guardrails 0 BLOCKED · `make contracts-gen` idempotent
### Stage 2 — T-6 → T-7 (nối tiếp) · T-8 (song song) · T-13 (song song)
### Stage 3 — T-12 (đổi API /teach toàn tuyến)
### Stage 4 — T-9 E2E kind · T-10 không thoái lui · T-11 review + scan + tracker + commit/push

## ORCHESTRATOR  đọc lại spec mỗi stage · sub-agent làm · tự verify exit gate bằng lệnh · ghi docs/_handoff/v3-stage3-unblock-stage-N-done.md
## FINAL EXIT  O-1…O-8 cột Chứng minh đạt · không thoái lui · review 0 P0–P1 · scan CLEAN · commit
