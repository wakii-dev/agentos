# Portal v2 — Experience Layer (outcome-first)

> **Trạng thái:** spec cha do B (KhoiPD) viết, coi như đã approved (định hướng chiến lược).
> Phần triển khai do M (dieppnn@fpt.com) làm — spec con + code, B review sau.

> **🔒 Chốt kiến trúc UI — B (KhoiPD), 2026-09-15:** Portal UI v2 là một **app FE độc lập
> hoàn toàn** (`services/ui-v2/` — build/image/Helm/domain riêng), **chạy song song** với
> UI v1 (`services/ui`), và **gọi hoàn toàn qua BFF** (`/v2/*`). KHÔNG nhồi vào v1, KHÔNG
> import code v1, KHÔNG gọi engine (`services/runtime/*`) trực tiếp. Áp cho toàn bộ tầng E
> (UI). *(Ghi chú này không sửa 3 spec cha của B: `v2-experience-layer.html`,
> `v2-setup-flow.html`, `v2-eval-plan.html`.)*

## v2 là gì

Một **lớp trải nghiệm outcome-first** đặt lên trên engine AgentOps **giữ nguyên**, để
user nghiệp vụ tài chính ra được báo cáo mà **không phải nghĩ bằng khái niệm kỹ thuật**
(agent / op-chain / DAG / persona). Cách làm:

- **Giữ nguyên BE/engine + data plane** — không sửa `services/runtime/*`.
- Thêm **một lớp BFF mỏng** (`/v2/*`) *compose* các capability engine đã có (không logic nghiệp vụ mới).
- Dựng **UI mới** gọi vào BFF, cải thiện UX.
- **Beachhead:** đối soát ZaloPay hằng ngày — dùng làm *template / test-case*, route qua engine **generic** (không hardcode per-case).

## 3 tier (progressive disclosure)

| Tier | Đối tượng | Bề mặt |
|------|-----------|--------|
| **Tier-0** | 95% user nghiệp vụ | Chọn template → xác nhận trên data → báo cáo + trust. Zero jargon. |
| **Tier-1** | Power user | Checklist tiếng người + form domain (cột/kỳ/loại trừ) + chat + toggle. Không op-chain. |
| **Tier-2** | Expert / dev | Builder v1 **giữ nguyên (frozen)** — op-chain/DAG đầy đủ. |

## Nội dung folder

### Spec (định hướng — spec cha của B)
| File | Vai trò |
|------|---------|
| `v2-experience-layer.html` | Spec cha: kiến trúc tổng (BFF + 3-tier + verifiability-là-UX). |
| `v2-setup-flow.html` | Sub-spec phần khó nhất (SETUP): show-me entry, vòng lặp AI-đồng-nghiệp, recon rule tune-by-result (R-3), model router 3 tầng. |
| `v2-eval-plan.html` | Kế hoạch bake-off usability v1↔v2 (nghiệm thu "dễ hay fail"). |

### Prototypes (mock front-end minh hoạ luồng — `prototypes/`)
| File | Minh hoạ |
|------|----------|
| `prototypes/v2-zalopay.html` | Tier-0 end-to-end: gallery → xem thử → báo cáo + 3 trust surface → lịch chạy. |
| `prototypes/v2-setup.html` | Full SETUP 8 bước (đưa mẫu → tải → khớp cột → ghép cửa hàng → luật khớp → lọc → đọc lại → xong). |
| `prototypes/v2-recon-rule.html` | Trái tim R-3: chọn pattern → chạy → xem "lệch" → toggle → luật thành một câu. |

> Prototype là **mock thuần front-end** (dữ liệu cứng, không gọi API thật) — minh hoạ UX + làm arm cho eval bake-off.

## Phân tầng triển khai

> **Nguyên tắc:** UI là biến số (M được thêm ý kiến, prototype chỉ là *base cần cải thiện*),
> nên **UX chốt trước → BFF suy ra từ UI**, không dựng BFF trước theo prototype cũ.
> Mục tiêu gốc + kiến trúc của B (engine giữ nguyên · BFF mỏng · 3-tier · generic routing) **không đổi** —
> chỉ đổi *thứ tự thi công* và *mức tự do thiết kế UI*.

| Tầng | Nội dung | Trạng thái |
|------|----------|------------|
| **A** | Nền: ADR carve-out INV-2 + Context7 verify FE stack + README | ✅ Done |
| **B** | Thiết kế UX: dựng `ui-portal-v2.html` — portal 4 tab + wizard Tạo quy trình 5 bước + luồng Chạy quy trình có trust surface → "hợp đồng UX" | ✅ Done |
| **C** | Chốt hợp đồng BFF: từ UI đã ổn định → data mỗi màn cần → map API engine → verify → spec con BFF | ✅ Done — `portal-v2-bff-facade.html`, 3 gate approved out-of-band (B, 2026-09-09); spec cha giữ nguyên (chỉ note lệch cross-ref ở README) |
| **D** | Dựng BFF `/v2/*` **compose-only** (workflows/runs/sessions/wizard) — ráp API engine sẵn có + auth, test E2E qua cluster. **Không đụng engine.** *(Phần wrap trust `/v2/runs/{id}/reconciliation\|questions\|answers` = **D-wrap**, chờ D2 xong.)* | ✅ **Done (D scope)** — compose-slice E2E PASS (2026-09-10); D-wrap reconciliation/questions + cursor E2E PASS, auth/RBAC PASS (2026-09-11). 202 answer smoke chờ authorized principal; E remains pending |
| **D2** | **(Engine)** Dựng read/action-model còn thiếu ở generic tier — ER-1 (clusters phân-cụm-lệch) · ER-2 (`/runs/{id}/reconciliation`) · ER-3 (`/runs/{id}/questions`+`/answers`). Spec engine RIÊNG (= mục defer D-1). **Song song với D**, không phụ thuộc D. | ✅ Done |
| **E** | Dựng UI thật: FE nối `/v2/*` + trust surface (provenance/reconcile/ask) + zero-jargon + escalation Tier-0→1→2. Cần D (compose) + D-wrap (sau D2). | ⬜ Pending |
| **F** | Model router 3 tầng + generic routing (cross-cutting) | ⬜ Pending |
| **G** | Nghiệm thu: E2E qua kind + eval bake-off v1↔v2 | ⬜ Pending |

> Prototype = **base để cải thiện**, không phải spec chép nguyên. Tầng B là chỗ ý kiến UX của M vào.

**Thứ tự thi công D / D2 / D-wrap (chống nhầm):**
```
D  (BFF compose-only)   ──────────────►  làm ngay, độc lập
D2 (engine ER-1/2/3)    ──────────────►  song song, spec riêng
                                    │
D-wrap (BFF trust eps)       ◄──────┘   chỉ bắt đầu khi D2 xong
E  (FE ráp UI)                          sau cùng
```
> D **không** chờ D2 mới bắt đầu — chỉ cái đuôi **D-wrap** (3 endpoint trust) mới chờ D2.
>
> 📋 **Handoff thi công cho 2 agent song song:** [`HANDOFF-D-D2.md`](./HANDOFF-D-D2.md) (Phần A = D+D-wrap · Phần B = D2 · §5 = sync signal).

### Tầng A — evidence
- **ADR:** [`docs/adr/adr-v2-experience-layer-no-opchain-surface.html`](../../adr/adr-v2-experience-layer-no-opchain-surface.html) — miễn trừ INV-2 cho Tier-0/1 (0 op-chain surface; op-chain chỉ ở Tier-2 = builder v1).
- **Context7 W1 (verify FE stack — không dùng deprecated):**
  - React `^19.2.6` — current stable (latest 19.2.7). Tránh API đã gỡ ở v19: `propTypes`/`defaultProps` cho function, legacy context, `ReactDOM.render`, string refs, `createFactory`.
  - TanStack Query `^5.75.0` — v5 hiện hành (latest 5.90.3). Single-object signature; `keepPreviousData` → `placeholderData`.
  - Tailwind `^4.3.0` + `@tailwindcss/vite` — đúng setup v4. Vite `^6.3.0` — current.

### Tầng B — output UX (`ui-portal-v2.html`)

Bản UI mẫu (clickable, self-contained) chốt "hợp đồng UX" cho các tầng sau. Layout theo **v1** (sidebar + topbar), zero-jargon, dark-mode.

**4 tab:**
| Tab | /route | Trạng thái thiết kế |
|-----|--------|---------------------|
| Chạy quy trình | `/workflows` | ✅ Thiết kế mới (3 view) |
| Phiên đăng nhập portal | `/sessions` | ↩︎ Dùng lại v1 nguyên trạng |
| Tạo quy trình | `/teams` | ✅ Thiết kế mới (wizard 5 bước) |
| Lịch sử thao tác | `/runs` | ↩︎ Dùng lại v1 nguyên trạng |

**Tạo quy trình — wizard 5 bước** (map trọn 8 bước SETUP của spec cha):
1. **Cung cấp thông tin** — 2 câu hỏi (portal? excel?) → upload input + output mong muốn *(= sếp b1)*.
2. **Trợ lý đọc dữ liệu** — portal steps đã học + bảng đọc file (cột/kiểu/mẫu/công thức/ý nghĩa, dropdown sửa cột) *(= sếp b2+b3)*.
3. **Dựng báo cáo & chạy thử** — định nghĩa cột output (nguồn + lời văn + ƒx ẩn) → chạy thử đối chiếu expect → nhóm lệch (crosswalk/recon/lọc) sửa hàng loạt + chat inline → kết quả thật *(= sếp b4+b5+b6)*.
4. **Xem lại & lịch chạy** — đặt tên · thủ công/tự động (+2 lần chạy kế tiếp) · recap · báo cáo thật *(= sếp b7)*.
5. **Kích hoạt** — xong; dạy thêm (→b1) hoặc chạy ngay (→tab Chạy) *(= sếp b8)*.

**Chạy quy trình — 3 view:** danh sách → chi tiết (cách hoạt động + output + lịch + Chạy ngay) → **kết quả chạy** với **trust surface** (reconcile · provenance · unverified→hỏi) + **fail-loud** (cửa hàng mới flag, không tự đoán). Lý do: quy trình cố định nhưng data đổi mỗi ngày → mỗi lần chạy đều cần kiểm.

### Tầng D — output BFF ✅ DONE (compose-slice 2026-09-10 · D-wrap 2026-09-11 · authenticated E2E closeout 2026-09-14)

Lớp BFF mỏng `/v2/*` **compose-only** — mỗi route gọi handler engine sẵn có + reshape outcome-first (ẩn jargon), auth default-DENY, **0 dòng `services/runtime/*` đổi**. Đăng ký KHÔNG prefix `/api/` (ingress strip). **Không** số liệu trust (chờ ER-2/D-wrap).

**File (`services/api/`):**
| File | Nội dung | LOC |
|------|----------|-----|
| `_v2_shapes.py` | reshape thuần outcome-first (workflow/run/session projection) | 214 |
| `routes_v2_workflows.py` | `GET /v2/workflows` (+join last-run) · `GET /v2/workflows/{id}` · `POST /v2/workflows/{id}/run` | 90 |
| `routes_v2_runs.py` | `GET /v2/runs` · `GET /v2/runs/{id}` (khung + link tải, **không** số liệu trust) | 53 |
| `routes_v2_sessions.py` | list/get/start/capture/revoke | 79 |
| `routes_v2_setup.py` | wizard: drafts · uploads · recording · schedule | 166 |
| `routes_v2_setup_build.py` | wizard: intake · propose · trial · validate · activate | 144 |

5 router include vào `services/api/app.py` (qua `_v2_bootstrap.include_tail_routers` — giữ app.py < 500 LOC). Tổng **31 route `/v2/*`** compose-slice.

**D-wrap (2026-09-11, sau khi D2 DONE)** — wrap 3 read/action-model engine ER-1/2/3 (forward nguyên trạng, KHÔNG tính số ở BFF):
| Facade `/v2/*` | Engine (D2 giao) | Auth |
|------|------|------|
| `GET /v2/runs/{id}/reconciliation` | ER-2 `GET /runs/{id}/reconciliation` (totals/coverage/provenance per-row, cursor) | `runs.read_details` |
| `GET /v2/runs/{id}/questions` | ER-3 `GET /runs/{id}/questions` (unverified masked) | `runs.read_details` |
| `POST /v2/runs/{id}/answers` | ER-3 `POST /runs/{id}/answers` (batch typed → 202, re-reconcile) | `runs.resolve_unverified` |
| `POST /v2/setup/teams/{sid}/intake/dry-run` (`include_clusters`) | ER-1 `preview.golden.clusters[]` (nhóm-lệch root-cause + suggested_fix) | `current_principal` |

D-wrap static-verified (import OK, route đăng ký, permission key hợp lệ, LOC < 400). **E2E qua kind PASS (2026-09-11):** reconciliation ready + masked/provenance + cursor page 2 → 200; questions → 200; unauth → 401, bogus → 404. Bắt/fix [P1] response-model mismatch (engine Pydantic model vs BFF `dict` annotation → 500). Typed answers bị 403 đúng RBAC cho principal local; D2 đã E2E 202/idempotency bằng authorized principal.

**Authenticated E2E DONE (2026-09-14, image `local-20260914-082713`, principals `e2e.platadmin`+`finance.lead`):** login ROPC 200; start run qua `POST /v2/workflows/{id}/run` → 200; `GET /v2/runs/{id}/questions` → **200 `status=available`, hết `not_requested`** (cờ ER-3 vào snapshot ⇒ surface sống); `GET /v2/runs/{id}/reconciliation` → **200 `projection_status=ready`** (ER-2). RBAC verified (admin `can_resolve=True`; `finance.lead`→answers 403). **B chấp nhận DONE.** `POST answers`→202 **defer** (TD-0174): stock workflow khớp sạch nên `questions.items=0` — không có question để answer; engine D2 đã E2E 202 đầy đủ, BFF là compose-only forward. Test principal tạo qua KC admin API + khai attribute `chain` vào realm user-profile (đóng TD-0174).

**[P1] ER-3 opt-in gap — đã fix (2026-09-11, Reviewer Log Pass 9):** `v2_run_workflow` trước đó chỉ bật `reconciliation_projection=True`, nhưng ER-3 đòi **CẢ HAI** cờ trên run snapshot (`routes_runs_questions._authoritative_tenant`) ⇒ mọi run khởi từ `/v2` luôn trả `not_available/not_requested` ở questions → cặp questions/answers là **surface chết**. Nay facade bật cả `reconciliation_projection` + `unverified_resolution` (engine default vẫn false ⇒ v1 zero-impact; client KHÔNG truyền được option — server-owned). Test contract cập nhật: `test_er2_run_execution_options.py` + `test_unverified_resolution_api.py` → **11 passed** trên PG thật. **Còn lại:** E2E-qua-kind cho cờ mới + smoke 202 ở facade — chờ rebuild api và principal có `runs.resolve_unverified` (ledger **TD-0174**). Nợ pre-existing phát hiện khi chạy regression: **TD-0173** (`test_rbac_matrix` thiếu `uploads.create` — B chấp nhận pre-existing, giữ nợ). Finding test-double ER-2 (thiếu `get_run` sau khi ER-3 hook vào shared executor) — B quyết thuộc scope tầng D → **đã fix 2026-09-14** (stub store `get_run`→None làm ER-3 hook no-op; test pass real PG), **không ghi nợ**. (TD-0174 = keycloak seed principal, trước đánh số 0175 — đổi cho liên tiếp sau khi test-double rời ledger.)

**Verify E2E qua kind (deploy.md §11):**
- Route + auth: mọi `/v2/*` → 401 khi thiếu token; path bịa → 404 ✅
- Authed trace (dev-token): `v2/workflows` ✅ 200 · `v2/runs` ✅ 200 · `v2/sessions` ✅ 200 · `v2/setup/teams` ✅ 200 — shape đúng, boundary trace BFF→engine→BFF.
- **Bug [P1] bắt qua E2E + đã fix:** gọi handler FastAPI trực tiếp thì default `Query(...)` không resolve → `v2/workflows` 500; fix bằng truyền tường minh mọi query param. (Reviewer Log Pass 5–6 của spec con.)

**Guardrails:** grep 0 `zalopay` · 0 `os.environ/os.getenv` · mọi file < 400 LOC · compose-only (CR-2).

**Quyết định thiết kế:** `/v2/setup/*` = passthrough **1:1 mirror** engine sub-path (giữ `session_id`, không fork DraftState/logic — teams-wizard INV-1); reshape wizard chi tiết là việc FE tầng E.

### ⚠️ Deviation cần B (KhoiPD) review
- **Entry tell-me-first vs show-me:** wizard Tạo quy trình mở đầu bằng câu hỏi Có/Không (tell-me) trước khi đưa file — lệch **Trụ 1 "show-me trước"** của `v2-setup-flow` R-1. M chủ động chọn hướng hybrid (triage ngắn → show-me ở nhánh excel); cần B xác nhận hoặc điều chỉnh. *(Happy-case hiện giả định user đã upload input + output có số thật; nhánh fallback "không có expect tốt" xử sau.)*


## Đã tuyên bố LÀM SAU (defer — chống drift)

> Danh sách tập trung mọi thứ đã quyết "để sau", để không ai vô tình làm/kỳ vọng nó trong phase-1.
> Nguồn: spec con `portal-v2-bff-facade.html` (tầng C) + quyết định với B ngày 2026-09-09.

| # | Hạng mục hoãn | Vì sao | Sẽ làm ở đâu |
|---|---------------|--------|--------------|
| D-1 | **Trust surface đầy đủ** (màn kết quả chạy: số liệu đối soát/provenance/coverage; nhóm-lệch theo nguyên nhân + gợi ý fix ở wizard; vòng "gán entity chưa map → đối soát lại") | Engine chưa có read/action-model có cấu trúc cho các số này (verify code tầng C). Không được nhét tính toán vào BFF. | **Tầng D2** (engine, spec RIÊNG) — đặc tả sẵn ER-1/ER-2/ER-3 ở §(c)+§(e) của `portal-v2-bff-facade.html`. B đã chốt: được thêm engine nhưng phải qua spec riêng đó. |
| D-2 | **Kho template dùng chung** (chọn quy trình mẫu chia-sẻ-nhiều-user + đổ data → chạy; marketplace-style) | Phase-1 tab "Chạy quy trình" chỉ dùng **workflow RIÊNG của user** (`GET /workflows` + `POST /runs`). Kho dùng chung là tính năng khác. | Phase sau (chưa xếp tầng). |
| D-3 | **Nhánh fallback "không có expect tốt"** (khi user không có file kết quả mẫu có số thật → so 2 nguồn input với nhau như cách sếp mô tả) | Wizard hiện giả định happy-case: đã upload input + output có số thật. | Sau khi happy-case chạy ổn (chưa xếp tầng). |
| D-4 | **Trust surface trong BFF/FE** (endpoint `/v2/runs/{id}/reconciliation`, `/questions`, `/answers` + màn UI tương ứng) | Phụ thuộc D-1/Tầng D2 (engine phải có read-model trước). | **Tầng D-wrap** (BFF) + **E** (FE), sau khi D2 xong. |

> **Slice làm được NGAY (không chờ defer):** BFF `/v2/*` compose-only + FE cho — Chạy quy trình (list/detail/run, workflow riêng), Tạo quy trình (wizard 5 bước), Phiên, Lịch sử. Chi tiết mapping ở §(b) của spec con.

## Lưu ý (chưa xử lý)
- Các tham chiếu chéo **bên trong spec cha** trỏ đường dẫn cũ (`docs/specs/v2-*.html`, `docs/prototypes/*`) đã lệch sau khi move vào `docs/specs/portal_v2/`. M không sửa spec cha → cần B xác nhận cách xử lý.
- `routes_marketplace` mount `/api/marketplace` → unreachable qua ingress (deploy.md §4). Không liên quan v2 phase-1; nếu sau này làm kho template (D-2) cần xử lý route này.

## Owner
B = KhoiPD (vision/architecture/approve) · M = dieppnn@fpt.com (implement) · A = human approver (L3+) · D = AgentOps engineer (ship).
