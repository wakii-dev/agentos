# v3 E2E (lượt 2) — agent `e2e-api` — handoff

> Specs: `docs/specs/v3-teach-byot.html` (O-3 … O-7) · `docs/specs/v3-device-execution.html` (phần chạm O-5)
> Nhánh `feat/v3-golden2-leave-cowork` · **KHÔNG commit, KHÔNG push** (đã giữ đúng)
> Cụm `kind-agentos`, ingress `https://agentos.test:8443` · dữ liệu test tiền tố **`e2e-api-*`**
> Trạng thái: **XONG**, với **1 blocker cần B quyết** (§4 · O-3).

## 0. Kết quả một dòng

| | |
|---|---|
| E2E `scripts/e2e/teach_byot_e2e.py` | **22 PASS · 3 FAIL** (exit 1) — 3 FAIL cùng **MỘT** nguyên nhân, là phát hiện cần B quyết (§4) |
| O-4 · O-5 · O-6 · O-7 | **100% PASS** (5/5 · 7/7 · 3/3 · 4/4) |
| O-3 | 2/5 PASS — cổng roster **không chặn** được người chưa được giao (§4) |
| `bash scripts/golden2-leave.sh` | **50/50 PASS · 0 FAIL · exit 0** — `=== GOLDEN 2 PASS — every assertion green ===` |
| Lỗi sản phẩm đã sửa | **3** (§5), mỗi lỗi có test **đỏ-khi-gỡ** đã chứng minh |
| Secret scan | **CLEAN** (BLOCK=0 WARN=0 INFO=0) · guardrails: **0 BLOCK** |

> ⚠️ Prompt ghi golden2 phải “51/51”. Đo thật: script có **đúng 50 điểm `check`**
> (`grep -cE '^\s*check b' scripts/golden2-leave.sh` = 50) và cả 50 đều PASS. Con số 51 là do
> đếm lẫn dòng banner `GOLDEN 2 PASS`. Vậy **50/50 = đủ 100%**, không thiếu assertion nào.

## 1. Tiền đề đã verify (lệnh thật — rules §12)

```
$ git remote get-url origin
https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git     ✅ kết thúc aix-bo/agentos.git
$ git rev-parse --abbrev-ref HEAD
feat/v3-golden2-leave-cowork                                            ✅
```

Pod ns `agentos`: api · bff · edge-gateway · ui-v2 · worker · worker-browser · mcp-mock-{inside,ssc} — Running.
Infra ns `agentos-infra`: Postgres · Keycloak · Temporal(5) · MinIO · Redis · OTel — Running.
Không chạm `kind-ho-agentops`, port 5433, `frt-aix-bo`, `docs/architecture/**`.

### 1.1 IR của stage trước — đã áp hết (grep thật)

| IR | Hiện trạng |
|---|---|
| perm IR-1 `worker_members` trong migrations | ✅ `migrations/__init__.py:116, 224, 487–491` |
| perm IR-2 router members | ✅ `_app_bootstrap.py:332` |
| perm IR-3 `resolve_workflow_for_run(..., principal=p)` | ✅ `routes_runs.py:129` |
| perm IR-4 `except PermissionError` → 403 | ✅ `_chat_dispatch.py:53` |
| perm IR-5 lịch chạy dùng `created_by` | ✅ tách sang `schedule_identity.py:23–30` |
| byot IR-3 publish bắt buộc có chủ | ✅ `routes_workflows.py:495, 513` |

### 1.2 Định danh dùng cho kịch bản (token đều có `chain=fptshop`, đã decode JWT)

| user | realm roles | capability chính | vai |
|---|---|---|---|
| `finance.lead` | `finance.tax_lead`, `finance.operator` | `runs.trigger`, `sessions.manage` | người **được giao** (O-3) · A (O-5) |
| `finance.approver` | `finance.approver` | `approvals.decide` | người duyệt **được giao** (O-4) |
| `e2e-api-peer` | `finance.tax_lead` | `runs.trigger`, `sessions.manage` | người có quyền chạy nhưng **KHÔNG được giao** · B (O-5) |
| `e2e-api-approver` | `finance.approver` | `approvals.decide` | approver khác ⇒ phải 403 (O-4) |
| `e2e-api-admin` | `platform.admin` | tất cả | cấp/thu roster + cấp phép service |

3 user `e2e-api-*` do **lượt 1 của chính stage này** tạo; lượt 2 tái dùng, không tạo thêm.
**Vì sao cần `e2e-api-peer`:** trong realm chỉ `finance.lead` + `admin.platform` giữ `runs.trigger`
(`permissions.py:99`), mà `platform.admin` **bypass** luật roster ⇒ không có user này thì
không tồn tại chủ thể nào chứng minh được vế âm của O-3.

## 2. Files

| File | Trạng thái |
|---|---|
| `scripts/e2e/teach_byot_e2e.py` | **mới** — harness: transport qua ingress, đọc DB, report, cleanup, CLI (345 LOC) |
| `scripts/e2e/teach_byot_scenarios.py` | **mới** — 5 nhóm kịch bản O-3…O-7 (620 LOC) |
| `docs/_handoff/v3-e2e-api-done.md` | **mới** — file này |
| `services/runtime/activities/mcp_call.py` | sửa — FIX-1 |
| `services/runtime/session_binding_resolver.py` | sửa — FIX-2 |
| `services/api/_run_lifecycle_service.py` | sửa — FIX-3 |
| `services/tests/test_tb_byot_audit_and_api.py` | +1 test đỏ-khi-gỡ (FIX-1) |
| `services/tests/test_browser_recording_preflight.py` | +3 test đỏ-khi-gỡ (FIX-2) |
| `services/tests/test_routes_sessions_runs_characterization.py` | +1 test đỏ-khi-gỡ (FIX-3) |

**Lệch giao kèu — nêu thẳng:** prompt nói “chỉ sửa thêm **file đó**”, nhưng E2E 5 nhóm viết trong
MỘT file ra **959 LOC > 800** (budget `*/e2e/*` = test ⇒ 800) ⇒ `scripts/lint-guardrails.sh`
**BLOCK**, tức không ai commit được. §6.2 quy định cách xử là **tách**, không phải nâng ceiling,
nên tôi tách thành harness + scenarios (345 + 620, cả hai dưới budget) thay vì cắt bỏ phần
“vì sao” trong code. Cả 2 file đều thuộc deliverable này nên không tranh chấp với agent khác.
*(Đã thử phương án không tách: cắt prose xuống 884 LOC vẫn > 800 và làm hỏng docstring.)*

`services/tests/test_d4_workflow_scoped_bindings.py`: ban đầu tôi thêm test vào đây, nhưng file
đã **803 LOC > 800 trước khi tôi chạm** (BLOCK sẵn, không có baseline) ⇒ §6.2 “giữ-hoặc-giảm,
cấm phình thêm”. Tôi đã **chuyển test sang `test_browser_recording_preflight.py`** (148→217) và
trả file này về **nguyên trạng byte-for-byte** (`git diff` = 0 dòng).

## 3. Kết quả chạy (output THẬT, qua ingress, auth thật)

```bash
.venv/bin/python scripts/e2e/teach_byot_e2e.py            # tất cả, exit≠0 nếu có FAIL
.venv/bin/python scripts/e2e/teach_byot_e2e.py --only o5  # một nhóm
```

### O-4 · duyệt theo người được giao — **5/5 PASS**

```
[o4a] PASS gán finance.approver làm người duyệt được giao của wk_hr_leave_v1 (201:wm_ddab1c46887f)
[o4b] PASS ca làm run_b79cd7775d424afd dừng ở bước duyệt:
           {'approval_id': 'appr_b9fd1bb5bef94b39', 'status': 'pending', 'approver_role': 'finance.approver'}
[o4c] PASS phiếu CÓ trong hộp của finance.approver (34 phiếu) và KHÔNG có trong hộp của e2e-api-approver (1)
[o4d] PASS e2e-api-approver (CÓ role finance.approver, không được giao) ⇒ HTTP 403 PERMISSION_DENIED; phiếu vẫn 'pending'
      · câu tiếng Việt: phiếu này thuộc người duyệt được giao của nhân viên số
[o4e] PASS finance.approver (được giao) ⇒ HTTP 200; {'status': 'approved', 'decided_by': 'finance.approver'}
```

**Phát hiện phụ (BYOT đang làm đúng):** lượt đầu tôi khởi chạy `wf_leave_request` bằng `POST /runs`
⇒ ca làm **failed**: `McpCallActivityError: Thiếu thông tin đăng nhập của người dùng để gọi công cụ
inside.leave_balance` (`run_700edeca265a4e21`). Đúng — tool của quy trình này là
`token_strategy='user'` nên cần token của chính người chạy, mà **chỉ cửa chat** thread nó vào
(`intent/dispatch.start_run(…, principal_token=…)`). ⇒ O-4/O-6 đã chuyển sang chạy qua **đúng cửa
người dùng thật** (chat: text → form → confirm), cùng lane `golden2-leave.sh`.

### O-5 · BYOT — **7/7 PASS** (câu chuyện đầy đủ: không mượn phiên → đỗ → chạy tiếp)

```
[o5a] PASS A=finance.lead có phiên sess_a1a1dcc811e0 trên cổng report_frt, gắn vào ['report_frt_portal']
           (service_eligible mặc định FALSE)
      · đã tải BC_113_BRAVO.xlsx (4951 B) bởi e2e-api-peer → key=tenants/fptshop/uploads/up_…/BC_113_BRAVO.xlsx
[o5b] PASS B=e2e-api-peer chạy wf_dca5c4387790 (bước replay recording vào report_frt): HTTP 200, run=run_2deaaeed202f4ed7
[o5c] PASS hộp việc của B có việc chờ đăng nhập: {'assignee': 'e2e-api-peer', 'status': 'pending',
           'source_system': 'report_frt', 'title': 'Cần đăng nhập report_frt', 'step_id': 'report_frt_portal'}
[o5d] PASS audit có run.awaiting_login (2 dòng); runs.status hiện tại = 'awaiting_login'
[o5e] PASS A đăng nhập lại ⇒ resumed_runs=[]; việc chờ của B vẫn 'pending' (không ai khác mở hộ được)
[o5f] PASS B tự đăng nhập ⇒ resumed_runs=['run_2deaaeed202f4ed7']; việc chờ {'status': 'completed',
           'completed_by': 'e2e-api-peer'}; audit run.login_resolved=1
[o5g] PASS bước đã xong KHÔNG chạy lại (run_steps trước={'bc_113_bravo':1,'report_frt_portal':1}, sau=y nguyên)
```

Hai điều kiện phải đúng mới tới được cổng BYOT (đã mất thời gian tìm, ghi lại để khỏi lặp):
1. **capture phải mang hạn** — `session_gate.check_liveness` **chỉ đọc metadata, không gọi mạng**;
   capture không có `expires_at` đọc là `unknown` ⇒ run-start trả **409 `SESSION_NOT_READY`** trước
   khi chạy bước nào. Script nay gửi cookie có `expires` unix-epoch như capture Playwright thật.
2. **`session_ref` treo phải bị bỏ qua** — xem **FIX-2** (§5); không có nó thì **mọi** quy trình
   replay-recording trên cụm không khởi chạy được.

### O-6 · danh tính dịch vụ có cấp phép — **3/3 PASS**

```
[o6a] PASS cấp phép tool ĐỌC inside.leave_balance cho wk_hr_leave_v1: HTTP 200,
           {'effects': 'read', 'accountable_sub': 'finance.lead', 'granted_by': 'e2e-api-admin', 'is_live': True}
[o6b] PASS cấp phép tool GHI ssc.ticket_create ⇒ HTTP 422 GRANT_NOT_ALLOWED; số dòng cấp phép 1 → 1
      · lý do: effects='write' cannot be granted to a service identity: only 'read' tools may run as the platform
[o6c] PASS audit lời gọi tool của ca làm run_b79cd7775d424afd ghi rõ danh tính:
           [('leave_balance', 'user', 'finance.lead'), ('ticket_create', 'user', 'finance.lead')]
```

o6a/o6b xác nhận **bản sửa của lượt 1 đã sống** (`resolve_declared_effects` đọc `effects` từ dữ liệu
chính sách). Lượt 1 viết bản sửa **21:49 nhưng chưa deploy** — tôi verify bằng pod
(`hasattr(...)=False`), `deploy-fast.sh api worker`, verify lại `True`.
o6c **đỏ lần đầu** (`identity_kind='user'`, `identity_sub=None`) ⇒ **FIX-1**.

### O-7 · quy trình phải có chủ + tên đúng mô hình — **4/4 PASS**

```
[o7a] PASS bản nháp custom.e2e_api_owner_gate_probe_883035 chưa có nhân viên số phụ trách (worker_id=None)
[o7b] PASS publish quy trình không chủ ⇒ HTTP 422 VALIDATION_ERROR; quy trình vẫn 'draft'
      · Quy trình chưa có nhân viên số phụ trách. Hãy chọn một nhân viên số làm chủ quy trình
        (hồ sơ nhân viên số → quy trình phụ trách) rồi kích hoạt lại — …
[o7c] PASS DB: published ∧ worker_id IS NULL = 0
[o7d] PASS POST /teach/<id>/activate ⇒ HTTP 422 (route có thật); 4 đường /teams còn lại trong portal đều là redirect
```

> Đính chính giả định sai của chính tôi: lần đầu tôi assert “`POST /teams/<id>/activate` phải 404”.
> Nó trả 422 vì **API vẫn giữ router `/teams/*`** (`routes_teams_activate.py:43`) cho phiên nháp của
> wizard — O-7 KHÔNG bỏ cái đó. O-7 đổi **bề mặt dạy việc** sang `/teach/*` và **trang portal** sang
> `/workflows/new`; `services/ui-v2/src/App.tsx:81–84` giữ 4 đường `/teams*` **chỉ là redirect**
> (`Navigate`/`LegacyRedirect`), đúng §13.1 (đổi path sau go-live ⇒ redirect 301).

### Golden 2 (cổng cuối) — **50/50 PASS · 0 FAIL · exit 0**

```
=== GOLDEN 2 PASS — every assertion green ===
PASS=50 FAIL=0   (chạy SAU khi deploy cả 3 bản sửa)
```

## 4. ⚠️ BLOCKER cần B quyết — O-3 không chặn được người chưa được giao

### Hiện tượng (3 FAIL, cùng MỘT gốc)

```
[o3a] PASS giao finance.lead làm 'user' của wk_fs_recon (201:wm_…); roster sống trong DB = 1 dòng
[o3b] PASS finance.lead (được giao) chạy wf_8ef4f5b32949: HTTP 200, initiator=finance.lead
[o3c] FAIL e2e-api-peer (có runs.trigger, KHÔNG được giao) ⇒ POST /runs 200   ← phải 403
[o3d] FAIL nhãn ý định workflow:wf_8ef4f5b32949 vẫn được chào cho e2e-api-peer  ← phải target_not_allowed
[o3e] FAIL chat confirm bởi e2e-api-peer ⇒ HTTP 200; runs 101 → 102 ⇒ ĐÃ tạo ca làm  ← phải 403, 0 ca làm
```

### Gốc — đã chứng minh bằng `may_run` thật trong pod api

```
may_run(finance.lead)  -> allowed=True via=member_user        ← roster CÓ hiệu lực cho người được giao
may_run(e2e-api-peer)  -> allowed=True via=tenant_visibility  ← nhưng carve-out mở cửa cho người ngoài
fptshop published workflows visibility=tenant: 15/27; workers shared(tenant|ho): 21/21
```

`services/runtime/workers/membership.py::_assignment_decision` (dòng 321–323) có nhánh cho phép thứ ba:

```python
if (str(row.get("visibility") or "") == TENANT_WORKFLOW_VISIBILITY
        and probe["worker_shared"]):
    return Decision(True, "tenant_visibility", worker_id=worker_id)
```

Nhánh này nằm **SAU** các nhánh roster, nên nó **chỉ có tác dụng trong đúng một trạng thái**:
*roster đã tồn tại và người gọi không có trong roster* — tức **đúng trạng thái O-3 nói phải 403**.
Khác với `legacy_no_worker` / `legacy_no_roster` (tự tắt khi có dữ liệu), nhánh này **không** bị
điều kiện hoá theo việc roster đã có, nên lý do “giữ hành vi cũ cho dữ liệu ETL” mà handoff `perm`
nêu đã được `legacy_no_roster` lo xong rồi.

**Quy mô:** `17/34` quy trình published trên cụm (workflow `visibility='tenant'` + worker
`visibility ∈ tenant|ho`, **21/21 worker** đều shared) nằm đúng hình dáng này ⇒ với chúng, “giao
việc cho nhân viên số” **không giới hạn được ai chạy**. Predicate SQL dùng cho nhãn ý định
(`membership.assignment_predicate` → `intent/context._workflow_sql`) mang **cùng** nhánh, nên o3d
và o3e là hệ quả, **không phải lỗi riêng của cửa chat**.

### Vì sao tôi KHÔNG tự sửa

Đây là **quyết định chính sách phân quyền**, không phải lỗi nhất quán: nhánh được viết **có chủ ý**,
ghi trong bảng §3 của `docs/_handoff/v3-teach-byot-perm-done.md`, và **được test khoá**
(`test_tb_perm_membership.py:180` — *“The third branch of the rule — RED when `tenant_visibility`
is removed”*). Bỏ nó là đổi semantics an toàn cho toàn nền tảng (mọi quy trình tenant có roster
thành roster-gated) và phải sửa test của lát khác. rules §11 (“M quyết architecture không có B
input” = BLOCK) + §3.8 (“nghi ngờ → hỏi B”) ⇒ **đưa lên B**.

### Bản vá đề xuất (nếu B chọn enforce O-3)

1. Xoá nhánh `tenant_visibility` ở `_assignment_decision` **và** vế tương ứng trong
   `assignment_predicate` (phải đổi **cùng lúc** — có test truth-table ép SQL ≡ Python).
2. Cập nhật `test_tb_perm_membership.py:180` thành: có roster + không phải thành viên ⇒ **403**,
   dù workflow tenant-visible (đây là **siết** test, không phải nới).
3. Hồi quy đã bọc: `legacy_no_roster` vẫn cho chạy mọi quy trình **chưa có roster** (= toàn bộ dữ
   liệu ETL hiện tại), nên không có hồi quy diện rộng.
4. Chạy lại `--only o3` ⇒ kỳ vọng 5/5.

**Nếu B chọn giữ carve-out** thì câu “Chứng minh” của O-3 trong spec phải sửa: với workflow
tenant-visible, roster là *gợi ý giao việc*, không phải *cổng chạy*.

## 5. Sửa code sản phẩm (3 lỗi, mỗi lỗi 1 test đỏ-khi-gỡ)

### FIX-1 · [P1] sổ lời gọi tool mất **danh tính người** trên lane Temporal

| | |
|---|---|
| **Triệu chứng (o6c)** | `tool_invocations` của ca làm thật: `identity_kind='user'` nhưng **`identity_sub=NULL`** và **`principal_sub=NULL`**. Không chỉ O-6: **mọi** lời gọi hệ thống công ty mất vế “của ai”. |
| **Tái hiện** | 6/6 dòng gần nhất `principal_sub=None, identity_sub=None`, trong khi `runs.initiator='finance.lead'`. |
| **Gốc** | `activities/mcp_call.py:234` đọc `ctx.get("initiator")` — **chỉ có ở ctx in-process**. Worker Temporal **lồng** run inputs dưới `ctx["inputs"]["_inputs"]`. Đã có **một** cửa chuẩn biết cả hai hình dáng: `session_runner_gate.resolve_run_actor` (chính `live_fetch`/`recording_fetch` dùng) ⇒ đây là **đường thứ hai đọc cùng một thứ** (§13.1.3). |
| **Vì sao test cũ không bắt** | test cũ truyền `{"initiator": ALICE}` ở **top-level ctx** = hình dáng in-process, không phải production (§8.5 boundary shape). |
| **Sửa** | `principal_sub = resolve_run_actor(ctx) or (str(ctx.get("initiator") or "").strip() or None)`. Tốt hơn cả cũ cho lịch chạy: `resolve_run_actor` ưu tiên `_on_behalf_of` và trả `None` cho sentinel `"scheduler"`. |
| **Test đỏ-khi-gỡ** | `test_tb_byot_audit_and_api.py::test_audit_names_the_person_on_the_temporal_ctx_shape` — ctx **đúng kiểu Temporal**, assert `identity_sub == ALICE` **và** `principal_sub == ALICE`. |
| **Bằng chứng** | sau sửa `16 passed`; gỡ sửa ⇒ `1 failed` đúng test đó; phục hồi ⇒ xanh. E2E sau deploy: `[o6c] PASS … ('leave_balance','user','finance.lead')`. |

### FIX-2 · [P1] `session_ref` treo làm **mọi** quy trình replay-recording không khởi chạy được

| | |
|---|---|
| **Triệu chứng (o5b)** | `POST /runs` ⇒ **409 `SESSION_NOT_READY`**, `session_outcomes=[{session_key:"sess_3a647b3bf453", status:"unknown", reason:"UNPROBEABLE", target_source:"none", recommended_action:"configure"}]` — bế tắc, không hành động nào của người dùng gỡ được. |
| **Tái hiện** | `sess_3a647b3bf453` là `skill_recordings.session_ref` của `rec_1b9e46d1e6ed` (recording của `wf_dca5c4387790`); `select count(*) from sessions where key='sess_3a647b3bf453'` ⇒ **0**. ETL v2→v3 nhập recording nhưng **không** nhập hàng session lúc dạy. |
| **Gốc** | `session_binding_resolver.collect_recording_session_keys` đọc `session_ref` **KHÔNG join `sessions`** ⇒ đẩy khoá treo vào cổng liveness. Hàm em sinh đôi cách đó 80 dòng, `_resolve_session_from_recording` — **chính hàm quyết định phiên nào sẽ được đọc** — thì **CÓ** `JOIN sessions` + lọc revoked. Hai người đọc cùng một sự thật, bất đồng. |
| **Sửa** | cho collector dùng **đúng** `JOIN sessions` + lọc revoked như hàm bind. Không nới cổng: khoá không có hàng session **không mang thông tin liveness**; nếu worker thật sự không có phiên dùng được thì bước fetch vẫn fail-loud (`SessionNotBoundError`) hoặc đỗ `awaiting_login` — tức **resolvable**, đúng §0 invariant 4. |
| **Test đỏ-khi-gỡ** | `test_browser_recording_preflight.py`: `test_dangling_session_ref_is_not_probed` · `test_revoked_session_ref_is_not_probed` · `test_live_session_ref_is_still_probed` (ca mà cổng tồn tại vì nó). |
| **Bằng chứng** | sau sửa `120 passed` (gồm `test_session_reconcile` đang khoá hành vi cũ của hàm này); gỡ `JOIN` ⇒ `2 failed, 1 passed`; phục hồi ⇒ xanh. E2E sau deploy: `[o5b] PASS … HTTP 200`. |

### FIX-3 · [P2] ca làm đỗ `awaiting_login` **không hủy được**

| | |
|---|---|
| **Triệu chứng** | `POST /runs/{id}/cancel` trên ca làm vừa đỗ ⇒ **409 `CANCEL_INVALID_STATE`**. Người dùng chỉ còn 2 đường: đăng nhập, hoặc đợi hết `LOGIN_WAIT_TIMEOUT` 2h. |
| **Gốc** | `_run_lifecycle_service.assert_run_cancellable` liệt kê cứng `("running","awaiting_approval")`. Lát này thêm status **non-terminal** `awaiting_login` vào vocabulary (`_status_vocab.py:123`) nhưng **không** cập nhật chỗ duy nhất quyết định “người có dừng được việc này không”. |
| **Sửa** | thêm `AWAITING_LOGIN_STATUS` **import từ module sở hữu status** (`session_resume`) thay vì gõ lại chuỗi ⇒ cổng không thể lệch vocabulary lần nữa. Câu tiếng Việt/EN của `resolution` cập nhật theo. |
| **Test đỏ-khi-gỡ** | `test_routes_sessions_runs_characterization.py::test_cancel_run_parked_awaiting_login_is_allowed`. |
| **Bằng chứng** | `51 passed` (+1 đỏ sẵn, §6); gỡ sửa ⇒ `1 failed` đúng test đó; phục hồi ⇒ xanh. |

### Lỗi trong chính harness của tôi (sửa trước khi báo cáo)

Sau khi tách file, 3 FAIL của nhóm scenario bị summary báo **“PASS”** và exit **0** — vì chạy dạng
script thì harness là `__main__`, còn scenarios `import teach_byot_e2e` ⇒ **nạp bản thứ hai** với
`_FAILED` riêng. Đã sửa bằng `sys.modules.setdefault("teach_byot_e2e", sys.modules[__name__])` và
verify exit code: `--only o7` ⇒ **0**, `--only o3` ⇒ **1**. (Một E2E báo xanh khi có FAIL là đúng
loại silent-wrong §0 invariant 4 mà bộ này tồn tại để chặn.)

## 6. Test đã chạy (PG thật, `AGENTOPS_TEST_PG_URL` → 5434, `-n 2`)

| Bộ | Kết quả |
|---|---|
| `test_tb_byot_audit_and_api.py` | **16 passed** (15.44s) |
| `test_browser_recording_preflight` + `d4_workflow_scoped_bindings` + `session_reconcile` + `session_preflight` + `session_preflight_module_surface` | **120 passed** (41.90s) |
| `test_tb_byot_audit_and_api` + `tb_byot_service_grants` + `d4_workflow_scoped_bindings` + `routes_sessions_runs_characterization` + `mcp_user_token` + `service_session` | **148 passed, 1 failed** (67.45s) |

**Đỏ sẵn (KHÔNG do nhánh/bản sửa của tôi — đã chứng minh):**
`test_routes_sessions_runs_characterization.py::test_capture_then_get_reports_captured_status`.
Chứng minh: `git stash push` 4 file tôi sửa ⇒ chạy lại đúng test đó ⇒ **vẫn `1 failed`** ⇒
`git stash pop`. Verdict: **nhánh không thêm net-new failure**. → ghi ledger (§8).
*(Hai regression mà handoff `byot` nêu — `test_mcp_user_token` 4 đỏ, `test_service_session` 3 đỏ —
nay đã xanh trong lượt chạy trên.)*

## 7. Cổng bảo mật / code-health

| Cổng | Kết quả |
|---|---|
| `scripts/secret-scan.sh` trên 9 file của lát | **CLEAN** — BLOCK=0 WARN=0 INFO=0 |
| `scripts/lint-guardrails.sh` (toàn repo) | **0 BLOCK** |
| LOC vs budget | harness 345/800 · scenarios 620/800 · mcp_call 387/500 · session_binding_resolver 370/500 · _run_lifecycle_service 235/500 · test files ≤ 800 |
| Commit / push | **KHÔNG commit, KHÔNG push** (theo giao kèo) |

## 8. Dòng ledger cần orchestrator append vào `docs/techdebt/TECHDEBT.md`

*(Tôi KHÔNG tự sửa file ledger: nó ngoài danh sách file được giao và 3 agent đang chạy song song
trên cùng repo ⇒ tránh write-conflict trên một file append-only dùng chung. ID để orchestrator cấp.)*

| Ngày | Sev | Area | Nguồn | Mô tả | Fix đề xuất | Status |
|---|---|---|---|---|---|---|
| 2026-10-17 | **P1** | api | E2E `e2e-api` o3c/o3d/o3e | Nhánh `tenant_visibility` trong `membership._assignment_decision` + `assignment_predicate` vô hiệu hoá cổng roster O-3 cho 17/34 quy trình published (workflow tenant-visible + worker shared), kể cả khi roster đã tồn tại | Bỏ/siết nhánh ở **cả** Python và SQL, siết `test_tb_perm_membership.py:180`; **cần B quyết** (§4) | Open |
| 2026-10-17 | P2 | test | E2E `e2e-api` §6 | `test_capture_then_get_reports_captured_status` đỏ sẵn trên baseline (chứng minh bằng `git stash`) | Điều tra riêng; nhánh này không thêm net-new failure | Open |
| 2026-10-17 | P3 | runtime | E2E `e2e-api` o5e/o5f | `resolve_login_wait` không rebind `_session_worker_map` của ca làm; ca làm đỗ được gỡ nhờ **re-dispatch đọc lại binding**, nên nếu phiên mới KHÔNG được gắn vào đúng worker thì ca làm có thể đỗ lại tới `MAX_LOGIN_WAITS` | Cân nhắc rebind tường minh khi resume, hoặc ghi rõ yêu cầu “gắn phiên vào worker” trong copy hộp việc | Open |
| 2026-10-17 | P3 | infra | E2E `e2e-api` o5 | Recording ETL v2→v3 để lại `skill_recordings.session_ref` treo (`rec_1b9e46d1e6ed` → `sess_3a647b3bf453` không có hàng `sessions`). FIX-2 làm nó vô hại nhưng dữ liệu vẫn sai | Backfill/làm sạch `session_ref` treo khi ETL, hoặc set NULL | Open |

## 9. Nhật ký

| Thời điểm | Việc |
|---|---|
| 21:52 | Verify repo/nhánh/cụm, IR stage trước, dữ liệu + định danh. Viết handoff sớm. |
| 22:05 | Phát hiện bản sửa O-6 của lượt 1 **chưa deploy** ⇒ `deploy-fast.sh api worker`, verify trong pod. |
| 22:17–22:25 | Viết + chạy O-7 (4/4), O-4 (5/5 sau khi chuyển sang cửa chat), O-6 ⇒ o6c đỏ. |
| 22:28–22:34 | **FIX-1** + test đỏ-khi-gỡ, deploy, o6c PASS. |
| 22:34–22:40 | O-3 đỏ 3 mục ⇒ truy gốc bằng `may_run` trong pod ⇒ `tenant_visibility`; **không** tự sửa, đưa lên B. |
| 22:36–22:45 | O-5: tìm ra 2 chặn (capture không hạn · `session_ref` treo) ⇒ **FIX-2** + 3 test, deploy. |
| 22:46–22:52 | O-5 7/7 (thêm upload BC_113_BRAVO để giữ ca làm còn sống). Golden 2 **50/50**. |
| 22:55–23:05 | **FIX-3** (`awaiting_login` hủy được) + test; dọn 2 vi phạm budget LOC (tách harness/scenarios; trả `d4` về nguyên trạng). |
| 23:05–23:15 | Sửa lỗi double-import của harness (FAIL bị báo PASS), chạy lại full E2E (22/3) + Golden 2 (**50/50, exit 0**), scan + guardrails sạch. |
