# v3-v2-parity — P-8 nhóm C (FE admin + cài đặt cá nhân) — DONE

> Spec: `docs/specs/v3-v2-parity.html` (B đã duyệt) · Nhánh: `feat/v3-golden2-leave-cowork` (HEAD `5765ab6`)
> Phạm vi: 7 màn `/admin/*` thay cho v2 + `/settings` (cá nhân), dựng mới trên `services/ui-v2`.
> **KHÔNG commit, KHÔNG push. Không chạm cluster nào.** Tất cả file là **thêm mới** — không sửa file của agent khác.

## 1. Vị trí & khuôn (rules §13.1)

| Mục | Giá trị |
|---|---|
| Thành phần harness (§0) | **Governance** (RBAC matrix, ngưỡng duyệt, tenant/domain binding, feature flag) + **Security** (policy che PII) — đây là bề mặt quản trị của hai thành phần đó |
| Khuôn tham chiếu trong repo | `src/pages/GuardAdmin.tsx` + `src/components/guard/*` + `src/lib/guardApi.ts` (typed API + nhãn VN + parse lỗi trong MỘT module); test theo `src/components/guard/GuardAdmin.test.tsx` |
| Canonical path dùng lại | `lib/http.ts::call/qs/ApiError` · TanStack Query · `components/ui.tsx` primitives · `useCapability`/`useCapabilitySet` · `NavLink`/`useNavigate` |
| Tham chiếu CHỨC NĂNG v2 | `git show 54d9eed:services/ui/src/pages-next/admin/{Users,Rbac,Policies,Departments,Tenants,Domains,Settings}.tsx` · `lib/api/admin.ts` · `pages-next/Settings.tsx` |
| Nhãn tiếng Việt | lấy từ `services/ui/src/i18n/vi.json` @54d9eed (ui-v2 không có i18n ⇒ map theo **key cờ** trong `adminApi.ts`) |

## 2. Hợp đồng ở biên (đọc CẢ HAI phía — rules §8.5)

Router core mount **không prefix** (`services/api/app.py:466-484`); FE đi qua BFF (`BASE=/bff/api`, proxy mọi path trừ `/auth/login` + `/metrics` — `services/bff/src/proxy.ts::DENIED_CORE_PATHS`) ⇒ FE gọi `call("/admin/...")`.

| Màn | Endpoint (core) | Quyền (`require_permission`) | Shape đã đối chiếu |
|---|---|---|---|
| `/admin/users` | `GET/POST /admin/users` · `PUT /admin/users/{id}/roles` · `PUT /admin/users/{id}/enabled` · `GET /admin/roles` | `rbac.admin` | `GET` = **mảng thuần** `AdminUser[]` (`id·username·name·email·department·chain·roles·enabled`) · `POST`→`{id}` · `PUT`→`{ok}` · roles→`{roles,count}` |
| `/admin/rbac` | `GET /admin/rbac-permissions` · `PUT /admin/rbac-permissions/{key}` | `rbac.admin` | `{permissions:[{permission_key,label,roles,default_roles,admin_floor,open_to_all,source,version,updated_by,updated_at}],count}`; `source ∈ db|default|open_all` |
| `/admin/policies` | `GET/POST /admin/policies` | `rbac.admin` | **object** `{auto_approve_below,escalation_threshold,max_approvers}` (v2 từng coi là list — v3 trả 1 object) |
| `/admin/departments` | `GET/POST /admin/departments` · `PUT /admin/departments/{slug}` | `departments.admin` | `{departments:[{slug,name,domain,domain_filters,icon,display_order,enabled,…}],count}` |
| `/admin/tenants` | `GET/POST /admin/tenants` · `PUT /admin/tenants/{slug}` (+ `GET /tenants` cho picker) | `tenants.admin` | `{tenants:[{slug,display_name,sub_label,logo,brand_color,timezone,status}],count}` |
| `/admin/domains` | `GET/POST /admin/domains` · `PUT /admin/domains/{slug}` · `GET/PUT /admin/domains/{slug}/nist` · `GET/PUT /admin/domains/{slug}/redaction` · `GET/PUT /admin/tenant-domains` | `domains.admin` | domain `{domains,count}` · nist **GET** `{vertical,profile,history}` / **PUT** `{vertical,profile}` (đã normalize) · redaction **GET** `{domain,policies,count}` / **PUT** `{domain,policy}` · binding `{tenant_id,bindings,count}` |
| `/admin/settings` | `GET /admin/tenant-flags?tenant_id=` · `PUT /admin/tenant-flags` | `admin_flags.manage` | `{tenant_id,flags:[{key,label,description,enabled,source,risk,security_sensitive}]}` — `label/description` là **i18n key của v2** ⇒ map nhãn VN theo `key`, fallback hiện key |
| `/settings` | `GET/PUT /me/notifications/channels` · `GET /me/identity` · `GET /auth/me` (qua `api.me()` có sẵn) | chỉ cần đã đăng nhập | channels `{in_app,email,teams,zalo,fptchat:{enabled,configured}}` (PUT cần **đủ 4 boolean**, `StrictBool` không coerce) · identity `{provider,account_url}` |

**Lỗi:** mọi route admin dùng `workflow_problem` ⇒ body RFC-9457 `{type,title,status,detail,code,category,resolution:{detail},trace_id}` (`services/api/error_handlers.py::build_problem_dict`, `detail` = chữ tiếng Việt an toàn). `adminErrorMessage()` ưu tiên `detail` + `resolution.detail`; chịu được `detail` dạng **mảng** của `RequestValidationError`. Status verify ở `error_registry.py`: `VALIDATION_ERROR/INVALID_*/POLICY_INVALID`=422 · `*_EXISTS/SELF_LOCKOUT/SELF_DISABLE`=409 · `*_NOT_FOUND`=404 · `UNKNOWN_FLAG`=400 · `KEYCLOAK_UNAVAILABLE`=503.

## 3. File đã thêm (FILES TO WRITE — không file nào ngoài danh sách)

| File | LOC | Vai trò |
|---|---|---|
| `src/lib/adminApi.ts` | 459 | typed client (`adminApi` + `meApi`), nhãn VN (`FLAG_LABELS`/`SOURCE_LABELS`/`REDACTION_FIELD_LABELS`), `adminErrorMessage`/`adminErrorCode` |
| `src/lib/adminApi.test.ts` | 242 | 23 test hợp đồng path/method/body/envelope + nhãn + parse lỗi |
| `src/components/admin/AdminPage.tsx` | 89 | vỏ khu vực quản trị: `PageHeader` + nav nội khu + cảnh báo thiếu quyền; **`ADMIN_SECTIONS` = nguồn duy nhất** của 7 màn |
| `src/components/admin/adminUi.tsx` | 111 | primitive dùng chung: `AdminTable`, `SelectInput`, `CheckboxField`, `SavedNote`, `Disclosure` |
| `src/components/admin/RolePicker.tsx` | 43 | bộ chọn vai trò nhiều giá trị (dùng ở Users + RBAC) |
| `src/components/admin/UsersPanel.tsx` · `UserCreateForm.tsx` | 194 · 138 | danh sách/tìm/gán vai trò/bật-tắt · form tạo |
| `src/components/admin/RbacMatrixPanel.tsx` | 160 | ma trận quyền → vai trò |
| `src/components/admin/PolicyThresholdsPanel.tsx` | 131 | 3 ngưỡng duyệt |
| `src/components/admin/DepartmentsPanel.tsx` | 243 | phòng ban: bảng + tạo + sửa tại dòng |
| `src/components/admin/TenantsPanel.tsx` | 221 | chuỗi (tenant): bảng + tạo + sửa + trạng thái |
| `src/components/admin/DomainsPanel.tsx` · `DomainCreateForm.tsx` | 180 · 114 | danh mục lĩnh vực · form tạo |
| `src/components/admin/DomainGovernancePanel.tsx` | 243 | hồ sơ NIST + policy che PII của 1 lĩnh vực |
| `src/components/admin/TenantDomainsPanel.tsx` | 123 | gán lĩnh vực theo chuỗi |
| `src/components/admin/TenantFlagsPanel.tsx` | 159 | cờ tính năng theo chuỗi (xác nhận thêm cho cờ `live_action`) |
| `src/pages/admin/AdminUsers.tsx` · `AdminRbac.tsx` · `AdminPolicies.tsx` · `AdminDepartments.tsx` · `AdminTenants.tsx` · `AdminDomains.tsx` · `AdminSettings.tsx` | 15·15·15·15·15·32·15 | 7 trang mỏng (chỉ compose) |
| `src/pages/Settings.tsx` | 221 | cài đặt cá nhân |
| tests | 191 + 183 + 275 + 151 + 162 | `AdminUsers.test.tsx` · `AdminRbac.test.tsx` · `AdminRegistries.test.tsx` · `AdminFlags.test.tsx` · `pages/Settings.test.tsx` |

Budget §6.2 OK: `.tsx` lớn nhất **243 ≤ 300** · `adminApi.ts` **459 ≤ 500** · test lớn nhất **275 ≤ 800**.

## 4. EXIT GATE — kết quả chạy thật

```
cd services/ui-v2
npx tsc --noEmit                                   → exit 0
npm run check:fe  (lint + check:ts + check:e2e)    → exit 0  (eslint src --max-warnings=0 PASS)
npx vitest run src/lib/adminApi.test.ts            → 23 passed
npx vitest run src/components/admin/AdminUsers.test.tsx      → 11 passed
npx vitest run src/components/admin/AdminRbac.test.tsx       → 11 passed
npx vitest run src/components/admin/AdminRegistries.test.tsx → 17 passed
npx vitest run src/components/admin/AdminFlags.test.tsx      →  9 passed
npx vitest run src/pages/Settings.test.tsx                   → 10 passed
                                                   ── tổng lát này: 81 passed, 0 failed
```

Kiểm anti-pattern §3.7 trên toàn bộ file của lát này: **0** raw Tailwind palette · **0** raw `fetch(` · **0** `window.location` · **0** `as any` · mọi control có `htmlFor`/`aria-label` · slug/route toàn tiếng Anh kebab-case.

**Suite FE toàn cây:** `npx vitest run` ⇒ `33 failed | 368 passed (401)`, 6 file đỏ. **Đỏ SẴN, không phải do lát này** — đã chứng minh bằng worktree sạch tại HEAD `5765ab6`: cùng 6 file / **33 failed** (`132 passed` vì worktree chưa có file của các lát song song). Nợ đã có trong ledger: **TD-0471** (33 đỏ ui-v2) và **TD-0336/TD-0379** (jsdom lane không cấp `localStorage`). ⇒ lát này **0 net-new failure**; KHÔNG sửa ngoài scope.

Hệ quả của TD-0336 đã xử lý trong scope: `src/pages/Settings.test.tsx` tự gắn một `localStorage` trong RAM, và `Settings.tsx` ghi tuỳ chọn ngôn ngữ qua guard `typeof localStorage !== "undefined"` (cùng mẫu phòng thủ như `lib/authToken.ts::locale()`) nên môi trường không có storage cũng không làm trắng màn.

## 5. INTEGRATION REQUEST (orchestrator áp — tôi KHÔNG sửa 3 file này)

### IR-1 — `services/ui-v2/src/App.tsx`: thêm 8 route

Import (thêm cạnh các import page hiện có):

```tsx
import { SettingsPage } from "@/pages/Settings";
import { AdminUsersPage } from "@/pages/admin/AdminUsers";
import { AdminRbacPage } from "@/pages/admin/AdminRbac";
import { AdminPoliciesPage } from "@/pages/admin/AdminPolicies";
import { AdminDepartmentsPage } from "@/pages/admin/AdminDepartments";
import { AdminTenantsPage } from "@/pages/admin/AdminTenants";
import { AdminDomainsPage } from "@/pages/admin/AdminDomains";
import { AdminSettingsPage } from "@/pages/admin/AdminSettings";
```

Route (đặt **trước** `<Route path="*" …>` catch-all đang ở cuối):

```tsx
      {/* Cài đặt cá nhân (v2 parity: /settings) — ai đã đăng nhập cũng vào được. */}
      <Route path="/settings" element={<RequireAuth><SettingsPage /></RequireAuth>} />
      {/* Khu vực quản trị hệ thống (v2 parity: 7 màn /admin/*). Quyền thật do
          backend kiểm (require_permission); AdminPage chỉ cảnh báo khi thiếu quyền. */}
      <Route path="/admin/users" element={<RequireAuth><AdminUsersPage /></RequireAuth>} />
      <Route path="/admin/rbac" element={<RequireAuth><AdminRbacPage /></RequireAuth>} />
      <Route path="/admin/policies" element={<RequireAuth><AdminPoliciesPage /></RequireAuth>} />
      <Route path="/admin/departments" element={<RequireAuth><AdminDepartmentsPage /></RequireAuth>} />
      <Route path="/admin/tenants" element={<RequireAuth><AdminTenantsPage /></RequireAuth>} />
      <Route path="/admin/domains" element={<RequireAuth><AdminDomainsPage /></RequireAuth>} />
      <Route path="/admin/settings" element={<RequireAuth><AdminSettingsPage /></RequireAuth>} />
```

### IR-2 — `services/ui-v2/src/lib/nav.ts`: thêm 2 mục (đặt cuối `NAV_ITEMS`)

```ts
// icon: thêm vào import có sẵn từ "lucide-react"
import { /* … */ ShieldHalf, SlidersHorizontal } from "lucide-react";

  // Quản trị hệ thống: MỘT cửa vào, 7 màn đi ngang bằng nav nội khu của
  // AdminPage (ADMIN_SECTIONS). Không rải 7 mục vào sidebar.
  { to: "/admin/users", label: "Quản trị hệ thống", icon: ShieldHalf, capability: "rbac.admin" },
  { to: "/settings", label: "Cài đặt", icon: SlidersHorizontal },
```

Đã verify `ShieldHalf` + `SlidersHorizontal` tồn tại trong `lucide-react@0.544` (`node -e "require('lucide-react').ShieldHalf"`).

**Hai điểm cần B/orchestrator quyết (tôi chọn mặc định an toàn, không tự mở rộng):**

1. `NavItem.capability` là **một** chuỗi, nên mục "Quản trị hệ thống" chỉ gate được bằng 1 permission — tôi chọn `rbac.admin`. Thực tế 5 permission admin (`rbac.admin`, `tenants.admin`, `domains.admin`, `departments.admin`, `admin_flags.manage`) đều mặc định = `platform.admin` và có `admin_floor=True` (`services/api/permissions.py:236-242`), nên một người chỉ có `tenants.admin` mà không có `rbac.admin` là cấu hình ngoại lệ do admin remap. Nếu cần phủ trường hợp đó: mở rộng `NavItem` thêm `anyCapability?: string[]` (sửa `nav.ts` + `AppShell.tsx` — **ngoài** FILES TO WRITE của tôi) hoặc khai 2 mục nav. Vào thẳng URL vẫn dùng được: `AdminPage` hiện cảnh báo + backend trả 403.
2. `/settings` đặt làm mục nav. Phương án khác (gọn sidebar hơn): nối từ khối người dùng ở chân `AppShell.tsx` — cần sửa `AppShell.tsx`, cũng ngoài FILES TO WRITE của tôi.

### IR-3 — không cần sửa `src/lib/api.ts`

Mọi endpoint của lát này nằm trong `src/lib/adminApi.ts` (cùng mẫu `kbApi.ts`/`guardApi.ts`). Chỉ **đọc lại** `api.me()` + `api.isAuthed()` đã có.

## 6. Scope check (§1 bước 6)

| Deliverable v2 → v3 | Trạng thái | Bằng chứng |
|---|---|---|
| `/admin/users` (list · search · create · multi-role · enable/disable) | ✅ | `UsersPanel` + `UserCreateForm`; 9 test; 503 Keycloak nói rõ là lỗi hạ tầng |
| `/admin/rbac` (matrix · role picker · save · reset default · open_all read-only) | ✅ | `RbacMatrixPanel`; 6 test |
| `/admin/policies` (3 ngưỡng) | ✅ | `PolicyThresholdsPanel`; 5 test; nêu rõ executor chưa áp tự động |
| `/admin/departments` (list · create · patch · tắt = xoá mềm) | ✅ | `DepartmentsPanel`; 6 test |
| `/admin/tenants` (list gồm inactive · create · patch · status) | ✅ | `TenantsPanel`; 3 test |
| `/admin/domains` (catalog CRUD · status toggle · **NIST** · **redaction** · **tenant↔domain**) | ✅ | `DomainsPanel` + `DomainCreateForm` + `DomainGovernancePanel` + `TenantDomainsPanel`; 8 test |
| `/admin/settings` (tenant picker · flags · source badge · xác nhận `live_action` · cảnh báo PII) | ✅ | `TenantFlagsPanel`; 9 test |
| `/settings` (hồ sơ · ngôn ngữ · thông báo + FPT Chat chỉ đọc · bảo mật → IdP · lối tắt admin) | ✅ | `pages/Settings.tsx`; 10 test |
| Wire vào router/nav | ⚠️ **chờ IR** | 3 file thuộc orchestrator (§5). Trước khi áp IR, 8 trang chưa reachable qua URL. |

Chưa làm (cố ý, ngoài scope nhóm C): E2E thật qua kind/ingress (§1 bước 7) — cần cluster `kind-agentos`, không chạm theo yêu cầu; sau khi áp IR nên chạy `GET /api/admin/{users,roles,rbac-permissions,policies,departments,tenants,domains,tenant-flags}` qua ingress bằng user `admin.platform` và một lượt Playwright cho `/admin/*`. Lưu ý sẵn: gap doc ghi `GET /admin/users` trả **503** trên cụm v3 (client admin Keycloak chưa cấu hình) ⇒ màn sẽ hiện đúng thông điệp hạ tầng, không phải bảng trống.

## 7. Nợ kỹ thuật liên quan (đã có trong ledger — không thêm dòng mới)

- **TD-0471** — `services/ui-v2` vitest 33 đỏ sẵn (đã tái xác nhận trên worktree HEAD sạch trong lát này).
- **TD-0336 / TD-0379** — jsdom lane không cấp `localStorage`; lát này tự stub trong test của mình + guard trong `Settings.tsx`, chưa sửa `src/test/setup.ts` (file dùng chung, ngoài FILES TO WRITE).
- **TD-0410** — chưa có scanner token repo-wide cho `ui-v2`; lát này tự kiểm bằng grep palette (0 vi phạm) + eslint.
