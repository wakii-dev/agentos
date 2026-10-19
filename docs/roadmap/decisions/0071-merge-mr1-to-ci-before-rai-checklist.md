# ADR-0071 — Merge MR !1 vào `ci` trước khi có Responsible AI Checklist

**Status:** Accepted
**Date:** 2026-10-19
**Decider:** B (Builder) — KhoiPD@fpt.com
**Affected pillars / streams:** Governance (§11 BMAD) · nhánh tích hợp `ci`
**Related:** MR !1 (`feat/v3-golden2-leave-cowork` → `ci`) · `docs/specs/v3-teach-byot.html` · `docs/specs/v3-device-execution.html` · `docs/specs/v3-stage3-unblock.html`

---

## Context

MR !1 gom 29 commit AgentOS v3: phân quyền người ↔ nhân viên số, duyệt theo người được giao, BYOT (phiên/token của chính người chạy), danh tính dịch vụ có cấp phép, bước chạy trên máy người dùng. Đây là thay đổi vùng Governance/Security. Theo rules §11, thay đổi chạm luồng có delegation L3+ cần A (Approver) hoàn tất Responsible AI Checklist (`docs/governance/responsible-ai-checklist.md`) **trước merge**, trừ khi B miễn và ghi ADR.

Ngày 2026-10-19, B yêu cầu merge để cả team vào xem và làm tiếp trên `ci`. Bằng chứng kỹ thuật đã có: E2E qua ingress kind (Golden 2 50/50, parity 20/20, API outcome 25/25, device 48/48 + 17/17, lane `teach` 5/5), senior review nhiều vùng (P0/P1 đã sửa), secret scan CLEAN, full pytest không thêm đỏ so với HEAD.

## Decision

- MR !1 **MAY** merge vào nhánh tích hợp `ci` không có chữ ký A, để team review và phát triển tiếp.
- Responsible AI Checklist **MUST** được A hoàn tất trước khi bất kỳ commit nào của MR này được deploy lên môi trường ngoài local kind (staging/CI cluster/prod), và trước khi `casan-assess` deploy gate chạy.
- Miễn trừ này chỉ áp cho MR !1; MR sau theo luật thường.

## Consequences

### Positive
- Team có code v3 trên `ci` để xem, review và làm tiếp; tránh nhánh dài phân kỳ.

### Negative / residual risk
- `ci` chứa thay đổi Governance/BYOT chưa qua A. Rủi ro: một deploy từ `ci` lên cụm chung trước khi checklist xong. Giảm thiểu: CI là opt-in (`RUN_CI=true`), không có job deploy app tự động (`docs/devops-deployment/agentos-v3-environment.md` §9); tracker ghi việc "A làm RAI checklist" là điều kiện trước deploy.
- Các chặn đã biết vẫn mở và ghi ledger (vd TD-0484 chặng native-messaging máy thật chỉ kiểm tay, TD-0574 model đôi khi không ghi ngưỡng có cấu trúc).
