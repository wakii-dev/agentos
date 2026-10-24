# Show-me (dựng từ dữ liệu mẫu + kết quả mong đợi) — baseline k2 trên kind

> 2026-10-24 · kind `kind-agentos`, ingress `https://agentos.test:8443`, model thật (H100 vLLM) · code engine = `origin/ci` (`intake_from_example` / `intake_from_columns`, chưa sửa) · runner `.td-scratch/showme_run.py` · 3 lượt × golden v3 (23) + held-out v3 (24) · chấm bằng đúng luật bài thi teach-compose-v2 (`exam.grade`: 100% khớp file đầy đủ).
> Harness: reset bộ đếm rate-limit (uploads 50/ngày, sessions 100/giờ) **chỉ trên Redis kind** trước mỗi ca; lượt dính 429 đã loại và chạy bù. Không lượt nào bị loại ở bản cuối.

## Số đo (strict, pooled 3 lượt)

| Bộ | Lane P (Portal: mô tả cột → dựng) | Lane E (engine 1 phát) | So teach-compose-v2 k9c |
|---|---|---|---|
| Golden v3 | **10/69 = 0.145** | **10/69 = 0.145** | 0.290 |
| Held-out v3 | **0/72 = 0.000** | **0/72 = 0.000** | 0.167 |

Latency trung vị ~3–3.5 s/ca (rất nhanh, 1–2 lượt LLM).

## Nhóm lỗi (đếm theo lượt)

| Nhóm | Golden P | Golden E | Held-out P | Held-out E | Tầng |
|---|---|---|---|---|---|
| Bị lớp kiểm **từ chối** (fail-loud) — spec thiếu: lọc không điều kiện, nhóm không cột/phép, bước không nối, tham số thiếu | 29 | 6 + 25 build_failed | 41 | 6 + 27 build_failed | Extract (LLM điền spec) → Validation chặn đúng |
| DAG không chạy được trên file đầy đủ (`dag_not_runnable`) | 20 | 15 | 16 | 23 | Extract/wiring |
| Chạy nhưng sai kết quả (`fail`) | 10 | 13 | 15 | 16 | Extract (ý định) |
| Đạt | 10 | 10 | 0 | 0 | — |

Thông điệp từ chối phổ biến: "Bước lọc chưa có điều kiện…", "Bước nhóm cần chọn cột nhóm + phép tính", "Có một bước chưa được nối vào luồng…".

## Nhận định
1. Engine show-me hiện là extractor 1 phát thời v2, chưa từng được chỉnh theo bộ v3 → phần lớn bản nháp **thiếu** (bị chặn, không sai âm thầm — đúng harness).
2. Engine chỉ thấy `row_sample` **5 dòng** (`_intake_sampling.SAMPLE_ROW_LIMIT = 5`) của cả đầu vào lẫn kết quả mong đợi — cùng gốc G1 của teach-v2; held-out (bảng nhiều nhánh/đối soát) chịu nặng nhất.
3. Chưa dùng vòng sửa (`apply_fix_on_team`) và chưa đưa thông điệp từ chối ngược vào LLM — đây là hai đòn bẩy generic rẻ nhất.

## Đường dùng trên Portal
Xem `showme-baseline-wiring.md`: Portal hiện **không có** chỗ nạp "kết quả mong đợi" (slot `expected`); bản sửa tối thiểu đã code dở trong worktree này (ô nạp ở bước 2 sau cờ `intake.from_example`, API trả cờ cho FE).
