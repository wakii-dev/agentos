# v3-overnight-fe-device — Stage 2A done (R-5: wizard về MỘT SoT)

> Spec: `docs/specs/v3-overnight-fe-device.html` R-5 (approved) · INV-1 rules §3.4 / gate §3.6
> Branch: `feat/v3-overnight-fe-device` (trên 3a3945d) · **CHƯA commit** — orchestrator commit sau khi verify.
> Phạm vi: CHỈ R-5 (SoT fold). Không chạm Devices / Workforce.

## 1. Cái gì đã vào reducer

`services/ui-v2/src/components/teach/teachReducer.ts` là writer duy nhất; biểu mẫu
dự phòng (wizard bước 2→5) nay đọc/ghi **cùng** store đó.

| Trước (state song song) | Sau (trong `TeachState`) | Action ghi |
|---|---|---|
| `WizardFlow` `useState step` | `form.step` (`WizardStep = 2\|3\|4\|5`) | `STEP_CHANGED`, `ACTIVATED`, `HYDRATE` |
| `useState name` | `form.name` | `FORM_CHANGED`, `HYDRATE` |
| `useState mode/freq/time` | `form.scheduleMode/scheduleFreq/scheduleTime` | `FORM_CHANGED`, `HYDRATE` |
| `useState workerId` | `form.workerId` (không bền — `HYDRATE` không chạm) | `FORM_CHANGED` |
| `useState activated` | `activation` | `ACTIVATED`, `HYDRATE` |
| `Step3` `useState cols` | `build.columns` | `COLUMNS_CHANGED`, `HYDRATE` |
| `Step3` `useState outputConfig` | `build.outputConfig` | `OUTPUT_CONFIG_CHANGED` / `_SEEDED`, `HYDRATE` |
| `Step3` `useState built` | `build.built` | `BUILD_DONE`, `BUILD_CLEARED`, `HYDRATE` |
| `Step3` `useState buildNonce` | `build.nonce` | `BUILD_DONE`, `BUILD_CLEARED` |
| `Step3` `useState fvStatus` | `build.fullValidate` | `FULL_VALIDATE_CHANGED` |
| query thứ hai `["draft", sessionId]` | `state.draft` (query `["teach","draft",id]` của `useTeachSession`) | `HYDRATE` |

`Step3BuildTrial.tsx` còn **0** `useState`. `WizardFlow.tsx` còn 2, đều KHÔNG phải
bản nháp (xem §6).

## 2. Resume nay suy từ state đã hydrate

- `wizardResume.resumeWizardStep` **đã xoá**; luật chuyển vào
  `teachReducer.resumedStep(draft)` và chạy trong nhánh `HYDRATE` (một writer).
- Luật giữ nguyên: `activation ⇒ 5`, còn lại `max(phase, v2_setup.step, có
  current_graph/team_proposal ⇒ 3)`. Vẫn tự chữa bản nháp cũ đứng ở `recruit`.
- `PHASE_STEP` là **nghịch đảo tính từ chính `STEP_PHASE`** (một bảng duy nhất trong
  repo), không gõ lại bảng thứ hai.
- `persistedV2Setup` (đọc `v2_setup` từ response **intake**) đã xoá: cùng blob phiên
  đó đã về qua bản nháp (`routes_v2_setup.v2_get_draft` projection `v2_setup` +
  `presentation` + gộp `scheduleFreq/scheduleTime` vào `form_draft`) — xác minh tại
  `services/api/routes_v2_setup.py:55-78`.
- Hydrate **không ghi đè field người dùng đang sửa** (`formEdits`), field chưa sửa thì
  luôn theo server ⇒ giữ được O-2 (sửa ở hội thoại thì biểu mẫu thấy) mà không xoá
  chữ đang gõ. `form.step` chỉ suy một lần (`stepHydrated`), sau đó người dùng là chủ.
- Fail-safe giữ nguyên tinh thần `hydratedSamples`: thiếu khoá `v2_setup` ⇒ **không
  xoá** thứ đang hiển thị.

## 3. Hành vi hội thoại: giữ nguyên + một siết chặt có chủ ý

- Chuỗi output→input từng bước, `trialStale`/reset, `DRAFT_CHANGED`, undo, samples:
  **không đổi** (34 test reducer xanh, trong đó 17 test cũ nguyên văn).
- **Siết chặt**: `BUILD_DONE`/`BUILD_CLEARED` nay cũng đặt `trialStale` (khi đã có
  phán quyết chạy thử) — dựng lại đội ở biểu mẫu thì hội thoại báo "cần chạy thử
  lại", đúng §3.4 "sửa step sớm → invalidate downstream". Trước đây biểu mẫu dựng lại
  đội mà hội thoại vẫn giữ xanh cũ (silent-wrong). Đây là thay đổi hành vi **nhìn
  thấy được** duy nhất của stage này.
- Chống vòng lặp render: `FULL_VALIDATE_CHANGED` cùng trạng thái ⇒ trả về **chính
  state cũ** (`FullValidatePanel` báo lên từ trong `useEffect` có callback trong deps;
  callback phía `WizardFlow` là `useCallback` ổn định). Có test khoá cả hai nửa.

## 4. Context7 / freshness (G3)

| Thứ | Bản đã cài (verify bằng `require(...).version`) | Kết luận |
|---|---|---|
| React | **19.3.0** (`package.json ^19.2.0`) | `useReducer(reducer, initialState)` + reducer rời có kiểu tường minh `(state: State, action: Action)` là pattern HIỆN HÀNH (react.dev/blog/2024/04/25/react-19-upgrade-guide); `dispatch` ổn định ⇒ truyền xuống prop hợp lệ. Không dùng API deprecated. |
| @tanstack/react-query | **5.102.8** (`^5.90.0`) | object syntax `useQuery({queryKey,queryFn})` / `useMutation({mutationFn,onSuccess})` / `queryClient.removeQueries({queryKey})` đúng v5 (docs `/tanstack/query` v5.90.3). Giữ nguyên đường đã có, không mint pattern mới. |
| vitest | 3.2.7 | — |

Ghi chú: tra cứu React qua `/websites/react_dev` (lần hỏi
`/websites/react_dev_reference` không khớp — không coi là "chưa verify", đã lấy được
mục `useReducer` reference + Upgrade-guide từ nguồn chính thức).

## 5. Test + gate đã chạy (dán nguyên văn)

```
$ npx tsc --noEmit          → (sạch)
$ npm run lint              → eslint src --max-warnings=0 → 0 problem
$ npm run check:e2e         → tsc -p tsconfig.e2e.json → (sạch)
$ npx vitest run            → Test Files 55 passed (55) · Tests 551 passed (551)
$ npx vitest run src/components/teach src/components/wizard
                            → Test Files 8 passed (8) · Tests 88 passed (88)
      teachReducer.test.ts ........ 34 tests (trước: 17 → +17 cho R-5)
      wizardResume.test.ts ........  1 test  (trước: 4 → 3 test resume đã CHUYỂN sang reducer)
      Step5Activated.flow.test.tsx . 2 tests (render qua `useTeachSession` thật)
      useTeachSession.test.tsx .....  9 tests
      Step4ReviewSchedule.owner ....  6 tests
```

Grep gate — không còn `useState` bản nháp ngoài reducer:

```
$ grep -rn useState src/components/wizard/steps/Step3BuildTrial.tsx   → (none)
$ grep -rn useState src/components/wizard/WizardFlow.tsx
  54: const [recordings, setRecordings] = useState<TaughtRecording[]>  # không phải bản nháp (§6)
  55: const [teaching, setTeaching] = useState<{sourceKey:string}|null> # studio đang mở hay không
```

### Playwright `--project=teach`: KHÔNG chạy — nói rõ lý do

Cụm v3 **có sống** (`kind-agentos`, ns `agentos`: api/bff/edge-gateway/ui-v2 đều
`Running`, ingress `agentos.test`), nhưng **artifact đang chạy có trước thay đổi này**:

```
$ kubectl --context kind-agentos -n agentos get pods | grep ui-v2
agentos-ui-v2-6d7dfc5866-jt5gw   1/1   Running   0   21h      # image agentos-ui-v2:dev, pod 21h
```

Chạy lane `teach` lúc này là test bundle 21h tuổi ⇒ **false-pass** đúng loại
rules §G1.7 cấm. Không tự deploy vì đổi image là đổi artifact dùng chung giữa các
stage đang chạy. Đường để orchestrator đóng gate này:

```
./scripts/deploy-fast.sh ui-v2
cd services/ui-v2 && npx playwright test --project=teach      # lane real-LLM, 900s/test
```

Lưu ý khi chạy: `playwright.config.ts` mặc định `PLAYWRIGHT_BASE_URL=
http://localhost:8088` + hướng dẫn `port-forward svc/agentos-ui-v2 8088:80`; host
ingress thật của ui-v2 là `agentos.test` (pin host-resolver chỉ áp cho đúng host đó).

## 6. Rủi ro hành vi + nợ đã phát hiện (chưa sửa — ngoài phạm vi R-5)

1. **`WizardFlow` còn `recordings`/`teaching`**: bề mặt *dạy lại một nguồn portal*.
   Hiện **không tới được**: chỗ gọi duy nhất (`pages/TeachWorkflow.tsx:49`) truyền
   `initialFiles={null}` ⇒ `recordings` luôn `[]` ⇒ `onReteach` không bao giờ bắn.
   Không phải state bản nháp, nên để nguyên; đề nghị ledger (xoá hoặc nối lại nguồn).
2. **`components/teach/TeachActivatePanel.tsx:128-147` giữ 6 `useState` song song**
   (`name`, `suggestedName`, `workerId`, `mode`, `freq`, `time`) — CÙNG lớp vi phạm
   INV-1 mà R-5 vừa dọn, nhưng ở bề mặt **hội thoại**. Fold được vào `state.form`
   (hai bề mặt dùng chung một biểu mẫu kích hoạt) nhưng sẽ đổi hành vi + 13 test của
   panel ⇒ **không làm trong stage này**. Đây là mảnh R-5 còn lại, nên vào ledger
   thay vì coi là xong.
3. **Cửa sổ race nhỏ (đã thu hẹp, không đóng hẳn)**: `BUILD_CLEARED` ghi
   `clear_built` lên server bất đồng bộ; một `HYDRATE` chen vào trước khi PATCH
   commit được chặn bằng cờ `formEdits.built`, nhưng cột đang gõ chỉ được bảo vệ bởi
   `formEdits.columns` (persist debounce 400ms). Không có versioning trên
   `v2_setup` nên không thể làm tốt hơn mà không đổi hợp đồng.
4. **`rules.md §3.4` nay sai thực tế**: khối "Trạng thái (2026-10-15, TD-0407)" vẫn
   viết `services/ui-v2` "KHÔNG có reducer SoT" và liệt `wizardResume.ts` như mầm
   resume. Sau stage này: SoT là `components/teach/teachReducer.ts`, `WizardEntry.tsx`
   đã xoá (Stage 1), `resumeWizardStep` đã xoá. **Không tự sửa** vì `rules.md` là file
   dùng chung (nguy cơ clobber với stage khác) và ngoài FILES TO WRITE.

### Dòng ledger đề nghị (orchestrator append — tránh hai agent ghi cùng file)

```
| TD-xxxx | 2026-10-19 | P2 | FE/teach | stage-2A R-5 | TeachActivatePanel.tsx:128-147 giữ 6 useState song song (name/suggestedName/workerId/mode/freq/time) — cùng lớp vi phạm INV-1 vừa dọn ở WizardFlow, ở bề mặt hội thoại | fold vào TeachState.form (dùng chung biểu mẫu kích hoạt với wizard), cập nhật 13 test của panel | Open |
| TD-xxxx | 2026-10-19 | P3 | FE/wizard | stage-2A R-5 | WizardFlow.recordings/teaching (re-teach studio) không tới được: caller duy nhất truyền initialFiles=null | xoá bề mặt, hoặc nối lại nguồn recordings từ phiên | Open |
| TD-xxxx | 2026-10-19 | P3 | docs | stage-2A R-5 | rules.md §3.4 khối Trạng thái nói ui-v2 không có reducer SoT + wizardResume là mầm resume — cả hai đã sai sau R-5 | cập nhật khối Trạng thái §3.4 (SoT = components/teach/teachReducer.ts) | Open |
```

## 7. File đã đổi (11) + lệch so với FILES TO WRITE

Trong danh sách được giao:
- `src/components/teach/teachReducer.ts` — slice `form`/`formEdits`/`stepHydrated`/`build`/`activation`, 9 action mới, `resumedStep` + `hydratedForm` + `hydratedBuild`.
- `src/components/wizard/WizardFlow.tsx` — bỏ 6 `useState` + query bản nháp thứ hai; nhận `teach: UseTeachSession`.
- `src/components/wizard/steps/Step3BuildTrial.tsx` — bỏ 5 `useState`; nhận `build` + 6 callback ghi.
- `src/components/wizard/wizardResume.ts` — xoá `resumeWizardStep` / `persistedV2Setup` / `V2SetupState`; còn `STEP_PHASE` + `sampleSlotSelection`.
- Test: `teachReducer.test.ts` (17 → 34), `wizardResume.test.ts` (4 → 1, 3 test đã chuyển), `Step5Activated.flow.test.tsx` (render qua store thật).

**Ngoài danh sách — 4 file, đều là điều kiện cần của chính cái fold** (G4.1: ghi lại thay vì âm thầm):
- `src/lib/teachApi.ts` — khai kiểu `form_draft` / `v2_setup` / `presentation` trên `TeachDraft` (khoá server **đã** trả; khai ở nơi khai hợp đồng bản nháp, nếu khai lại trong reducer là mở định nghĩa thứ hai của cùng hợp đồng). Không đổi hình dạng API.
- `src/components/teach/useTeachSession.ts` — expose `dispatch` (writer duy nhất) cho bề mặt biểu mẫu.
- `src/pages/TeachWorkflow.tsx` — truyền `teach={teach}` xuống `WizardFlow` (1 dòng).
- `e2e/teach.spec.ts` — **chỉ comment**: đang trỏ tới `wizardResume.resumeWizardStep` vừa xoá; không đổi assertion nào.

## 8. Scope check R-5

| Tiêu chí R-5 | Trạng thái |
|---|---|
| không còn state song song | ✅ `Step3` 0 `useState`; `WizardFlow` chỉ còn 2 state KHÔNG-bản-nháp (§6.1); một query bản nháp duy nhất |
| một writer duy nhất | ✅ mọi ghi đi qua `teachReducer` (`dispatch`); hợp nhất/stale/seed-once sống trong reducer |
| resume vẫn đúng | ✅ trong `teachReducer.test.ts`: 6 test suy/giữ bước (gồm 3 test chuyển nguyên luật từ `wizardResume.test.ts`) + 2 test hydrate cách tính/đội từ `v2_setup` (có cả nhánh thiếu khoá) |
| stale-reset vẫn đúng | ✅ `BUILD_DONE`/`BUILD_CLEARED` bump nonce + xoá phán quyết dữ liệu thật + `trialStale`; `DRAFT_CHANGED` nguyên vẹn |
| không dựng op-chain editor | ✅ không thêm bề mặt sửa op nào (ADR giữ nguyên) |
| không đổi public API shape | ✅ chỉ khai kiểu khoá đã có; endpoint/body/response không đổi |
| E2E thật qua ingress | ⬜ **chưa** — cần redeploy ui-v2 trước (§5), đang giao lại orchestrator |
