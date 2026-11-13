# v3-stage3-unblock — T-12 phần CLIENT (O-7) DONE

> Spec: `docs/specs/v3-stage3-unblock.html` §Design O-7, §Tasks T-12 · B duyệt, **câu 6 = B** (đổi API `/teach/*` làm luôn)
> Lát song song: **T-12-backend** (`services/api/**`, `services/runtime/**`, `services/tests/**`, `contracts/**`) — lát này KHÔNG chạm các cây đó
> Chưa go-live ⇒ đổi **thẳng**, **không alias** (rules §13.1) · Không commit · không push · không deploy

---

## 1. Hợp đồng client phát ra sau lát này (thứ backend phải phục vụ)

Đây là **toàn bộ** đường dạy việc mà client gọi sau khi đổi — lấy bằng grep trên code đã sửa, không phải từ trí nhớ. T-12-backend đối chiếu đúng danh sách này.

### 1.1 `services/ui-v2` — typed client (`lib/api.ts` + `lib/teachApi.ts`)

| Đường mới | Cũ |
|---|---|
| `GET /v2/setup/teach?{page,page_size}` | `…/teams?…` |
| `GET · PATCH · DELETE /v2/setup/teach/{id}` | `…/teams/{id}` |
| `PATCH /v2/setup/teach/{id}/setup-state` | idem |
| `POST · GET /v2/setup/teach/{id}/intake` | idem |
| `POST /v2/setup/teach/{id}/intake/sample-columns` | idem |
| `POST /v2/setup/teach/{id}/intake/infer-join` | idem |
| `POST /v2/setup/teach/{id}/intake/dry-run` | idem |
| `POST /v2/setup/teach/{id}/intake/confirm` | idem |
| `POST /v2/setup/teach/{id}/propose` | idem |
| `POST /v2/setup/teach/{id}/derive` | idem |
| `POST /v2/setup/teach/{id}/describe-columns` | idem |
| `POST /v2/setup/teach/{id}/build-from-columns` | idem |
| `POST /v2/setup/teach/{id}/apply-fix` | idem |
| `POST · GET /v2/setup/teach/{id}/full-validate` | idem |
| `POST /v2/setup/teach/{id}/trial` | idem |
| `POST /v2/setup/teach/{id}/validate` | idem |
| `POST /v2/setup/teach/{id}/activate` | idem — **xem §4** |
| `POST /v2/setup/teach/{id}/refine` | idem |
| `POST /v2/setup/teach/from-requirement` | idem |
| `POST /v2/setup/teach/{sid}/recordings/{rid}/columns?{source_key}` | idem |
| `GET · POST /v2/setup/teach/{sid}/recordings/{rid}/params` | idem |
| `POST /teach/{id}/chat` (SSE) | `POST /teams/{id}/chat` |
| `POST /teach/{id}/chat/undo` | `POST /teams/{id}/chat/undo` |
| `POST /teach/{id}/activate` | **không đổi** (đã đúng trước lát này) |

### 1.2 `apps/cowork` — host Tauri

Mọi đường dựng từ **một** constant `teach::TEACH_PREFIX` (module đã được viết sẵn cho đúng lần đổi này):

`POST /teach/from-requirement` · `POST /teach/{sid}/chat` · `POST /teach/{sid}/chat/undo` · `POST /teach/{sid}/activate`

### 1.3 `scripts/e2e` — script E2E qua ingress

`POST /api/teach/from-requirement` · `GET /api/teach/{sid}` · `POST /api/teach/{sid}/intake[/sample-columns|/confirm|/dry-run]` · `POST /api/teach/{sid}/propose` · `POST /api/teach/{sid}/directive[/approve]` · `POST /api/teach/{sid}/trial` · `POST /api/teach/{sid}/validate` · `POST /api/teach/{sid}/activate`

---

## 2. BFF — KHÔNG có allowlist path, nên KHÔNG phải sửa (đã đọc code, không suy đoán)

`services/bff/src/proxy.ts` là proxy **catch-all** `scope.all('/api/*')` (`:192`) + **denylist** 3 phần tử, không phải allowlist:

```ts
export const DENIED_CORE_PATHS: ReadonlySet<string> = new Set([
  '/auth/login', '/auth/refresh', '/metrics',   // proxy.ts:66-70
]);
```

Không có `/teams` / `/teach` trong đó, và parser là "đi qua" (`removeAllContentTypeParsers` + forward nguyên văn, `:184-189`), nên đổi tên đường đi qua BFF **trong suốt**. **0 dòng BFF bị sửa trong lát này.** (Test `services/bff/test/refresh.test.ts:524` vốn đã dùng `/api/teach/anything` làm path mẫu — không phải sửa.)

Hệ quả cho T-12-backend: không cần phối hợp gì ở tầng BFF; cửa duy nhất cần đúng là route trên core.

---

## 3. Những chỗ `/teams` CỐ Ý giữ (exit-gate grep còn lại — liệt kê từng dòng + lý do)

Lệnh gate:

```bash
grep -rnE "['\"\`]/(v2/setup/)?teams" services/ui-v2/src services/ui-v2/e2e \
  services/bff/src apps/cowork/src apps/cowork-extension/src scripts/e2e
```

| File:dòng | Nội dung | Lý do giữ |
|---|---|---|
| `services/ui-v2/src/App.tsx:81` | `<Route path="/teams" … Navigate to="/workflows/new">` | **Route FE (trang), không phải API.** Chỉ thị của B: giữ nguyên redirect để link/bookmark cũ của người dùng không chết |
| `App.tsx:82` | `/teams/new` → `/workflows/new` | idem |
| `App.tsx:83` | `/teams/workflows/:workflowId` → `/workflows/{id}/detail` | idem (giữ mã trên URL) |
| `App.tsx:84` | `/teams/:sessionId` → `/workflows/new/{id}` | idem (giữ mã phiên) |
| `App.tsx:42` | comment giải thích `LegacyRedirect` | chú thích của 4 dòng trên |
| `services/ui-v2/src/lib/teachApi.ts:18` | `… không giữ alias /teams/* (rules §13.1)` | **comment lịch sử**: nói rõ cái gì đã đổi và vì sao không alias |
| `services/ui-v2/src/lib/api.ts:333` | comment cảnh báo ở `api.activate` | **§4** — nêu cửa cũ đã bỏ |
| `services/ui-v2/src/lib/teachApi.ts:414` | comment ở `teachApi.activate` | idem |
| `services/ui-v2/src/lib/teachApi.stream.test.ts:54` | comment "ĐỎ nếu ai đó mang `/teams/*` trở lại" | chú thích cho assertion ghim đường mới |
| `services/ui-v2/src/pages/KbChat.tsx:5` | "cùng pattern với `/teams/:sessionId`" | nói về **pattern route trang** (mã phiên trên URL), và route đó vẫn tồn tại (redirect) |
| `services/ui-v2/src/pages/ActivatedWorkflowDetail.nav.test.tsx:4` | "O-7 đổi `/teams/workflows/:id` → …" | lịch sử đổi **route trang** |
| `services/ui-v2/e2e/teach.spec.ts:124,140,148,149` | test redirect `/teams`, `/teams/new`, `/teams/:sessionId` | **test cho chính 4 route redirect ở trên** — bỏ đi là mất lưới chặn |
| `apps/cowork/src-tauri/src/teach.rs:18,27,141,363` | doc + comment test nêu `/teams/* → /teach/*` | lịch sử đổi tên; dòng 363 là lý do test "một cửa kích hoạt" |
| `apps/cowork/src-tauri/src/ipc_teach.rs:192` | "retired `POST /teams/{id}/activate`" | nêu cửa đã bỏ |
| `scripts/e2e/teach_byot_scenarios.py:613,615,622,627,629,631` | comment + đọc `App.tsx` + chuỗi báo cáo | kiểm "đường `/teams` còn lại trong portal đều là redirect" |
| `scripts/e2e/teach_byot_scenarios.py:618` | `api("POST", "/teams/<id>/chat", …)` | **CỐ Ý gọi đường đã bỏ để khẳng định nó 404** (assertion âm, xem §5) |
| `scripts/e2e/bank_statement_reconciliation_e2e.py:324` | comment ⚠️ cửa activate | **§4** |

**Không còn lời gọi API nào trên `/teams`** ngoài một assertion âm có chủ đích.

### 3.1 `teams` KHÔNG phải đường dẫn — giữ nguyên, không đụng

- **Kênh thông báo Microsoft Teams**: `lib/adminApi.ts:199,235` (`teams: boolean`, nhãn `teams.publish_gate`), `pages/Settings.tsx:7,51,53`, `Settings.test.tsx` — là **field hợp đồng + cờ tính năng**, không phải path.
- **Design token** `--color-tab-teams` / `bg-tab-teams-bg` / `text-tab-teams`: `src/styles.css:52,53,98,99`, `WorkerCard.tsx:31`, `TemplateCard.tsx:22`, `Overview.tsx:8`, `TemplatesRun.tsx:70` — tên **token màu**, không phải path. Đổi tên token là việc khác (ngoài T-12, cần đi cùng ratchet token TD-0410).
- `apps/cowork-extension/src/**`: **0** chỗ nhắc `/teams` — không sửa gì.
- `scripts/golden2-leave.sh`: **0** chỗ nhắc `teams`/`teach` (đã grep case-insensitive) — không sửa gì.

---

## 4. ⚠️ CẦN B / T-12-backend QUYẾT — cửa `activate` không có `worker_id` (KHÔNG bịa mã)

Theo bảng ánh xạ, `POST /teams/{id}/activate` **BỊ BỎ** và `POST /teach/{id}/activate` (bắt buộc `worker_id`, ADR-0058) là cửa duy nhất. Lát này tìm được **2 client gọi cửa activate mà KHÔNG gửi `worker_id`**. Theo chỉ thị, **không bịa `worker_id`** — ghi lại ở đây:

### (a) Portal — biểu mẫu dự phòng `WizardFlow` bước 5 — **còn sống, người dùng tới được** · 🔴 **ĐÃ XÁC MINH trên code sau khi T-12-backend landed**

```
services/ui-v2/src/pages/TeachWorkflow.tsx:49   <WizardFlow …>        ← "Xem chi tiết" (O-2)
  └─ services/ui-v2/src/components/wizard/WizardFlow.tsx:125
       api.activate(sessionId, { workflow_name, schedule, schedule_mode })   ← KHÔNG có worker_id
            └─ services/ui-v2/src/lib/api.ts:338  POST /v2/setup/teach/{id}/activate
                 └─ services/api/routes_v2_setup_build.py:383  v2_activate(body: ActivateBody)
                      └─ :388,395  from .routes_teams_activate import activate  →  await activate(...)
```

- Đây **không** phải code chết: `TeamCreate.tsx` đã bỏ hai nhánh wizard chết (T-6/T-7), nhưng `TeachWorkflowPage` vẫn mount `WizardFlow` làm biểu mẫu dự phòng, và e2e `teach.spec.ts:348` đi qua đúng đường đó.
- **Bằng chứng đọc code sau khi T-12-backend landed (2026-10-18):**
  - `routes_teach.py:56,92` — cửa đúng: `worker_id: str = Field(..., min_length=1, max_length=64)` + `require_worker_id(...)` ⇒ **bắt buộc**.
  - `routes_teams_activate.py:49,54` — router nay **chỉ còn** `POST /teach/{session_id}/validate`; decorator của `activate` **đã bị bỏ**, kèm comment `:80-82` nói rõ lý do: *"registering it on this router would re-open an owner-less door"*. Hàm `activate` **không bao giờ** set `worker_id` (grep `worker_id` trong file ⇒ chỉ có trong comment).
  - `routes_v2_setup_build.py:395` — **vẫn gọi trực tiếp** `routes_teams_activate.activate(...)`, với `ActivateBody` (`routes_teams_activate.py:89-97`: `schedule`, `department_scope`, `notify_on`, `supervisor`, `workflow_name`, `schedule_mode`) — **không có `worker_id`**.
- ⇒ **Cửa vô chủ CHƯA đóng hẳn.** Nó không còn ở `POST /teach/{id}/activate`, nhưng **vẫn tới được** qua facade `POST /v2/setup/teach/{id}/activate` — chính đường mà Portal `WizardFlow` gọi. §Design O-7 ("chỉ còn MỘT cửa kích hoạt") và ADR-0058 **chưa thoả** cho tới khi xử lý.
- **Severity: P1** (có thể P0 nếu B coi "published ∧ `worker_id IS NULL`" là data-integrity): cổng `o7c` của `teach_byot_scenarios.py` (`SELECT id FROM workflows WHERE status='published' AND worker_id IS NULL`) sẽ đỏ nếu một người dùng kích hoạt qua biểu mẫu dự phòng.
- **Không lát nào sở hữu một mình** ⇒ escalate: lát client không thể thêm bộ chọn chủ vào `WizardFlow` (đổi UI, ngoài scope T-12 — rules §13.1.6), lát backend đã bỏ route trần nhưng facade vẫn uỷ quyền cho helper vô chủ.
- Lát này đã: giữ nguyên hành vi + **đánh dấu rõ** tại `lib/api.ts:332-337` (comment ⚠️ trỏ về mục này). Hai lựa chọn đề nghị (B chọn): **(A)** `WizardFlow` bước 4/5 thêm bộ chọn chủ (dùng lại `TeachActivatePanel` / `teach.owners`) rồi gọi `teachApi.activate` ⇒ thật sự một cửa; **(B)** facade bắt buộc `worker_id` ở backend ⇒ `WizardFlow` buộc phải có bộ chọn (fail-loud, nhưng chặn người dùng giữa luồng tới khi (A) xong).

### (b) `scripts/e2e/bank_statement_reconciliation_e2e.py:324` — script v2-era

```python
r = api("POST", f"/api/teach/{sid}/activate", json={})     # ← không có worker_id
```

- Đã đổi path sang `/api/teach/…` theo hợp đồng, **cố ý không thêm `worker_id`**: script này không có mô hình "nhân viên số chủ" và không có mã worker thật nào để gửi.
- ⇒ Phase "kích hoạt đội (publish)" sẽ **báo đỏ với lý do thật từ server** (fail-loud) thay vì pass giả. Comment tại chỗ trỏ về mục này.
- Xử lý dứt điểm cần B quyết: cấp một worker thật trong script, hay cho nghỉ script v2-era này. Lưu ý thêm: `--base-url` mặc định của script vẫn là `http://agentops.test` (**cụm v2**), nên nó vốn đã không phải lane v3 — không sửa trong lát này (ngoài scope).

---

## 5. Bước O-5 thêm vào lane Playwright

`services/ui-v2/e2e/teach.spec.ts:236` — test mới `O-5 · F5 ⇒ 2 thẻ file mẫu còn nguyên với đúng tên cột thật`, đặt **ngay sau** bước nạp file (`:201`) và **trước** bước dựng các bước (`:259`), trong cùng `describe.serial` (một phiên liên tục, INV-1).

Nội dung: `page.reload()` ⇒ còn đúng mã phiên trên URL ⇒ **đúng 2** thẻ `<article>` (không nhân đôi — hydrate merge theo slot) ⇒ mỗi thẻ có `N cột` + **từng tên cột thật** là `columnheader`.

**KHÔNG assert ô dữ liệu `TX-1001` sau reload** — theo `docs/_handoff/v3-stage3-unblock-T-6-7-done.md` §2, hợp đồng `uploaded_samples` **cố ý không mang `rows`**; sau F5 thẻ chỉ còn danh tính hiển thị (slot · tên file · cột). Đã đọc `TeachFileDrop.tsx` xác nhận: `columns.length > 0` là điều kiện vẽ `<th scope="col">`, độc lập với `rows` ⇒ assertion trên là thứ UI thật có.

Đổi thêm trong `teach_byot_scenarios.py` (lane API) — check `o7d` nay khẳng định **mạnh hơn**: ngoài "portal chỉ còn redirect", thêm `POST /api/teams/<id>/chat ⇒ 404` (đúng cổng spec §Verification O-7 ghi: `/api/teams/x` qua ingress ⇒ 404). Note cũ "API vẫn giữ router /teams/*" đã **sai sau T-12** nên được viết lại.

---

## 6. File đã đổi (14 file, đều trong FILES TO WRITE)

| File | Nội dung |
|---|---|
| `services/ui-v2/src/lib/api.ts` | **26** path `/v2/setup/teams` → `/v2/setup/teach`; + comment ⚠️ ở `activate` (§4a) |
| `services/ui-v2/src/lib/teachApi.ts` | `/teams/{id}/chat` → `/teach/…`; `/teams/{id}/chat/undo` → `/teach/…`; doc module + doc `activate` + doc `/v2/setup/teach/{id}` + doc trial |
| `services/ui-v2/src/lib/teachApi.stream.test.ts` | assertion ghim `"/teach/tsess_1/chat"` (trước: `/teams/…`) + lý do đỏ-khi-gỡ |
| `services/ui-v2/src/lib/setupTypes.ts` | doc path `derive` |
| `services/ui-v2/src/components/teach/teachReducer.ts` | doc path nguồn sự thật `GET /v2/setup/teach/{id}` |
| `services/ui-v2/src/components/teach/useTeachSession.test.tsx` | doc path như trên |
| `services/ui-v2/e2e/teach.spec.ts` | **+ test O-5** (§5) |
| `apps/cowork/src-tauri/src/teach.rs` | `TEACH_PREFIX: "teams"` → **`"teach"`** (một dòng, đúng thiết kế module); **gộp `ACTIVATE_PREFIX` vào `TEACH_PREFIX`** (hai constant nay cùng giá trị ⇒ giữ hai cái là mở đường drift, rules §13.1.3); doc module + doc `activate_segments` + doc empty-session; **2 test** viết lại |
| `apps/cowork/src-tauri/src/ipc_teach.rs` | doc `teach_activate`: `/teams/…` đã bỏ, đây là cửa duy nhất |
| `apps/cowork/src/ui/TeachPanel.tsx` | doc path `from-requirement` + `chat` |
| `scripts/e2e/overtime_hours_e2e.py` | **8** path `/api/teams/` → `/api/teach/` |
| `scripts/e2e/comprehensive_reconciliation_e2e.py` | **5** path |
| `scripts/e2e/bank_statement_reconciliation_e2e.py` | **9** path + comment ⚠️ activate (§4b) |
| `scripts/e2e/teach_byot_scenarios.py` | check `o7d` khẳng định mạnh hơn + note viết lại (§5) |

**KHÔNG sửa:** `services/api/**` · `services/runtime/**` · `services/tests/**` · `contracts/**` (T-12-backend) · `services/bff/**` (§2 — không cần) · `apps/cowork-extension/**` (0 chỗ) · `scripts/golden2-leave.sh` (0 chỗ) · `App.tsx` (route redirect giữ nguyên) · `docs/techdebt/TECHDEBT.md` (ngoài FILES TO WRITE — xem §8).

### 6.1 Tên **file nguồn backend** trong comment — cố ý KHÔNG đoán

Còn vài comment client trỏ tới file backend theo tên cũ: `teach.rs:9` (`routes_teams_chat.py`, `routes_teams.py`), `teach.rs:417` (`routes_teams_activate.py`), `apps/cowork/src/teach.ts:7`, `services/ui-v2/src/lib/teachApi.ts:5,39` (`routes_teams_chat.py`, `teams_draft_read_helpers.py`), `components/teach/teachDraftModel.ts:161` (`routes_teams_trial`).

Đây là **tên file nguồn**, không phải path API, và việc có đổi tên file hay không thuộc **T-12-backend**. Bịa một tên file chưa tồn tại là vi phạm rules §13.1.5 ⇒ giữ nguyên. **Đề nghị T-12-backend:** nếu lát đó rename `routes_teams*.py` → `routes_teach*.py`, quét luôn 6 chỗ trên (grep `routes_teams\|teams_draft_read_helpers`) trong cùng MR.

---

## 7. Exit gate — số liệu THẬT trong phiên này

```
# 1) Exit-gate grep — chỉ còn route FE redirect + comment lịch sử + 1 assertion âm (§3)
grep -rnE "['\"`]/(v2/setup/)?teams" services/ui-v2/src services/ui-v2/e2e \
  services/bff/src apps/cowork/src apps/cowork-extension/src scripts/e2e
⇒ 16 dòng: 4 route redirect FE + 11 comment/test-name lịch sử + 1 assertion ÂM có chủ đích
  (teach_byot_scenarios.py:618 gọi /teams/<id>/chat để khẳng định nó 404).
  0 lời gọi API THẬT nào còn trên /teams — từng dòng có lý do ở §3.

# 2) services/ui-v2
npm run check:fe      ⇒ eslint src --max-warnings=0 ✓ · tsc --noEmit ✓ · tsc -p tsconfig.e2e.json ✓
npx vitest run        ⇒ Test Files 54 passed (54) · Tests 495 passed (495)
npx playwright test --project=teach --list
                      ⇒ Total: 19 tests; test O-5 mới ở teach.spec.ts:236 (đúng vị trí giữa :201 và :259)

# 3) services/bff  (check = check:ts && lint && test)
npm run check         ⇒ tsc ✓ · eslint ✓ · Test Files 9 passed (9) · Tests 136 passed (136)

# 4) apps/cowork (webview)
npx vitest run        ⇒ Test Files 9 passed (9) · Tests 83 passed (83)
npm run typecheck     ⇒ tsc --noEmit ✓ · tsc -p tsconfig.e2e.json ✓

# 5) apps/cowork-extension
npx vitest run        ⇒ Test Files 5 passed (5) · Tests 89 passed (89)
npx tsc --noEmit -p . ⇒ ✓

# 6) apps/cowork/src-tauri (Rust — có chạm)
cargo fmt --check                            ⇒ ✓
cargo clippy --all-targets -- -D warnings    ⇒ ✓ (0 warning)
cargo test                                   ⇒ 256 passed · 18 passed · 6 passed · 0 failed
   teach::tests::every_path_is_built_from_the_one_prefix        ... ok   (ghim ["teach", …])
   teach::tests::activation_goes_to_the_one_owner_mandatory_door ... ok

# 7) scripts/e2e
py_compile (4 file)   ⇒ OK
ruff check (4 file)   ⇒ 1 × F401 `pandas` imported but unused
                         — comprehensive_reconciliation_e2e.py:227 — xem §8

# 8) Budget kích thước (rules §6.2; `*/e2e/*` + `*.spec.ts` ⇒ 800)
api.ts 416/500 · teachApi.ts 435/500 · teach.spec.ts 553/800
teach_byot_scenarios.py 632/800 · bank_statement_…py 360/800      ⇒ trong hạn, 0 file trong baseline

# 9) BOUNDARY DIFF (§8.5) — client ↔ core, hai phía CÙNG LÚC
#    T-12-backend landed trong lúc lát này chạy (đã kiểm: 0 decorator `/teams` còn
#    lại ở routes_v2_setup*, 27 decorator `/teach`; mọi APIRouter dạy việc prefix
#    `/teach`), nên so khớp được THẬT chứ không phải trên giấy. Script resolve cả
#    include_router lồng (read_router / dry_run_router không có prefix riêng, được
#    include vào router prefix `/teach` ở routes_intake.py:66,68).
client paths checked : 40
backend teach routes : 62
MISSING on backend   : 0        ⇒ ALL CLIENT PATHS RESOLVE ✓

#    Không có collision: routes_teams_activate.py nay chỉ đăng ký
#    POST /teach/{id}/validate (decorator của `activate` đã bỏ), còn
#    POST /teach/{id}/activate duy nhất đến từ routes_teach.py:82.
```

**Chưa chạy (nêu rõ, không khẳng định):** lane Playwright `teach` chạy THẬT cần cụm kind đã deploy + model thật + đăng nhập Keycloak, và yêu cầu của lát này là **không deploy** ⇒ chỉ verify được bằng `--list` + `tsc -p tsconfig.e2e.json`. Theo spec, E2E đã **dời sang Stage 4** — chạy ở đó, **sau khi** T-12-backend landed (trước đó `o7d` và mọi lời gọi `/teach/*` tất nhiên còn đỏ vì core chưa đổi tên).

---

## 8. Nợ ghi nhận (không tự sửa — ngoài scope, và `TECHDEBT.md` ngoài FILES TO WRITE)

| Hạng | Nội dung | Bằng chứng |
|---|---|---|
| P3 | `scripts/e2e/comprehensive_reconciliation_e2e.py:227` — `import pandas as pd` không dùng (F401) | **Đỏ sẵn trước lát này**: `git show HEAD:…` ra `/tmp` rồi `ruff check` ⇒ **cùng F401, cùng file:dòng 227**. Branch này **không thêm net-new ruff failure** |
| P2 | `scripts/e2e/bank_statement_reconciliation_e2e.py` — `--base-url` mặc định `http://agentops.test` (**cụm v2**), trong khi repo là v3 (`agentos.test:8443`) | đọc code `main()`; ngoài scope O-7 |
| P1 | Cửa activate thứ hai không có `worker_id` (§4a) | `WizardFlow.tsx:125` → `api.ts:338`; cần B quyết |

Orchestrator ghi 3 dòng này vào `docs/techdebt/TECHDEBT.md` (lát này không được sửa file đó).

---

## 9. Checklist §13.4 (drift)

1. `git diff --stat` giới hạn ở **14 file** đúng danh sách §6, tất cả nằm trong FILES TO WRITE. Các file khác đang đổi trong working tree (`supervisor.rs`, `edge.rs`, `jobs.rs`, `enforcer.rs`, `runtime.rs`, `lib.rs`, `device_e2e*.py`, `services/bff/src/*`, `TeachFileDrop.tsx`, `teachReducer.test.ts`, `useTeachSession.ts`, `TeamCreate*.tsx`) là **của lát khác** (O-8 / T-8 / T-6-7) — lát này không chạm.
2. Không thêm cờ / tham số / endpoint / trang / tab nào ngoài spec. Thay đổi duy nhất không-phải-rename là **gộp `ACTIVATE_PREFIX` vào `TEACH_PREFIX`** (§6) — nằm trong bán kính của chính lần đổi tên, và là điều kiện để "một cửa kích hoạt" không drift.
3. Hợp đồng biên: **client ↔ core** (§1, liệt kê đủ) · **client ↔ BFF** (§2, trong suốt — đã đọc proxy) · **FE ↔ generated contracts** (đã kiểm: `contracts/generated/ts/openapi.ts` có **0** chỗ `teams`, và không client nào lấy path dạy việc từ đó ⇒ import giữ nguyên, đúng chỉ thị). Trace một giá trị xuyên biên cần core đã rename ⇒ **Stage 4**.
4. Không nới/skip/nuốt test nào để cho xanh: 2 test Rust và 1 assertion vitest được **viết lại để ghim đường MỚI** (vẫn đỏ-khi-gỡ), `o7d` được làm **mạnh hơn** chứ không yếu đi.
