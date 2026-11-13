# v3 Stage E2E — agent `e2e-ui` · Playwright Portal qua ingress (O-1 · O-2 · O-3 · O-7) — DONE

> Spec: `docs/specs/v3-teach-byot.html` (B duyệt 2026-10-17) · nhánh `feat/v3-golden2-leave-cowork`
> Repo verify: `git remote get-url origin` → `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git` ✅
> Cụm: `kind-agentos`, ingress `https://agentos.test:8443`. **Model thật · đăng nhập thật · dữ liệu thật**, KHÔNG dev-auth / uvicorn / mock (rules §5.8).
> KHÔNG commit, KHÔNG push. Không chạm `kind-ho-agentops`, port 5433, `frt-aix-bo`, `docs/architecture/**`.
> Tiền tố dữ liệu test: **`e2e-ui-*`** (nhân viên số test theo luật persona: `An Uitest <mốc>`). Không xoá dữ liệu agent khác.

## 0. Kết quả một dòng

**Lane `teach` xanh 17/17 qua ingress thật.** Trên đường làm, lane bắt **4 lỗi sản phẩm thật** (1 P0 backend chặn toàn bộ việc nạp file mẫu của Portal, 2 lỗi FE của trang Dạy việc, 1 lỗi lớp bọc route) — đều đã sửa **ở đúng tầng** kèm test đỏ-khi-gỡ. **Một hạng mục của O-1 KHÔNG verify được** (kích hoạt xong → quy trình xuất hiện ở "Chạy quy trình"): có **khoảng trống thiết kế** chưa ai làm, cần B quyết (xem §5 OQ-1).

```
services/ui-v2 $ PLAYWRIGHT_BASE_URL=https://agentos.test:8443 npx playwright test --project=teach
  ✓  1 [kb-auth] đăng nhập finance.lead (kb.admin) (613ms)
  ✓  2 [kb-auth] đăng nhập finance.auditor (chỉ kb.read) (337ms)
  ✓  3 [kb-auth] đăng nhập admin.platform (guard.admin) (307ms)
  ✓  4 [teach] O-7 · nav có mục “Dạy việc” trỏ tới /workflows/new (309ms)
  ✓  5 [teach] O-7 · /teams chuyển hướng về /workflows/new (169ms)
  ✓  6 [teach] O-7 · /teams/new chuyển hướng về /workflows/new (173ms)
  ✓  7 [teach] O-7 · /teams/:sessionId giữ đúng phiên khi chuyển hướng (179ms)
  ✓  8 [teach] O-1 · kể việc bằng lời ⇒ hệ thống tạo phiên và trả lời (9.0s)
  ✓  9 [teach] O-1 · kéo 2 file mẫu vào ⇒ hiện ĐÚNG tên cột và dòng thật của file (249ms)
  ✓ 10 [teach] O-1 · trả lời câu hỏi lại ⇒ hệ thống hiểu việc và dựng các bước (7.9s)
  ✓ 11 [teach] O-1 · chạy thử ⇒ có phán quyết, và cổng kích hoạt nói rõ lý do khi chưa đạt (116ms)
  ✓ 12 [teach] O-1 · kích hoạt BẮT BUỘC chọn nhân viên số chủ (40ms)
  ✓ 13 [teach] O-2 · “Xem chi tiết” mở biểu mẫu trên cùng phiên rồi quay lại giữ nguyên bản nháp (936ms)
  ✓ 14 [teach] O-2 · hoàn tác một lượt hội thoại ⇒ bản nháp trả về trạng thái trước đó (11.0s)
  ✓ 15 [teach] O-3 · hồ sơ nhân viên số có mục “Người được giao”, ban đầu chưa giao cho ai (77ms)
  ✓ 16 [teach] O-3 · thêm một người được giao ⇒ hiện trong danh sách với đúng vai trò (965ms)
  ✓ 17 [teach] O-3 · thu hồi ⇒ biến khỏi danh sách (908ms)
  17 passed (34.5s)
```

## 1. FILES WRITTEN (không có file nào ngoài danh sách; §13.4 drift check sạch)

| File | Trạng thái | Vai trò |
|---|---|---|
| `services/ui-v2/e2e/teach.spec.ts` | **MỚI**, 466 LOC (budget test 800) | lane E2E O-1 · O-2 · O-3 · O-7 |
| `services/ui-v2/playwright.config.ts` | +11 → 77 LOC | project `teach` (timeout 900s cho lượt LLM thật) |
| `services/ui-v2/src/components/teach/TeachDraftPanel.tsx` | sửa 1 chỗ (layout) → 205 LOC (budget 300) | **F-2**: bỏ chủ cuộn thứ hai làm nút "Chạy thử" không bấm được |
| `services/ui-v2/src/components/teach/TeachActivatePanel.tsx` | +12 → 215 LOC (budget 300) | **F-3**: nhận gợi ý tên quy trình đến sau khi mount |
| `services/ui-v2/src/components/teach/TeachActivatePanel.test.tsx` | +2 test → 202 LOC | test đỏ-khi-gỡ cho F-3 (unit, không cần cụm) |
| `services/api/routes_v2_setup_build.py` | +17 → **400 LOC (= budget route 400)** | **F-1 (P0)** + **F-4**: lớp bọc chuyển tiếp đủ field `Form` |
| `services/tests/test_v2_setup_wrapper_form_forwarding.py` | **MỚI**, 124 LOC | test hợp đồng AST chặn CẢ LỚP lỗi F-1/F-4 |
| `docs/_handoff/v3-e2e-ui-done.md` | file này | — |

⚠️ `routes_v2_setup_build.py` **sát trần 400 LOC** và KHÔNG có dòng ratchet trong
`scripts/.code-health-size-baseline.tsv` ⇒ ai thêm dòng tiếp theo vào file này sẽ bị
guardrail chặn, phải tách file trước. (Bản sửa đầu của tôi lên 404 LOC và **đã bị
`scripts/lint-guardrails.sh` chặn** — đã rút gọn chú thích, phần giải thích đầy đủ
sống trong docstring của test hợp đồng.)

KHÔNG đụng (đúng ranh giới): `services/runtime/session*`, `routes_device*`, `apps/**`, `contracts/**`, `docs/architecture/**`.
`services/api/routes_teach.py` và `routes_teams_chat.py` **được phép sửa nhưng KHÔNG cần sửa** — không có lỗi nào thuộc hai file đó.

⚠️ **Ngoài FILES TO WRITE được giao: `services/api/routes_v2_setup_build.py` + `services/tests/test_v2_setup_wrapper_form_forwarding.py`.** Lý do: F-1 là **500 ở biên người dùng** chặn trọn vẹn bước "kéo 2 file mẫu" của O-1, tức P0 (crash đang xảy ra) — rules §10 cho phép đúng ngoại lệ này, và §13.3.4 cấm vá ở consumer để che lỗi producer nên không thể sửa trong `services/ui-v2/**`. Diff tối thiểu (khai + chuyển tiếp 3 field), và hai file đó **không bị agent nào khác sửa trong working tree** (đã kiểm `git status` trước khi sửa) nên không có write-conflict.

## 2. Tiền đề đã VERIFY trên cụm (lệnh thật, không suy đoán)

```
kubectl --context kind-agentos get pods -n agentos         → api · bff · ui-v2 · worker · worker-browser · edge-gateway đều 1/1 Running
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz   → {"status":"ok"}
curl … https://agentos.test:8443/                                                      → 200
POST /bff/auth/login {"username":"finance.lead","password":"demo"}                      → 200
GET  /bff/api/auth/me          → capabilities: kb.admin, runs.manage, workers.read/write/publish…
GET  /bff/api/workers?status=active&limit=200 → có nhân viên số thật (An Đối Soát wk_fs_recon, An Thuế, An Công…)
grep -n routes_teach services/api/_app_bootstrap.py → :312 import, :334 app.include_router(routes_teach.router)
```

**Khác với handoff `v3-teach-byot-fe-done.md`:** IR-1 đã được áp vào `_app_bootstrap.py` (không phải `app.py`). IR-2/IR-3/IR-4 cũng đã áp (`App.tsx` có `/workflows/new[/:sessionId]` + redirect `/teams/*`; `nav.ts` có `{to:"/workflows/new", label:"Dạy việc"}`; `WorkforceWorker.tsx` có `<WorkerMembers/>`).

**Hợp đồng auth đã đổi (lưu ý cho agent sau):** FE **không còn** giữ bearer trong `localStorage`. `lib/http.ts` gọi BFF (`/bff/api`), phiên là **cookie HttpOnly + CSRF double-submit**. ⇒ helper `authBearer()` trong `e2e/helpers/kb.ts` đã **lỗi thời** (đọc `localStorage["agentos-v2.token"]` → luôn `null`); comment ở đầu `e2e/auth.setup.ts` cũng còn mô tả cơ chế cũ. Lane `teach` **không** dùng helper đó. → đề nghị ghi nợ (§6).

## 3. Lỗi sản phẩm đã bắt và sửa (rules §13.3: tái hiện → thu đủ mẫu → gốc theo tầng → sửa một lần → đo lại)

### F-1 · [P0] Mọi lần nạp file mẫu từ Portal đều 500 — `sheet.strip()` trên một đối tượng `Form`

**Tái hiện** (qua ingress, trước khi sửa):
```
POST /bff/api/v2/setup/uploads                                  → 200 (file lên MinIO ok)
POST /bff/api/v2/setup/teams/{sid}/intake/sample-columns        → 500 INTERNAL_ERROR
kubectl logs deploy/agentos-api | tail:
  File "/app/services/api/routes_v2_setup_build.py", line 283, in v2_sample_columns
  File "/app/services/api/_intake_routes_read.py", line 133, in sample_columns
    detect_columns_from_bytes, filename, content, sheet.strip() or None
  AttributeError: 'Form' object has no attribute 'strip'
```

**Gốc theo tầng.** `v2_sample_columns` (route mà Portal THỰC SỰ gọi) gọi `_intake_routes_read.sample_columns` như một **hàm Python thường**. FastAPI chỉ giải mặc định `Form(...)` cho **route của chính nó**; tham số không được truyền giữ nguyên mặc định là **chính đối tượng `Form(...)`**. `v2_sample_columns` không khai và không chuyển tiếp `sheet` ⇒ `sheet` là đối tượng ⇒ `.strip()` nổ.

**Thu đủ mẫu — đây là một LỚP lỗi, không phải một ca.** Quét AST toàn `services/api/*.py` tìm mọi chỗ gọi-trực-tiếp làm rơi field `Form`/`File`:
```
routes_v2_setup_build.py:283  calls _intake_routes_read.py::sample_columns  MISSING -> ['sheet']
routes_v2_setup_build.py:298  calls _intake_routes_read.py::infer_join      MISSING -> ['left_source', 'right_source']
```
⇒ **F-4** (bên dưới) là cùng một gốc.

**Ảnh hưởng người dùng:** không chỉ Dạy việc. `WizardEntry.tsx:213` cũng gọi `api.sampleColumns` ⇒ **không ai nạp được file mẫu ở bất kỳ bề mặt nào của v3**. Là lỗi **có sẵn ở HEAD** (hai file không bị sửa trong working tree; commit gần nhất chạm `routes_v2_setup_build.py` là `0da0859`), KHÔNG do lát việc nào trong phiên này.

**Sửa một lần, ở đúng tầng:** khai + chuyển tiếp đủ field ở lớp bọc (không vá phòng thủ trong thân hàm, vì như thế vẫn **rơi mất** `sheet` một cách im lặng — mất tính năng chọn sheet của Excel).

**Đo lại sau khi sửa** (deploy-fast api → qua ingress, CSV thật):
```
cols upload_1 200 {"ok":true,"data":{"filename":"e2e-ui-sao-ke.csv","columns":["ref","ngay","dien_giai","so_tien"],
                   "row_sample":[{"ref":"TX-1001",...,"so_tien":15000000}, …]}}
cols upload_2 200 {"ok":true,"data":{"filename":"e2e-ui-so-ke-toan.csv","columns":["ref","ngay_ghi","tai_khoan","so_tien_ghi"], …}}
```

### F-4 · [P1] `v2_infer_join` luôn 422 `MIXED_SAMPLE_MODES` — silent-wrong, không traceback

Cùng gốc F-1. `infer_join` có `left_source/right_source: str = Form("")` và nhánh `if left_source or right_source:`. Một đối tượng `Form("")` là **truthy** ⇒ nhánh đó luôn chạy ⇒ gặp tiếp `if left or right` ⇒ 422 cho cả request chỉ gửi file. Sai **mà không có lỗi nào được log** — đúng loại silent-wrong §0 cấm. Đã khai + chuyển tiếp hai field. (ui-v2 hiện chưa gọi `inferJoin`, nên đây là lỗi tiềm ẩn — sửa cùng nhóm theo §13.3.4.)

### Test đỏ-khi-gỡ cho F-1 + F-4 (tất định, không cần cụm, chặn cả lớp lỗi)

`services/tests/test_v2_setup_wrapper_form_forwarding.py` soi AST toàn `services/api/*.py`:
```
# có bản sửa
$ AGENTOPS_TEST_PG_URL=… .venv/bin/python -m pytest services/tests/test_v2_setup_wrapper_form_forwarding.py -n 2 -q
2 passed in 3.94s

# GỠ bản sửa (bỏ `sheet=sheet` + `left_source/right_source`) → ĐỎ, chỉ đúng chỗ:
E  routes_v2_setup_build.py:291 gọi _intake_routes_read.py::sample_columns nhưng không truyền ['sheet'] …
E  routes_v2_setup_build.py:312 gọi _intake_routes_read.py::infer_join nhưng không truyền ['left_source','right_source'] …
1 failed, 1 passed in 3.92s
# → hoàn nguyên, 2 passed
```
Test thứ hai (`test_detector_itself_catches_a_dropped_field`) chốt rằng **bộ dò thật sự dò được** — một test "luôn xanh" còn tệ hơn không có test.

### F-2 · [P1] Nút "Chạy thử" **không bấm được** (FE layout) — tính năng không với tới

**Tái hiện:** Playwright `locator.click` timeout 20s, log: `element is visible, enabled and stable` nhưng `<div class="flex min-h-0 flex-col gap-4 lg:overflow-y-auto lg:pr-1"> intercepts pointer events`.

**Đo hình học thật** (1440×900, trước khi sửa):
```
button "Chạy thử" rect y=1370 h=36
hitTarget (elementFromPoint ở tâm nút) = null        ← không có gì nhận được click
SECTION  overflowY=auto  clientH=0  scrollH=1466     ← khung bản nháp CO VỀ 0
DIV      overflowY=auto  clientH=708 scrollH=3835    ← chủ cuộn thật của cột phải
```
**Gốc theo tầng:** `TeachDraftPanel` là `flex min-h-0 … overflow-y-auto` **bên trong** một cột flex đang cuộn (`TeachWorkflowPage`, `lg:overflow-y-auto`) ⇒ hai chủ cuộn lồng nhau ⇒ section co về `clientHeight=0`, nội dung nằm ngoài hộp cắt: **nhìn thấy nhưng không hit-test được**. Nút "Chạy thử" và "Xem chi tiết" đều nằm trong vùng đó ⇒ O-1/O-2 bế tắc với người dùng thật.

**Sửa:** MỘT chủ cuộn duy nhất — bỏ `min-h-0 overflow-y-auto` khỏi section của `TeachDraftPanel` (cột phải đã là chủ cuộn).
**Đo lại:** `SECTION overflowY=visible clientH=1466`; Playwright click thành công; test 11 và 13 xanh.
**Test đỏ-khi-gỡ:** chính `e2e/teach.spec.ts` ("chạy thử ⇒ có phán quyết…", "O-2 · Xem chi tiết…") — bỏ bản sửa là đỏ ngay bằng timeout click, đúng cái người dùng gặp.

### F-3 · [P2] Gợi ý tên quy trình bị mất — `useState` không nhận prop đến sau

**Tái hiện:** test 12 đỏ: `expect(textbox "Tên quy trình").not.toHaveValue("")` → nhận `""`.
**Gốc:** `TeachActivatePanel` dùng `useState(defaultName)`; `defaultName = draft?.name` mà **bản nháp nạp bất đồng bộ** ⇒ lần render đầu luôn `""`, `useState` chỉ dùng giá trị khởi tạo MỘT lần ⇒ gợi ý mất vĩnh viễn, người dùng phải tự nghĩ tên dù hệ thống đã có sẵn (`nameFromFirstMessage` ở `useTeachSession`).
**Sửa:** đồng bộ khi gợi ý đổi, **không ghi đè** chữ người dùng đã gõ (điều chỉnh state trong render — cách React khuyến nghị cho "đổi prop ⇒ đặt lại state").
**Test đỏ-khi-gỡ (unit, đã CHỨNG MINH):**
```
# có bản sửa:   13 passed
# gỡ khối đồng bộ `suggestedName`:
  × TeachActivatePanel — tên gợi ý đến sau khi mount > bản nháp nạp xong ⇒ ô tên nhận gợi ý
# hoàn nguyên: 13 passed
```
Test thứ hai chốt chiều ngược lại: *người dùng đã tự đặt tên ⇒ gợi ý đến sau KHÔNG ghi đè*.

## 4. Lỗi của chính test đã tự sửa (không phải lỗi sản phẩm — ghi lại để agent sau không lặp)

| # | Giả định sai của test | Thực tế (hợp đồng) | Sửa |
|---|---|---|---|
| T-a | `context.request.post("/bff/api/…")` dùng được | `--host-resolver-rules` chỉ áp cho network stack **của Chromium**; `request` chạy phía Node ⇒ `ENOTFOUND agentos.test` (và `/etc/hosts` CỐ Ý không có entry) | gọi API **trong trang** bằng `fetch` + cookie phiên + CSRF như app thật (`apiCall` trong spec) |
| T-b | lượt chat luôn sinh một bóng trả lời | một lượt kết thúc bằng `done` **HOẶC** `ask_user`; nhánh `ask_user` không thêm bóng (reducer bỏ lượt assistant rỗng), chỉ hiện khung "Hệ thống hỏi lại" | assert `bóng .or(khung hỏi lại)` |
| T-c | lượt đầu đã có "hiểu việc" trong bản nháp | hệ thống được quyền hỏi cho rõ trước khi ghi nhận — và thường làm vậy (3 chip trả lời nhanh) | dồn assertion "hiểu việc" sang bước đã dựng xong các bước |
| T-d | "Xem chi tiết" mở wizard ở bước 2 | `wizardResume.resumeWizardStep`: có `team_proposal`/`current_graph` ⇒ bước **3+** | assert chrome 5 bước + bước đang active ∈ {3,4,5} — vừa step-agnostic vừa **chứng minh cùng phiên** (chỉ bản nháp đã dựng mới nhảy được tới 3+) |
| T-e | chờ "ô nhập mở lại" là đủ để biết lượt xong | có thể đọc trạng thái TRƯỚC khi React vô hiệu hoá ô ⇒ "xong" giả | chờ bóng người dùng xuất hiện trước (cùng dispatch với `sending=true`), rồi mới chờ ô mở lại |

## 5. CHƯA VERIFY ĐƯỢC — và vì sao (nói rõ, không tuyên bố bừa)

### OQ-1 · [cần B quyết] O-1 "kích hoạt ⇒ quy trình xuất hiện ở Chạy quy trình" — **khoảng trống thiết kế, chưa ai làm**

Đi hết chuỗi bằng API thật thì dừng ở đây:
```
POST /bff/api/v2/setup/teams/{sid}/trial  {"mode":"sample"}  → 200
  {"overall_status":"not_ready","not_ready":true,
   "blocking":[{"code":"MISSING_SAMPLE_FOR_SOURCE",
                "message":"Tệp mẫu cho nguồn 'An Trâm' chưa sẵn sàng. Hãy tải lại tệp rồi chạy thử."}]}

POST /bff/api/teach/{sid}/activate {"worker_id":"wk_fs_recon", …} → 422 WORKFLOW_CONTRACT_INVALID
  - NEEDS_REFINEMENT      step:op_1_detect:op:op_detect_1   (bước AI mới dựng khung, chưa rõ điều kiện)
  - COLUMN_NOT_IN_SAMPLE  step:op_0_reconcile:op:op_reconcile_0
```
**Gốc:** không có chỗ nào gắn **file đã nạp ↔ nguồn dữ liệu của bản nháp**.
- Teach FE nạp file theo slot `upload_1`, `upload_2` (`lib/teachApi.ts::uploadSample`) — **trước khi** đội được dựng, nên không thể biết tên nguồn.
- Sau `build_team`, nguồn do LLM đặt tên (`"Bank Statement"`, `"Internal Ledger"`) và kỹ năng nhận file có input `<slugify(nguồn)>_upload`.
- Bộ giải của chạy thử (`services/api/_teams_trial_fixtures.py::_slot_aliases`) chỉ nhận alias `slot id` · `filename` · `intake:<nguồn>` → `slugify(nguồn)_upload`. `upload_N` **không khớp** alias nào, và module này **cố ý từ chối** gán theo thứ tự (`SampleFixtureResolutionError`: với ≥2 nguồn, lấy file đầu là cross-assign → sai số liệu âm thầm). Từ chối đó là **đúng**.
- `skill_input_columns` trong bản nháp "trông như" đã gắn đúng, nhưng đọc code (`services/runtime/ai/intake_column_provenance.py`) thì nó dùng **hợp của tất cả** header đã lấy mẫu, không phải gắn theo từng nguồn.
- Bề mặt `intake:<nguồn>` của FE v1 đã bị xoá cùng `services/ui` (TD-0407); `services/ui-v2` **không có** bề mặt nào gắn file↔nguồn (wizard bước 2 `Step2ReadData` chỉ đọc, keyed `upload_*`).

**Hai lựa chọn (B chọn, KHÔNG tự làm vì đi ngoài spec):**
1. **FE (Context grounding ở bề mặt):** sau khi dựng đội, khung "File mẫu" cho người dùng chọn *file nào là nguồn nào* rồi nạp lại theo slot `intake:<nguồn>`. Rẻ, đúng chỗ người dùng biết câu trả lời; nhưng **thêm UI ngoài spec**.
2. **Core (Context grounding ở tầng dựng):** `build_team` đặt tên `data_sources` **theo file đã nạp** thay vì để LLM bịa tên tiếng Anh — đúng §0 bất biến 2 (grounding, không "mong LLM đúng hơn"), nhưng sửa trong `services/runtime/ai/**` (ngoài ranh giới agent này, và `llm_openai_compat.py` đang bị lát khác sửa).

Hai lỗi 422 còn lại (`NEEDS_REFINEMENT`, `COLUMN_NOT_IN_SAMPLE`) là **cổng đang chạy ĐÚNG** (fail-loud, degrade-to-resolvable): người dùng sửa bằng lời hoặc bằng biểu mẫu. Chúng chỉ đóng được **sau** khi OQ-1 có lời giải, vì còn `not_ready` thì `activationReadiness` ở FE đã khoá nút từ trước.

Lane hiện tại **không giả vờ xanh** chỗ này: test 11 assert phán quyết chạy thử là một nhãn tất định **và** khi chưa đạt thì lý do phải hiện ra cho người dùng (`teach-readiness-reason` không rỗng). Khi OQ-1 xong, chỉ cần **thêm** một test kích hoạt — không phải sửa assertion nào.

### OQ-2 · [P1, ngoài ranh giới] Câu trả lời của hệ thống **rò token nội bộ của model** ra bản ghi hội thoại

```
GET /bff/api/v2/setup/teams/{sid} → chat_history[3].content:
  "<|channel>thought\n<channel|><|channel>thought\n<channel|>Em đã dựng xong đội ngũ AI để …"
```
Đã grep: **không có chỗ nào trong repo lọc marker channel/thinking** (`grep -rln "channel>thought|<|channel|harmony" --include=*.py services` → rỗng). Đúng tầng để sửa là **gateway** `services/runtime/ai/llm_openai_compat.py` (một chỗ cho mọi feature) — file đó đang có 102 dòng thay đổi của lát khác trong working tree, nên **không sửa** để tránh write-conflict; và sửa ở `routes_teams_chat.py` sẽ là vá ở consumer để che lỗi producer (§13.3.4 cấm). → đề nghị giao cho chủ của `llm_openai_compat.py`.

### OQ-3 · [P3] Phân tích nghiệp vụ trả **tiếng Anh** cho người dùng Việt
`analysis.summary` = *"Automate the daily reconciliation process between the bank statement and…"*, `data_sources[].name` = `"Bank Statement"`. Khung "Hệ thống hiểu việc của bạn" vì thế hiện tiếng Anh. Không chặn luồng nên không sửa; liên quan trực tiếp tới OQ-1 lựa chọn 2.

### Chưa exercise (nói rõ phạm vi)
- **"Sửa một THAM SỐ ở biểu mẫu ⇒ chat nhận biết"** (nửa sau của O-2 trong spec): bề mặt duy nhất có ghi bền tham số là `Step3BuildTrial` → `api.applyFix` (cụm gợi ý sửa của lane intake structured). Mở được nó cần lane intake (describe-columns → clusters) mà phiên dạy-bằng-chat chưa đi qua. Lane này verify **nửa còn lại** và phần "một phiên hai bề mặt": biểu mẫu mở trên cùng bản nháp đã dựng (bước 3+), thoát ra bản nháp được nạp lại không mất bước, và **hoàn tác một lượt chat ⇒ bản nháp trả về**. *(Lưu ý kiến trúc: ui-v2 CỐ Ý không có bề mặt sửa op-chain — ADR `adr-v2-experience-layer-no-opchain-surface`, rules §3.5 — nên "sửa từng tham số bằng form" hiện không có đường đi, không phải lỗi hồi quy.)*
- **O-3 nửa phủ định** ("người ngoài không thấy, `POST /runs` 403, Cowork không gợi ý"): thuộc agent `e2e-api`/`e2e-dev`. Lane này phủ nửa UI: màn thành viên, thêm/thu hồi, và `can_manage` do backend quyết (không có quyền ⇒ ẩn biểu mẫu).
- **O-1 "báo cáo giống hệt v2 (`v2_parity_run.py`)"**: không chạy được khi chưa qua OQ-1.

## 6. Nhiễu hạ tầng đã root-cause (KHÔNG phải lỗi sản phẩm — có bằng chứng)

Đăng nhập `finance.lead` trong `kb-auth` đỏ **3 lần** (luôn là test đầu, luôn 30s timeout, FE hiện *"Đăng nhập thất bại. Thử lại sau."*). Không retry mù — đi tìm gốc:

```
# BFF: TẤT CẢ /auth/login đều 200 (11/11) ⇒ request KHÔNG tới được BFF
/auth/login -> 200 in 47 ms … /auth/login -> 200 in 372 ms

# ingress-nginx: không CONNECT được tới pod BFF
2026/10/17 15:42:50 [error] upstream timed out (110) **while connecting to upstream**,
  request: "POST /bff/auth/login", upstream: "http://10.244.0.13:8081/auth/login"
172.18.0.1 … "POST /bff/auth/login HTTP/2.0" 504 … 5.000, 5.000, 5.000  504, 504, 504
```
⇒ đúng hiện tượng mạng pod của kindnet mà brief đã cảnh báo. Remedy đã áp:
```
kubectl --context kind-agentos delete pod -n kube-system -l app=kindnet   → kindnet-h6xf9 Running
5× POST /bff/auth/login → login=200 t=0.086s / 0.054s / 0.090s / 0.054s / 0.038s
```
Sau đó lane `teach` 17/17 và `parity` 20/20 xanh. **Không nới assertion, không thêm retry nào** để che việc này. (Góp phần: 3 agent chạy chung cụm + rollout đồng thời — trong lúc chạy thấy pod `agentos-api`/`worker` của agent khác đang Init.)

## 7. Giữ xanh — số liệu thật

```
services/ui-v2 $ npx playwright test --project=teach        → 17 passed (34.5s)
services/ui-v2 $ npx playwright test --project=parity       → 20 passed (16.7s)
services/ui-v2 $ npx vitest run                             → 46 files, 450 passed
services/ui-v2 $ npm run check:fe                           → lint (eslint src --max-warnings=0) + check:ts + check:e2e: PASS
services/ui-v2 $ npx eslint --quiet e2e/teach.spec.ts playwright.config.ts → 0

backend (PG-only, AGENTOPS_TEST_PG_URL=…:5434/agentos_test, -n 2):
  pytest services/tests/test_v2_setup_wrapper_form_forwarding.py services/tests/test_routes_teach.py
    → 11 passed in 8.32s

code health + bảo mật:
  bash scripts/lint-guardrails.sh            → PASS: No v2 identifiers in services/ + apps/
                                               PASSED WITH WARNINGS: 61 warning(s), 0 error
  bash scripts/secret-scan.sh <8 file của tôi> → BLOCK=0 WARN=0 INFO=0  CLEAN
```

Hai lỗi guardrail do CHÍNH tôi tạo ra và đã sửa trước khi báo xong (không để lại cho ai):
`routes_v2_setup_build.py` 404 LOC > budget 400 (rút gọn chú thích → 400), và 5 chỗ
`teach.spec.ts` dùng từ "agent" trong chú thích — T-20 coi đó là **định danh v2** đã
khai tử (`contracts/naming-map.json`) ⇒ đã đổi sang "lát việc" / "nhân viên số",
**không** dùng escape hatch `naming-ignore`.

**Red có sẵn — đã chứng minh trên baseline sạch, KHÔNG phải do nhánh này** (rules §10):
```
pytest services/tests -k "sample_column or infer_join or v2_setup or intake_sampling" -n 2 -q
  nhánh    : 8 failed, 28 passed, 2 skipped      (28 = 26 + 2 test mới của tôi)
  baseline : git worktree add --detach tmp/wt-head-e2eui HEAD
             8 failed, 26 passed, 2 skipped
  diff danh sách FAILED (baseline vs nhánh) → IDENTICAL — branch adds no net-new failure
```
Nguyên nhân 8 đỏ đó là **môi trường, không phải code**: `AssertionError: {"detail":{"error":"OBJECT_STORE_UNAVAILABLE"}} assert 502 == 200` — pytest chạy ngoài cụm nên không với được MinIO. Cần port-forward MinIO (hoặc chạy trong cụm) mới đo được nhóm này. Worktree đã `git worktree remove … --force`.

## 8. Dọn dẹp + nợ đề nghị ghi (`docs/techdebt/TECHDEBT.md` — file dùng chung, orchestrator áp)

Đã xoá file chẩn đoán tạm (`services/ui-v2/tmp-diag-teach.cjs`) và worktree baseline. Dữ liệu test trên cụm: nhân viên số `An Uitest *` đã `POST /workers/{id}/archive` trong `afterAll`; phiên dạy `ts_*` và file mẫu `e2e-ui-*` để lại (append-only, không ảnh hưởng agent khác).

```
| TD-XXXX | 2026-10-17 | P1 | api      | e2e-ui F-1/F-4 | Lớp bọc route trong `routes_v2_setup_build.py` gọi endpoint khác như hàm thường ⇒ field `Form` không chuyển tiếp sẽ là đối tượng `Form` (đã gây 500 cho mọi lần nạp file mẫu, và 422 ngầm cho infer-join) | Đã sửa + test hợp đồng AST `test_v2_setup_wrapper_form_forwarding.py` chặn cả lớp; soát thêm các route "composes …" khác khi chạm | Done (e2e-ui, chưa commit) |
| TD-XXXX | 2026-10-17 | P1 | runtime  | e2e-ui OQ-2    | Câu trả lời của chat rò marker nội bộ của model (`<|channel>thought…`) vào bản ghi hội thoại; repo không có chỗ nào lọc | Lọc ở gateway `services/runtime/ai/llm_openai_compat.py` (một chỗ cho mọi feature) + test đỏ-khi-gỡ | Open |
| TD-XXXX | 2026-10-17 | P1 | ui/api   | e2e-ui OQ-1    | Không có gì gắn file mẫu đã nạp ↔ nguồn dữ liệu của bản nháp ⇒ chạy thử `MISSING_SAMPLE_FOR_SOURCE`, không kích hoạt được quy trình dạy bằng chat | B chọn: (1) FE cho người dùng gán file↔nguồn rồi nạp theo slot `intake:<nguồn>`, hoặc (2) `build_team` đặt tên nguồn theo file đã nạp | Open (chặn O-1) |
| TD-XXXX | 2026-10-17 | P2 | test     | e2e-ui §7      | `pytest` ngoài cụm không với được MinIO ⇒ 8 test sample-columns/zip/envelope đỏ sẵn với `OBJECT_STORE_UNAVAILABLE` | Port-forward MinIO trong hướng dẫn test, hoặc skip có điều kiện khi object store không sẵn sàng | Open (đỏ sẵn ở HEAD) |
| TD-XXXX | 2026-10-17 | P3 | test     | e2e-ui §2      | `e2e/helpers/kb.ts::authBearer()` + comment đầu `e2e/auth.setup.ts` còn mô tả bearer trong `localStorage`, lỗi thời sau ADR-0068 (phiên là cookie HttpOnly + CSRF) | Đổi `waitForFaqPublished` sang `page.request`/fetch-trong-trang và sửa comment; lane `teach` đã không dùng helper này | Open |
| TD-XXXX | 2026-10-17 | P3 | ui       | e2e-ui OQ-3    | `analysis.summary` / `data_sources[].name` trả tiếng Anh nên khung "Hệ thống hiểu việc của bạn" hiện tiếng Anh cho người dùng Việt | Ground tên nguồn theo file đã nạp (trùng OQ-1 lựa chọn 2) hoặc buộc ngôn ngữ đầu ra của bước phân tích | Open |
```

## 9. Cách chạy lại lane này

```bash
# cụm phải sống; nếu login 504 → kubectl --context kind-agentos delete pod -n kube-system -l app=kindnet
cd services/ui-v2
PATH=$HOME/.nvm/versions/node/v20.20.2/bin:$PATH \
PLAYWRIGHT_BASE_URL=https://agentos.test:8443 \
  npx playwright test --project=teach                 # 17 test, ~35s (model thật)
#   --grep "O-7"  → chỉ đường dẫn/điều hướng (nhanh, không dùng LLM)
#   --grep "O-1"  → chuỗi dạy việc + O-2 (một phiên nối tiếp, dùng LLM thật)
#   --grep "O-3"  → thành viên nhân viên số (tự tạo + tự archive nhân viên số test)
```
Lane **không** nằm trong `npm test`: nó cần cụm sống (đúng quy ước của lane `kb`/`parity`).
