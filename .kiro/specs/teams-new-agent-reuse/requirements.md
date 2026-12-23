# Requirements Document

## Introduction

Feature: **Reuse Agent có sẵn ở bước Đề xuất** của wizard `teams/new`.

> Spec type: **Feature** (kèm khía cạnh **Gap**: cơ chế reuse tổng quát chưa tồn tại).
> Wizard: 5 bước **Tuyển dụng → Đề xuất → Điều phối → Thử nghiệm → Chính thức**.
> Steering ràng buộc: `architecture-conformance.md` (generic tier, no per-case), `teams-wizard-architecture.md` (INV-1 DraftState SoT, INV-2 shared op-chain edit surface), `infrastructure.md` (Postgres-only, config qua env), `frontend.md` (semantic token, typed api layer).

**Bối cảnh & vấn đề.** Hiện tại mỗi lần tạo đội, agent được hệ tự dựng (auto-build) rồi user phải **dạy lại (record)** và **cấu hình lại thao tác** cho từng agent fetch — kể cả khi ở workflow trước đã có một agent làm **đúng việc đó** (vd "An Phết" đã được dạy: vào `report.frt.vn` → đăng nhập → tải file Excel). Điều này gây lặp công sức và dễ sai lệch giữa các đội. Cần cho phép **tái sử dụng (reuse) agent đã build từ các workflow trước** ngay tại bước **Đề xuất**, để bỏ qua việc record + cấu hình lại.

**Phạm vi trong scope:**
- Chỉ thao tác **THAY THẾ (replace)**: đổi nội dung một agent-slot đã có trong team đề xuất bằng một agent có sẵn. Số lượng agent trong roster **không đổi**.
- Reuse theo kiểu **CLONE**: copy toàn bộ `agent_spec.operations[]` + recording binding của agent nguồn sang đội mới thành bản độc lập (không tham chiếu ngược agent/workflow gốc).
- Nguồn agent reuse-able lọc theo **scope cấu hình bằng env** (`platform` / `tenant` / `user`).
- Dropdown chỉ hiển thị agent **cùng archetype** với card.

**Ngoài scope (không làm ở feature này):**
- **THÊM agent mới** từ catalog (roster tăng số lượng) — để giai đoạn sau (cần wiring DAG cho node mới ở bước Điều phối).
- Xử lý recording "không hợp" — **giao cho bước Thử nghiệm** bằng cơ chế lỗi hiện có (bind-session / dạy lại).
- Kiểu **tham chiếu (reference/link)** tới agent gốc + versioning.
- Reuse ở các bước khác ngoài Đề xuất.

## Glossary

- **Agent reuse-able**: một agent đã được build và activate ở workflow trước, mang theo `agent_spec.operations[]` + (tùy chọn) recording binding.
- **Clone**: bản sao độc lập của agent nguồn — sửa/xóa agent/workflow gốc không ảnh hưởng.
- **Slot / agent-slot**: một vị trí agent trong team đề xuất, tương ứng một node trong graph (có `id` ổn định).
- **Recording**: bản ghi thao tác trình duyệt đã "dạy" (durable ở bảng `agent_recordings`); `recording_id` hợp lệ ⇒ agent coi như đã dạy.
- **Archetype**: loại agent (fetch, transform, …) trong taxonomy 13 loại.
- **Scope**: phạm vi nguồn reuse — `platform` / `tenant` / `user`, cấu hình qua env.
- **DraftState**: single source of truth của wizard (`draftReducer.ts`).

## Requirements

### Requirement 1: Hiển thị dropdown reuse trên từng agent card (bước Đề xuất)

**User Story:** Là người tạo đội, tôi muốn thấy trên mỗi agent card ở bước Đề xuất một dropdown liệt kê agent có sẵn cùng archetype, để biết mình có thể tái dùng agent nào.

#### Acceptance Criteria
1. WHEN user ở bước **Đề xuất** AND một agent card có archetype `X`, THE hệ thống SHALL hiển thị một dropdown "Dùng agent có sẵn" liệt kê các agent reuse-able có archetype `X`.
2. WHERE không có agent reuse-able cùng archetype, THE dropdown SHALL hiển thị trạng thái rỗng ("Chưa có agent phù hợp để tái dùng") và không cho chọn.
3. THE mỗi dòng trong dropdown SHALL hiển thị tối thiểu: **tên agent**, **tên workflow nguồn**, **nhiệm vụ chính (mission)**; và chỉ báo phụ: **đã có recording? (đã dạy)** + **số thao tác**.
4. THE dropdown SHALL mặc định ở trạng thái "không chọn" (giữ nguyên agent auto-đề-xuất) và việc chọn là **tùy chọn** (opt-in).
5. WHERE feature bị tắt bằng cấu hình, THE dropdown SHALL không được render.

### Requirement 2: Thay thế agent bằng agent có sẵn (clone)

**User Story:** Là người tạo đội, khi tôi chọn một agent có sẵn từ dropdown, tôi muốn agent trên card được thay bằng bản sao đầy đủ của agent đó để khỏi dạy/cấu hình lại.

#### Acceptance Criteria
1. WHEN user chọn một agent nguồn từ dropdown của một card, THE hệ thống SHALL thay agent tại slot đó bằng **bản clone** gồm: `agent_spec.operations[]`, `mission`, `config_draft` (bao gồm `recording_id`), archetype của agent nguồn.
2. THE hệ thống SHALL giữ nguyên **id node trong graph** của slot bị thay (chỉ đổi nội dung), để các cạnh (edges) trong DAG không bị đứt.
3. IF agent nguồn có `recording_id` hợp lệ (không phải `rec_pending_*`), THEN sau khi thay THE agent SHALL được coi là **đã dạy** (`needsTeaching()` = false) và không yêu cầu record lại.
4. THE thao tác thay thế SHALL được ghi vào **DraftState (single source of truth)** qua reducer action, KHÔNG dùng state song song (`useState`) ngoài reducer.
5. THE thao tác thay thế SHALL được **persist server-side** (team session store) để sống sót qua F5/resume (`HYDRATE`).
6. WHEN một agent-slot bị thay, THE hệ thống SHALL **reset kết quả downstream**: xóa `trialResults`, reset `trialModeGreen` (sample/real), `lastTrialMode`.
7. WHERE agent nguồn có recording binding, THE hệ thống SHALL copy binding đó vào **draft scope** của session hiện tại (`workflow_session_bindings.scope='draft'`, key theo `team_session_id + agent_id`), không dùng chung binding của workflow gốc.

### Requirement 3: Sửa lại agent sau khi reuse

**User Story:** Là người tạo đội, sau khi thay bằng agent có sẵn, tôi vẫn muốn chỉnh sửa thao tác của nó cho khớp ý định.

#### Acceptance Criteria
1. WHEN user mở phần chỉnh thao tác của một agent đã reuse, THE hệ thống SHALL dùng **shared `OpChainEditorCore` + `agentOpAdapter`** (INV-2), KHÔNG tạo editor riêng cho luồng reuse.
2. THE agent đã reuse SHALL hành xử giống hệt agent auto-build ở mọi bước sau (Điều phối / Thử nghiệm / Chính thức) — không có nhánh xử lý riêng.

### Requirement 4: Phạm vi nguồn agent (config qua env)

**User Story:** Là quản trị viên, tôi muốn cấu hình phạm vi agent được phép reuse, để kiểm soát dữ liệu chia sẻ giữa user/tenant.

#### Acceptance Criteria
1. THE hệ thống SHALL đọc scope reuse từ biến môi trường (vd `AGENTOPS_AGENT_REUSE_SCOPE`) với 3 giá trị: `platform`, `tenant`, `user`.
2. WHERE scope = `platform`, THE danh sách reuse SHALL gồm agent build từ mọi workflow (bỏ qua ranh giới tenant/user) trong giới hạn RBAC đọc.
3. WHERE scope = `tenant`, THE danh sách reuse SHALL chỉ gồm agent build từ workflow **cùng `tenant_id`** với user hiện tại.
4. WHERE scope = `user`, THE danh sách reuse SHALL chỉ gồm agent build từ workflow do **chính user** tạo (`created_by`).
5. IF biến env không được set hoặc giá trị không hợp lệ, THEN THE hệ thống SHALL mặc định `tenant`.
6. THE cấu hình SHALL qua env/ConfigMap/Secret, KHÔNG hardcode trong source.

### Requirement 5: Nguồn dữ liệu reuse (tổng quát, không per-case)

**User Story:** Là kỹ sư nền tảng, tôi muốn danh sách reuse được dựng tổng quát từ workflow đã có, để không hardcode theo use case.

#### Acceptance Criteria
1. THE danh sách agent reuse-able SHALL được dựng từ **các workflow đã activate** (`workflows.definition_json.steps[].config.agent_spec`) + recording binding tương ứng, KHÔNG hardcode theo bất kỳ use case nào.
2. THE mỗi ứng viên reuse SHALL mang đủ dữ liệu để clone: `agent_spec` (gồm `operations[]`), `archetype`, `mission`, `recording_id` (nếu có), `display_name`, tên + id workflow nguồn.
3. THE endpoint list reuse SHALL enforce RBAC + tenant isolation đang có (không nới lỏng ngoài giá trị scope đã cấu hình).

### Requirement 6: Non-functional & ràng buộc

**User Story:** Là kỹ sư nền tảng, tôi muốn feature tuân thủ các ràng buộc kiến trúc/hạ tầng/FE của repo, để không sinh nợ kỹ thuật hay lệch chuẩn.

#### Acceptance Criteria
1. THE feature SHALL là năng lực **generic** — không thêm file/hàm production đặt tên theo use case (use case chỉ là test).
2. THE mọi thay đổi durable SHALL chỉ ghi qua `draftReducer` (một writer); không nhân bản field mà `DraftState` đã sở hữu.
3. THE truy vấn DB SHALL qua `psycopg` (không ORM); không đọc file JSON runtime; timestamp `TIMESTAMPTZ`; migration (nếu có) idempotent.
4. THE FE SHALL style qua semantic token; data qua typed `lib/api.js` + TanStack Query; dropdown có a11y label + focus management.
5. THE endpoint list reuse SHALL deny-by-default theo permission đọc phù hợp; không lộ agent ngoài scope + ngoài quyền của caller.

### Rủi ro & giả định
- **Rủi ro R-a:** `PROPOSE` hard-replace toàn bộ `agents` + reset trial → re-propose sau reuse làm mất agent đã thay. Design phải xác định rõ hành vi (giữ hành vi phá team có chủ đích như hiện tại; không âm thầm mất).
- **Rủi ro R-b:** Recording nguồn gắn portal/nguồn cũ → chạy thử có thể trượt. Chấp nhận, đẩy cho bước Thử nghiệm.
- **Giả định G-a:** Agent build của workflow cũ đủ spec + recording để clone (đã xác nhận qua `definition_json` + `agent_recordings`).
- **Giả định G-b:** Feature thuộc mức cần review; xác định BMAD roles trước khi implement.
