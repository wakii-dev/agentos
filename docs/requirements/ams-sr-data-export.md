# AMS SR-06.1 / SR-07.1 / SR-08.1 — Hỗ trợ xuất data (điều phối)

> Tài liệu phân tích yêu cầu — issue **#2613**. Rev 2 (2026-12-01): cập nhật theo 23 ý phản hồi của
> người phụ trách + trace code nhánh `ci` (@`1413b9a5`).
> Nguồn: mô tả quy trình AMS · pack hiện tại `services/runtime/workforce_seed/packs/ams-w7-data-export.json`
> (W7) · bảng/luồng W1 trong `ams-w1-ticket-coordination.json`.
>
> **Phạm vi mới:** quy trình **điều phối** — kiểm thông tin → kiểm confirm → xin approve qua mail →
> phân công. **Hệ thống KHÔNG tự xuất data nữa** (bỏ `data-warehouse.export_by_template` + signed link).
>
> **Tạm gác:** mọi thông tin mail (hộp thư bot, To, CC, tiêu đề) — sẽ cung cấp sau, là **cấu hình**
> (không ghi vào repo); luồng mail chạy với **mock**. Làm các luồng khác trước.

---

## 1. Ba use case — chung một luồng, khác tham số theo chuỗi

| | SR-06.1 | SR-07.1 | SR-08.1 |
|---|---|---|---|
| Chuỗi | ICT | Vaccine | Nhà thuốc |
| Project Jira | **FADS** | **VADS** | **TADS** |
| Workflow | `wf_ams_sr_06_1` | `wf_ams_sr_07_1` | `wf_ams_sr_08_1` |
| Tenant | **fptshop** (bỏ long_chau) | long_chau | long_chau |
| PL | Data | Data | GORIC |
| Label | Oshin | Oshin | Oshin + GORIC |
| Epic | `1.39.FADS. Hỗ trợ xuất data` | `3.1.4.VR. Hỗ trợ xuất data` | `3.13.AMS. Hỗ trợ xuất Data` |
| Mail (To / CC / tiêu đề) | *cấu hình — chờ cung cấp* | *cấu hình* | *cấu hình* |

**Giống nhau cả 3 (không phụ thuộc chuỗi):** 4 thông tin bắt buộc · rule confirm (PII / chức danh /
BOD) · tra chức danh **song song cả 2 Inside (ICT + LC)** · danh sách BOD · bảng chức danh · khuôn
mail · phiếu duyệt chọn assignee · comment bằng PAT của Monitor.

> PL / Epic / Label / mail là **bảng cấu hình theo `project · use_case`** — workflow chỉ đọc dòng
> tương ứng. Bảng sẵn có: `ams_use_case_fields` (PL, Epic — chưa có dòng SR-06/07/08.1),
> `ams_ticket_tracking_labels` (label Oshin).

---

## 2. Sơ đồ luồng tổng thể (chung 3 UC)

Ô **viền đậm** = bước chung nhưng giá trị lấy theo chuỗi (§1). Ô **vàng** = phụ thuộc mail (mock).
Ô **đỏ** = đưa về tab **"Cần xử lý"** của trang Phiếu duyệt để AMS xử lý tay.

```mermaid
flowchart TD
    A([Ticket đã qua W1-01<br/>route theo project FADS / VADS / TADS<br/>Monitor đã có]) --> M0{"Có Monitor?"}
    M0 -->|Không| NR0["Cần xử lý: thiếu Monitor"]
    M0 -->|Có| C["Bước 2.1 — Kiểm đủ thông tin<br/>(kiểm SONG SONG 4 mục)<br/>① Mục đích ② Thời gian<br/>③ Rule lấy data ④ Template (file hoặc ảnh)"]
    C -->|Thiếu ≥1 mục| C8["Comment 1 LẦN, tag reporter<br/>liệt kê TẤT CẢ mục thiếu<br/>→ kết thúc run"]
    C -->|Đủ| D["Bước 4.1 — Kiểm confirm<br/>(sơ đồ §3)"]
    D -->|Không lấy được chức danh<br/>ở cả 2 Inside| D7["Comment: không lấy được chức danh<br/>→ nhờ liên hệ đội Inside cập nhật<br/>→ kết thúc run"]
    D -->|Thiếu / sai người confirm| D8["Comment yêu cầu bổ sung confirm<br/>→ kết thúc run"]
    D -->|Hợp lệ / không cần| E["Bước 4.2 — Gửi mail xin approve<br/>đính kèm template (file/ảnh) + link ticket<br/>To / CC / tiêu đề ⟨cấu hình theo chuỗi⟩"]
    E --> W{"Chờ phản hồi<br/>người duyệt"}
    W -->|Chưa có| W
    W -->|Approve| F["Bước 4.3 — Phiếu duyệt<br/>người duyệt = Monitor của ticket<br/>BẮT BUỘC điền: account + mã Inside assignee"]
    F --> G["Cập nhật ticket<br/>• Assignee<br/>• Label ⟨Oshin / +GORIC⟩<br/>• Status → 1. Confirm<br/>• PL + Epic ⟨theo chuỗi⟩"]
    G -->|Gán assignee lỗi| NR1["Cần xử lý: không tìm được assignee"]
    G -->|OK| H["Comment bằng PAT Monitor, tag assignee<br/>kèm tiêu đề + nội dung mail + phản hồi người duyệt"]
    H --> Z([Kết thúc run])
    W -->|Không approve| R["Cập nhật ticket + comment bằng PAT Monitor, tag reporter<br/>kèm tiêu đề + nội dung mail + phản hồi người duyệt<br/>(KHÔNG kéo status, KHÔNG gán assignee)"]
    R --> Z

    classDef mock fill:#fff3cd,stroke:#b58105,color:#000;
    classDef nr fill:#f8d7da,stroke:#a71d2a,color:#000;
    classDef chain stroke-width:3px;
    class E,W mock;
    class NR0,NR1 nr;
    class A,E,G chain;
```

---

## 3. Bước 4.1 — Ai phải confirm (chung 3 UC)

```mermaid
flowchart TD
    S([Đủ 4 thông tin]) --> T["Đọc template<br/>• file Excel/CSV → đọc header cột (deterministic)<br/>• ảnh → nhận diện tên cột (vision)<br/>dữ liệu KHÔNG qua LLM ngoài"]
    T --> Q{"Template có ≥1 cột thuộc<br/>9 loại PII trực tiếp?"}
    S --> API["Tra chức danh reporter<br/>gọi SONG SONG Inside ICT + Inside LC<br/>bên nào có thì lấy"]
    API -->|Cả 2 không có| X([Comment: không lấy được chức danh<br/>→ liên hệ đội Inside])
    Q -->|Có| B1{"Reporter thuộc<br/>danh sách BOD?"}
    B1 -->|Có| OK([Không cần confirm<br/>ghi lý do vào mail])
    B1 -->|Không| NB["Cần confirm của BOD<br/>(bất kỳ người nào trong danh sách BOD)<br/>kể cả reporter là trưởng/phó phòng"]
    Q -->|Không| L{"Chức danh reporter ≥ Phó phòng<br/>(bảng §4) hoặc là BOD?"}
    L -->|Có| OK
    L -->|Không| NT["Cần confirm của 1 người<br/>có chức danh ≥ Phó phòng<br/>(không bắt buộc cùng phòng reporter)"]
    NB --> V{"Tìm confirm trên ticket"}
    NT --> V
    V -->|Ảnh đính kèm confirm| OKI([Hợp lệ — KHÔNG kiểm người/chức danh<br/>vì không trích được từ ảnh])
    V -->|Comment của người confirm| VC{"Người comment đúng điều kiện?<br/>• cần BOD: thuộc danh sách BOD<br/>• cần TBP: chức danh ≥ Phó phòng<br/>(tra song song 2 Inside)"}
    VC -->|Đúng| OK2([Hợp lệ → 4.2])
    VC -->|Sai / không có| B8([Comment yêu cầu bổ sung confirm])
```

**9 loại PII trực tiếp** (có ≥1 cột ⇒ cần BOD; số điện thoại đã nằm trong 9 loại — một rule duy nhất):
họ và tên · CCCD/CMND/hộ chiếu · ảnh chân dung/video · số điện thoại · email cá nhân · vân tay ·
địa chỉ cư trú · tài khoản MXH · tài khoản ngân hàng.

**Danh sách BOD:** một bảng cấu hình (`<bod-list>`, 6 người) — **bất kỳ** BOD nào trong list comment
xác nhận đều hợp lệ. Reporter là BOD ⇒ không cần confirm.

---

## 4. Nhận diện chức danh

### 4.1 Danh sách chức danh "từ Phó phòng trở lên" — **dùng tạm (chốt 2026-12-01), AMS/HR xác nhận sau**

Inside trả chức danh dạng **chữ tự do** (`jobTitleName`) kèm **mã** (`jobTitleCode`) — không có cấp bậc chuẩn.
Nên so khớp theo `jobTitleCode` khi có bảng mã, fallback theo tên. Đề xuất bảng cấp (cao → thấp), so khớp sau khi chuẩn hoá (chữ thường, bỏ dấu, gộp khoảng trắng):

| Cấp | Chức danh (và biến thể thường gặp) | ≥ Phó phòng? |
|---|---|---|
| 1 | Chủ tịch HĐQT · Thành viên HĐQT | ✅ |
| 2 | Tổng giám đốc (CEO) · Phó tổng giám đốc | ✅ |
| 3 | Giám đốc khối / Giám đốc điều hành (Director) · Phó giám đốc khối | ✅ |
| 4 | Giám đốc (trung tâm / miền / vùng / chi nhánh / bộ phận) · Phó giám đốc (…) | ✅ |
| 5 | Kế toán trưởng | ❓ **chưa rõ** ⇒ "Cần xử lý" (`title_unknown`) |
| 6 | Trưởng ban · Phó ban | ❓ **chưa rõ** ⇒ "Cần xử lý" (`title_unknown`) |
| 7 | Trưởng phòng (Head of / Manager) | ✅ |
| 8 | **Phó phòng** (Deputy Manager) | ✅ — ngưỡng |
| — | Trưởng bộ phận | ❓ **chưa rõ** ⇒ "Cần xử lý" (`title_unknown`) |
| — | Trưởng nhóm (Team Leader) · Trưởng ca · Trưởng cửa hàng / Quản lý shop · Chuyên viên · Nhân viên · Dược sĩ / Bác sĩ … | ❌ |

> Cần AMS/HR: (a) xác nhận bảng trên; (b) **danh sách chức danh thật** đang có trên Inside ICT + LC
> (xuất distinct `jobTitleName`) để đối chiếu, tránh sót biến thể.

### 4.2 Có nên hardcode nhận diện chức danh? — **Không**, đề xuất:

1. **Bảng cấu hình** `title_rank` (chức danh/regex → cấp), sửa trên nền tảng không cần deploy — như
   các bảng `ams_*` hiện có. Không viết `if "trưởng phòng" in …` trong code/workflow.
2. **So khớp deterministic** (chuẩn hoá + regex/từ khoá theo bảng) — **không dùng LLM** để phán chức
   danh (quyết định quyền hạn phải lặp lại được, kiểm được).
3. **Chức danh lạ** (không khớp dòng nào) ⇒ **không đoán**: đưa về **"Cần xử lý"** (mã
   `title_unknown`) để AMS quyết + bổ sung vào bảng ⇒ bảng tự đầy dần.
4. Ưu tiên dài hạn: nếu Inside có trường **cấp bậc chuẩn** (vd `fptLevel` / job grade) thì so theo cấp
   thay vì tên — cần đội Inside xác nhận ý nghĩa trường đó.

---

## 5. Đọc template (file hoặc ảnh)

| Dạng | Cách đọc | Ghi chú |
|---|---|---|
| Excel / CSV đính kèm | `jira-files.jira_get_attachment` → đọc **dòng header** qua reader chung `csv_io.read_csv_robust` | deterministic; chỉ cần tên cột |
| Ảnh (chụp/screenshot template) | `jira_get_attachment` (đã hỗ trợ PNG/JPEG/WebP) → tier **vision** tự host nhận diện tên cột | output phải là danh sách tên cột; nhận diện không chắc ⇒ "Cần xử lý" (`template_unreadable`) |
| Có cả file lẫn ảnh / nhiều file | lấy hợp các cột | |
| Không có template | thiếu mục ④ → comment bổ sung (2.1) | |

So khớp tên cột ↔ 9 loại PII bằng **bảng alias** (vd "SĐT", "Số ĐT", "Phone", "Điện thoại KH" → số
điện thoại) — cấu hình, không hardcode; cần AMS cung cấp template mẫu thật (đã ẩn dữ liệu) để làm test.

---

## 6. Mail xin approve (bước 4.2) — khung, chờ thông tin

- To / CC / tiêu đề / hộp thư gửi: **cấu hình theo chuỗi**, không vào repo. Hộp thư bot đang chờ IT ⇒ **mock**.
- **Đính kèm:** file hoặc ảnh template. **Link ticket** trong nội dung.
- **Thông tin người confirm:** account – tên – chức danh; nếu **không cần confirm** ⇒ ghi **lý do**:
  "Reporter là BOD" / "Reporter có chức danh <X> (≥ Phó phòng), template không có dữ liệu cá nhân" /
  "Confirm bằng ảnh đính kèm trên ticket".
- **Phản hồi** của người duyệt (tiêu đề + nội dung mail + nội dung reply) được chép vào comment Jira ở
  cả hai nhánh approve / không approve.

---

## 7. Phiếu duyệt & cập nhật ticket (bước 4.3)

| Mục | Cách làm (dùng cơ chế sẵn có) | Bằng chứng |
|---|---|---|
| Người duyệt phiếu = **Monitor** | `approver_from: "${monitor}"` trên bước approval | `services/runtime/approval_assignee.py`; đang dùng ở W5, W6 |
| Monitor thiếu | Bước kiểm đầu run ⇒ `degrade` + `review: monitor_missing` ⇒ tab **"Cần xử lý"** (không để rơi về hộp duyệt theo role như `${monitor?}`) | `services/runtime/specs/run_terminal.py` (`review`) |
| 2 ô **bắt buộc** AMS điền: account + mã Inside của assignee | `editable_inputs` với `"required": true` (chưa điền ⇒ không duyệt được) | `services/runtime/approval_amendments.py`; ví dụ W1-02 `s05_approval` |
| Gán assignee | `jira-write.jira_update_issue` `fields.assignee = {"name": <account>}` | connector `jira_handlers.py` (Jira Server/DC 10.3.5) |
| Gán lỗi (user không tồn tại / không assign được) | `degrade` + `review: assignee_not_found` ⇒ "Cần xử lý" | như trên |
| Label Oshin (+GORIC) | bảng `ams_ticket_tracking_labels` + cột label theo chuỗi | W1 `labels_final` |
| PL (`customfield_10530`), Epic (`customfield_10101`) | thêm dòng SR-06/07/08.1 vào `ams_use_case_fields` | W1-02 `s02e_transform` |
| Status → **"1. Confirm"** | `jira_get_transitions` → chọn theo **tên** → `jira_transition` (không cần bảng id) | W1-02 `s07a…s07c`; W1-04 |
| Comment **dưới tên Monitor** | `token_strategy: item_actor_pat` (`mcp_server_strategies: {"jira-write": "item_actor_pat"}` + `actor_from`) — Monitor phải đã lưu PAT Jira trên AgentOS; thiếu PAT ⇒ run chờ đăng nhập, **không** dùng PAT người khác | `services/runtime/tools/mcp_schema_ddl.py`, `mcp_person_pat.py` |

**Câu 18 — chỉ có account, không có mã Inside thì gán assignee được không?**
**Được.** Jira `<jira-host>` là Server/DC: assignee gán bằng **username** (`{"name": …}`); mã Inside không
tham gia lệnh gán. Lưu ý: nhiều username Jira **chính là mã nhân viên dạng số** (vd bảng `ams_monitors`
có `username: "<username>"` dạng số), còn tên dạng chữ (vd `<username>`) có thể **không** phải user Jira
(đã gặp ở `ams-inc-21-1-aegis` AD-11). ⇒ Đề xuất: ô "account" = **username Jira**; mã Inside vẫn bắt
buộc theo yêu cầu (để đối chiếu/ghi nhận); nếu gán bằng account lỗi ⇒ thử lại bằng mã Inside (vì có thể
chính là username) ⇒ vẫn lỗi ⇒ "Cần xử lý" `assignee_not_found`. *(cần AMS đồng ý cách thử lại này)*

---

## 8. So với code hiện tại (W7 trên `ci`)

| Khía cạnh | Đích (mô tả AMS) | Hiện tại | Việc |
|---|---|---|---|
| Phạm vi | Điều phối, **không xuất data** | Tự xuất (`export_by_template`) + signed link | Viết lại 3 workflow; bỏ server `data-warehouse` |
| Tenant SR-06.1 | fptshop | fptshop + long_chau | Sửa `deployment` |
| Thông tin bắt buộc | mục đích · thời gian · rule · template | `ams_required_fields`: mục đích · thời gian · xác nhận TBP/BOD · email | Sửa bảng (rule, template; bỏ confirm + email) |
| Kiểm confirm | PII × chức danh × BOD, ảnh/comment | Chỉ có chữ "xác nhận" | Skill mới (§3–§5) |
| Duyệt | Mail người duyệt + phiếu Monitor chọn assignee | 2 thẻ duyệt (`ams.approver` → `platform.admin`) | Thay |
| Jira server | `jira` / `jira-files` / `jira-write` (aegis) | `jira-confluence` (legacy, mock generic) | Đổi sang server aegis như W1 |
| Ticket | assignee, label, status, PL/Epic, comment PAT Monitor | comment kết quả + handoff W1-04 | Bước mới |

---

## 9. Trace Aegis — đã có / chưa có

| Năng lực | Server · tool | Aegis | Ghi chú |
|---|---|---|---|
| Đọc ticket | `jira.jira_get_issue` | ✅ (probe 200, 2026-10-26) | dùng như W1 |
| Lấy file/ảnh đính kèm | `jira-files.jira_get_attachment` | ✅ (contract 2026-10-28) | ảnh trả base64 có giới hạn size |
| Transitions / edit fields | `jira.jira_get_transitions`, `jira_get_edit_fields` | ✅ | |
| Comment / update / transition | `jira-write.*` | ✅ (probe 200) | PAT người thao tác |
| Đính kèm lên ticket | `jira-files-write.jira_add_attachment` | ⚠️ khai aegis, **chưa có trong probe** | không bắt buộc cho luồng này |
| Comment dưới tên Monitor | `item_actor_pat` | ✅ cơ chế có sẵn | cần Monitor lưu PAT |
| **Tra chức danh** Inside ICT + LC | `ict-employee-title` / `lc-employee-title` · `getEmployeeTitle` | 🟡 **MR aegis!460** (aegis#482) chờ duyệt | #2616 — endpoint Inside không tự kiểm token (thiết kế); qua aegis Kong AI kiểm token ⇒ lên PROD bằng `x-a0.prod` + `guardedBy: kong-ai` |
| **Gửi mail kèm file** | `mail.send_mail` | ❌ mock generic | **issue #2617** |
| **Đọc phản hồi mail trong thread** | (`mail.search_messages` chỉ ở fixture, không lọc thread) | ❌ | **issue #2617** |

> Contract đo 01/12/2026 trên CI: ICT `EmployeeInfo4Dto` (mã, tên, email, SĐT, kho, `jobTitleCode`, `jobTitleName`),
> LC `EmployeeContactDto` (thêm `accountName`, `organName`, giới tính). Trả mảng; mã không có ⇒ `[]` (không lỗi) —
> khớp cách "gọi song song, bên nào có thì lấy". Tool mới chỉ select mã / account / tên / chức danh / kho / phòng ban.
> Không dùng lại `*-hr-profile` (chỉ có `jobCode`/`fptLevel`, kèm CCCD, cấp riêng HR-07a).

---

## 10. Việc cần làm

### Làm ngay (không chờ ai)
1. Viết lại `wf_ams_sr_06_1/07_1/08_1` theo §2 (bỏ xuất data; SR-06.1 chỉ fptshop; đổi sang server Jira aegis).
2. Sửa `ams_required_fields` (4 mục) cho 3 UC.
3. Bảng cấu hình: BOD · `title_rank` (§4) · alias cột PII (§5) · dòng `ams_use_case_fields` (PL/Epic) · label GORIC.
4. Skill đọc header template (file deterministic + ảnh vision, fail → "Cần xử lý").
5. Skill kiểm confirm (§3) — comment của BOD / người ≥ Phó phòng; ảnh ⇒ hợp lệ không kiểm người.
6. Phiếu duyệt Monitor + 2 ô bắt buộc + gán assignee + label/PL/Epic + transition "1. Confirm" + comment PAT Monitor.
7. Mock: tra chức danh (2 Inside, song song), `send_mail` kèm file, đọc reply mail.
8. Golden + E2E trên dev EKS cho mọi nhánh: thiếu thông tin · không có chức danh · cần TBP · cần BOD ·
   reporter ≥ Phó phòng / BOD · confirm bằng ảnh · approve · không approve · thiếu Monitor · assign lỗi.

### Chờ bên ngoài
| Việc | Chờ | Theo dõi |
|---|---|---|
| Tool chức danh Inside ICT + LC lên Aegis | Duyệt MR aegis!460 (line-ict, team-lc, security) | #2616 |
| Mail gửi kèm file + đọc reply | Chủ hệ thống mail / IT (hộp thư bot) | #2617 |
| Thông tin mail (To/CC/tiêu đề theo chuỗi) | Người phụ trách | cấu hình |

---

## 11. Câu hỏi còn mở

1. ~~Bảng chức danh §4.1~~ — **chốt 2026-12-01:** dùng tạm bảng §4.1; Kế toán trưởng / Trưởng ban / Trưởng bộ phận
   ⇒ "Cần xử lý" tới khi AMS xác nhận. Vẫn cần AMS/HR xác nhận bảng + danh sách `jobTitleName` thật.
2. **Chờ phản hồi mail**: tiêu chí "approve" trong reply là gì (từ khoá? ai được trả lời?), chờ tối đa bao lâu
   thì nhắc / đưa về "Cần xử lý"?
3. **Rule lấy data / thời gian** mô tả bằng lời — ví dụ TADS-66719: *"số lượng KH có giao dịch mua hàng
   tại TNT Long Châu theo **Tháng 10.2026**"*, rule: *"1 KH mua nhiều lần trong tháng tính là 1; có bao gồm
   KH vãng lai"*, mục đích: *"tính KPI ISC"* ⇒ kiểm "có mặt" bằng đánh giá văn bản như các mục
   `source: text` hiện tại (không regex). **Chốt 2026-12-01: template là điều kiện bắt buộc**;
   ticket mẫu này có template dạng **ảnh** đính kèm. Cần thêm 2–3 ticket mẫu (đủ / thiếu) để làm golden.
4. **Ô account assignee** = username Jira? Đồng ý cách thử lại bằng mã Inside khi gán lỗi (§7)?
5. **Template dạng ảnh**: đồng ý dùng tier vision tự host để đọc tên cột; nhận diện không chắc ⇒ "Cần xử lý"?
6. **Không lấy được chức danh** của **người confirm** (comment) — xử lý như reporter (comment nhờ liên hệ Inside) hay coi là confirm chưa hợp lệ?
7. Comment khi **không approve** "cập nhật ticket" — ngoài comment thì cập nhật trường nào (label Oshin? PL/Epic?) — hay chỉ comment?

---

## 12. Quyết định của người phụ trách — 2026-12-01 (sau bản nháp spec)

1. **W7 KHÔNG tự ghi Jira.** Mỗi flow làm đúng việc của nó: cập nhật ticket (assignee, label, PL, Epic, status,
   comment) là việc của **W1-02 / W1-04** qua handoff; W7 chỉ làm phần riêng của xuất data (kiểm template, PII,
   chức danh, confirm, chuẩn bị mail xin approve).
2. **Đồng ý phiếu duyệt AMS trước khi gửi mail cho sếp** (phiếu thông báo do lệnh ghép pack chèn).
3. **Mail (gửi + đọc phản hồi) defer:** chưa có thông tin mail ⇒ làm các phần khác trước, phần mail làm sau.
4. **Gắn Monitor là việc của W1 / W2**, theo đúng rule + logic hiện có, **không custom** cho 3 UC này.
5. **Epic:** Thuốc (TADS) = `TADS-6550` · ICT (FADS) = `FADS-2445` · VAC (VADS) = `VADS-597`.
