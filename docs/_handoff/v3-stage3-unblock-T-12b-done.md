# v3-stage3-unblock — T-12b (đóng P1 "cửa kích hoạt vô chủ") — DONE

> Spec: `docs/specs/v3-stage3-unblock.html` §Design **O-7** ("chỉ còn MỘT cửa kích hoạt", B duyệt) · ADR-0058
> Nguồn P1: `docs/_handoff/v3-stage3-unblock-T-12-clients-done.md` §4(a)+(b) · `…-T-12-backend-done.md` §4 + §9 mục 1
> Ngày: 2026-10-18 · **KHÔNG commit / KHÔNG push / KHÔNG deploy** (đúng yêu cầu)

---

## 1. Lỗ đã bịt (một câu)

Trước lát này, biểu mẫu dự phòng (`WizardFlow` bước 4/5, mở từ màn **Dạy việc**) kích hoạt qua
`POST /v2/setup/teach/{id}/activate` → `routes_v2_setup_build.v2_activate` → **gọi thẳng**
`routes_teams_activate.activate` — hàm không bao giờ ghi `workflows.worker_id`. Một người dùng
thật vì thế **vẫn xuất bản được quy trình vô chủ** (`status='published'` ∧ `worker_id IS NULL`),
trái O-7 và luật ADR-0058, làm O-3 (quyền chạy) / O-4 (duyệt theo người được giao) không có gì để
đọc và làm cổng `o7c` của `scripts/e2e/teach_byot_scenarios.py` đỏ.

Nay cửa đó **đi qua CHÍNH cửa Dạy việc** (`routes_teach.activate_taught_workflow`), nên chỉ còn
**một** đường xuất bản và nó bắt buộc có chủ — ở **cả hai** phía (backend 422, FE nút khoá).

**Thành phần harness (§0):** Governance (gộp về cửa có chủ) + Validation (422 fail-loud ở biên).
Không có logic nghiệp vụ mới: dùng lại động từ gán chủ duy nhất `services/api/_workflow_owner.py`.

---

## 2. Backend — `v2_activate` nay là lớp bọc của cửa Dạy việc

`services/api/routes_v2_setup_build.py`

| | Trước | Sau |
|---|---|---|
| Thân request | `ActivateBody` (**không** có `worker_id`) | **`TeachActivateBody`** (= `ActivateBody` + `worker_id` bắt buộc, `min_length=1`) — dùng lại schema của cửa Dạy việc, không mint khuôn thứ hai |
| Gọi tới | `routes_teams_activate.activate` (không chủ) | **`routes_teach.activate_taught_workflow`** (require → assert → activate → bind → audit) |
| Replay (phiên đã kích hoạt) | trả `activation` cũ, **nuốt** mọi `worker_id` gửi lên | short-circuit (không xuất bản quy trình thứ hai) **nhưng vẫn gắn chủ** qua `_workflow_owner.assign_workflow_owner` |
| Presentation snapshot của v2 | `save_snapshot(...)` | **giữ nguyên** `save_snapshot(...)` |

Vì sao **không** copy `require_worker_id`/`assert_worker_assignable`/`bind_workflow_owner` vào
facade (phương án B của chỉ thị): sẽ thành **hai** hiện thực của "quy trình published phải có chủ"
(kèm cả nhánh revert-về-draft + audit), đúng kiểu đường thứ hai mà rules §13.1.3 cấm. Facade giữ
đúng phần riêng của nó (lịch tháng + snapshot).

Nhánh replay dùng `assign_workflow_owner` — **surface đã có sẵn** trong `_workflow_owner.py` dành
đúng cho "bề mặt đã có `workflow_id` trong tay" ⇒ **KHÔNG phải thêm surface nào**, `_workflow_owner.py`
không bị sửa một dòng.

### 2.1 Vì sao replay vẫn gắn chủ (quyết định tự chọn, §0 invariant 4)

`activate_flow.activate_workflow` **INSERT một dòng mới mỗi lần gọi**, nên bỏ short-circuit sẽ sinh
quy trình trùng; giữ short-circuit mà bỏ qua `worker_id` thì người dùng chọn chủ A và hệ thống
**im lặng không làm gì** — silent-wrong. Nên nhánh replay chạy đủ require → assert → bind (một
nhịp, qua đúng động từ dùng chung): chọn lại chủ = giao lại việc, và nhân viên số của tenant khác
vẫn bị 422. Soft-delete (`DELETE /workflows/{id}` → `archive_workflow`) giữ nguyên dòng nên
`bind_workflow_owner` vẫn trúng đúng 1 dòng.

### 2.2 Ngân sách LOC — `routes_v2_setup_build.py` đang **đúng trần** 400 (rules §6.2)

File ở sẵn 400/400 (budget `routes_*.py` = 400, **không** có trong `scripts/.code-health-size-baseline.tsv`),
nên §6.2 cấm phình thêm một dòng. Chỗ lấy lại chỗ: block comment đầu mục **B1** (12 dòng) đã
**drift thành bản sao thứ hai** của docstring `v2_derive_intake` ngay bên dưới (auth mirror · D↔E
cách B · engine owns business logic · no `/api/` prefix) ⇒ gộp còn 3 dòng, **giữ lại 2 fact duy nhất
nó có** ("ONLY HTTP surface cho E3" + "Contract-1 là pure data ⇒ R-4 vacuous"). Không mất thông
tin; file ra đúng **400/400**.

> Đây là sửa duy nhất ngoài bán kính `v2_activate` trong file, và là điều kiện để không vi phạm
> guardrail. Nếu reviewer muốn thay bằng "tách file" thì phải mở thêm file mới — ngoài FILES TO WRITE của lát này.

---

## 3. FE — bước 4 của biểu mẫu dự phòng có bộ chọn chủ, dùng LẠI của Dạy việc

| File | Việc |
|---|---|
| `components/teach/TeachActivatePanel.tsx` | **Tách** khối chọn chủ thành `TeachOwnerPicker` (export cùng file, y như `WizardShell` export `WizardNav`) + `TeachActivatePanel` tiêu thụ chính nó ⇒ **một** bề mặt chọn chủ cho cả hai màn (rules §3.5). `idPrefix` để hai bề mặt không trùng `id`/`name` radio. **0 đổi hành vi** cho trang Dạy việc (test cũ của nó xanh nguyên) |
| `components/wizard/steps/Step4ReviewSchedule.tsx` | Thêm `TeachOwnerPicker` + `blockedReason`: chưa đặt tên / **chưa chọn chủ** / chưa có bản dựng ⇒ nút `✓ Kích hoạt nhân viên số →` **khoá** + hiện đúng lý do (`data-testid="wizard-activate-blocked"`), copy **giống Dạy việc** |
| `components/wizard/WizardFlow.tsx` | Sở hữu `workerId` (một writer, bước 4 chỉ nhận value+setter ⇒ không state song song, §3.4 INV-1) + nạp ứng viên + gửi `worker_id` qua typed client |
| `components/wizard/ownerCandidates.ts` (mới) | `useOwnerCandidates()` — **cùng `queryKey`/`queryFn`/câu lỗi** với bản riêng trong `teach/useTeachSession.ts` ⇒ TanStack dùng **chung một cache** (mở biểu mẫu từ màn Dạy việc không gọi lại `/workers`) |
| `lib/api.ts` | `activate(id, body: ActivateRequest)` — `worker_id` **không optional** ⇒ quên là **lỗi biên dịch**, không phải 422 lúc chạy. Comment ⚠️ "cửa này không gửi worker_id" (T-12 §4a) được **thay bằng** mô tả trạng thái mới |

**Không dựng component mới** cho việc chọn chủ, **không** thêm trang/tab/cờ nào. `pages/TeachWorkflow.tsx`
và `components/teach/useTeachSession.ts` **không bị sửa** (ngoài FILES TO WRITE) — nên props của
`WizardFlow` giữ nguyên và wizard tự nạp danh sách.

`workerId` **không** ghi vào `form_draft`: cửa Dạy việc cũng không nhớ lựa chọn này, hai bề mặt
giống nhau là có chủ ý (ghi vào sẽ là đổi hợp đồng `form_draft`, ngoài scope).

---

## 4. `scripts/e2e/bank_statement_reconciliation_e2e.py` — worker_id THẬT, không bịa

Trước: `api("POST", f"/api/teach/{sid}/activate", json={})` (và `{}` vốn **đã** 422 vì
`workflow_name`/`schedule` là bắt buộc của chính cửa đó — phase này đỏ từ trước T-12).

Sau: helper `pick_activation_owner(api, body)` → `GET /api/workers?status=active&limit=5` lấy một
nhân viên số **đang làm việc** mà người đăng nhập nhìn thấy (`/workers` đã khoanh theo chuỗi của
họ); chuỗi trống thì `POST /api/workers` tạo một cái thật (để `visibility` mặc định `personal` ⇒
không cần quyền `workers.publish`, mà người tạo vẫn thấy nên `assert_worker_assignable` gán được).
Mã rỗng là **kết quả thật** ("chuỗi này không có ai để giao") và cửa kích hoạt 422 với đúng lý do
đó — không che bằng mã tự nghĩ.

Body nay đủ: `{worker_id, workflow_name: team_name, schedule_mode: "manual"}` (`manual` để CI không
cần Temporal). Thêm 2 phase: *"có nhân viên số phụ trách để giao quy trình"* và *"quy trình vừa
xuất bản có chủ"* (`data.worker_id == worker_id`).

---

## 5. Contracts — KHÔNG đụng (đã kiểm, không suy đoán)

Endpoint này **không có trong OpenAPI**: parse `contracts/openapi/agentos-core.yaml` ⇒ **48 path, 0**
path nào chứa `teach`/`setup`/`activate` (chỉ có một *mô tả schema* `WorkflowUpdate.worker_id` nhắc
tên cửa `/teach/{id}/activate`). ⇒ lát này **không sửa contract source** nào.

⚠️ **Side effect cần orchestrator biết:** để chứng minh idempotency tôi chạy `make contracts-gen`;
nó đã **regenerate** `contracts/generated/**` theo các **contract source đang sửa dở của lát KHÁC**
(`contracts/openapi/agentos-core.yaml` ← `WorkflowUpdate.worker_id` của T-4/O-3;
`contracts/schemas/{policy-pack,edge-frame}.schema.json` ← lát device/edge). Nội dung generated nay
= "sinh từ source hiện tại" (đúng thứ mà lát đó cần khi commit). Bằng chứng idempotent: chạy lần 2
⇒ `shasum -c` **OK cả 5 file**. `make contracts-check` **FAIL** vì nó regenerate rồi `git diff` so
với **HEAD** — mà contract source đang **chưa commit**; đây là tính chất của working tree dùng
chung, không phải lỗi của lát này (lát này không đổi contract nào).

---

## 6. Exit gate — số liệu THẬT trong phiên này

```
# 1) Backend (PG-only, đúng lệnh exit gate)
PW=$(docker inspect agentos-test-pg --format '{{range .Config.Env}}{{println .}}{{end}}' \
     | sed -n 's/^POSTGRES_PASSWORD=//p')
AGENTOPS_TEST_PG_URL=postgresql://agentos:$PW@127.0.0.1:5434/agentos_test \
  .venv/bin/python -m pytest services/tests/test_v2_setup*.py services/tests/test_routes_teach.py \
  services/tests/test_workflow_owner_assign.py services/tests/test_workflow_presentation.py \
  -q -n 2 -p no:logging
⇒ 1 failed, 50 passed       (1 failed = ĐỎ SẴN, xem §7)

# 2) Regression rộng hơn quanh activate / facade / workers
… + test_teams_schedule_mode_e2e · test_tenant_isolation · test_routes_teams ·
    test_error_contract_real_routes · test_workflow_lifecycle_api        (-n 4)
⇒ 1 failed, 232 passed      (cùng 1 failed đỏ sẵn đó)

# 3) FE (services/ui-v2)
npm run check:fe   ⇒ eslint src --max-warnings=0 ✓ · tsc --noEmit ✓ · tsc -p tsconfig.e2e.json ✓
npx vitest run     ⇒ Test Files 55 passed (55) · Tests 501 passed (501)
                      (+6 test mới ở Step4ReviewSchedule.owner.test.tsx, +1 assertion wire ở flow test)

# 4) Lint / guardrail / bảo mật
ruff (4 file .py đã đổi)                 ⇒ All checks passed!
scripts/lint-guardrails.sh               ⇒ PASSED WITH WARNINGS: 61 warning(s), **0 BLOCKED**
                                            (61 = đúng số có sẵn mà T-12 đã ghi)
scripts/error_contract_inventory.py --check-baseline docs/reports/error-contract-inventory.json
                                         ⇒ passed (exit 0)
scripts/secret-scan.sh <11 file của lát> ⇒ BLOCK=0 WARN=0 CLEAN

# 5) Ngân sách kích thước (rules §6.2)
routes_v2_setup_build.py        400 / 400  (đúng trần — §2.2)
test_v2_setup_activate_owner.py 279 / 800
WizardFlow.tsx                  230 / 300     Step4ReviewSchedule.tsx            112 / 300
TeachActivatePanel.tsx          253 / 300     Step4ReviewSchedule.owner.test.tsx 101 / 300
Step5Activated.flow.test.tsx    110 / 300     lib/api.ts                         429 / 500
bank_statement_…_e2e.py         389 / 800
```

### 6.1 Exit gate theo từng yêu cầu

| Yêu cầu | Test / bằng chứng |
|---|---|
| v2 activate **không** `worker_id` ⇒ 422 | `TestV2FallbackFormNeedsAnOwner::test_missing_worker_id_is_422_and_publishes_nothing` (+ `…_blank_…`, `…_unknown_…`) — kèm `_published_count()` không tăng |
| worker **khác tenant** ⇒ 422 | `…::test_cross_tenant_worker_is_422_and_publishes_nothing` (+ `test_replay_still_refuses_a_worker_from_another_tenant`) |
| có `worker_id` ⇒ 200, `workflows.worker_id` đúng, **snapshot còn** | `TestV2FallbackFormBindsOwnerAndKeepsItsSnapshot::test_activate_writes_worker_id_and_keeps_the_presentation_snapshot` (đọc lại `stored_presentation(wf, TENANT)` + `_workflow_row(...)`) |
| hợp đồng: MỌI route công khai tới `routes_teams_activate.activate` đều qua `require_worker_id` | `TestEveryPublicActivateDoorRequiresAnOwner` — quét **AST** `services/api/*.py`: route nào (`@router.post/put/patch`) gọi tới hiện thực dùng chung (hoặc cửa bọc nó) thì **phải** có model thân request với `worker_id` **required** **và** phải gọi một trong `{require_worker_id, assign_workflow_owner, activate_taught_workflow}` (khai schema thôi là chưa đủ: khoảng trắng / tenant khác chỉ bị chặn khi động từ chạy thật). Thêm test **neo** (`test_the_scan_still_sees_both_known_doors`) để bộ quét hỏng không xanh rỗng |
| FE: chưa chọn chủ ⇒ nút khoá; chọn ⇒ gửi `worker_id` | `Step4ReviewSchedule.owner.test.tsx` (6 test) + `Step5Activated.flow.test.tsx` assert `api.activate` nhận đúng `{worker_id:"wk_1", workflow_name, schedule:"", schedule_mode:"manual"}` |
| `.tsx` ≤ 300 · ruff · guardrails 0 BLOCKED · contracts | §6 trên |

### 6.2 ĐỎ-KHI-GỠ (đã chạy thật, không suy đoán)

| Gỡ gì | Kết quả |
|---|---|
| BE (a): thân request về `ActivateBody` (không bắt buộc `worker_id`) | `test_v2_setup_activate_owner.py` ⇒ **8 failed, 1 passed** (gồm cả test hợp đồng) |
| BE (b): giữ `worker_id` bắt buộc nhưng gọi lại hiện thực **không-chủ** | ⇒ **5 failed, 4 passed** (blank/unknown/cross-tenant lọt; `workflows.worker_id` NULL) |
| FE: bỏ `ownerReady` khỏi `blockedReason` của bước 4 | `src/components/wizard` ⇒ **3 failed, 14 passed** |

File đã được **phục hồi nguyên trạng** sau mỗi phép thử (`routes_v2_setup_build.py` về đúng 400 LOC;
`grep ownerReady` về đúng 2 dòng) và test xanh lại.

### 6.3 Hợp đồng ở biên (§8.5) — đọc CẢ HAI phía

| Biên | Khớp? |
|---|---|
| FE `ActivateRequest` ↔ BE `TeachActivateBody` | `worker_id` (req) · `workflow_name` (req) · `schedule_mode` `"manual"\|"auto"` · `schedule?` — BE còn `department_scope/notify_on/supervisor` có default ⇒ FE không gửi là đúng. `schedule:""` + `schedule_mode:"manual"` được chấp nhận (lịch chỉ bắt buộc khi `auto`) |
| BE response ↔ FE `ActivationResult` | `data.{workflow_id,status,schedule_mode,cron?}` FE đọc; `data.worker_id` thêm vào là phần dư, FE bỏ qua — không vỡ |
| Trace 1 giá trị xuyên biên | Thân request của test BE lấy **đúng** khuôn `WizardFlow.activate` (`_activate()` docstring ghi rõ), và test FE ghim đúng thân đó trên dây ⇒ hai nửa gặp nhau ở cùng một shape |

---

## 7. Đỏ sẵn (không phải của lát này) — đã chứng minh trên baseline sạch

| Test | Bằng chứng |
|---|---|
| `test_v2_setup_recording_contracts.py::test_v2_columns_and_params_exact_envelopes` | `git worktree add --detach tmp/wt-head HEAD` rồi chạy đúng file đó trong worktree ⇒ **cùng lỗi** `routes_v2_setup_recordings.py:31 AttributeError: 'types.SimpleNamespace' object has no attribute 'strip'` (test gọi route theo vị trí nên `p` rơi vào `source_key`). Lát này **không chạm** `routes_v2_setup_recordings.py` |
| `test_routes_intake.py` — 6 failed + 3 errors (`TestSampleColumns`, `TestSessionSourceText`) | cùng worktree HEAD ⇒ **9 id y hệt**; `comm -13` baseline vs after ⇒ **rỗng** ⇒ branch **không thêm net-new failure** |

Worktree đã `git worktree remove --force` sau khi kiểm.

---

## 8. Nợ ghi nhận (orchestrator ghi `docs/techdebt/TECHDEBT.md` — file đó ngoài FILES TO WRITE)

| Hạng | Nội dung | Bằng chứng / cách dứt điểm |
|---|---|---|
| P3 | `useOwnerCandidates` tồn tại **2 bản** giống nhau: `components/wizard/ownerCandidates.ts` (mới) và bản private trong `components/teach/useTeachSession.ts` | Cùng `queryKey` nên **không** gọi API dư, nhưng là 2 định nghĩa. Hợp nhất = xoá bản private + import bản chung — cần sửa `useTeachSession.ts` (ngoài FILES TO WRITE của T-12b) |
| P2 | `test_v2_setup_recording_contracts.py::test_v2_columns_and_params_exact_envelopes` đỏ sẵn (§7) — test gọi route theo **vị trí**, lệch chữ ký `v2_recording_columns(session_id, recording_id, source_key, p)` | Sửa test gọi bằng keyword (`p=…`) hoặc đổi thứ tự tham số route; 1 dòng, nhưng ngoài scope |
| P2 | `test_routes_intake.py` 9 id đỏ sẵn (§7) | cần lát riêng; branch này không làm tệ hơn |
| P3 | `routes_v2_setup_build.py` **đúng trần 400 LOC** — thay đổi tiếp theo ở file này sẽ bị guardrail chặn | Tách mục **B4/B5 (validate + activate)** sang `_v2_setup_activate.py` (một router nhỏ include thêm), đúng cách file này đã được tách khỏi `routes_v2_setup.py` lần trước |
| P3 | `make contracts-check` FAIL do contract source của lát khác chưa commit (§5) | Lát sở hữu contract đó commit `contracts/` + `contracts/generated/` **cùng một change** |

---

## 9. Checklist §13.4 (drift) — sạch

1. **File đã đổi = đúng FILES TO WRITE**, không hơn:
   `services/api/routes_v2_setup_build.py` · `services/tests/test_v2_setup_activate_owner.py` (mới) ·
   `services/tests/test_v2_setup_schedule_contract.py` · `services/ui-v2/src/components/wizard/{WizardFlow.tsx,ownerCandidates.ts (mới),Step5Activated.flow.test.tsx,steps/Step4ReviewSchedule.tsx,steps/Step4ReviewSchedule.owner.test.tsx (mới)}` ·
   `services/ui-v2/src/components/teach/TeachActivatePanel.tsx` · `services/ui-v2/src/lib/api.ts` ·
   `scripts/e2e/bank_statement_reconciliation_e2e.py` · `contracts/generated/**` (qua `make contracts-gen`, xem §5).
   **KHÔNG** sửa: `services/api/_workflow_owner.py` (không cần thêm surface — §2) ·
   `components/teach/teachOwners.ts` (giữ thuần, không I/O) · `pages/TeachWorkflow.tsx` ·
   `components/teach/useTeachSession.ts` · `routes_teach.py` · `routes_teams_activate.py` ·
   `docs/techdebt/TECHDEBT.md`.
   *(`git diff` vs HEAD ở `routes_v2_setup_build.py`, `lib/api.ts`, `bank_statement_…py` còn chứa phần
   rename `/teams/*`→`/teach/*` của **T-12** — lát trước, chưa commit — không phải thay đổi của T-12b.)*
2. Không thêm cờ / tham số / endpoint / trang / tab ngoài spec. Hai thứ "mới" duy nhất đều là điều
   kiện của chính O-7: `TeachOwnerPicker` (tách để dùng chung, không phải component thứ hai) và
   `ActivateRequest` (kiểu, không phải API).
3. Hợp đồng ở biên: §6.3 — đọc cả hai phía, test cả hai phía, trace một shape.
4. Không nới/skip/nuốt test nào. 1 test cũ (`test_v2_activate_monthly_schedule_…`) được **đổi seam
   sang cửa Dạy việc và mạnh thêm** một assertion (`worker_id` không bị `model_copy` đánh rơi), không
   yếu đi.
5. Luật 2 lần (§13.3.6): không dùng tới — mỗi nửa (BE/FE) xanh ở lần sửa đầu, mỗi lỗi gặp phải
   (annotation dạng chuỗi do `from __future__ import annotations` làm `_body_fields` trả rỗng) được
   sửa ở **đúng tầng** bộ quét (`inspect.signature(..., eval_str=True)`) kèm lý do ghi trong docstring.

---

## 10. Việc còn lại (không thuộc lát này)

* **E2E thật** (`o7c`/`o7d` của `teach_byot_scenarios.py`, lane Playwright `teach`, và chính
  `bank_statement_reconciliation_e2e.py`) cần cụm kind đã deploy + model thật ⇒ theo spec đã **dời
  sang Stage 4**; lát này bị cấm deploy nên **CHƯA chạy** (nói rõ, không khẳng định).
  Riêng `bank_statement_reconciliation_e2e.py` **không chạy được cả lane `--offline`** trên máy này:
  3 file mẫu là export khách hàng thật, **gitignored**, nên `_find()` dừng ngay lúc import
  (`thiếu sao kê MB: không thấy 'Bảng kết quả giao dịch*.xlsx' trong sample_data`) — trước mọi dòng
  của lát này. Verify có được: `py_compile` OK + `ruff` All checks passed.
  Lưu ý sẵn cho Stage 4: `--base-url` mặc định của script vẫn là
  `http://agentops.test` (**cụm v2**) — nợ P2 do T-12 ghi, chưa xử.
* Commit: lát này **không commit** theo yêu cầu. Khi commit, gộp `contracts/` + `contracts/generated/`
  của lát sở hữu contract vào cùng change (§5).
