# ui-i18n-en — Stage 2 done (2026-10-31)

5 agent song song (kb, admin, teach, work, misc), mỗi agent một nhóm file riêng; báo cáo chi tiết từng nhóm: `ui-i18n-en-stage-2-<area>.md`.

| Nhóm | Chuỗi cứng trước → sau | Số id EN | Test của nhóm |
|---|---|---|---|
| kb | 2.069 → 0 (136 file) | 1.990 | 69 file / 750 |
| admin | 1.286 → 0 | 1.035 | 24 file / 234 |
| teach | 1.131 → 0 (87 file) | 1.053 | 54 file / 429 |
| work | 1.012 → 0 (72 file) | 959 | 50 file / 367 |
| misc | 341 → 0 (20 file) | 314 | — |
| shell (stage 1) | → 0 | 168 | — |

## Exit gate (orchestrator chạy lại sau khi gộp)
- `npm run i18n:extract`: `vi.json` có 5.519 id; baseline còn 0 file, 0 chuỗi.
- `check-fe-i18n.mjs` (cả cây): ids=5519, en=5519, literals=0, failures=0.
- `--area` cho cả 6 nhóm: đều OK.
- `npm run check:fe`: exit 0.
- vitest: 210 file / 1.961 test xanh, bằng baseline stage 1. Không test nào bị nới assertion. 6 test được đổi sang so `t(CONST)` vì hằng số thành descriptor; lý do ghi trong handoff từng nhóm.

## Việc chuyển sang stage 3
1. `glossary.allow` cho `work.devices-api.replay.code-cancelled`: chạy thử (replay) không phải ca làm, EN = "test replay".
2. Hai câu "trợ lý" trong teach đang có `lint-copy-jargon-ignore`: viết lại cho đúng luật R-1 rồi bỏ ignore.
3. `WorkflowNotifyRecipientsEditor.tsx:32` còn truyền `saveNote` tiếng Việt.
4. Tên persona "Tím" và thương hiệu "Long Châu" được giữ nguyên trong EN. Lane `i18n-en` cho phép riêng hai tên này.
5. `PageHeader` chưa truyền được `data-i18n="user-content"`: tiêu đề `TemplatesRun` là tên do người dùng đặt.
6. Chữ do backend trả về mà chưa có EN: đã kiểm kê trong `ui-i18n-en-stage-2-work.md` và `-kb.md`, mở issue riêng (ngoài phạm vi).
7. Rà bản EN bằng agent độc lập; lane Playwright `i18n-en`; bật rule `no-literal-string-in-jsx`.
