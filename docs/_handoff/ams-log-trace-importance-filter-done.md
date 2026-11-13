# ams-log-trace — chỉ log quan trọng (#1875) — done

> Spec `docs/specs/ams-log-trace-worker.html` bản 2.6 · nhánh `feat/1875-ams-log-trace-worker` · 2026-11-06

## Vì sao
B 06/11: "chỗ lấy log thao tác cần phải lọc những log quan trọng thôi, những log GET thông tin hay
đơn hàng cần đánh giá lại". Lượt CI `run_d059d02178d84a61` (1.4.0): chỉ lượt xem, 44 dòng lọc.
Gốc: "thao tác chính" dựa vào `is_user_action` (ai gọi), không phải "có đổi trạng thái không"
— POST `check-bill` (tính tiền thử) mang `is_user_action=true` nên vẫn được liệt kê; lượt xem
bị gộp chung "dòng hệ thống".

## Thay đổi (harness: Validation + Context — dữ liệu, không code nền tảng)
| File | Thay đổi |
|---|---|
| `services/runtime/workforce_seed/packs/ams-log-trace.json` | `log_action_catalog` 1.2.0 → **1.3.0**: cột `importance` (change 36 · key_read 1 · view 8 · system 12). `wf_ams_log_trace` 1.4.0 → **1.5.0**: `s07a_shown` (định nghĩa duy nhất) lấy thao tác chính = inbound + method + path và (change \| key_read \| chưa định danh \| lỗi ≥ 400 không phải view); ô `importance` rỗng (nhật ký đã lưu bởi bản cũ) ⇒ xét `is_user_action`; thêm `view_rows`, `view_employees`. `s06_conclusion`: fact `view_rows`, tách "chỉ có lượt xem" / "chỉ có dòng hệ thống tự ghi nhận". `s07_reply`: lượt xem = MỘT tóm tắt "lượt xem/tra cứu: N của <mã NV>". Bảng kết quả: cột "Mức quan trọng" ở nhật ký, `view_rows` ở kết luận. |
| `tools/mcp_mock/fixtures/ict-log-read.json` | mốc `00000TEST00000008` (lẫn: xem đơn, check-bill, continue-buying, huỷ đơn, xem lại). |
| `services/tests/fixtures/workflow_golden/wf_ams_log_trace.jsonl` | ca mới `mixed_only_important_actions_listed`; `only_views_no_main_action` ghim nguyên câu trả lời + `view_rows`; 4 câu trả lời cũ đổi chữ phần "Đã lọc" (15 ca). |
| `services/tests/test_ams_log_trace_{pack,real_shape,golden}.py` | test từ vựng/nhất quán `importance`, phiên bản; lượt xem không bao giờ là thao tác chính; dòng đã lưu không có `importance`; lý do kết luận; golden lẫn/chỉ xem. |
| `docs/specs/ams-log-trace-worker.html` | Changelog 2.6, §Design "Mức quan trọng của thao tác" (bảng đánh giá lại), §Tasks T-R/T-3/T-5, Reviewer Log Pass 3. |

## Hợp đồng
- `log_action_catalog` thêm cột `importance: string` ∈ {change, key_read, view, system} (sau `is_user_action`).
- `s07a_shown.rows_derived.0`: thêm `inb`, `views`, `view_rows:int`, `view_employees:str` (", "-joined, sorted).
- `s06_conclusion.decisions.0.view_rows:int`. Kết luận vẫn 1 trong tập cũ (`no_action_in_log` có 2 lý do).

## Kiểm (local, `--noconftest`)
- 6 file (log-trace pack/golden/real_shape + path_template_lookup + pack_deploy_env + ict_log_library_defs): **138 passed**.
- Golden offline: 15/15 strict, decision_strict 1.0, evidence 1.0, 0 write, 0 PII.
- Đỏ khi gỡ: đưa `s07a_shown.cand` về `is_user_action` ⇒ 5 test đỏ (golden R-8 gate, saved reply, only-views, mixed, unit view-never-main). Đã khôi phục.
- ruff sạch; `scripts/secret-scan.sh` trên file đổi: CLEAN.

## Chưa kiểm
Chưa kiểm: test PG (`scripts/test-eks.sh`), deploy, golden qua ingress, lượt CI trên đơn thật — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước merge (Python thay đổi = chỉ dữ liệu pack/test, không code runtime). Senior review G8 chưa chạy.

## Câu hỏi cho B / người duyệt bảng
- `GET /api/v1/order/continue-buying/{orderCode}` = key_read (nút "Tiếp tục đơn hàng"); nếu endpoint ghi giỏ thì đúng ra là change — cả hai đều là thao tác chính.
- `POST /api/v1/payment/check-bill` (2 service) = view (POST chỉ tính tiền) — đây là dòng duy nhất đổi hành vi câu trả lời.
- Bảng nhật ký `s04c_timeline` (căn cứ) vẫn giữ đủ mọi dòng, chỉ thêm cột "Mức quan trọng" — nếu B muốn ẩn lượt xem cả ở bảng thì là thay đổi riêng.
