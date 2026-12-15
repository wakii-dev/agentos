# ams-inc-21-2-aegis — Stage 5 (E2E thật): kế hoạch + nháp ticket

> Trạng thái: **nháp, chưa thao tác ra ngoài**. Chưa deploy, chưa tạo ticket Jira. Mỗi bước có dấu 🔒 cần owner đồng ý trước (rules: deploy nhánh lên dev EKS dùng chung, ghi Jira, kết nối / PAT của người khác).
> Spec `docs/specs/ams-inc-21-2-aegis.html` thắng file này khi lệch (T-9, R-10, AD-5, §Verification).

## 0. Phần code của Stage 5 (đã làm trên nhánh)

- `wf_ams_inc_21_2` 1.0.0 `status: published` (fragment + pack W2; bản workflow này chưa từng lên ci nên giữ 1.0.0).
- W1-01 `s07c_action.allowed_targets` + `wf_ams_inc_21_2` (56 mục; 44 khoá `handoff_inputs` đều đã được workflow khai báo, 40 ô `handoff_only`; `promo_codes` không bắt buộc nên `widen_contracts` không đổi workflow nào khác). W1-01 giữ 1.143.0 (cao hơn ci 1.142.0, chưa merge).
- Test: `TESTED` ở `test_s3_w2_pack.py` về `{"wf_ams_inc_20_1"}`; ghim `("1.0.0", "published")` ở `test_ams_3068_inc212_pack.py`.

## 1. Điều kiện trước E2E

| # | Việc | Ai | 🔒 |
|---|---|---|---|
| 1 | Deploy nhánh lên dev EKS dùng chung (`./scripts/deploy-fast.sh api worker` từ cây chưa merge; ghi đè bản đang chạy của người khác; xem ci-agentos.frt.vn). Cần AWS profile `agentos-dev` còn hạn (lần chạy test-eks trước báo ECR login lỗi, đã qua) | owner chạy trong terminal của owner, hoặc owner đồng ý để agent chạy | 🔒 |
| 2 | Monitor test: thuộc bảng `ams_monitors` (vd. 39668 khaidd3, 66096 QuyenLT26, 71176 MoHN2), có tenant fptshop + PAT Jira fptshop, **quyền đọc Promotion ICT** (INC-02.1 từng 403 `IAMAPI:00403`), và phiên SSO Portal đang sống (người đó tự đăng nhập; phiên hết ~30 phút rỗi) | owner chọn người | 🔒 |
| 3 | Kết nối: `/mcp/credentials/workflows/wf_ams_inc_21_2.fptshop` phải `ready: true` (Jira đọc bằng PAT owner của workflow; boom + promotion đi `item_actor_sso`). Chỉ gắn PAT thuộc đúng chủ workflow; bị 403 thì dừng, không tìm đường vòng | owner | 🔒 |
| 4 | Ảnh bằng chứng: một ảnh PNG chụp màn hình boom (ảnh test cũ của INC-21.1 hoặc ảnh từ FADS-52227). Chưa có file trong repo: owner đưa đường dẫn | owner | |
| 5 | Chính sách duyệt không stale (`/admin/auto-approval/steps`) và bước duyệt của workflow mới có chính sách ở tenant fptshop (PHA 6.4) | agent kiểm, owner đặt | 🔒 nếu phải đặt |

Cách tạo ticket (memory đã kiểm): từ trang Jira đã đăng nhập (reqs.frt.vn), một lần `browser_run_code_unsafe`: `POST /rest/api/2/issue` (project FADS, issuetype id 10201, priority High, `customfield_11114 {name:<Monitor>}`, `customfield_10509 {id:"10429"}`) **rồi đính ảnh trong cùng lần gọi** (W1-01 quét ticket mới sau ~10 s; thiếu ảnh ⇒ `need_media`, ticket hỏng). Không dùng `labels`. Ticket test xong thì huỷ (transition id 301). Mỗi lượt dùng ticket MỚI.

## 2. Nháp ticket (chưa đăng)

Tiền tố `[AI TEST]`. Dữ liệu thật theo spec: SKU 00928156, shop 30411; KM-1126-0810 (hotsale), KM-1026-1422 (KM tháng), KM-1026-1455 (BH 1 đổi 1).

| Mã | Tiêu đề | Mô tả (rút gọn) | Ảnh | Mong đợi |
|---|---|---|---|---|
| E1 (ca 1, AD-5) | `[AI TEST] In boom giá thiếu KM Bảo hành 1 đổi 1` | `Shop 30411, SKU 00928156. Mã KM: KM-1126-0810, KM-1026-1422, KM-1026-1455. Boom giá in được nhưng thiếu dòng khuyến mãi.` | có | W1 → INC-21.2; s03 / s04 đọc cả ba mã; **đối chiếu từng phần tử `outputs[]` với `ams_boom_promo_outputs`** (AD-5); KM-1026-1455 ⇒ `promo_kind_not_on_boom` nếu bảng được thêm dòng loại BH 1 đổi 1, trước đó `unexplained` ⇒ PL Data |
| E2 (ca 2) | `[AI TEST] Hotsale đang in nhưng thiếu KM trên boom hotsale` | `Shop 30411, SKU 00928156. Mã KM: KM-1126-0810.` | có | không ra `boom_missing`; kết luận theo dữ liệu thật |
| E3 (ca 3, kịch bản 1) | `[AI TEST] Boom giá thiếu khuyến mãi (không ghi mã KM)` | `Shop 30411, SKU 00928156. Thiếu dòng KM trên boom.` | có | W1 hỏi requester **một lần** xin mã CTKM, giữ trạng thái, gắn Monitor |
| E4 (ca 4) | `[AI TEST] Boom thiếu KM mã không tồn tại` | `Shop 30411, SKU 00928156. Mã KM: KM-9999-9999.` | có | `promo_not_found` |
| E5 (ca 5) | `[AI TEST] [30411] Không in được boom hotsale` | `SKU 00928156, hotsale không in được boom.` (không nhắc KM) | có | W1 vẫn chuyển INC-21.1 (không sang INC-21.2) |
| E6 (kịch bản 3) | ticket như E2 nhưng **chưa gắn Monitor** | | có | phiếu duyệt gắn Monitor ⇒ chạy tiếp ngay sang UC, đúng một lượt UC |
| E7 (kịch bản 6) | ticket như E2 | | có | từ chối phiếu ⇒ không comment, không ghi Jira |

Kịch bản 4 (chat: một phiếu có ô Monitor, người hỏi có `ams.approver` tự duyệt) và 5 (sửa tay sau kết luận ⇒ không chạy lại; requester comment hoặc UC lên bản mới ⇒ chạy lại) làm trên chính E2 qua Portal, theo PHA 7 của playbook.

## 3. Bảng kết quả cần điền (mỗi kịch bản)

| Kịch bản | Ticket | run_id W1-01 | run_id UC (từng bước) | run_id W1-02 | id comment | id ảnh | Kết luận | Chữ kỹ thuật? | Ghi chú |
|---|---|---|---|---|---|---|---|---|---|

- Đọc ảnh + thẻ thật bằng sub-agent: không chữ kỹ thuật, thẻ chờ nói đúng nguyên nhân.
- Lấy run: `GET /bff/api/runs?limit=40` (lọc theo khoá ticket), chi tiết `GET /bff/api/runs/<id>` (`outputs_json` theo bước). Ghi cần `x-csrf-token` = cookie `__Host-agentos_csrf`.

## 4. Kiểm ánh xạ loại KM (AD-5), từ E1

1. Lấy `outputs_json` của `s03_get_promotion_by_code` / `s04_get_promotion_rules_by_code` (response thật, ngày chạy, run_id).
2. Mỗi phần tử `outputs[]` phải khớp **đúng một** dòng `ams_boom_promo_outputs`. Lệch ⇒ sửa dòng bảng, bump bảng + pack W2 + (nếu cần) golden, chạy lại golden, nhờ reviewer rà riêng phần chênh (G8), rồi điền `verified_against`.
3. Kiểm thêm hai giả định reviewer nêu (F-1, spec AD-13): `fromHour` / `toHour` là UTC; `lastModificationTime` của boom so với `creationTime` của cơ cấu.
4. Ghi kết quả vào spec §Design (run_id, ngày).

## 5. Điểm cần AMS xác nhận (đưa vào mô tả MR, không chặn E2E)

OQ-2, 4, 6, 7, 9, 10, 12; câu phản hồi requester từng kết luận; F-3 «boom giá + hotsale: đủ cả hai hay một trong hai»; F-2 đếm 20–30 vé INC-21.1 đã đóng có nhắc KM; hai ca VADS hoà 2–2 («mơ hồ»); P3 của rà độc lập (chữ kỹ thuật `ByOrder` / tên nhóm boom / nhãn «(8)» trong ghi chú cho PL Data; `updateBy` trong dữ liệu trung gian; hai chuỗi lỗi cấu hình ghi «INC-21.1»).

## 6. Dừng và hỏi

- Bất kỳ lỗi 403 / `awaiting_login` / `refused by hook` ⇒ dừng, báo owner, không tự gắn kết nối hay chạy lại nhiều lần.
- Không duyệt / từ chối phiếu của người khác; không merge; không bấm Play `deploy-eks`.
