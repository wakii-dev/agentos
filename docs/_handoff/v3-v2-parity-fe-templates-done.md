# v3-v2-parity — Stage FE/P-8 nhóm D (Mẫu quy trình · Giá trị & điểm nghẽn · Recording studio) — DONE

> Spec: `docs/specs/v3-v2-parity.html` (B đã duyệt) · Nhánh `feat/v3-golden2-leave-cowork`
> Trạng thái: **XONG** — tsc exit 0 · eslint 0 warning · vitest 35/35 của lát (toàn FE 382/382 trên Node 20 = bản CI). Xem §5.
> KHÔNG commit, KHÔNG push. Không chạm cluster `kind-ho-agentops` (port 5433 = v2), repo `frt-aix-bo`, `docs/architecture/**`.

## 1. Phạm vi

Dựng lại các màn v2 còn thiếu (`docs/project/v2-v3-gap.md` §2) trên cây FE **duy nhất** `services/ui-v2`:

| Màn v2 (`services/ui` @ `54d9eed`) | Màn v3 mới | API v3 (đã verify) |
|---|---|---|
| `/templates`, `/templates/:id/run` | `/templates` — "Mẫu quy trình" · `/templates/:id/run` — "Dùng mẫu" | `GET /api/marketplace/listings`, `/listings/{id}`, `/discovery`; `POST /listings/{id}/install`, `/review` |
| `/value`, `/insights/bottlenecks`, `/insights/goals` | **một** màn `/insights` (+ `/insights/:tab`) — "Giá trị & điểm nghẽn" | `GET /metrics/value/{summary,trend,breakdown,definitions}` · `PUT /metrics/value/assumptions` · `GET /diagnosis/bottlenecks`, `/bottlenecks/{ref}/evidence` · `POST /diagnosis/refresh` · `GET/POST/PATCH /goals*` |
| `/builder/agents/:id/recording-studio`, `…/recordings/:rid/review`, `…/edit` | `/recording-studio/:skillId` · `…/recordings/:recordingId/review` · `…/edit` | `GET /skills/{id}/recordings` · `/recordings/{rid}` · `PUT /recordings/{rid}` · `/versions` · `/diff` · `POST /rollback` · (+ studio/test-run qua `api.recording*` đã có) |

FILES TO WRITE (chỉ sửa đúng các file này):

- `src/lib/templatesApi.ts`, `src/lib/insightsApi.ts`, `src/lib/recordingApi.ts`
- `src/pages/Templates.tsx`, `src/pages/TemplatesRun.tsx`
- `src/pages/Insights.tsx`
- `src/pages/RecordingStudio.tsx`, `src/pages/RecordingStudioReview.tsx`, `src/pages/RecordingStudioEdit.tsx`
- `src/components/templates/**`, `src/components/insights/**`, `src/components/recording/**` (gồm test cạnh file)

**KHÔNG sửa** `src/App.tsx`, `src/lib/nav.ts`, `src/lib/api.ts` → xem §6 INTEGRATION REQUEST.

## 2. Hợp đồng ở biên (đã đọc CẢ HAI PHÍA — rules §13.1.4, §8.5)

### 2.0 ⚠ Prefix `/api` của marketplace — FE phải gọi `/api/api/marketplace/...`

- `services/api/routes_marketplace.py:16` — `APIRouter(prefix="/api/marketplace")`. Đây là router **duy nhất** trong nhóm này tự mang `/api` (các router khác đăng ký trần: `/metrics/value`, `/diagnosis`, `/goals`, `/skills`, `/templates`).
- BFF `services/bff/src/proxy.ts:96` `coreTargetPath()` bỏ **đúng một** `/api` ở đầu: `rawUrl.replace(/^\/api(?=\/|$|\?)/, '')`.
- `lib/http.ts` đặt `BASE = ${BFF_ROOT}/api` = `/bff/api`.
- ⇒ muốn tới core `/api/marketplace/listings` thì path truyền vào `call()` phải là **`/api/marketplace/listings`**, URL thật là **`/bff/api/api/marketplace/listings`** → BFF strip 1 lần → core nhận `/api/marketplace/listings`. Double `/api` là **đúng**, không phải lỗi gõ (có comment tại chỗ trong `templatesApi.ts` + test chốt).
- Denylist BFF (`DENIED_CORE_PATHS = {'/auth/login', '/metrics'}`) so **khớp chính xác** ⇒ `/metrics/value/*` vẫn qua proxy bình thường (đã xác nhận bằng comment tại `proxy.ts:47-59`).

### 2.1 Marketplace — `services/api/routes_marketplace.py`

| Route | Trả về |
|---|---|
| `GET /api/marketplace/listings?vertical&pricing_model&min_rating&search&status&limit(≤100)&offset` | `{listings: Listing[], count}` — `count` = số phần tử **của trang này**, KHÔNG phải tổng (`:46`) ⇒ FE phân trang bằng `limit/offset`, không hiện "x/y" |
| `GET /api/marketplace/listings/{id}` | `Listing & {reviews: Review[]}`; 404 `"Listing not found"` |
| `POST /api/marketplace/listings/{id}/install` body `{version?, config_overrides?}` | **201** `Install` = `{id, tenant_id, listing_id, version, installed_at, config_overrides, auto_update}`; **400** chưa `published`; **409** `"Already installed"` |
| `POST /api/marketplace/listings/{id}/review` body `{rating 1..5, comment?}` | **201** `Review`; **403** `"Must install before reviewing"`; **409** `"Already reviewed"` |
| `GET /api/marketplace/discovery` | `{featured, top_rated, trending}` — `trending[]` có thêm `recent_installs` (`services/runtime/marketplace/discovery.py:40`) |

`Listing` = hàng `marketplace_listing` (`:62-72` + store `SELECT *`): `id · publisher_id · pack_id · version · name · description · vertical · region_code · pricing_model · price · status · ratings_avg · ratings_count · install_count · fpt_verified · created_at · updated_at`.

**Không bịa liên kết mẫu→quy trình chạy được:** `install` chỉ ghi hàng `marketplace_install` (grep: `create_install` không seed workflow/pack). Nên màn "Dùng mẫu" nói rõ bằng chữ: cài xong → sang **Chạy quy trình** (`/workflows`); FE **không** tự dựng `workflow_id` từ `pack_id` (chưa có hợp đồng nào nối hai thứ đó — xem §7 OQ-D1).

### 2.2 Value / ROI — `services/api/routes_metrics.py` (prefix `/metrics/value`)

- `GET /summary?from&to&workflow_id&scope` → `ValueSummary` (`automation · escalation · cycle_time · cost_value · assumptions · warnings`).
- `GET /trend?from&to&bucket=day|week|month&metric&workflow_id` → `{metric, bucket, tenant_id, workflow_id, series:[{bucket, value}]}`; **400 `BAD_PARAM`** khi metric/bucket lạ; **400 `SCOPE_UNSUPPORTED`** khi `scope=all`.
- `GET /breakdown?group_by=workflow_id|domain` → `{groups:[{group, automation_rate, escalation_rate, cycle_time_p50_seconds, net_value_usd, cost_usd}]}`.
- `GET /definitions` → `{metrics:[{key, unit, direction, description}], baseline_tiers, cold_start_n}`.
- `PUT /assumptions` body ≥1 field (`manual_minutes_per_step · loaded_labor_rate_usd · token_price_per_1k · manual_cycle_time_ms · workflow_id`) → **400 `NO_FIELDS`** nếu rỗng. Quyền `metrics.write`.
- Quyền đọc `metrics.read`; tenant luôn lấy từ danh tính (FE **không** gửi tenant). Shape khớp 1:1 `services/ui/src/types/value-metrics.ts` của v2 (đã so từng field).

### 2.3 Chẩn đoán điểm nghẽn — `services/api/routes_diagnosis.py` (prefix `/diagnosis`)

- `GET /bottlenecks?domain&window_days&limit(1..100)&scope` → `DiagnosisResult` = `{scope{tenant_id,domain,window{from,to}}, run_count, weights, pending_sla_hours, bottlenecks: Bottleneck[]}`.
- `Bottleneck` = `{kind: gate|agent|handoff|step, ref, label, signals{p95_wait_ms,p50_wait_ms,max_wait_ms,pending_n,oldest_pending_ms,escalation_density,retry_rate,blocked_blast_radius,handoff_failure_rate}, sample_n, low_confidence, composite, rank, top_reasons[], dominant_error_code, evidence[]}`.
- `GET /bottlenecks/{ref:path}/evidence` → `{ref, kind, label, evidence[], signals}`; **404** khi ref không thuộc scope (cố ý, không lộ tenant khác) ⇒ `ref` phải `encodeURIComponent`.
- `POST /refresh?window_days&domain` → quyền `diagnosis.write`; **400 `BAD_WINDOW`** nếu `window_days` ngoài tập cho phép ⇒ FE chỉ gửi preset `7/30/90`.

### 2.4 Mục tiêu — `services/api/routes_goals.py` (prefix `/goals`)

- `GET /goals?domain` → `{workspace, domain, objectives: Objective[]}` (đã enrich `realized_value · trackable · progress_pct · expected_value · status`).
- `GET /goals/metrics` → `{metrics:[{key, unit?, direction?, description?}]}` (picker cho form tạo).
- `GET /goals/{id}/series` → `{objective, series:[{observed_at, realized_value, expected_value, status_at_point}]}`; 404 ngoài tenant.
- `POST /goals` · `PATCH /goals/{id}` · `POST /goals/from-bottleneck` → **400 `{error:"VALIDATION", field, message}`** ⇒ FE map `field` về đúng input (không hiện lỗi chung chung). Quyền `goals.write`.
- ⚠ `GET /goals` đăng ký `@router.get("")` ⇒ path cuối là **`/goals`** (không `/goals/`).

### 2.5 Recording library — `services/api/routes_recording_library.py` + `routes_recording_versions.py` (cùng prefix `/skills`, versions router `include_router` tại `routes_recording_library.py:699`)

| Route | Trả về |
|---|---|
| `GET /skills/{sid}/recordings` | **mảng phẳng** `[{id, version, status, recorded_at, recorded_by, step_count}]`, `ORDER BY version DESC` (`:407`) |
| `GET /skills/{sid}/recordings/{rid}` | hàng đầy đủ (`recorded_steps`, `test_result` đã parse JSON) |
| `PUT /skills/{sid}/recordings/{rid}` body `{recorded_steps?, session_phase_end?}` | **copy-on-write**: bản `active` KHÔNG bị sửa tại chỗ — trả `{ok, copy_on_write:true, recording_id:<MỚI>, version, parent_recording_id, status:"draft"}`; bản `draft` sửa tại chỗ → `copy_on_write` falsy. **400** `"nothing to update"` khi cả 2 field đều thiếu |
| `GET /skills/{sid}/recordings/{rid}/versions` | `[{id, version, status, recorded_at, recorded_by, parent_recording_id}]` |
| `POST /skills/{sid}/recordings/{rid}/rollback` | `{ok, recording_id, status:"active", version, upgrade_proposals[], dependents_notified}` |
| `GET /skills/{sid}/recordings/{rid}/diff?compare_to=<rid2>` | `{added: Step[], removed: Step[], changed:[{seq, field, old, new}]}` (`services/runtime/recording_diff.py:44`) |

**Silent-wrong đã chặn:** copy-on-write đổi `recording_id`. Lưu lần 2 bằng id cũ sẽ sửa một hàng đã đóng băng mà ca làm đang replay. Màn `/edit` vì thế **đi theo `recording_id` trong response** (`navigate(... replace)` sang id mới + nói rõ "đã tạo bản nháp v{n}"). `api.recordingUpdateSteps` trong `lib/api.ts` trả `void` nên **làm mất** thông tin này ⇒ màn `/edit` dùng `recordingApi.updateRecording()` (xem §3) — IR-4 đề xuất dọn về một chỗ.

Quyền mọi route trên: `recording.manage` (`permissions.py:179`, `open_to_all=True`).

## 3. Đường đi dữ liệu (đúng khuôn ui-v2)

`page/component → TanStack Query → lib/{templatesApi,insightsApi,recordingApi}.ts → lib/http.ts::call → fetch(/bff/api/...)`

- 3 module typed-client mới theo đúng khuôn `lib/guardApi.ts` / `lib/kbApi.ts` (module theo miền, không phình `lib/api.ts`).
- **Tái dùng, không mở đường thứ hai:** studio ghi hình + chạy thử dùng nguyên `api.recordingStart/Stop/Discard/StreamTicket/Get/TestRun/TestRunStatus` và component `components/wizard/RecordingStudio.tsx` + `components/wizard/RecordingReview.tsx` đã có. `recordingApi.ts` **chỉ** thêm phần `lib/api.ts` chưa có (list · versions · diff · rollback · update-có-response).
- Không raw `fetch()` trong page/component; không `(api as any)`; chỉ semantic token (`styles.css @theme`); điều hướng `useNavigate`/`<Link>`; mọi input có `htmlFor`/`aria-label`.
- Không thêm thư viện mới: v2 vẽ biểu đồ bằng `recharts` (không có trong `services/ui-v2/package.json`) ⇒ trend/series vẽ bằng **inline SVG + token màu** (`components/insights/Sparkline.tsx`).

## 4. Autonomous decisions

- **AD-D1** — gộp `/value` + `/insights/bottlenecks` + `/insights/goals` thành **một** màn `/insights` ba tab (đúng yêu cầu "màn Giá trị & điểm nghẽn"), vẫn deep-link được bằng `/insights/:tab` (`value|bottlenecks|goals`) để link cũ của v2 còn chuyển được 1-1.
- **AD-D2** — route studio là `/recording-studio/:skillId` (không giữ `/builder/agents/...` của v2): `/builder/*` thuộc T-4 (wizard "Dạy việc") và `agents` đã đổi tên thành `skills` theo ADR-0058. Slug tiếng Anh kebab-case theo rules §13.1.
- **AD-D3** — v2 `/templates` là **redirect** sang `/workflows` (`services/ui/src/App.tsx:91`, catalog quy trình — v3 đã có ở `/workflows`). Nên `/templates` của v3 mang nội dung **mẫu cài được** (marketplace), đúng như §2 của gap doc chỉ sang T-38; KHÔNG nhân bản catalog `/workflows`.
- **AD-D4** — sửa bước ghi: v2 kéo-thả bằng `dnd-kit` (không có trong ui-v2) ⇒ đổi thứ tự bằng nút Lên/Xuống có `aria-label`, không thêm dep.

## 5. Kết quả

### 5.1 File đã tạo (13 file nguồn + 3 file test — **không sửa file nào đang có**)

`git status` xác nhận toàn bộ là file MỚI (`??`), 0 file tracked bị sửa; `src/App.tsx`, `src/lib/nav.ts`, `src/lib/api.ts` **không bị chạm** (diff rỗng).

| File | LOC | Vai trò |
|---|---|---|
| `src/lib/templatesApi.ts` | 162 | marketplace: list · get · discovery · install · review + nhãn + bóc lỗi |
| `src/lib/insightsApi.ts` | 356 | value/ROI + diagnosis + goals: kiểu, nhãn, `parseGoalFieldError`, `isoDaysAgo` |
| `src/lib/recordingApi.ts` | 164 | thư viện bản ghi: list · versions · diff · rollback · update(**có** response) |
| `src/pages/Templates.tsx` | 145 | `/templates` — lọc + 3 dải discovery + danh sách + phân trang `limit/offset` |
| `src/pages/TemplatesRun.tsx` | 122 | `/templates/:id/run` — chi tiết + cài + đánh giá |
| `src/pages/Insights.tsx` | 114 | `/insights[/:tab]` — 3 tab, cửa sổ thời gian dùng chung |
| `src/pages/RecordingStudio.tsx` | 86 | `/recording-studio/:skillId` — thư viện bản ghi + ghi mới |
| `src/pages/RecordingStudioReview.tsx` | 48 | `…/recordings/:recordingId/review` + panel phiên bản |
| `src/pages/RecordingStudioEdit.tsx` | 155 | `…/edit` — sửa bước, xử lý copy-on-write |
| `src/components/templates/{TemplateCard,TemplateFilters,TemplateInstallPanel,TemplateReviews}.tsx` | 64/78/81/126 | — |
| `src/components/insights/{Sparkline,format,ValueAssumptionsForm,ValuePanel,BottlenecksPanel,GoalForm,GoalsPanel}.tsx` | 87/68/81/238/182/145/150 | — |
| `src/components/recording/{stepEditorModel.ts,StepEditorTable,RecordingLibraryTable,RecordingVersionsPanel}.tsx` | 110/133/79/127 | — |
| test: `components/{templates/Templates,insights/Insights,recording/RecordingStudioPages}.test.*` | 143/221/191 | 35 ca |

Ngân sách §6.2: `.tsx` lớn nhất **238** (< 300) · `lib` lớn nhất **356** (< 500) · test lớn nhất **221** (< 800) ⇒ không file nào vượt.

### 5.2 Exit gate (chạy thật, dán số)

| Cổng | Lệnh | Kết quả |
|---|---|---|
| Type | `npx tsc --noEmit` | **exit 0** |
| Lint | `npx eslint <9 file + 3 thư mục> --max-warnings=0` | **exit 0**, 0 warning |
| Unit (lát này) | `npx vitest run src/components/{templates/Templates,insights/Insights,recording/RecordingStudioPages}.test.*` | **35 passed** (11 + 13 + 11) |
| Unit (toàn FE, **Node 20.20.2** = bản của CI) | `npx vitest run` | **40 file / 382 test PASS, 0 fail** |
| Palette / raw-fetch / `as any` | grep toàn bộ file của lát | **0** (semantic token 100%) |

### 5.3 Test đỏ sẵn trên Node 26 — đã chứng minh KHÔNG do lát này (§10)

`npx vitest run` trên **Node 26** (node mặc định của máy): 6 file / 33 test đỏ — `lib/authToken`, `lib/apiAuth`, `pages/Login`, `pages/WorkflowRun.upload`, `wizard/Step5Activated.flow`, `pages/TeamCreate.routing`.

Bằng chứng ba lớp:
1. **Worktree sạch tại HEAD** (`git worktree add --detach /tmp/wt-head-d HEAD`, HEAD = `5765ab6`) chạy đúng 6 file đó ⇒ **đúng 6 file / 33 test đỏ y hệt** (19 passed). Worktree đã xoá sau khi đo.
2. **Không file đỏ nào tham chiếu** module của lát này (`grep -l templatesApi|insightsApi|recordingApi|components/{templates,insights,recording}|pages/{Templates,Insights,RecordingStudio}` trên 6 file ⇒ rỗng).
3. Trên **Node 20.20.2** (bản CI dùng, `.gitlab-ci.yml`): **382/382 PASS** — gồm cả 6 file trên và 3 file test mới.

⇒ Nhánh **không thêm net-new failure**. Nguyên nhân gốc đã có trong ledger: **TD-0379** (Node ≥24: global `localStorage` che jsdom + `AbortSignal` khác realm giữa undici và jsdom; quyết định chạy cổng FE trên Node 20) và **TD-0471** (33 đỏ cùng bộ file). **Không mở dòng ledger mới** — trùng nợ đã ghi (§10: không rải nợ phân tán).

### 5.4 Hợp đồng ở biên đã trace (§8.5)

| Hợp đồng | Hai phía đã đọc | Bằng chứng |
|---|---|---|
| `/api/marketplace/*` ↔ `templatesApi` | `routes_marketplace.py:16` (prefix `/api/marketplace`) ↔ `proxy.ts:97` `coreTargetPath` bỏ **đúng một** `/api` | test của BFF **đã chốt sẵn** single-strip (`test/proxy.test.ts:66` `'/api/auth/me' → '/auth/me'`) — chạy lại: **21 passed**. Phía FE: `Templates.test.tsx` chốt `MARKETPLACE_BASE === "/api/marketplace"` để không ai "sửa cho gọn" thành 404 |
| `/metrics/value/trend?metric=` ↔ `TREND_METRICS` | `value_service.py:456` `_TREND_METRICS` ↔ `insightsApi.TREND_METRICS` | **đã bắt một lỗi thật trước khi ship**: bản đầu ghi `cycle_time_p50` (sai) → key đúng là `cycle_time_p50_seconds`, và thiếu `value_usd`. Test chốt đúng 6 key |
| `/goals*` lỗi validate ↔ form | `goals_store.py:55-98` (`field` đầu tiên sai) ↔ `parseGoalFieldError` + `hint` từng ô | test: 400 `target_value` hiện đúng dưới ô "Đích cần đạt" |
| `PUT /skills/{id}/recordings/{rid}` copy-on-write ↔ màn `/edit` | `routes_recording_versions.py:30-75` ↔ `RecordingStudioEdit.tsx` | test chốt: `copy_on_write` ⇒ URL đổi sang `…/recordings/rec-2/edit` + báo "bản nháp v4" |
| `GET /skills/{id}/recordings` (mảng PHẲNG) ↔ bảng thư viện | `routes_recording_library.py:407` ↔ `RecordingLibraryTable` | test: v3 "Đang dùng", v2 "Đã lưu trữ" |
| `/diagnosis/bottlenecks/{ref:path}/evidence` ↔ panel bằng chứng | `routes_diagnosis.py:116` ↔ `insightsApi.bottleneckEvidence` (`encodeURIComponent`) | test: gọi đúng `("gate:approval:finance", {window_days:30})` |

### 5.5 Những chỗ cố ý KHÔNG làm (không bịa hợp đồng)

- **Không nối mẫu → `workflow_id`.** `install_listing` chỉ ghi `marketplace_install` (grep `create_install`: không seed workflow/pack). Màn "Dùng mẫu" nói đúng điều đó và chỉ đường sang `/workflows` (OQ-D1).
- **Không hiện "đã cài" trước khi bấm.** Không có route nào liệt kê install của tenant (store có `list_tenant_installs` nhưng **chưa có endpoint**) ⇒ chỉ biết qua 409 (OQ-D2).
- **Không xóa được mốc "hết pha đăng nhập".** `RecordingUpdateBody.session_phase_end: int | None` và handler coi `None` là "không đổi" ⇒ API chưa có đường clear. Màn nói rõ bằng chữ chứ không giả vờ xóa được (OQ-D3).
- **Không thêm thư viện.** v2 dùng `recharts` + `dnd-kit`; cả hai không có trong `package.json` ⇒ xu hướng vẽ bằng inline SVG (`Sparkline.tsx`), đổi thứ tự bước bằng nút Lên/Xuống có `aria-label`.
- **Không nhân bản `/workflows`.** v2 `/templates` chỉ là redirect sang catalog quy trình (đã có trên v3).

## 6. INTEGRATION REQUEST (owner của `App.tsx` / `nav.ts` áp **nguyên văn**)

### IR-1 — `services/ui-v2/src/App.tsx`

Thêm import:

```tsx
import { TemplatesPage } from "@/pages/Templates";
import { TemplatesRunPage } from "@/pages/TemplatesRun";
import { InsightsPage } from "@/pages/Insights";
import { RecordingStudioPage } from "@/pages/RecordingStudio";
import { RecordingStudioReviewPage } from "@/pages/RecordingStudioReview";
import { RecordingStudioEditPage } from "@/pages/RecordingStudioEdit";
```

Thêm route (đặt **trước** `<Route path="*" …>`; giữ đúng thứ tự dưới — `/insights` tĩnh trước `/insights/:tab`, và `…/recordings/:recordingId/review|edit` là path tĩnh ở đoạn cuối nên không bị param ăn):

```tsx
{/* Mẫu quy trình (P-8 nhóm D) — marketplace listing; id trên URL là id MẪU, không phải workflow */}
<Route path="/templates" element={<RequireAuth><TemplatesPage /></RequireAuth>} />
<Route path="/templates/:id/run" element={<RequireAuth><TemplatesRunPage /></RequireAuth>} />

{/* Giá trị & điểm nghẽn — gộp v2 /value + /insights/bottlenecks + /insights/goals */}
<Route path="/insights" element={<RequireAuth><InsightsPage /></RequireAuth>} />
<Route path="/insights/:tab" element={<RequireAuth><InsightsPage /></RequireAuth>} />

{/* Dạy portal (ghi thao tác) — thay v2 /builder/agents/:agentId/recording-studio */}
<Route path="/recording-studio/:skillId" element={<RequireAuth><RecordingStudioPage /></RequireAuth>} />
<Route path="/recording-studio/:skillId/recordings/:recordingId/review" element={<RequireAuth><RecordingStudioReviewPage /></RequireAuth>} />
<Route path="/recording-studio/:skillId/recordings/:recordingId/edit" element={<RequireAuth><RecordingStudioEditPage /></RequireAuth>} />
```

### IR-2 — `services/ui-v2/src/lib/nav.ts`

Thêm `LayoutTemplate` + `TrendingUp` vào import `lucide-react`, rồi thêm 2 mục vào `NAV_ITEMS` (đề xuất đặt sau `/runs`, trước nhóm quản trị):

```ts
{ to: "/templates", label: "Mẫu quy trình", icon: LayoutTemplate },
{ to: "/insights", label: "Giá trị & điểm nghẽn", icon: TrendingUp, capability: "metrics.read" },
```

- `/templates`: **không khai `capability`** — mọi route marketplace chỉ cần `current_principal` (`routes_marketplace.py`), chỉ `admin/listings/*/verify` mới cần admin và màn này không dùng.
- `/insights`: gate bằng `metrics.read` (tab mặc định). `diagnosis.read` / `goals.read` mặc định cùng nhóm role `_FINANCE_READ` (`permissions.py:147-154`); hai tab kia tự nói rõ khi 403 nên không ẩn mục.
- **Không thêm mục nav cho recording studio**: v2 cũng không có — vào từ hồ sơ kỹ năng. Cần `skillId` nên không có cửa vào "trần". → IR-3.

### IR-3 — cho owner màn kỹ năng / nhân viên số (P-8 nhóm E · `/workforce`)

Thêm liên kết từ một kỹ năng sang studio (không phải file của lát này):

```tsx
<Link to={`/recording-studio/${encodeURIComponent(skill.id)}`}>Dạy portal (ghi thao tác)</Link>
```

### IR-4 — nợ nhỏ về `lib/api.ts` (chủ sở hữu `lib/api.ts` quyết)

`api.recordingUpdateSteps()` trả `void` ⇒ **mất** `copy_on_write` + `recording_id` mới của backend. Hiện wizard vẫn dùng nó (ngoài scope lát này), còn màn `/edit` dùng `recordingApi.updateRecording()` để đọc được response. Đề nghị: đổi `recordingUpdateSteps` trả `RecordingUpdateResult` rồi cho cả hai nơi dùng một đường, hoặc chuyển hẳn về `recordingApi`. Nếu không làm, wizard vẫn có nguy cơ sửa tiếp trên id cũ sau khi backend đã fork.

## 7. Open questions cho B

| ID | Câu hỏi | Phương án đang chạy |
|---|---|---|
| OQ-D1 | Cài mẫu từ marketplace **không** sinh ra quy trình chạy được (chỉ ghi `marketplace_install`). v2 `/templates/:id/run` lại chạy thẳng workflow. Có cần một bước "dựng quy trình từ pack đã cài" (pack loader `seed_worker_pack` đã có) để `/templates/:id/run` chạy được thật không? | Màn nói rõ "cài xong → sang Chạy quy trình"; FE không bịa `workflow_id` |
| OQ-D2 | Chưa có endpoint "mẫu nào đơn vị tôi đã cài" (`list_tenant_installs` có trong store, chưa có route) ⇒ không đánh dấu được "đã cài" trên danh sách. Thêm `GET /api/marketplace/installs`? | chỉ biết "đã cài" sau khi bấm và nhận 409 |
| OQ-D3 | `PUT /skills/{id}/recordings/{rid}` coi `session_phase_end=null` là "không đổi" ⇒ **không xóa được** mốc hết-pha-đăng-nhập. Cho phép clear (vd `-1`) hay giữ nguyên? | màn chỉ cho di chuyển mốc, nói rõ chưa xóa được |
| OQ-D4 | Gộp 3 màn v2 thành `/insights` ba tab (AD-D1) — B xác nhận? Nếu muốn giữ 3 đường cũ, cần thêm redirect `/value → /insights/value`, `/insights/bottlenecks`, `/insights/goals` (đã deep-link được bằng `/insights/:tab`). | gộp, deep-link theo tab |
| OQ-D5 | Route studio `/recording-studio/:skillId` (AD-D2) thay `/builder/agents/:agentId/recording-studio`. Nếu wizard T-4 muốn ôm luôn đường này dưới `/builder/*` thì phải thống nhất trước khi có người đặt bookmark. | `/recording-studio/*` |

