# dc-pilot — Stage 4 done (T-4, T-5) — 2026-11-10

Kit `origin/ci` @ 74fa4b9 · clone riêng của dc · `ci` lúc bắt đầu @ baa78117.

| Lượt | Issue | MR | Giây | USD | Vòng nhiều nhất | Trả về | Test đỏ mới (EKS) |
|---|---|---|---|---|---|---|---|
| 1 | #1444 (ui-v2) | !392 | 476 | 2,25 | 1 | 0 | — |
| 2 | #1083 | !393 | 205 | 2,36 | 1 | 0 | 0 |
| 3 | #1813 | !394 | 402 | 2,84 | 2 | 0 | 0 |
| 4 | #1209 | !395 | 293 | 2,13 | 1 | 1 | 0 |
| 5 | #632 | !396 | 239 | 1,68 | 1 | 0 | 0 |

- Tổng 1.615 giây, 11,26 USD (trần 50), 24 lần gọi agent. Cả 5 MR đã merge; 5 issue tự đóng.
- Cổng chặn nhầm 0; chặn đúng 1 (review theo task, lượt 3).
- !395: B chọn vá hai phát hiện P2 trên MR; người vận hành viết commit b9e38903 (trang không ticket nào có key ⇒ từ chối
  lượt quét; outcome `skipped_no_key` trong `agentos_factory_runs_total`), pytest EKS sau vá 38 passed.
- pytest EKS (R-6): !393 nền 160 / MR 176 passed; !394 nền và MR cùng 14 test đỏ sẵn (danh sách trùng), 958 → 960 passed;
  !395 MR 21 passed; !396 MR 52 passed; nền chung của !395 + !396: 70 passed.
- Issue theo sau do kit mở: #1969, #1970, #1971, #1972.
- Khoảng trống của kit: kit#416–#423.

## Lệch so với spec / ADR
- Cả 5 MR merge thường, không squash (ADR-0101 ghi squash).
- R-10: bản ghi chưa có cột cho job `deploy-eks`; hai pipeline `deploy-eks` đỏ sau merge !390 và !392 được ghi trong báo cáo,
  chưa xác định nguyên nhân.
- Sổ đo (`ledger.jsonl`) và file của người vận hành nằm ngoài repo (thư mục làm việc của phiên); báo cáo trích số từ đó.

## Chưa đo
- Số sau merge: cửa sổ 7 ngày kết thúc 2026-11-17. Chạy lại `scripts/dc/metrics.py run … --ledger …` sau ngày đó
  (nhớ `git fetch` trước).
- Không chạy E2E qua ingress cho 5 thay đổi.
