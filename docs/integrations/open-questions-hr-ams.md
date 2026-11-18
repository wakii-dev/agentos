# Dữ liệu nghiệp vụ cần cung cấp — HR, AMS, Pháp chế, chủ hệ thống (xưởng nhân viên số)

> Cập nhật 2026-10-25 (sau tích hợp Stage 3i) · Người lập: KhoiPD@fpt.com · Spec `docs/specs/digital-worker-factory.html`
> · DPIA `docs/governance/dpia/hr-pilot-2026-10.md` (v1.2).

Đây là danh sách **duy nhất** các dữ liệu nghiệp vụ mà nhân viên số còn thiếu. Theo luật của B, bật một workflow
là **cắm dữ liệu vào**, không hỏi lại phạm vi: mỗi dòng dưới đây là một thứ cần **cung cấp**, không phải một câu hỏi
thiết kế. AgentOS **không tự đặt** các giá trị này. Trong lúc chờ, workflow dùng một trong ba cách: giá trị synthetic
có đánh dấu, run input do người nhập, hoặc bỏ qua bước kèm lý do (run `degraded`).

Mỗi dòng ghi: **cần cung cấp** · workflow dùng · đang dùng tạm · team chủ · nguồn (mã trong handoff
`docs/_handoff/digital-worker-factory-*.md`). Endpoint, xác thực và hợp đồng tool của từng hệ thống nằm ở
`docs/integrations/mcp-requirements.xlsx`; mục 7 dưới đây chỉ ghi phần chủ hệ thống phải giao để workflow chạy.

Khi nhận được dữ liệu: đánh dấu `[x]` kèm ngày, cắm vào pack (tham số, bảng pack, role duyệt, run input mặc
định), chạy lại golden, rồi mới đổi trạng thái workflow.

## 1. HR — Tuyển dụng (TA)

- [ ] **TA-01** Nơi lưu pool ứng viên (dataset AgentOS hoặc hệ thống HR), khoá của một ứng viên, hạn lưu — WF-HR-01/03 (chưa triển khai), WF-HR-04 (`tested`) · tạm: dataset `hr_candidate_pool` chưa có, golden synthetic · HR TA + IT · OQ-H1-1
- [ ] **TA-02** Danh sách cột của pool: cột bằng chứng (kinh nghiệm, bằng cấp, kỹ năng…) và cột liên hệ phải che trước khi sàng lọc — WF-HR-04 · tạm: `ma_ho_so, so_nam_kinh_nghiem, bang_cap, ky_nang` synthetic · HR TA · OQ-H2-2
- [ ] **TA-03** Nguồn danh sách đen, tiêu chí đưa vào, người duy trì, căn cứ pháp lý đã được Pháp chế duyệt — WF-HR-03 · tạm: không triển khai (DPIA C-10) · HR TA + Pháp chế · OQ-H1-2
- [ ] **TA-04** Bộ tiêu chí sàng lọc theo từng JD — WF-HR-04 · tạm: tiêu chí synthetic (≥ 2 năm, bằng Dược, kỹ năng bán hàng) · HR TA · OQ-H2-1
- [ ] **TA-05** Định nghĩa nhóm đo lường công bằng + kênh tự khai (tự nguyện, tách khỏi CV) + cách báo người không khai — WF-HR-04 · tạm: `nhom_a` / `nhom_b` synthetic, không khai = nhóm `null` · HR TA + Pháp chế · OQ-H2-3, DPIA C-9
- [ ] **TA-06** Nội dung lời thông báo cho ứng viên + kênh đưa tới ứng viên — WF-HR-04, WF-HR-01 — **chặn dữ liệu thật** · tạm: chưa có · HR TA + Pháp chế · OQ-H2-4, DPIA C-7
- [ ] **TA-07** Tên role duyệt shortlist của TA trên realm — WF-HR-04 · tạm: `hr.approver` · HR TA + quản trị realm · OQ-H2-4
- [ ] **TA-08** Định nghĩa SLA tuyển dụng (theo vị trí / cấp) — WF-HR-15 · tạm: bước kiểm chỉ đánh dấu ticket còn mở / thiếu `sla_due` (TD-2034) · HR TA · OQ-H1-3
- [ ] **TA-09** Nguồn chuẩn của headcount (định biên) và nghĩa của "BO" — WF-HR-15 · tạm: `inside.get_headcount` trên mock · HR TA · OQ-H1-3
- [ ] **TA-10** Trường SSC nối ticket "tuyển thay thế" với ticket nghỉ việc nó thay — WF-HR-15 · tạm: TA phân loại ở bước người · HR TA + SSC · OQ-H1-4
- [ ] **TA-11** Kết nối (MCP) + mẫu dữ liệu của nguồn ứng viên Google Sheet, website việc làm, Iviec — WF-HR-01, WF-HR-03 · tạm: chỉ SharePoint + Bapp · HR TA + IT · handoff stage-3-h1

## 2. HR — Tiền lương & C&B

- [ ] **CB-01** Danh mục thông tin cơ bản + luật kiểm của file tay C&B — WF-HR-02 · tạm: bảng `cb_adjustment_rules` synthetic (recall 0.882) · Phòng Tiền lương · OQ-S2a-1 (HRB-12)
- [ ] **CB-02** Tên hệ thống lương + tên cột thật — WF-HR-02 · tạm: mock `employee_id, period, item, amount` · Phòng Tiền lương + IT · OQ-H4-2
- [ ] **CB-03** Tên role duyệt của Phòng Tiền lương — WF-HR-02 · tạm: `hr.approver` · Phòng Tiền lương + quản trị realm · OQ-H4-1, DPIA C-6

## 3. HR — QHLĐ, BHXH, hỗ trợ CBNV

- [ ] **QH-01** Mã công ty SSC thật của FPTShop và Long Châu (+ SSC có lọc theo công ty không) — WF-HR-08, WF-HR-14, WF-HR-15 · tạm: `tenant_params.ssc_company` = `FPTSHOP` / `LONGCHAU` synthetic · HR SSC + IT SSC · OQ-S2c-1, OQ-H6-2
- [ ] **QH-02** Bảng mã loại nghỉ: nhãn trên chứng từ → mã nghỉ Inside — WF-HR-08 · tạm: `hr_leave_type_codes` 1.0.0 synthetic · HR BHXH · OQ-H6-1
- [ ] **QH-03** Trường SSC chứa mã NV; mẫu BHXH thật (sheet + dòng tiêu đề) — WF-HR-08 · tạm: `fields.employee_id` của mock, mẫu synthetic · HR BHXH · OQ-H6-3
- [ ] **QH-04** Ngày chạy WF-HR-12 trong tháng, và danh sách vùng nếu chạy theo vùng (6 vùng) — WF-HR-12 · tạm: chạy bằng chat, không tham số vùng · HR BHXH · OQ-S2c-3, OQ-H6-4
- [ ] **QH-05** Luật ngày cuối tuần / lễ cho "nghỉ xuyên suốt" — WF-HR-08 · tạm: tham số `allowed_gap_days` · HR BHXH · OQ-S2b-2
- [ ] **QH-06** Khoá trường thật của mẫu hợp đồng eContract — WF-HR-07 · tạm: `ho_ten, chuc_danh, don_vi, ngay_hieu_luc, ngay_het_han_hd` · HR QHLĐ · OQ-H5-1
- [ ] **QH-07** Người ký có thẩm quyền theo từng công ty + định danh của họ trên eContract — WF-HR-07 · tạm: run input `signer` · HR QHLĐ · OQ-H5-2
- [ ] **QH-08** Tên role duyệt của QHLĐ (và HR QHLĐ ở H7) — WF-HR-07, WF-HR-10, WF-HR-11 · tạm: `hr.lead` (H5 s05), `hr.approver` (H7) · HR QHLĐ + quản trị realm · OQ-H5-3, DPIA C-6
- [ ] **QH-09** Kênh nhắn tin cho CBNV FPT Shop (đối ứng của Long Chill) — WF-HR-07, WF-HR-08, WF-HR-10 ở tenant fptshop · tạm: `long-chill` ở cả hai tenant · HR + IT · OQ-S2c-2, OQ-H5-4
- [ ] **QH-10** Lịch quét hợp đồng + số ngày trước khi nhắc lại CBNV chưa ký — WF-HR-07 · tạm: chạy bằng chat, HR chờ ở bước duyệt s10 · HR QHLĐ · handoff stage-3-h5
- [ ] **QH-11** Định dạng tệp nạp EHO (nội dung + danh sách người nhận) — WF-HR-11 (`tested`) · tạm: tệp được sinh, bước nạp bỏ qua kèm lý do · HR + EHO · OQ-EHO, handoff stage-3i-gen
- [ ] **QH-12** Nguồn địa chỉ mail người đánh giá + các cột của file luật đánh giá 360 — WF-HR-06 (chưa triển khai; kết quả khảo sát chờ sub-system của AgentOS) · tạm: — · HR QHLĐ · handoff stage-3i-gen (TD-2029)

## 4. HR — HRBP (khối Dược)

- [ ] **BP-01** Cột thật của báo cáo insidepharmacy 4205 (vùng, chức danh lúc chuyển, thâm niên lúc chuyển, số ngày ở shop mới, cờ về lại) — WF-HR-13 · tạm: cột synthetic · HRBP Dược · OQ-H8-1
- [ ] **BP-02** Nguồn số NV có mặt trong tháng theo vùng × nhóm thâm niên — WF-HR-13 · tạm: run input `headcount` · HRBP Dược · OQ-H8-2
- [ ] **BP-03** Bảng nhóm lý do nghỉ việc — WF-HR-14 · tạm: chỉ luật "không ghi lý do", còn lại "Chưa phân loại" · HRBP Dược · OQ-H8-4
- [ ] **BP-04** Tên role duyệt của HRBP — WF-HR-13, WF-HR-14 · tạm: `hr.approver` · HRBP + quản trị realm · handoff stage-3-h8

## 5. AMS

- [ ] **AM-01** Role Keycloak của AMS (`ams.lead`, `ams.tbp`, `ams.bod`, `ams.data_owner`, `ams.operator`, TBP CSKH) và người được gán — mọi workflow AMS có bước duyệt · tạm: `platform.admin`, `finance.approver` · AMS + quản trị realm · OQ-W1-2, OQ-W67-2, OQ-W5-1
- [ ] **AM-02** Mã PL cho INC-03.x / INC-08.1 / INC-11.1 (theo isPayment), INC-18.1, INC-06.1, INC-02.x — INC-20.1 đã gộp vào INC-03.1 (AMS 2026-11-17, #2253) — W2, W4 · tạm: W2 run input `pl` (thiếu ⇒ bỏ hand-back kèm lý do); W4 chuyển mã kết luận, AMS chọn PL lúc duyệt; INC-08.1 nay đọc RSA ICT (tenant `fptshop`) qua aegis `ict-order-read` (một lời gọi đơn + thanh toán, spec `ams-inc-08-1-aegis`), kết luận đã thu / thu một phần / chưa thu theo mọi mã thanh toán; PL vẫn là run input `pl` · AMS · handoff stage-3-w2, OQ-W4-2
- [ ] **AM-03** Quy tắc due date theo Priority, giá trị Epic theo project, tên transition sang "team dự án" — W1 · tạm: transition tuỳ chọn, thiếu ⇒ bỏ qua kèm lý do · AMS · OQ-W1-3
- [ ] **AM-04** Bộ ticket đã đóng làm golden thật (20–30 / use case), đã ẩn danh — W1–W7 · tạm: golden synthetic · AMS · spec OQ-6 (AMS-50)
- [x] **AM-05** Trạng thái Promotion ứng với "Đang book" — INC-15.2, INC-07.1 · **đóng bằng dữ liệu 2026-11-14** (spec `ams-inc-15-2-aegis` Draft 2, OQ-1): "bị book" = đơn huỷ còn bản ghi đổi điểm chưa huỷ ở voucher-core (status 2 Unused / 5 Booked, không isDeleted) — đọc qua aegis `lc-loyalty-exchange-read`; INC-15.2 2.0.0 xếp lớp bằng dữ liệu bước (`booked_status` [2, 5]); INC-07.1 chưa dùng · AMS · handoff stage-3-w2, `ams-inc-15-2-aegis-stage-2-done`
- [ ] **AM-06** Bảng đối chiếu mã trạng thái RSA ↔ POS — INC-18.1 · tạm: so nguyên văn · AMS · OQ-W4-1
- [ ] **AM-07** Kết quả / PL theo từng trường hợp của INC-09.1 (boltech trả hàng) — INC-09.1 · tạm: — · AMS · OQ-W4-3
- [ ] **AM-08** Ngưỡng thời gian "về rất lâu" của INC-04.2 — INC-04.2 · tạm: — · AMS · handoff stage-3-w4
- [ ] **AM-09** Hộp thư monitor + danh sách người nhận "group monitor BCQ + tag DEV trực Payment" — INC-13.1 · tạm: run input `monitor_mailbox`, chỉ báo owner · AMS · OQ-W3-1, OQ-W3-5
- [ ] **AM-10** Luật đúng của INC-16.1 bước 4.2 ("BCQ ghi double giống chi tiết đơn") và INC-16.2 bước 4.2 / 4.3 — INC-16.1, INC-16.2 · tạm: "BCQ giống đơn ⇒ Data, khác ⇒ 1 Payment"; INC-16.2 giữ 4.1–4.2 · AMS · OQ-W3-3
- [ ] **AM-11** Trường RSA của dòng chi tiền hoàn bị double — INC-16.x · tạm: dòng trả hàng trùng (sku, amount) · AMS · OQ-W3-4
- [ ] **AM-12** Các trường RSA dùng để xác định "2 mã KH cùng một KH" — SR-01.1, SR-01.2 · tạm: họ tên + SĐT đã che · AMS · OQ-W5-3
- [ ] **AM-13** Điều kiện cần Bước 6 của SR-14.1 — SR-14.1 · tạm: bước người luôn hỏi · AMS · handoff stage-3-w5
- [ ] **AM-14** Mã connector cho shop 58xxx (Vaccine và Xét nghiệm), quy tắc connector, danh sách kho con — SR-05.1 · tạm: run input `connector_code`; 9 kho con 010…090 (template 4.2.3) · AMS · OQ-W6-2, OQ-WL-config-2
- [ ] **AM-15** Địa chỉ đầy đủ nhóm mail FLC@, hệ thống quản lý group mail, `department` FIM của INC-17.2 — INC-17.1, INC-17.2 · tạm: run input `approval_group_mail`, đọc group mail từ ePayment · AMS · OQ-W6-3, OQ-WL-config-1
- [ ] **AM-16** Một phiên ghi lại (recording) luồng thao tác trên cổng NVC — INC-06.1 (`tested`, publish bị chặn `device_recording`) · tạm: bước máy chưa có bản ghi · AMS · OQ-NVC, handoff stage-3i-gen

## 6. Pháp chế (Legal) / DPO

- [ ] **LG-01** Xác nhận căn cứ pháp lý cho dữ liệu sức khoẻ + thông báo xử lý cập nhật cho người lao động — WF-HR-08 — chặn dữ liệu thật · Pháp chế · DPIA C-5
- [ ] **LG-02** Xác nhận căn cứ pháp lý cho dữ liệu ứng viên (đề xuất: đồng ý khi nộp hồ sơ + thông báo, NĐ 13 Đ.11, Đ.13) — WF-HR-01/03/04 — chặn dữ liệu thật · Pháp chế + HR TA · DPIA §9A.1, C-8
- [ ] **LG-03** Xác nhận căn cứ xử lý dữ liệu trẻ em (NĐ 13 Đ.20) cho đợt chi phúc lợi theo khai của cha/mẹ — WF-HR-10 — chặn dữ liệu thật · Pháp chế · DPIA §9A.4
- [ ] **LG-04** Hạn lưu vết quyết định sàng lọc (≥ 6 tháng, EU AI Act Đ.26(6)) và hạn lưu dòng ứng viên — WF-HR-04 · tạm: nhạy cảm 30 ngày cho mọi tệp / kết quả · Pháp chế + HR TA · RAI H2, DPIA C-14
- [ ] **LG-05** Số ngày lưu mặc định cho nhóm `personal` và `unclassified` — mọi workflow có dữ liệu cá nhân thường · tạm: 90 / 365 ngày (`config_tunables`) · Pháp chế / DPO · OQ-GOV2-2
- [ ] **LG-06** DPIA cho dữ liệu khách hàng + dữ liệu tiêm chủng (lịch sử mũi tiêm, mã TCQG) — W5 (11 workflow) — chặn dữ liệu thật · Pháp chế / DPO + AMS · handoff stage-3-w5 (OQ-7)

## 7. Chủ hệ thống — dữ liệu / endpoint để cắm vào

- [ ] **SY-01** MCP Web/App FPTShop (`get_product_page`, `reproduce_purchase_flow`) theo hợp đồng mock — INC-02.1, INC-02.2 (`tested`, lint `planned_tool`); INC-02.3 đã chuyển sang API thật của team ICT online qua aegis (`ict-product-read`, `ict-product-search`, spec `ams-inc-02-3-aegis`) · tạm: mock `fptshop-web` · team FPTShop · OQ-FPTShop-web
- [ ] **SY-02** Ứng dụng + credential API chính thức Facebook cho MCP gateway ngoài — INC-04.1, INC-04.2 (`tested`) · tạm: mock `facebook` · team mạng xã hội + IT (spec `mcp-external-gateway`) · OQ-ext-gw
- [ ] **SY-03** Hợp đồng "không tìm thấy shop" thật của `dsms.get_shop` — SR-05.1 (nhánh tạo shop) · tạm: mọi trường rỗng (mock) · team DSMS · TD-2032

Câu cần Pháp chế cùng trả lời: TA-03 (danh sách đen), TA-05 (nhóm đo lường), TA-06 (thông báo ứng viên).
