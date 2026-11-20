# ams-inc-21-1-aegis — handoff: quay video HDSD INC-21.1 (khi SSO CI mở lại)

> Spec `docs/specs/ams-inc-21-1-aegis.html` · issue #2060 · trước đó #2051 (!474), #2059 (!479) — đã merge vào
> `ci`, deploy dev EKS (pipeline xanh 2026-11-13). Không có mật khẩu / token trong file này.

## Cập nhật 2026-11-14 (sau #2074)

| Hạng mục | Trạng thái |
|---|---|
| Workflow `wf_ams_inc_21_1.fptshop` **1.3.0** | #2074 (!496) đã merge vào `ci`, pipeline 57964 xanh: chat đọc shop / SKU trong ticket trước khi chạy (`x-agentos-derive` có `pattern`), thiếu thì form hỏi (`x-agentos-chat-required`); SKU 8 số |
| Đăng nhập SSO «FPTShop» | Đã chạy được trên CI (tài khoản AMS); token sống ~45 phút ⇒ đăng nhập lại ngay trước lượt chạy |
| W1 roster | Đã thêm tài khoản chạy vào `wk_ams_w1.fptshop` (audit `config-audit/ams-inc-21-1-aegis.md` #1) — lượt 1.2.0 `run_689b4e84048d4a5b` hỏng ở TargetForbidden |
| Lượt thật `run_df3d8999c2384cad` (1.3.0, FADS-51027) | `degraded`, 19/19 bước. Thẻ xác nhận tự điền shop 30258 + 2 SKU. `s00a…s00c` OK · `s01_get_boom_status` aegis **200** (0 dòng boom) · `s02_get_product_categories` **503** ring-balancer · `s03a` tồn kho 200 (rỗng) · `s03b…s05g` OK ⇒ kết luận «Chưa tra được». Chưa tới hand-off W1-02, **không ghi Jira** |
| Nguyên nhân 503 PIM | Upstream ci của `ict-pim-product-v2-node` trong aegis gọi thẳng host service thay vì Kong ICT CI. Sửa: aegis #237, MR !217 (pipeline xanh, mergeable) — **chờ Maintainer aegis merge** (tài khoản hiện tại không có quyền merge `main`), sau đó `kong-routes:deliver-ci` |
| Case thiếu thông tin | FADS-33283 («All shop», không SKU) ⇒ form hỏi shop + SKU (bắt buộc) — đúng |

### Bước tiếp
1. Maintainer aegis merge !217 → chờ `kong-routes:deliver-ci` xanh.
2. Đăng nhập SSO lại → chạy lại FADS-51027 (hoặc 1 ticket đang có boom để có kết luận rõ): kiểm `s02` 200, kết luận, hand-off W1-02 (lần kiểm đầu cho roster).
3. Quay video: 7 cảnh ở dưới + cảnh "thiếu thông tin" (FADS-33283, dừng ở form). Ra `docs/guide/videos/ams-inc-21-1/`.
4. Ghi `run_id` vào spec T-7 + 1 dòng changelog.

### Phát hiện, chờ quyết
- Ghi chú form nói «Em không tra được «FADS-…»» dù đã đọc được ticket (chỉ thiếu giá trị) — nên đổi chữ.
- Chat hiện nguyên lỗi kỹ thuật (`McpCallActivityError … request_id`) cho người dùng — nên mở tech-debt.
- `getBoomStatus` trả 0 dòng cho FADS-51027 hôm nay (ticket đóng từ 21/10) — dữ liệu đã đổi.
- Pack shipped lệch bản finish ở 11 workflow khác + 4 test đỏ có sẵn `test_s1d_finish` — #2075.

## Trạng thái (2026-11-13 tối)

| Hạng mục | Trạng thái |
|---|---|
| Workflow `wf_ams_inc_21_1.fptshop` 1.2.0 | Đã deploy trên `ci-agentos.frt.vn` (= cụm dev EKS), `published`, pack sync W1/W2 `synced` |
| Quyền aegis Console CI (UC-AO-001) | Đủ: `jira`, `jira-files`, `jira-write`, `jira-files-write`, `ict-boom-read`, `ict-pim-category-read` (audit `config-audit/ams-inc-21-1-aegis.md` #1) |
| AD-7…AD-11 | Đã chốt (spec Changelog 2026-11-13) |
| Chat KB → INC-21.1 | **Đã kiểm**: câu có mã ticket ⇒ thẻ "Xác nhận … bấm Đồng ý"; câu không có mã ticket ⇒ form xin Mã ticket Jira (intent `workflow:wf_ams_inc_21_1.fptshop`, tier `intent`) |
| Chạy thật (T-7) | **Chưa**: đăng nhập bằng mật khẩu ⇒ 409 "chỉ nhận yêu cầu từ tài khoản công ty" (đúng AD-8). Cần SSO «FPTShop» |
| Báo cáo end user | Đã gửi chatbot: datnm11 và group AMS-ICT (tag thanhntq2) |
| Ban đêm | CI tắt ⇒ quay video khi CI + SSO mở lại |

## Chuẩn bị trước khi quay
1. Mở `https://ci-agentos.frt.vn`, **đăng nhập nút «FPTShop»** (SSO công ty) bằng tài khoản có `ams.operator` + đã khai PAT Jira.
2. Chọn 1 ticket FADS **đang mở** về không in được boom (ticket đã đóng chỉ phản ánh dữ liệu hôm nay). Dự phòng: FADS-51027, FADS-48625.
3. Che tên người / mã nhân viên thật khi quay (skill `hdsd-video` tự mask).

## Kịch bản video (≈ 2–3 phút)
| Cảnh | Thao tác | Lời thoại gợi ý |
|---|---|---|
| 1. Mở đầu | Màn hình chat KB | "Shop báo không in được boom giá, hotsale hay cấu hình — hỏi trợ lý ngay trong chat." |
| 2. Hỏi | Gõ: `FADS-xxxxx shop báo không in được boom giá` | "Chỉ cần nêu mã ticket và lỗi." |
| 3. Xác nhận | Thẻ "Xác nhận không in được boom… bấm Đồng ý" → **Đồng ý** | "Trợ lý nhận đúng loại lỗi, bấm Đồng ý để kiểm." |
| 4. Kết quả | Bảng từng SKU: nhóm boom có / thiếu, giá, CTKM hotsale, kho cần xét (010 / 060), tồn, "Cập nhật boom … (trước khi tạo ticket X giờ)", kết luận | "Trợ lý tra boom trên In Bom, ngành hàng PIM, tồn kho theo kho của shop." |
| 5. Hướng xử lý | Câu phản hồi: hướng dẫn in lại (8b) / xin bổ sung (8a) / chuyển đội Dữ liệu hoặc RSA (PL ICT1) kèm ảnh bằng chứng | "Ba hướng: shop tự in lại, bổ sung thông tin, hoặc chuyển đội kỹ thuật kèm bằng chứng." |
| 6. Ghi ticket | Chỉ minh hoạ bước chờ duyệt — **không bấm duyệt** trên ticket thật | "Trợ lý chỉ đọc; ghi lên ticket khi có người duyệt." |
| 7. Mẹo | Câu không có mã ticket ⇒ form xin Mã ticket | "Thiếu mã ticket, trợ lý sẽ hỏi lại." |

Câu chat **không** vào INC-21.1 (chủ ý): boom in sai giá, noti boom, boom tràn / xoay.

## Sau khi quay
- Ghi `run_id` vào §Verification của spec (T-7) — kiểm aegis 200, kết luận, `data_age_hours`, đội + người (ThaoPTT32 / VanLTB8).
- Video ra `docs/guide/videos/ams-inc-21-1/` (16:9 + 9:16), cập nhật user guide VN/EN nếu thêm màn hình.
- T-8: dry-run 20–30 ticket FADS đã đóng (+ đo ngưỡng AD-9 > 5 %).

## Việc nhỏ còn mở
- Form xin thông tin lặp câu "Để trống, em tự lấy từ «Mã ticket Jira»" 2 lần (tầng chung, chưa kiểm case khác).
- Tuỳ chọn: cho chat chỉ với shop + SKU (bỏ bắt buộc mã ticket) — cần B quyết.
- Ngoài repo: phiếu security UAT/Prod cho 6 server; R5 masterdata report; R3 ổn định API tồn kho; OQ-12 workbook; AMS xác nhận người đội Dữ liệu / RSA.
