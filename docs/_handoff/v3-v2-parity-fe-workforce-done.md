# v3-v2-parity — Stage FE/A (Nhân viên số + Đề xuất loại kỹ năng) — DONE

> Spec: `docs/specs/v3-v2-parity.html` (B duyệt) · Nhánh `feat/v3-golden2-leave-cowork`
> Agent: P-8 nhóm A · Trạng thái: **XONG** — exit gate xanh (§5). Còn lại: áp INTEGRATION REQUEST (§6).

## 1. Phạm vi (parity v2 → v3)

| Màn v2 (`services/ui` @ `54d9eed`) | Màn v3 (`services/ui-v2`) | Route |
|---|---|---|
| `/agents` (`pages-next/AgentCatalog.tsx`) | Danh sách nhân viên số | `/workforce` |
| — (v2 không có) | Hồ sơ một nhân viên số | `/workforce/:workerId` |
| `/agents/org` (`pages-next/AgentOrg.tsx`) | Sơ đồ tổ chức | `/workforce/org-chart` |
| `/agent-type-proposals` (`pages-next/AgentTypeProposals.tsx`) | Đề xuất loại kỹ năng | `/skill-type-proposals` |

## 2. FILES TO WRITE (chỉ các file này)

- `services/ui-v2/src/lib/workforceApi.ts`
- `services/ui-v2/src/lib/workforceApi.test.ts`
- `services/ui-v2/src/components/workforce/**`
- `services/ui-v2/src/pages/Workforce.tsx`, `WorkforceWorker.tsx`, `WorkforceOrgChart.tsx`
- `services/ui-v2/src/pages/SkillTypeProposals.tsx`
- test `*.test.tsx` cạnh file

**KHÔNG sửa** `src/App.tsx`, `src/lib/nav.ts`, `src/lib/api.ts` → xem §6 INTEGRATION REQUEST.

## 3. Hợp đồng ở biên (đã đọc CẢ HAI phía)

Đường dữ liệu: page → TanStack Query → `lib/workforceApi.ts` → `lib/http.ts::call` → `BASE=/bff/api` → BFF `scope.all('/api/*')` (`services/bff/src/proxy.ts:179`, proxy **generic**, không allowlist path) → core.
⇒ Không cần thêm route BFF cho 4 màn này.

| Endpoint (core) | File · dòng | Shape FE dùng |
|---|---|---|
| `GET /workers` | `services/api/routes_workers.py:205` | `{items: Worker[], next_cursor, has_more}` (keyset); query `org_unit·visibility·status·q·cursor·limit` |
| `GET /workers/{id}` | `routes_workers.py:263` | `Worker` — field list chốt ở `services/runtime/workers/roster_shape.py::to_contract` |
| `GET /workforce/org-chart` | `routes_org_chart.py:189` | `OrgUnitNode[]` đệ quy qua `children`; mỗi unit có `job_roles[]` (kèm `default_skill_types`, `workers[]`) + `workers[]` + `worker_count` |
| `GET /skill-types` | `routes_workers.py:358` | `SkillType[]` — `type_id·display_name·description·config_schema·delegation_level·default_tools·execution_mode·category(+category_label)` |
| `GET/POST /skill-type-proposals` | `routes_skill_type_proposals.py:139,148` | `SkillTypeProposal[]` / `SkillTypeProposal` (router có `prefix="/skill-type-proposals"`) |
| `GET /skill-type-proposals/{id}` | `:248` | `{proposal, existing_skill_type}` (`existing_skill_type=null` khi id mới) |
| `PATCH /{id}` · `POST /{id}/withdraw·approve·reject` | `:258,320,363,412` | `SkillTypeProposal` |

Vocab enum lấy từ code (không bịa): `VISIBILITIES=(personal,department,tenant,ho)` · `WORKPLACES=(cluster,workstation,any)` · `STATUSES=(active,disabled,deprecated,archived)` — `services/runtime/workers/roster_store.py:42-44`; `org_units.kind ∈ (division,department,unit)` — `services/runtime/workers/org_seed.py:63`; trạng thái đề xuất `pending/approved/rejected/withdrawn` — `services/runtime/skill_types/proposals.py`.

## 4. Quyết định tự chọn (Autonomous Decisions)

1. **"Kỹ năng" của một nhân viên số là dữ liệu DẪN XUẤT, không phải field.** `Worker` **không có** `skills`/`archetype` (ADR-0058 §6 / OQ-22: "a worker's skill types come from its job role" — `routes_workers.py` docstring). `GET /skills` cũng **không** lọc theo worker (`routes_skills.py:75` chỉ có `skill_type·visibility·status·q·cursor`). Nên hồ sơ lấy kỹ năng bằng: `worker.job_role.id` → tìm `job_roles[].default_skill_types` trong `/workforce/org-chart` → tra nhãn ở `/skill-types`. Nguồn chuẩn duy nhất là `job_roles.default_skill_types`; FE không suy diễn thêm. Thiếu chức danh / chưa khai `default_skill_types` ⇒ nói rõ bằng chữ, **không** đoán.
2. **Không dựng Dialog/modal mới.** `components/ui.tsx` không có Dialog primitive và file đó ngoài FILES TO WRITE. Các thao tác của v2 vốn nằm trong modal (từ chối / sửa / rút / xem diff) được làm bằng **panel mở ngay trong thẻ** (disclosure) — đủ chức năng, tránh mở một primitive mới và tránh nợ focus-trap (§3.7 P1).
3. **Keyset paging** của `/workers` hiện bằng nút "Xem thêm" (`next_cursor`), không phải số trang — khớp đúng hợp đồng cursor của backend.
4. **Lọc client-side chỉ cho ô tìm nhanh trong sơ đồ tổ chức** (payload là một cây đã nạp trọn); danh sách nhân viên số lọc **server-side** qua `q/visibility/status` để không lệch với phân trang.

## 5. Kết quả EXIT GATE (đã chạy, có số)

Chạy ở `services/ui-v2`. **Node 20.20.2** — đúng phiên bản CI (`.gitlab-ci.yml` dùng `node:20`); xem lưu ý Node 26 ở §7.

| Cổng | Lệnh | Kết quả |
|---|---|---|
| Kiểu | `npx tsc --noEmit` | **exit 0** |
| Lint (file của tôi) | `npx eslint <13 file> --max-warnings=0` | **exit 0** |
| Unit test (file mới) | `npx vitest run` trên 7 file mới | **7 file / 59 test PASS** |
| Cổng FE đầy đủ | `npm run check:fe` (lint repo-wide + `check:ts` + `check:e2e`) | **exit 0** |
| Toàn bộ suite FE | `npx vitest run` | **36 file / 330 test PASS**, 0 đỏ |

Chi tiết 59 test mới: `pages/SkillTypeProposals.test.tsx` 15 · `pages/WorkforceWorker.test.tsx` 8 · `pages/Workforce.test.tsx` 7 · `pages/WorkforceOrgChart.test.tsx` 6 · `components/workforce/orgChartModel.test.ts` 10 · `lib/workforceApi.test.ts` 9 · `components/workforce/ProposalDetailPanel.test.ts` 4.

**Tự kiểm §3.7 (P0/P1) trên 13 file** — `grep` trả rỗng cho cả ba lớp: raw Tailwind palette (`(bg|text|border|ring|from|to|via)-(red|green|…)-[0-9]`) · `fetch(` / `window.location` trong page/component · `as any` / `: any`. Ngân sách LOC: `.tsx` lớn nhất 191 (trần 300), `lib/workforceApi.ts` 374 (trần 500) — không file nào vượt.

**Phát hiện ở biên (§8.5) — đã sửa:** `WorkflowRef.version` tôi khai `number | null`, nhưng cả contract (`[string, 'null']`) và DDL (`workflows.version TEXT NOT NULL DEFAULT '1.0.0'`, `migrations/_core_ddl_lifecycle.py:52`) đều là **semver chuỗi**. Fixture test cũ dùng `3` nên test "xanh vì lý do khác". Đã đổi type sang `string | null`, fixture sang `"1.2.0"`, và thêm assertion `bản 1.2.0` để chốt (đỏ nếu ai đổi lại thành số). Đối chiếu lại toàn bộ 15 field của `Worker` + `WorkerPage.{items,next_cursor,has_more}` + `JobRoleRef`/`OrgUnitRef`/`UsageStats` + enum `Visibility`/`Workplace`/`WorkerStatus`/`DelegationLevel` với `contracts/openapi/agentos-core.yaml`: **khớp 1:1**.

## 6. INTEGRATION REQUEST (owner của `App.tsx` / `nav.ts` áp nguyên văn)

### IR-1 — `services/ui-v2/src/App.tsx`

Thêm import:

```tsx
import { WorkforcePage } from "@/pages/Workforce";
import { WorkforceWorkerPage } from "@/pages/WorkforceWorker";
import { WorkforceOrgChartPage } from "@/pages/WorkforceOrgChart";
import { SkillTypeProposalsPage } from "@/pages/SkillTypeProposals";
```

Thêm route (đặt **trước** `<Route path="*" …>`; thứ tự `/workforce/org-chart` trước `/workforce/:workerId` để path tĩnh không bị param ăn):

```tsx
{/* Nhân viên số (parity v2 /agents + /agents/org) */}
<Route path="/workforce" element={<RequireAuth><WorkforcePage /></RequireAuth>} />
<Route path="/workforce/org-chart" element={<RequireAuth><WorkforceOrgChartPage /></RequireAuth>} />
<Route path="/workforce/:workerId" element={<RequireAuth><WorkforceWorkerPage /></RequireAuth>} />
{/* Đề xuất loại kỹ năng (parity v2 /agent-type-proposals) */}
<Route path="/skill-type-proposals" element={<RequireAuth><SkillTypeProposalsPage /></RequireAuth>} />
```

### IR-2 — `services/ui-v2/src/lib/nav.ts`

Thêm `Users` + `Lightbulb` vào import `lucide-react`, rồi thêm 2 mục vào `NAV_ITEMS` (đề xuất đặt sau `/runs`, trước nhóm quản trị):

```ts
{ to: "/workforce", label: "Nhân viên số", icon: Users, capability: "workers.read" },
{ to: "/skill-type-proposals", label: "Đề xuất loại kỹ năng", icon: Lightbulb, capability: "skill_type.list" },
```

Permission key đã verify trong backend: `workers.read` (`routes_workers.py:205`, `routes_org_chart.py:189`), `skill_type.list` (`routes_skill_type_proposals.py:139,248`). `/workforce/org-chart` và `/workforce/:workerId` **không** cần mục nav riêng (vào từ trang `/workforce`).

## 7. Nhật ký / lưu ý cho orchestrator

**File đã tạo (13, không sửa file của ai khác):**

```
services/ui-v2/src/lib/workforceApi.ts                             374
services/ui-v2/src/lib/workforceApi.test.ts                         79
services/ui-v2/src/components/workforce/WorkerCard.tsx              89
services/ui-v2/src/components/workforce/WorkerPanels.tsx           158
services/ui-v2/src/components/workforce/OrgUnitTree.tsx            141
services/ui-v2/src/components/workforce/orgChartModel.ts            77
services/ui-v2/src/components/workforce/orgChartModel.test.ts       99
services/ui-v2/src/components/workforce/ProposalCard.tsx           191
services/ui-v2/src/components/workforce/ProposalDetailPanel.tsx    142
services/ui-v2/src/components/workforce/ProposalDetailPanel.test.ts 36
services/ui-v2/src/components/workforce/ProposeSkillTypeForm.tsx   191
services/ui-v2/src/pages/Workforce.tsx                             184
services/ui-v2/src/pages/Workforce.test.tsx                        132
services/ui-v2/src/pages/WorkforceWorker.tsx                       102
services/ui-v2/src/pages/WorkforceWorker.test.tsx                  123
services/ui-v2/src/pages/WorkforceOrgChart.tsx                     121
services/ui-v2/src/pages/WorkforceOrgChart.test.tsx                111
services/ui-v2/src/pages/SkillTypeProposals.tsx                    165
services/ui-v2/src/pages/SkillTypeProposals.test.tsx               244
```

`App.tsx` / `nav.ts` / `api.ts` **không bị chạm** — 4 màn chưa vào được bằng URL cho tới khi IR-1 + IR-2 (§6) được áp. Đó là việc duy nhất còn lại của lát này.

**Không commit, không push** (theo yêu cầu). Không chạm cluster `kind-ho-agentops` / cổng 5433, không chạm repo `frt-aix-bo`, không sửa `docs/architecture/**`.

**⚠ Node 26 làm 33 test FE đỏ — đỏ SẴN, không do lát này.** Chạy `npx vitest run` trên Node 26.0.0 (node mặc định của máy) cho **33 fail / 6 file**: `lib/authToken.test.ts` 10 · `pages/Login.test.tsx` 11 · `pages/TeamCreate.routing.test.tsx` 7 · `pages/WorkflowRun.upload.test.tsx` 2 · `components/wizard/Step5Activated.flow.test.tsx` 2 · `lib/apiAuth.test.ts` 1. Chứng minh là đỏ sẵn bằng **worktree sạch tại HEAD `5765ab6`** (`git worktree add --detach`, nơi `src/components/workforce/` KHÔNG tồn tại): **cùng 6 file, cùng 33 fail**. Trên **Node 20 cả 6 file xanh** ⇒ nguyên nhân là toolchain, không phải code. Đã có ledger: **TD-0471** (33 đỏ) + **TD-0379** (gốc: Node ≥24 có global `localStorage` che jsdom; CI chạy `node:20`). Không thêm dòng ledger mới, không sửa ngoài scope. Worktree đã xoá sau khi kiểm (`git worktree list` chỉ còn repo chính).
👉 **Khuyến nghị cho orchestrator:** chạy cổng FE bằng Node 20 (`PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH"`) cho khớp CI.

**Chưa làm (cố ý, ngoài §Tasks — cần B quyết nếu muốn):**
- Không có thao tác **ghi** trên nhân viên số (tạo / sửa / chuyển quyền / lưu trữ). `POST/PATCH /workers`, `…/transfer`, `…/archive` đã có ở backend nhưng task này chỉ yêu cầu *danh sách · hồ sơ · sơ đồ tổ chức*; v2 `/agents` có nút tạo/xoá — đây là khác biệt parity **còn lại**, nên mở Open Question cho B thay vì tự thêm (§13.1.6).
- Màn đề xuất chưa có bộ đếm "đang chờ" trên tab (v2 có badge số). Bỏ qua vì phải gọi thêm một query `pending` song song ở mọi tab; không nằm trong yêu cầu.
- Chưa E2E thật qua ingress (`npm run e2e:kb` là lane KB). Exit gate của lát này là tsc + eslint + vitest; E2E là stage cuối của spec sau khi route được wire (§1 bước 7).
