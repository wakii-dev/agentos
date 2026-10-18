# v3-teach-byot — agent `byot` (O-5 + O-6 + O-7 backend) — stage done

> Spec: `docs/specs/v3-teach-byot.html` (B duyệt 2026-10-17 18:21) · Orchestrator: `docs/_handoff/v3-teach-byot-device.md`
> Nhánh `feat/v3-golden2-leave-cowork` · KHÔNG commit, KHÔNG push · origin đã verify `…/aix-bo/agentos.git`
> Trạng thái: **wave 2 XONG** — O-5 đầy đủ (chờ-có-thể-giải-quyết + đăng nhập xong chạy tiếp), O-6 xong (wave 1), O-7 phần backend xong.
> Đọc file này từ §4 (IR phải áp) và §5 (bằng chứng + 3 việc CHẶN của lát khác).

## 1. Vị trí trong harness (§0 / §13.1.1)

| Outcome | Harness component | Tầng sửa (generic) |
|---|---|---|
| O-5 phiên của chính người chạy | **Security** (vault) + **Orchestration** (thread danh tính qua run ctx) | `session_vault.get` — một cổng đọc duy nhất, mọi caller service đi qua |
| O-5 `awaiting_login` (dừng) | **Validation / Governance** (fail-loud) | `session_runner_gate.py` — một chỗ sinh lỗi, activity chỉ raise |
| O-5 chờ + chạy tiếp (wave 2) | **Governance (HITL)** + **Orchestration** (durable wait) | `session_resume.py` — park vào hộp việc có sẵn, chờ signal, vào lại frontier với **bước chưa xong** |
| O-6 danh tính dịch vụ có cấp phép | **Governance** (policy là DATA) + **Observability** (audit identity) | `worker_service_grants` + `mcp_client_hub._resolve_token` |
| O-7 chủ quy trình (backend) | **Governance** (ownership là dữ liệu) | `migrations/workflow_owner_backfill.py` — backfill generic + cổng publish fail-loud |

Không mở đường thứ hai: KHÔNG vault/secret-store mới, KHÔNG hộp việc thứ hai, KHÔNG signal channel mới, KHÔNG scheduler mới, KHÔNG gọi LLM.
Canonical path dùng lại: `session_vault.get` · `runtime_session_client.fetch_session` → `POST /runtime/sessions/{key}/storage-state` · `human_inbox.create_task/complete_task` (một writer duy nhất của `human_tasks`) · `Store.set_run_status` (một writer trạng thái run) · signal `approve` + `app._signal_workflow_approve` (SignalWithStart) · `RunWorkflow._run_frontier` (không scheduler mới) · `mcp_client_hub.call_tool` · `mcp_policy.resolve_tool_policy`.

## 2. Quyết định thiết kế (đã verify trên code, không đoán)

### D-1 · Vault phân loại khoá, không phụ thuộc kỷ luật caller
`session_vault.get(caller_kind="service")` phục vụ HAI lớp bí mật: **phiên đăng nhập của NGƯỜI** (`sess_*`) và **bí mật của MÁY** (`api_cred:{tenant}:{op_ref}:{kind}`, `social_token:{tenant}:{platform}:{page}`). Cổng chủ-sở-hữu chỉ áp lớp thứ nhất; phân loại nằm **trong vault theo namespace khoá** (`is_personal_login_session`), KHÔNG theo tham số caller. Namespace lạ ⇒ coi là phiên cá nhân ⇒ fail-loud.

### D-2 · `on_behalf_of` BẮT BUỘC cho service đọc phiên cá nhân
Thiếu ⇒ `PermissionError("session_not_owned_by_runner")`. Không có chế độ "không truyền thì bỏ qua". Thứ tự cổng giữ nguyên nguyên tắc che thông tin đã có: `policy (human)` → `service cần tenant` → `tenant mismatch` → `binding` → **`runner ownership`** → `revoked` → `expired`.

### D-3 · Carve-out DUY NHẤT = `session_worker_binding.service_eligible = TRUE`
Cơ chế đã có (`base_schema`), do **chủ phiên tự uỷ quyền** qua `POST /sessions/{id}/service-authorize` (`routes_sessions_bindings.py:210`, owner/admin-gated), mặc định FALSE ⇒ đóng mặc định.

### D-4 · `on_behalf_of` lấy từ đâu (một hàm dùng chung)
`session_runner_gate.resolve_run_actor(ctx)`: `_on_behalf_of` (stamp tường minh) → `initiator` → bản nested `inputs["_inputs"]`. Sentinel `"scheduler"` KHÔNG phải người ⇒ None ⇒ fail-loud. Lịch chạy: `stamp_schedule_actor` (orchestrator đã nối qua `schedule_identity.py`).

### D-5 · `awaiting_login` KHÔNG kết thúc ca làm — **wave 2 đã làm xong**
Wave 1 chỉ dừng-và-báo. Wave 2 thêm đúng câu Design của spec (*"trạng thái `awaiting_login` (degrade-to-resolvable), thông báo Portal + Cowork, tiếp tục bằng signal"*):

1. **Park (phía activity, có DB)** — `session_resume.park_and_raise_awaiting_login`: ghi **một** việc vào hộp việc HITL **đã có** (`human_tasks`, `task_type='login_required'`, title `Cần đăng nhập <hệ thống>`, `assignee` = người ca làm chạy cho, `run_id`/`step_id`/`source_system`) qua `human_inbox.create_task`, rồi `set_run_status(run_id, "awaiting_login")` + audit `run.awaiting_login`. Idempotent theo (run, step) nên Temporal retry không spam hộp việc. Park TRƯỚC rồi mới raise ⇒ không bao giờ có ca làm fail mà không có thông báo.
2. **Chờ (phía workflow, deterministic)** — `session_resume.frontier_with_login_waits` bọc `_run_frontier`: bắt lỗi `awaiting_login`, `workflow.wait_condition` tới khi có signal (timeout 2h), rồi **vào lại frontier với CHỈ các bước chưa có `outputs`** ⇒ chạy tiếp **từ đúng bước đó**, bước đã xong không chạy lại. Chặn vòng lặp vô hạn: tối đa 3 lần chờ/ca làm, hết thì fail với **nguyên nhân gốc** (vẫn có hướng dẫn đăng nhập), không phải lỗi timeout vô nghĩa.
3. **Đăng nhập xong (phía API)** — hook ở `POST /sessions/{id}/capture` → `routes_sessions_resume.resume_shifts_awaiting_login`: tìm việc chờ của **đúng người + đúng cổng + đúng tenant**, `complete_task`, `set_run_status(..., "running")`, rồi gửi signal cho workflow của run.

**Vì sao `awaiting_login` phải là status MỚI (không dùng `degraded`):** `Store.set_run_status` coi `degraded` là **terminal** (`status NOT IN ('succeeded','failed','cancelled','degraded')`) ⇒ ghi `degraded` sẽ **chốt cứng** hàng run, không bao giờ về `running` được nữa. `awaiting_login` là **non-terminal** nên giữ đúng chuỗi `awaiting_login → running → succeeded`.

### D-6 · O-6: `client_credentials` phải có bản ghi cấp phép còn hạn
`token_strategy` mặc định `'user'` đã đúng sẵn (DDL + `loader.py:212`) — thêm test chốt. Mới: bảng `worker_service_grants`; `mcp_client_hub._resolve_token` khi `token_strategy == "client_credentials"`: (1) `effects == "write"` ⇒ từ chối luôn (`reason="not_permitted"`); (2) phải có grant còn hạn `(tenant, worker_id, server_key, tool|'*')`, `revoked_at IS NULL`, `expires_at > now()`; (3) không có/hết hạn ⇒ `reason="auth"` nêu rõ việc phải làm. Audit `identity_kind ∈ {user, service}` + `identity_sub`.

### D-7 · Dùng lại kênh signal `approve` thay vì thêm `@workflow.signal` mới — **đánh đổi, ghi nợ**
`frontier_with_login_waits` chờ trên `wf._signal_seq[login:<run_id>]` — chính bộ đếm mà handler `approve` **đã có** của `RunWorkflow` tăng, và API gửi bằng `app._signal_workflow_approve` (SignalWithStart: giao cho execution đang chạy, tự chữa handle bị mất). Khoá có namespace `login:` nên **không thể trùng** approval id (`_await_terminal` chỉ đọc khoá approval).
**Lý do:** `workflow.py` đang **đúng ceiling 2547 LOC** nên IR phải **net-zero dòng**; thêm một `@workflow.signal` + field `__init__` là +4..5 dòng. Cơ chế được tái dùng là y nguyên ("một người vừa làm xong việc ca làm đang chờ, khoá theo id"), chỉ khác namespace khoá. Khoá suy ra từ `run_id` ở **cả hai phía** nên không cần nhồi gì vào payload lỗi của Temporal (Temporal chỉ giữ `type` + `message`).
**Nợ (ghi ledger, IR-4):** tên signal riêng `session_ready` vẫn là hình dáng đúng về lâu dài; làm khi `workflow.py` có chỗ (tách bớt hoặc hạ ceiling).

### D-8 · O-7: map chủ quy trình bằng DỮ LIỆU, không bảng per-case
`migrations/workflow_owner_backfill.py` đi từ tín hiệu **mạnh → yếu**, tất cả là dữ liệu (tenant / org unit / domain), không có tên use case nào:
1. **cùng org unit** của quy trình (`workflows.org_unit_id`) — tín hiệu mạnh nhất;
2. **cùng domain** — `workers.org_unit_id → org_units.domain` so với `workflows.domain`. ⚠️ Đã kiểm: **`workers` KHÔNG có cột `domain`**, nên "nhân viên số cùng domain" chỉ có một cách đọc trung thực là join qua org unit;
3. **nhân viên số "Chưa phân công — <tenant>"** của tenant, tạo khi cần.
Thứ tự ứng viên deterministic: chỉ `active` → đang sở hữu nhiều quy trình nhất → `created_at` → `worker_id`, nên chạy 2 lần cho cùng kết quả. Tên placeholder phải có tenant vì `uq_workers_display_name_ci` là **global** (một "Chưa phân công" trơ sẽ vỡ ở tenant thứ hai); `worker_id` suy ra bằng sha1 nên idempotent.
**Vì sao KHÔNG dùng CHECK `status='published' ⇒ worker_id IS NOT NULL`:** đã kiểm `ai/builtin_usecase_teams.py:188` seed `INSERT INTO workflows (… ) VALUES (…,'published','seed',…)` **không có** `worker_id` ⇒ CHECK sẽ làm **vỡ seed lúc boot** mọi cụm mới. Nên: cổng fail-loud cho đường **người** (IR-3), backfill giữ đăng ký cho đường **máy** (seed vẫn sinh hàng mất chủ mỗi lần boot, backfill hội tụ lại, idempotent).

### D-9 · Rút `TestSessionVault` ra khỏi `conftest.py` (bắt buộc, do guardrail)
Wave 1 thêm cổng BYOT vào test double ⇒ `conftest.py` **1283 LOC > ceiling 1270** ⇒ `scripts/lint-guardrails.sh` **BLOCK**, và §6.2 cấm nâng ceiling ("giữ-hoặc-giảm"). Thay vì nâng, đã **rút class ra** `services/tests/_session_vault_double.py` + re-export ở conftest: **conftest 1283 → 799** (dưới cả budget 800, không còn cần baseline), double 516 (budget 800 vì nằm trong `*/tests/*`). 18 file test import `from services.tests.conftest import TestSessionVault` **không phải sửa gì**.
Kèm theo: **chính sách không còn bị chép đôi** — rút `session_vault.service_read_denied(...)` làm **một** predicate (binding + runner-ownership + carve-out `service_eligible`), production `get()` và test double **cùng gọi** nó. Trước đó double tự chép lại quyết định — đúng là lý do khoảng trống BYOT từng xanh trong test mà vẫn thật trên production.

## 3. FILES (của `byot`)

| File | TT | Việc |
|---|---|---|
| `services/runtime/session_vault.py` | sửa | `on_behalf_of` + cổng chủ-sở-hữu + `is_personal_login_session`; **wave 2**: rút `service_read_denied` (một chủ của luật) |
| `services/runtime/session_runner_gate.py` | **mới** | `resolve_run_actor`, `schedule_run_actor`, `stamp_schedule_actor`, `raise_awaiting_login`, `AWAITING_LOGIN_CODE/TYPE` |
| `services/runtime/session_resume.py` | **mới (wave 2)** | park → chờ signal → vào lại frontier với bước chưa xong; đọc/ghi việc chờ |
| `services/runtime/operations/base.py` | sửa (wave 2) | `AwaitingLoginError(SessionNotBoundError)` — **type** là thứ duy nhất đi qua biên Temporal |
| `services/runtime/human_inbox.py` | sửa (wave 2) | `create_task(run_id, step_id, assignee, source_system)` + `complete_task` trả `bool` (ai thực sự xử lý) + `login_required` |
| `services/runtime/migrations/run_awaiting_login.py` | **mới (wave 2)** | nới `chk_runs_status` + 4 cột `human_tasks` + 2 index, idempotent |
| `services/runtime/migrations/_status_vocab.py` | sửa (wave 2) | `runs.status` ⊕ `awaiting_login` (DDL ≡ vocabulary by construction) |
| `services/runtime/migrations/workflow_owner_backfill.py` | **mới (wave 2)** | backfill chủ quy trình generic + `missing_owner_reason` (cổng publish) |
| `services/api/routes_sessions.py` | sửa (wave 2) | hook "sau khi đăng nhập" ở `POST /sessions/{id}/capture` (393 LOC ≤ 400) |
| `services/api/routes_sessions_resume.py` | **mới (wave 2)** | nửa API của resume (transport signal); tách do budget route 400 |
| `services/runtime/activities/recording_fetch.py` | sửa | stamp `on_behalf_of`; **wave 2**: park trước khi raise |
| `services/runtime/activities/live_fetch.py` | sửa | `_read_session_state` truyền `on_behalf_of`; **wave 2**: park trước khi raise |
| `services/runtime/runtime_session_client.py` | sửa | truyền `on_behalf_of` trong body |
| `services/api/routes_portal_catalog.py` | sửa | nhận `on_behalf_of`, map 403 `SESSION_NOT_OWNED_BY_RUNNER` + `source_system`/`target_url` |
| `services/runtime/browser_worker.py` | sửa | `FetchJob.on_behalf_of` → `fetch_session`; map code mới |
| `services/runtime/tools/service_grants.py` · `migrations/worker_service_grants.py` · `api/routes_service_grants.py` | **mới** | O-6: store + DDL + route cấp/thu hồi/liệt kê |
| `services/runtime/tools/mcp_client_hub.py` · `activities/mcp_call.py` | sửa | gate `client_credentials`; audit `identity_kind`/`identity_sub` |
| `services/tests/test_tb_byot_*.py` (5 file) · `test_tb_owner_backfill.py` | **mới** | 106 test, đỏ-khi-gỡ |

**Sửa ngoài FILES TO WRITE — nêu rõ để orchestrator soi (đều vì "không mở đường thứ hai", không phải tiện tay):**

| File | Vì sao buộc phải sửa | Rủi ro trùng với agent khác |
|---|---|---|
| `services/runtime/human_inbox.py` | writer DUY NHẤT của `human_tasks`; tự viết INSERT thứ hai là đúng cái lỗi mà docstring bảng này kể lại | Không agent nào trong wave chạm (đã grep) |
| `services/runtime/operations/base.py` | nhà của `SessionNotBoundError`; đặt type mới ở nơi khác là chia họ lỗi | Không |
| `services/runtime/migrations/_status_vocab.py` | một nguồn của DDL + validation; sửa migration mà không sửa vocab ⇒ `test_fresh_schema_checks_match_the_vocabulary` đỏ | ⚠️ `device-be` có thể chạm (các enum `edge_*`) — khác dòng, xa nhau |
| `services/tests/conftest.py` + `services/tests/_session_vault_double.py` | guardrail BLOCK (D-9); không sửa thì **không commit được** | ⚠️ conftest là hạ tầng test chung — thay đổi lớn (−484 dòng), orchestrator nên merge file này **sau** các agent khác |
| `services/tests/test_live_fetch.py` · `test_runtime_session_read.py` | hợp đồng do **wave 1 của lát này** đổi (`fetch_session(..., on_behalf_of)`); §13.1.4 buộc sửa cả hai phía trong cùng task | Không |

## 4. INTEGRATION REQUEST (orchestrator áp — file dùng chung)

### IR-1 · `services/runtime/workflow.py` — **NET-ZERO (12 dòng → 12 dòng)**, file đang đúng ceiling 2547
Thay **nguyên khối dòng 2246–2257** (lệnh kiểm: `grep -n 'ctl = await self._run_frontier' services/runtime/workflow.py`):

```python
                ctl = await self._run_frontier(
                    steps,
                    vars_,
                    outputs,
                    run_id=run_id,
                    inputs=inputs,
                    guard=_guard,
                    fail_loud_refs=_fail_loud_refs,
                    route_fetch=_route_fetch,
                    fetch_task_queue=_fetch_task_queue,
                    parallel_enabled=_parallel_frontier_enabled,
                )
```

bằng:

```python
                # O-5 (v3-teach-byot): một bước không đọc được phiên của CHÍNH người
                # chạy thì ca làm đỗ lại ở `awaiting_login` (có thông báo trong hộp
                # việc) và chờ người đó đăng nhập, rồi vào lại frontier với CHỈ các
                # bước chưa xong — chạy tiếp TỪ ĐÚNG BƯỚC ĐÓ. Logic ở `session_resume`
                # (module này đang đúng ceiling). Ca làm không đỗ thì phát ra đúng
                # cùng command theo cùng thứ tự ⇒ replay an toàn, không cần patch gate.
                from .session_resume import frontier_with_login_waits
                ctl = await frontier_with_login_waits(
                    self, steps, vars_, outputs, run_id=run_id, inputs=inputs,
                    guard=_guard, fail_loud_refs=_fail_loud_refs,
                    route_fetch=_route_fetch, fetch_task_queue=_fetch_task_queue,
                    parallel_enabled=_parallel_frontier_enabled)
```

Verify sau khi áp: `wc -l services/runtime/workflow.py` ⇒ **2547** (không đổi) · `python -m pytest services/tests/test_tb_byot_resume.py::test_wrapper_matches_the_real_frontier_signature -q` (test này chốt hợp đồng tham số hai phía vì agent không được tự áp IR) · `test_temporal_ai_generated.py` + `test_fetch_queue_routing.py` xanh (replay determinism).

### IR-2 · `services/runtime/migrations/__init__.py` — đăng ký 2 migration mới
Theo đúng khuôn 2 dòng/migration đã dùng cho `worker_members` / `worker_service_grants`:

```python
from .run_awaiting_login import apply_postgres as _apply_run_awaiting_login_postgres
from .workflow_owner_backfill import apply_postgres as _apply_workflow_owner_backfill_postgres
```

Thêm `"run_awaiting_login", "workflow_owner_backfill",` vào danh sách tên (cạnh `"worker_members", "worker_service_grants",` — dòng ~221), và gọi trong `apply_postgres(conn)`:

```python
    # v3-teach-byot O-5: runs.status ⊕ awaiting_login + human_tasks học thêm
    # (run_id, step_id, assignee, source_system) cho việc chờ đăng nhập. DDL ⇒ chạy
    # TRƯỚC backfill và trước mọi lần ghi awaiting_login.
    _apply_run_awaiting_login_postgres(conn)
    # v3-teach-byot O-7: mọi quy trình published phải có nhân viên số chủ. Để
    # ĐĂNG KÝ (không phải script một lần): đường seed vẫn sinh hàng published mất
    # chủ mỗi lần boot, backfill hội tụ lại; idempotent, no-op khi đã đủ chủ.
    _apply_workflow_owner_backfill_postgres(conn)
```

Thứ tự: `_apply_run_awaiting_login_postgres` đặt **sau** `_apply_human_tasks_postgres` (dòng ~348, vì nó ALTER bảng đó) và sau core DDL; `_apply_workflow_owner_backfill_postgres` đặt **cuối** (cần `workflows`/`workers`/`org_units` đã có). Verify: chạy migrate **2 lần** trên DB trắng, lần 2 không lỗi và backfill trả `total=0`.

### IR-3 · `services/api/routes_workflows.py` — publish/kích hoạt bắt buộc có chủ (fail-loud)
Chèn vào route publish, **ngay sau** cổng `needs_approver(...)` và **trước** `definition = stamp_raw_dataset_grant(...)` (quanh dòng 515):

```python
    # O-7 (v3-teach-byot): publish là lúc quy trình thành thật với người khác, nên
    # cũng là lúc "có chủ" không còn là tuỳ chọn. Lý do do module sở hữu invariant
    # trả về (một chỗ, dùng cho mọi cửa), không phải một `if` tại đây.
    from services.runtime.migrations.workflow_owner_backfill import missing_owner_reason
    _no_owner = missing_owner_reason(wf)
    if _no_owner:
        raise workflow_problem(
            "VALIDATION_ERROR", scope="workflow", resource_id=wf_id, detail=_no_owner)
```

Verify: `pytest services/tests/test_tb_owner_backfill.py::test_missing_owner_reason_is_the_publish_gate -q` + publish qua ingress một quy trình chưa có chủ ⇒ 4xx có thông điệp tiếng Việt; có chủ ⇒ 200.
*(Chưa áp ở `_workflows_lifecycle_routes.py` (restore) vì hàng đó đã published nên đã có chủ sau backfill; nếu muốn phủ kín thì chèn cùng đoạn trên vào `restore_workflow_version` sau `load_for_write`.)*

### IR-4 · `docs/techdebt/TECHDEBT.md` — 3 dòng ledger (ID kế tiếp sau TD-0475)

```markdown
| TD-0476 | 2026-10-17 | P2 | runtime/activities (đỏ sẵn trên HEAD) | v3-teach-byot byot wave 2 | `test_recording_fetch.py` 4 test đỏ: `NameError: name '_resolved_recording_params' is not defined` (`activities/recording_fetch.py:249`). **Đã chứng minh đỏ sẵn**: `git worktree add --detach tmp/wt-head HEAD` → cùng 4 test đỏ y nguyên; `git show HEAD:…/recording_fetch.py` có cùng lời gọi và KHÔNG có định nghĩa/import nào; diff của lát này chỉ +27 dòng, 0 dòng xoá. | Khôi phục/định nghĩa `_resolved_recording_params` + `_runtime_param_values` (hai helper không tồn tại ở đâu trong repo) hoặc bỏ nhánh gọi; ngoài scope lát BYOT. | Open |
| TD-0477 | 2026-10-17 | P3 | test (đỏ sẵn trên HEAD) | v3-teach-byot byot wave 2 | `test_session_vault_characterization.py::test_class_attribute_set_is_exactly_the_documented_surface` đỏ: `Extra items in the left set: 'decrypt_bytes', 'encrypt_bytes'`. Đỏ **y nguyên trên HEAD** (1 failed / 73 passed cả hai bên) và không liên quan `service_read_denied` (hàm module, không phải attribute của class). | Thêm 2 tên vào `_EXPECTED_SIGNATURES` kèm lý do, hoặc bỏ 2 method nếu đã chết. | Open |
| TD-0478 | 2026-10-17 | P3 | runtime/workflow (đánh đổi có chủ ý) | v3-teach-byot byot wave 2 (D-7) | Signal "đăng nhập xong" đi **ghép** kênh `approve` của `RunWorkflow` với khoá namespace `login:<run_id>` thay vì có `@workflow.signal session_ready` riêng, vì `workflow.py` đúng ceiling 2547 LOC nên IR-1 phải net-zero. Cơ chế tái dùng y nguyên, khoá không thể trùng approval id, nhưng tên signal không nói đúng việc nó làm. | Khi `workflow.py` có chỗ (tách bớt / hạ ceiling): thêm `session_ready` + đổi `session_resume.login_wait_key` sang kênh đó; test `test_tb_byot_resume.py` đã khoá hành vi nên đổi kênh là thay đổi cục bộ. | Open |
```

## 5. Gate / bằng chứng

**Lệnh test (PG thật, không SQLite):**
```bash
export AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test
export AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL
.venv/bin/python -m pytest services/tests/test_tb_byot_resume.py services/tests/test_tb_owner_backfill.py -q   # 32 passed
```

| Bộ test | Kết quả | Ghi chú |
|---|---|---|
| `test_tb_byot_resume.py` (**mới**, 21 test) | **21 passed** | park · phạm vi người/cổng/tenant · resolve một lần · type qua biên Temporal · **chạy tiếp từ đúng bước** · chặn 3 lần · timeout giữ nguyên nhân gốc · hook capture · hợp đồng tham số frontier |
| `test_tb_owner_backfill.py` (**mới**, 11 test) | **11 passed** | 3 quy tắc map · tie-break deterministic · placeholder 2 tenant · bỏ qua draft/đã-có-chủ · chạy lần 2 = 0 · **chứng minh spec: published + `worker_id IS NULL` = 0** · cổng publish |
| 4 bộ `test_tb_byot_*` (wave 1: 74 test) | **74 passed** | awaiting_login (16) · session_runner (15) · service_grants (28) · audit_and_api (15) |
| `test_live_fetch.py` (12) · `test_runtime_session_read.py` (10) | **22 passed** | đã cập nhật sang hợp đồng BYOT (xem §3 bảng dưới) + **thêm** test chốt "danh tính thật sự lên dây" |
| `test_human_inbox_multitab.py` · `test_session_vault_tenant.py` · `test_session_vault_entity.py` · `test_migration_pg_integration.py` | **passed** | `create_task`/`complete_task` đổi mở rộng · vocab ≡ DDL (`test_fresh_schema_checks_match_the_vocabulary` xanh với `awaiting_login`) |
| Gộp 11 file ở trên | **161 passed, 1 skipped, 0 failed** (81s) | |
| `test_portal_catalog_api.py` (25) · `test_session_vault_characterization.py` (74) | 25 passed · 73 passed **+1 đỏ sẵn** (TD-0477) | |
| `scripts/secret-scan.sh` trên 18 file của lát | **CLEAN** (BLOCK=0 WARN=0) | |
| `scripts/lint-guardrails.sh` (toàn repo) | **0 BLOCK thuộc lát này** | còn 2 BLOCK của lát khác → §5.3 |

**Sửa đúng gốc, không nới test (§13.3):** 3 đỏ `test_live_fetch` là **regression của chính wave 1** (HEAD xanh — đã chứng minh bằng worktree) do `fetch_session` thêm tham số 4 mà test còn khoá 3 tham số → cập nhật assertion sang hợp đồng mới **và** thêm test positive `test_session_read_threads_the_runner_identity` (gỡ tham số ⇒ đỏ), vì wave 1 đổi hợp đồng mà **không có test nào khoá**. 4 đỏ `test_runtime_session_read` cùng loại: mọi service-read trong file khai `on_behalf_of=_OWNER` nên mỗi test chứng minh **đúng luật của nó** (binding / claim / tenant / revoked) chứ không bị cổng chủ-sở-hữu chặn trước rồi xanh vì lý do sai. 1 đỏ `resolve_login_wait` (lần 2 trả True) là **lỗi thật của mình**: đã sửa ở gốc — `human_inbox.complete_task` nay **báo** nó có thật sự chuyển trạng thái hay không (trước chỉ log), thay vì đọc lại status rồi đoán.

### 5.1 Scope theo outcome

| Outcome | TT | Bằng chứng |
|---|---|---|
| O-5 · phiên của chính người chạy | ✅ | `session_vault.service_read_denied` + `on_behalf_of` xuyên 4 chặng; 403 `SESSION_NOT_OWNED_BY_RUNNER` |
| O-5 · lịch chạy dùng quyền người đặt lịch | ✅ | `schedule_run_actor`/`stamp_schedule_actor`, orchestrator đã nối `schedule_identity.py` |
| O-5 · **chờ có thể giải quyết + chạy tiếp** | ✅ | `session_resume` (park/chờ/resume) + `awaiting_login` non-terminal + hook capture; 21 test |
| O-6 · danh tính dịch vụ có cấp phép | ✅ | `worker_service_grants` + gate `client_credentials` + audit identity; 28 test |
| O-7 · quy trình cũ được gán chủ (backend) | ✅ | backfill generic + proof `published ∧ worker_id IS NULL = 0`; 11 test |
| O-7 · publish mới bắt buộc có chủ | ⚠️ **cần IR-3** | hàm + test đã có; 6 dòng chèn vào `routes_workflows.py` do orchestrator áp |
| O-7 · bỏ `/teams/*`, API `/teach/*` (FE) | — | thuộc lát `teach-fe`, không phải lát này |

### 5.2 Kịch bản E2E phải chạy trên kind (orchestrator, §5.8 — **chưa chạy ở stage này**)

> Lát này chỉ chạy được test PG; luồng người thật phải qua ingress sau `deploy-fast.sh`. Các bước dưới là kịch bản đúng câu "Chứng minh" của O-5 trong spec.

1. **A đăng nhập** — A (`finance.lead`) mở Portal → "Phiên đăng nhập" → tạo + đăng nhập `report.frt.vn`, capture xong ⇒ `sessions.actor = A`, binding `service_eligible = FALSE` (mặc định).
2. **B chạy cùng quy trình** — B (`finance.operator`) chạy quy trình có bước replay recording vào `report.frt.vn`.
   **Mong đợi:** bước đó KHÔNG dùng phiên của A. Kiểm:
   - `runs.status = 'awaiting_login'` (không phải `failed`): `kubectl exec deploy/agentos-api -- python -c "…select status from runs…"`;
   - hộp việc có **1** hàng `human_tasks` `task_type='login_required'`, `assignee=B`, `source_system='report_frt'`, title `Cần đăng nhập report_frt`, kèm `run_id`/`step_id` — thấy ở Portal (trang ca làm + hộp việc) và Cowork (cùng inbox, `GET /api/tasks/pending`);
   - audit có `run.awaiting_login`;
   - A đăng nhập lại ⇒ **không** mở được việc chờ của B (`pending_login_waits` lọc theo `assignee`).
3. **B đăng nhập xong ⇒ chạy tiếp** — B tự đăng nhập `report.frt.vn` (luồng phiên có sẵn, nút trong thông báo). `POST /sessions/{id}/capture` ⇒ hook: `human_tasks.status='completed'`, `runs.status='running'`, audit `run.login_resolved`, signal `login:<run_id>` tới workflow.
   **Mong đợi:** ca làm chạy tiếp **từ đúng bước đó** — các bước đã xong KHÔNG chạy lại (so `run_steps`: bước trước vẫn một lần, bước fetch có lần chạy thứ hai và thành công), ca làm về `succeeded`.
4. **Không ai đăng nhập** — để quá `LOGIN_WAIT_TIMEOUT` (2h, đặt dưới mốc reaper 4h) ⇒ ca làm `failed` với **nguyên nhân gốc** `awaiting_login` (vẫn nêu hệ thống + địa chỉ), không phải lỗi timeout chung chung.
5. **Parity** — TTOL L4/L6 chạy lại khi B đã có phiên của mình ⇒ PASS (spec O-5).

**Chưa verify được ở stage này (nêu thẳng):** (a) `workflow.wait_condition`/`workflow.logger` thật — test dùng double vì SDK raise `_NotInWorkflowEventLoopError` ngoài workflow loop; đường thật phải do E2E kind (hoặc `temporal_env`) chứng minh; (b) IR-1/IR-2/IR-3 chưa áp nên chưa có luồng workflow→wait→resume chạy thật; (c) in-process executor (dev) **không** có cơ chế đỗ-chờ — chỉ đường Temporal có, đúng chủ ý và đã ghi trong docstring.

### 5.3 CHẶN — việc của lát khác (orchestrator xử lý trước khi commit)

1. **[P0] API app không import được ⇒ MỌI test dùng app đỏ (ERROR), không riêng lát nào.**
   `ValueError: require_permission: unknown permission 'devices.link'` (`services/api/auth.py:470`) khi `import services.api.app`. Nguyên nhân: `app.py` đã include router `routes_devices` (IR của orchestrator) nhưng **IR-D1 của lát `device-be` chưa áp** — chính `services/tests/_de_support.py` ghi rõ: *"`services/api/permissions.py` is a shared file this slice may not edit, so the `devices.*` rows it will register are spliced in here"*. Số đo: 206–364 ERROR tuỳ bộ. **Khắc phục:** áp IR-D1 (đăng ký `devices.*` vào `permissions.PERMISSIONS`) **cùng lúc** với include router. *(Lát này đã verify các bộ phụ thuộc app bằng plugin tạm dùng chính `_de_support.register_device_permissions()`, KHÔNG sửa file của lát khác.)*
2. **[P1] `test_mcp_user_token.py` 4 đỏ — regression của lát `perm`.** `AttributeError: 'FakeStore' object has no attribute 'cursor'` từ `workers/membership.py:115` qua `intent/dispatch.py:175 _assert_assigned`. **Đã chứng minh**: worktree HEAD ⇒ **6 passed**. Cổng mới gọi `membership.cursor_of(store)` mà test double của bộ đó không có.
3. **[P1] `test_service_session.py` 3 đỏ — regression `perm` + IR lịch chạy.** `WorkerNotAssigned: scheduled workflow wf_svc_*: thiếu quyền khởi chạy (runs.trigger)` từ `schedule_identity.py:30` → `may_run_as_subject`. Worktree HEAD ⇒ **16 passed**. Nửa O-5 (`stamp_schedule_actor`) nằm **sau** chỗ raise nên không liên quan; cần `perm`/B chốt: lịch chạy của quy trình legacy (không có hàng `worker_members`) thì được chạy hay bị chặn.
4. **[P1] 2 BLOCK guardrail còn lại (không thuộc lát này):** `services/api/app.py` 505 > 500 (IR orchestrator) · `services/api/routes_runs.py` 406 > 400 (lát `perm`). Commit sẽ bị hook chặn tới khi tách.
5. **[P2 · hạ tầng] PG test 5434 bị tranh chấp giữa các agent chạy song song.** Triệu chứng: `psycopg.OperationalError: server closed the connection unexpectedly` theo cụm, trong khi `docker logs agentos-test-pg` **sạch** (chỉ checkpoint do `CREATE DATABASE … TEMPLATE`), postmaster không restart (`pg_postmaster_start_time` 10:08, không đổi), 241MiB/4GiB. Đã dọn **62 DB clone rác** `agentos_t_%` (DROP không FORCE nên DB đang dùng được bỏ qua). Khi chạy nối tiếp/lô nhỏ thì cùng bộ test xanh. **Đề xuất:** stage cuối chạy test theo lô nhỏ hoặc một agent một lúc; dọn clone rác trước khi đo.
