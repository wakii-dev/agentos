# DPIA — HR pilot của xưởng nhân viên số (Nghị định 13/2023/NĐ-CP)

> **Mã:** DPIA-HR-PILOT-2026-10 · **Phiên bản:** 1.2 (bản ký đầu 1.0) · **Ngày ký:** 2026-10-25
> **Sửa đổi:** 1.1 (2026-10-25, factory GOV2 — kiểm soát kỹ thuật cho C-1 và C-3; chữ ký 1.0 giữ nguyên, xem §11).
> **Sửa đổi:** 1.2 (2026-10-25, factory Stage 3 — mở rộng phạm vi cho H1, H2, H5, H7, H8, §9A; ký lại, xem §10, §11).
> **Phạm vi:** worker HO dùng chung H4 `hr-h4-payroll-data-control` (WF-HR-02) và H6
> `hr-h6-social-insurance` (WF-HR-08, WF-HR-12), cài ở cả hai tenant `fptshop` và `long_chau`
> (một pack, hai instance — spec `docs/specs/digital-worker-factory.html` R-14, R-15, T-20..T-22).
> *(1.2)* **Mở rộng:** H1 `hr-h1-recruitment-data` (WF-HR-15; WF-HR-01/03 chưa triển khai), H2
> `hr-h2-candidate-screening` (WF-HR-04, rủi ro cao), H5 `hr-h5-labor-contract-review` (WF-HR-07; WF-HR-06
> chưa triển khai), H7 `hr-h7-employee-support` (WF-HR-10, WF-HR-11; HR-05 là trả lời KB, không phải workflow),
> H8 `hr-h8-hr-analytics` (WF-HR-13, WF-HR-14) — cùng HO dùng chung hai tenant (T-40, T-41). Chi tiết §9A.
> **Người ký:** khoipd (KhoiPD@fpt.com) — bên kiểm soát dữ liệu thay mặt tổ chức.
> **Thẩm quyền:** B, chat 2026-10-25, nguyên văn: *"khoipd full quyền cả tổ chức, CTO incharge,
> đại diện BOD ký hết các yêu cầu"*.
> **Hồ sơ RAI đi kèm:** `docs/governance/rai/hr-h4-payroll-data-control.json`,
> `docs/governance/rai/hr-h6-social-insurance.json` (AIMS-RAI-001).
> *(1.2)* `docs/governance/rai/hr-h1-recruitment-data.json`, `hr-h2-candidate-screening.json`,
> `hr-h5-labor-contract-review.json`, `hr-h7-employee-support.json` (H8 là L1, không có RAI).
> **Kết luận:** **Được xử lý trên dữ liệu synthetic/mock ngay; dữ liệu thật CHỈ khi đạt đủ điều kiện
> §9.** DPIA này đóng OQ-7 của spec.

Nguồn bằng chứng: pack finished 1.0.0 và handoff `docs/_handoff/digital-worker-factory-stage-2-h4.md`,
`-stage-2-h6.md` (nhánh `feat/digital-worker-factory-s2`), `-stage-2a-library.md`, `-stage-2b-platform.md`.
*(1.2)* Thêm: pack finished 1.0.0 và handoff `-stage-3-h1.md`, `-stage-3-h2.md`, `-stage-3-h5.md`, `-stage-3-h7.md`,
`-stage-3-h8.md`, `-wave-l-hr.md`, `-wave-l-gen.md` (nhánh `feat/digital-worker-factory-lib`), `services/runtime/data_classes.py`.
Mọi giá trị dưới đây đọc từ các nguồn đó; chỗ chưa có bằng chứng ghi là **điều kiện**, không phải đạt.

## 1. Mục đích xử lý

| Workflow | Mục đích (theo `data_purpose` của pack) | Kết quả cho người |
|---|---|---|
| WF-HR-02 (H4) | Kiểm soát file tay điều chỉnh lương/C&B hằng tháng trước khi nhập hệ thống: dòng thiếu/sai thông tin cơ bản theo danh mục luật C&B, dòng trùng trong file, dòng đã có trên hệ thống tiền lương. | File kết quả để Phòng Tiền lương xác nhận. Không ghi hệ thống. |
| WF-HR-08 (H6) | Kiểm chứng từ chế độ BHXH (ốm đau, thai sản) của một ticket SSC: đọc họ tên, loại chế độ, khoảng ngày nghỉ, đối chiếu dữ liệu nghỉ trên Inside, lập file theo mẫu nộp BHXH cho HR kiểm tra. | HR tự nộp trên phần mềm BHXH (bước người, R-11). |
| WF-HR-12 (H6) | Chuyển biến động tăng/giảm lao động trong kỳ trên Inside sang cột của mẫu tăng/giảm BHXH, đánh dấu dòng thiếu trường bắt buộc. | HR tự thao tác trên phần mềm BHXH. |
| *(1.2)* WF-HR-15 (H1) | Theo dõi ticket SSC nghỉ việc + tuyển dụng của công ty mình và headcount tổng hợp của một đơn vị để TA lập báo cáo headcount / cảnh báo SLA. | Số liệu cho TA. Chỉ đọc, `tested`. |
| *(1.2)* WF-HR-04 (H2) | Hỗ trợ HR sàng lọc hồ sơ ứng viên một vị trí: chấm theo tiêu chí của JD trên cột bằng chứng, lý do theo từng tiêu chí, đo chênh lệch tỷ lệ đạt giữa các nhóm khai báo (quy tắc 4/5). | Đề xuất shortlist; **HR quyết định**, hệ thống không loại ai. `tested`. |
| *(1.2)* WF-HR-07 (H5) | Lập HĐ thử việc / HĐLĐ tái kí / phụ lục cho một CBNV có biến động trong kỳ, trình ký trên eContract, nhắn CBNV ký, lưu HĐ đã ký vào hồ sơ Inside. | Mỗi bước ghi chỉ sau HR / QHLĐ duyệt. `published` sau bind credential (cơ chế). |
| *(1.2)* WF-HR-10 (H7) | Kiểm thông tin con CBNV tự khai (đợt chi Trung thu, Quốc tế thiếu nhi) với giấy khai sinh: đối chiếu họ tên con + ngày sinh với Inside. | DS hợp lệ/không cho HR; nhập Inside dòng khớp sau HR duyệt. `published` sau bind credential (cơ chế, dữ liệu synthetic). |
| *(1.2)* WF-HR-11 (H7) | Trộn nội dung triển khai cá nhân hoá cho CBNV khối Shop từ mẫu + danh sách HR tải lên, HR duyệt trước khi nạp EHO. | EHO tự gửi. `tested`. |
| *(1.2)* WF-HR-13, WF-HR-14 (H8) | Thống kê luân chuyển (Dược) và nghỉ việc (Dược) theo nhóm cho HRBP. | **Chỉ số tổng hợp theo nhóm**, không danh sách theo người. `published` sau bind credential (cơ chế, dữ liệu synthetic). |

Không mục đích nào ra quyết định tự động có hệ quả pháp lý với người lao động: hệ thống chỉ kiểm,
so khớp và lập file; HR/Tiền lương duyệt và hành động. *(1.2)* Điều này áp dụng cả cho ứng viên (WF-HR-04):
không tự loại, không xếp hạng có ngưỡng cắt, không liên hệ ứng viên.

## 2. Loại dữ liệu theo workflow (`data_classes` của pack)

| Workflow | data_classes | Dữ liệu nhạy cảm (NĐ 13 Đ.2 k.4) |
|---|---|---|
| WF-HR-02 | `payroll`, `employee_identifier` | Thông tin tài chính cá nhân (lương, khoản mục). |
| WF-HR-08 | `employee_personal_data`, `health_data`, `social_insurance`, `ticket_attachment` | **Có** — tình trạng sức khoẻ (chứng từ ốm đau/thai sản). |
| WF-HR-12 | `employee_personal_data`, `social_insurance` | Thông tin BHXH. |
| *(1.2)* WF-HR-15 | theo pack (ticket SSC, mã NV, headcount tổng hợp) | Không có dữ liệu ứng viên. Ticket nghỉ việc có trường lý do (tự do) — xem §9A.1. |
| *(1.2)* WF-HR-04 | `candidate_cv` (phân loại nội bộ **nhạy cảm**, `data_classes.py`) | Thông tin ứng viên; cột nhóm đo lường tự khai (§9A.2) xử lý như dữ liệu nhạy cảm. |
| *(1.2)* WF-HR-07 | `employee_personal_data`, `labor_contract` | Hợp đồng có thể mang mức lương (tài chính cá nhân) — §9A.3, C-11. |
| *(1.2)* WF-HR-10 | `employee_personal_data`, `children_data` (**nhạy cảm**) | **Có** — dữ liệu của trẻ em (NĐ 13 Đ.20). |
| *(1.2)* WF-HR-11 | `employee_personal_data` | — |
| *(1.2)* WF-HR-13 / WF-HR-14 | `employee_identifier`, `employee_personal_data` (+ `ticket_content` ở WF-HR-14) | Lý do nghỉ tự do có thể chứa sức khoẻ / gia đình — §9A.5. |

Chủ thể dữ liệu: người lao động của FPTShop và Long Châu (HO dùng chung). *(1.2)* Thêm: **ứng viên** (H1, H2)
và **con của người lao động** (H7, WF-HR-10).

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
| File tải lên (file tay C&B của WF-HR-02, mẫu BHXH) | MinIO `tenants/<tenant>/uploads/<upload_id>/` (`routes_uploads.py`) | *(1.1)* Theo nhóm dữ liệu nghiêm nhất của các lượt chạy đã dùng tệp: HR = **nhạy cảm, 30 ngày mặc định** (`workflow.artifacts.retention_days.sensitive`, 1–3650, theo tenant, Portal "Lưu giữ tệp của quy trình", audit `admin.workflow_ocr_setting.set`) | *(1.1)* Cùng job hằng ngày `job:workflow-ocr-expiry` (`artifact_retention.expire_all`), audit `workflow.artifacts {action: expire, deleted{area:{category:n}}}`, metric `agentos_artifact_expired_total`; **không xoá khi lượt chạy còn phiếu duyệt `pending`**. `test_gov2_retention.py`. **Đã hiện thực trong code**; hiệu lực trên CI khi nhánh được deploy. |
| Kết quả (file đối chiếu, file mẫu BHXH, output step) | MinIO `runs/<run_id>/…`, `tenants/<tenant>/runs/<run_id>/…` + bảng run/run_steps (Postgres, tenant RLS) | *(1.1)* Tệp kết quả: theo nhóm dữ liệu của workflow (HR = nhạy cảm, 30 ngày mặc định), như dòng trên | *(1.1)* Cùng job; tệp của lượt chạy còn chờ duyệt được giữ tới khi phiếu đóng; prefix của run không có trong DB được giữ và đếm (`orphans`). **Còn mở:** hàng bảng run/run_steps/`artifacts` (metadata, output JSON) chưa có hạn — giữ để audit AIMS (nợ mới, xem handoff GOV2). |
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
- *(1.1)* **Kiểm soát kỹ thuật cho C-1 đã có (fail-closed):** workflow khai báo dữ liệu cá nhân (`data_classes`)
  chỉ được gọi LLM trên tier tự host (`config_llm.tier_is_self_hosted`: `openai_compat` + endpoint nội bộ).
  Publish bị từ chối (`PublishRefused('llm_data_class')`) và lúc chạy lệnh gọi bị chặn TRƯỚC khi gửi
  (`DataClassTierRefused`), có metric `agentos_llm_data_class_refused_total` + audit `llm.data_class.refused`;
  không có đường dự phòng ra ngoài (`runtime/ai/llm_data_class_guard.py`, `test_gov2_llm_guard.py`). Vì vậy
  rủi ro R1 không còn phụ thuộc vào việc D kiểm tay; việc còn lại của C-1 là **khả dụng**: tier phải tự host
  thì WF-HR-08 mới publish/chạy được.
- **Điều kiện C-1 (chặn):** TD-0306 (chưa có vLLM trên GPU công ty cho prod) và TD-0307 (CI có thể rơi về
  default code là nhà cung cấp ngoài nếu `env.ci` không đặt tier) **còn mở**. Trước dữ liệu thật, D xác
  nhận tier `standard` và `vision` trên CI trỏ endpoint tự host của công ty. Không đạt ⇒ không có dữ
  liệu thật nào vào WF-HR-08.

## 8. Rủi ro và giảm thiểu

| # | Rủi ro | Khả năng / Tác động | Giảm thiểu | Còn lại |
|---|---|---|---|---|
| R1 | Dữ liệu sức khoẻ rời hạ tầng công ty qua LLM ngoài | Thấp khi C-1 đạt / Rất cao | Tier tự host, không failover, redact fail-closed; *(1.1)* guard data-class chặn publish + lệnh gọi trên tier không tự host | *(1.1)* Thấp (chặn bằng code; C-1 còn lại = khả dụng) |
| R2 | Ảnh chứng từ tồn lâu trong MinIO | Trung bình / Cao | Hạn 30 ngày, job xoá hằng ngày, audit | Thấp |
| R3 | File tải lên / kết quả không có hạn lưu | Cao / Trung bình | C-3; *(1.1)* hạn theo nhóm dữ liệu + job xoá hằng ngày + audit | *(1.1)* Thấp sau khi deploy; metadata bảng run còn giữ |
| R4 | Lộ dữ liệu giữa hai tenant (HO dùng chung) | Thấp / Cao | RLS, ref theo tenant, header tenant | Thấp; C-4 xác nhận gateway |
| R5 | OCR đọc sai ⇒ hồ sơ BHXH sai | Trung bình / Trung bình | Ngưỡng 0.95 trong definition ⇒ người; file chỉ khi liên tục ∧ khớp; HR duyệt + tự nộp | Thấp |
| R6 | Luật C&B bỏ sót lỗi | Trung bình / Thấp | Recall 0.882 / precision 1.0 synthetic; Tiền lương duyệt | Trung bình tới khi có luật thật (HRB-12) |
| R7 | Lấy thừa trường | Thấp / Trung bình | Danh sách trường cố định trong pack, tool chỉ READ | Thấp |
| R8 | Ticket SSC của tenant này chạy ở tenant kia | Thấp / Trung bình | Ticket trigger SSC **chưa bật** (chỉ chat/run theo `ticket_id`) | OQ-H6-2 |
| R9 *(1.2)* | Phân biệt đối xử khi sàng lọc ứng viên (trực tiếp hoặc qua biến đại diện) | Trung bình / Rất cao | Lint `sensitive_attribute` chặn thuộc tính nhạy cảm trong tiêu chí / cột bằng chứng; cột nhóm không vào bộ chấm; đo 4/5 mỗi lượt, lệch ⇒ không xuất file, run `degraded`; HR duyệt mọi shortlist | Trung bình tới khi có tiêu chí JD thật + định nghĩa nhóm (C-9) |
| R10 *(1.2)* | Ứng viên không biết có AI hỗ trợ sàng lọc | Cao (chưa có lời thông báo) / Cao | C-7: lời thông báo + kênh do HR/Pháp chế cung cấp trước dữ liệu thật | Cao tới khi C-7 đạt — chặn dữ liệu thật |
| R11 *(1.2)* | Danh sách đen ứng viên không có cơ sở pháp lý | — / Rất cao | WF-HR-03 **không triển khai**; không có bảng tham chiếu nào được tạo | Không phát sinh khi chưa triển khai (C-10) |
| R12 *(1.2)* | Lộ / sai dữ liệu trẻ em | Thấp / Cao | Đúng 2 trường, chỉ đối chiếu, tin nhắn cho CBNV không kèm dữ liệu con, ghi Inside chỉ dòng khớp sau HR duyệt, hạn lưu nhạy cảm 30 ngày | Thấp |
| R13 *(1.2)* | Tái nhận diện người qua nhóm nhỏ trong báo cáo tổng hợp | Trung bình / Trung bình | Nhóm tối thiểu **5** (§9A.5, C-13), ẩn trong định nghĩa | Thấp (C-13 đạt trong code) |
| R14 *(1.2)* | Kết quả trung gian giữ dòng theo người (mã NV, lý do tự do) trong bản ghi run | Trung bình / Trung bình | Không gọi model; tệp kết quả chỉ tổng hợp; hạn lưu theo nhóm dữ liệu | Trung bình (C-14) |

## 9. Điều kiện trước khi xử lý dữ liệu thật (đều phải đạt)

- **C-1** Tier LLM `standard` + `vision` trên CI là tự host của công ty (TD-0306/TD-0307) — D xác nhận, ghi bằng chứng. *(1.1: rò rỉ đã bị chặn bằng code — guard data-class; điều kiện còn lại là tier tự host để WF-HR-08 publish được. **Một phần đạt.**)*
- **C-2** Mẫu thật dùng đo lại (recall C&B, OCR ≥ 0.95) được ẩn danh trước, lưu theo §5.
- **C-3** Hạn lưu + job xoá cho file tải lên và kết quả của run (đề xuất 30 ngày); tới khi có, xoá tay sau mỗi đợt + audit. *(1.1: **đạt trong code** — nhạy cảm 30 ngày mặc định, job hằng ngày, giữ khi còn chờ duyệt; xác nhận trên CI sau deploy. Metadata bảng run ngoài phạm vi.)*
- **C-4** Xác nhận trên kind/CI agentgateway chuyển tiếp `X-AgentOS-Tenant`.
- **C-5** Pháp chế xác nhận cơ sở pháp lý §4 cho dữ liệu sức khoẻ; thông báo xử lý tới người lao động cập nhật.
- **C-6** Role duyệt thật (Phòng Tiền lương, HR QHLĐ) thay `hr.approver` stand-in trước khi người ngoài nhóm pilot duyệt. *(1.2: thêm role duyệt TA cho H2, QHLĐ cho H5 — hiện `hr.lead` đứng thay — HRBP cho H8.)*
- **C-7** *(1.2, H1/H2)* Lời thông báo cho ứng viên (có AI hỗ trợ sàng lọc, đánh giá gì, HR quyết định, cách xin người xem lại) + kênh đưa tới ứng viên — **khoảng trống dữ liệu của HR**, Pháp chế duyệt; công bố trước dữ liệu thật.
- **C-8** *(1.2, H1/H2)* Kho pool ứng viên được chọn (HR/IT), có khoá tự nhiên, chính sách PII (che cột liên hệ trước khi H2 đọc) và hạn lưu; Pháp chế xác nhận cơ sở pháp lý cho dữ liệu ứng viên (§9A.1).
- **C-9** *(1.2, H2)* HR + Pháp chế định nghĩa nhóm đo lường, kênh tự khai **tự nguyện, tách khỏi CV**, và cách báo ứng viên không khai; tiêu chí thật theo JD.
- **C-10** *(1.2, H1)* Danh sách đen (WF-HR-03): không xử lý cho tới khi có nguồn, tiêu chí, người duy trì và cơ sở pháp lý được Pháp chế duyệt — hoặc bỏ hẳn.
- **C-11** *(1.2, H5)* Nhóm dữ liệu `labor_contract` được phân loại `sensitive` trong `data_classes.py` (hợp đồng mang mức lương); hiện bảng chưa có nên rơi về `personal` (fail-closed, hạn lưu 90 ngày). Trường mẫu eContract thật được xác nhận.
- **C-12** *(1.2, H7)* Bước OCR giấy khai sinh (khi generator có) chỉ trích đúng 2 trường được duyệt, chạy tier vision tự host, ngưỡng trong định nghĩa; trích thêm trường ⇒ sửa DPIA trước. Định dạng nạp EHO được EHO chốt (WF-HR-11). *(Đạt trong pack cho phần OCR — 2 trường, tích hợp 3i; còn định dạng EHO.)*
- **C-13** *(1.2, H8)* Định nghĩa báo cáo nhóm (`grouped_summary_report`, `grouped_rate`) ẩn được nhóm < 5 (tham số `min_group_size`, mặc định 5, quản trị chỉ được tăng); tới khi có, WF-HR-13/14 giữ `tested`. Áp cho `group_pass_rate` của H2 trước khi báo cáo nhóm nhỏ ra ngoài HR. *(**Đạt trong code** — `library-hr` 1.3.0; `group_pass_rate@1.1.0` gắn nhóm nhỏ `khong_du_mau`, không bao giờ coi là đạt.)*
- **C-14** *(1.2, H2/H8)* Hạn lưu nhật ký: giữ vết quyết định (phiếu duyệt, tỷ lệ theo nhóm) ≥ 6 tháng theo EU AI Act Đ.26(6) trong khi dòng ứng viên giữ 30 ngày — HR + Pháp chế chốt; kết quả trung gian theo người của H8 được tối thiểu hoá (bỏ lý do tự do khỏi output trước dữ liệu thật).

## 9A. Phạm vi mở rộng 1.2 — H1, H2, H5, H7, H8

Áp dụng chung: worker HO dùng chung ở `fptshop` + `long_chau`, tenant cô lập như §6; guard data-class (§7, 1.1)
chặn mọi lệnh gọi LLM trên tier không tự host cho workflow có dữ liệu cá nhân; hạn lưu tệp tải lên và kết quả theo
nhóm dữ liệu nghiêm nhất của workflow (§5: `sensitive` 30 ngày, `personal` 90 ngày mặc định,
`config_tunables.ARTIFACT_RETENTION_DAYS_DEFAULT`; nhóm lạ ⇒ `personal`, fail-closed). Mọi giá trị nghiệp vụ còn
thiếu được ghi ở `docs/integrations/open-questions-hr-ams.md`, không suy đoán.

### 9A.1 Dữ liệu tuyển dụng — H1 (WF-HR-01, WF-HR-03, WF-HR-15)

- **Đang triển khai:** chỉ WF-HR-15 (`tested`): metadata ticket SSC nghỉ việc / tuyển dụng của đúng công ty
  (`company_code = ${tenant.ssc_company}`), trường của ticket nghỉ việc và headcount tổng hợp; chỉ đọc, không gọi model,
  **không có dữ liệu ứng viên**. Tối thiểu hoá còn nợ: `get_ticket` đọc mọi trường kể cả lý do — thu hẹp khi bước phân
  loại có (handoff H1 P2).
- **Chưa triển khai (`deploy:false`)**: WF-HR-01 (gom CV, họ tên, email, SĐT từ SharePoint / Bapp vào pool ứng viên) và
  WF-HR-03 (báo cáo nguồn + đối chiếu danh sách đen). DPIA này **chỉ cho phép** chúng chạy trên dữ liệu synthetic tới
  khi C-7, C-8, C-10 đạt và RAI H1 được ký lại cho workflow đó.
- **Mục đích:** gom hồ sơ ứng viên về một nơi để HR sàng lọc một vị trí đang tuyển; chuẩn hoá email / SĐT
  (`contact_fields_normalize`: không hợp lệ ⇒ `null`, không đoán) và đánh dấu hồ sơ trùng.
- **Cơ sở pháp lý đề xuất:** sự đồng ý của ứng viên khi nộp hồ sơ (NĐ 13 Đ.11) kèm thông báo xử lý (Đ.13) — ứng viên chưa
  có hợp đồng lao động nên căn cứ Đ.17 của §4 không áp dụng thẳng. **Điều kiện:** Pháp chế xác nhận (C-8).
- **Danh sách đen:** không có nguồn, tiêu chí hay cơ sở pháp lý (template "Nên họp", rủi ro phân biệt đối xử) ⇒ không
  xử lý (C-10, R11).

### 9A.2 Sàng lọc CV — H2 (WF-HR-04, rủi ro cao EU AI Act Phụ lục III 4(a))

| Mục | Nội dung |
|---|---|
| Dữ liệu | Liên hệ ứng viên nằm trong pool (H1) và **không** vào bộ chấm; văn bản CV (OCR ảnh CV là bước tuỳ chọn, chỉ tier tự host); cột bằng chứng `ma_ho_so, so_nam_kinh_nghiem, bang_cap, ky_nang`; điểm (`criteria_met`, lý do từng tiêu chí, `criteria_met_count`); cột nhóm đo lường `nhom_do_luong` (chỉ để đo chênh lệch, nối sau khi chấm, không bao giờ là cột bằng chứng). |
| Mục đích | Hỗ trợ HR — không ra quyết định. |
| Cơ sở pháp lý | Như §9A.1 (đồng ý + thông báo, C-7, C-8). Cột nhóm: tự khai **tự nguyện**, đồng ý riêng, chỉ dùng cho tỷ lệ tổng hợp (C-9). |
| Tối thiểu hoá | Bộ chấm giữ đúng cột bằng chứng khai báo (select trong định nghĩa; golden: `nam_sinh` có trong pool, không có trong điểm); lint `sensitive_attribute` chặn giới tính, tuổi/năm sinh, dân tộc, tôn giáo, hôn nhân, mang thai, sức khoẻ, quê quán, ảnh trong tiêu chí / cột bằng chứng. |
| Hạn lưu | `candidate_cv` = nhạy cảm ⇒ tệp tải lên + kết quả run **30 ngày mặc định** (khớp RAI H2), giữ khi còn phiếu duyệt `pending`. Vết quyết định ≥ 6 tháng: C-14. |
| LLM | Chỉ tier tự host (guard data-class: publish bị từ chối `llm_data_class` trên tier ngoài — đã kiểm trên :5434). Chấm điểm deterministic, không model. |
| Người duyệt | `s05_approval` mỗi lượt chạy (`hr.approver`, stand-in cho role duyệt TA — C-6). HR từ chối ⇒ không có gì tiếp theo. |
| Không tự loại | Bộ chấm trả **mọi** ứng viên (left join), không có cột quyết định / loại / ngưỡng cắt; shortlist liệt kê mọi ứng viên kèm lý do. Lệch 4/5 ⇒ không xuất file, run `degraded`, HR vẫn xem tỷ lệ. |
| Thông báo ứng viên | Nghĩa vụ (NĐ 13 Đ.13, EU AI Act Đ.26(7)/Đ.50): báo trước khi sàng lọc rằng có AI hỗ trợ, đánh giá tiêu chí gì, HR quyết định, cách xin người xem lại. **Nội dung + kênh = khoảng trống dữ liệu của HR** (C-7). |

### 9A.3 Hợp đồng lao động — H5 (WF-HR-07; WF-HR-06 chưa triển khai)

- **Dữ liệu:** mã NV, họ tên, chức danh, đơn vị, loại biến động, ngày hiệu lực, ngày hết hạn HĐ (7 cột cố định); tệp HĐ
  đã ký đi qua run (`get_signed_file` → `attach_contract`). Một CBNV mỗi lượt chạy; người ký là run input, không suy đoán.
- **Mục đích / cơ sở:** thực hiện hợp đồng lao động và nghĩa vụ của người sử dụng lao động (Bộ luật Lao động) — như §4.
- **Ghi hệ thống:** 3 lần ghi L3 (tạo HĐ, trình ký eContract, lưu Inside), mỗi lần sau một bước duyệt (HR `hr.approver`,
  QHLĐ `hr.lead` stand-in); không gọi model.
- **Hạn lưu:** `labor_contract` chưa có trong bảng phân loại ⇒ `personal` 90 ngày; HĐ mang mức lương nên phải là
  `sensitive` 30 ngày (C-11). Bản gốc HĐ ở eContract / Inside theo hệ thống nguồn.
- **WF-HR-06 (Đánh giá 360):** không triển khai — khảo sát là sub-system tương lai của AgentOS (B 2026-10-25); cần DPIA
  xem lại khi có.

### 9A.4 Hỗ trợ CBNV — H7 (WF-HR-10 dữ liệu trẻ em, WF-HR-11)

- **HR-05** (reset mật khẩu / Authen) là trả lời hướng dẫn trên `kb_chat`, không xử lý dữ liệu nào ngoài lượt hội thoại
  có guard (§4.5 rules).
- **WF-HR-10 — dữ liệu trẻ em, đúng 2 trường:** `full_name`, `birth_date` của con, chỉ để đối chiếu với thông tin CBNV đã
  khai trên Inside; chỉ 2 trường này được nhập Inside (L3) và chỉ dòng khớp, sau HR duyệt. Tin nhắn cho CBNV không kèm dữ
  liệu của con. Bước OCR (`document_text_extract` → `document_ocr_fields@1.0.1`) trích **đúng 2 trường** `full_name`, `birth_date` (tích hợp 3i); LLM chỉ tier tự host (guard data-class, `children_data`).
- **Cơ sở pháp lý:** NĐ 13 Đ.20 (dữ liệu trẻ em) — xử lý phục vụ quyền lợi của trẻ (đợt chi Trung thu / Quốc tế thiếu
  nhi) theo yêu cầu của chính CBNV là cha/mẹ đã khai và tải giấy khai sinh lên; đồng ý của cha/mẹ thể hiện qua việc tự
  khai. **Điều kiện:** Pháp chế xác nhận (C-5 mở rộng).
- **Hạn lưu:** `children_data` = nhạy cảm ⇒ 30 ngày mặc định.
- **WF-HR-11:** họ tên + nội dung riêng của CBNV do HR tải lên, trộn deterministic, HR duyệt trước khi nạp EHO; 90 ngày
  (`personal`).

### 9A.5 Phân tích nhân sự — H8 (WF-HR-13, WF-HR-14)

- **Đầu ra chỉ là số tổng hợp theo nhóm** (vùng / chức danh / nhóm thâm niên; nhóm lý do), không có mã NV hay họ tên;
  danh sách luân chuyển theo người (TT5) bị chặn bằng guard và run `degraded` kèm lý do.
- **Nhóm tối thiểu 5:** một nhóm có dưới 5 người không được hiện số riêng (C-13). Tham số `min_group_size` mặc định 5,
  `max(5, …)` — quản trị chỉ được tăng; đầu ra `suppressed` chỉ là số nhóm bị ẩn (`grouped_summary_report@1.1.0`,
  `grouped_rate@1.1.0`, `library-hr` 1.3.0, tích hợp 3i). Hai workflow nay `published` trên dữ liệu synthetic.
- **Luật "≤ 5 ngày rồi về lại"** là tham số định nghĩa `max_days` (mặc định 5), không phải dữ liệu cá nhân thêm.
- **Rủi ro còn lại:** kết quả trung gian giữ dòng theo người (mã NV) và, khi WF-HR-14 đọc được trường lý do, lý do tự do
  có thể chứa sức khoẻ / gia đình ⇒ tối thiểu hoá trước dữ liệu thật (C-14, R14). Không gọi model.

## 10. Phê duyệt

| Vai trò | Người | Ngày | Ghi chú |
|---|---|---|---|
| Bên kiểm soát dữ liệu / đại diện BOD / CTO | khoipd (KhoiPD@fpt.com) | 2026-10-25 | Ký theo thẩm quyền B giao 2026-10-25 (trích ở đầu). Chấp nhận rủi ro còn lại §8 với điều kiện §9. |
| Bên kiểm soát dữ liệu / đại diện BOD / CTO — bản 1.2 | khoipd (KhoiPD@fpt.com) | 2026-10-25 | Ký phần mở rộng §9A (H1, H2, H5, H7, H8) theo cùng thẩm quyền. Chấp nhận R9–R14 với điều kiện C-7..C-14; dữ liệu thật của các workflow này chỉ khi các điều kiện liên quan đạt. |

Xem lại: khi thêm workflow HR (H1, H5, H7, H8 — T-40), khi đổi hạn lưu, hoặc khi một điều kiện §9 đổi trạng thái.
*(1.2)* Đã xem lại cho H1, H2, H5, H7, H8 (§9A). Xem lại tiếp: khi triển khai WF-HR-01/03/06, khi bước OCR giấy khai
sinh hay bước ẩn nhóm nhỏ có, hoặc khi có H3 (chatbot ứng viên).

## 11. Lịch sử sửa đổi

| Phiên bản | Ngày | Nội dung | Ảnh hưởng chữ ký |
|---|---|---|---|
| 1.0 | 2026-10-25 | Bản ký (§10). | — |
| 1.1 | 2026-10-25 | Factory GOV2: guard data-class cho LLM (C-1 phần rò rỉ, R1), hạn lưu theo nhóm dữ liệu + job xoá cho tệp tải lên và kết quả (C-3, R3). Cập nhật §5, §7, §8, §9. Bằng chứng: `docs/_handoff/digital-worker-factory-gov2.md`. | Không đổi kết luận hay chữ ký 1.0: chỉ thêm kiểm soát; các điều kiện còn lại của §9 giữ nguyên. Người ký xem lại khi C-1 đạt hẳn. |
| 1.2 | 2026-10-25 | Factory Stage 3 (S3i-gov): mở rộng cho H1 (dữ liệu tuyển dụng), H2 (sàng lọc CV, rủi ro cao), H5 (hợp đồng lao động), H7 (hỗ trợ CBNV gồm dữ liệu trẻ em — 2 trường), H8 (phân tích nhân sự, nhóm tối thiểu 5). Thêm §9A, dòng §1/§2, rủi ro R9–R14, điều kiện C-7..C-14. Sau tích hợp 3i: C-13 đạt trong code, OCR WF-HR-10 đúng 2 trường; WF-HR-10/13/14 `published` trên dữ liệu synthetic. Bằng chứng: `docs/_handoff/digital-worker-factory-stage-3-h{1,2,5,7,8}.md`, `-stage-3i-gen.md`. | **Ký lại** (§10, khoipd 2026-10-25) cho phần mở rộng; nội dung và chữ ký 1.0/1.1 giữ nguyên. |
