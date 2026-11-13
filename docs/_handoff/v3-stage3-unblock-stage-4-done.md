# v3-stage3-unblock — Stage 4 done (E2E kind · không thoái lui · review · scan)

| Outcome | Chứng minh (qua ingress kind, model thật) | Kết quả |
|---|---|---|
| O-1 kích hoạt sau khi dạy | lane `teach` đầy đủ × 5 lượt (sau bản sửa `fix`) | **3/5** (mục tiêu ≥4/5) — gốc: `check` ghi sau khi dựng đội, không dựng lại ⇒ spec câu 10 chờ B (TD-0554) |
| O-2 tải tệp vào thư mục đã cấp | cargo enforcer + device E2E 1 48/48 + E2E 2 17/17 | đạt phần tự động; chặng native-messaging máy thật kiểm tay (TD-0484) |
| O-3 gán chủ ngoài Dạy việc | `POST /workflows` → publish 422 → `PUT worker_id` → publish 200 · worker lạ 422 | ✅ |
| O-4 chủ phiên | người khác `POST /sessions/{id}/capture` ⇒ 403 | ✅ |
| O-5 file mẫu sau F5 | test reload trong lane `teach` | ✅ (mọi lượt) |
| O-6 phiên > 5′ | 7 lượt lane `teach` 7.7′, `Signature has expired` = 0; `/bff/api/auth/me` 200 bằng storage state cũ | ✅ |
| O-7 `/teach` | `/api/teams` 404, `/api/teach` 401; client 40/40 path; một hiện thực kích hoạt bắt buộc chủ | ✅ |
| O-8 máy bền vững | O-8k `failed/host_restarted` không treo · O-8s nối lại trải 2.78s, thu hồi 3.01s | ✅ |

Không thoái lui: Golden 2 50/50 · parity 20/20 · `teach_byot_e2e.py` 25/25 · device 48/48 + 17/17.
Sửa thêm trong Stage 4 (từ E2E): edge_dispatch `EdgeJobFailed` non-retryable; cổng cột phủ predicate detect + `_match`; `fix` trong phản hồi hợp đồng; P0 BFF percent-encoding (verify ingress 404).
Review: `v3-stage3-unblock-review-{backend,clients}.md`. Ledger TD-0554…TD-0569 + đóng TD-0436/0499/0502/0515/0543/0546.
