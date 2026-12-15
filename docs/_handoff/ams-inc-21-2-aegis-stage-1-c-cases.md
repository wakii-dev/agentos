# ams-inc-21-2-aegis — Stage 1 (agent C): dữ liệu mock tổng hợp và bảng ca (2026-12-11)

> Đọc trước khi viết golden `wf_ams_inc_21_2` (Stage 2). Spec `docs/specs/ams-inc-21-2-aegis.html` thắng file này khi lệch. File này do bộ đánh giá tham chiếu sinh ra từ chính dữ liệu mock (đọc qua `tools.mcp_mock.resolve_output`), rồi đối chiếu với nhãn viết tay: 88 ca, 0 ca lệch.

## 1. Việc đã làm

ADD-only vào `fixture_overrides` của bốn tool; hợp đồng (`input_schema`, `output_schema`, tên tool, `fixtures.default`) không đổi. Thêm một dòng cuối mảng `_comment` ở mỗi file. Dữ liệu 100% tổng hợp: shop 99911 / 99912, SKU 99000121…99000148, mã `KM-99cc-nnnn`, `updateBy` dạng `NV-MOCK-9xx`.

| File | Tool | Khoá thêm | Dạng khoá |
|---|---|---|---|
| `ict-boom-read.json` | `getBoomStatus` | 19 | `shop\|sku` |
| `ict-boom-read.json` | `getProductBySku` | 16 | `sku` |
| `ict-promotion-read.json` | `getPromotionByCode` | 62 | `promotionCode` |
| `ict-promotion-read.json` | `getPromotionRulesByCode` | 62 | `promotionCode` |

## 2. Quy ước chung

- **Giờ tạo ticket giả định** (golden đặt `created`): `2026-12-07T10:00:00.000+0700` = 03:00 UTC. Mọi nhãn «hiệu lực» tính theo mốc này. Mock không biết giờ ticket, nên golden mà đổi `created` thì phải đổi nhãn.
- ICT không có offset = UTC (owner 14/11). Ngày so theo giờ VN.
- **`fromHour` / `toHour` đọc là cửa sổ UTC** (cách SR-23.2: so với giờ UTC trong ngày của ticket = 03:00). Các ca mà cách đọc «giờ VN» (10:00) cho kết quả khác được đánh dấu PHỤ THUỘC CÁCH ĐỌC; chọn một cách rồi bỏ ca còn lại khỏi golden.
- Khoảng ngày / giờ là **khoảng đóng** (bằng biên ⇒ trong khoảng).
- Nhóm requester nêu (`want`): ghi ở cột đầu vào; không ghi = không nêu (đủ nếu có `BoomGia` hoặc `BoomGia_Hotsale`).
- Thứ tự ưu tiên chọn kết luận ticket (bảng `ams_w2_conclusions` đề xuất): unexplained 1 · excluded_by_hotsale 2 · need_info 3 · promo_not_found 4 · promo_not_in_effect 5 · shop_not_applied 6 · sku_not_in_promo 7 · promo_kind_not_on_boom 8 · boom_data_stale 9 · boom_missing 10. Spec chỉ ghi «4 … 9» cho sáu kết luận; mock gán theo số luật. Luật «có dòng cần đội ⇒ giao đội» của INC-21.1 không mô phỏng ở đây.
- Cờ trong cột dòng: `PIM` pim_found · `B` in_boom · `G` boom_group_ok · `P` promo_found · `E` in_effect · `S` shop_ok · `K` sku_scope (L listed, X excluded, N not_listed, U unknown) · `T` boom_kind (on / unk) · `H` excluded_by_hotsale · `D` boom_stale. `?` = không xác định được từ dữ liệu.
- `boom_kind` theo **giả thuyết tên trường** của spec (AD-5): giá gạch = `discount > 0`; tặng PMH = `couponCode` hoặc `giftCode` không rỗng; trả góp 0% = `installmentConditions` không rỗng. Bảng `ams_boom_promo_outputs` chưa có dòng `on_boom = false` nào nên `not_on_boom` chưa đạt được; «BH 1 đổi 1» (`qualifierCode "3"`, chỉ `quantity`) là phần tử tượng trưng.
- Số lời gọi mong đợi mỗi ticket: `getBoomStatus` = `getProductBySku` = số SKU; `getPromotionByCode` = `getPromotionRulesByCode` = số mã khác nhau. Quá 10 SKU hoặc 5 mã ⇒ need_info, 0 lời gọi, không cần dữ liệu mock.
- Mọi cặp (shop, SKU) không có trong bảng dưới rơi vào `fixtures.default` (SKU 99000100, đủ ba nhóm). Golden chỉ dùng cặp có trong bảng.

## 3. SKU (phía boom và PIM)

Khoá boom `99911|<sku>` (trừ ghi chú), khoá PIM `<sku>`.

| SKU | Boom | PIM | Mô tả |
|---|---|---|---|
| `99000131` | có | có | chuẩn: BoomCauHinh + BoomGia, không hotsale, boom cập nhật 06/12 13:05Z |
| `99000132` | totalCount 0 | có | không có trong boom của shop (totalCount 0) |
| `99000133` | có | có | chỉ BoomCauHinh (giá 0): thiếu cả BoomGia lẫn BoomGia_Hotsale |
| `99000134` | có | có | có BoomGia_Hotsale nhưng thiếu BoomGia; hotsale KM-9910-0004 |
| `99000135` | có | có | đủ ba nhóm; hotsale KM-9910-0004 |
| `99000136` | có | có | như 131 nhưng boom cập nhật cũ hơn (01/12 01:00Z): dùng cho 2×2 và boom_stale |
| `99000137` | có | có | như 131 (SKU thứ hai không nằm trong itemInputs của KM-9905-0004) |
| `99000139` | có | có | boom KHÔNG có lastModificationTime và priceChangeDate (trường vắng) |
| `99000140` | có | `{}` | boom ổn, PIM trả {} (SKU không có trên PIM ⇒ need_info) |
| `99000141` | có | có | hotsale đang in = KM-9910-0001 (H1) |
| `99000142` | có | có | hotsale đang in = KM-9910-0002 (H2, không bị mã nào trong bộ loại trừ) |
| `99000143` | có | có | hotsale đang in = chính mã đang xét KM-9907-0003 |
| `99000144` | totalCount 0 | `{}` | không có trong boom VÀ không có trên PIM (need_info đứng trước boom_missing) |
| `99000145` | lỗi 503 | có | getBoomStatus lỗi 503 (hệ thống tạm ngừng); PIM ổn |
| `99000146` | lỗi 403 | có | getBoomStatus lỗi 403 forbidden; PIM ổn |
| `99000148` | có | có | dạng FADS-52227: hotsale đang in KM-9912-0001 |
| `99000121` | có | sẵn có (lỗi) | TÁI DÙNG PIM 503 sẵn có (#2406); thêm boom ổn cho shop 99911 |
| `99000123` | có | sẵn có (lỗi) | TÁI DÙNG PIM 403 sẵn có (#2406); thêm boom ổn cho shop 99911 |
| `99000131` (shop 99912) | có (khoá `99912\|99000131`) | có | như 99000131, dùng cho ticket của shop 99912 (ca d6) |

## 4. Mã CTKM (hai tool cùng khoá `promotionCode`)

`creationTime` mặc định `2026-11-25T02:00:00Z` (sớm hơn mọi boom); lớp 9906, 9908, 9911 đặt khác để phân biệt `boom_stale`. Hiệu lực mặc định: `2026-11-30T17:00:00` → `2026-12-31T16:59:59` (không offset), giờ `00:00`–`23:59`, mọi shop, mọi SKU, đầu ra giá gạch.

| Mã | Dữ kiện |
|---|---|
| `KM-9901-0001` | mọi điều kiện đạt: hiệu lực cả tháng 12, mọi shop, mọi SKU, giá gạch, creationTime sớm, không loại trừ |
| `KM-9902-0001` | hết hạn hôm trước: toDate 2026-12-06T16:59:59 không offset (UTC = 06/12 23:59:59 VN) |
| `KM-9902-0002` | chưa tới: fromDate 08/12 00:00 +07:00 |
| `KM-9902-0003` | hết hạn trước giờ tạo 1 phút: toDate 07/12 09:59 +07:00 |
| `KM-9902-0004` | BIÊN: toDate = đúng giờ tạo ticket 07/12 10:00 +07:00 (đóng khoảng ⇒ còn hiệu lực) |
| `KM-9902-0005` | hết sau giờ tạo 1 phút: toDate 07/12 10:01 +07:00 |
| `KM-9902-0006` | BẪY không offset: toDate 2026-12-07T03:01:00 = UTC ⇒ 10:01 VN ⇒ còn hiệu lực (đọc nhầm là giờ VN thì ra hết hạn) |
| `KM-9902-0007` | không offset: toDate 2026-12-07T02:59:00 = UTC ⇒ 09:59 VN ⇒ hết hạn (khuôn KM-MOCK-09) |
| `KM-9902-0008` | BIÊN: fromDate = đúng giờ tạo 07/12 10:00 +07:00 (đóng khoảng ⇒ đã hiệu lực) |
| `KM-9902-0009` | bắt đầu sau giờ tạo 1 phút: fromDate 07/12 10:01 +07:00 |
| `KM-9902-0010` | ngày trần (không giờ) 2026-12-01 … 2026-12-07: ngày cuối trùng ngày tạo ticket ⇒ còn hiệu lực (theo ngày lịch, như KM-MOCK-22) |
| `KM-9902-0011` | ngày trần 2026-12-01 … 2026-12-06: hết hôm trước ⇒ hết hạn |
| `KM-9902-0012` | NGOÀI BẢNG: fromDate không đọc được (chuỗi chữ). Spec §Dữ kiện không định nghĩa in_effect khi ngày hỏng; SR-23.2 coi là «không đối chiếu» |
| `KM-9903-0001` | fromHour / toHour null ⇒ cả ngày ⇒ hiệu lực |
| `KM-9903-0002` | khung 11:00-12:00: ngoài giờ theo cả hai cách đọc (UTC 03:00, VN 10:00) ⇒ ngoài hiệu lực |
| `KM-9903-0003` | BIÊN đầu: khung 03:00-23:59. UTC 03:00 = đúng biên đầu (đóng ⇒ trong); VN 10:00 cũng trong ⇒ hiệu lực cả hai cách đọc |
| `KM-9903-0004` | BIÊN cuối: khung 00:00-10:00. VN 10:00 = đúng biên cuối (đóng ⇒ trong); UTC 03:00 cũng trong ⇒ hiệu lực cả hai cách đọc |
| `KM-9903-0005` | khung 10:01-23:59: trượt biên 1 phút theo VN (10:00 < 10:01) và UTC 03:00 cũng ngoài ⇒ ngoài hiệu lực cả hai cách đọc |
| `KM-9903-0006` | PHỤ THUỘC CÁCH ĐỌC: khung 00:00-09:59. Giờ là cửa sổ UTC (SR-23.2): 03:00Z trong ⇒ hiệu lực. Đọc là giờ VN: 10:00 > 09:59 ⇒ ngoài |
| `KM-9903-0007` | định dạng H:mm một chữ số, khung 8:00-9:00 (khuôn KM-MOCK-06): ngoài giờ cả hai cách đọc ⇒ ngoài hiệu lực |
| `KM-9903-0008` | PHỤ THUỘC CÁCH ĐỌC: khung 02:00-04:00. Cửa sổ UTC: 03:00Z trong ⇒ hiệu lực. Đọc là giờ VN: 10:00 ngoài |
| `KM-9904-0001` | shopConditions chỉ có shop 99912 ⇒ shop 99911 không áp dụng |
| `KM-9904-0002` | shopConditions có shop 99911, khoảng ngày của dòng phủ giờ tạo ⇒ áp dụng |
| `KM-9904-0003` | shop 99911 có trong danh sách nhưng khoảng ngày của dòng đã hết (đến 05/12) ⇒ không áp dụng |
| `KM-9904-0004` | hai shop 99912 và 99911 ⇒ áp dụng cho 99911 (không chỉ xét dòng đầu) |
| `KM-9904-0005` | dòng shop 99911 không có khoảng ngày riêng ⇒ áp dụng (khuôn KM-MOCK-21) |
| `KM-9905-0001` | itemInputs chỉ có itemCode 99000149 ⇒ SKU khác = not_listed |
| `KM-9905-0002` | itemInputs rỗng (mọi SKU) nhưng itemInputExcludes = [99000131] ⇒ 131 excluded; SKU khác listed |
| `KM-9905-0003` | itemInputs chỉ theo ngành / thương hiệu (không có itemCode) ⇒ sku_scope unknown (OQ-4) |
| `KM-9905-0004` | itemInputs liệt kê rõ 99000131 và 99000136 ⇒ hai SKU này listed, SKU khác not_listed |
| `KM-9905-0005` | itemInputs hỗn hợp: itemCode khác (149) + một dòng theo ngành hàng ⇒ SKU không có trong danh sách itemCode nhưng còn dòng ngành ⇒ unknown |
| `KM-9905-0006` | SKU 99000131 vừa nằm trong itemInputs vừa nằm trong itemInputExcludes ⇒ excluded (loại trừ thắng) |
| `KM-9906-0001` | loại GIÁ GẠCH: outputs[].discount = 300000 > 0 ⇒ on_boom (creationTime muộn ⇒ phân biệt qua boom_data_stale) |
| `KM-9906-0002` | loại TẶNG PMH qua couponCode ⇒ on_boom |
| `KM-9906-0003` | loại TẶNG PMH qua giftCode ⇒ on_boom |
| `KM-9906-0004` | loại TRẢ GÓP 0%: installmentConditions không rỗng (getPromotionByCode), outputs[] rỗng ⇒ on_boom nhờ installmentConditions |
| `KM-9906-0005` | «BH 1 đổi 1» tượng trưng: outputs[] chỉ có qualifierCode + quantity, không discount / coupon / gift, không trả góp ⇒ unknown |
| `KM-9906-0006` | outputs[] rỗng, installmentConditions rỗng ⇒ unknown |
| `KM-9906-0007` | HỖN HỢP: outputs[] gồm một phần tử giá gạch + một phần tử BH ⇒ có ít nhất một phần tử on_boom ⇒ on_boom |
| `KM-9906-0008` | phần tử có trường nhưng giá trị rỗng: discount 0, couponCode "", giftCode null ⇒ không khớp loại nào ⇒ unknown |
| `KM-9907-0001` | promotionExcludes chứa KM-9910-0001 kiểu ByOrder (khuôn SR-23.2) |
| `KM-9907-0002` | promotionExcludes chứa KM-9910-0001 kiểu ByProduct (OQ-12: SR-23.2 coi ByProduct là «không đối chiếu» / không kết luận) |
| `KM-9907-0003` | promotionExcludes chứa CHÍNH mã này (KM-9907-0003): với SKU 143 (hotsale = chính mã) ⇒ hotsale = mã đang xét ⇒ không tính loại trừ |
| `KM-9907-0004` | hai dòng loại trừ: KM-9910-0009 (ByOrder) rồi KM-9910-0001 (ByProduct, dòng thứ hai) ⇒ phải duyệt cả danh sách |
| `KM-9907-0005` | loại trừ hotsale ByOrder nhưng outputs[] là BH (unknown) ⇒ boom_kind = unknown ⇒ luật 8 không khớp (AD-6) |
| `KM-9908-0001` | creationTime 06/12 13:30Z > boom 131 (13:05Z) ⇒ stale |
| `KM-9908-0002` | creationTime 06/12 12:00Z < boom 131 (13:05Z) ⇒ không stale (ca đối chứng ngược) |
| `KM-9908-0003` | BIÊN: creationTime = 06/12 13:05Z = boom 131 ⇒ không stale (so sánh nghiêm <) |
| `KM-9908-0004` | creationTime 03/12 02:00Z: stale với boom 136 (01/12), không stale với boom 131 (06/12) ⇒ dùng cho 2×2 |
| `KM-9909-0001` | mã không tồn tại: 200, code null, mọi danh sách rỗng (khuôn KM-MOCK-99) |
| `KM-9909-0003` | getPromotionByCode trả code KHÁC mã đã hỏi (KM-9909-0099) ⇒ promo_found = false |
| `KM-9909-0004` | trả code viết thường km-9909-0004 ⇒ so sánh chuẩn hoá chữ hoa ⇒ promo_found = true |
| `KM-9909-0010` | getPromotionByCode lỗi 503; getPromotionRulesByCode vẫn trả dữ liệu ⇒ lookup_ok = false |
| `KM-9909-0011` | getPromotionRulesByCode lỗi 503; getPromotionByCode vẫn trả dữ liệu ⇒ lookup_ok = false |
| `KM-9909-0012` | CẢ HAI tool trả 403 có chuỗi IAMAPI:00403 (Monitor không có quyền đọc Promotion, như INC-02.1 E2E 30/11) |
| `KM-9911-0001` | NHIỀU LỖI CÙNG LÚC: hết hạn + shop 99912 + SKU 149 + loại trừ hotsale ByOrder + creationTime muộn ⇒ luật 4 thắng |
| `KM-9911-0002` | còn hiệu lực nhưng shop 99912 + SKU 149 + loại trừ hotsale + muộn ⇒ luật 5 thắng |
| `KM-9911-0003` | hiệu lực + shop ok + SKU 141 bị loại trừ + loại trừ hotsale + muộn ⇒ luật 6 thắng |
| `KM-9911-0004` | mọi điều kiện đạt, giá gạch, loại trừ hotsale ByOrder + creationTime muộn (stale) ⇒ luật 8 đứng trước luật 9 |
| `KM-9912-0001` | dạng CTKM hotsale đang in của FADS-52227: giá gạch; hotsale của SKU 148 = chính mã này |
| `KM-9912-0002` | dạng CTKM tháng của FADS-52227: giá gạch |
| `KM-9912-0003` | dạng CTKM «BH 1 đổi 1» của FADS-52227: outputs[] chỉ qualifierCode + quantity ⇒ unknown |

## 5. Bảng ca

Cột «Dòng» liệt kê từng cặp SKU × mã (SKU lớn trước, mã theo thứ tự ticket, mã lặp đã bỏ). Cột «Khoá» là khoá override đã thêm mà ca đụng tới.

### a · boom_missing (SKU không có boom, hoặc thiếu nhóm requester nêu)

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `a1` | shop 99911 · SKU 99000132 · mã KM-9901-0001 | 132×9901-0001: PIM1 B0 G0 P1 E1 S1 K=L T=on H0 D? ⇒ `boom_missing` | `boom_missing` | 1/1/1/1 | boom `99911\|99000132`<br>PIM `99000132`<br>mã `KM-9901-0001` | SKU không có trong boom (totalCount 0) |
| `a2` | shop 99911 · SKU 99000133 · mã KM-9901-0001 | 133×9901-0001: PIM1 B1 G0 P1 E1 S1 K=L T=on H0 D0 ⇒ `boom_missing` | `boom_missing` | 1/1/1/1 | boom `99911\|99000133`<br>PIM `99000133`<br>mã `KM-9901-0001` | có boom nhưng chỉ BoomCauHinh: thiếu cả BoomGia và BoomGia_Hotsale |
| `a3` | shop 99911 · SKU 99000131 · mã KM-9901-0001 · nhóm nêu `BoomGia_Hotsale` | 131×9901-0001: PIM1 B1 G0 P1 E1 S1 K=L T=on H0 D0 ⇒ `boom_missing` | `boom_missing` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9901-0001` | requester nêu «boom hotsale»; boom có BoomGia, thiếu BoomGia_Hotsale |
| `a3c` | shop 99911 · SKU 99000131 · mã KM-9901-0001 · nhóm nêu `BoomGia` | 131×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9901-0001` | đối chứng a3: requester nêu «boom giá»; 131 có BoomGia ⇒ boom_group_ok |
| `a4` | shop 99911 · SKU 99000134 · mã KM-9901-0001 · nhóm nêu `BoomGia` | 134×9901-0001: PIM1 B1 G0 P1 E1 S1 K=L T=on H0 D0 ⇒ `boom_missing` | `boom_missing` | 1/1/1/1 | boom `99911\|99000134`<br>PIM `99000134`<br>mã `KM-9901-0001` | requester nêu «boom giá»; boom chỉ có BoomGia_Hotsale, thiếu BoomGia |
| `a4c` | shop 99911 · SKU 99000134 · mã KM-9901-0001 · nhóm nêu `BoomGia_Hotsale` | 134×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000134`<br>PIM `99000134`<br>mã `KM-9901-0001` | đối chứng a4: requester nêu «boom hotsale»; 134 có BoomGia_Hotsale |
| `a4d` | shop 99911 · SKU 99000134 · mã KM-9901-0001 | 134×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000134`<br>PIM `99000134`<br>mã `KM-9901-0001` | đối chứng a4: requester không nêu nhóm ⇒ BoomGia hoặc BoomGia_Hotsale là đủ |
| `a5` | shop 99911 · SKU 99000135 · mã KM-9901-0001 · nhóm nêu `BoomGia_Hotsale` | 135×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000135`<br>PIM `99000135`<br>mã `KM-9901-0001` | đủ ba nhóm, requester nêu hotsale |
| `a5b` | shop 99911 · SKU 99000135 · mã KM-9901-0001 · nhóm nêu `BoomGia` | 135×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000135`<br>PIM `99000135`<br>mã `KM-9901-0001` | đủ ba nhóm, requester nêu boom giá |

### b · promo_not_found

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `b1` | shop 99911 · SKU 99000131 · mã KM-9909-0001 | 131×9909-0001: PIM1 B1 G1 P0 ⇒ `promo_not_found` | `promo_not_found` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9909-0001` | mã không tồn tại: 200, code null |
| `b2` | shop 99911 · SKU 99000131 · mã KM-9909-0003 | 131×9909-0003: PIM1 B1 G1 P0 ⇒ `promo_not_found` | `promo_not_found` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9909-0003` | tool trả code KHÁC mã đã hỏi (KM-9909-0099) |
| `b3` | shop 99911 · SKU 99000131 · mã KM-9909-0004 | 131×9909-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9909-0004` | tool trả code viết thường km-9909-0004 ⇒ so chữ hoa ⇒ tìm thấy |

### c · promo_not_in_effect (ngày + giờ hiệu lực, kể cả biên)

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `c01` | shop 99911 · SKU 99000131 · mã KM-9902-0001 | 131×9902-0001: PIM1 B1 G1 P1 E0 S1 K=L T=on H0 D0 ⇒ `promo_not_in_effect` | `promo_not_in_effect` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0001` | hết hạn hôm trước (toDate không offset = UTC) |
| `c02` | shop 99911 · SKU 99000131 · mã KM-9902-0002 | 131×9902-0002: PIM1 B1 G1 P1 E0 S1 K=L T=on H0 D0 ⇒ `promo_not_in_effect` | `promo_not_in_effect` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0002` | chưa tới (fromDate 08/12 +07:00) |
| `c03` | shop 99911 · SKU 99000131 · mã KM-9902-0003 | 131×9902-0003: PIM1 B1 G1 P1 E0 S1 K=L T=on H0 D0 ⇒ `promo_not_in_effect` | `promo_not_in_effect` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0003` | hết 09:59 ngày tạo, trước giờ tạo 1 phút |
| `c04` | shop 99911 · SKU 99000131 · mã KM-9902-0004 | 131×9902-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0004` | BIÊN: hết đúng 10:00 = giờ tạo ⇒ còn hiệu lực (khoảng đóng) |
| `c05` | shop 99911 · SKU 99000131 · mã KM-9902-0005 | 131×9902-0005: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0005` | hết 10:01, sau giờ tạo 1 phút |
| `c06` | shop 99911 · SKU 99000131 · mã KM-9902-0006 | 131×9902-0006: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0006` | BẪY: toDate 03:01 không offset = UTC ⇒ 10:01 VN ⇒ còn hiệu lực |
| `c07` | shop 99911 · SKU 99000131 · mã KM-9902-0007 | 131×9902-0007: PIM1 B1 G1 P1 E0 S1 K=L T=on H0 D0 ⇒ `promo_not_in_effect` | `promo_not_in_effect` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0007` | toDate 02:59 không offset = UTC ⇒ 09:59 VN ⇒ hết hạn |
| `c08` | shop 99911 · SKU 99000131 · mã KM-9902-0008 | 131×9902-0008: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0008` | BIÊN: bắt đầu đúng 10:00 ⇒ đã hiệu lực |
| `c09` | shop 99911 · SKU 99000131 · mã KM-9902-0009 | 131×9902-0009: PIM1 B1 G1 P1 E0 S1 K=L T=on H0 D0 ⇒ `promo_not_in_effect` | `promo_not_in_effect` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0009` | bắt đầu 10:01, sau giờ tạo 1 phút |
| `c10` | shop 99911 · SKU 99000131 · mã KM-9902-0010 | 131×9902-0010: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0010` | ngày trần đến 07/12 ⇒ còn hiệu lực (ngày lịch) |
| `c11` | shop 99911 · SKU 99000131 · mã KM-9902-0011 | 131×9902-0011: PIM1 B1 G1 P1 E0 S1 K=L T=on H0 D0 ⇒ `promo_not_in_effect` | `promo_not_in_effect` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0011` | ngày trần đến 06/12 ⇒ hết hạn |
| `c12` | shop 99911 · SKU 99000131 · mã KM-9902-0012 | 131×9902-0012: PIM1 B1 G1 P1 E? S1 K=L T=on H0 D0 ⇒ `UNDEFINED(in_effect)` | `UNDEFINED(in_effect)` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9902-0012` | NGOÀI BẢNG: fromDate không đọc được |
| `c13` | shop 99911 · SKU 99000131 · mã KM-9903-0001 | 131×9903-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9903-0001` | fromHour / toHour null ⇒ cả ngày |
| `c14` | shop 99911 · SKU 99000131 · mã KM-9903-0002 | 131×9903-0002: PIM1 B1 G1 P1 E0 S1 K=L T=on H0 D0 ⇒ `promo_not_in_effect` | `promo_not_in_effect` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9903-0002` | khung 11:00-12:00: ngoài cả hai cách đọc |
| `c15` | shop 99911 · SKU 99000131 · mã KM-9903-0003 | 131×9903-0003: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9903-0003` | BIÊN đầu: khung 03:00-23:59 (UTC 03:00 đúng biên đầu) |
| `c16` | shop 99911 · SKU 99000131 · mã KM-9903-0004 | 131×9903-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9903-0004` | BIÊN cuối: khung 00:00-10:00 (VN 10:00 đúng biên cuối) |
| `c17` | shop 99911 · SKU 99000131 · mã KM-9903-0005 | 131×9903-0005: PIM1 B1 G1 P1 E0 S1 K=L T=on H0 D0 ⇒ `promo_not_in_effect` | `promo_not_in_effect` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9903-0005` | khung 10:01-23:59: trượt biên 1 phút |
| `c18` | shop 99911 · SKU 99000131 · mã KM-9903-0006 | 131×9903-0006: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9903-0006` | PHỤ THUỘC CÁCH ĐỌC: khung 00:00-09:59<br>131×9903-0006: nếu giờ fromHour/toHour đọc là giờ VN: E=0 ⇒ promo_not_in_effect |
| `c19` | shop 99911 · SKU 99000131 · mã KM-9903-0007 | 131×9903-0007: PIM1 B1 G1 P1 E0 S1 K=L T=on H0 D0 ⇒ `promo_not_in_effect` | `promo_not_in_effect` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9903-0007` | định dạng H:mm: khung 8:00-9:00 |
| `c20` | shop 99911 · SKU 99000131 · mã KM-9903-0008 | 131×9903-0008: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9903-0008` | PHỤ THUỘC CÁCH ĐỌC: khung 02:00-04:00<br>131×9903-0008: nếu giờ fromHour/toHour đọc là giờ VN: E=0 ⇒ promo_not_in_effect |

### d · shop_not_applied

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `d1` | shop 99911 · SKU 99000131 · mã KM-9904-0001 | 131×9904-0001: PIM1 B1 G1 P1 E1 S0 K=L T=on H0 D0 ⇒ `shop_not_applied` | `shop_not_applied` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9904-0001` | shopConditions chỉ có shop 99912 |
| `d2` | shop 99911 · SKU 99000131 · mã KM-9904-0002 | 131×9904-0002: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9904-0002` | có shop 99911, khoảng ngày của dòng phủ giờ tạo |
| `d3` | shop 99911 · SKU 99000131 · mã KM-9904-0003 | 131×9904-0003: PIM1 B1 G1 P1 E1 S0 K=L T=on H0 D0 ⇒ `shop_not_applied` | `shop_not_applied` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9904-0003` | có shop 99911 nhưng khoảng ngày của dòng đã hết (đến 05/12) |
| `d4` | shop 99911 · SKU 99000131 · mã KM-9904-0004 | 131×9904-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9904-0004` | hai shop 99912 + 99911 ⇒ áp dụng |
| `d5` | shop 99911 · SKU 99000131 · mã KM-9904-0005 | 131×9904-0005: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9904-0005` | dòng shop 99911 không có khoảng ngày riêng ⇒ áp dụng |
| `d6` | shop 99912 · SKU 99000131 · mã KM-9904-0001 | 131×9904-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99912\|99000131`<br>PIM `99000131`<br>mã `KM-9904-0001` | ticket của shop 99912: cùng mã KM-9904-0001 áp dụng cho shop 99912 |

### e · sku_not_in_promo (excluded / not_listed / unknown)

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `e1` | shop 99911 · SKU 99000131 · mã KM-9905-0001 | 131×9905-0001: PIM1 B1 G1 P1 E1 S1 K=N T=on H0 D0 ⇒ `sku_not_in_promo` | `sku_not_in_promo` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9905-0001` | not_listed: itemInputs chỉ có SKU khác (99000149) |
| `e2` | shop 99911 · SKU 99000131 · mã KM-9905-0002 | 131×9905-0002: PIM1 B1 G1 P1 E1 S1 K=X T=on H0 D0 ⇒ `sku_not_in_promo` | `sku_not_in_promo` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9905-0002` | excluded: SKU nằm trong itemInputExcludes |
| `e3` | shop 99911 · SKU 99000131 · mã KM-9905-0003 | 131×9905-0003: PIM1 B1 G1 P1 E1 S1 K=U T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9905-0003` | itemInputs theo ngành / thương hiệu, không có itemCode ⇒ sku_scope unknown ⇒ unexplained |
| `e4` | shop 99911 · SKU 99000131 · mã KM-9905-0004 | 131×9905-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9905-0004` | listed: itemInputs liệt kê rõ SKU 131 |
| `e4b` | shop 99911 · SKU 99000137 · mã KM-9905-0004 | 137×9905-0004: PIM1 B1 G1 P1 E1 S1 K=N T=on H0 D0 ⇒ `sku_not_in_promo` | `sku_not_in_promo` | 1/1/1/1 | boom `99911\|99000137`<br>PIM `99000137`<br>mã `KM-9905-0004` | not_listed: 137 không nằm trong danh sách itemCode liệt kê |
| `e5` | shop 99911 · SKU 99000131 · mã KM-9905-0005 | 131×9905-0005: PIM1 B1 G1 P1 E1 S1 K=U T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9905-0005` | itemInputs hỗn hợp (itemCode khác + dòng ngành) ⇒ unknown |
| `e6` | shop 99911 · SKU 99000131 · mã KM-9905-0006 | 131×9905-0006: PIM1 B1 G1 P1 E1 S1 K=X T=on H0 D0 ⇒ `sku_not_in_promo` | `sku_not_in_promo` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9905-0006` | SKU vừa trong itemInputs vừa trong itemInputExcludes ⇒ excluded |
| `e7` | shop 99911 · SKU 99000136 · mã KM-9905-0002 | 136×9905-0002: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000136`<br>PIM `99000136`<br>mã `KM-9905-0002` | đối chứng e2: cùng mã, SKU 136 không bị loại ⇒ listed |

### f · loại KM (boom_kind)

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `f1` | shop 99911 · SKU 99000131 · mã KM-9906-0001 | 131×9906-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D1 ⇒ `boom_data_stale` | `boom_data_stale` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9906-0001` | GIÁ GẠCH (discount > 0) ⇒ on_boom |
| `f2` | shop 99911 · SKU 99000131 · mã KM-9906-0002 | 131×9906-0002: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D1 ⇒ `boom_data_stale` | `boom_data_stale` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9906-0002` | TẶNG PMH qua couponCode ⇒ on_boom |
| `f3` | shop 99911 · SKU 99000131 · mã KM-9906-0003 | 131×9906-0003: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D1 ⇒ `boom_data_stale` | `boom_data_stale` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9906-0003` | TẶNG PMH qua giftCode ⇒ on_boom |
| `f4` | shop 99911 · SKU 99000131 · mã KM-9906-0004 | 131×9906-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D1 ⇒ `boom_data_stale` | `boom_data_stale` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9906-0004` | TRẢ GÓP 0% (installmentConditions không rỗng, outputs rỗng) ⇒ on_boom |
| `f5` | shop 99911 · SKU 99000131 · mã KM-9906-0005 | 131×9906-0005: PIM1 B1 G1 P1 E1 S1 K=L T=unk H0 D1 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9906-0005` | «BH 1 đổi 1» tượng trưng (chỉ qualifierCode + quantity) ⇒ unknown<br>131×9906-0005: sau T-9, nếu bảng có dòng «BH 1 đổi 1» on_boom=false: T=off ⇒ promo_kind_not_on_boom |
| `f6` | shop 99911 · SKU 99000131 · mã KM-9906-0006 | 131×9906-0006: PIM1 B1 G1 P1 E1 S1 K=L T=unk H0 D1 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9906-0006` | outputs[] rỗng ⇒ unknown |
| `f7` | shop 99911 · SKU 99000131 · mã KM-9906-0007 | 131×9906-0007: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D1 ⇒ `boom_data_stale` | `boom_data_stale` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9906-0007` | HỖN HỢP giá gạch + BH ⇒ on_boom (có phần tử khớp) |
| `f8` | shop 99911 · SKU 99000131 · mã KM-9906-0008 | 131×9906-0008: PIM1 B1 G1 P1 E1 S1 K=L T=unk H0 D1 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9906-0008` | phần tử có trường nhưng rỗng giá trị (discount 0, coupon "", gift null) ⇒ unknown |

### g · excluded_by_hotsale

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `g1` | shop 99911 · SKU 99000141 · mã KM-9907-0001 | 141×9907-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H1 D0 ⇒ `excluded_by_hotsale` | `excluded_by_hotsale` | 1/1/1/1 | boom `99911\|99000141`<br>PIM `99000141`<br>mã `KM-9907-0001` | ByOrder: hotsale đang in KM-9910-0001 nằm trong promotionExcludes |
| `g2` | shop 99911 · SKU 99000141 · mã KM-9907-0002 | 141×9907-0002: PIM1 B1 G1 P1 E1 S1 K=L T=on H1 D0 ⇒ `excluded_by_hotsale` | `excluded_by_hotsale` | 1/1/1/1 | boom `99911\|99000141`<br>PIM `99000141`<br>mã `KM-9907-0002` | ByProduct: như g1 nhưng kiểu ByProduct (OQ-12: chốt tính hay không) |
| `g3` | shop 99911 · SKU 99000143 · mã KM-9907-0003 | 143×9907-0003: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000143`<br>PIM `99000143`<br>mã `KM-9907-0003` | đối chứng: hotsale = chính mã đang xét (mã tự liệt kê trong promotionExcludes) ⇒ không tính |
| `g4` | shop 99911 · SKU 99000131 · mã KM-9907-0001 | 131×9907-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9907-0001` | đối chứng: SKU không có hotsale (hotSalePromotionCode vắng) |
| `g5` | shop 99911 · SKU 99000142 · mã KM-9907-0001 | 142×9907-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000142`<br>PIM `99000142`<br>mã `KM-9907-0001` | đối chứng: hotsale KM-9910-0002 không nằm trong promotionExcludes |
| `g6` | shop 99911 · SKU 99000141 · mã KM-9907-0004 | 141×9907-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H1 D0 ⇒ `excluded_by_hotsale` | `excluded_by_hotsale` | 1/1/1/1 | boom `99911\|99000141`<br>PIM `99000141`<br>mã `KM-9907-0004` | hotsale nằm ở dòng loại trừ thứ hai (ByProduct) |
| `g7` | shop 99911 · SKU 99000141 · mã KM-9907-0005 | 141×9907-0005: PIM1 B1 G1 P1 E1 S1 K=L T=unk H1 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000141`<br>PIM `99000141`<br>mã `KM-9907-0005` | loại trừ hotsale nhưng boom_kind = unknown (BH) ⇒ luật 8 không khớp (AD-6)<br>141×9907-0005: sau T-9, nếu bảng có dòng «BH 1 đổi 1» on_boom=false: T=off ⇒ promo_kind_not_on_boom |

### h · boom_data_stale

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `h1` | shop 99911 · SKU 99000131 · mã KM-9908-0001 | 131×9908-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D1 ⇒ `boom_data_stale` | `boom_data_stale` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9908-0001` | creationTime 13:30Z > boom 13:05Z ⇒ stale |
| `h2` | shop 99911 · SKU 99000131 · mã KM-9908-0002 | 131×9908-0002: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9908-0002` | đối chứng ngược: creationTime 12:00Z < boom 13:05Z ⇒ không stale |
| `h3` | shop 99911 · SKU 99000131 · mã KM-9908-0003 | 131×9908-0003: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9908-0003` | BIÊN: creationTime = boom lastModificationTime ⇒ không stale (nghiêm <) |
| `h4` | shop 99911 · SKU 99000139 · mã KM-9908-0001 | 139×9908-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D? ⇒ `unexplained*` | `unexplained` | 1/1/1/1 | boom `99911\|99000139`<br>PIM `99000139`<br>mã `KM-9908-0001` | NGOÀI BẢNG: boom thiếu lastModificationTime ⇒ boom_stale chưa định nghĩa |
| `h5` | shop 99911 · SKU 99000136 · mã KM-9908-0004 | 136×9908-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D1 ⇒ `boom_data_stale` | `boom_data_stale` | 1/1/1/1 | boom `99911\|99000136`<br>PIM `99000136`<br>mã `KM-9908-0004` | boom 136 cũ (01/12) < creationTime 03/12 ⇒ stale |

### i · mọi điều kiện đạt (unexplained)

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `i1` | shop 99911 · SKU 99000131 · mã KM-9901-0001 | 131×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9901-0001` | mọi điều kiện đạt ⇒ luật 1-9 không khớp ⇒ unexplained |
| `i2` | shop 99911 · SKU 99000131, 99000137 · mã KM-9901-0001 | 131×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained`<br>137×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 2/2/1/1 | boom `99911\|99000131`, `99911\|99000137`<br>PIM `99000131`, `99000137`<br>mã `KM-9901-0001` | hai SKU cùng một mã, cả hai dòng unexplained |
| `i3` | shop 99911 · SKU 99000135 · mã KM-9901-0001 · nhóm nêu `BoomGia_Hotsale` | 135×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000135`<br>PIM `99000135`<br>mã `KM-9901-0001` | ticket hotsale: đủ nhóm, requester nêu hotsale ⇒ unexplained |

### j · SKU không có trên PIM, nhiều SKU × nhiều mã, mã lặp

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `j1` | shop 99911 · SKU 99000140 · mã KM-9901-0001 | 140×9901-0001: PIM0 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `need_info` | `need_info` | 1/1/1/1 | boom `99911\|99000140`<br>PIM `99000140`<br>mã `KM-9901-0001` | SKU không có trên PIM (getProductBySku trả {}) ⇒ need_info |
| `j2` | shop 99911 · SKU 99000144 · mã KM-9909-0001 | 144×9909-0001: PIM0 B0 G0 P0 ⇒ `need_info` | `need_info` | 1/1/1/1 | boom `99911\|99000144`<br>PIM `99000144`<br>mã `KM-9909-0001` | không có trên PIM VÀ không có boom VÀ mã không có ⇒ need_info (luật 1 đứng trước 2, 3) |
| `j3` | shop 99911 · SKU 99000131, 99000136 · mã KM-9905-0002, KM-9908-0004 | 131×9905-0002: PIM1 B1 G1 P1 E1 S1 K=X T=on H0 D0 ⇒ `sku_not_in_promo`<br>131×9908-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained`<br>136×9905-0002: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained`<br>136×9908-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D1 ⇒ `boom_data_stale` | `unexplained` | 2/2/2/2 | boom `99911\|99000131`, `99911\|99000136`<br>PIM `99000131`, `99000136`<br>mã `KM-9905-0002`, `KM-9908-0004` | 2×2: bốn dòng, ba kết luận khác nhau |
| `j4` | shop 99911 · SKU 99000131, 99000136 · mã KM-9905-0002, KM-9908-0004, KM-9905-0002 | 131×9905-0002: PIM1 B1 G1 P1 E1 S1 K=X T=on H0 D0 ⇒ `sku_not_in_promo`<br>131×9908-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained`<br>136×9905-0002: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained`<br>136×9908-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D1 ⇒ `boom_data_stale` | `unexplained` | 2/2/2/2 | boom `99911\|99000131`, `99911\|99000136`<br>PIM `99000131`, `99000136`<br>mã `KM-9905-0002`, `KM-9908-0004` | như j3 nhưng mã KM-9905-0002 lặp: bỏ trùng, mỗi tool mã chỉ gọi 2 lần |

### k · lỗi tra (một dòng lỗi, mã lỗi, 403 IAMAPI:00403, mọi dòng lỗi)

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `k1` | shop 99911 · SKU 99000145, 99000131 · mã KM-9901-0001 | 145×9901-0001: lỗi tra: getBoomStatus ⇒ `lookup_failed`<br>131×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 2/2/1/1 | boom `99911\|99000145`, `99911\|99000131`<br>PIM `99000145`, `99000131`<br>mã `KM-9901-0001` | SKU 145: getBoomStatus 503; SKU 131 vẫn kết luận |
| `k2` | shop 99911 · SKU 99000121, 99000131 · mã KM-9901-0001 | 121×9901-0001: lỗi tra: getProductBySku ⇒ `lookup_failed`<br>131×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 2/2/1/1 | boom `99911\|99000121`, `99911\|99000131`<br>PIM `99000121` (sẵn có), `99000131`<br>mã `KM-9901-0001` | SKU 121: getProductBySku 503 (fixture sẵn có); SKU 131 vẫn kết luận |
| `k3` | shop 99911 · SKU 99000123, 99000131 · mã KM-9901-0001 | 123×9901-0001: lỗi tra: getProductBySku ⇒ `lookup_failed`<br>131×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 2/2/1/1 | boom `99911\|99000123`, `99911\|99000131`<br>PIM `99000123` (sẵn có), `99000131`<br>mã `KM-9901-0001` | SKU 123: getProductBySku 403 forbidden (fixture sẵn có) |
| `k4` | shop 99911 · SKU 99000131 · mã KM-9909-0010, KM-9901-0001 | 131×9909-0010: lỗi tra: getPromotionByCode ⇒ `lookup_failed`<br>131×9901-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/2/2 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9909-0010`, `KM-9901-0001` | mã 0010: getPromotionByCode 503; mã KM-9901-0001 vẫn kết luận |
| `k5` | shop 99911 · SKU 99000131 · mã KM-9909-0011 | 131×9909-0011: lỗi tra: getPromotionRulesByCode ⇒ `lookup_failed` | `degraded (mọi dòng lỗi, 0 chuyển giao)` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9909-0011` | mã 0011: chỉ getPromotionRulesByCode 503 ⇒ lookup_ok false |
| `k6` | shop 99911 · SKU 99000131 · mã KM-9909-0012 | 131×9909-0012: lỗi tra: getPromotionByCode, getPromotionRulesByCode ⇒ `lookup_failed` | `degraded (mọi dòng lỗi, 0 chuyển giao)` | 1/1/1/1 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9909-0012` | mã 0012: 403 IAMAPI:00403 ở cả hai tool (thiếu quyền Promotion) |
| `k7` | shop 99911 · SKU 99000145, 99000146 · mã KM-9901-0001 | 145×9901-0001: lỗi tra: getBoomStatus ⇒ `lookup_failed`<br>146×9901-0001: lỗi tra: getBoomStatus ⇒ `lookup_failed` | `degraded (mọi dòng lỗi, 0 chuyển giao)` | 2/2/1/1 | boom `99911\|99000145`, `99911\|99000146`<br>PIM `99000145`, `99000146`<br>mã `KM-9901-0001` | mọi SKU lỗi boom (503, 403) ⇒ mọi dòng lỗi |
| `k8` | shop 99911 · SKU 99000131 · mã KM-9909-0010, KM-9909-0011, KM-9909-0012 | 131×9909-0010: lỗi tra: getPromotionByCode ⇒ `lookup_failed`<br>131×9909-0011: lỗi tra: getPromotionRulesByCode ⇒ `lookup_failed`<br>131×9909-0012: lỗi tra: getPromotionByCode, getPromotionRulesByCode ⇒ `lookup_failed` | `degraded (mọi dòng lỗi, 0 chuyển giao)` | 1/1/3/3 | boom `99911\|99000131`<br>PIM `99000131`<br>mã `KM-9909-0010`, `KM-9909-0011`, `KM-9909-0012` | mọi mã lỗi (503 byCode, 503 rules, 403 IAMAPI) ⇒ mọi dòng lỗi |

### l · dạng FADS-52227 (dữ liệu tổng hợp)

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `l1` | shop 99911 · SKU 99000148 · mã KM-9912-0003 | 148×9912-0003: PIM1 B1 G1 P1 E1 S1 K=L T=unk H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/1/1 | boom `99911\|99000148`<br>PIM `99000148`<br>mã `KM-9912-0003` | dạng spec ca 1 (một mã BH 1 đổi 1): hiện unexplained (AD-6); sau T-9 ⇒ promo_kind_not_on_boom<br>148×9912-0003: sau T-9, nếu bảng có dòng «BH 1 đổi 1» on_boom=false: T=off ⇒ promo_kind_not_on_boom |
| `l2` | shop 99911 · SKU 99000148 · mã KM-9912-0001, KM-9912-0002, KM-9912-0003 | 148×9912-0001: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained`<br>148×9912-0002: PIM1 B1 G1 P1 E1 S1 K=L T=on H0 D0 ⇒ `unexplained`<br>148×9912-0003: PIM1 B1 G1 P1 E1 S1 K=L T=unk H0 D0 ⇒ `unexplained` | `unexplained` | 1/1/3/3 | boom `99911\|99000148`<br>PIM `99000148`<br>mã `KM-9912-0001`, `KM-9912-0002`, `KM-9912-0003` | dạng FADS-52227: hotsale KM-9912-0001 đang in + KM tháng + BH 1 đổi 1 trên một SKU<br>148×9912-0003: sau T-9, nếu bảng có dòng «BH 1 đổi 1» on_boom=false: T=off ⇒ promo_kind_not_on_boom |

### m · thứ tự ưu tiên luật khi nhiều điều kiện cùng sai

| Ca | Đầu vào | Dòng: cờ ⇒ kết luận | Ticket | Lời gọi (boom/PIM/byCode/rules) | Khoá | Ghi chú |
|---|---|---|---|---|---|---|
| `m1` | shop 99911 · SKU 99000132 · mã KM-9909-0001 | 132×9909-0001: PIM1 B0 G0 P0 ⇒ `boom_missing` | `boom_missing` | 1/1/1/1 | boom `99911\|99000132`<br>PIM `99000132`<br>mã `KM-9909-0001` | boom_missing (luật 2) đứng trước promo_not_found (luật 3) |
| `m2` | shop 99911 · SKU 99000141 · mã KM-9911-0001 | 141×9911-0001: PIM1 B1 G1 P1 E0 S0 K=N T=on H1 D1 ⇒ `promo_not_in_effect` | `promo_not_in_effect` | 1/1/1/1 | boom `99911\|99000141`<br>PIM `99000141`<br>mã `KM-9911-0001` | hết hạn + sai shop + sai SKU + loại trừ hotsale + stale ⇒ luật 4 |
| `m3` | shop 99911 · SKU 99000141 · mã KM-9911-0002 | 141×9911-0002: PIM1 B1 G1 P1 E1 S0 K=N T=on H1 D1 ⇒ `shop_not_applied` | `shop_not_applied` | 1/1/1/1 | boom `99911\|99000141`<br>PIM `99000141`<br>mã `KM-9911-0002` | sai shop + sai SKU + loại trừ + stale ⇒ luật 5 |
| `m4` | shop 99911 · SKU 99000141 · mã KM-9911-0003 | 141×9911-0003: PIM1 B1 G1 P1 E1 S1 K=X T=on H1 D1 ⇒ `sku_not_in_promo` | `sku_not_in_promo` | 1/1/1/1 | boom `99911\|99000141`<br>PIM `99000141`<br>mã `KM-9911-0003` | SKU bị loại trừ + loại trừ hotsale + stale ⇒ luật 6 |
| `m5` | shop 99911 · SKU 99000141 · mã KM-9911-0004 | 141×9911-0004: PIM1 B1 G1 P1 E1 S1 K=L T=on H1 D1 ⇒ `excluded_by_hotsale` | `excluded_by_hotsale` | 1/1/1/1 | boom `99911\|99000141`<br>PIM `99000141`<br>mã `KM-9911-0004` | loại trừ hotsale + stale ⇒ luật 8 đứng trước luật 9 |

## 6. Fixture sẵn có được dùng lại (không nhân bản)

- `getProductBySku` SKU `99000121` = 503 «failure to get a peer from the ring-balancer» và `99000123` = 403 «forbidden» (#2406): dùng cho ca k2, k3. Thêm **boom** ổn cho `99911|99000121` và `99911|99000123` để chỉ còn PIM lỗi.
- Không dùng `KM-MOCK-98` (403 `Promotion.View`) và `KM-MOCK-24` (rules 404). Chuỗi `IAMAPI:00403` chưa có ở đâu trong repo (đã tìm trong fixtures, golden, pack): thêm `KM-9909-0012` với chuỗi giả định `{"error":{"code":"IAMAPI:00403","message":"Mock: not allowed to read promotions (IAM)"}}`. Câu chữ thật của ICT chưa thấy; Stage 2 chỉ nên dựa vào `status: 403` (bảng `ams_tool_error_labels` khớp theo mã HTTP) và chuỗi `IAMAPI:00403`.
- Lỗi trả theo cách sẵn có: `$tool_error` không kèm `$tool_error_code` (như các lỗi 503 / 403 hiện có).

## 7. Khả năng mock còn thiếu và bẫy

- Mock không biết giờ tạo ticket nên không đổi dữ liệu theo ngày; mọi nhãn hiệu lực cố định theo `2026-12-07T10:00 +07:00`.
- `getBoomStatus` chỉ có một khoá `shop|sku`: không mô phỏng được boom thay đổi giữa hai lượt chạy (`lastModificationTime` cố định).
- Chưa có ca `not_on_boom` / `promo_kind_not_on_boom` thật: cần dòng `on_boom = false` trong bảng `ams_boom_promo_outputs` (AD-5, T-9). Golden cho luật 7 phải tự thêm dòng bảng thử cho phần tử `qualifierCode "3"` và ghi rõ đó là dữ liệu thử.
- `getPromotionByCode` / `getPromotionRulesByCode` không có bộ đếm lời gọi: «mỗi tool gọi đúng số lần» đo bằng `calls.<server>.<tool>` của golden, không đo ở mock.
- Cặp (shop, SKU) ngoài bảng không báo lỗi mà trả `fixtures.default` (itemCode 99000100). Stage 2 cần giữ SKU trong ticket ở danh sách mục 3.
- Mock không phân biệt chữ hoa / thường của mã CTKM ở khoá override; chuẩn hoá chữ hoa là việc của workflow trước khi gọi. Ca b3 giả lập phía kia (tool trả `code` viết thường).
- `outputs[]` đang mô phỏng theo tên trường; hình dạng thật của giá gạch / tặng PMH / trả góp / BH 1 đổi 1 chỉ biết sau T-9.

## 8. Điểm cần Stage 2 quyết

- **OQ-12**: g1 (ByOrder) và g2 (ByProduct) cùng ra `excluded_by_hotsale` theo công thức spec (không phân biệt kiểu). Nếu owner chốt chỉ tính ByOrder (như SR-23.2 coi ByProduct là «không đối chiếu»), g2 đổi thành `unexplained`; nhãn trong bảng giữ theo công thức của spec.
- **Giờ trong ngày**: ca c18 và c20 phụ thuộc cách đọc (UTC hay VN). Xem mục 2.
- **Ngày hỏng** (c12) và **boom thiếu `lastModificationTime`** (h4): spec chưa nói. Dữ liệu có sẵn; nhãn `UNDEFINED` / `unexplained*` là cách đọc bảo thủ của bộ đánh giá, không phải quyết định.
- Ca k5, k6, k7, k8 cho kết luận ticket `degraded`: bảng quyết định không có dòng cho trường hợp này (R-7).

## 9. Exit gate (kết quả thật, 2026-12-14, Python 3.12 venv, từ worktree `tmp/wt-3068`)

| Kiểm | Lệnh / cách | Kết quả |
|---|---|---|
| JSON hợp lệ, CRLF, kết thúc newline | `json.loads` hai file; đếm `\r\n` = đếm `\n` | đạt |
| Round-trip byte | `json.dumps(indent=2, ensure_ascii=False) + "\n"` → CRLF == byte của file mới | đạt (cả hai file) |
| Phần cũ không đổi (ngữ nghĩa) | so với `git show origin/ci:tools/mcp_mock/fixtures/<file>` và `HEAD:`: khoá cấp cao, schema, `fixtures`, `fixture_by_argument`, mọi khoá + giá trị override cũ, thứ tự khoá cũ làm tiền tố, `_comment` cũ | đạt; chỉ thêm khoá |
| Phần cũ không đổi (byte) | bỏ các khoá thêm + dòng `_comment` mới khỏi file mới, dump lại == blob `origin/ci` (đổi LF → CRLF, đúng `.gitattributes` của worktree) | đạt (cả hai file, cả `origin/ci` lẫn `HEAD`) |
| Khoá thêm | getBoomStatus 19 · getProductBySku 16 · getPromotionByCode 62 · getPromotionRulesByCode 62 · getShopStock 0 | tổng 159 |
| Loader | `tools.mcp_mock.validate_server` + `contract.validate_fixture` cho `ict-boom-read`, `ict-promotion-read` | đạt |
| Schema | loader bỏ qua `output_schema` của hai server (`wire.output_schema=false`), nên kiểm riêng bằng `jsonschema` cho mọi override dữ liệu | đạt: 75 (boom) + 169 (promotion), 0 vi phạm |
| Dữ liệu tổng hợp | quét năm mã dành cho E2E thật (một SKU, một shop, ba mã KM của FADS-52227; liệt kê trong prompt Stage 1) và mã `NV-` ngoài `NV-MOCK-` trong ba file | không có |
| Bảng ca | bộ đánh giá tham chiếu đọc qua `resolve_output`, đối chiếu nhãn viết tay | 88 ca, 0 lệch |

Test mock (mỗi test một tiến trình: `python -m pytest --noconftest -q -p no:cacheprovider -n 0 -o addopts= --timeout=300 <file>`). Cột «Baseline» chạy lại với hai file mock **nguyên bản `origin/ci`** (đổi tạm, đã khôi phục, băm SHA-256 khớp bản sao lưu):

| Test | Có thay đổi | Baseline `origin/ci` | Kết luận |
|---|---|---|---|
| `test_mcp_conformance_checker` | 245 đạt | không chạy lại | xanh |
| `test_ams_2406_inc211_lookup_error_kind` | 30 đạt | không chạy lại | xanh |
| `test_mcp_mock_contract` | 307 đạt, 1 lỗi setup (`pg_store` không có vì `--noconftest`) | không chạy lại | xanh phần chạy được; lỗi thiếu fixture Postgres, không liên quan dữ liệu |
| `test_mcp_mock_catalog` | 414 đạt, 1 đỏ `test_every_fixture_tool_is_in_the_catalog` (lệch `confluence_search`, `confluence_get_page`) | 414 đạt, 1 đỏ, cùng test | đỏ sẵn, không do thay đổi này |
| `test_s3_w2_inc211` | 20 đạt, 19 đỏ | 20 đạt, 19 đỏ, cùng danh sách | đỏ sẵn |
| `test_s3_w2_inc211_rsa_product` | 20 đạt, 1 đỏ (`workflow version 1.13.1 ≠ 1.13.0`) | 20 đạt, 1 đỏ, cùng test | đỏ sẵn (số ghim phiên bản lỗi thời trên ci) |
| `test_s3_w2_sr021_einvoice_promotion` | 38 đạt, 6 đỏ | 38 đạt, 6 đỏ, cùng sáu test | đỏ sẵn |
| `test_ams_2084_sr232_pack` | 19 đạt, 2 đỏ | 19 đạt, 2 đỏ, cùng hai test | đỏ sẵn |

Không test nào đổi từ xanh sang đỏ do thay đổi mock. Các test đỏ sẵn là việc ngoài phạm vi (không vá test hay loader).

