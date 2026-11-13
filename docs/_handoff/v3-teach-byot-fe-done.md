# v3-teach-byot — stage 1 · agent `teach-fe` — DONE report

> Spec: `docs/specs/v3-teach-byot.html` (B duyệt 2026-10-17 18:21) · Outcome **O-1 · O-2 · O-7 (Portal)** + màn thành viên (O-3 phần UI)
> Nhánh `feat/v3-golden2-leave-cowork` · repo `…/aix-bo/agentos.git` (đã verify `git remote get-url origin`)
> KHÔNG commit, KHÔNG push (đúng yêu cầu). Không chạm cluster `kind-ho-agentops`, repo `frt-aix-bo`, `docs/architecture/**`.

## 1. Vị trí (rules §13.1.1) — thành phần harness + file

| Việc | Thành phần harness (§0) | File |
|---|---|---|
| Dạy việc chat-first (Portal) | **Context** (ground bản nháp bằng dữ liệu thật) + **Orchestration** (phiên dạy → kích hoạt) | `services/ui-v2/src/pages/TeachWorkflow.tsx`, `components/teach/**`, `lib/teachApi.ts` |
| Kích hoạt bắt buộc có nhân viên số chủ | **Governance** (ownership = cửa quyền của O-3/O-4) | `services/api/routes_teach.py` |
| Màn thành viên của nhân viên số | **Governance** | `services/ui-v2/src/components/workforce/WorkerMembers.tsx` |

### FILES WRITTEN (không file nào ngoài danh sách này; file dùng chung → §7 IR)

| File | LOC | Budget | Vai trò |
|---|---:|---:|---|
| `services/ui-v2/src/lib/teachApi.ts` | 393 | 500 | typed client phiên dạy + thành viên nhân viên số |
| `services/ui-v2/src/components/teach/teachReducer.ts` | 253 | 500 | **state container durable DUY NHẤT** (INV-1 §3.4) |
| `services/ui-v2/src/components/teach/teachDraftModel.ts` | 174 | 500 | projection thuần: bản nháp → bước · hiểu việc · cổng kích hoạt |
| `services/ui-v2/src/components/teach/teachOwners.ts` | 64 | 500 | gợi ý nhân viên số chủ theo bộ phận (thuần) |
| `services/ui-v2/src/components/teach/useTeachSession.ts` | 266 | 500 | điều phối: reducer + `teachApi` + TanStack Query |
| `services/ui-v2/src/components/teach/TeachChatPanel.tsx` | 158 | 300 | cột hội thoại (SSE) |
| `services/ui-v2/src/components/teach/TeachDraftPanel.tsx` | 197 | 300 | khung bản nháp (hiểu việc · bước · chạy thử) |
| `services/ui-v2/src/components/teach/TeachFileDrop.tsx` | 133 | 300 | kéo thả file mẫu + xem trước cột/dòng thật |
| `services/ui-v2/src/components/teach/TeachActivatePanel.tsx` | 200 | 300 | chọn nhân viên số chủ (BẮT BUỘC) + kích hoạt |
| `services/ui-v2/src/pages/TeachWorkflow.tsx` | 126 | 300 | trang `/workflows/new[/:sessionId]` |
| `services/ui-v2/src/components/workforce/WorkerMembers.tsx` | 234 | 300 | thành viên trong hồ sơ nhân viên số |
| `services/api/routes_teach.py` | 217 | 400 | `POST /teach/{session_id}/activate` (worker_id bắt buộc) |
| `services/tests/test_routes_teach.py` | 271 | 800 | 9 test route-level, PG thật |
| `…/teach/teachReducer.test.ts` · `teachDraftModel.test.ts` · `TeachActivatePanel.test.tsx` · `workforce/WorkerMembers.test.tsx` | 173 · 164 · 144 · 155 | 800 | 47 test FE |

Mọi file **trong budget** (§6.2) — không dùng ratchet baseline.

## 2. Đọc trước khi viết (rules §13.1.2) — ví dụ làm khuôn

| Khuôn đã đọc | Dùng cho |
|---|---|
| `lib/kbApi.ts`, `lib/workforceApi.ts` | module typed-client riêng gọi `lib/http.ts::call` (§3.7 — KHÔNG raw `fetch` trong page/component) |
| `lib/sse.ts::streamSse` | đọc `text/event-stream` qua BFF |
| `git show 54d9eed:services/ui/src/lib/api/teams.ts` (`teamChatStream`) | hợp đồng frame SSE `/teams/{sid}/chat` (v2) — sao đúng vocabulary, không phát minh lại |
| `git show 54d9eed:…/teamCreation/TeamChatDock.tsx` | giao diện hội thoại v2 (transcript · chip · ask_user · undo) |
| `components/wizard/WizardEntry.tsx` | tạo phiên (`from-requirement`) + upload mẫu (`uploadSample` + `sampleColumns`) |
| `components/wizard/WizardFlow.tsx` | wizard dự phòng, mở trên CÙNG phiên |
| `components/workforce/WorkerPanels.tsx` | khuôn một mảng trong hồ sơ nhân viên số |
| `components/kb/FaqEditDialog.test.tsx` | khuôn vitest (import tường minh từ `vitest`, mock module typed-api, assert bằng thuộc tính — repo KHÔNG có `jest-dom`) |
| `services/tests/test_teams_schedule_mode_e2e.py` | khuôn test route-level activate thật trên PG |
| `services/api/routes_teams_activate.py` | logic kích hoạt mà `/teach` **gọi lại** (không chép) |

## 3. Canonical path (rules §13.1.3) — không mở đường thứ hai

- Hội thoại dạy việc: dùng **backend có sẵn** `POST /teams/{sid}/chat` (SSE) + `/chat/undo` (`routes_teams_chat.py`). Không thêm endpoint hội thoại mới.
- Tạo phiên · đọc bản nháp · upload mẫu · chạy thử: dùng **typed client có sẵn** `lib/api.ts` (`fromRequirement`, `getDraft`, `uploadSample`, `sampleColumns`, `trial`); `teachApi` chỉ bọc lại + thêm cái thiếu.
- Kích hoạt: `routes_teach.py` **gọi `routes_teams_activate.activate`** (một hiện thực duy nhất — publish gate, contract validator, lịch chạy, audit giữ nguyên) rồi ghi `workflows.worker_id`.
- Biểu mẫu dự phòng: **`components/wizard/WizardFlow`** hiện có. KHÔNG dựng op-chain surface mới (§3.5 — ui-v2 cố ý không có; ADR `adr-v2-experience-layer-no-opchain-surface`).
- State: **một** `teachReducer` là writer duy nhất; nguồn durable là **phiên trên server**, re-hydrate qua TanStack Query key `["teach","draft",sessionId]`.
- Quyền nhìn nhân viên số khi gán chủ: đọc qua `roster_store.get_worker` + `ho_access.allowed_read_tenants` — **đúng cổng** `GET /workers/{id}` dùng (`routes_workers._read_scope`), nên hai bề mặt không lệch.

## 4. Hợp đồng ở biên (rules §13.1.4 · §8.5) — đã đọc CẢ HAI PHÍA

| Hợp đồng | Phía server (đã đọc) | Phía FE (đã viết) | Khớp |
|---|---|---|---|
| Lượt hội thoại SSE | `routes_teams_chat.py::_chat_event_stream` — `delta{text}` · `tool_call{name,summary_vi}` · `draft_updated{fields,version}` · `ask_user{question,options,turn_id}` · `done{reply,analysis_changed,suggested_replies,clarifying_questions,mock,turn_id}` · `error{error,message_vi}` | `teachApi.streamChat` switch đúng 6 event, `ask_user`/`done`/`error` là frame KẾT THÚC | ✅ |
| Hoàn tác | `POST /teams/{sid}/chat/undo` `{turn_id}` → `{ok, analysis}` | `teachApi.undoTurn` | ✅ |
| Bản nháp | `routes_teams_drafts.py::get_draft` → `{ok,data:{session_id,name,phase,status,analysis,team_proposal,current_graph,chat_history,trial_results,trial_status,publish_gate_enabled,activation}}` | `TeachDraft` + `unwrap()` bóc `{ok,data}` | ✅ |
| Thẻ bước | `team_compose._card_from_spec` → `{id,name,skill_type,mission,config_draft,sources?}` | `TeachSkillCard` + `draftSteps` | ✅ |
| Phán quyết chạy thử | `trial_runner` → `{overall_status,mode,real_pass,any_simulated,results[{skill_id,skill_name,status,output_summary,error}],blocking,not_ready}` | `TeachTrialVerdict` + `trialView` | ✅ |
| File mẫu | `sampleColumns` → `{ok,data:{filename,columns[],row_sample[]}}` (`types.ts::SampleColumnsData`) | `TeachSamplePreview{slot,filename,columns,rows}` | ✅ |
| Ứng viên chủ | `GET /workers` → `{items:[Worker],next_cursor,has_more}` | **tái dùng** `workforceApi.listWorkers` + type `Worker` (không khai lại) | ✅ |
| Kích hoạt | `POST /teach/{sid}/activate` `{worker_id*,workflow_name,schedule_mode,schedule}` → `{ok,data:{workflow_id,worker_id,schedule_mode,cron,…}}` | `teachApi.activate`, ném khi thiếu `workflow_id` | ✅ (cả hai phía trong lát này) |
| Thành viên — đọc | `routes_worker_members.py::list_worker_members` → `{worker_id, members:[_view], count, has_roster, can_manage}` | `workerMembersApi.list` đọc `members` + `can_manage` + `has_roster` | ✅ **đã sửa** (xem §6 "Lỗi biên đã bắt") |
| Thành viên — một dòng | `_view()` = cột bảng `worker_members` (`id`, `worker_id`, `member_kind`, `member_ref`, `role`, `granted_by`, `granted_at`, `revoked_at`) **+ `member_label`** (backend giải `ou_…` → tên bộ phận tiếng Việt) | `WorkerMember` khai đúng, UI render `member_label` (fallback `member_ref`) | ✅ |
| Thành viên — thêm | `POST /workers/{id}/members` body `{member_kind, member_ref, role}` (`extra="forbid"`), **201**, idempotent | `workerMembersApi.add` gửi đúng 3 field | ✅ |
| Thành viên — thu hồi | `DELETE /workers/{id}/members/{member_id}` — **id trên path, KHÔNG body**, soft-delete | `workerMembersApi.revoke(workerId, memberId)` | ✅ **đã sửa** |
| Enum thành viên | `migrations/worker_members.py` — `MEMBER_KINDS=("user","org_unit")`, `MEMBER_ROLES=("owner","user","approver")` | type `MemberKind` / `MemberRole` khớp từng giá trị | ✅ |
| Mã phiên trên URL | `teams_session_store.create_session` → `ts_<hex12>` | `isValidSessionId` `/^[A-Za-z0-9_-]+$/` | ✅ |
| BFF proxy | `services/bff/src/proxy.ts` — `/bff/api/*` → core, chỉ chặn `/auth/login` + `/metrics`; relay nguyên dòng khi `accept: text/event-stream` | `lib/http.ts` BASE `/bff/api`, `lib/sse.ts` gửi `Accept: text/event-stream` | ✅ `/teach/*`, `/teams/*/chat`, `/workers/*/members` đều đi qua |

**Trace một giá trị E2E:** `worker_id` được trace xuyên biên trong `test_routes_teach.py::test_activate_writes_workflows_worker_id` — FE body → route `/teach` → `routes_teams_activate.activate` → `UPDATE workflows` → `SELECT worker_id FROM workflows` khớp. (E2E qua ingress kind là stage 2 của orchestrator.)

## 5. Quyết định tự chọn (Autonomous Decisions)

1. **Tên quy trình khi tạo phiên từ hội thoại**: cắt dòng đầu của câu mô tả đầu tiên (≤80 ký tự, `nameFromFirstMessage`), vì `from-requirement` bắt buộc có `name`. Người dùng sửa lại ở ô "Tên quy trình" khi kích hoạt.
2. **Lane chạy thử**: `publish_gate_enabled` của phiên quyết định — bật ⇒ chạy **thật** (`mode=real`), tắt ⇒ `sample`. Lý do: để cổng kích hoạt ở FE và cổng ở backend không nói hai điều khác nhau (tránh FE xanh → backend 4xx).
3. **Gợi ý nhân viên số chủ**: khớp **khối chức năng** — phần trước `.` của `groups` trong `/auth/me` (`finance.tax_lead`) với phần trước `-` của `org_unit.slug` (`finance-reconciliation`). `/auth/me` KHÔNG trả org_unit nên đây là tín hiệu thật gần nhất; là **gợi ý sắp xếp**, không tự chọn, và không bao giờ ẩn ứng viên nào.
4. **Client thành viên nằm trong `lib/teachApi.ts`** (export riêng `workerMembersApi`) thay vì `lib/workforceApi.ts`: `workforceApi` ngoài FILES TO WRITE của lát này. Dọn về `workforceApi` khi O-3 hoàn tất ⇒ **ghi nợ TD bên dưới**.
5. **Kiểu dữ liệu đặt ở `lib/teachApi.ts`** (component import xuống lib) thay vì `components/teach/teachTypes.ts`, để không có lib import ngược từ components.
6. **Nhân viên số `archived` bị loại khỏi danh sách chọn ở FE** dù backend đã chặn — không để người dùng bấm vào một lựa chọn chắc chắn lỗi (backend vẫn là cổng, FE chỉ là UX).
7. **Test tự gắn router `/teach`** nếu `app.py` chưa include (idempotent) — để test chạy độc lập trước khi IR-1 được áp, và không nhân đôi route sau khi áp.
8. **Quyền sửa danh sách thành viên đọc từ `can_manage` của backend**, không tự suy từ role ở FE: không có quyền ⇒ ẩn biểu mẫu + nút thu hồi (backend vẫn là cổng thật). Lý do: FE suy quyền là cách chắc nhất để hai bên lệch nhau.

## 6. Kết quả — exit gate

```
# Backend (PG-only)
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL .venv/bin/python -m pytest services/tests/test_routes_teach.py -n 2 -q
→ 9 passed  (chạy 5 lần: 4 lần xanh, 1 lần lỗi hạ tầng — xem "Nhiễu do chạy song song")

# FE (Node 20)
PATH=$HOME/.nvm/versions/node/v20.20.2/bin:$PATH
npm run check:fe            → lint (eslint --max-warnings=0) + check:ts + check:e2e: PASS (0 lỗi)
npx vitest run src/components/teach src/components/workforce/WorkerMembers.test.tsx
                            → 47 passed (4 file)
npm run test (toàn bộ ui-v2) → 448 passed (46 file) — không regression
node scripts/lint-copy-jargon.mjs → OK, 0 chuỗi hiển thị chứa jargon (189 file)
wc -l (bảng §1)             → mọi file trong budget §6.2
```

### Lỗi biên đã bắt và sửa (rules §8.5 — đọc CẢ HAI PHÍA)

Khi agent `perm` ship `services/api/routes_worker_members.py`, tôi đọc lại cả hai phía và tìm **3 chỗ lệch** mà test mock của tôi KHÔNG bắt được (test mock hai phía rời sẽ xanh trong khi người dùng không dùng được — đúng loại lỗi §8.5 cảnh báo):

| # | Lệch | Hậu quả nếu không sửa | Đã sửa |
|---|---|---|---|
| 1 | Tôi đọc `items`/`data`; backend trả **`members`** | `list` luôn trả `[]` ⇒ màn luôn hiện "Chưa giao cho ai" **dù đã giao** (silent-wrong về quyền) | `workerMembersApi.list` đọc `members` |
| 2 | Tôi `DELETE /members` + body; backend là `DELETE /members/{member_id}` | Thu hồi 404/405, không bao giờ thu hồi được | `revoke(workerId, memberId)` theo path |
| 3 | Tôi render `member_ref`; backend cấp `member_label` | Quản lý thấy `ou_3f91c2` thay vì "Bộ phận Đối soát" | render `member_label` (fallback `member_ref`) |

Thêm: backend trả `can_manage` ⇒ không có quyền thì **ẩn** biểu mẫu + nút thu hồi (backend vẫn là cổng). Test mới `"không có quyền sửa (can_manage=false) ⇒ chỉ xem"` chốt hành vi này.

### Test đỏ-khi-gỡ (đã CHỨNG MINH bằng cách gỡ bản sửa rồi hoàn nguyên)

| Bản sửa bị gỡ | Test đỏ |
|---|---|
| `_bind_workflow_owner` + `_assert_worker_assignable` trong `routes_teach.py` | 4 đỏ: `test_activate_writes_workflows_worker_id`, `test_unknown_worker_id_is_422_and_publishes_nothing`, `test_cross_tenant_worker_is_422`, `test_archived_worker_is_422` |
| `ownerReady` trong `TeachActivatePanel` + luật `trialStale` trong `activationReadiness` | 2 đỏ (TeachActivatePanel.test.tsx + teachDraftModel.test.ts) |

Đã hoàn nguyên bản gốc và chạy lại: 9/9 + 47/47 xanh.

### Nhiễu do chạy song song (không phải lỗi của lát này — có bằng chứng)

Một lần chạy `pytest … -n 2` trả `2 failed, 2 passed, 5 errors` (lỗi ở tầng **fixture**, không phải assertion). Ngay sau đó 4 lần chạy liên tiếp đều `9 passed`. Nguyên nhân đã kiểm bằng `ps -ax`: **các agent song song đang chạy pytest trên CÙNG PostgreSQL test** (`test_session_run_gate_contract.py -n 0` và một batch `test_intent_*` + `test_rbac_matrix` `-n 2` — của lát `perm`/`byot`). Harness clone DB theo tên worker xdist (`gw0`/`gw1`), nên hai tiến trình pytest đồng thời va nhau ở bước tạo/drop DB của worker.
⇒ Kết luận: **lát này không thêm lỗi mới**; khi chạy một mình, 9/9 xanh (chứng minh 4 lần). Nếu orchestrator thấy lại hiện tượng này ở stage 2, chạy tuần tự hoặc tách DSN theo agent.

### Chưa verify (nói rõ, không khẳng định)

- **E2E qua ingress kind + Playwright** (O-1/O-2 cột "Chứng minh" của spec) thuộc stage 2 của orchestrator — chưa chạy ở lát này. Cụ thể còn chờ: dạy lại "Đối soát sổ phụ MB" chỉ bằng hội thoại rồi so với `v2_parity_run.py`, và kịch bản "sửa tham số ở biểu mẫu ⇒ chat nhận biết / undo một lượt chat ⇒ biểu mẫu trả về".
- `routes_teach.router` **chưa** được include trong `app.py` (file dùng chung → IR-1). Test tự gắn router nên chạy được độc lập; muốn gọi qua ingress thì phải áp IR-1 trước.
- `scripts/lint-guardrails.sh` toàn repo đang `FAILED: 5 error(s)` — **0 lỗi nào thuộc file của tôi** (grep `teach|TeachWork|WorkerMembers` → rỗng). 5 lỗi "Legacy Names (T-20)" ở `services/runtime/activities/edge_dispatch.py`, `services/tests/_de_support.py`, `services/tests/test_de_gateway_contract.py` — file của lát `device-be`/`cowork`. Không sửa (ngoài scope, §10).

### Nợ kỹ thuật đề nghị ghi (`docs/techdebt/TECHDEBT.md` — file dùng chung, orchestrator áp)

```
| TD-XXXX | 2026-10-17 | P3 | ui | v3-teach-byot stage1 teach-fe | `workerMembersApi` tạm sống trong `lib/teachApi.ts` vì `lib/workforceApi.ts` ngoài FILES TO WRITE của lát O-1/O-2 | Chuyển `workerMembersApi` + type `WorkerMember` sang `lib/workforceApi.ts` khi lát O-3 hoàn tất; giữ API gọi y nguyên | Open |
```

## 7. INTEGRATION REQUEST (file dùng chung — CHỈ orchestrator áp)

### IR-1 — `services/api/app.py`: include router `/teach`

Thêm vào khối import (cạnh `routes_teams_chat`):

```python
from . import routes_teach  # noqa: E402 — Dạy việc: activate có nhân viên số chủ (ADR-0058)
```

Thêm ngay **sau** `app.include_router(routes_teams_chat.router)`:

```python
app.include_router(routes_teach.router)
```

### IR-2 — `services/ui-v2/src/App.tsx`: route Dạy việc + bỏ `/teams/*` khỏi bề mặt người dùng

Thêm import:

```tsx
import { TeachWorkflowPage } from "@/pages/TeachWorkflow";
```

Thay **nguyên khối** 4 route `/teams*` hiện tại:

```tsx
      <Route path="/teams" element={<RequireAuth><TeamCreatePage /></RequireAuth>} />
      <Route path="/teams/new" element={<RequireAuth><TeamCreatePage /></RequireAuth>} />
      <Route path="/teams/workflows/:workflowId" element={<RequireAuth><ActivatedWorkflowDetailPage /></RequireAuth>} />
      {/* Draft/session mở theo URL (khôi phục khi refresh + Back/Forward) — pattern như /workflows/:id. */}
      <Route path="/teams/:sessionId" element={<RequireAuth><TeamCreatePage /></RequireAuth>} />
```

bằng:

```tsx
      {/* Dạy việc (O-1/O-2) — hội thoại là bề mặt chính; wizard là biểu mẫu dự phòng
          trên CÙNG phiên. Phiên nằm trên URL nên F5/Back giữ việc đang làm.
          React Router xếp segment tĩnh trên segment động, nên "/workflows/new" luôn
          thắng "/workflows/:id" bất kể thứ tự khai. */}
      <Route path="/workflows/new" element={<RequireAuth><TeachWorkflowPage /></RequireAuth>} />
      <Route path="/workflows/new/:sessionId" element={<RequireAuth><TeachWorkflowPage /></RequireAuth>} />
      <Route path="/workflows/:workflowId/detail" element={<RequireAuth><ActivatedWorkflowDetailPage /></RequireAuth>} />
      {/* O-7: /teams/* không còn là bề mặt người dùng — chuyển hướng để link cũ (bookmark,
          email, chat) không chết. Giữ TeamCreatePage cho biểu mẫu dự phòng, mở từ
          "Xem chi tiết" bên trong trang Dạy việc. */}
      <Route path="/teams" element={<Navigate to="/workflows/new" replace />} />
      <Route path="/teams/new" element={<Navigate to="/workflows/new" replace />} />
      <Route path="/teams/workflows/:workflowId" element={<RequireAuth><ActivatedWorkflowDetailPage /></RequireAuth>} />
      <Route path="/teams/:sessionId" element={<LegacyTeamSessionRedirect />} />
```

và thêm component chuyển hướng (giữ mã phiên) cạnh `RequireAuth`:

```tsx
/** O-7: link cũ `/teams/:sessionId` → `/workflows/new/:sessionId` (giữ đúng phiên). */
function LegacyTeamSessionRedirect() {
  const { sessionId } = useParams<{ sessionId: string }>();
  return <Navigate to={`/workflows/new/${encodeURIComponent(sessionId ?? "")}`} replace />;
}
```

(`useParams` cần thêm vào import `react-router-dom` hiện có.)

⚠️ **Lưu ý cho orchestrator — gate O-7 "grep 0 route /teams trong ui-v2" cần sửa thêm 6 file ngoài FILES TO WRITE của tôi.** Đã grep thật (`grep -rn '"/teams\|`/teams\|/teams/' services/ui-v2/src`), danh sách đầy đủ:

| File | Số chỗ | Nội dung |
|---|---:|---|
| `src/pages/TeamCreate.tsx` | 8 | dòng 31 (`isNew === "/teams/new"`), 52 (`/teams/workflows/:id`), 63 · 84 · 77 (`/teams`), 68 · 166 (`/teams/:id`), 107 (`/teams/new`) |
| `src/pages/Overview.tsx` | 2 | dòng 8 (thẻ "Tự động hóa một việc lặp lại" → `/teams`), 37 (`PrimaryLink`) |
| `src/pages/ActivatedWorkflowDetail.tsx` | 1 | dòng 27 — nút "← Về danh sách" |
| `src/components/workflows/ScheduleSummary.tsx` | 1 | dòng 36 — `navigate('/teams/workflows/:id')` |
| `src/pages/TeamCreate.routing.test.tsx` | ~15 | test tự dựng router `/teams*` **và assert đích điều hướng** ⇒ sẽ ĐỎ khi `TeamCreate.tsx` đổi đích. Phải sửa cùng lúc. |
| `src/components/wizard/Step5Activated.flow.test.tsx` | 4 | chỉ dựng router riêng `/teams/:sessionId`, không assert đích ⇒ vẫn xanh, nhưng nên đổi cho nhất quán |

Sau IR-2 các link cũ **vẫn chạy** nhờ redirect (không gãy bookmark), nên gate O-7 có thể để cùng người sửa 6 file trên. Gợi ý đổi: `/teams` + `/teams/new` → `/workflows/new`; `/teams/:id` → `/workflows/new/:id`; `/teams/workflows/:id` → `/workflows/:id/detail`. Tôi **không sửa** vì ngoài FILES TO WRITE.

(`src/lib/api.ts` và `src/lib/setupTypes.ts` cũng chứa chuỗi `/v2/setup/teams/...` — đó là **path API của core**, KHÔNG phải route FE: giữ nguyên, O-7 chỉ nói về route.)

### IR-3 — `services/ui-v2/src/lib/nav.ts`: "Tạo quy trình" → Dạy việc

```diff
-  { to: "/teams", label: "Tạo quy trình", icon: PlusCircle },
+  { to: "/workflows/new", label: "Dạy việc", icon: PlusCircle },
```

Nhãn "Dạy việc" đúng từ vựng spec (O-1/O-7); muốn giữ nhãn cũ thì chỉ đổi `to`.

### IR-4 — `services/ui-v2/src/pages/WorkforceWorker.tsx`: chèn mảng thành viên

Thêm import:

```tsx
import { WorkerMembers } from "@/components/workforce/WorkerMembers";
```

Thêm **ngay sau** khối `<div className="grid gap-5 lg:grid-cols-2">…</div>` (bên trong `<div className="flex flex-col gap-5">`):

```tsx
        {/* O-3: ai được giao nhân viên số này (quyền chạy + người duyệt là DỮ LIỆU). */}
        <WorkerMembers workerId={workerId} />
```

### IR-5 — `docs/techdebt/TECHDEBT.md`: thêm dòng nợ ở §6.
