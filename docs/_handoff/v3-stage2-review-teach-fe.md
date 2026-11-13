# v3-teach-byot — Senior review: PORTAL DẠY VIỆC + màn thành viên (stage 2, pass 1)

> Reviewer: senior architect (FE + API) · Phạm vi: **O-1, O-2, O-3 (phần UI), O-7** của
> `docs/specs/v3-teach-byot.html` · Nhánh `feat/v3-golden2-leave-cowork` (`39bce9d`)
> Ngày 2026-10-18 · Luật: `.kiro/steering/rules.md` §3.4–§3.7 · §8 · §13 + `docs/conventions/frontend-architecture.md`
> KHÔNG commit · KHÔNG push · KHÔNG deploy · KHÔNG chạm cụm kind.
> Lát `fix-teach` đã được review ở `v3-fix-teach-review.md` — `teachDraftModel.ts` /
> `TeachDraftPanel.tsx` / `teachApi.ts` ở đây chỉ kiểm phần **ngoài** phạm vi đó.

---

## 0. VERDICT

**SẴN SÀNG cho phạm vi lát này** — sau 5 bản patch của reviewer. 0 finding `P0`–`P3`
**actionable trong phạm vi** còn lại. Hai việc **cần B quyết** (không phải lỗi code) và một
**blocker commit thuộc lát khác** được nêu ở §9–§10.

Ba lỗi **thật, người dùng thấy được** lộ ra trong lượt review — cả ba đều do chính diff này
sinh ra, cả ba đều cùng một lớp: **một danh tính (route hoặc slot) được suy từ thứ không bền**.

| # | Lỗi | Sev | Trạng thái |
|---|---|---|---|
| F-1 | Hai mục nav cùng sáng + cùng `aria-current="page"` ở `/workflows/new` | **P1** | **đã patch** + test đỏ-khi-gỡ |
| F-2 | Nút "Chạy quy trình" ở trang Thông tin & lịch chạy **tự trỏ về chính nó** (ngõ cụt) | **P1** | **đã patch** + test đỏ-khi-gỡ |
| F-3 | Slot file mẫu suy từ `samples.length` ⇒ mở lại phiên rồi nạp file ⇒ **gộp/đè nguồn trên server** | **P1** | **đã patch** + test đỏ-khi-gỡ |
| F-4 | `streamChat` (biên SSE) không có test ngoài lane E2E trên cụm | P2 | **đã bổ sung 8 test** |
| F-5 | `TeamCreate.tsx` còn 2 nhánh **không route nào tới được**; test routing ghim một bảng route **không tồn tại trong `App.tsx`** | P2 | **report + cần B** (xem §9) |
| F-6 | Nhãn "Dạy việc" chưa nhất quán: card Overview còn "Tạo quy trình" | P3 | **đã patch** (Overview) |
| F-7…F-12 | 6 mục P3 (ledger) | P3 | **ledger** (§8) |

Số thật: FE `check:fe` **pass**; vitest **33 failed / 446 passed** (baseline HEAD: 33 / 425 —
**đỏ không tăng**, +21 test mới xanh); Python trong phạm vi **27 passed**.

---

## 1. Bảng finding

| Sev | file:line | Mô tả | Action |
|---|---|---|---|
| **P1** | `services/ui-v2/src/components/AppShell.tsx:36` (nav) ← do `src/lib/nav.ts:25` đổi `/teams`→`/workflows/new` | **Hai mục điều hướng cùng "đang mở".** `NavLink` khớp **tiền tố** và tự gắn `aria-current="page"` (verify Context7 `/websites/reactrouter_6_30_3` §NavLink end / aria-current). Từ O-7, "Dạy việc" (`/workflows/new`) nằm **trong** đường của "Chạy quy trình" (`/workflows`) ⇒ ở `/workflows/new` cả hai mục sáng và **cả hai** mang `aria-current="page"`: trình đọc màn hình đọc ra hai trang hiện tại. Tái hiện trước khi sửa: `expected [ 'Chạy quy trình', 'Dạy việc' ] to deeply equal [ 'Dạy việc' ]`. Dùng `end` cho mục cha thì **mất** highlight ở `/workflows/wf-42` ⇒ cả hai mặc định đều sai. | **patched** — `nav.ts::activeNavPath` (thuần, *tiền tố khớp DÀI NHẤT thắng*, suy từ chính `NAV_ITEMS` nên thêm mục lồng nhau về sau không phải sửa lại) + `AppShell` dùng `Link` và tự đặt `aria-current`. Test `AppShell.nav.test.tsx` (4) |
| **P1** | `services/ui-v2/src/pages/ActivatedWorkflowDetail.tsx:28` | **Nút ngõ cụt.** Bản đổi O-7 thay `/workflows/${id}` → `/workflows/${id}/detail` **cho cả nút "Chạy quy trình"** — mà `/workflows/:workflowId/detail` CHÍNH LÀ trang này (`App.tsx:80`). Bấm xong người dùng vẫn đứng đó, không có đường tới trang chạy. Không test nào bắt được vì trang vẫn render bình thường. Đích đúng là `/workflows/:id` — đích mà **mọi** chỗ khác dùng (`Workflows.tsx:30`, `WorkerPanels.tsx:76`, `WizardFlow.tsx:214`, `TeachWorkflow.tsx:37`, `WorkflowRun.tsx:65`). | **patched** + test `ActivatedWorkflowDetail.nav.test.tsx` (2). Gỡ bản sửa ⇒ `expected '/workflows/wf-42/detail' to be '/workflows/wf-42'` |
| **P1** | `services/ui-v2/src/components/teach/useTeachSession.ts:219-222` (bản gốc) | **Danh tính nguồn suy từ state tạm ⇒ silent-wrong trên server.** Slot gửi lên là `upload_${samples.length + n}`, nhưng `samples` **không bền**: `teachReducer::HYDRATE` không phục hồi nó và bản nháp server (`routes_teams_drafts.get_draft`, đã đọc toàn bộ projection) **không trả kho mẫu**. Mở lại phiên (`/workflows/new/:sessionId`, F5) ⇒ đếm lại từ 0 ⇒ lần nạp sau dùng lại `upload_1` ⇒ backend thấy slot cũ nên **GỘP** file mới vào đó (`_source_sample_writer.persist_uploaded_sample`: append vào `files[]`, và **xoá object cũ** nếu trùng tên file). Kết quả: một "nguồn" mang tên file A nhưng cột là **A ∪ B** — đúng lớp lỗi AD-5 sinh ra để diệt (khoá/cột `reconcile` lấy từ header THẬT của ĐÚNG file) — còn FE vẫn hiện hai thẻ xem trước như không có gì. Nạp lại cùng một file trong một phiên cũng sinh **hai** slot. | **patched** — `sampleSlotId(filename)`: slot = **chính tên file** (đường có sẵn của BE: `_intake_routes_read.sample_columns` → `key = slot_id or input_name or filename`), bỏ phần path + ký tự điều khiển, cắt 200 (BE từ chối > 240). Binder AD-5 so khớp bằng `sample.filename`, **không** bằng slot id (đã đọc `bind_upload_inputs`/`_overlap_candidates`) ⇒ không động tới quy tắc gắn nguồn. Test `useTeachSession.test.tsx` (7); gỡ bản sửa ⇒ 3 đỏ, trong đó `expected [ 'upload_1' ] to deeply equal [ 'so-ke-toan.csv' ]` chính là ca đè slot |
| P2 | `services/ui-v2/src/lib/teachApi.ts:311-360` | Biên **FE↔SSE** (tên frame + tên field của `routes_teams_chat.py`) chỉ được kiểm bởi lane E2E trên cụm (model thật, vài phút/lượt). Đổi tên một field ở BE ⇒ chữ `undefined` hiện ra trên cụm, không có gate nào chặn trước. | **patched (thêm test)** — `teachApi.stream.test.ts` (8): `delta.text` · `tool_call.{name,summary_vi}` · `draft_updated.{fields,version}` · `ask_user.{question,options,turn_id}` · `done` theo `_DONE_CONTRACT_FIELDS` · `error.message_vi` · ask_user/done/error **kết thúc** lượt (abort, không xử lý frame sau) · stream chết giữa lượt ⇒ báo **một** lần · frame lạ bị bỏ qua · `createSession` nhận `session_id`\|`id` và **ném** khi thiếu cả hai · `getDraft` luôn mang `session_id` |
| P2 | `services/ui-v2/src/pages/TeamCreate.tsx:31,59,75` + `TeamCreate.routing.test.tsx:46-52` | **Nhánh chết + test ghim một bảng route không tồn tại.** `App.tsx` chỉ mount `TeamCreatePage` ở `/workflows/drafts` (không param), nên `isNew` (`pathname === "/workflows/new"`) và `sessionId !== undefined` **không bao giờ đúng** ⇒ `WizardEntry` và nhánh `WizardFlow` của trang này không ai tới được. Test routing lại tự dựng bảng `{/workflows/new → TeamCreatePage, /workflows/new/:sessionId → TeamCreatePage}` — trong app thật hai path đó render `TeachWorkflowPage`. Test *đang xanh* duy nhất còn ý nghĩa ở đó (`mở trực tiếp /workflows/new/draft-1 → wizard`) chính là test ghim điều **sai**. Luồng người dùng KHÔNG gãy (nút "Tạo quy trình mới"/"Tiếp tục thiết lập" đều mở trang Dạy việc — đúng tinh thần "hội thoại là bề mặt chính"). | **report + cần B** (§9.1). Không tự xoá: bỏ `WizardEntry` khỏi bề mặt là **quyết định sản phẩm**, và sửa bảng route của test sẽ làm 1 test đang xanh đổi nghĩa |
| P3 | `services/ui-v2/src/pages/Overview.tsx:8` | Cùng một đích `/workflows/new` mà ba nhãn khác nhau: nav "Dạy việc", hero "Dạy việc", card "Tạo quy trình". | **patched** (card → "Dạy việc") |
| P3 | `WorkerPanels.tsx:69` · `Workflows.tsx:24` · `Workforce.tsx:155` | Copy còn chỉ người dùng «Sang tab "Tạo quy trình"» — **tab đó không còn tên đó**. Ngoài FILES (3 file không nằm trong diff). | **ledger** (§8 TD-a) |
| P3 | `TeachChatPanel.tsx:68` | Transcript là `<ul>` thuần, **không** live region ⇒ người dùng trình đọc màn hình không được thông báo câu trả lời đang về. Không patch: `aria-live` trên vùng đang stream sẽ đọc từng mảnh chữ — cần quyết định (thông báo chỉ khi lượt **chốt**). | **ledger** (§8 TD-b) |
| P3 | `WorkerMembers.tsx:143` | Thu hồi quyền chạy/duyệt của một người là hành động **một cú bấm, không xác nhận**. BE soft-delete nên hồi được, nhưng UI không nói. | **ledger** (§8 TD-c) |
| P3 | `useTeachSession.ts:93` | Danh sách ứng viên chủ `limit: 200`, **không** phân trang/tìm kiếm ⇒ tenant > 200 nhân viên số thì cắt **im lặng**. Hôm nay 21 nhân viên số nên chưa chạm. | **ledger** (§8 TD-d) |
| P3 | `teachApi.ts:111` (`trial_status`) + `teachReducer.ts::HYDRATE` | `trial_status` (phán quyết theo từng mode mà BE **persist** để FE và cổng kích hoạt nói cùng một chuyện) được khai kiểu nhưng **không ai đọc**. Mở lại phiên ⇒ `trial` chỉ có `results` ⇒ `trialStatus` = `""` ⇒ allow-list chặn ⇒ người dùng phải chạy thử lại. **Fail-closed nên an toàn**, nhưng là đọc thiếu nguồn sự thật đã có. | **ledger** (§8 TD-e) |
| P3 | `App.tsx:65,78` (xếp hạng route) | Đo thật bằng `matchRoutes`: `/workflows/new/run` → `/workflows/:id/run` (hoà điểm, route khai trước thắng). Chỉ chạm nếu một `session_id` đúng bằng chuỗi `run` (thực tế dạng `tsess_*`). | **ledger** (§8 TD-f) |

---

## 2. Bốn câu bắt buộc (rules §8.2.5)

**(a) Có chỗ nào vá triệu chứng thay vì nguyên nhân, hay "case đặc biệt" cho một mẫu?**
**Không** trong bản gốc của lát, và **không** trong 5 bản patch của tôi.

- F-1 không sửa bằng `end: true` cho riêng `/workflows` (đó mới là per-case, và nó làm hỏng
  highlight ở trang con): sửa bằng **một luật chung** `activeNavPath` = *tiền tố khớp dài nhất*,
  suy ra từ chính `NAV_ITEMS`. Thêm mục lồng nhau sau này không phải sửa lại chỗ nào.
- F-3 không sửa bằng "hydrate thêm `samples`" (vá triệu chứng, và cần field mới ở BE — xem
  §9.2): sửa bằng **bỏ hẳn phụ thuộc vào state tạm** — slot là tên file, một danh tính ổn định.
- F-4 không nới/sửa test nào; chỉ **thêm** cổng cho một biên chưa có cổng.
- Bản gốc của lát: `teachDraftModel` chuẩn hoá từ vựng trạng thái ở **một** chỗ (allow-list, lạ
  ⇒ chặn); `teachOwners` là gợi ý thuần, không khớp được thì **vẫn hiện toàn bộ** (không bao giờ
  trả rỗng vì heuristic); `routes_teach` **gọi lại** `routes_teams_activate.activate` thay vì chép.

**(b) Dòng nào không trace về spec/handoff (drift, vẽ vời)?**
Không. `git status -- services/ui-v2` khớp danh sách của handoff `v3-teach-byot-fe-done.md` +
IR-1…IR-4 do orchestrator áp. 5 file tôi sửa đều trace về một finding P1/P2/P3 ở §1.

**Hai lưu ý ranh giới, đã ghi rõ:**
1. `components/AppShell.tsx` **không** nằm trong FILES được giao (nó không có trong diff). Tôi vẫn
   sửa vì: defect F-1 **do** `nav.ts` trong diff này sinh ra, và `AppShell` là **chỗ ở generic duy
   nhất** của trạng thái "mục nav đang mở" (sửa ở `nav.ts` một mình không thể đóng P1 này — `NavLink`
   không đọc `nav.ts`). Thay đổi gọn: `NavLink` → `Link` + `aria-current` tự đặt; giữ **nguyên** mọi
   class và cấu trúc DOM; `getByRole("link", …)` của `kb.spec.ts`/`auth.setup.ts`/`teach.spec.ts` vẫn đúng.
2. `playwright.config.ts` (project `teach`, timeout 900s) — đã đọc, hợp lý cho lane model thật; không
   đụng project khác.

**(c) Symbol/API nào chưa chắc tồn tại?** Đã grep/đọc xác nhận **tất cả**:
`roster_store.get_worker(store, id, *, tenants, viewer_sub, is_admin)` · `ho_access.allowed_read_tenants`
· `Principal.is_admin` (property, `auth.py:136`) · `_teams_session.record_audit(tenant, sid, p, action, phase, *, before_state, after_state)`
· `errors.workflow_problem(...) -> AppException` (nên `raise _invalid_worker(...)` đúng) ·
`errors.canonical_errors` **thuần khai báo** (chỉ gắn `__canonical_error_codes__`, trả lại hàm) ⇒ gọi
trực tiếp `routes_teams_activate.activate` an toàn · `store._exec` đổi `?` → `%s` (tham số hoá, không f-string)
· `_intake_routes_read.infer_join(left: UploadFile|None, right: UploadFile|None, left_source, right_source, p)`
· `_intake_routes_read.sample_columns(..., sheet: str = Form(""), ...)` ·
`team_compose.compose_team_from_analysis(analysis, *, tenant_id, name, locale, samples=None)` ·
`sample_source_binding.read_uploaded_samples` · `routes_worker_members._view` (các field `id, worker_id,
member_kind, member_ref, role, granted_by, granted_at, revoked_at` + `member_label`) ·
`membership_store.MEMBER_COLS` · `api.me/fromRequirement/getDraft/uploadSample/sampleColumns/trial`
(`lib/api.ts:91,344,209,221,235,324`) · `lib/sessionId.isValidSessionId` · `lib/sse.streamSse` ·
`WizardFlow`, `components/wizard/schedule.{buildScheduleNL,FREQ_LABELS,ScheduleFreq}` ·
**mọi semantic token** dùng trong code mới đều có trong `styles.css @theme` (`status-{ok,err,warn,info}{,-bg}`,
`line-soft`, `card-2`, `ink`, `muted`, `accent`, `on-ai`, `--shadow-card`, `.bg-gradient-ai`).
Đã đo thật xếp hạng route bằng `matchRoutes` (§4) chứ không suy đoán.

**(d) Code mới có theo khuôn + canonical path của module?** Có.
- **KHÔNG raw `fetch()`** trong `src/` (grep sạch) — mọi request qua `lib/http.ts::call` /
  `lib/sse.ts::streamSse` (BASE `/bff/api`); `fetch` duy nhất nằm trong `page.evaluate` của e2e
  (chạy phía browser, có lý do viết rõ: host-resolver-rules chỉ áp cho network stack của Chromium).
- **KHÔNG raw Tailwind palette** (grep đủ 22 họ màu × 14 prefix trên toàn bộ file trong phạm vi: sạch);
  `check:fe` pass.
- **KHÔNG `as any` / `(api as any)`**.
- **KHÔNG dựng op-chain editor** — `TeachDraftPanel` "Xem chi tiết" mở **wizard hiện có** trên cùng
  phiên; ADR `adr-v2-experience-layer-no-opchain-surface` còn nguyên (§3.5).
- Route/slug **tiếng Anh kebab** (`/workflows/new`, `/workflows/drafts`, `/workflows/:id/detail`),
  nhãn hiển thị tiếng Việt (§13.1).
- `routes_teach.py` theo khuôn `routes_teams_activate` (cùng `workflow_problem`/`ValidationIssue`
  shape nên FE render inline bằng đúng presenter đang dùng — không sinh shape lỗi thứ hai).
- `activeNavPath` đặt ở `lib/nav.ts` — chính là "nguồn DUY NHẤT của danh sách tab".

---

## 3. INV-1 / INV-2 / §3.6 — kiểm riêng

| Luật | Kết quả |
|---|---|
| **INV-1 (§3.4)** — một state container durable, một writer | ✅ `teachReducer` là **writer duy nhất**; `useTeachSession` là **chỗ duy nhất** gọi `teachApi`; component chỉ nhận prop + callback. Nguồn bền là **phiên trên server**: mỗi lần bản nháp đổi (lượt chat · hoàn tác · đóng wizard) → `invalidateQueries` → `HYDRATE`. `HYDRATE` không xoá lượt đang stream (có test). |
| **§3.6 — không `useState` song song trùng state** | ✅ 6 `useState` còn lại đều là state **tạm của giao diện**, không ai khác cần: chữ đang gõ (`TeachChatPanel`), cờ đang kéo file (`TeachFileDrop`), wizard mở/đóng (`TeachWorkflow`), giá trị form **trước khi submit** (`TeachActivatePanel`, `WorkerMembers`). Không có bản sao của dữ liệu bền. |
| `TeachActivatePanel` đặt state trong **render** | ✅ Đúng pattern React chính thống cho "đổi prop ⇒ đặt lại state" — verify Context7 `/websites/react_dev` (`you-might-not-need-an-effect` → *"Better: Adjust state while rendering"*, và `eslint-plugin-react-hooks/set-state-in-render` liệt kê đúng dạng có điều kiện này là **valid**). Không ghi đè chữ người dùng đã gõ. |
| **INV-2 (§3.5)** — một bề mặt sửa op-chain | ✅ Không có bề mặt nào mới; "Xem chi tiết" = wizard hiện có, cùng phiên. |
| `activationReadiness` tính ở 2 chỗ | ✅ Hàm **thuần**, derive — không phải state nhân bản. `TeachWorkflow` xoá `reason` khi `ready` nên không rò chữ "chặn" vào panel kích hoạt. |

---

## 4. Boundary table (đọc CẢ HAI phía, so field-by-field)

| Hợp đồng | Phía A (BE) | Phía B (FE) | Kết quả |
|---|---|---|---|
| Kích hoạt | `routes_teach.activate_taught_workflow` → `{ok, data:{workflow_id, worker_id, schedule_mode, cron}}`; `worker_id` `min_length=1,max_length=64` | `teachApi.activate` → `unwrap`, **ném** khi thiếu `workflow_id`; `String(workflow_id)` trước khi điều hướng | ✅ |
| Lỗi kích hoạt | `workflow_problem(...)` → RFC 9457 `{detail, errors[]{code,detail,pointer}}` | `teachErrorMessage` đọc `detail` \| `detail.detail` + nối `errors[].detail` bỏ trùng | ✅ (đã review ở pass trước; test `teachApi.test.ts`) |
| SSE một lượt | `_sse_frame` phát `delta{text}` · `tool_call{name,summary_vi}` · `draft_updated{fields,version}` · `ask_user{question,options,turn_id}` · `done` = `_DONE_CONTRACT_FIELDS` · `error{error,message_vi}` | `teachApi.streamChat` switch đúng 6 frame, đúng tên field; `ask_user`/`done`/`error` **kết thúc** lượt | ✅ **nay có test ghim** (`teachApi.stream.test.ts`) |
| Bản nháp phiên | `routes_teams_drafts.get_draft` → `{session_id,name,phase,status,analysis,team_proposal,current_graph,activation,trial_results,trial_status,publish_gate_enabled,chat_history,…}` | `TeachDraft` khai đúng tập con đang dùng | ✅ — ⚠️ **không** có kho mẫu ⇒ gốc của F-3 (§9.2); `trial_status` khai mà không đọc (TD-e) |
| Nạp file mẫu | `v2_sample_columns(file, input_name, slot_id, sheet)` → `{ok, data:{filename, columns, row_sample,…}, slot, source_samples}`; `key = slot_id or input_name or filename`; `persist_uploaded_sample` **append theo slot**, replace khi trùng tên file | `teachApi.uploadSample`: `uploadSample` rồi `sampleColumns`, đọc `data.{filename,columns,row_sample[0..2]}` | ✅ **sau patch F-3** (slot = tên file). FE **bỏ** `response.slot`/`source_samples` — chính chỗ che mất việc server đã gộp slot |
| Thành viên nhân viên số | `GET /workers/{id}/members` → **phẳng** `{worker_id, members[], count, has_roster, can_manage}`; `POST` → `_view` (201/200 idempotent); `DELETE …/{member_id}` → `{id, worker_id, revoked, revoked_at}` | `workerMembersApi.{list,add,revoke}`; `list` map `can_manage`→`canManage`, `has_roster`→`hasRoster`, mảng non-array ⇒ `[]` | ✅ field-by-field khớp (`membership_store.MEMBER_COLS` + `member_label`); thu hồi theo **`member.id` trên path**, đúng lý do "một người giữ nhiều vai trò" |
| Quyền sửa thành viên | `workers.read` để xem · `workers.write` + `_can_manage` (owner/manager/`owner`-role/`workers.admin`) để sửa | `canManage` ẩn biểu mẫu + nút thu hồi; BE vẫn là cổng thật | ✅ fail-closed: `can_manage` thiếu ⇒ `Boolean(undefined)` = `false` |
| Route FE ↔ `App.tsx` | — | `matchRoutes` đo thật | ✅ `/workflows/new`→teach · `/workflows/new/:sid`→teach · `/workflows/drafts`→TeamCreate · `/workflows/wf-42`→WorkflowDetail · `/workflows/wf-42/detail`→ActivatedDetail · `/workflows/wf-42/run`→WorkflowRun · `/teams/new`, `/teams/:sid`, `/teams/workflows/:id` → redirect. ⚠️ `/workflows/new/run` → `/workflows/:id/run` (TD-f) |

**Trace một giá trị E2E (ngoài cụm):** `worker_id` — body FE (`TeachActivatePanel` radio → `ActivateInput.worker_id`)
→ `teachApi.activate` → `TeachActivateBody` → `_assert_worker_assignable` (scoped read, cross-tenant ⇒ `None` ⇒ 422)
→ `routes_teams_activate.activate` → `_bind_workflow_owner` (`UPDATE … WHERE id=? AND tenant_id=?`, `rowcount != 1` ⇒ raise + hạ `draft`)
→ `SELECT worker_id FROM workflows` khớp. Chạy thật: `test_routes_teach.py` **9 passed**.

---

## 5. Bảo mật (§8.6 bước 5 · §9)

| Mục | Kết quả |
|---|---|
| Auth default DENY | ✅ Mọi route trong phạm vi có dependency: `/teach/{sid}/activate` → `current_principal` (**cùng** mức với `/teams/{sid}/activate` nó bọc — không hạ cổng nào); `/workers/{id}/members` → `require_permission("workers.read"/"workers.write")`. FE `RequireAuth` chặn mọi trang. |
| Gọi hàm vòng qua `Depends` | ✅ Đã kiểm: `canonical_errors` **thuần khai báo**, và `routes_teams_activate.activate` dùng `Depends(current_principal)` chứ không `require_permission` ⇒ gọi trực tiếp **không** bỏ qua permission nào. Principal truyền đúng người gọi. |
| Quyền gán chủ | ✅ `_assert_worker_assignable` đi qua **đúng cổng** của `GET /workers/{id}` (`allowed_read_tenants` + `roster_store.get_worker(viewer_sub, is_admin)`) ⇒ id mò được của tenant khác trả `None` y như 404; `archived` ⇒ 422. Thứ tự **kiểm trước khi kích hoạt** nên không để lại quy trình published vô chủ; lỗi gắn chủ ⇒ hạ `draft` rồi mới raise. |
| SQL | ✅ Tham số hoá (`store._exec` đổi `?`→`%s`), `tenant_id` nằm trong `WHERE` của cả `_bind_workflow_owner` và `_revert_to_draft`. Không f-string query. |
| Audit | ✅ `_record_audit(tenant, sid, p, "teach_activate", "activate", after_state={workflow_id, worker_id})` + audit sẵn có của `activate` + `store.audit` cho `worker.member.{granted,revoked}`. |
| Path traversal / object key | ✅ `source_sample_prefix` **băm sha256** `source_name` và `quote(..., safe='')` tenant/session ⇒ slot do client đặt (kể cả tên file sau patch F-3) **không** vào được đường dẫn thật; `sanitize_sample_filename` (`Path(name).name` + chặn `..`/dot/`/`) vẫn gác tên file. `sampleSlotId` thêm một lớp: bỏ phần path + ký tự điều khiển, cắt 200 (< 240 BE chặn). |
| Rò dữ liệu ra UI | ✅ `member_label` do BE giải (không render `ou_…` thô); chữ lỗi hiện cho người dùng là copy Việt do BE soạn, không phải output model chưa verify. |
| Không mint credential trong E2E | ✅ `apiCall` dùng **chính** cookie phiên + CSRF double-submit của app thật, không `context.request`, không dev-auth. `AGENTOS_DEV_AUTH` không xuất hiện trong lane này. |
| Secret/PII scan | ✅ `scripts/secret-scan.sh` trên 8 file tôi tạo/sửa: **BLOCK=0 WARN=0 INFO=0 — CLEAN**. Fixture e2e là CSV **tổng hợp** sinh tại chỗ, tiền tố `e2e-ui-`, không có dữ liệu khách hàng. |
| Bề mặt mới cần guard | ✅ Không thêm bề mặt hội thoại mới (`/teams/{sid}/chat` đã có) ⇒ registry `CONVERSATIONAL_SURFACES` không đổi. |

---

## 6. Code health (§6) · a11y · token (§3.7)

| Gate | Kết quả |
|---|---|
| LOC budget | `teachApi.ts` 407 · `useTeachSession.ts` 293 · `teachReducer.ts` 253 · `teachDraftModel.ts` 252 · `routes_teach.py` 217 (route 400) · `.tsx` lớn nhất `WorkerMembers` 234 / `TeachActivatePanel` 215 / `TeachDraftPanel` 207 (budget 300) · `AppShell.tsx` 86 · `nav.ts` 67 · test lớn nhất `e2e/teach.spec.ts` 516 (e2e), unit lớn nhất 222 (budget 800) — **không file nào vượt** |
| `npm run check:fe` (lint + tsc + tsc e2e) | **PASS** (eslint `--max-warnings=0`) |
| Raw palette | **0** (grep 22 họ màu × 14 prefix trên toàn phạm vi) |
| Raw `fetch` / `as any` trong `src/` | **0** |
| Token tồn tại | ✅ Mọi semantic class dùng trong code mới có khai trong `styles.css @theme` / utility class (`.bg-gradient-ai`, `.glow-ai`, `.ao-rise`) |
| a11y | ✅ `<label htmlFor>` ↔ `id` đủ cặp (`teach-message`, `teach-sample-files`, `teach-wf-name`, `teach-freq`, `teach-time`, `member-ref`, `member-role`, `teach-owner-*`); radio group trong `fieldset`/`legend`; nút chỉ-icon có `aria-label` (nút thu hồi nêu cả vai trò + tên); `section aria-label` cho 4 khung; `aria-live="polite"` cho ghi chú công cụ + câu hỏi lại; `focus-visible:ring` trên mọi control tự style; bảng xem trước có `<caption class="sr-only">` + `scope="col"`. **Không có modal/drawer** ⇒ không cần focus trap (wizard chiếm toàn trang, không phải overlay). Còn TD-b (live region cho transcript). |
| `scripts/lint-guardrails.sh` (toàn repo) | **FAILED: 1 error, 61 warning** — lỗi **không thuộc lát này**: `services/api/routes_sessions.py` 405 LOC > 400 (HEAD: 377 ⇒ do lát **BYOT/O-5** làm phình). 61 warning = y như baseline pass trước. Xem §10. |

---

## 7. Tech freshness (Context7 + version resolve thật)

`npm ls --depth=0` trên cây thật:

| Dep | Cài đặt | Context7 | Kết luận |
|---|---|---|---|
| `react` / `react-dom` | **19.3.0** | `/websites/react_dev` — "adjust state while rendering" là pattern **được khuyến nghị** (và `set-state-in-render` lint coi dạng có điều kiện là **valid**) | ✅ `TeachActivatePanel` đúng API hiện hành, không deprecated |
| `react-router-dom` | **6.30.6** | `/websites/reactrouter_6_30_3` — `NavLink` khớp **tiền tố** mặc định, `end` = khớp chính xác, active ⇒ tự gắn `aria-current="page"` | ✅ Xác nhận F-1; bản patch dùng `Link` + `aria-current` tự đặt. **v7 đã có** (`/remix-run/react-router` 7.9.x) nhưng nâng là **breaking** (framework mode, `future` flags) ⇒ **không** nâng trong lượt review; app vẫn in 2 future-flag warning (`v7_startTransition`, `v7_relativeSplatPath`) — nợ nâng cấp thuộc lát khác |
| `@tanstack/react-query` | **5.102.8** | v5 hiện hành | ✅ Object-syntax `useQuery({queryKey, queryFn, enabled, staleTime})`, `useMutation({mutationFn, onSuccess})`, `mutation.isPending` (v5, không còn `isLoading`), `invalidateQueries({queryKey})` — không dùng API đã bỏ |
| `@playwright/test` | **1.60.0** | `describe.serial` *"discouraged"* nhưng **không** deprecated, 1.60 vẫn hỗ trợ | ✅ File có docstring nêu lý do cần serial (một phiên liền mạch, một `page`) — đã ledger ở pass trước, giữ nguyên |
| `@testing-library/react` | **16.3.3** | — | ✅ `renderHook` dùng trong test mới có sẵn ở v16 |
| `vitest` / `typescript` / `tailwindcss` | 3.2.7 / 5.9.3 / 4.3.3 | — | ✅ Tailwind v4 `@theme` đúng cách khai token |

---

## 8. Scope completeness (O-1 · O-2 · O-3 UI · O-7)

| Outcome | Deliverable | TT | Bằng chứng |
|---|---|---|---|
| **O-1** | Hội thoại là bề mặt chính, tạo phiên từ câu đầu | ✅ | `TeachChatPanel` + `useTeachSession.ensureSession`; mã phiên lên URL (`replace`) nên F5/Back giữ việc |
| O-1 | Kéo file mẫu ⇒ hiện **tên cột + dòng thật** | ✅ | `TeachFileDrop` + `teachApi.uploadSample` (2 bước: lưu slot → đọc cột); **sau patch F-3** slot không còn đè nhau |
| O-1 | Hỏi lại / trả lời nhanh / hoàn tác | ✅ | frame `ask_user`, chip `options`\|`suggestions`, `undoTurn` (có test) |
| O-1 | Chạy thử ra phán quyết + cổng kích hoạt nói lý do | ✅ | `trialView` / `activationReadiness` (allow-list, lạ-hoặc-thiếu ⇒ chặn) |
| O-1 | Kích hoạt **bắt buộc** chọn nhân viên số chủ, gợi ý theo bộ phận | ✅ | `TeachActivatePanel` (nút khoá + nói lý do) ↔ `routes_teach` chặn lần hai; `teachOwners` nhóm "gợi ý theo bộ phận của bạn" |
| O-1 | Quy trình xuất hiện ở "Chạy quy trình" | ✅ | `onActivated` → `/workflows/:id`; e2e `O-1 · sửa điều kiện bằng lời ⇒ kích hoạt ⇒ …` |
| **O-2** | "Xem chi tiết" mở **wizard hiện có** trên CÙNG phiên, đóng ⇒ hội thoại thấy ngay | ✅ | `TeachWorkflow` → `WizardFlow(sessionId)` + `onExit → refreshDraft` |
| O-2 | Sửa ở form phản ánh vào chat và ngược lại | ✅ (unit) / ⏳ (cụm) | Cơ chế: một phiên server + `HYDRATE`; chứng minh qua Playwright là **stage E2E** (không chạy ở lượt này — cần cụm) |
| **O-3 (UI)** | Màn "Người được giao" trong hồ sơ nhân viên số | ✅ | `WorkerMembers` trong `WorkforceWorker`; thêm **người**/**bộ phận** × 3 vai trò; thu hồi theo id |
| O-3 (UI) | Fail-loud: đọc lỗi ≠ "chưa giao ai" | ✅ | nhánh `isError` riêng, có test ghim |
| O-3 (UI) | Không có quyền ⇒ chỉ xem | ✅ | `canManage` ẩn form + nút, nói rõ "chỉ có quyền xem" |
| O-3 | "người ngoài không thấy / không chạy được" | — | **Ngoài phạm vi UI** — thuộc lát quyền (`v3-teach-byot-perm-done.md`) |
| **O-7** | Nav + mọi link nội bộ bỏ `/teams/*`, link cũ redirect | ✅ | grep: `/teams` chỉ còn trong 4 route **redirect** của `App.tsx`; e2e có test riêng cho từng redirect |
| O-7 | `API /teach/*` | ⚠️ **một phần, đúng theo thiết kế lát** | Chỉ `activate` chuyển sang `/teach/*` (đó là cổng **duy nhất** ghi `workflows.worker_id`). Chat/undo/draft/upload/trial vẫn `/teams/*`, `/v2/setup/teams/*`. Handoff FE nói rõ *"O-7 chỉ nói về route [FE]"*, và cột **Chứng minh** của O-7 trong spec cũng chỉ yêu cầu *grep 0 route `/teams` trong ui-v2* ⇒ **đạt exit gate đã viết**. Nếu B muốn đổi tên cả bề mặt API thì là một lát riêng (§9.3) |
| O-7 | `workflows.worker_id IS NULL = 0` cho quy trình published | — | **Ngoài phạm vi UI** — AD-3 / TB-5 backend |

### Nợ ghi sổ (đề xuất — tôi **không** sửa `docs/techdebt/TECHDEBT.md` theo yêu cầu)

| ID | Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|---|
| TD-a | P3 | ui | `WorkerPanels.tsx:69` · `Workflows.tsx:24` · `Workforce.tsx:155` còn chỉ người dùng «Sang tab "Tạo quy trình"» — tab nay tên "Dạy việc" | Đổi copy theo `lib/nav.ts` (hoặc đọc nhãn từ `NAV_ITEMS` để không lệch lần sau) |
| TD-b | P3 | ui | Transcript hội thoại dạy việc không có live region ⇒ trình đọc màn hình không nghe câu trả lời | `role="log"` + `aria-live="polite"` thông báo **khi lượt chốt** (không đọc từng mảnh stream) |
| TD-c | P3 | ui | Thu hồi thành viên: một cú bấm, không xác nhận | Hỏi xác nhận (BE soft-delete nên có thể thêm "hoàn tác") |
| TD-d | P3 | ui | Ứng viên chủ `limit: 200`, không phân trang/tìm kiếm ⇒ cắt im lặng | Thêm ô tìm kiếm + nói rõ khi bị cắt |
| TD-e | P3 | ui | `TeachDraft.trial_status` (phán quyết persist theo mode) khai mà không đọc ⇒ mở lại phiên phải chạy thử lại | Đọc `trial_status.latest` trong `HYDRATE` (giữ allow-list fail-closed) |
| TD-f | P3 | ui | `/workflows/new/run` hoà điểm với `/workflows/:id/run` (đo thật bằng `matchRoutes`) | Nếu từng có `session_id == "run"`: đặt `/workflows/new/:sessionId` trước, hoặc chặn ở `isValidSessionId` |
| TD-g | P2 | ui | `TeamCreate.tsx` còn nhánh `isNew`/`sessionId` không route nào tới; `TeamCreate.routing.test.tsx` ghim bảng route không có trong `App.tsx` | Chờ B (§9.1) rồi xoá nhánh chết + viết lại bảng route của test theo `App.tsx` |
| TD-h | P1 | ui | 33 test FE đỏ **có sẵn trên HEAD** (`authToken` 10, `Login` 11, `TeamCreate.routing` 7, `apiAuth` 1, `Step5Activated.flow` 2, `WorkflowRun.upload` 2) — nguyên nhân chung: data-router (`createMemoryRouter`) + `undici` `RequestInit: Expected signal … AbortSignal` trong jsdom hiện tại | Nâng/ghim môi trường test (node/jsdom/undici) hoặc chuyển các test này sang `MemoryRouter`+`Routes` (cách tôi đã dùng cho test mới). **Đã chứng minh pre-existing** bằng worktree HEAD sạch |

---

## 9. CẦN B QUYẾT (không phải lỗi code)

**9.1 — `WizardEntry` (vào bằng file, step 1) còn cần một cửa không?**
Sau O-7, `TeamCreatePage` chỉ còn ở `/workflows/drafts`, nên nhánh `isNew` (`WizardEntry`) và nhánh
`WizardFlow` của trang đó **không route nào tới được**. Luồng người dùng vẫn đủ (nút "Tạo quy trình
mới" và "Tiếp tục thiết lập" đều mở trang **Dạy việc**, đúng tinh thần "hội thoại là bề mặt chính;
wizard là biểu mẫu dự phòng"). Hai lựa chọn:
- **(a) Bỏ hẳn** — xoá 2 nhánh chết trong `TeamCreate.tsx` + viết lại bảng route trong
  `TeamCreate.routing.test.tsx` theo `App.tsx` (vài test sẽ phải đổi nghĩa hoặc chuyển sang
  `TeachWorkflow`). Gọn nhất, khớp spec.
- **(b) Giữ một cửa "bắt đầu từ file"** — cần thêm route (vd `/workflows/new/upload`) và một chỗ
  trong IA. Đây là **thêm bề mặt**, spec chưa nêu ⇒ cần B.
Tôi **không** tự chọn: cả hai đều đổi bề mặt người dùng.

**9.2 — Bản nháp phiên có nên trả về kho file mẫu?**
`GET /v2/setup/teams/{id}` **không** trả `sample_columns`/`upload_bindings` (đã đọc toàn bộ
projection), nên mở lại phiên thì khung "File mẫu" **trắng** dù phiên đã có file — tức bằng chứng
grounding (tên cột, dòng thật) biến mất khỏi mắt người dùng. Patch F-3 đã chặn hậu quả **nguy hiểm**
(đè/gộp nguồn), nhưng không khôi phục được hiển thị vì **thiếu field ở BE**. Thêm field là **hợp đồng
API mới** ⇒ ngoài quyền của lượt review. Đề xuất: thêm `uploaded_samples: [{slot, filename, columns}]`
vào projection (dùng lại `sample_source_binding.read_uploaded_samples` + `public_source_samples`,
không bảng mới), rồi `HYDRATE` nạp vào `state.samples`.

**9.3 — Đổi tên cả bề mặt API sang `/teach/*`?**
Yêu cầu O-7 viết "API `/teach/*`" nhưng cột Chứng minh chỉ đo route FE. Hiện chỉ `activate` nằm ở
`/teach/*`. Nếu B muốn `chat`/`undo`/`draft`/`trial`/`upload` cũng đổi tên: đó là một lát riêng
(đụng `routes_teams_chat`, `routes_v2_setup*`, BFF allowlist, Cowork client) — **không** nên nhét vào
lát UI này.

---

## 10. BLOCKER COMMIT — thuộc lát khác, cần xử trước khi commit nhánh

`bash scripts/lint-guardrails.sh` ⇒ **FAILED: 1 error(s), 61 warning(s)**:

```
BLOCKED: services/api/routes_sessions.py (405 LOC > 400 budget; no legacy baseline)
```

Không thuộc phạm vi tôi review. Đo thật: HEAD **377** LOC → working tree **405**; `git diff` cho thấy
phần thêm là `_resume_shifts_awaiting_login` + `resume_shifts_awaiting_login` ⇒ **lát BYOT / O-5**
(`v3-teach-byot-byot-done.md`). `.githooks/pre-commit` bước C sẽ **chặn commit** cả nhánh. Cách xử
đúng khuôn §6.2: tách phần resume sang module riêng (đã có `routes_sessions_resume.py` — chuyển nốt
hàm bọc), **không** thêm dòng baseline cho một file vừa phình. Người sửa: chủ lát BYOT.

---

## 11. Test thật (output trong phiên này)

```
# FE gate
$ cd services/ui-v2 && npm run check:fe
> eslint src --max-warnings=0      → (không output)
> tsc --noEmit                     → (không output)
> tsc -p tsconfig.e2e.json         → (không output)        PASS

# FE unit — BASELINE (trước patch, working tree như nhận)
 Test Files  6 failed | 41 passed (47)
      Tests  33 failed | 425 passed (458)

# FE unit — SAU 5 patch + 4 file test mới
 Test Files  6 failed | 45 passed (51)
      Tests  33 failed | 446 passed (479)
#            ^^^^^^^^^ đỏ KHÔNG tăng, vẫn đúng 6 file cũ:
#   authToken(10) · apiAuth(1) · Login(11) · WorkflowRun.upload(2)
#   · Step5Activated.flow(2) · TeamCreate.routing(7)

# Pre-existing đỏ — CHỨNG MINH trên worktree HEAD sạch (rules §10)
$ git worktree add --detach tmp/wt-head HEAD && npx vitest run \
    src/pages/TeamCreate.routing.test.tsx src/components/wizard/Step5Activated.flow.test.tsx
 ❯ Step5Activated.flow.test.tsx (2 tests | 2 failed)
 ❯ TeamCreate.routing.test.tsx  (9 tests | 7 failed)
# ⇒ y nguyên trên HEAD ⇒ nhánh KHÔNG thêm net-new failure. (worktree đã xoá)

# Test mới của reviewer
$ npx vitest run src/components/AppShell.nav.test.tsx                  → 4 passed
$ npx vitest run src/pages/ActivatedWorkflowDetail.nav.test.tsx        → 2 passed
$ npx vitest run src/components/teach/useTeachSession.test.tsx         → 7 passed
$ npx vitest run src/lib/teachApi.stream.test.ts                       → 8 passed

# ĐỎ-KHI-GỠ (gỡ từng bản sửa rồi chạy lại, sau đó restore)
F-1  → expected [ 'Chạy quy trình', 'Dạy việc' ] to deeply equal [ 'Dạy việc' ]   (2 đỏ)
F-2  → expected '/workflows/wf-42/detail' to be '/workflows/wf-42'                (1 đỏ)
F-3  → expected [ 'upload_1' ] to deeply equal [ 'so-ke-toan.csv' ]               (3 đỏ)
       expected [ 'upload_1', 'upload_2' ] to deeply equal [ 'sao-ke.csv', 'sao-ke.csv' ]

# Python (PG-only, không xdist, từng file)
services/tests/test_routes_teach.py                      9 passed, 1 warning in 5.56s
services/tests/test_v2_setup_wrapper_form_forwarding.py  2 passed in 2.83s
services/tests/test_team_composer.py                    16 passed in 6.89s

# Xếp hạng route — đo thật bằng matchRoutes (không suy đoán)
/workflows/new        → /workflows/new            /workflows/wf-42        → /workflows/:id
/workflows/new/tsess_1→ /workflows/new/:sessionId  /workflows/wf-42/detail → /workflows/:workflowId/detail
/workflows/drafts     → /workflows/drafts          /workflows/wf-42/run    → /workflows/:id/run
/teams/new            → /teams/new                 /teams/tsess_1          → /teams/:sessionId
/workflows/new/run    → /workflows/:id/run   ⚠️ (TD-f)

# Secret scan (8 file reviewer tạo/sửa)
BLOCK=0  WARN=0  INFO=0   CLEAN

# Code health toàn repo
bash scripts/lint-guardrails.sh → FAILED: 1 error(s), 61 warning(s)
  (lỗi duy nhất = routes_sessions.py của lát BYOT — §10)
```

**KHÔNG chạy Playwright** (cần cụm kind) — đúng yêu cầu. Lane `teach` (project `teach`,
`dependencies: ["kb-auth"]`, timeout 900s) chỉ được đọc, không chạy.

---

## 12. File reviewer đã sửa / thêm

| File | Loại | Vì sao |
|---|---|---|
| `services/ui-v2/src/lib/nav.ts` | sửa (+`activeNavPath`) | F-1 — luật chung "tiền tố khớp dài nhất", đặt ở nguồn duy nhất của danh sách tab |
| `services/ui-v2/src/components/AppShell.tsx` | sửa (`NavLink`→`Link` + `aria-current`) | F-1 — **ngoài FILES được giao**, nêu rõ ở §2(b) lưu ý 1: đây là chỗ ở generic duy nhất của trạng thái nav |
| `services/ui-v2/src/pages/ActivatedWorkflowDetail.tsx` | sửa (1 đích điều hướng) | F-2 |
| `services/ui-v2/src/components/teach/useTeachSession.ts` | sửa (+`sampleSlotId`, bỏ slot theo số đếm) | F-3 |
| `services/ui-v2/src/pages/Overview.tsx` | sửa (1 nhãn) | F-6 |
| `services/ui-v2/src/components/AppShell.nav.test.tsx` | **mới** (68 LOC) | ghim F-1 |
| `services/ui-v2/src/pages/ActivatedWorkflowDetail.nav.test.tsx` | **mới** (77 LOC) | ghim F-2 |
| `services/ui-v2/src/components/teach/useTeachSession.test.tsx` | **mới** (132 LOC) | ghim F-3 |
| `services/ui-v2/src/lib/teachApi.stream.test.ts` | **mới** (157 LOC) | F-4 — cổng cho biên SSE |

**KHÔNG đụng:** `docs/techdebt/TECHDEBT.md` · `docs/specs/**` · `App.tsx` · `lib/api.ts` ·
`teachApi.ts` · `teachReducer.ts` · `teachDraftModel.ts` · `TeachDraftPanel.tsx` ·
`routes_teach.py` · `routes_v2_setup_build.py` · `routes_teams_propose.py` · test Python ·
`e2e/teach.spec.ts` · `playwright.config.ts` · cụm kind. Không commit, không push.

**Drift check (§13.4):** `git status -- services/ui-v2` — 5 file sửa + 4 file test mới, mỗi file
trace về đúng một finding ở §1. Không cờ mới, không tham số mới, không endpoint/trang/tab mới.
Worktree baseline của tôi (`<repo>/tmp/wt-head`) đã xoá; không còn file tạm.

> ⚠️ `git worktree list` còn **hai** worktree ở `/private/tmp/wt-head` và
> `/private/tmp/wt-rev-byot` — **không phải của tôi** (phiên review song song, cùng commit
> `39bce9d`). Tôi **không** xoá chúng: có thể đang được dùng. Chủ phiên đó nên dọn
> (`git worktree remove --force /tmp/wt-head`, `… /tmp/wt-rev-byot`) trước khi commit.
