# v3-overnight-fe-device — Stage 1B DONE (TO-1B / R-3)

> Spec: `docs/specs/v3-overnight-fe-device.html` §Requirements **R-3**, §Tasks **TO-1B**
> ("Worker create/transfer/archive trên /workforce", exit gate: *3 action gọi đúng endpoint*).
> Nhánh: `feat/v3-overnight-fe-device` · **chưa commit** (orchestrator commit).

## 1. Phạm vi đã làm

Ba thao tác ghi vòng đời nhân viên số, gọi endpoint ĐÃ CÓ, không mint endpoint mới:

| Thao tác | Bề mặt | Endpoint |
|---|---|---|
| Tạo | `/workforce` — nút "Tạo nhân viên số" ở `PageHeader` → hộp `WorkerCreateDialog` | `POST /workers` → 201 `Worker` |
| Chuyển người sở hữu | `/workforce/:workerId` — thẻ "Vòng đời" → hộp xác nhận | `POST /workers/{id}/transfer` → `Worker` |
| Lưu trữ (soft-delete) | `/workforce/:workerId` — thẻ "Vòng đời" → hộp xác nhận | `POST /workers/{id}/archive` → `WorkerLifecycleAck` |

KHÔNG làm (ngoài R-3/TO-1B): `PATCH /workers/{id}` (sửa hồ sơ tại chỗ). Spec §Design có nhắc
`POST/PATCH` nhưng §Tasks TO-1B chốt đúng ba action trên; thêm màn sửa là gold-plating ⇒ để
orchestrator quyết nếu muốn mở thành một task riêng.

## 2. Files

**Sửa**

| File | Nội dung |
|---|---|
| `services/ui-v2/src/lib/workforceApi.ts` | +`WorkerCreateBody`, +`WorkerLifecycleAck`, +`WORKER_NAME_MAX`, +`createWorker/transferWorker/archiveWorker` (451 LOC, budget lib 500) |
| `services/ui-v2/src/components/workforce/orgChartModel.ts` | +`flattenOrgUnitOptions`, +`jobRoleOptions` (hàm thuần cho 2 select của biểu mẫu tạo) |
| `services/ui-v2/src/components/workforce/orgChartModel.test.ts` | +8 test cho 2 hàm trên |
| `services/ui-v2/src/pages/Workforce.tsx` | nút tạo + state mở hộp + báo "đã tạo" + reset phân trang keyset (222 LOC) |
| `services/ui-v2/src/pages/WorkforceWorker.tsx` | render `<WorkerLifecycle worker={data} />` (108 LOC) |
| `services/ui-v2/src/pages/Workforce.test.tsx` | +7 test (`describe "tạo nhân viên số (R-3)"`) |
| `services/ui-v2/src/pages/WorkforceWorker.test.tsx` | +5 test (`describe "vòng đời nhân viên số (R-3)"`) |
| `docs/techdebt/TECHDEBT.md` | +TD-0581 (xem §6) |

**Mới**

| File | LOC | Nội dung |
|---|---|---|
| `services/ui-v2/src/components/workforce/WorkerCreateDialog.tsx` | 245 | hộp tạo, thân-thiện-trước |
| `services/ui-v2/src/components/workforce/WorkerLifecycle.tsx` | 204 | thẻ "Vòng đời" + 2 hộp chuyển/lưu trữ |

Không chạm `nav.ts`, `App.tsx`, `components/sessions/*`, `components/wizard/*`, `Devices*`
⇒ không giao file với TO-1A / TO-1C.

## 3. Endpoint shapes (đọc từ code, không từ bộ nhớ)

Nguồn: `services/api/routes_workers.py` (body Pydantic `extra="forbid"`) +
`services/runtime/workers/roster_store.py` (validate).

```
POST /workers                        → 201 Worker
  WorkerCreateBody (extra=forbid):
    display_name : str           (bắt buộc; 1–128 ký tự — _check_display_name)
    job_role_id  : str | null
    org_unit_id  : str | null    (phải thuộc tenant người gọi, else 422 WORKER_INVALID)
    visibility   : str  = "personal"   ∈ personal|department|tenant|ho
    workplace    : str  = "cluster"    ∈ cluster|workstation|any
    manager_sub  : str | null
  Lỗi: WORKER_DUPLICATE (tên trùng, so LOWER()) · WORKER_INVALID ·
       WORKER_PUBLISH_FORBIDDEN (visibility ∈ department|tenant|ho mà thiếu workers.publish)
  delegation_level KHÔNG nhận từ client — dẫn xuất từ job_role (_delegation_for)
  tenant KHÔNG nhận từ client — ho_access.writable_tenant (ghi chéo chuỗi bị cấm, T-23)

POST /workers/{id}/transfer          → Worker
  OwnerTransferBody: { to_sub: str }   (rỗng ⇒ 422 WORKER_INVALID field=to_sub)
  Lỗi: WORKER_NOT_FOUND · WORKER_FORBIDDEN (chỉ owner/manager/admin, không ghi chéo chuỗi)

POST /workers/{id}/archive           → { status: "archived", worker_id: str }
  ReasonBody | null: { reason?: str|null }   (reason → store.audit payload)
  soft-delete: UPDATE status='archived', KHÔNG xoá dòng; idempotent
```

FE gửi body **đúng bằng** các khoá có giá trị (test chốt `toHaveBeenCalledWith` tuyệt đối, không
`objectContaining`): vì `extra="forbid"`, một khoá thừa là 422; và `org_unit_id: ""` không phải
"không chọn" mà là một id không tồn tại ⇒ bỏ hẳn khoá thay vì gửi chuỗi rỗng.

## 4. Context7 / freshness (G3)

| Thứ | Version resolve thật | Ghi chú |
|---|---|---|
| `@tanstack/react-query` | **5.102.8** đã cài (`node_modules/@tanstack/react-query/package.json`); `package.json` khai `^5.90.0` | Context7 `/tanstack/query/v5.90.3` xác nhận API v5: `useMutation({ mutationFn, onSuccess })`, `queryClient.invalidateQueries({ queryKey })`, cờ trạng thái là **`isPending`** (không phải `isLoading` của v4), và "trả Promise trong `onSuccess` để mutation còn `pending` tới khi refetch xong" — code dùng đúng cả ba |
| `react` | 19.2 (`package.json`) | hook dùng: `useState/useMemo/useRef/useEffect/useCallback` — không có API deprecated |
| `react-router-dom` | 6.x — `useNavigate` (đã có trong trang) | không thêm cách điều hướng thứ hai |
| `vitest` | 3.2.7 (runner thật) | — |

Không dùng pattern deprecated nào; không có mục `unverified`.

## 5. Canonical path + a11y (rules §3.7)

- **Một client**: 3 hàm mới nằm trong `lib/workforceApi.ts` (qua `lib/http.ts::call` → `/bff/api`,
  tự gắn CSRF cho method đổi trạng thái). Không `fetch` thô trong page/component, không client thứ hai.
- **Một overlay**: dùng lại `components/sessions/Modal` (focus-trap + Esc + `aria-modal` +
  `aria-labelledby`) — không dựng overlay mới.
- **Một nguồn dữ liệu tổ chức**: select bộ phận/chức danh đọc `GET /workforce/org-chart` cùng
  queryKey `["workforce","org-chart"]` với hồ sơ + sơ đồ tổ chức ⇒ không gọi trùng, không endpoint mới.
- **Token ngữ nghĩa** 100% (`text-ink`, `text-muted`, `bg-card-2`, `bg-status-*`, `border-line*`);
  không palette thô. Lint `--max-warnings=0` xanh.
- **a11y**: mọi input/select/textarea có `<label htmlFor>` qua `Field` (hoặc label tường minh);
  trường bắt buộc có `required` + `aria-required`; icon trong nút đều `aria-hidden` và nút không
  bao giờ chỉ-có-icon (đều có chữ); thông báo thành công `role="status"`, lỗi `role="alert"`.
- **Thân thiện trước**: hộp tạo để ngoài 3 trường người dùng thật sự nghĩ tới (tên, bộ phận, chức
  danh) và gom 3 trường kỹ thuật có mặc định an toàn (phạm vi chia sẻ, nơi làm việc, người quản lý)
  vào `<details>` "Thiết lập nâng cao" — có test chốt đúng sự phân tách này.
- **Quyền**: không đoán ở FE. `useCapability` là fail-open theo thiết kế của chính nó; cổng thật là
  backend, và 403 hiện nguyên chữ backend ("Bạn chưa được cấp quyền…") ngay trong hộp vừa bấm.

## 6. Bug tìm được trong lúc làm → đã chữa + ghi sổ

**`components/sessions/Modal` giành focus khỏi ô đang nhập.** Effect focus/trap khai
`useEffect(..., [open, onClose])`; người gọi truyền closure mới mỗi render (chuyện thường) ⇒ mỗi ký
tự gõ làm effect cleanup + chạy lại và focus nhảy về nút Đóng ⇒ **chỉ ký tự đầu lọt vào**. Đo thật
(spike test tạm, đã xoá): gõ `"tax.lead"` → `input.value === "t"`, mutation gọi với `to_sub="t"`.

- Chữa trong phạm vi TO-1B (ở phía GỌI): `WorkerLifecycle` giữ `close` bằng `useCallback`;
  `WorkerCreateDialog` giữ `onClose` trong ref đồng bộ bằng effect ⇒ không phụ thuộc người gọi có
  `useCallback` hay không.
- Gốc nằm ở `Modal` (ngoài danh sách file của TO-1B, dùng chung với phiên/approvals) ⇒ ghi
  **TD-0581** (P2, Open) trong `docs/techdebt/TECHDEBT.md` kèm cách sửa tận gốc + test đỏ-khi-gỡ.
  *Nếu một agent khác ghi đè bảng sổ nợ cùng lúc, hàng TD-0581 cần được phục hồi.*

## 7. Exit gate — lệnh đã chạy, kết quả thật

```
cd services/ui-v2
npx tsc --noEmit                                  → exit 0 (không output)
npx vitest run src/pages/Workforce.test.tsx \
               src/pages/WorkforceWorker.test.tsx → Test Files 2 passed (2) · Tests 27 passed (27)
npm run lint                                      → eslint src --max-warnings=0, 0 problem
```

Mở rộng ngoài gate (không bắt buộc, để chắc không vỡ chỗ khác):

```
npx vitest run src/components/workforce/orgChartModel.test.ts → 16 passed
npx vitest run (toàn ui-v2)                                   → Test Files 55 passed · Tests 536 passed
```

**Test count theo file:** `Workforce.test.tsx` 7 → **14**; `WorkforceWorker.test.tsx` 8 → **13**;
`orgChartModel.test.ts` 8 → **16**. Tổng mới: **+20 test**.

Ba action chốt đúng endpoint (yêu cầu của exit gate trong §Tasks):

| Test | Khẳng định |
|---|---|
| `gửi đúng body của POST /workers rồi báo đã tạo` | `createWorker({display_name, visibility, workplace, org_unit_id, job_role_id})` |
| `không chọn bộ phận/chức danh thì KHÔNG gửi khoá rỗng` | body chỉ 3 khoá, `display_name` đã trim |
| `chuyển người sở hữu gọi POST transfer với to_sub đã trim` | `transferWorker("wk_01", "tax.lead")` |
| `lưu trữ phải xác nhận; lý do đi kèm vào vết kiểm toán` | `archiveWorker("wk_01", "Đã giao lại cho An Thuế.")`, và trước khi xác nhận thì **chưa** gọi |

Các test còn lại khoá hành vi dễ hỏng: nút gửi bị chặn khi thiếu dữ liệu; 409 trùng tên và 403
thiếu quyền hiện **nguyên chữ backend** và hộp VẪN mở (không mất dữ liệu vừa nhập); rổ
`org_unit_id=null` của backend không thành lựa chọn gán được; đổi bộ phận thì bỏ chức danh của bộ
phận cũ; nhân viên số đã lưu trữ thì không còn nút lưu trữ (nhưng vẫn chuyển được).

## 8. Kiểm tra trôi phạm vi (G4.4)

`git diff --stat` giới hạn ở 8 file + 2 file mới nêu ở §2; mỗi file truy được về R-3/TO-1B. Không
thêm endpoint, không thêm flag/param/tab ngoài spec. Budget kích thước file: component 245/204
(≤300), lib 451 (≤500), page 222/108 (≤400), test ≤800 — tất cả trong ngưỡng.

**Còn lại cho Stage 4 (E2E thật qua ingress):** ba action này đã có test ở mức component/page với
client bị mock; chưa chạy qua entry point thật (`/bff/api/workers` + Keycloak + Postgres). E2E
thật, gồm cả 403 của `workers.publish` khi chọn phạm vi rộng, thuộc TO-4.
