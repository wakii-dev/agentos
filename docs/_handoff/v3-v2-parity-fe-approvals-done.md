# v3-v2-parity — Stage FE/P-8 nhóm B (Phiếu duyệt · Việc chờ tôi · Nhật ký) — DONE

> Spec: `docs/specs/v3-v2-parity.html` (B đã duyệt) · Nhánh `feat/v3-golden2-leave-cowork`
> Trạng thái: **XONG** — exit gate đã chạy thật (§4.2); còn chờ orchestrator áp INTEGRATION REQUEST (§5) rồi E2E qua kind.
> KHÔNG commit, KHÔNG push. Không chạm cluster `kind-ho-agentops`, repo `frt-aix-bo`, `docs/architecture/**`.

## 1. Phạm vi

Dựng lại 3 màn v2 còn thiếu trên v3 (`docs/project/v2-v3-gap.md` §2), trên cây FE **duy nhất** `services/ui-v2`:

| Màn v2 (`services/ui` @ `54d9eed`) | Màn v3 mới | API v3 |
|---|---|---|
| `/approvals` → `pages-next/Approvals.tsx` + `components/approvals/*` | `/approvals` — "Phiếu duyệt" | `GET /approvals?status=`, `POST /approvals/{id}/decide` |
| `/tasks` → `pages-next/HumanTasks.tsx` | `/tasks` — "Việc chờ tôi" | `GET /tasks/pending`, `POST /tasks/{id}/complete` |
| `/audit` + `/runs/:id/audit` → `pages-next/AuditTimeline.tsx` | `/audit` — "Nhật ký" (+ component nhúng được vào chi tiết ca làm) | `GET /audit?run_id=&page=&page_size=` |

## 2. Hợp đồng ở biên (đã đọc CẢ HAI PHÍA — rules §13.1.4, §8.5)

### 2.1 `GET /approvals` — `services/api/routes_approvals.py:25`
- Trả **mảng phẳng** `list[dict]` (KHÔNG bọc `{items}`), sort `created_at DESC`.
- Mỗi phần tử = `store.list_approvals` → `_row(json_cols=["payload_json","signatures_json"])` → `_approval_view`
  (`services/runtime/store.py:714`, `:796`). Cột bảng `approvals` (`migrations/base_schema.py:45`) + field dẫn xuất:
  `approval_id · run_id · step_id · approver_role · status · payload_json` **+ `payload`** (json_cols thêm key bỏ hậu tố `_json`)
  `· decided_by · decided_at · comment · created_at · tenant_id · signatures · required · required_approvers · approvals · escalated · amount · terminal`.
- `status` nhận `pending|approved|rejected`; không truyền `status` ⇒ tất cả.
- Isolation tenant ở **backend** (`tenant_of(p)`), FE không lọc lại.

### 2.2 `POST /approvals/{id}/decide` — `routes_approvals.py:65`
- Body `ApprovalDecision`: `{status, comment?, reason_category?, reason_note?}`.
- **Hai hình dạng trả về** (FE phải phân biệt — nếu không sẽ báo "đã duyệt" cho một phiếu còn chờ đủ quorum):
  - **Chưa đủ quorum**: `{approval_id, status:"pending", approvals:k, required:N, escalated}` ← `terminal=False`, run KHÔNG resume.
  - **Terminal**: `result or payload` — `_finalize_decision` (`store.py:775`) trả nguyên view của phiếu +
    `settled` (trạng thái hàng) + `terminal:true`; đường re-delivery trả `payload` = `{approval_id, status, decided_by, comment, terminal:true, reason_category, reason_note}`.
- **403 `self_approval_forbidden`** (TD-0465, `_assert_not_initiator` `routes_approvals.py:41`): người tạo run không được tự duyệt.
  Thân lỗi là **RFC 9457** (`error_handlers.build_problem_dict`), `media_type: application/problem+json`, status **403**
  (`error_registry.py:221` `APPROVAL_SELF_DECISION`), các key: `type · title · status · detail · instance · code · category ·
  location · context · resolution{detail} · retryable · trace_id` **+ extension `reason: "self_approval_forbidden"`**.
  `detail` = "Bạn là người tạo yêu cầu này nên không thể tự duyệt." · `resolution.detail` = "Nhờ người duyệt khác trong đơn vị xử lý phiếu này."
- Lỗi khác: 404 `approval not found` · 403 cross-tenant (`_assert_run_tenant`) · 503 `SIGNAL_QUEUED` (Temporal lỗi, đã xếp hàng retry).

### 2.3 `GET /tasks/pending` · `POST /tasks/{id}/complete` — `services/api/routes_tasks.py`
- `GET /tasks/pending` → **mảng phẳng** `human_tasks` của tenant, `status='pending'`, `created_at DESC`.
  Cột: `id · task_type · title · description · input_fields` (JSONB → đã parse) `· status · skill_id · recording_id · step_seq · created_at · expires_at`.
  ⚠ v3 đổi tên `agent_id` → **`skill_id`** (ADR-0058) — bản v2 của màn này đọc `agent_id`, FE v3 không dùng field đó nữa.
- `POST /tasks/{id}/complete` body `{response_data: {...}}` → `{ok:true, task_id}`. 400 khi task không còn `pending`, 404 khi không thấy.
- Quyền: `tasks.manage` (`permissions.py:206`).

### 2.4 `GET /audit` — `services/api/routes_audit_inbox.py:21`
- Envelope **`{items, page, page_size, total}`** (phân trang offset thật, `page≥1`, `page_size 1..200`).
- `items[]` = `audit_events` (`base_schema.py:59` + `_steps_core.py:196`): `id · run_id · actor · event_type · payload_json`
  **+ `payload`** `· created_at · tenant_id`.
  ⚠ v2 FE còn đọc `agent_kind` / `display_name_at_decision` — **hai cột này KHÔNG có trong `audit_events` của v3**
  (grep: chỉ tồn tại trong `_core_ddl_workforce.py:183` ở bảng khác) ⇒ FE v3 **không** dùng, tránh bịa field (rules §13.1.5).
- Quyền: `audit.read` (`permissions.py:198`).
- `GET /runs/{run_id}/audit` (`routes_runs_reports.py:223`) là **AuditExport JSON** (chuỗi trách nhiệm 3 vai, quyền
  `runs.audit_export`) — **không phải** timeline; tab nhật ký trong chi tiết ca làm dùng `GET /audit?run_id=…`.

## 3. Đường đi dữ liệu (đúng khuôn ui-v2)

`page/component → TanStack Query → lib/approvalsApi.ts | lib/auditApi.ts → lib/http.ts::call → fetch(/bff/api/...)`

- BFF proxy (`services/bff/src/proxy.ts`) chuyển tiếp mọi `/api/*` trừ `/auth/login` + `/metrics`, **giữ nguyên status +
  thân lỗi** (`reply.send(Buffer.from(await response.arrayBuffer()))`) ⇒ `ApiError.body` giữ đúng JSON problem ở §2.2.
- Không raw `fetch()` trong page/component; không `(api as any)`; semantic token; `useNavigate`/`<Link>`; label a11y.

## 4. Kết quả

### 4.1 File đã tạo (chỉ trong FILES TO WRITE của lát việc này)

| File | LOC | Vai trò |
|---|---:|---|
| `services/ui-v2/src/lib/approvalsApi.ts` | 305 | typed client + nhãn VI + bóc problem RFC 9457 cho **phiếu duyệt** và **việc chờ tôi** |
| `services/ui-v2/src/lib/auditApi.ts` | 150 | typed client + nhãn/mức độ sự kiện + `summarizePayload` cho **nhật ký** |
| `services/ui-v2/src/components/approvals/GovernanceBadges.tsx` | 52 | `QuorumProgress` (k/N người duyệt) · `EscalatedBadge` (vượt ngưỡng) |
| `services/ui-v2/src/components/approvals/ApprovalList.tsx` | 97 | danh sách phiếu (thuần trình bày) + `approvalTitle()` |
| `services/ui-v2/src/components/approvals/ApprovalDecisionDialog.tsx` | 184 | hộp quyết định: lý do bắt buộc + hiện lỗi tại chỗ |
| `services/ui-v2/src/components/audit/AuditTimeline.tsx` | 271 | dòng thời gian + bộ lọc + phân trang + xuất CSV; **nhận prop `runId`** để nhúng |
| `services/ui-v2/src/pages/Approvals.tsx` | 172 | `/approvals` — "Phiếu duyệt" (4 tab + đếm phiếu chờ) |
| `services/ui-v2/src/pages/Tasks.tsx` | 177 | `/tasks` — "Việc chờ tôi" (form dựng động, poll 5s) |
| `services/ui-v2/src/pages/Audit.tsx` | 56 | `/audit` — "Nhật ký" (nhận `?run_id=` hoặc route param `:id`) |
| + 5 file test cạnh file | 849 | `approvalsApi.test.ts` · `auditApi.test.ts` · `Approvals.test.tsx` · `Tasks.test.tsx` · `AuditTimeline.test.tsx` |

Mọi file **≤ budget** (`§6.2`: `.tsx` 300 · `.ts` 500 · test 800) — lớn nhất là `AuditTimeline.tsx` 271.
**Không** sửa `App.tsx`, `lib/nav.ts`, `lib/api.ts`, `pages/RunResult.tsx` (xem §5).

### 4.2 EXIT GATE — đã chạy thật

```
cd services/ui-v2
npx tsc --noEmit                                   → 0 lỗi
npx eslint <11 file của lát việc> --max-warnings=0  → 0 lỗi, 0 warning
npx vitest run <5 file test>                        → 5 file, 61 test PASS
```

Kiểm tuân thủ §3.7 trên 6 file page/component:
- raw Tailwind palette (`bg|text|border|ring|from|to|via-{color}-{n}`): **0** kết quả.
- `fetch(` / `window.location` / `as any` trong page+component: **0** (chỉ 1 lần xuất hiện trong *comment* ở `ApprovalList.tsx:70`).
- dữ liệu đi qua typed client (`lib/approvalsApi.ts` · `lib/auditApi.ts` → `lib/http.ts::call`) + TanStack Query; điều hướng bằng `<Link>`; mọi `<input>/<select>/<textarea>` có `<label htmlFor>` qua `Field`, nút icon có `aria-label`, overlay dùng `Modal` (focus-trap sẵn có) — không dựng overlay thứ hai.

### 4.3 Verify hợp đồng ở phía PRODUCER (đọc cả hai phía — §8.5)

Chạy test backend thật (PG-only, `AGENTOPS_TEST_PG_URL=…127.0.0.1:5434/agentos_test`):

```
pytest services/tests/test_approvals_separation_of_duties.py -n 2    → 5 passed
pytest services/tests/test_pagination_routes.py -k Audit -n 2        → 2 passed
```

- `test_approvals_separation_of_duties.py:49-52` khẳng định đúng cái FE bóc: `status_code == 403`,
  `body["type"].endswith("/approval-self-decision")`, `body["reason"] == "self_approval_forbidden"` —
  và phiếu **vẫn `pending`** (bị chặn TRƯỚC khi ghi). FE kiểm `403 && (code === "APPROVAL_SELF_DECISION" || reason === "self_approval_forbidden")`,
  có test cho cả trường hợp thân lỗi chỉ có `reason`.
- `test_pagination_routes.py` (docstring dòng 4) chốt envelope `{items, page, page_size, total}` cho `GET /audit`
  + clamp `page_size` (0 → 422, >200 → 422) ⇒ FE dùng `page_size=50`, hằng `AUDIT_PAGE_SIZE_MAX=200`.
- `human_tasks.input_fields` là **JSONB** mặc định `'[]'` (`migrations/human_tasks.py:44`), producer ghi `list[dict]`
  (`runtime/human_inbox.py:62`) ⇒ FE nhận mảng. Cột `skill_id` tồn tại (dòng 48), **không** còn `agent_id`.

### 4.4 Quyết định tự chọn (ghi lại để B soi)

1. **Client human-task nằm trong `lib/approvalsApi.ts`** (không tạo `lib/tasksApi.ts`) vì lát việc chỉ được
   tạo `approvalsApi.ts` + `auditApi.ts`, và hai nhóm route này cùng miền "việc chờ người thật". Nếu sau này
   thêm `/inbox/tasks` (claim/patch/delete) thì tách file riêng.
2. **`/tasks` dùng `GET /tasks/pending` (bảng `human_tasks`), KHÔNG dùng `/inbox/tasks`.** Lý do: v2 route
   `/tasks` mount `pages-next/HumanTasks.tsx` gọi đúng nhóm này (`git show 54d9eed:services/ui/src/App.tsx:116`).
   `/inbox/tasks` (`routes_inbox.py`, quyền `inbox.read/write`) là hộp việc giao-nhận khác — không thuộc parity màn này.
3. **Tab nhật ký của ca làm dùng `GET /audit?run_id=`, KHÔNG dùng `GET /runs/{id}/audit`.** Cái sau là
   AuditExport JSON (chuỗi trách nhiệm 3 vai, quyền `runs.audit_export`) — khác hẳn dòng thời gian.
4. **Bộ lọc loại/người/chữ/ngày chạy client-side trên trang đang xem** (như v2): khi bật, pager bị ẩn và có
   lời nhắc "bộ lọc chỉ áp cho trang đang xem". Đẩy xuống server là việc sau (backend chưa có tham số đó).
5. **Không nối SSE `/approvals/stream`.** Phạm vi lát việc chỉ nêu list + decide; làm mới bằng
   `invalidateQueries` sau mỗi quyết định (việc chờ tôi thì poll 5s như v2).
6. **Trường con trỏ `{name, type:"string", value}`** (`runtime/issues/notify.py:75` — `issue_id`/`workflow_id`/`step_id`)
   được **điền sẵn `value`** và lùi nhãn về `name`. Bản v2 bỏ `value` và đọc `label` (không có) nên ba trường
   này hiện ra là ba ô trống không nhãn. Có test chốt hành vi mới.
7. **Không dùng `agent_kind` / `display_name_at_decision`** mà v2 FE đọc: hai cột đó không có trong
   `audit_events` của v3 (§2.4).

### 4.5 Việc KHÔNG thuộc lát này (đã gặp, không chạm)

- `npm run check:fe` (lint repo-wide) hiện **đỏ vì 2 warning** trong `src/components/admin/TenantDomainsPanel.tsx:33`
  và `TenantFlagsPanel.tsx:42` (`react-hooks/exhaustive-deps`, cùng dạng tôi đã sửa trong file của mình).
  Hai file đó **của lát việc khác** (`git status`: `?? src/components/admin/`, mtime 15:40–15:47 trong khi tôi
  đang chạy) và **không nằm trong FILES TO WRITE của tôi** ⇒ không sửa. Chủ sở hữu `components/admin/**`
  chỉ cần bọc `const tenants = useMemo(() => …, [data])` là hết. Ghi lại ở đây để orchestrator gộp
  (ứng viên 1 dòng ledger `P3` nếu không sửa ngay — §10).
- Chưa E2E qua ingress kind: 3 màn chưa có route trong `App.tsx` (xem §5) nên chưa tới được bằng URL.
  **Phải chạy sau khi orchestrator áp INTEGRATION REQUEST** (rules §1 bước 7, §5.8).

## 5. INTEGRATION REQUEST

> Bốn file dưới **ngoài** FILES TO WRITE của lát việc này. Đoạn mã đã viết sẵn theo đúng khuôn file đích;
> tên symbol/icon đều đã kiểm tồn tại (`lucide-react` 0.544: `Stamp`, `Inbox`, `ScrollText` — verify bằng
> `node -e "require('lucide-react')"`). **`lib/api.ts` KHÔNG cần sửa** — hai client mới là module riêng,
> cùng mẫu `kbApi`/`guardApi`.

### IR-1 — `services/ui-v2/src/App.tsx` (4 route)

Thêm import:

```tsx
import { ApprovalsPage } from "@/pages/Approvals";
import { TasksPage } from "@/pages/Tasks";
import { AuditPage } from "@/pages/Audit";
```

Thêm route (đặt cạnh nhóm `/runs`, TRƯỚC route `path="*"`):

```tsx
<Route path="/approvals" element={<RequireAuth><ApprovalsPage /></RequireAuth>} />
<Route path="/tasks" element={<RequireAuth><TasksPage /></RequireAuth>} />
<Route path="/audit" element={<RequireAuth><AuditPage /></RequireAuth>} />
{/* Nhật ký của một ca làm: v2 có cả hai đường; `AuditPage` đọc `:id` rồi tới `?run_id=`. */}
<Route path="/runs/:id/audit" element={<RequireAuth><AuditPage /></RequireAuth>} />
```

### IR-2 — `services/ui-v2/src/lib/nav.ts` (3 mục)

Thêm vào import có sẵn: `Stamp`, `Inbox`, `ScrollText`.

```ts
  { to: "/approvals", label: "Phiếu duyệt", icon: Stamp },
  { to: "/tasks", label: "Việc chờ tôi", icon: Inbox, capability: "tasks.manage" },
  { to: "/audit", label: "Nhật ký", icon: ScrollText, capability: "audit.read" },
```

**Vị trí trong IA** (§13.1 FE): ba mục này thuộc nhóm "việc hằng ngày", đặt **ngay sau `/runs` (Ca làm)** và
**trước** nhóm quản trị (`/kb-admin`, `/content-safety`) — người dùng đi từ Ca làm → thấy phiếu chờ duyệt /
việc chờ mình → tra Nhật ký.

**Vì sao `capability` khác nhau** (khớp đúng quyền backend, không đoán):
- `/approvals` — **không** khai `capability`: `GET /approvals` chỉ cần đăng nhập (`current_principal`,
  `routes_approvals.py:26`), tenant do backend lọc. Người không có `approvals.decide` vẫn xem được và
  trang tự hiện cảnh báo thiếu quyền.
- `/tasks` → `tasks.manage` · `/audit` → `audit.read`: cả hai endpoint `require_permission` đúng key này
  (`permissions.py:206`, `:198`) nên thiếu quyền thì vào chỉ gặp 403 — ẩn mục là đúng hơn.

### IR-3 — `services/ui-v2/src/pages/RunResult.tsx` (tab "Nhật ký" trong chi tiết ca làm)

Trang hiện chưa có tab (83 LOC, các khối xếp dọc). Cách nhẹ nhất, giữ đúng khuôn file: thêm một khối sau
"Dữ liệu nguồn", dùng lại đúng component của `/audit` (không dựng bản thứ hai):

```tsx
import { AuditTimeline } from "@/components/audit/AuditTimeline";

// … trong JSX, sau khối "Dữ liệu nguồn":
<Card className="mb-4">
  <h2 className="mb-3 font-semibold text-ink">Nhật ký</h2>
  {/* runId là bộ lọc server-side ⇒ scope cả `total` của phân trang. */}
  <AuditTimeline runId={id} />
</Card>
```

Nếu chủ sở hữu trang muốn **tab thật** (`role="tablist"`), dùng đúng mẫu của `pages/GuardAdmin.tsx`
(tablist + `aria-selected` + `aria-controls`) và đặt `<AuditTimeline runId={id} />` trong panel `audit`.
Người thiếu `audit.read` sẽ thấy lời nhắc thiếu quyền do `AuditTimeline` tự hiện (`auditErrorMessage`).

### IR-4 — E2E sau khi wire (chưa chạy được ở lát này)

```bash
./scripts/deploy-fast.sh ui-v2
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/approvals   # 200 (SPA)
# đăng nhập Keycloak → /approvals · /tasks · /audit · /runs/<id>/audit
```
Kiểm 3 điểm dễ sai: (a) `GET /bff/api/approvals?status=pending` trả **mảng** (không bọc `items`);
(b) phiếu do chính mình tạo → bấm duyệt phải hiện **đúng lời** "không thể tự duyệt… Nhờ người duyệt khác";
(c) `GET /bff/api/audit?run_id=<id>&page=1&page_size=50` trả `total` đã scope theo ca làm.
