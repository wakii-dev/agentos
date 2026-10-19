# v3-teach-byot — senior review (QUYỀN + BYOT: O-3 … O-7) — handoff

> Spec: `docs/specs/v3-teach-byot.html` (O-3…O-7, Design, AD-1…AD-4) · Nhánh `feat/v3-golden2-leave-cowork`
> Baseline sạch: worktree `HEAD @ 39bce9d` (chỉ đọc, đã xoá sau khi dùng)
> Vai: senior architect · **KHÔNG commit, KHÔNG push, KHÔNG deploy, KHÔNG chạm cụm kind** (đã giữ đúng)
> Không sửa `docs/techdebt/TECHDEBT.md`, không sửa `docs/specs/**` (theo giao kèo)
> Trạng thái: **XONG** — 0 finding P0–P3 actionable **trong FILES**; 2 việc ngoài FILES phải chuyển lát khác (§7), 1 việc cần B (§8)

## 0. Kết quả một dòng

| | |
|---|---|
| Finding | **11** — P1: 3 · P2: 2 · P3: 6 |
| Đã tự patch (trong FILES) | **9** — 4 bản sửa logic đều có test **đỏ-khi-gỡ** đã chứng minh |
| Chuyển lát khác (ngoài FILES, **CHẶN O-5**) | **2** — F3 (contracts + Cowork + Portal chưa biết `awaiting_login`), F8 |
| Cần B quyết | **1** — cổng chủ sở hữu của `POST /sessions/{id}/capture` (đỏ sẵn trên HEAD) |
| Test (PG thật, `-n 0`, từng file) | **29 file · 500 passed · 0 failed do nhánh** |
| Đỏ sẵn trên HEAD (đã chứng minh, không sửa) | **3 test / 2 file** — §6.2 |
| `ruff` trên 14 file đã sửa | **All checks passed!** |
| `bash scripts/lint-guardrails.sh` | **PASSED WITH WARNINGS** (0 BLOCKED, 61 warning) |
| `scripts/secret-scan.sh` 14 file | **CLEAN** (BLOCK=0 WARN=0 INFO=0) |
| `workflow.py` LOC | **2547 → 2547** (trần giữ nguyên, bản sửa net-zero) |

---

## 1. Bảng finding — `Sev | file:line | mô tả | action`

### Đã TỰ PATCH

| # | Sev | file:line | Mô tả | Action |
|---|---|---|---|---|
| **F1** | **P1** | `services/api/routes_sessions.py:259` | Hook "đăng nhập xong" khoá theo **chủ của hàng session** (`meta.get("actor")`) chứ không theo **người đang đăng nhập**. `POST /sessions/{id}/capture` gác `sessions.manage` + tenant nhưng **không** gác chủ sở hữu (khác hẳn `routes_sessions_bindings.py:72` — `if not p.is_admin and meta.get("actor") != p.username`), nên B cùng tenant capture được lên hàng của A ⇒ hook xoá **việc chờ của A**, gửi signal cho ca làm của A chạy tiếp, và ca làm đó đọc phiên mang cookie **B vừa nạp**. Đúng loại dùng-chéo-danh-tính mà O-5 tồn tại để chặn, và trái chính câu docstring của module ("Somebody else logging in must never resume a run that needs this person's session"). **Là lỗi MỚI của lát này** (hook không có trên HEAD). | Khoá theo `p.username`. Lý do đầy đủ chuyển sang `routes_sessions_resume.py` (chủ của luật). Xấu nhất còn lại: việc chờ bị xoá khi phiên vẫn thuộc người khác ⇒ vault từ chối ⇒ ca làm **đỗ lại** (resolvable), không dùng chéo. Pin: `test_capture_resumes_the_login_waits_of_the_caller_not_the_row_owner` |
| **F2** | **P1** | `services/runtime/intent/dispatch.py:186` | Cửa chat-confirm đọc workflow bằng `WHERE id = %(id)s AND (tenant_id = %(tenant)s OR tenant_id IS NULL)`, trong khi `POST /runs` (`_run_start_service.resolve_workflow_for_run`) dùng `WHERE id=%s AND tenant_id=%s` và **ghi thẳng trong docstring** "legacy NULL-tenant rows are likewise not runnable". ⇒ hàng legacy tenant-NULL **chạy được qua chat mà không chạy được qua `POST /runs`**: hai cửa cùng một tác động lệch nhau ở **biên cô lập cứng**, và cửa mới chính là cửa yếu. | Bỏ `OR tenant_id IS NULL`. Đã kiểm carve-out **không** load-bearing: lane skill `compile_ephemeral` (dispatch.py:297) ghi `tenant_id = principal.tenant_id`, lane workflow lấy ứng viên từ `intent/context._workflow_sql` (`WHERE tenant_id = %(tenant)s`), và `start_run` đã raise khi caller không có tenant. Pin: `test_chat_confirm_refuses_a_workflow_outside_the_callers_tenant` |
| **F4** | **P2** | `services/runtime/workers/membership.py` (docstring §"The rule" · `_fragments` · `_PROBE_KEYS` · `__all__`) | AD-1 đã bỏ nhánh `tenant_visibility` khỏi **code**, nhưng docstring của module vẫn phát biểu luật **có** nhánh đó (`∨ workflow.visibility = 'tenant' ∧ owning worker shared`), và vẫn còn `SHARED_WORKER_VISIBILITY` / `TENANT_WORKFLOW_VISIBILITY` / fragment `worker_shared` + `tenant_open` (export ra `__all__`). Module này tự khai là "**the ONE place the rule lives**" ⇒ một phát biểu luật sai ở đây là thứ agent/người kế tiếp sẽ hiện thực lại. Thêm nữa `worker_shared` vẫn nằm trong `_PROBE_KEYS` ⇒ **một subquery `EXISTS` vô ích trên MỌI `may_run`** (mỗi POST /runs, mỗi chat confirm, mỗi phiếu duyệt). Đã grep: **0 tham chiếu** ngoài chính file. | Hoàn tất việc bỏ carve-out: sửa docstring nêu đúng luật + lý do AD-1 (kèm số đo 17/34 · 21/21), xoá 2 hằng số, xoá 2 fragment, bỏ `worker_shared` khỏi `_PROBE_KEYS`, cập nhật `__all__`. Không có atom visibility nào còn tồn tại ⇒ **không thể** tái nhập vào một shape rồi quên shape kia |
| **F5** | **P2** | `services/runtime/tools/mcp_client_hub.py:109` | `CallIdentity.token` giữ **bearer sống** (token của người, hoặc secret dịch vụ) trong một `@dataclass(frozen=True)`; dataclass sinh `__repr__` in **mọi** field, và object này được gắn lên `McpCallOutcome` **trả về** cho caller. Một `logger.debug("%r", outcome)` / một exception format tham số là đủ ghi credential dùng được vào log. Hiện chưa có đường rò (đã grep `McpCallOutcome` / `logger.*outcome`), nên đây là hardening, không phải rò đang xảy ra. | `token: str = field(default="", repr=False)`. 2 pin: `test_licensed_read_call_uses_the_service_secret` (service secret) + `test_the_user_token_is_also_kept_out_of_the_identity_repr` (bearer của người) — cả hai assert token **vẫn dùng được** nhưng **không** xuất hiện trong `repr(identity)` lẫn `repr(outcome)` |
| **F6** | **P3** | `services/runtime/workflow.py:726` | IR net-zero chèn `from services.runtime.schedule_identity import apply_schedule_identity` **TRƯỚC** docstring của `create_scheduled_run` ⇒ chuỗi đó không còn là docstring, `create_scheduled_run.__doc__ is None` (chứng minh bằng `ast.get_docstring`). ~25 dòng giải thích hợp đồng của activity (arity 3 tham số, thừa kế tenant) biến thành expression chết. | Đổi chỗ: docstring trước, import xuống cạnh `from .store import Store`. **Net-zero LOC** — `wc -l` vẫn **2547**; `ast.get_docstring` ⇒ `PRESENT` |
| **F7** | **P3** | `services/runtime/migrations/worker_service_grants.py` (docstring module + `apply_postgres`) | Docstring khẳng định "every statement is `IF NOT EXISTS` / `DO $$ … EXCEPTION` guarded" và "the guarded `undefined_table` exception keeps it a no-op on a database where that table is not present yet" — **không đúng**: 2 câu `ALTER TABLE tool_invocations ADD COLUMN IF NOT EXISTS …` là **bare**, chỉ CHECK được bọc. An toàn hôm nay **chỉ nhờ thứ tự registry** (`migrations/__init__.py:480` `mcp_hub` → `:493` grants), chứ không nhờ guard. | Sửa docstring nói đúng: order-dependent, bare ALTER là **có chủ ý** (thiếu cột audit phải fail loud, không im lặng), registry đã xếp đúng. Không đổi hành vi migration trong một lượt review |
| **F9** | **P3** | `services/api/routes_worker_members.py:_view` | Tra tên đơn vị `SELECT name, slug FROM org_units WHERE id = %(ref)s OR slug = %(ref)s LIMIT 1` — **không lọc tenant**. `member_ref` là free text từ body (`additionalProperties: false` nhưng không ràng buộc giá trị), nên quản lý chain này POST id/slug của chain khác rồi **đọc lại tên hiển thị** đơn vị đó qua một màn per-tenant. Không leo thang quyền (`principal_unit_refs` lọc tenant nên ref lạ không match gì), nhưng là rò tên chéo tenant (FPTShop ↔ Long Châu). | Thêm `AND COALESCE(tenant_id,'') = %(tenant)s` (lấy từ `tenant_id` của chính hàng assignment). Pin: `test_an_org_unit_label_never_resolves_across_tenants` |
| **F10** | **P3** | `services/runtime/workers/membership.py:_UNITS_SQL` (bước đệ quy) | CTE đệ quy lọc tenant ở **seed** nhưng không ở bước đi lên: `SELECT p.id, p.slug, p.parent_id FROM org_units p JOIN walk wk ON wk.parent_id = p.id`. `org_units.parent_id` không có ràng buộc tenant trong schema, nên một cây bị khâu sai (ETL parent chéo chain) trả về **id đơn vị của tenant khác** trong `principal_unit_refs`; một hàng `worker_members` ghi theo id đó sẽ match. Defence-in-depth — tenant là biên cô lập cứng, không hình dạng cây nào được làm mềm nó. | Thêm `WHERE p.tenant_id = %(tenant)s` vào bước đệ quy + ghi lý do vào docstring `principal_unit_refs`. Pin: `test_the_ancestor_walk_never_leaves_the_tenant` |
| **F11** | **P3** | `services/runtime/session_resume.py:frontier_with_login_waits` | `except Exception` bọc `workflow.wait_condition` với comment "TimeoutError (+ SDK variants)" rồi `raise exc from None` ⇒ **nuốt cả `NondeterminismError`** (SDK raise lúc replay) và báo lại thành "không ai đăng nhập" — che một lỗi replay thành lỗi người-dùng-tự-sửa, ở đúng chỗ xung yếu nhất về determinism. | Thu hẹp còn `except asyncio.TimeoutError`. Context7 xác nhận đây đúng là exception duy nhất (`wait_condition` backed by `asyncio.wait_for`, "will throw a `asyncio.TimeoutError` if reached"); `CancelledError` là `BaseException` nên huỷ run vẫn truyền qua cả hai cách. Test timeout có sẵn (`test_wait_timeout_fails_with_the_original_cause`, raise `TimeoutError`) **vẫn xanh** ⇒ nhánh thu hẹp có phủ |

### KHÔNG patch — ngoài FILES / cần B

| # | Sev | file:line | Mô tả | Action |
|---|---|---|---|---|
| **F3** | **P1** | `contracts/openapi/agentos-core.yaml:1951` · `contracts/generated/ts/schemas.ts:121` · `contracts/generated/ts/openapi.ts:1923` · `contracts/generated/rust/schemas.rs:798-840` · `apps/cowork/src/cards.ts:22-31` · `apps/cowork/src/runStatus.ts:30` · `services/ui-v2/src/pages/Runs.tsx:58` | **Vốn từ `awaiting_login` dừng ở backend.** Lát này mở rộng `runs.status` ⊕ `awaiting_login` (`_status_vocab.py:118`) + `RUN_PHASES` + `PARKED_RUN_PHASES`, nhưng **không consumer nào biết giá trị mới** → xem §7.1 cho từng vế. Nặng nhất: `ChatCardPhase` là **Rust enum** `FromStr`/`Deserialize` **không** có `#[serde(other)]` ⇒ thẻ `run_status{phase:"awaiting_login"}` **không parse được** ở Cowork; và `runStatus.isWaitingForPerson` chỉ `=== "awaiting_approval"` ⇒ Cowork coi ca làm đã đỗ là "chưa đỗ, chưa xong" và chờ event mà backend vừa quyết định không gửi nữa (`chat_stream` đã kết thúc lượt) — **đúng cái silent-wrong mà nửa backend của G2 đã đóng**. Trái trực tiếp câu Design của O-5 ("thông báo Portal + Cowork"). | **Ngoài FILES** ⇒ không sửa. Chuyển lát FE/Cowork/contracts: thêm `awaiting_login` vào enum contract rồi **regen** TS/Rust/Python, thêm vào `cards.ts::RUN_PHASES` + `phaseLabel`, đổi `isWaitingForPerson` thành tập (đúng khuôn `PARKED_RUN_PHASES`), thêm vào tab "Đang chờ" của `Runs.tsx`. Ledger §7.1 |
| **F8** | **P3** | `services/api/routes_service_grants.py:71,118,129` | Route O-6 trả lỗi bằng `HTTPException(403/422, {"error":…,"message":…})`, còn route sinh đôi cùng lát `routes_worker_members.py` trả `workflow_problem` (RFC 9457 + `error_registry` + câu VI/EN + `resolution`). Hai hình dáng lỗi cho cùng một bề mặt quản trị. *(Không phải đường mới do lát này mở: `routes_portal_catalog.py` cũng dùng `HTTPException`+dict, nên là nợ nhất quán có sẵn trong họ route này.)* | Nhất quán về `workflow_problem` + đăng ký `GRANT_NOT_ALLOWED` / `TENANT_REQUIRED` vào `error_registry` khi lát FE tiêu thụ. Ledger §7.1. Không sửa trong lượt này: đổi shape lỗi của một route là đổi hợp đồng ở biên, phải sửa **cả hai phía** cùng lúc và FE chưa có consumer |
| **B-1** | **P1** (đỏ sẵn HEAD) | `services/api/routes_sessions.py:205-210` | `POST /sessions/{id}/capture` **không có cổng chủ sở hữu**: chỉ `require_permission("sessions.manage")` + tenant. ⇒ người cùng tenant có `sessions.manage` ghi đè được blob phiên của người khác (`vault.put(..., actor=meta.get("actor"))` giữ chủ cũ nên hàng vẫn "thuộc" nạn nhân). **Đã chứng minh đỏ sẵn trên HEAD** (§8). F1 đã chặn phần khuếch đại mới (resume), nhưng gốc vẫn còn. | **Cần B** — đổi semantics auth của một route đang chạy. §8 |

---

## 2. Bốn câu bắt buộc (rules §8.2.5)

**(a) Có chỗ nào vá triệu chứng thay vì nguyên nhân, hoặc "case đặc biệt" cho một mẫu không?**

Không, với **một ngoại lệ đã ghi rõ và một nửa-còn-thiếu**.

Bằng chứng tích cực — các lát đã sửa đúng tầng: `session_vault.service_read_denied` rút **một** predicate dùng cho cả production lẫn test double (trước đó double tự chép lại quyết định — đúng lý do khoảng trống BYOT từng xanh trong test mà vẫn thật trên production); `chat_card_schema.PARKED_RUN_PHASES` là **một** chủ của câu hỏi "phase nào kết thúc lượt" thay vì rải `if phase == "awaiting_login"`; `_assignment_decision` + `assignment_predicate` dựng từ **cùng** `_fragments` và bị `test_sql_predicate_and_row_check_agree_on_the_whole_truth_table` ép khớp; `_run_lifecycle_service` **import** `AWAITING_LOGIN_STATUS` từ module sở hữu status thay vì gõ lại chuỗi; `workflow_owner_backfill` map chủ bằng **dữ liệu** (tenant / org unit / domain) chứ không bảng per-case; `service_grants` giữ 3 cổng (seed · grant · run-time) trong **một** module.

Ngoại lệ 1 (của lát, đã ghi): `routes_portal_catalog.py:379` phân loại từ chối BYOT bằng **so chuỗi chính xác** `str(exc) == RUNNER_NOT_OWNER_REASON`. Chấp nhận được vì `RUNNER_NOT_OWNER_REASON` là hằng số bounded (không phải câu văn) và vault chỉ raise đúng 2 chuỗi — nhưng nó là hợp đồng-qua-message, không qua type.

Ngoại lệ 2 (**chính là F3**, nửa còn thiếu): lát đã sửa đúng tầng ở backend (`PARKED_RUN_PHASES`) nhưng **không đi hết biên** — `apps/cowork/src/runStatus.ts:30` vẫn là `phase === "awaiting_approval"`, tức bản sao của chính cái một-giá-trị mà backend vừa bỏ. Đó là vá nửa boundary, không phải vá triệu chứng, nhưng hệ quả giống nhau: một park-state mới vẫn bị bỏ sót ở phía client.

**(b) Có file/dòng nào không trace được về spec (drift, vẽ vời)?**

Không có drift trong vùng QUYỀN + BYOT; mọi file trace về O-3…O-7 hoặc một AD. Ba điểm phải nói thẳng:

1. `session_recording_policy.login_boundary_seq` (+26 dòng, trong FILES) **không** thuộc O-3…O-7 — nó là của lát **device** (ghi máy từ Cowork, `__login_phase_end` ↔ `replayStartIndex`). Đã review riêng: logic đúng (`boundary = marker_seq + 1` khớp predicate `seq >= session_phase_end` kể cả khi seq có lỗ; nhiều marker ⇒ cái cuối thắng; `0` = replay tất cả, lệch về hướng an toàn). Không phải drift của lát này, chỉ là chồng FILES giữa hai lát.
2. `permissions.py` (+3 dòng `device_permissions`) là IR-D1 của lát device — bắt buộc, vì không có nó `import services.api.app` raise `ValueError: unknown permission 'devices.link'` và **mọi** test dùng app thành ERROR (handoff byot §5.3 P0). Đã verify đã áp: `devices.link` 26 role + `open_to_all=True`, `devices.manage` 1 role + `admin_floor=True`.
3. `activities/recording_fetch.py` khôi phục `_resolved_recording_params` (TD-0476, `NameError` đỏ sẵn) — vượt scope BYOT nhưng là sửa đúng gốc một hàm bị codemod làm mất, và `json` đã import sẵn (dòng 18). Giữ.

**(c) Có symbol/API/field nào chưa chắc tồn tại?**

Không — đã grep/chạy xác nhận từng cái. Đáng kể: `_run_frontier` trả `"done" | "break" | "return"` (`workflow.py:2110`, `:2103`) nên `frontier_with_login_waits` trả `"done"` ở nhánh rỗng là **đúng hợp đồng**, và caller `if ctl == "return"` (`:2258`) không đổi. Kênh signal dùng lại (AD-4): `_signal_seq` / `_approved` / `_approval_payload` (`workflow.py:1280-1292`) đều **truy cập theo khoá**, không iterate ⇒ khoá `login:<run_id>` không làm bẩn vòng duyệt approval; `_await_terminal` chỉ đọc khoá approval id nên hai không gian khoá rời nhau. `store._conn/_fetchone/_fetchall/_exec`, `human_inbox.create_task/complete_task`, `Store.set_run_status`, `app._signal_workflow_approve`, `roster_store.may_write/get_worker`, `ho_access.allowed_read_tenants`, `error_registry` (`WORKER_NOT_FOUND`/`WORKER_FORBIDDEN`/`WORKER_INVALID`/`PERMISSION_DENIED`/`VALIDATION_ERROR`) — tồn tại. Thứ tự migration đã verify bằng số dòng: `human_tasks`(351) → `run_awaiting_login`(353), `mcp_hub`(480) → `worker_members`(491) → `worker_service_grants`(493) → `workflow_owner_backfill`(498, cuối). Tên persona giữ chỗ `An Chờ Giao <Tenant>` (AD-3) khớp `_SYSTEM_WORKER_PATTERN` (`registry.py:123`, "An " + ≤3 từ hoa) — `An Chờ Giao Fptshop` = đúng 3 từ, sát trần.

**(d) Code mới có theo khuôn và canonical path của module không?**

Có. Không mở đường thứ hai nào: **một** hàm quyền `workers/membership.may_run` cho cả 5 cửa; **một** cổng đọc phiên `session_vault.get`; **một** writer `human_tasks` (`human_inbox.create_task`); **một** writer trạng thái run (`Store.set_run_status`); **một** kênh signal (`approve`, khoá namespaced); **một** cổng token (`mcp_client_hub._resolve_token`); **một** cửa danh tính run (`session_runner_gate.resolve_run_actor` — FIX-1 của lát e2e đã dẹp đúng đường thứ hai `ctx.get("initiator")` ở `mcp_call.py:234`); **một** collector session key (FIX-2 cho `collect_recording_session_keys` dùng đúng `JOIN sessions` như hàm bind sinh đôi). Route không prefix `/api/` (§5.6) — verify bằng `@router.get("/workers/{worker_id}/members")`. `membership_store` tách khỏi `membership` **vì budget 500 LOC**, không phải vì hai luật (cùng `fetch_rows`, cùng vocab từ migration).

Một lệch khuôn còn lại = **F8** (`routes_service_grants` dùng `HTTPException`+dict thay `workflow_problem`), đã phân loại là nợ nhất quán có sẵn trong họ route, không phải đường mới.

---

## 3. Boundary table — đọc CẢ HAI PHÍA, field-by-field

| # | Hợp đồng | Phía A (producer) | Phía B (consumer) | Khớp? |
|---|---|---|---|---|
| B1 | **SQL predicate ≡ Python decision** (yêu cầu kiểm 1) | `assignment_predicate()` → `(%(wm_bypass)s OR w.worker_id IS NULL OR NOT has_roster OR user_member OR unit_member)` | `_assignment_decision()` → admin → `not worker_id` → `not has_roster` → `user_member` → `unit_member` → **deny** | ✅ cùng `_fragments`, sau F4 **không còn** atom visibility ở cả hai; `test_sql_predicate_and_row_check_agree_on_the_whole_truth_table` **PASSED** (chạy riêng, đã dán tên) |
| B2 | **5 cửa quyền → một hàm** (yêu cầu kiểm 1) | `may_run` / `may_run_as_subject` / `may_decide` / `decidable_run_ids` | `POST /runs` `routes_runs.py:129`→`_run_start_service.assert_may_run` · chat confirm `dispatch.py:222 _assert_assigned` · nhãn ý định `intent/context.py:180 assignment_params` + `_workflow_sql()` · lịch chạy `workflow.py:768 apply_schedule_identity`→`may_run_as_subject` · hộp duyệt `routes_approvals.py:33 _only_assigned` + `:143 _assert_assigned_approver` | ✅ không cửa nào lách. **F2 đã đóng** lệch tenant duy nhất giữa cửa chat và `POST /runs`. Lưu ý thiết kế (đúng, đã ghi trong docstring): nhãn ý định chỉ áp **nửa assignment**, nửa `runs.trigger` do `intent.route` + cửa confirm gác |
| B3 | **`runs.status` CHECK ↔ chat cards ↔ FE** (yêu cầu kiểm 7) | DB CHECK từ `_status_vocab.VOCAB["runs"]["status"]` (8 giá trị, ⊕`awaiting_login`) | `chat_card_schema.RUN_PHASES` (8) ✅ · `chat_cards._PHASE_TEXT` (8, có copy VI) ✅ · `chat_stream.PARKED_RUN_PHASES` ✅ · `contracts/openapi:1951` ❌ · `generated/ts` ❌ · `generated/rust` ❌ (enum **fail parse**) · `cowork/cards.ts` ❌ · `cowork/runStatus.ts` ❌ · `ui-v2/Runs.tsx` ❌ | ❌ **F3 [P1]** — khớp trong backend, **vỡ** ở contract + Cowork + Portal. `test_run_phase_vocabulary_is_the_runs_status_check_constraint` chỉ ép vế backend, nên không có test nào bắt được vế này |
| B4 | **problem+json `extensions` ↔ consumer** (yêu cầu kiểm 7) | `assert_may_run` → `extensions={"reason": decision.via, "worker_id": …}` · `_chat_dispatch` → `{"reason":"worker_not_assigned"}` · `_assert_assigned_approver` → `{"reason": via, "worker_id"}` | `errors.py:77/144` merge vào body ✅ · grep `extensions` trong `ui-v2/src`, `bff/src`, `cowork/src`, `cowork-extension/src`: **0 consumer** | ⚠️ P3 informational — handoff `perm` §4 ghi `extensions.reason`/`extensions.worker_id` như hợp đồng FE nhưng **chưa ai đọc**; không vỡ (FE hiện `detail`). Contract cũng không khai schema `Problem` |
| B5 | **Vault refusal → runtime → activity → workflow** | `session_vault.get` → `PermissionError(RUNNER_NOT_OWNER_REASON)` → `routes_portal_catalog:379` → HTTP 403 `awaiting_login_detail` = `{error, code, message, source_system, target_url}` | `runtime_session_client:88-93` đọc `detail["error"]`→`code`, `detail["code"]`→`resolution_code`, `source_system`, `target_url` | ✅ field-by-field khớp. Trace E2E thật: `v3-e2e-api-done.md` o5b…o5g (7/7 PASS qua ingress) |
| B6 | **Lỗi activity → biên Temporal → workflow** | `AwaitingLoginError` (⊂`SessionNotBoundError`), `ApplicationError.type = type(exc).__name__` | `session_resume.is_awaiting_login_failure` so **TYPE** (`AWAITING_LOGIN_TYPE="AwaitingLoginError"`), đi `__cause__` ≤10 bậc | ✅ khớp bằng type (không substring message); `AWAITING_LOGIN_TYPE` ≡ tên class bị test pin |
| B7 | **`FetchJob` ↔ `fetch_session` arity** | `fetch_session(key, worker_id, chain, on_behalf_of)` (tham số 4 mới) | `live_fetch:79` · `browser_worker:142` (`job.on_behalf_of`) · double test 4 tham số (G3 stage2) | ✅ 4 call site + 2 double đã đồng bộ. (Chính lệch arity này từng bị `except Exception` của `_handle` biến thành `SESSION_FETCH_ERROR` — ledger TD §7.1) |
| B8 | **`frontier_with_login_waits` ↔ `_run_frontier`** | wrapper trả `"done"`/kết quả `_run_frontier` | `workflow.py:2258` `if ctl == "return"` ; `_run_frontier` trả `"done"|"break"|"return"` | ✅ `"done"` nằm trong vocab; test hợp đồng tham số `test_wrapper_matches_the_real_frontier_signature` |
| B9 | **`POST /sessions/{id}/capture` response** | `{status, session_id, resumed_runs}` (field `resumed_runs` **mới**) | `routes_v2_sessions.v2_session_capture` trả **verbatim** → `ui-v2/src/lib/api.ts:161` · characterization test so **khớp dict chính xác** | ✅ (so đúng dict, không nới thành subset). Chưa khai trong contract OpenAPI — cùng nhóm nợ với F3 |
| B10 | **`tool_invocations` identity ↔ audit** | `mcp_call._finish(..., identity=outcome.identity)` → `identity_kind`/`identity_sub` (COALESCE) + `activity_audit` payload | DDL `worker_service_grants` ⊕ 2 cột + CHECK `identity_kind IN ('user','service')`; `CallIdentity.kind` ∈ đúng 2 giá trị đó | ✅ vocab code ≡ CHECK DB. Trace E2E: o6c `[('leave_balance','user','finance.lead'), ('ticket_create','user','finance.lead')]` |
| B11 | **grant effects: surface ↔ run-time gate** | `resolve_declared_effects` đọc `mcp_policy.resolve_tool_policy().effects` (cùng cửa run-time dùng) | `assert_service_identity_allowed` re-đọc `policy.effects` mỗi lần gọi, từ chối `write` **trước** mọi lookup | ✅ hai phía cùng nguồn policy. `resolve_failed` ⇒ fail-closed (`ServiceGrantInvalid`), không coi là "không có gì" |

---

## 4. Tech-freshness (Context7 + version resolve thật)

`.venv/bin/pip show` → **pydantic 2.14.1** · **psycopg 3.3.6** · **temporalio 1.30.0** · fastapi 0.115.2 · httpx 0.28.1.

| Dep | Context7 | Kết quả |
|---|---|---|
| **temporalio** | `/temporalio/sdk-python` (1851 snippet, reputation High) — truy "wait_condition timeout + signal patterns" | **Verified.** `wait_condition(fn, *, timeout)` raise **`asyncio.TimeoutError`** ("internally backed by `asyncio.wait_for`"); khuôn chính thức trong README **chính là** `try: await workflow.wait_condition(...) except asyncio.TimeoutError:` ⇒ `frontier_with_login_waits` đúng pattern hiện hành. Bảng "Workflow-side errors" xác nhận `NondeterminismError` raise lúc replay ⇒ **cơ sở cho F11** (thu hẹp except để không che nó). `CancelledError` ⊂ `BaseException` nên huỷ run truyền qua. Context7 index ghi version 1.27.0 < 1.30.0 đang dùng, nhưng API `wait_condition`/`@workflow.signal` không đổi giữa hai mốc — không có deprecation nào áp vào code lát này. |
| **psycopg** | — | **unverified qua Context7** (không truy trong lượt này). Dùng đúng khuôn repo đã có: driver sync, **không ORM**, SQL parameterized (`%(name)s` / `%s`), `conn.cursor()` context manager, `row_factory=dict_row` (mọi `_rows`/`fetch_rows` đọc theo tên cột). 0 f-string ghép giá trị vào query — đã soi từng câu mới (`_UNITS_SQL`, `_fragments`, `_CANDIDATE_BY_*`, `find_live_grant`, `pending_login_waits`). Nội suy f-string **chỉ** ở DDL với hằng số module (`MEMBER_KINDS`, `GRANTABLE_EFFECTS`, `TABLE_SERVICE_GRANTS`) — đúng khuôn `_core_ddl_*` có sẵn, không có input người dùng. |
| **pydantic** | — | **unverified qua Context7**. Dùng v2 API hiện hành: `ConfigDict(extra="forbid")` (`MemberCreateBody`) và `Field(default=…, ge=…, le=…)` (`GrantBody.expires_in_days`) — không có `class Config` / `@validator` kiểu v1 trong file mới. |

---

## 5. Test — output THẬT

PG thật container `agentos-test-pg` cổng **5434**, **`-n 0`** (tắt xdist), **từng file một** (4 reviewer chạy song song cùng PG — theo cảnh báo trong prompt; 0 dòng `server closed the connection unexpectedly` trong lượt cuối).

```bash
PW=$(docker inspect agentos-test-pg --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^POSTGRES_PASSWORD=//p')
AGENTOPS_TEST_PG_URL=postgresql://agentos:$PW@127.0.0.1:5434/agentos_test \
  .venv/bin/python -m pytest <file> -q -n 0 -p no:cacheprovider
```

### 5.1 Lượt cuối sau mọi bản patch — 29 file, 500 passed, 0 failed

```
test_tb_perm_membership :: 24 passed in 9.61s          test_mcp_user_token :: 6 passed in 3.99s
test_tb_perm_runs_door :: 8 passed in 14.84s           test_mcp_client_hub :: 13 passed in 7.60s
test_tb_perm_intent_door :: 13 passed in 5.61s         test_session_vault_tenant :: 18 passed in 8.65s
test_tb_perm_approvals :: 12 passed in 6.11s           test_session_vault_entity :: 7 passed in 4.41s
test_tb_perm_members_api :: 17 passed in 41.44s        test_runtime_session_read :: 10 passed in 16.63s
test_tb_byot_awaiting_login :: 16 passed in 7.06s      test_browser_worker_recording_cutover :: 3 passed
test_tb_byot_session_runner :: 15 passed in 8.03s      test_browser_worker_replay_failloud :: 4 passed
test_tb_byot_service_grants :: 33 passed in 13.71s     test_chat_cards_schema :: 34 passed in 13.34s
test_tb_byot_audit_and_api :: 16 passed in 11.07s      test_chat_stream_frames :: 20 passed in 9.15s
test_tb_byot_resume :: 21 passed in 11.48s             test_workflow_lifecycle_api :: 40 passed in 17.89s
test_tb_owner_backfill :: 12 passed in 7.36s           test_intent_gateway :: 28 passed in 15.77s
test_intent_events :: 21 passed in 9.68s               test_rbac_matrix :: 36 passed in 13.66s
test_migration_pg_integration :: 8 passed in 5.39s     test_service_session :: 16 passed in 8.57s
test_fetch_queue_routing :: 16 passed in 7.56s         test_approvals_separation_of_duties :: 5 passed
test_run_start_binding :: 6 passed in 3.64s
test_routes_sessions_runs_characterization :: 53 passed, 1 warning in 69.57s
```

Delta số test do lượt review thêm vào: `test_tb_perm_membership` 23→**24** · `test_tb_perm_intent_door` 12→**13** · `test_tb_perm_members_api` 16→**17** · `test_routes_sessions_runs_characterization` 52→**53** · `test_tb_byot_service_grants` 32→**33**.

### 5.2 Đỏ-khi-gỡ — 4/4 đã CHỨNG MINH (gỡ bản sửa ⇒ đỏ ⇒ phục hồi ⇒ xanh)

| Bản sửa | Gỡ ⇒ | Output thật |
|---|---|---|
| **F1** `actor=p.username` → `meta.get("actor") or p.username` | 1 failed | `AssertionError: the resume hook must be scoped to the authenticated caller, not to sessions.actor (got ['other.person'])` |
| **F2** thêm lại `OR tenant_id IS NULL` | 1 failed | `FAILED test_tb_perm_intent_door.py::test_chat_confirm_refuses_a_workflow_outside_the_callers_tenant` — `1 failed, 12 passed` |
| **F9 + F10** bỏ 2 vế lọc tenant | 2 failed | `FAILED test_tb_perm_membership.py::test_the_ancestor_walk_never_leaves_the_tenant` · `FAILED test_tb_perm_members_api.py::test_an_org_unit_label_never_resolves_across_tenants` — `2 failed` |
| **F5** `field(default="", repr=False)` → `= ""` | 2 failed | `FAILED …::test_licensed_read_call_uses_the_service_secret` · `FAILED …::test_the_user_token_is_also_kept_out_of_the_identity_repr` — `2 failed, 31 passed` |

Mọi file thực nghiệm đã phục hồi **byte-identical** (`cmp -s` với snapshot post-fix: 5/5 `OK`); snapshot tạm đã xoá; worktree review đã `git worktree remove`.

### 5.3 Cổng code-health / bảo mật

```
$ .venv/bin/python -m ruff check <14 file đã sửa>
All checks passed!

$ bash scripts/lint-guardrails.sh
PASSED WITH WARNINGS: 61 warning(s)            ← 0 BLOCKED

$ bash scripts/secret-scan.sh <14 file đã sửa>
BLOCK=0  WARN=0  INFO=0    CLEAN
```

LOC vs budget (route 400 · khác 500 · test 800): `workflow.py` **2547** (baseline ceiling 2547, **không tăng**) · `membership.py` 486/500 · `dispatch.py` 342/500 · `session_resume.py` 425/500 · `routes_sessions.py` **395**/400 · `routes_sessions_resume.py` 113/400 · `routes_worker_members.py` 276/400 · `mcp_client_hub.py` 397/500 · `worker_service_grants.py` 164/500 · test ≤ 731/800.

> ⚠️ Ghi lại một lần guardrail **BLOCK** trong lượt này và cách xử: khối comment giải thích F1 đẩy `routes_sessions.py` lên **405 > 400** (`BLOCKED: … no legacy baseline`). Theo §6.2 ("giữ-hoặc-giảm", cấm nới baseline) tôi **không** thêm baseline mà **chuyển lý do sang `routes_sessions_resume.py`** — module sở hữu luật scope, còn 113/400 — và để lại 4 dòng trỏ sang. Kết quả 405 → **395**, guardrails về PASSED. Lý do không bị cắt, chỉ đổi chỗ về đúng chủ.

---

## 6. Đỏ KHÔNG do nhánh — đã chứng minh trên baseline sạch, KHÔNG sửa (§10 · §13.3.7)

Worktree `HEAD @ 39bce9d` (`git worktree add --detach`, chỉ đọc, đã xoá).

| Test | HEAD | Working tree | Verdict |
|---|---|---|---|
| `test_session_vault_characterization.py::test_class_attribute_set_is_exactly_the_documented_surface` | **1 failed** — `Extra items in the left set: 'encrypt_bytes', 'decrypt_bytes'` | 1 failed, 73 passed (y nguyên) | **đỏ sẵn** — đã có đề xuất ledger TD-0477 ở handoff `byot` |
| `test_temporal_ai_generated.py::test_ai_generated_and_noop_execute_on_temporal` | **failed** | failed | **đỏ sẵn** |
| `test_temporal_ai_generated.py::test_inprocess_executor_runs_ai_generated_and_noop` | **failed** | failed | **đỏ sẵn** |

`test_temporal_ai_generated`: HEAD = `2 failed, 4 passed`, working tree = `2 failed, 4 passed` — **cùng tập, cùng số**. Lỗi là `assert isinstance(dev_clean, list) and len(dev_clean) == 12` nhận về `{'__kind__': 'agentos.frame_envelope/v1', ...}` (frame envelope thay cho list) — không liên quan bất kỳ module nào trong FILES. Handoff `byot` §5.2 từng nêu bộ này là cổng replay-determinism của IR-1; **nay nó đỏ sẵn vì lý do khác (frame envelope)**, nên IR-1 chưa được bộ này chứng minh ⇒ xem §7.1 TD-R4.

Verdict chung: **nhánh + lượt review KHÔNG thêm net-new failure.**

---

## 7. Ledger đề nghị (tôi KHÔNG sửa `docs/techdebt/TECHDEBT.md` theo giao kèo — ID để orchestrator cấp)

### 7.1 Dòng mới từ lượt review này

| Ngày | Sev | Area | Nguồn | Mô tả | Fix đề xuất | Status |
|---|---|---|---|---|---|---|
| 2026-10-18 | **P1** | contracts/ui/cowork | review perm+byot F3 | **`awaiting_login` không đi qua biên.** Backend mở vốn từ (`_status_vocab:118`, `RUN_PHASES`, `PARKED_RUN_PHASES`) nhưng: `contracts/openapi/agentos-core.yaml:1951` `RunStatus` enum thiếu nó ⇒ client TS/Rust/Python sinh ra đều thiếu; `contracts/generated/rust/schemas.rs:830-840` `ChatCardPhase::from_str` trả `Err("invalid value")` và enum **không có `#[serde(other)]`** ⇒ thẻ `run_status{phase:"awaiting_login"}` **không deserialize được** ở Cowork; `apps/cowork/src/cards.ts:22` `RUN_PHASES` thiếu ⇒ `phaseLabel()` không có case ⇒ nhãn rỗng; `apps/cowork/src/runStatus.ts:30` `isWaitingForPerson` chỉ `=== "awaiting_approval"` ⇒ Cowork coi ca làm đã đỗ là chưa đỗ và chờ event backend đã ngừng gửi (`chat_stream` kết thúc lượt ở `PARKED_RUN_PHASES`); `services/ui-v2/src/pages/Runs.tsx:58` tab "Đang chờ" lọc `["pending","awaiting_approval","queued"]` ⇒ ca làm đỗ **không xuất hiện ở đúng tab người dùng sẽ tìm**. Trái câu Design O-5 "thông báo Portal + Cowork". | Thêm `awaiting_login` vào enum contract rồi **regen** TS/Rust/Python; `cards.ts::RUN_PHASES` + `phaseLabel`; đổi `isWaitingForPerson` sang tập (khuôn `PARKED_RUN_PHASES`); thêm vào tab chờ của `Runs.tsx`. Thêm **một** contract test ép "enum contract ≡ `_status_vocab`" để biên này không lặng lẽ lệch lần nữa. | Open |
| 2026-10-18 | **P1** | api (đỏ sẵn trên HEAD) | review perm+byot B-1 | `POST /sessions/{id}/capture` (`routes_sessions.py:205`) **không gác chủ sở hữu** — chỉ `sessions.manage` + tenant, trong khi route sinh đôi `routes_sessions_bindings.py:72` gác `if not p.is_admin and meta.get("actor") != p.username`. Người cùng tenant ghi đè được blob phiên của người khác (`vault.put` giữ `actor` cũ nên hàng vẫn "thuộc" nạn nhân). **Chứng minh đỏ sẵn**: `git show HEAD:services/api/routes_sessions.py` dòng 205-215 không có cổng nào. F1 đã chặn phần khuếch đại mới (resume theo chủ hàng), gốc vẫn còn. | Thêm cổng `owner-or-admin` đúng khuôn `routes_sessions_bindings.py:72`. **Cần B** (§8) vì đổi semantics auth của route đang chạy. | Open |
| 2026-10-18 | P3 | api | review perm+byot F8 | `routes_service_grants.py:71,118,129` trả lỗi bằng `HTTPException(403/422,{dict})` còn route sinh đôi cùng lát `routes_worker_members.py` dùng `workflow_problem` (RFC 9457 + `error_registry` + VI/EN + `resolution`). Hai hình dáng lỗi cho cùng bề mặt quản trị. (`routes_portal_catalog.py` cũng vậy ⇒ nợ có sẵn của họ route, không phải đường mới.) | Nhất quán `workflow_problem` + đăng ký `GRANT_NOT_ALLOWED`/`TENANT_REQUIRED` vào `error_registry`, làm cùng lúc với lát FE tiêu thụ (đổi shape lỗi phải sửa cả hai phía). | Open |
| 2026-10-18 | P3 | test (đỏ sẵn trên HEAD) | review perm+byot §6 | `test_temporal_ai_generated.py` 2 test đỏ (`test_ai_generated_and_noop_execute_on_temporal`, `test_inprocess_executor_runs_ai_generated_and_noop`): `assert isinstance(dev_clean, list) and len(dev_clean)==12` nhận `{'__kind__':'agentos.frame_envelope/v1',…}`. **Đỏ y nguyên trên HEAD `39bce9d`** (2 failed/4 passed cả hai bên), không liên quan FILES. Hệ quả: đây là bộ mà handoff `byot` §5.2 chỉ định làm cổng **replay-determinism cho IR-1** (`frontier_with_login_waits`) ⇒ cổng đó **hiện chưa được chứng minh**. | Sửa assertion sang shape frame-envelope (hoặc unwrap `records`); rồi chạy lại làm cổng determinism của IR-1. Ngoài scope lượt review. | Open |
| 2026-10-18 | P3 | runtime/workers | review perm+byot | `workflow_owner_backfill.unassigned_worker_name`: `tenant_id` bắt đầu bằng chữ số (vd `123shop`) ⇒ `"An Chờ Giao 123shop"` **không khớp** `_SYSTEM_WORKER_PATTERN` (`registry.py:123`, yêu cầu `[A-ZÀ-Ỹ]` đầu từ). `ensure_unassigned_worker` INSERT bằng SQL thẳng nên hàng vẫn tạo, nhưng registry **bỏ qua âm thầm** ⇒ nhân viên số giữ chỗ vô hình. Tenant thật (`fptshop`, `long_chau`) không chạm; chỉ là bẫy cho tenant tương lai. | Prefix một chữ cái khi word bắt đầu bằng số, hoặc validate qua `_validate_display_name` trước khi INSERT và fail loud. | Open |

### 7.2 Xác nhận lại các dòng đã đề xuất ở handoff trước (vẫn đúng, nên cấp ID)

TD-0477 (`test_session_vault_characterization` đỏ sẵn — **tôi đã tự chứng minh lại** trên worktree HEAD, §6) · TD-0478 / AD-4 (signal ghép kênh `approve`) · P1 `tenant_visibility` từ `v3-e2e-api-done.md` §4 → **đã CLOSE bởi AD-1**, code đã bỏ nhánh và F4 đã dọn phần còn sót ⇒ đề nghị đánh `Done (AD-1 + review F4)` thay vì Open · P1 test-infra `-n auto` sinh false red · P3 `chat_cards.py` đúng 500 LOC · P3 `browser_worker._handle` `except Exception` che lỗi arity · P3 `resolve_login_wait` không rebind `_session_worker_map` · P3 `session_ref` treo từ ETL · P2 `test_proof_lifecycle_e2e` assert `"active"` vs `"published"` · P2 `test_capture_then_get_reports_captured_status` (**nay XANH** — 53 passed, đề nghị đóng).

---

## 8. Cần B quyết — 1 việc

**Cổng chủ sở hữu cho `POST /sessions/{id}/capture`** (B-1 ở §1, ledger §7.1).

Đã kiểm, không đoán:
* `routes_sessions.py:205-210` — chỉ `Depends(require_permission("sessions.manage"))`; `meta = vault._read_meta(session_id, tenant_id=tid)` lọc **tenant**, không lọc chủ;
* `vault.put` (`session_vault.py:184`) không có cổng nào, và capture gọi nó với `actor=meta.get("actor")` ⇒ blob bị ghi đè nhưng hàng **vẫn mang tên chủ cũ**;
* route sinh đôi `routes_sessions_bindings.py:72` **có** cổng: `if not p.is_admin and meta.get("actor") != p.username`;
* `session_vault.get` cho caller **human** cũng đòi `actor == owner` (trừ admin) — tức đọc thì gác, ghi thì không;
* **đỏ sẵn trên HEAD** (`git show HEAD:…` cùng đoạn, không có cổng);
* caller: `ui-v2/src/lib/api.ts:161` → `routes_v2_sessions.py:60` → `session_capture`; không có caller service/internal nào (đã grep `services`, `scripts`, `apps`).

Vì sao tôi **không** tự sửa: thêm cổng auth vào một route đang chạy là **đổi semantics**, không phải sửa lệch nhất quán; §10 chỉ cho sửa ngoài scope khi là P0 đang xảy ra, và §11 coi "M quyết architecture không có B input" là BLOCK. F1 đã bịt đường khai thác mà lát này mở ra, nên việc này không chặn O-5.

Ba phương án:
1. **Gác owner-or-admin** đúng khuôn `routes_sessions_bindings.py:72` (khuyến nghị — khôi phục đối xứng đọc/ghi, caller duy nhất là chính chủ nên không vỡ luồng).
2. Gác owner **và** cho phép `sessions.admin` tường minh (nếu có nghiệp vụ "IT capture hộ").
3. Giữ nguyên + ghi vào spec rằng phiên là tài sản **chung trong tenant** — không khuyến nghị: trái chính luật BYOT của O-5 và trái `session_vault.get` phía đọc.

*(Ngoài ra, xin B xác nhận — không chặn: F3 cần một lát FE/Cowork/contracts để O-5 "thông báo Portal + Cowork" thành thật. Hiện backend đỗ đúng, nhưng Cowork **không parse được** thẻ và Portal không hiện ở tab chờ.)*

---

## 9. File đã sửa trong lượt review (14 — mỗi file trace về đúng 1 finding)

| File | Finding | Ghi chú |
|---|---|---|
| `services/api/routes_sessions.py` | F1 | 395/400 LOC (đã tránh BLOCK bằng cách chuyển lý do, không nới baseline) |
| `services/api/routes_sessions_resume.py` | F1 | nhận lý do scope (chủ của luật) |
| `services/runtime/intent/dispatch.py` | F2 | bỏ `OR tenant_id IS NULL` |
| `services/runtime/workers/membership.py` | F4 + F10 | hoàn tất bỏ carve-out AD-1 + lọc tenant bước đệ quy |
| `services/runtime/tools/mcp_client_hub.py` | F5 | `field(repr=False)` + import `field` |
| `services/runtime/workflow.py` | F6 | **net-zero**, 2547 → 2547 |
| `services/runtime/migrations/worker_service_grants.py` | F7 | chỉ docstring |
| `services/api/routes_worker_members.py` | F9 | lọc tenant khi tra tên đơn vị |
| `services/runtime/session_resume.py` | F11 | thu hẹp `except` + import `asyncio` trong hàm |
| `services/tests/test_tb_perm_intent_door.py` | pin F2 | +1 test |
| `services/tests/test_tb_perm_membership.py` | pin F10 | +1 test |
| `services/tests/test_tb_perm_members_api.py` | pin F9 | +1 test |
| `services/tests/test_routes_sessions_runs_characterization.py` | pin F1 | +1 test |
| `services/tests/test_tb_byot_service_grants.py` | pin F5 | +1 test, +3 assert |

**KHÔNG chạm**: `docs/techdebt/TECHDEBT.md` · `docs/specs/**` · `contracts/**` · `services/ui-v2/**` · `apps/**` · bất kỳ file ngoài FILES. Không commit, không push, không deploy, không chạm cụm kind.

---

## 10. VERDICT

**SẴN SÀNG cho vùng QUYỀN + BYOT (O-3, O-4, O-6, O-7) — CHƯA SẴN SÀNG cho O-5 đầu-cuối.**

Đạt: 0 finding P0–P3 actionable còn lại **trong FILES** (9/9 đã patch, 4 bản sửa logic có đỏ-khi-gỡ) · 29 file test **500 passed, 0 failed do nhánh** · 3 đỏ sẵn đã chứng minh trên `HEAD 39bce9d` · guardrails **0 BLOCKED** · ruff sạch · secret-scan **CLEAN** · `workflow.py` giữ trần 2547 · SQL predicate ≡ Python decision có test truth-table **PASSED** · 5 cửa quyền dùng **một** hàm, không cửa nào lách (lệch tenant cuối cùng đã đóng ở F2) · BYOT `session.actor == on_behalf_of` xuyên 4 chặng, `client_credentials` chỉ với grant còn hạn + chỉ đọc, tool ghi luôn bị từ chối trước mọi lookup · `awaiting_login` non-terminal, park → signal → chạy tiếp từ đúng bước, huỷ được · migration idempotent + TIMESTAMPTZ + soft-delete, SQL parameterized, auth default DENY trên mọi route mới · audit ghi `identity_kind`/`identity_sub`/`service_grant_id` · không rò secret (F5 đã khoá cả repr).

Còn lại để O-5 **dùng được thật**: **F3 [P1]** — `awaiting_login` phải đi hết biên tới contracts + Cowork + Portal. Cowork hiện **không deserialize được** thẻ của ca làm đã đỗ (Rust enum không có nhánh + không `#[serde(other)]`) và Portal không hiện nó ở tab chờ, nên câu Design "thông báo Portal + Cowork" chưa thành. Ngoài FILES ⇒ phải do lát FE/Cowork/contracts làm, không phải lượt này.

Và **B-1 [P1, đỏ sẵn]** chờ B quyết (§8) — không chặn O-5.
