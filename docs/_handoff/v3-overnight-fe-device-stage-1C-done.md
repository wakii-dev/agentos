# v3-overnight-fe-device — Stage 1C done (TO-1C: xoá `WizardEntry` dead code)

> Spec: `docs/specs/v3-overnight-fe-device.html` (R-5 phần "xoá `WizardEntry.tsx` dead code", TO-1C) ·
> Branch: `feat/v3-overnight-fe-device` · Ngày: 2026-10-19 · Owner: KhoiPD@fpt.com
> **KHÔNG commit / KHÔNG push / KHÔNG git-checkout** — thay đổi để nguyên ở working tree.

## 1. Kết quả: ĐÃ XOÁ (xác nhận chết trước khi xoá)

| File | LOC | Hành động |
|---|---|---|
| `services/ui-v2/src/components/wizard/WizardEntry.tsx` | 261 | **xoá** |
| `services/ui-v2/src/components/wizard/WizardEntry.choice.test.tsx` | 68 | **xoá** (test của chính nó, 3 test) |

`git status` sau khi xoá:

```
 D services/ui-v2/src/components/wizard/WizardEntry.choice.test.tsx
 D services/ui-v2/src/components/wizard/WizardEntry.tsx
```

**Không có barrel/index để sửa** — `find services/ui-v2/src/components -maxdepth 2 -name 'index.ts*'` trả về
rỗng; cây này import bằng path tuyệt đối `@/components/...`, không qua barrel. ⇒ đúng 2 file bị xoá, **0** file khác bị sửa.

## 2. Bằng chứng "chết" (thu trước khi xoá — không suy đoán)

**(a) Grep toàn `services/ui-v2/src`** — chỉ có 5 nhóm hit, **0 import production**:

```
src/components/wizard/WizardEntry.tsx:16          ← chính nó (định nghĩa)
src/components/wizard/WizardEntry.choice.test.tsx:4,14,18  ← test của chính nó (import duy nhất)
src/components/wizard/WizardFlow.tsx:28           ← COMMENT (prose), không phải import
src/pages/TeamCreate.routing.test.tsx:141         ← COMMENT (prose)
src/pages/TeamCreate.tsx:20                       ← COMMENT (prose)
```

**(b) Bảng route thật, đọc từ `src/App.tsx`** (không suy đoán):

| đường | trang | tới `WizardEntry`? |
|---|---|---|
| `/workflows/new` | `TeachWorkflowPage` (App.tsx:76) | ❌ |
| `/workflows/new/:sessionId` | `TeachWorkflowPage` (App.tsx:77) | ❌ |
| `/workflows/drafts` | `TeamCreatePage` (App.tsx:78) | ❌ |
| `/workflows/:workflowId/detail` | `ActivatedWorkflowDetailPage` (App.tsx:79) | ❌ |

**(c) `TeamCreate.tsx` đã đọc hết file**: 0 câu `import`/JSX nào của `WizardEntry`; trang chỉ render danh sách
nháp + danh sách đã kích hoạt (2 tab). Hai nhánh cũ (`isNew` → `WizardEntry`, `:sessionId` → `WizardFlow`) đã bị
T-7 xoá khỏi component từ trước; dòng 20 chỉ còn là **comment giải thích lý do**.

**(d) `TeamCreate.routing.test.tsx` đã đọc hết file**: bảng route trong test khớp bảng thật của `App.tsx`
(`/workflows/new` → `TeachStub`, không phải `TeamCreatePage`), và có sẵn cổng chống hồi quy
*"danh sách quy trình — không còn nhánh wizard chết"*. ⇒ route sống **không** chạm `WizardEntry`.

**(e) Không có orphan dây chuyền.** Mọi thứ `WizardEntry` import đều còn consumer sống khác ⇒ xoá nó không
làm file nào khác thành code chết:

| Thứ `WizardEntry` dùng | Consumer sống còn lại |
|---|---|
| `RecordingStudio` | `WizardFlow.tsx:7,154` |
| `TaughtRecording` | `WizardFlow.tsx:14,53` · `steps/Step2ReadData.tsx:9,31` · `steps/PortalSourceCard.tsx:7,42` |
| `WizardFiles` | `WizardFlow.tsx:14,36` |

## 3. EXIT GATE (chạy thật, dán nguyên văn)

### Gate 1 — `grep -rn 'WizardEntry' src`

```
src/components/wizard/WizardFlow.tsx:28: * Sở hữu state điều hướng + config lịch + activate. Dạy portal nằm ở bước 1 (WizardEntry).
src/pages/TeamCreate.routing.test.tsx:141: * đường nào. Đỏ nếu ai đó mang `WizardEntry`/`WizardFlow` trở lại `TeamCreate.tsx`.
src/pages/TeamCreate.tsx:20: * Vì thế trang này KHÔNG còn hai nhánh wizard cũ (`isNew` → `WizardEntry`,
```

**3 hit còn lại đều là comment (prose), 0 import / 0 render** ⇒ thoả exit gate của spec
(`grep 0 import WizardEntry`). Lý do giữ nguyên, xem §4.

### Gate 2 — `npx tsc --noEmit`

```
tsc exit=0        (không có output ⇒ sạch)
```

### Gate 3 — `npm run lint`

```
lint exit=1
```

**KHÔNG do lượt này** — xem §5 (lint đỏ vì lát TO-1B đang viết dở `Workforce.tsx`/`WorkerCreateDialog.tsx`).
Lint **giới hạn trong vùng ảnh hưởng của lượt này** thì sạch:

```
npx eslint src/components/wizard src/pages/TeamCreate.tsx src/pages/TeamCreate.routing.test.tsx --max-warnings=0
scoped lint exit=0
```

### Gate 4 — `npx vitest run`

```
vitest exit=0
 Test Files  54 passed (54)
      Tests  499 passed (499)
```

**So với baseline chạy TRƯỚC khi xoá (cùng working tree):**

| | Test Files | Tests |
|---|---|---|
| baseline (trước xoá) | 55 passed (55) | 502 passed (502) |
| sau khi xoá | 54 passed (54) | 499 passed (499) |
| delta | **−1** | **−3** |

Delta khớp **đúng** `WizardEntry.choice.test.tsx` (1 file, 3 test) — **0 test mới đỏ, 0 test mất ngoài dự kiến**.
Các test wizard khác vẫn xanh: `Step5Activated.flow.test.tsx` (2) · `steps/Step4ReviewSchedule.owner.test.tsx` (6) ·
`steps/DescribeColumnsTable.test.tsx` (2) · `wizardResume.test.ts` (4).

## 4. Cố ý KHÔNG sửa (3 comment còn lại)

| File:line | Nội dung | Vì sao giữ |
|---|---|---|
| `WizardFlow.tsx:28` | `… Dạy portal nằm ở bước 1 (WizardEntry).` | **Ngoài FILES của lượt này** — `WizardFlow` thuộc **Stage 2A (TO-2A)**, agent khác sở hữu. Comment này **đã thành stale** (trỏ file không còn tồn tại) ⇒ **chuyển cho TO-2A sửa** khi gom state vào `teachReducer`. |
| `TeamCreate.routing.test.tsx:141` | `Đỏ nếu ai đó mang WizardEntry/WizardFlow trở lại TeamCreate.tsx` | Vẫn **đúng nghĩa**: mô tả cổng chống hồi quy "trang này không được render wizard". Không phải import. |
| `TeamCreate.tsx:20` | `trang này KHÔNG còn hai nhánh wizard cũ (isNew → WizardEntry, …)` | **Ghi chú lịch sử** giải thích vì sao trang chỉ còn là danh sách (quyết định B câu 5 = A). Không phải import. |

## 5. Lint đỏ: đã chứng minh KHÔNG do lượt này

`npm run lint` (`eslint src --max-warnings=0`) exit 1. Bằng chứng không phải lỗi của TO-1C:

1. **Baseline trước khi xoá đã đỏ y như vậy**: 2 warning `react-hooks/exhaustive-deps` ở
   `src/components/workforce/WorkerCreateDialog.tsx:55` — file này **untracked (`??`)**, tức file mới do
   lát **TO-1B (workforce write path)** vừa tạo, chưa commit.
2. **Đỏ thêm giữa 2 lần chạy** (20:55 → 20:56), ở `src/pages/Workforce.tsx`:
   `'WorkerCreateDialog' is defined but never used` + `'createOpen' is assigned a value but never used`
   ⇒ TO-1B **đang viết dở** (đã import dialog, chưa nối). `stat` xác nhận `Workforce.tsx` được ghi lúc
   **20:56:25**, 11 giây trước lúc kiểm **20:56:36**.
3. `grep -c 'WizardEntry' services/ui-v2/src/pages/Workforce.tsx` → **0**. Không có đường nào để việc xoá
   `WizardEntry` gây ra 2 lỗi đó.
4. Lint **scoped** vào vùng lượt này (`components/wizard` + 2 file `TeamCreate*`) → **exit 0**.

⇒ Kết luận: **lượt TO-1C không thêm một lỗi lint nào**. Lint toàn cây sẽ xanh lại khi TO-1B nối xong
`WorkerCreateDialog` vào `Workforce.tsx` (+ bọc `tree` trong `useMemo` cho 2 warning kia).
Orchestrator nên **chạy lại `npm run lint` ở cổng cuối Stage 1**, sau khi cả 1A/1B/1C đã dừng ghi.

## 6. Việc đồng bộ doc còn treo (CỐ Ý không tự sửa — tránh clobber)

Hai chỗ cần flip sang Done, **nhưng nằm ngoài FILES của lượt này** và là **file nhiều agent cùng ghi**
(phiên trước đã có vụ ledger bị concurrent-write clobber) ⇒ để orchestrator đóng một lần ở cổng Stage 1,
nội dung đã soạn sẵn để dán:

1. **`docs/techdebt/TECHDEBT.md` — TD-0563** (hiện `Open`):
   > `| TD-0563 | 2026-10-18 | P2 | ui | stage3 review clients | WizardEntry.tsx mồ côi sau khi xoá nhánh isNew. | Xoá file + test của nó. | Done (2026-10-19, TO-1C) — xoá WizardEntry.tsx (261 LOC) + WizardEntry.choice.test.tsx; grep 0 import; tsc exit 0; vitest 54 files/499 tests xanh (baseline 55/502, delta = đúng 3 test của file bị xoá). Handoff: docs/_handoff/v3-overnight-fe-device-stage-1C-done.md |`
2. **`docs/specs/v3-overnight-fe-device.html` — hàng `TO-1C` trong §Tasks**: ⬜ → ✅ (evidence = handoff này).
   R-5 **chỉ xong một nửa** — phần `WizardFlow` gom `useState` vào `teachReducer` (INV-1) vẫn là TO-2A.

Ngoài ra, **comment stale** `WizardFlow.tsx:28` (§4) nên để TO-2A xử lý trong cùng lát sửa `WizardFlow`.

## 7. Phạm vi (drift check — G4.4)

```
 D services/ui-v2/src/components/wizard/WizardEntry.choice.test.tsx
 D services/ui-v2/src/components/wizard/WizardEntry.tsx
```

Đúng 2 file, cả 2 truy được về TO-1C/R-5. **Không** chạm `WizardShell` / `WizardFlow` / `steps/*`
(Stage 2A) và **không** chạm file của 1A/1B (`workforce/*`, `lib/workforceApi.ts`, `pages/Workforce.tsx`,
`pages/Devices*`). Không commit, không push, không `git checkout`.
