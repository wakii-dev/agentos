# DPIA — HR pilot của xưởng nhân viên số (Nghị định 13/2023/NĐ-CP)

> **Mã:** DPIA-HR-PILOT-2026-10 · **Phiên bản:** 1.0 · **Ngày ký:** 2026-10-25
> **Phạm vi:** worker HO dùng chung H4 `hr-h4-payroll-data-control` (WF-HR-02) và H6
> `hr-h6-social-insurance` (WF-HR-08, WF-HR-12), cài ở cả hai tenant `fptshop` và `long_chau`
> (một pack, hai instance — spec `docs/specs/digital-worker-factory.html` R-14, R-15, T-20..T-22).
> **Người ký:** khoipd (KhoiPD@fpt.com) — bên kiểm soát dữ liệu thay mặt tổ chức.
> **Thẩm quyền:** B, chat 2026-10-25, nguyên văn: *"khoipd full quyền cả tổ chức, CTO incharge,
> đại diện BOD ký hết các yêu cầu"*.
> **Hồ sơ RAI đi kèm:** `docs/governance/rai/hr-h4-payroll-data-control.json`,
> `docs/governance/rai/hr-h6-social-insurance.json` (AIMS-RAI-001).
> **Kết luận:** **Được xử lý trên dữ liệu synthetic/mock ngay; dữ liệu thật CHỈ khi đạt đủ điều kiện
> §9.** DPIA này đóng OQ-7 của spec.

Nguồn bằng chứng: pack finished 1.0.0 và handoff `docs/_handoff/digital-worker-factory-stage-2-h4.md`,
`-stage-2-h6.md` (nhánh `feat/digital-worker-factory-s2`), `-stage-2a-library.md`, `-stage-2b-platform.md`.
Mọi giá trị dưới đây đọc từ các nguồn đó; chỗ chưa có bằng chứng ghi là **điều kiện**, không phải đạt.

## 1. Mục đích xử lý

| Workflow | Mục đích (theo `data_purpose` của pack) | Kết quả cho người |
|---|---|---|
| WF-HR-02 (H4) | Kiểm soát file tay điều chỉnh lương/C&B hằng tháng trước khi nhập hệ thống: dòng thiếu/sai thông tin cơ bản theo danh mục luật C&B, dòng trùng trong file, dòng đã có trên hệ thống tiền lương. | File kết quả để Phòng Tiền lương xác nhận. Không ghi hệ thống. |
| WF-HR-08 (H6) | Kiểm chứng từ chế độ BHXH (ốm đau, thai sản) của một ticket SSC: đọc họ tên, loại chế độ, khoảng ngày nghỉ, đối chiếu dữ liệu nghỉ trên Inside, lập file theo mẫu nộp BHXH cho HR kiểm tra. | HR tự nộp trên phần mềm BHXH (bước người, R-11). |
| WF-HR-12 (H6) | Chuyển biến động tăng/giảm lao động trong kỳ trên Inside sang cột của mẫu tăng/giảm BHXH, đánh dấu dòng thiếu trường bắt buộc. | HR tự thao tác trên phần mềm BHXH. |

Không mục đích nào ra quyết định tự động có hệ quả pháp lý với người lao động: hệ thống chỉ kiểm,
so khớp và lập file; HR/Tiền lương duyệt và hành động.

## 2. Loại dữ liệu theo workflow (`data_classes` của pack)

| Workflow | data_classes | Dữ liệu nhạy cảm (NĐ 13 Đ.2 k.4) |
|---|---|---|
| WF-HR-02 | `payroll`, `employee_identifier` | Thông tin tài chính cá nhân (lương, khoản mục). |
| WF-HR-08 | `employee_personal_data`, `health_data`, `social_insurance`, `ticket_attachment` | **Có** — tình trạng sức khoẻ (chứng từ ốm đau/thai sản). |
| WF-HR-12 | `employee_personal_data`, `social_insurance` | Thông tin BHXH. |

Chủ thể dữ liệu: người lao động của FPTShop và Long Châu (HO dùng chung).

## 3. Tối thiểu hoá

- WF-HR-02 chỉ đọc 4 cột: mã NV, kỳ, khoản mục, số tiền (`s04b` columns `employee_id, period, item, amount`);
  so khớp theo khoá `[employee_id, period, item]`.
- WF-HR-08 OCR đúng 4 trường `ho_ten, loai_nghi, tu_ngay, den_ngay`, cả 4 bắt buộc; Inside chỉ đọc
  bản ghi nghỉ của đúng `employee_id` trong khoảng ngày trích được.
- WF-HR-12 chọn 7 cột cấp cao nhất (Mã NV, Họ và tên, Chức danh, Đơn vị, Loại biến động, Ngày hiệu lực,
  Ngày hết hạn HĐ); số sổ BHXH và mức lương **không** được lấy (chưa có đường flatten — handoff H6 P2).
- Mọi tool MCP của H4/H6 là READ (L0): `payroll.list_payroll_rows`, `ssc.search_tickets/get_ticket`,
  `inside.list_leave_records/list_employee_changes`. Không có tool ghi.

## 4. Cơ sở pháp lý

- **Đ.17 NĐ 13 (xử lý không cần sự đồng ý) — thực hiện nghĩa vụ theo hợp đồng lao động và nghĩa vụ
  pháp lý của người sử dụng lao động về BHXH và tiền lương** (Luật BHXH, Bộ luật Lao động); xử lý
  chỉ phục vụ việc người lao động yêu cầu hưởng chế độ (WF-HR-08) hoặc nghĩa vụ báo tăng/giảm
  (WF-HR-12) và kiểm soát chi lương (WF-HR-02).
- **Điều kiện:** Phòng Pháp chế xác nhận cơ sở trên cho dữ liệu sức khoẻ, và thông báo xử lý tới người
  lao động được cập nhật đề cập việc kiểm chứng từ có hỗ trợ của hệ thống (§9 C-5).

## 5. Lưu trữ (retention)

| Dữ liệu | Nơi lưu | Hạn lưu | Bằng chứng / trạng thái |
|---|---|---|---|
| Ảnh trang chứng từ khi OCR (WF-HR-08) | MinIO `tenants/<tenant>/workflow-ocr/<run_id>/<hash>/page-NNNN.jpg` | **30 ngày mặc định**, cấu hình theo tenant `workflow.ocr.retention_days` (1–365) qua Portal "Ảnh OCR chứng từ" (`/admin/settings`, audit `admin.workflow_ocr_setting.set`) | Job hằng ngày `job:workflow-ocr-expiry` (02:30 Asia/Ho_Chi_Minh) xoá ảnh quá hạn, audit `workflow.ocr {action: expire, deleted, retention_days}`; `services/runtime/workflow_ocr.py`, `test_s2b_ocr_retention.py` (12 test). **Đã hiện thực.** |
| File tải lên (file tay C&B của WF-HR-02, mẫu BHXH) | MinIO `tenants/<tenant>/uploads/<upload_id>/` (`routes_uploads.py`) | **Chưa có hạn lưu tự động** | **Điều kiện C-3**: đặt hạn (đề xuất 30 ngày, như ảnh OCR) + job xoá trước dữ liệu thật; tới khi có, D xoá tay sau mỗi đợt pilot và ghi audit. |
| Kết quả (file đối chiếu, file mẫu BHXH, output step) | Artifact của run + bảng run/run_steps (Postgres, tenant RLS) | **Chưa có hạn lưu tự động** | **Điều kiện C-3** (cùng chính sách). Bảng run giữ để audit theo AIMS; nội dung output cần xoá/che theo hạn. |
| Chứng từ gốc trên SSC, dữ liệu Inside/lương | Hệ thống nguồn | Theo hệ thống nguồn | Không sao chép ngoài phạm vi trên. |

## 6. Truy cập

- Tenant cô lập: Postgres RLS (`SET LOCAL ROLE`); mọi object ref phải nằm dưới tenant của run
  (`object_refs.require_tenant_ref` → `RefError` khác tenant/khoá giả); hub MCP gửi `X-AgentOS-Tenant`,
  header này không giả được qua credential header (`RESERVED_HEADERS`) — S2b, 13 test.
- Người duyệt: role `hr.approver` (stand-in cho Phòng Tiền lương / HR QHLĐ, OQ-H4-1); người duyệt ≠ người
  khởi tạo (golden engine kiểm).
- Owner worker: H4 `hr.lead`, H6 `khoipd`; credential MCP theo lượt dùng skill do owner bind
  (`skill_owner_secret`); thiếu credential ⇒ publish bị từ chối (`mcp_credential`).
- Cấu hình hạn lưu OCR chỉ người có `admin_flags.manage`.

## 7. Chuyển dữ liệu

- **Không chuyển ra ngoài công ty và không chuyển ra nước ngoài theo thiết kế:** LLM chạy tier tự host
  qua `openai_compat` (ADR-0057); không auto-failover ra nhà cung cấp ngoài. Chỉ WF-HR-08 dùng LLM (trích
  xuất + tier vision khi chứng từ là ảnh scan); WF-HR-02 và WF-HR-12 deterministic, không gọi LLM.
- Trích xuất đi qua op extract duy nhất: redact PII fail-closed trước LLM, grounding theo trích dẫn,
  confidence deterministic (1.0 chỉ khi bằng chứng `verified`).
- **Điều kiện C-1 (chặn):** TD-0306 (chưa có vLLM trên GPU công ty cho prod) và TD-0307 (CI có thể rơi về
  default code là nhà cung cấp ngoài nếu `env.ci` không đặt tier) **còn mở**. Trước dữ liệu thật, D xác
  nhận tier `standard` và `vision` trên CI trỏ endpoint tự host của công ty. Không đạt ⇒ không có dữ
  liệu thật nào vào WF-HR-08.

## 8. Rủi ro và giảm thiểu

| # | Rủi ro | Khả năng / Tác động | Giảm thiểu | Còn lại |
|---|---|---|---|---|
| R1 | Dữ liệu sức khoẻ rời hạ tầng công ty qua LLM ngoài | Thấp khi C-1 đạt / Rất cao | Tier tự host, không failover, redact fail-closed | Chặn bằng C-1 |
| R2 | Ảnh chứng từ tồn lâu trong MinIO | Trung bình / Cao | Hạn 30 ngày, job xoá hằng ngày, audit | Thấp |
| R3 | File tải lên / kết quả không có hạn lưu | Cao / Trung bình | C-3; xoá tay tới khi có job | Trung bình tới khi C-3 |
| R4 | Lộ dữ liệu giữa hai tenant (HO dùng chung) | Thấp / Cao | RLS, ref theo tenant, header tenant | Thấp; C-4 xác nhận gateway |
| R5 | OCR đọc sai ⇒ hồ sơ BHXH sai | Trung bình / Trung bình | Ngưỡng 0.95 trong definition ⇒ người; file chỉ khi liên tục ∧ khớp; HR duyệt + tự nộp | Thấp |
| R6 | Luật C&B bỏ sót lỗi | Trung bình / Thấp | Recall 0.882 / precision 1.0 synthetic; Tiền lương duyệt | Trung bình tới khi có luật thật (HRB-12) |
| R7 | Lấy thừa trường | Thấp / Trung bình | Danh sách trường cố định trong pack, tool chỉ READ | Thấp |
| R8 | Ticket SSC của tenant này chạy ở tenant kia | Thấp / Trung bình | Ticket trigger SSC **chưa bật** (chỉ chat/run theo `ticket_id`) | OQ-H6-2 |

## 9. Điều kiện trước khi xử lý dữ liệu thật (đều phải đạt)

- **C-1** Tier LLM `standard` + `vision` trên CI là tự host của công ty (TD-0306/TD-0307) — D xác nhận, ghi bằng chứng.
- **C-2** Mẫu thật dùng đo lại (recall C&B, OCR ≥ 0.95) được ẩn danh trước, lưu theo §5.
- **C-3** Hạn lưu + job xoá cho file tải lên và kết quả của run (đề xuất 30 ngày); tới khi có, xoá tay sau mỗi đợt + audit.
- **C-4** Xác nhận trên kind/CI agentgateway chuyển tiếp `X-AgentOS-Tenant`.
- **C-5** Pháp chế xác nhận cơ sở pháp lý §4 cho dữ liệu sức khoẻ; thông báo xử lý tới người lao động cập nhật.
- **C-6** Role duyệt thật (Phòng Tiền lương, HR QHLĐ) thay `hr.approver` stand-in trước khi người ngoài nhóm pilot duyệt.

## 10. Phê duyệt

| Vai trò | Người | Ngày | Ghi chú |
|---|---|---|---|
| Bên kiểm soát dữ liệu / đại diện BOD / CTO | khoipd (KhoiPD@fpt.com) | 2026-10-25 | Ký theo thẩm quyền B giao 2026-10-25 (trích ở đầu). Chấp nhận rủi ro còn lại §8 với điều kiện §9. |

Xem lại: khi thêm workflow HR (H1, H5, H7, H8 — T-40), khi đổi hạn lưu, hoặc khi một điều kiện §9 đổi trạng thái.
