# v3-teach-byot + v3-device-execution — Stage 2 done (orchestrator)

> Plans: `docs/specs/v3-teach-byot.html`, `docs/specs/v3-device-execution.html` · Orchestrator: `v3-teach-byot-device.md`
> Nhánh `feat/v3-golden2-leave-cowork` · cụm `kind-agentos` (ingress `https://agentos.test:8443`)

## Kết quả

- Stage 1 (5 lát) + IR đã áp; E2E qua ingress: API outcome **25/25**, Golden 2 **50/50**, parity **20/20**,
  Playwright `teach` O-3/O-7 **10/10**, device E2E **37/37 + 17/17**.
- Chặn còn lại cần B (không vá tiếp — luật 2 lần):
  **G-5** (O-1 kích hoạt sau sửa-bằng-lời 1/4) · **DE OQ-3** (tải tệp trên máy thật dừng ở cổng ghi) ·
  OQ-5/6/7 (teach) · OQ-4/5 (device). Xem Open Questions của hai spec.

## Handoff chi tiết theo thứ tự

| File | Nội dung |
|---|---|
| `v3-fix-teach-done.md` | AD-5/6/7 + 7 lỗi generic từ E2E (G-4, G-6…G-11) + phân tích G-5 |
| `v3-fix-teach-review.md` | review lát fix-teach (1 P0, 3 P1 vá) |
| `v3-stage2-regressions-done.md` | 20 test đỏ do nhánh: 19 hợp đồng đổi có chủ đích, 1 hồi quy thật (`awaiting_login` ở thẻ chat) |
| `v3-stage2-review-{perm-byot,device,cowork,teach-fe}.md` | review 4 vùng, tổng ~25 bản vá có test đỏ-khi-gỡ |
| `v3-stage2-awaiting-login-done.md` | F3: `awaiting_login` qua hợp đồng (codegen 3 ngôn ngữ) tới Portal + Cowork |

## Ledger
`docs/techdebt/TECHDEBT.md` TD-0476 … TD-0543 (áp toàn bộ dòng nợ đang chờ trong handoff Stage 1/E2E/review;
dòng đã xử trong lượt này mang `Done (<bằng chứng>)`).
