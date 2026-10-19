# v3-stage3-unblock — T-6 + T-7 (O-5) DONE

> Spec: `docs/specs/v3-stage3-unblock.html` §Design O-5, §Tasks T-6/T-7 · B duyệt, câu 5 = **A** (bỏ hẳn hai nhánh chết)
> Nguồn đọc: handoff review stage 2 `docs/_handoff/v3-stage2-review-teach-fe.md` §9.1 + §9.2
> Không commit · không push · không deploy (đúng yêu cầu)

---

## 1. Route nào THẬT SỰ phục vụ bản nháp cho ui-v2 — đã kiểm

Spec ghi `routes_teams_drafts.py`. **Đúng, nhưng chưa đủ chuỗi.** Đường thật (đã đọc code, không suy đoán):

```
ui-v2  lib/api.ts:209      api.getDraft(id)  →  GET /v2/setup/teams/{id}
       lib/teachApi.ts:273 teachApi.getDraft →  bọc api.getDraft + bóc {ok,data}
       components/teach/useTeachSession.ts:128  queryFn  →  HYDRATE
         ↓  (BFF base `/bff/api`, ADR-0068)
BFF    services/bff/src/proxy.ts  — parser "đi qua", body chuyển tiếp NGUYÊN VĂN
         ↓
API    services/api/routes_v2_setup.py:55  v2_get_draft   (prefix `/v2/setup`)
         └─ gọi routes_teams_drafts.py:201 get_draft  ← **projection dict dựng ở ĐÂY**
            rồi bồi thêm `v2_setup` / `presentation` lên CÙNG dict và return
```

**Kết luận:** thêm field ở `routes_teams_drafts.py::get_draft` là đúng chỗ — một nơi dựng, cả hai cổng (`/teams/{id}` của v1 và `/v2/setup/teams/{id}` của ui-v2) đều thấy, **không mở đường đọc thứ hai**. `routes_v2_setup.py` KHÔNG cần sửa (nó trả lại chính object đã nhận). **BFF KHÔNG cần sửa** — proxy không đọc/đổi body (`proxy.ts:171-173`), nên T-8 không bị chạm.

Lệch so với spec cần ghi lại: §Design O-5 đề nghị dùng `read_uploaded_samples` **+** `_source_sample_manifest.public_source_samples`. Bản này **chỉ** dùng `read_uploaded_samples` (đúng chỉ thị của B trong task). Lý do: `read_uploaded_samples` đọc `intake_spec.sample_columns` — chính nơi cổng FE dùng (`_intake_routes_read.sample_columns`) ghi slot + filename + **header thật**; `public_source_samples` đọc một kho khác (`source_samples`, manifest object-store) và **không** mang header, nên kéo nó vào chỉ thêm một nguồn thứ hai mà không thêm dữ liệu nào FE cần. Phạm vi tối thiểu, §13.1.6.

---

## 2. Hợp đồng `uploaded_samples` — HAI PHÍA, field-by-field (§8.5)

| | BE | FE |
|---|---|---|
| Nơi khai | `services/api/teams_draft_read_helpers.py::uploaded_samples_projection` | `services/ui-v2/src/lib/teachApi.ts::TeachUploadedSample` |
| Nơi gắn | `routes_teams_drafts.py::get_draft` → key `uploaded_samples` | `TeachDraft.uploaded_samples?: TeachUploadedSample[]` |
| Nơi ĐỌC | — | `teachReducer.ts::hydratedSamples` ← gọi trong nhánh `HYDRATE` |
| Nơi hiển thị | — | `state.samples` → prop `samples` của `TeachFileDrop` |

```jsonc
// GET /v2/setup/teams/{id}  →  data.uploaded_samples
[
  { "slot": "sao-ke.csv",     "filename": "sao-ke.csv",     "columns": ["ref","ngay","so_tien"] },
  { "slot": "so-ke-toan.csv", "filename": "so-ke-toan.csv", "columns": ["ref","tai_khoan"] }
]
```

So khớp từng field: `slot` string ↔ `slot: string` · `filename` string (có thể `""`) ↔ `filename: string` · `columns` list[str] ↔ `columns: string[]`. snake_case cả hai phía. Mảng **luôn có mặt** (rỗng khi chưa nạp file) ⇒ FE không phải phân biệt "chưa nạp" với "backend cũ".

**CỐ Ý không có `rows`.** `UploadedSample` của binder không mang dòng mẫu, và bản nháp không nên cõng theo dữ liệu xem trước mỗi lần hydrate. FE bù: `rows` giữ từ lượt nạp trong phiên, `[]` cho thẻ hydrate từ server.

**Không có locator.** Không `object_key`/`sample_id`/`sha256` — cùng lý do `public_source_samples` tước chúng.

**Trace một giá trị E2E** (`uploaded_samples` là 1 trong 4 cặp biên spec yêu cầu trace):
`test_draft_uploaded_samples.py` đẩy CSV thật qua `POST /teams/{sid}/intake/sample-columns` → sampler thật → `persist_uploaded_sample` thật → Postgres thật → đọc ra ở **cả hai** cổng và so `facade == engine`; phía FE `useTeachSession.test.tsx` nhận chính shape đó từ `getDraft` và khẳng định nó tới được `state.samples` (prop mà `TeachFileDrop` vẽ). Khai kiểu mà không ai đọc là bài học TD-e — nên có test ở đầu tiêu thụ.

---

## 3. File đã đổi

### T-6 — BE
| File | Loại | Nội dung |
|---|---|---|
| `services/api/teams_draft_read_helpers.py` | sửa (+44) | `uploaded_samples_projection(sess)` — dùng lại `sample_source_binding.read_uploaded_samples`; best-effort (lỗi làm giàu không được làm gãy resume), cùng chính sách với `compute_skill_input_columns` cạnh nó |
| `services/api/routes_teams_drafts.py` | sửa (+6/-1) | import helper + 1 dòng `"uploaded_samples": …` trong projection |
| `services/tests/test_draft_uploaded_samples.py` | **mới** (250 LOC) | 5 test ở tầng route |

**Không bảng mới, không migration, không tính lại, không đường đọc thứ hai.**

### T-7 — FE
| File | Loại | Nội dung |
|---|---|---|
| `services/ui-v2/src/lib/teachApi.ts` | sửa (+23) | `TeachUploadedSample` + `TeachDraft.uploaded_samples?` |
| `.../components/teach/teachReducer.ts` | sửa (+40) | `hydratedSamples()` + gắn vào `HYDRATE` (writer DUY NHẤT — INV-1) |
| `.../components/teach/useTeachSession.ts` | sửa (+16/-6) | **chỉ docstring**: bỏ câu đã sai ("bản nháp server không trả kho mẫu") |
| `.../components/teach/TeachFileDrop.tsx` | sửa (+14/-2) | thẻ hydrate (rows rỗng): caption đúng sự thật + 1 dòng giải thích, để bảng chỉ có tiêu đề không bị đọc thành "file của tôi rỗng" |
| `.../pages/TeamCreate.tsx` | sửa (210→180 LOC) | **xoá 2 nhánh không route tới**: `isNew`→`WizardEntry` và `:sessionId`→`WizardFlow`; bỏ theo cả `useLocation`/`useParams`/`Navigate`/`isValidSessionId`/`WizardShell`/`WizardFiles`/`createdFiles` |
| `.../pages/TeamCreate.routing.test.tsx` | **viết lại** (167 LOC) | ghim **bảng route thật của `App.tsx`** |
| `.../components/teach/teachReducer.test.ts` | sửa (+67) | 5 test cho `hydratedSamples` |
| `.../components/teach/useTeachSession.test.tsx` | sửa (+43/-9) | 1 test hydrate xuyên hook + sửa docstring đã sai |

**Không sửa:** `services/api/auth.py` · `routes_auth.py` · `services/bff/**` (T-8) · `apps/**` (T-13) · `App.tsx` · `routes_v2_setup.py` · `contracts/**` (endpoint không có trong OpenAPI — đã kiểm) · `e2e/teach.spec.ts` · `docs/techdebt/TECHDEBT.md`.

---

## 4. Luật `hydratedSamples` (một chỗ duy nhất, INV-1)

1. **Server quyết định phiên đang giữ file NÀO** — `uploaded_samples` là kho mẫu thật.
2. **Dòng xem trước của phiên này được GIỮ** — bản nháp không mang `rows`, nên slot nào vừa nạp thì giữ dòng thật của nó; slot hydrate từ server hiện header.
3. **Không bao giờ làm biến mất thẻ người dùng vừa tạo** — slot có ở FE mà server chưa kể (vừa nạp xong, hoặc slot chưa đọc được header nên BE bỏ qua) được giữ ở cuối (degrade-to-resolvable).
4. **Khoá vắng mặt ⇒ không đổi gì** — hydrate không được xoá trắng thứ đang hiển thị dựa trên một khoá không tồn tại.
5. `filename` rỗng ⇒ lùi về `slot` (slot của Portal CHÍNH LÀ tên file) ⇒ thẻ luôn có nhan đề đọc được.

Luật 2 quan trọng với E2E có sẵn: `uploadSamples` gọi `refreshDraft()` ngay sau khi nạp, nên `HYDRATE` chạy **ngay sau** `SAMPLE_ADDED`. Nếu merge ghi đè `rows` thành `[]` thì assertion `getByRole("cell", {name:"TX-1001"})` ở `e2e/teach.spec.ts:217` sẽ đỏ. Luật 2 chính là chỗ chặn việc đó.

---

## 5. Bảng route của `TeamCreate.tsx` — trước / sau

`App.tsx` mount `TeamCreatePage` ở **đúng một** đường: `/workflows/drafts` (`App.tsx:78`). `/workflows/new` và `/workflows/new/:sessionId` thuộc `TeachWorkflowPage` (`:76-77`).

| Đường | Trang (thật) | Nhánh cũ trong TeamCreate |
|---|---|---|
| `/workflows/drafts` | `TeamCreatePage` | danh sách ✅ giữ |
| `/workflows/new` | `TeachWorkflowPage` | `isNew` → `WizardEntry` ❌ **không route tới → xoá** |
| `/workflows/new/:sessionId` | `TeachWorkflowPage` | `sessionId` → `WizardFlow` ❌ **không route tới → xoá** |
| `/workflows/:workflowId/detail` | `ActivatedWorkflowDetailPage` | — |

Test cũ ghim một bảng **không tồn tại** (mount `TeamCreatePage` ở cả ba đường rồi kiểm wizard hiện ra) — nó biến hai nhánh chết thành "có kiểm thử". Bản mới ghim bảng thật + thêm 2 test hồi quy: trang này không render wizard ở bất kỳ đường nào, kể cả khi bị mount ở một đường có `:sessionId`.

Test đã đổi tên theo đường thật (bỏ hết chữ `/teams` trong tên): `hiển thị danh sách tại /teams` → `… tại /workflows/drafts`; `mở trực tiếp /teams/:sessionId → khôi phục đúng wizard` và `'Về danh sách' từ wizard → quay lại /teams` (hai test chỉ có nghĩa với nhánh đã xoá) → thay bằng `bấm 'Tiếp tục thiết lập' → mở trang Dạy việc với mã phiên trên URL` và hai test hồi quy "không còn nhánh wizard chết". Test `ID không hợp lệ → điều hướng an toàn` cũng bỏ: nó kiểm `isValidSessionId` trong nhánh đã xoá — luật đó nay sống ở `TeachWorkflow.tsx` (vẫn dùng `isValidSessionId`), thuộc lát T-4.

Luồng người dùng không mất gì: "Tạo quy trình mới" → `/workflows/new`, "Tiếp tục thiết lập" → `/workflows/new/:sessionId` — cả hai là trang Dạy việc.

---

## 6. Test — số liệu THẬT trong phiên này

```
# BE — exit gate (PG-only, harness cấp AGENTOPS_TEST_PG_URL)
$ PW=$(docker inspect agentos-test-pg …); AGENTOPS_TEST_PG_URL=… \
    pytest services/tests/test_draft_uploaded_samples.py \
           services/tests/test_routes_teach.py \
           services/tests/test_sample_source_binding.py -q -n 2 -p no:logging
  35 passed, 2 warnings in 5.45s          (mới: 5 · teach: 9 · binder: 21)

# BE — hồi quy quanh projection bản nháp
$ pytest … + test_v2_v1_draft_isolation test_intake_column_provenance \
            test_routes_teams_chat test_v2_setup_wrapper_form_forwarding
  61 passed, 2 warnings in 9.06s

# FE — gate
$ cd services/ui-v2 && npm run check:fe      → eslint --max-warnings=0 · tsc · tsc e2e   PASS

# FE — unit
$ npx vitest run
  Test Files  54 passed (54)
       Tests  495 passed (495)
  baseline HEAD đo lại đầu phiên: 54 file / 491 test, tất cả XANH
  delta = +6 test mới (5 reducer O-5 + 1 hook O-5) − 2 (routing 9→7)  ⇒  495 · 0 ĐỎ

# ĐỎ-KHI-GỠ — BE: xoá dòng "uploaded_samples" khỏi projection
  4 failed, 1 passed
  → assert 'uploaded_samples' in {...}  AssertionError
  (test thứ 5 = cổng tenant/ownership, đúng ra phải xanh cả hai chiều)
  restore ⇒ 5 passed

# ĐỎ-KHI-GỠ — FE: xoá `samples: hydratedSamples(...)` khỏi nhánh HYDRATE
  5 failed | 20 passed   (4 test reducer O-5 + 1 test hook O-5)
  restore ⇒ 54 files / 495 tests xanh (đã verify lại sau khi restore)

# Trần LOC (§6.2)
  routes_teams_drafts.py      363  ≤ 400 budget (baseline 400/411)   ✅
  teams_draft_read_helpers.py  84  ≤ 500                             ✅
  TeamCreate.tsx          210→180  ≤ 300                             ✅
  teachReducer.ts             293  ≤ 500 · teachApi.ts 430 ≤ 500     ✅
  TeachFileDrop.tsx           145  ≤ 300                             ✅
  test_draft_uploaded_samples 250  ≤ 800 · routing.test 167 ≤ 800    ✅

$ ruff check <3 file python>                       All checks passed!
$ bash scripts/lint-guardrails.sh                  PASS size · 0 BLOCKED · 61 warning (đỏ sẵn)
                                                   (lỗi routes_sessions.py ở §10 handoff stage 2 nay đã hết)
$ bash scripts/secret-scan.sh <10 file đổi>        BLOCK=0 WARN=0 INFO=0  CLEAN
```

---

## 7. Lỗi có sẵn — đã chứng minh trên HEAD sạch (§10)

`services/tests/test_routes_intake.py::TestSampleColumns` (6 test) đỏ vì **`OBJECT_STORE_UNAVAILABLE`**: MinIO sống trong cụm kind (ns `agentos-infra`), không mở ra host, nên `put_source_sample` không ghi được byte.

```
$ git worktree add --detach /tmp/wt-t67-base HEAD
$ (trong worktree) pytest …::test_sample_columns_csv_returns_columns
    AssertionError: {"detail":{"error":"OBJECT_STORE_UNAVAILABLE"}}     ⇒ đỏ sẵn
$ git worktree remove --force /tmp/wt-t67-base     (đã dọn, `git worktree list` sạch)
```

⇒ **nhánh này KHÔNG thêm net-new failure.** Không sửa ngoài scope.

Hệ quả cho test mới: `test_draft_uploaded_samples.py` chạy **route thật** nhưng thay **đúng một seam** — lần ghi byte lên object store — bằng thùng in-memory (fixture `object_store`, patch tên đã bind trong `_source_sample_storage`, khuôn lấy từ `test_upload_data.py::TestUploadSourceFailLoud`). Sampler, writer, session store Postgres, cả hai cổng đọc đều THẬT; projection của O-5 không đọc tới byte nên seam này không che gì. E2E thật vẫn là lane Playwright trên kind (§8).

---

## 8. CÒN LẠI để O-5 đạt cột "Chứng minh" của spec — KHÔNG thuộc FILES của T-6/T-7

1. **Playwright lane `teach` chưa có bước reload.** Đã đọc `services/ui-v2/e2e/teach.spec.ts`: test `"kéo 2 file mẫu vào ⇒ hiện ĐÚNG tên cột và dòng thật của file"` (`:201-220`) kiểm thẻ **ngay sau khi nạp**, **không** có `page.reload()` rồi kiểm lại. Spec O-5 đòi *"nạp file → reload → 2 thẻ file mẫu còn nguyên, cột đúng header thật"*. `e2e/teach.spec.ts` **không** nằm trong FILES TO WRITE của tôi ⇒ chủ lane E2E/T-12 thêm: sau test nạp file, `await page.reload()` → `samplePanel` vẫn có 2 `article` đúng tên + `columnheader` đúng header (**đừng** đòi `cell TX-1001` sau reload — bản nháp cố ý không giữ `rows`).
2. **Chạy lane trên cụm kind** (`deploy-fast.sh api ui-v2` trước, rồi `npm run e2e:kb`/`--project=teach`) — không chạy được trong lát này (yêu cầu: không deploy).

## 9. Nợ đề xuất ghi sổ (tôi KHÔNG sửa `TECHDEBT.md` — ngoài FILES)

| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| P3 | ui | `services/ui-v2/src/components/wizard/WizardEntry.tsx` thành **mồ côi** sau khi xoá nhánh `isNew`: không còn production code nào import (đã grep — chỉ còn `WizardEntry.choice.test.tsx` và vài comment). `WizardFlow`/`WizardShell`/`isValidSessionId` **vẫn dùng** (`TeachWorkflow.tsx` + các step) nên không liên quan. | Xoá `WizardEntry.tsx` + `WizardEntry.choice.test.tsx`, hoặc nối lại nếu B muốn "cửa bắt đầu từ file" (§9.1 phương án b — B đã chọn **a**). Thuộc lát dọn FE. |
| P3 | test | 6 test `test_routes_intake.py::TestSampleColumns` đỏ cục bộ do thiếu MinIO trên host (xem §7). | Hoặc cấp MinIO cho harness test, hoặc cho chúng skip có điều kiện khi không có object store. |

## 10. Conformance (§0 · §3 · §13)

- **Thành phần harness:** **Context** — bằng chứng grounding (tên file, header thật) phải nhìn thấy được khi mở lại phiên. Không "làm LLM đúng hơn": field này là dữ liệu deterministic đọc từ phiên.
- **Tầng generic:** dùng lại **một** reader đã có (`read_uploaded_samples` — cũng là reader của trial fixtures, upload refs, `compute_skill_input_columns`). Không per-case, không bảng mới, không đường đọc thứ hai.
- **INV-1 (§3.4):** `samples` do **duy nhất** `teachReducer` ghi; mọi luật merge sống trong `hydratedSamples`. Không thêm `useState` song song.
- **§3.7:** không raw `fetch` (đi qua `lib/api.ts` → `lib/http.ts`), không raw palette (chỉ token `text-muted`/`border-line`/`bg-card-2`), điều hướng qua `useNavigate`, `<caption>`/`scope="col"` giữ nguyên a11y. `eslint --max-warnings=0` xanh.
- **Bảo mật:** `filename`/`columns` là dữ liệu người dùng và **chỉ** trả cho chính chủ phiên — `get_draft` đã chặn bằng `_require_session` (tenant + owner; `platform.admin` được xem để giám sát, đúng docstring có sẵn). Không locator, không credential, **không đi vào LLM** ở đường này. Có test cổng: tenant khác ⇒ **403** + body không chứa tên file/tên cột.
- **§13.4 drift:** `git status` cho đúng 10 file sửa + 1 file test mới, tất cả nằm trong FILES TO WRITE; mỗi file trace về T-6 hoặc T-7. Không cờ mới, không tham số mới, không endpoint/trang/tab mới. Worktree tạm đã xoá.
