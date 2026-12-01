# DW-AMS — SR-06.1 / SR-07.1 / SR-08.1: Hỗ trợ xuất data

> Tài liệu phân tích yêu cầu (issue #2613). Nguồn: mô tả quy trình AMS (2026-12-01) đối chiếu
> code nhánh `ci` @ `62c1d5a5` — pack `services/runtime/workforce_seed/packs/ams-w7-data-export.json`
> (W7 "An Xuất Dữ Liệu") + bảng của W1 trong `ams-w1-ticket-coordination.json`.
> Hộp thư bot **`<oshin-bot-mailbox>`** đang chờ IT cấp → **mock** ở mọi chỗ gửi/đọc mail, gắn thật sau.

---

## 1. Ba use case — chung một luồng, khác tham số theo chuỗi

| | SR-06.1 | SR-07.1 | SR-08.1 |
|---|---|---|---|
| Chuỗi | ICT (FPTShop) | Vaccine (Long Châu) | Nhà thuốc (Long Châu) |
| Project Jira | **FADS** | **VADS** | **TADS** |
| Workflow | `wf_ams_sr_06_1` | `wf_ams_sr_07_1` | `wf_ams_sr_08_1` |
| Tenant | fptshop + long_chau | long_chau | long_chau |
| Tiêu đề mail | `[Request - Data - ICT] Hỗ trợ xuất data <title>` | `[Request - Data - VAC] Hỗ trợ xuất data <title>` | `[Request - Data - Thuốc] Hỗ trợ xuất data <title>` |
| CC riêng (ngoài nhóm chung) | `<cc-ict-1..3>` | `<cc-vac-1..3>` | `<cc-lc-1..3>` |
| PL | Data | Data | GORIC |
| Label thêm | `Oshin` | `Oshin` | `Oshin` + **GORIC** |
| Epic | `1.39.FADS. Hỗ trợ xuất data` | `3.1.4.VR. Hỗ trợ xuất data` | `3.13.AMS. Hỗ trợ xuất Data` |
| API chức danh (Inside) | `<inside-ict-host>` · `get-info-employee-by-employee` | `<inside-lc-host>` · `get-employee-contact-by-employee` | host LC (như SR-07.1) |

**CC chung cả 3 chuỗi:** `<cc-common-1..5>`, `<ams-group-mailbox>` + `<monitor>`.
**To chung:** `<data-approver>` (người duyệt xuất data cuối). **From:** `<oshin-bot-mailbox>` (mock).

> Đề xuất: mọi dòng trong bảng trên là **dữ liệu** (một bảng cấu hình theo chuỗi, sửa được không cần
> deploy) — workflow chỉ đọc `chain` → lấy dòng tương ứng. Không hardcode trong bước.

---

## 2. Sơ đồ luồng tổng thể (chung 3 UC)

Ô có viền đậm/ghi chú `⟨theo chuỗi⟩` = bước chung nhưng giá trị lấy từ bảng §1.

```mermaid
flowchart TD
    A([Ticket mới trên Jira]) --> B["W1-01 quét ticket<br/>xác định use case theo project<br/>⟨FADS→SR-06.1 · VADS→SR-07.1 · TADS→SR-08.1⟩"]
    B --> C["Bước 2.1 — Kiểm đủ thông tin<br/>(kiểm SONG SONG 4 mục)<br/>① Mục đích ② Thời gian<br/>③ Rule lấy data ④ File template Excel"]
    C -->|Thiếu ≥1 mục| C8["Bước 8 — 1 comment DUY NHẤT<br/>'Dear anh/chị &lt;reporter&gt;, nhờ anh/chị bổ sung …'<br/>liệt kê TẤT CẢ mục thiếu"]
    C8 -.->|Requester bổ sung| C
    C -->|Đủ| D["Bước 4.1 — Kiểm xác nhận TBP/BOD<br/>(xem sơ đồ §3)"]
    D -->|Chưa hợp lệ| D8["Bước 8 — comment yêu cầu<br/>bổ sung confirm đúng người<br/>'Dear anh/chị &lt;reporter&gt;, …'"]
    D8 -.->|Requester bổ sung| D
    D -->|Hợp lệ / không cần| E["Bước 4.2 — Gửi mail xin approve<br/>From <oshin-bot-mailbox> (MOCK) · To &lt;data-approver&gt;<br/>CC ⟨theo chuỗi⟩ + monitor + &lt;ams-group-mailbox&gt;<br/>Tiêu đề ⟨theo chuỗi⟩ · đính kèm template"]
    E --> W{"Chờ phản hồi<br/>của người duyệt (&lt;data-approver&gt;)"}
    W -->|Chưa có| W
    W -->|Approve| F["Bước 4.3 — Phiếu duyệt cho AMS<br/>chọn Assignee (account + mã Inside)"]
    F --> G["Cập nhật ticket<br/>• Assignee<br/>• Label Oshin ⟨+GORIC nếu TADS⟩<br/>• Status → Confirm<br/>• PL + Epic ⟨theo chuỗi⟩"]
    G --> H["Comment bằng PAT Monitor, tag assignee<br/>'Dear anh/chị &lt;assignee&gt;, nhờ anh/chị hỗ trợ…<br/>Em đính kèm tiêu đề mail đã có confirm của &lt;data-approver&gt;: …'"]
    H --> Z([Người AMS được giao xuất data — ngoài hệ thống])
    W -->|Không approve| R["Comment bằng PAT Monitor, tag reporter<br/>'Dear anh/chị &lt;reporter&gt; yêu cầu xuất data<br/>không được người duyệt (&lt;data-approver&gt;) approve…<br/>Phản hồi của người duyệt (&lt;data-approver&gt;): …'"]
    R --> R5([Bước 5 theo quy trình gốc])

    classDef mock fill:#fff3cd,stroke:#b58105,color:#000;
    classDef chain stroke-width:3px;
    class E,W mock;
    class B,E,G chain;
```

Chú giải: 🟨 vàng = phụ thuộc hộp thư `<oshin-bot-mailbox>` (đang mock) · viền đậm = có giá trị riêng theo chuỗi.

---

## 3. Bước 4.1 — Logic xác định ai phải confirm (chung 3 UC)

```mermaid
flowchart TD
    S([Ticket đủ 4 thông tin]) --> P["Đọc header cột của template Excel<br/>(KHÔNG đưa dữ liệu qua LLM)"]
    P --> Q{"Có cột thuộc 9 loại<br/>PII trực tiếp?"}
    Q -->|Có| BOD{"Reporter là BOD?"}
    BOD -->|Có| OK([Không cần confirm → 4.2])
    BOD -->|Không| NB["Cần confirm của BOD<br/>thuộc line của reporter<br/>(kể cả reporter là trưởng/phó phòng)"]
    Q -->|Không| T["Tra chức danh reporter<br/>(API Inside ⟨host theo chuỗi⟩)"]
    T --> TL{"Reporter ≥ phó phòng<br/>(hoặc là BOD)?"}
    TL -->|Có| OK
    TL -->|Không| NT["Cần confirm của TBP<br/>người confirm ≥ phó phòng"]
    NB --> V{"Tìm confirm hợp lệ trên ticket<br/>• comment trực tiếp của người đó, hoặc<br/>• ảnh đính kèm có đủ nội dung confirm"}
    NT --> V
    V -->|Có, đúng người, đủ cấp| OK
    V -->|Không| B8([Bước 8 — comment yêu cầu bổ sung confirm])
```

**9 loại PII trực tiếp (có ≥1 cột ⇒ cần BOD):** họ và tên · CCCD/CMND/hộ chiếu · ảnh chân dung/video ·
số điện thoại · email cá nhân · vân tay · địa chỉ cư trú · tài khoản MXH · tài khoản ngân hàng.

**Danh sách BOD:** 6 người — lưu thành **bảng dữ liệu** `<bod-list>` (không ghi tên trong repo, Q18).

---

## 4. So với hệ thống hiện tại (code `ci`)

| Khía cạnh | AMS mô tả (đích) | Hiện tại | Việc cần làm |
|---|---|---|---|
| Phạm vi | **Điều phối**: kiểm → xin duyệt → phân công; người AMS tự xuất | W7 **tự xuất** (`data-warehouse.export_by_template`) + gửi signed link cho requester | Viết lại 3 workflow, bỏ bước xuất (chờ B chốt — Q1) |
| Route | Theo project FADS/VADS/TADS | Regex "chuỗi ICT/Vaccine/Nhà thuốc", `project` rỗng (`ams_use_case_keywords`) | Gắn `project` cho keyword row |
| Thông tin bắt buộc | mục đích · thời gian · **rule lấy data** · **template** | `ams_required_fields`: mục đích · thời gian · xác nhận TBP/BOD · email requester | Sửa bảng: +rule, +template; bỏ email; confirm tách sang 4.1 |
| Hỏi bổ sung | 1 comment gom mọi mục thiếu | Đường `missing_fields` của W1-01 — cần kiểm có gom 1 lần | Verify + test |
| Kiểm confirm | Rule PII × chức danh × BOD, ảnh/comment | Chỉ kiểm có chữ "xác nhận TBP/BOD" | Skill mới (§5) |
| Duyệt | Người duyệt (&lt;data-approver&gt;) trả lời **mail** | 2 thẻ duyệt trong AgentOS (`ams.approver` → `platform.admin`) | Q2 |
| Mail | From Oshin, To/CC/tiêu đề theo chuỗi, khuôn 8 mục, đính kèm template | `send_mail` gửi link cho requester | Đổi bước + bảng chuỗi; mock sender |
| Ticket | assignee, label, status Confirm, PL/Epic, comment PAT Monitor | Comment kết quả + handoff W1-04 | Dùng `jira-write` (`jira_update_issue`, `jira_transition`, `jira_add_comment`) |

---

## 5. Hệ thống cần làm thêm

### Làm ngay được (không chờ ai)
1. **Bảng cấu hình theo chuỗi** (`chain` → project, tiêu đề mail, To, CC, PL, Epic, label, host Inside).
2. **Bảng BOD** + **bảng 9 loại PII** (tên cột/alias để so khớp header template) + **bảng thứ bậc chức danh** ("≥ phó phòng").
3. Sửa `ams_required_fields` cho 3 UC (4 mục) + route theo project.
4. **Skill đọc header template Excel** (qua `jira_get_attachment` → `csv_io.read_csv_robust`), so khớp PII deterministic — dữ liệu không qua LLM.
5. **Skill kiểm confirm**: tìm comment của người có thẩm quyền; ảnh đính kèm ⇒ đưa người duyệt xem (không tự tin OCR) — xem Q6.
6. Soạn mail theo khuôn 8 mục + comment Jira (assign/tag) — dùng skill soạn văn bản có sẵn.
7. Bước cập nhật ticket: assignee, label, transition Confirm, PL/Epic (`jira-write`).
8. **Mock** `mail.send_mail` từ `<oshin-bot-mailbox>` + mock "đọc phản hồi mail" để chạy E2E trước.

### Chờ bên ngoài
| Việc | Chờ ai | Tạm thời |
|---|---|---|
| Hộp thư `<oshin-bot-mailbox>` | IT (đang xin) | Mock |
| Tool **đọc phản hồi mail** (thread reply của &lt;data-approver&gt;) | Chủ hệ thống mail đăng ký Aegis | Mock / hoặc Q2 |
| API chức danh Inside (ICT + LC) lên Aegis | Chủ hệ thống Inside | Mock theo contract 2 URL |
| PAT của Monitor để comment "dưới tên Monitor" | AMS / Aegis credential | Dùng PAT bot, ghi chú |
| Field id Jira của PL / Epic / status Confirm trên FADS/VADS/TADS | AMS / Jira admin | Đọc bằng `jira_get_edit_fields` |

---

## 6. Câu hỏi cần làm rõ

**Phạm vi & duyệt**
1. **Bỏ hẳn bước tự xuất data** của W7 hiện tại (export + signed link), chuyển thành điều phối thuần? (đổi delegation level + RAI pack)
2. **Duyệt bằng mail:** hệ thống đọc reply mail của người duyệt (&lt;data-approver&gt;) rồi tự phân loại approve/không? Hay mail chỉ thông báo, người duyệt (&lt;data-approver&gt;) bấm duyệt trên AgentOS? Nếu đọc mail: tiêu chí "approve" là gì (từ khoá? trả lời trong thread nào?), ai được coi là người trả lời hợp lệ (chỉ &lt;data-approver&gt;, hay cả người được uỷ quyền)?
3. **Chờ phản hồi bao lâu** thì nhắc / leo thang? Có SLA không?
4. **Bước 5 "theo quy trình gốc"** khi không approve là gì — đóng ticket, chuyển status nào, hay chỉ chờ requester sửa rồi chạy lại từ 2.1?

**Kiểm thông tin & confirm**
5. "**Rule lấy data**" nhận biết thế nào — một field Jira riêng hay đoạn text trong mô tả? Tương tự "thời gian": chấp nhận dạng nào (tháng, khoảng ngày…)?
6. **Confirm bằng ảnh**: hệ thống có phải tự đọc ảnh không, hay chỉ cần thấy có ảnh rồi để AMS duyệt ở phiếu 4.3? (Khuyến nghị: không tự OCR quyết định — đưa người xem.)
7. "**BOD thuộc line của reporter**": lấy line từ đâu — API Inside trả về, hay một bảng BOD ↔ khối/chuỗi?
8. "**Từ phó phòng trở lên**": danh sách chức danh cụ thể (tên chức danh trả về từ API) để so — cần một bảng thứ bậc.
9. TBP confirm có cần đúng **TBP của chính reporter** (cùng phòng) hay bất kỳ ai ≥ phó phòng?
10. **9 loại PII** áp lên **tên cột** template — cần danh sách alias tên cột thực tế (vd "SĐT", "Phone", "Số ĐT KH"…). Có mẫu template thật (đã ẩn dữ liệu) để làm test không?
11. Mô tả có 2 câu hơi khác nhau: "chứa **số điện thoại** KH ⇒ BOD" vs "có **1 trong 9 cột** PII ⇒ BOD". Chốt dùng 9 loại?

**Mail & ticket**
12. "Thông tin người confirm: account – tên – chức danh" khi **không cần confirm** (reporter ≥ phó phòng / BOD) thì ghi gì?
13. Đính kèm template vào mail: đính kèm file thật hay link ticket? (template chỉ là mẫu cột, không phải data — xác nhận không có dữ liệu thật trong đó.)
14. **Phiếu chọn assignee (4.3)**: danh sách người AMS để chọn lấy từ đâu (bảng `ams_monitors`? nhóm theo chuỗi?), ai có quyền duyệt phiếu này?
15. Tên **status "Confirm"** và **transition** trên từng project FADS/VADS/TADS có giống nhau không?
16. "Comment **dưới tên Monitor**" — Monitor là ai khi ticket chưa có Monitor? (W1-01 hiện chuyển W1-02 gán Monitor trước — giữ hành vi đó?)
17. "Em đính kèm **tiêu đề mail** đã có confirm" — chỉ tiêu đề, hay cần cả nội dung/ảnh chụp reply?

**Dữ liệu nhạy cảm**
18. Danh sách email người thật (To/CC/BOD) được lưu thành **bảng seed trong repo** không, hay để admin nhập trên nền tảng? (luật P7: không đưa PII/host nội bộ vào repo nếu chưa được duyệt)

---

## 7. Đề xuất thứ tự làm

1. Chốt Q1, Q2 với B/AMS (quyết định khung luồng).
2. Mở issue GitLab + spec (`docs/specs/ams-sr-data-export.html`), approve.
3. Làm phần **không chờ ai** (§5 mục 1–8) với mock mail + mock Inside.
4. E2E trên dev EKS với 3 ticket mẫu (FADS/VADS/TADS) × các nhánh: thiếu thông tin · cần TBP · cần BOD · reporter ≥ phó phòng · approve · không approve.
5. Gắn `<oshin-bot-mailbox>` + API Inside + đọc mail thật khi có.
