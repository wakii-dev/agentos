# #2711 — api: pool DB cạn do giữ kết nối qua await + acquire đồng bộ trên event loop

> Bước 1/2 (ROOT): kiểm kê + thiết kế, **chưa code**. Nhánh `fix/2711-api-db-pool-starvation`.
> Quét code ngày 2026-12-03 trên worktree này (HEAD của nhánh); quét cụm dev EKS chỉ ĐỌC (`kubectl get/logs/exec` ngữ cảnh `eks-agentos-dev`).
> Công cụ quét: script AST tạm ở `/tmp/wt2711/scan*.py` (ngoài repo, không commit). Số liệu là **cận dưới** (chỉ thấy gọi trực tiếp `store.*`/`_conn()`/`pooled_connection`, không đi qua hàm trung gian).

## 0. Trạng thái bằng chứng (G12: đã kiểm / chưa kiểm)

| # | Điều khẳng định | Trạng thái | Nguồn |
|---|---|---|---|
| E1 | `with store._conn()` giữ conn qua `await` mạng ở 8 chỗ | **Đã kiểm** (đọc code + AST) | §1.2 |
| E2 | Acquire pool trên event loop là đồng bộ, chờ tới `AGENTOS_DB_POOL_TIMEOUT_S`=10 s, rồi fallback `direct_connect` không giới hạn | **Đã kiểm** (đọc `db_pool.py:375-387`, `301-319`, không có semaphore/đếm) | code |
| E3 | Giá trị live: ConfigMap `agentos-api-config` có `AGENTOS_DB_POOL_MAX_SIZE=20`, `TIMEOUT_S=10.0`; log boot `min=1, max=20`; liveness `/health` timeout 5 s, period 10 s, ngưỡng 6; api 2 replica | **Đã kiểm** (kubectl) | cụm dev |
| E4 | **Lệch với issue:** issue ghi pool = 10; thực tế pod hiện tại = 20. Overlay `values-dev-eks.yaml:62` đặt 30 nhưng KHÔNG hiệu lực (ConfigMap lấy `dbPool.maxSize`=20). Pod dtzf9 lúc sự cố có thể khác — **chưa kiểm** | nửa đã kiểm | `infra/helm/agentos-api/templates/configmap.yaml:19`, `values.yaml:283-290` |
| E5 | Metric pool đã có (`agentos_db_pool_{size,available,in_use,requests_waiting}`, `acquire_timeout_total`; panel `slo-overview.json:120-123`); sau restart (9 phút trước): in_use=0, waiting=0, timeout=0 trên cả 2 pod | **Đã kiểm** (exec `/metrics`) | cụm dev |
| E6 | **Không có alert rule** nào cho `agentos_db_pool_*` (chỉ dashboard) và không có metric nào đo "loop bị chặn bao lâu" | **Đã kiểm** (grep `infra/`) | `infra/observability/rules/*` |
| E7 | Boot hiện tại (2 pod mới) **khỏe**: các dòng `intent examples for wf_ams_*` cách nhau ~20 ms, không có `pool acquire failed`. ⇒ cụm "cách nhau 10 s" của pod 95kcp là do **pool đã cạn lúc đó**, không phải hành vi boot bình thường | **Đã kiểm** (logs 2 pod mới) | cụm dev |
| E8 | Cơ chế cụ thể tới "8 phút cạn" (số coroutine giữ conn × thời gian) | **CHƯA tái hiện** — pod 95kcp/dtzf9 đã bị thay, log mất. Cần tái hiện ở bước 2 TRƯỚC khi sửa (R) | — |
| E9 | `psycopg_pool` hỗ trợ `pool.connection(timeout=…)`, conn mới do worker nền tạo, `check` chạy trên luồng người gọi | Đã kiểm theo tài liệu psycopg 3 (không cài local nên chưa chạy thử; bước 2 phải verify version thật trong image) | psycopg.org docs |

## 1. Bản rà thiết kế (≤10 dòng — ROOT/T)

1. **Gốc lỗi:** coroutine giữ conn pool qua `await` mạng (MCP/Keycloak) VÀ mọi acquire trên loop là **đồng bộ**. Người giữ conn chạy trên *cùng* loop với người đang chờ ⇒ khi một acquire chặn loop, người giữ không thể chạy tiếp để nhả ⇒ **tự khoá tới hết 10 s**, rồi `_direct_connection` mở thêm kết nối vô hạn. Chuỗi này chặn `/health` (async, cùng loop) > 5 s ⇒ liveness giết pod.
2. **Bằng chứng:** E1–E3, E5–E7 ở trên; log sự cố của issue (`pool acquire failed … 10.00 sec`) khớp E2.
3. **Sửa (tầng chung, 3 lớp + quan sát):** (M1) `pooled_connection` biết mình đang ở loop: không chờ pool > ngưỡng nhỏ, không fallback trực tiếp trên loop, fallback ở luồng thường bị chặn trần ⇒ lỗi "bận" rõ ràng thay vì treo; (M2) `LeasedConnection` + `parked()` — conn trả về pool trong lúc `await` mạng, acquire/nhả làm trong thread; (M3) hai cổng vào nóng của thẻ duyệt đẩy phần DB đồng bộ sang thread (mẫu `routes_kb_chat.py:197`); (M4) metric chặn-loop + gauge max + alert + đo lag loop.
4. **Test (đỏ khi gỡ bản sửa, unit, không cần cluster):** T1–T6 ở §4.
5. **Không đụng:** ledger `tool_invocations`/idempotency của `activities/mcp_call.py` (#2668 đã hoãn); chữ ký `call_tool`; đường ghi.

## 2. Kiểm kê

### 2.1 (1) Acquire đồng bộ trên event loop (`async def` gọi thẳng `store.*`/`_conn()` không qua `to_thread`)

Tổng quét: **250 hàm `async def` trong `services/api`** (229 là route; **188 không có `await` nào** ⇒ ứng viên đổi sang `def` để FastAPI chạy trong threadpool) + **54 hàm trong `services/runtime`** (đa số phía worker/Temporal, không chặn loop của api). Hàng nóng (đường đã gặp trong sự cố hoặc FE gọi liên tục):

| Nhóm | file:dòng | Đường gọi | Ghi chú |
|---|---|---|---|
| **A1 — danh sách thẻ duyệt** (nóng nhất, FE poll) | `routes_approvals.py:49` `list_approvals` → `_approval_list.py:21,35` `read_list/enrich` → `_visible_rows` (sync) → `_approval_options.with_editable_inputs` (`:144`) → `editable_fields` (`:93`) → `_context` (`:51`: `store.get_run`, `definition_for_activity`, `list_steps`) **mỗi dòng pending** → `attach_labels` (`_approval_labels.py:90-178`) | N+1 truy vấn đồng bộ trên loop; rồi `asyncio.gather` tối đa **5 lookup đồng thời × 50 lần** mỗi request, mỗi lookup = `choices()` giữ conn qua await (B1) |
| **A2 — nạp lựa chọn 1 ô thẻ** | `routes_approvals.py:272-285` `options` → `_decidable` (`:215`, sync) → `_approval_options.choices` (`:285`): `_context` (`:296`), `_bound`, `_board`, `worker_of_run` (`:313,329`), `table_choices` — toàn đồng bộ | đường sự cố; FE bắn song song theo số ô × số thẻ |
| A3 — quyết định thẻ | `routes_approvals.py:289` `decide`: `store.decide_approval` sync; `take_amendments` (`_approval_options.py:402`) gọi lại `choices()` | |
| A4 — KB | `routes_kb_chat.py:249,276,311,351` (`kb_connection()` sync trong `async def`); `:149 kb_chat` ĐÃ đúng mẫu (`asyncio.to_thread` + `cm.__exit__` trong thread, `admission.py`) | mẫu chuẩn để theo |
| A5 — runs | `routes_runs.py:135 list_runs`, `:163 get_run` (5 lời gọi DB), `:192 cancel_run`, `:222 rerun_run_skill`; `_run_start_flow.py:91,199`; `routes_runs_reports.py:44,118,235` | |
| A6 — inbox/cowork/vendor | `routes_inbox.py:86-187`; `routes_cowork_conversations.py:61-120`; `routes_vendor_oauth.py:101-226` | |
| A7 — khác | `app.py:110 _deliver_approval_signal` (5 gọi), `:200 _signal_workflow_approve`; ~170 route admin/device/recording/workflow (`routes_recording_versions.py` 35, `routes_mcp_credentials.py` 26, `routes_workflows_schedule.py` 23, …) | danh sách đầy đủ: chạy lại script quét |
| Chat/intent | `routes_kb_chat_intent.py:119-235`, `routes_chat_gateway`, `_chat_dispatch.py:115-262` | **ĐÃ** dùng `asyncio.to_thread` — không phải ứng viên |

Mỗi lần acquire pool trên loop còn trả thêm **~5 RTT đồng bộ** ngoài truy vấn: `check=ConnectionPool.check_connection` lúc lấy (`db_pool.py:245`, 1 RTT) + `reset=_reset_role` lúc trả (`:190-201`, `RESET ROLE` + `pg_advisory_unlock_all` + `commit`, ~3 RTT) — chạy trên luồng người gọi (= loop).

### 2.2 (2) Giữ kết nối qua `await` (mạng/LLM/MCP/sleep)

| ID | file:dòng | Hàm | Thứ bị await khi đang giữ conn | Phía |
|---|---|---|---|---|
| **B1** | `services/api/_approval_options.py:179` | `_tool_choices` | `load_options`/`load_paged_options` → `call_tool` → `_dial` (HTTP tới MCP gateway, `timeout_s` của tool) + `fan_out` tới `FANOUT_TIMEOUT_S`=30 s, tuần tự tới 50 lần gọi; `_resolve_token` → `owner_identity` → `to_thread(service_bearer)` (Keycloak) | api |
| B2 | `services/api/_approval_actor_ready.py:283` | `_read_field` | `call_read` → hub | api (đường `decide`) |
| B3 | `services/api/_run_form_options.py:101` | `input_options` | `_load_once` → `load_options` **lặp theo số nguồn**, giữ 1 conn cả vòng | api (form chạy) |
| B4 | `services/runtime/approval_ticket_read.py:77` | `read` (từ `approval_ticket.py:296`) | `call_read` | api |
| B5 | `services/runtime/directory/approval_payload.py:53` | `_with_manager` | `resolve_manager` (HTTP thư mục) | worker (Temporal `workflow.py:238`) |
| B6 | `services/runtime/tools/vendor_oauth_worker.py:131,155` | `vendor_oauth_op`, `vendor_oauth_refresh_tick` | OAuth HTTP | worker |
| B7 | `services/runtime/triggers/ticket_poll.py:148` | `_search` | HTTP tìm ticket | worker |
| B8 | `services/runtime/activities/mcp_call.py:374` | `mcp_call` | `call_tool` giữ `connection` cho **ledger** (idempotency) | worker — **KHÔNG ĐỤNG (#2668)** |
| Hold bằng thiết kế | `workforce_seed/pack_sync.py:402-420` `_single_runner` | giữ 1 conn (advisory lock) suốt một lượt sync (phút) | thread nền, 1 slot | api boot |

Các await TRONG `call_tool` (`mcp_client_hub.py:337-476`) khi caller cầm conn: `_resolve_token` (`:411`, có `to_thread(service_bearer)` ở `mcp_gateway_identity.py:90`), **`_dial` (`:425`, dài nhất)**, `redact_at_hub` (`to_thread`, `:451`), `ingest_file_refs` (`:453`, chỉ khi tool khai file). Đường TRƯỚC `_dial` của tool đọc **không có ghi DB** (kiểm: `grep INSERT|UPDATE` trong `mcp_policy`, `mcp_requester_identity`, `mcp_person_pat`, `mcp_credentials_*`, `mcp_approver_sso`, `mcp_item_actor_sso`, `mcp_external_call` — không có; chỉ `mcp_file_ingest._audit` ở SAU dial). Bề mặt API conn mà hub dùng: `cursor()` (89), `commit()` (31), `rollback()` (11), `transaction()` (1) ⇒ proxy khả thi.

Phụ: `SessionVault._conn` (`session_vault.py:187-191`) dùng `direct_connect` — **mỗi thao tác vault = 1 kết nối TCP+auth mới, không qua pool, không đếm, chạy đồng bộ trên loop** khi hub đọc secret (`load_api_secret` trong `_resolve_token`). Cùng họ với `worker_activities.py:30`, `workers/db.py:22`, `teams_session_store.py:89`, `notifications/recipients.py:25`, `ai_team_audit.py:61,87,108` (đều `direct_connect`).

### 2.3 (3) Acquire LỒNG (đang giữ conn lại xin conn khác từ cùng pool)

Đã xác nhận bằng đọc code (quét AST chỉ bắt dạng `store.<method>`/truyền `store` — thiếu sót, cận dưới):

| file:dòng (lồng ở) | Hàm | Đang giữ | Xin thêm |
|---|---|---|---|
| `_approval_actor_ready.py:283 → :292` | `_read_field` (async) | `d.store._conn()` | `worker_of_run(d.store, …)` → `fetch_one(store)` (`membership.py:388-391`) |
| `approval_ticket_read.py:77 → :99` | `read` (async) | `store._conn()` | `worker_of_run(store, …)` (trong vòng lặp, mỗi server) |
| `routes_device_recordings.py:245 → :252` | `create_device_recording` (async) | `store._conn()` | `next_version(store…)` |
| `triggers/spawn.py:112 → :142` | `mint_spawned_run` | `store._conn()` | `store.create_run` |
| `session_binding_resolver.py:211→220`, `:278→287` | `service/browser_recording_bindings` | conn | `resolve_scoped_session` |
| `skills/recording_lifecycle.py:271 → :272` | `save_step_list` | conn | `next_version` |
| `devices/login_notice.py:163 → :172` | `probe_notice_for_firing` | conn | `lead_minutes`, `login_wait_minutes` |
| `api/_run_lifecycle_service.py:148 → :172` | `record_skill_rerun` | conn | `_is_registered_worker` |
| `ai/eval/intent_bakeoff_cli.py:178→186` | CLI | conn | `reeval_job.read_baseline` (CLI, bỏ qua) |
| Boot (nghi, chưa kết luận) | `workforce_seed/loader.py:_seed_instance` (`with store._conn()` bao `_seed_worker/_seed_servers/pack_tables.install_tables/_seed_workflow`, đều nhận `store` + `conn`) | conn | cần đọc từng hàm xem có gọi `store.<public>` không — **chưa kiểm** |

Lưu ý ngược: `refresh_workflow_examples_safely` (`intent/examples.py:369-388`) mở conn riêng **sau commit** (đúng thiết kế, tuần tự, không lồng) — mọi caller đã kiểm (`loader.py:477`, `_workflows_publish.py:131`, `_workflows_lifecycle_routes.py:253`, `_workflows_lifecycle_state.py:365`, `seed.py:214`, `routes_teach.py:242` qua `to_thread`) gọi **ngoài** khối `with`. Nên "intent examples … cách nhau 10 s" của pod 95kcp **không** suy ra được do lồng; E7 cho thấy là hệ quả pool đã cạn.

Mức rủi ro của lồng: ở luồng thường (anyio 40 luồng > pool 20) → N luồng mỗi luồng giữ 1 và chờ cái thứ 2 ⇒ kẹt tới timeout. Ở loop → như §1 mục 1.

### 2.4 (4) Vòng đời pool

| Mục | Hiện trạng | file:dòng |
|---|---|---|
| Kích thước | `min_size=1`, `max_size` = `get_db_pool_max_size()`. Nguồn xung đột: `config.py:311` mặc định 20 · `config_fallback.py:135` mặc định **5** · docstring `db_pool.py:163` nói 10 · chart api `dbPool.maxSize` 20 · overlay dev-eks `env` 30 (không hiệu lực, E4) · prod-eks 30 · worker chart 10 · local 10 | `db_pool.py:227` |
| Timeout acquire | 10 s (`AGENTOS_DB_POOL_TIMEOUT_S`), dùng cả cho `pool.wait()` boot | `db_pool.py:236,254` |
| Tạo kết nối | worker nền của pool; `check` + `reset` chạy trên luồng người gọi (xem §2.1) | `:245,249` |
| `max_waiting` | **không đặt** ⇒ hàng đợi chờ không giới hạn | `_build_pool` |
| Fallback khi acquire lỗi (`PoolTimeout`/`TooManyRequests`/`OperationalError`) | `_direct_connection` → `direct_connect`, **không giới hạn số lượng, không đếm đang-bay, chạy đồng bộ trên loop nếu caller ở loop**. Tổng kết nối PG của 1 api pod có thể vượt `max_size` bất kỳ. PG `max_connections`=100 là **comment** trong chart (`values.yaml:287`), live **chưa kiểm** | `db_pool.py:375-387, 301-319` |
| Metric sẵn có | gauge `size/available/in_use/requests_waiting` (đọc `get_stats()` lúc scrape) + counter `acquire_timeout_total` | `db_pool.py:427-472` |
| Metric thiếu | max_size, thời gian chờ acquire, số acquire trên loop, thời gian loop bị chặn, số/đang-bay fallback trực tiếp, lag event loop; **không có alert** | — |
| Ngân sách | dev: api 2 × 20 + worker 10 (+ fallback trực tiếp + Temporal/Keycloak) | E3 |
| Granian | 1 worker / 1 loop (theo issue; `services/requirements.txt:15` `granian==2.8.4`); `/health` = `async def` (`app.py:352`) nên chết cùng loop | — |

## 3. Thiết kế

### 3.1 Bất biến (brief — O)

- **Một nguồn:** mọi lấy conn vẫn qua `db_pool.pooled_connection` (đường chuẩn, G4.1.3). Không thêm pool thứ hai, không flag song song.
- **Đường chuẩn tái dùng:** `asyncio.to_thread` (mẫu `routes_kb_chat.py:197-216`, `_chat_dispatch.py:115`); `AppException`/`DEPENDENCY_UNAVAILABLE` (`error_registry.py:75`) cho 503; cấu hình ở `config_flags_extra.py` (nơi đã sở hữu timeout DB); metric theo mẫu `db_pool.py:427-472` (degrade thành no-op nếu thiếu prometheus).
- **File KHÔNG đụng:** `services/runtime/activities/mcp_call.py` (ledger/idempotency, #2668), chữ ký `mcp_client_hub.call_tool`, `session_vault.py`, đường ghi.
- **Xong =** (i) trên loop không còn acquire nào chờ > `LOOP_WAIT` (đo bằng metric M4 + test); (ii) 0 chỗ giữ conn qua await trong đường API (test AST, allowlist chỉ còn B5–B8 có ghi chú); (iii) burst 50 `choices()` đồng thời không làm `in_use` > số pha-DB đang chạy; (iv) alert có. **Đo bằng:** `agentos_db_pool_loop_wait_seconds`, `agentos_event_loop_lag_seconds`, `agentos_db_pool_in_use`, và test T1–T6.

### 3.2 Các lớp sửa

**M1 — `pooled_connection` nhận biết event loop (a, d).** Module mới `services/runtime/db_pool_guard.py` (db_pool.py đã đúng 500 LOC — trần ngân sách; chỉ thêm ~10 dòng móc vào `pooled_connection`):
- `on_event_loop()` = `asyncio.get_running_loop()` thành công ở luồng hiện tại.
- Trên loop: `pool.connection(timeout=LOOP_WAIT_S)` (mới `AGENTOS_DB_POOL_LOOP_WAIT_S`, mặc định 0.25 s; sở hữu ở `config_flags_extra.py`). Hết hạn ⇒ **không** fallback trực tiếp, ném `DbBusy` (kế thừa lỗi hạ tầng, không phải `OperationalError`/`PoolTimeout` để không bị nhầm là "acquire lỗi ⇒ fallback").
- Ngoài loop (luồng): giữ 10 s như cũ; fallback trực tiếp qua `threading.BoundedSemaphore(DIRECT_FALLBACK_MAX)` (mới `AGENTOS_DB_DIRECT_FALLBACK_MAX`, mặc định 8), lấy **không chặn**; hết slot ⇒ `DbBusy`. Không đổi nghĩa "pool hỏng/không có/tắt ⇒ direct" (đường `use_pool=False`, giữ nguyên các test `test_db_pool.py` hiện có — chúng chạy ở luồng không có loop nên không bị ảnh hưởng).
- `DbBusy` → handler 503 `DEPENDENCY_UNAVAILABLE` + `Retry-After: 2` (đăng ký trong `error_handlers.register_error_handlers`, trước catch-all); riêng `choices()`/`input_options` bắt `DbBusy` thành `reason` "hệ thống đang bận, thử lại" (giữ hợp đồng "không bao giờ 500" của danh sách lựa chọn, `_approval_options.py:247,290`).

**M2 — không giữ conn qua await mạng (b, c).** Module mới `services/runtime/db_lease.py`:
- `LeasedConnection`: proxy mỏng (`cursor/commit/rollback/transaction` + `__getattr__`) bọc `store._conn()`; `async with lease(store._conn) as conn:` — **acquire/nhả bằng `asyncio.to_thread`** (loop không bao giờ đụng pool với đường này); nhả trong `finally` có `asyncio.shield` (an toàn khi bị `wait_for` huỷ — `_approval_labels.py:102` huỷ sau 3 s).
- `parked(conn)`: async CM; với `LeasedConnection` thì `commit` + trả conn về pool trước khi await, và **lấy lại ngay khi thoát (cũng bằng `to_thread`)** để phần DB sau dial dùng conn sống; với conn thường (ledger của `mcp_call`) là `nullcontext` ⇒ hành vi không đổi.
- `mcp_client_hub.call_tool` thêm **một** `async with parked(conn):` quanh `_dial(...)` (`:425`); file ở 495 LOC → +2 dòng, còn trong trần 500. Await khác trong hub (`service_bearer` đã cache + `to_thread`, `ingest_file_refs` hiếm) để lại, ghi rõ ở §3.4.
- Chuyển các chỗ đường API sang `lease`: B1–B4. **Lồng (c):** B2/B4 gọi `worker_of_run` **trước** khi vào lease (tính một lần, truyền giá trị); C-async còn lại (`create_device_recording`) tính `next_version` trước/sau khối, không trong khối.
- Bất biến an toàn: park = `commit`. Hợp lệ vì đường trước dial của tool đọc không ghi (§2.2) và `call_read` từ chối tool không-phải-đọc (`mcp_options.source_tool_problem`); test T3 khoá bất biến bằng cursor-spy.

**M3 — cổng nóng của thẻ duyệt đẩy DB đồng bộ ra thread (a).** Trong `_approval_options.choices` gom các bước đọc DB thuần (`_context`, `_bound`, `worker_of_run`, `table_choices`, phần `_board`) vào **một** hàm `_prepare(...)` chạy `await asyncio.to_thread(_prepare, …)` trả dữ liệu thuần; pha mạng sau đó dùng `lease`. `_approval_list.enrich` bọc `with_scan_labels` + `with_editable_inputs` trong `to_thread`. `_decidable` ở `routes_approvals.options` cũng vậy. Phạm vi M3 **chỉ** hai điểm vào này (đường sự cố); phần còn lại của §2.1 là issue riêng (§5).

**M4 — quan sát (d).** (i) `agentos_db_pool_loop_acquire_total{outcome=ok|busy}` + histogram `agentos_db_pool_loop_wait_seconds` (đo đúng thời gian loop bị chặn bởi pool); (ii) `agentos_db_pool_max` (gauge, từ `pool.max_size`), `agentos_db_pool_requests_wait_seconds_total` (từ `get_stats()['requests_wait_ms']`), `agentos_db_direct_fallback_inflight` + `_total{outcome=ok|refused}`; (iii) log WARNING giới hạn tần suất khi `busy`, kèm `module:function` của caller (nhãn bị chặn kích thước — không dùng đường dẫn thô làm label); (iv) `agentos_event_loop_lag_seconds` — task nền `sleep(0.5)` đo độ trễ (SLI trực tiếp "loop bị chặn", bắt cả nguyên nhân ngoài DB), khởi động qua hook lifespan có sẵn trong `_app_bootstrap.py` (app.py ở trần 500 LOC); (v) `infra/observability/rules/db-pool-alerts.yaml` (mới): `DbPoolSaturated` (`in_use/max > 0.8` trong 5 m), `DbPoolWaiting` (`requests_waiting > 0` trong 2 m), `DbLoopBlocked` (p99 `loop_wait` > 0.1 s hoặc `event_loop_lag` > 1 s trong 2 m), `DbDirectFallbackRefused`; thêm panel vào `slo-overview.json`. Quy tắc nhãn: không cardinality tự do.

### 3.3 Test (đỏ khi gỡ bản sửa; unit, không dựng cluster)

| ID | File mới | Khoá điều gì | Đỏ khi |
|---|---|---|---|
| T1 | `services/tests/test_db_pool_loop_guard.py` | Trên loop: acquire bị chặn ⇒ `DbBusy` trong ≤ `LOOP_WAIT`+ε, **không** gọi `_direct_connection`; luồng thường: giữ hành vi cũ, slot fallback thứ N+1 ⇒ `DbBusy`; semaphore luôn được trả | gỡ nhánh loop / gỡ semaphore |
| T2 | `services/tests/test_db_lease.py` | acquire/nhả chạy ở luồng khác luồng loop; `park` ⇒ `in_use`=0 trong lúc await; `resume` lấy lại; **huỷ giữa chừng** ⇒ `in_use` về 0; proxy đủ `cursor/commit/rollback/transaction` | gỡ `shield`/`finally`/park |
| T3 | `services/tests/test_mcp_hub_parked.py` | `call_tool` với `LeasedConnection` thật sự `parked` suốt `_dial`; với conn thường (đường `mcp_call`) **không** park; pha trước dial không phát câu lệnh ghi (cursor-spy) | gỡ dòng `parked` hoặc làm pha trước dial ghi |
| T4 | `services/tests/test_approval_options_burst.py` | 50 `choices()` đồng thời (hub giả `await sleep(0.2)`, pool giả max 5, `asyncio` thật): `in_use` tối đa trong lúc await = 0, không `DbBusy`, lag loop < 100 ms | quay lại `with store._conn()` |
| T5 | `services/tests/test_no_conn_held_across_await.py` | AST quét `services/api` + `services/runtime`: khối `with …_conn()/pooled_connection(...)` chứa `await` trong `async def` ⇒ đỏ, ngoại trừ allowlist tường minh {B5, B6, B7, B8 + lý do + issue}. Allowlist **chỉ giảm** | thêm chỗ giữ mới |
| T6 | `services/tests/test_db_pool_observability.py` | các metric M4 có mặt và đổi đúng khi busy/fallback; file alert YAML parse được và biểu thức tham chiếu metric tồn tại | đổi tên metric / bỏ alert |

Ghi chú test: T1–T4 dùng pool giả theo mẫu `test_db_pool.py` (monkeypatch `get_pool`/`_direct_connection`), nên chạy trong `scripts/test-eks.sh` như mọi pytest của repo (P2.2) — không cần PG thật cho các test này.

### 3.4 File sẽ sửa / tạo, phạm vi, rủi ro còn lại

**Sửa:** `services/runtime/db_pool.py` (≤ +10 dòng, móc M1; **đã 500 LOC — phải gọn hoặc ratchet**), `services/runtime/tools/mcp_client_hub.py` (+2), `services/api/_approval_options.py` (B1 + M3), `_approval_actor_ready.py` (B2), `_run_form_options.py` (B3), `services/runtime/approval_ticket_read.py` (B4), `services/api/_approval_list.py` + `routes_approvals.py` (M3), `services/api/error_handlers.py` (+handler `DbBusy`), `services/api/config_flags_extra.py` (+2 knob), `services/api/_app_bootstrap.py` (+khởi động lag monitor), `infra/observability/dashboards/slo-overview.json`.
**Tạo:** `services/runtime/db_pool_guard.py`, `services/runtime/db_lease.py`, `services/runtime/loop_lag.py` (hoặc gộp vào guard), `infra/observability/rules/db-pool-alerts.yaml`, 6 file test (§3.3), `docs/_handoff/2711-stage-N-done.md`.
**Không đụng:** `activities/mcp_call.py`, `session_vault.py`, `call_tool` signature, B5–B8, `_workflow*`/`routes_*` ngoài danh sách trên.

**Rủi ro còn lại (nêu thẳng):**
1. **Chưa tái hiện cơ chế "8 phút"** (E8). Giả thuyết tự-khoá của §1 suy ra từ code; bước 2 phải tái hiện trên EKS trước khi code (R) — nếu số coroutine giữ conn không đạt pool=20 thì gốc có thêm nguồn khác (vd khoá thật, hoặc worker/Temporal giữ conn) và thiết kế này chỉ chữa một phần.
2. **M1 đổi hợp đồng "acquire lỗi ⇒ luôn direct":** trên loop và khi vượt trần fallback giờ trả `DbBusy` (503) thay vì mở thêm kết nối. Có test cũ khoá hợp đồng cũ (`test_db_pool.py::test_pool_acquire_error_falls_back`) — nó chạy ở luồng không có loop nên vẫn xanh; phải chạy toàn bộ `test_db_pool*.py` ở bước 2. Mặc định `DIRECT_FALLBACK_MAX=8` là số **chọn tay**, cần B xác nhận sau khi biết `max_connections` live (chưa kiểm).
3. **Hạn chế còn lại của (a):** phần lớn (~190) route `async def` không `await` vẫn chạy truy vấn đồng bộ trên loop sau M1–M3; M1 chỉ chặn trần thời gian chờ pool (≤0.25 s) và đo được, **không** loại truy vấn chạy lâu (`statement_timeout` mặc định tắt: `config_flags_extra.py:185-197`). "Không bao giờ chặn" chỉ đạt hoàn toàn sau issue burn-down (§5).
4. `LeasedConnection` park = `commit`: đúng cho tool đọc; nếu sau này một pha trước-dial của tool đọc thêm câu ghi thì T3 đỏ (đã khoá).
5. Các await còn lại trong hub khi giữ lease (`_resolve_token`, `ingest_file_refs`) vẫn giữ conn trong lúc đó — ngắn/hiếm; ghi nhận, không sửa ở đây.
6. Giá trị pool max thực tế (20 vs 10 trong issue) và sự trôi cấu hình overlay (E4) ảnh hưởng ngưỡng alert `in_use/max` — alert dùng gauge `agentos_db_pool_max` thay vì hằng số.

## 4. Kế hoạch bước 2 (DAG, mỗi stage có cổng lệnh — G2)

| Stage | Việc | File ghi (không chồng) | Cổng thoát (lệnh) |
|---|---|---|---|
| 0 — **R: tái hiện** | Trên dev EKS (image hiện tại), script bắn N request song song `GET /approvals/{id}/options/{input}` + `GET /approvals` có thẻ dùng nguồn `skill_owner_secret`; ghi `agentos_db_pool_in_use`, `requests_waiting`, độ trễ `/health` mỗi 1 s ra `docs/_handoff/2711-repro.md`. Xác nhận/đính chính E8, E4 (pool live per pod), PG `max_connections` live | `docs/_handoff/2711-repro.md` (chỉ ghi file) | có số `in_use` đạt max + `/health` > 5 s hoặc `PoolTimeout` nguyên văn; nếu KHÔNG tái hiện được ⇒ dừng, báo B |
| 1a | M1 + config + handler + test T1 | `db_pool.py`, `db_pool_guard.py`, `config_flags_extra.py`, `error_handlers.py`, T1 | `bash scripts/test-eks.sh services/tests/test_db_pool*.py -o addopts=''` xanh; T1 đỏ khi gỡ |
| 1b | M2 + hub + B1–B4 + T2/T3/T4/T5 | `db_lease.py`, `mcp_client_hub.py`, 4 file B, T2–T5 | pytest các file đó xanh + T5 đỏ khi thêm chỗ giữ mới |
| 1c | M3 + M4 + alert + T6 | `_approval_options.py`(phần M3), `_approval_list.py`, `routes_approvals.py`, `_app_bootstrap.py`, rule yaml, dashboard, T6 | pytest xanh; `promtool check rules` nếu có trong image, nếu không ghi "unverified" |
| 2 | Deploy dev EKS (`deploy-fast.sh api`) + chạy lại Stage 0 | — | cùng kịch bản: `in_use` ≈ 0 trong lúc await, `/health` < 1 s, không `PoolTimeout`; so trước/sau |
| 3 | Review độc lập (G8) → scan bí mật (G9) → commit sau khi B xác nhận | — | 0 P0–P1 |

1a/1b độc lập file nhưng cùng `db_pool`-họ ⇒ chạy **tuần tự** theo ROOT/T (1a trước); 1c sau 1b (chung `_approval_options.py`).

## 5. Để issue riêng (không làm ở #2711)

1. **Burn-down sync-DB-on-loop** (§2.1): codemod `async def` không-`await` ⇒ `def` cho ~188 route (FastAPI chạy trong threadpool) + `to_thread` cho phần còn lại; kèm ratchet lint `async def` gọi thẳng `store.*` (baseline giảm dần, theo mẫu `scripts/.code-health-size-baseline.tsv`). Làm theo nhóm A4→A5→A6→A7.
2. **B5–B7** (giữ conn qua await phía worker: `approval_payload`, `vendor_oauth_worker`, `ticket_poll`) dùng chính `db_lease`.
3. **B8 — ledger `mcp_call`**: đã hoãn ở #2668; không liên quan.
4. **`SessionVault` dùng `direct_connect` mỗi thao tác** (không pool, không đếm, đồng bộ trên loop): cân nhắc đưa qua pool hoặc cache; kèm các site `direct_connect` khác (§2.2 phụ).
5. **Dọn nguồn cấu hình pool**: 3 mặc định khác nhau (20/5/10 trong docstring), overlay `values-dev-eks.yaml:62` không hiệu lực; đặt một nguồn (chart `dbPool.maxSize`) và sửa docstring.
6. **Lồng acquire phía luồng** (§2.3, các dòng sync: `spawn.py`, `session_binding_resolver.py`, `recording_lifecycle.py`, `login_notice.py`, `_run_lifecycle_service.py`) + đọc `loader._seed_instance` cho lồng ẩn.
7. `max_waiting` cho pool, `statement_timeout` mặc định cho replica phục vụ tương tác, liveness `/health` không phụ thuộc loop bận (tách probe) — cần quyết định của B/D.

## 6. Câu hỏi cần B quyết (trước bước 2)

- Chấp nhận đổi hợp đồng fallback: trên loop & vượt trần ⇒ 503 `DEPENDENCY_UNAVAILABLE` thay vì mở thêm kết nối? (mặc định `LOOP_WAIT_S=0.25`, `DIRECT_FALLBACK_MAX=8` là số chọn tay).
- Phạm vi M3 chỉ 2 cổng nóng (`/approvals`, `/approvals/{id}/options/*`) — OK, phần còn lại sang issue §5.1?
- Cho phép Stage 0/2 bắn tải kiểm trên dev EKS (đọc + request, không ghi dữ liệu thật) — xác nhận namespace/tenant dùng.

## 7. Đã làm (Stage 1 — thiết kế orchestrator đã chốt; thay §1 mục 3 / §3.2 M1–M4)

> Đã thay: KHÔNG làm M1 (raise `DbBusy` trên loop), KHÔNG làm M2 (`LeasedConnection`/`parked`), không đụng `mcp_client_hub`, `error_handlers`, `config_flags_extra`, `_app_bootstrap`, alert/dashboard. Làm đúng 5 mục sau.

### 7.1 Thay đổi (file → việc)

| File | Việc |
|---|---|
| `services/runtime/db_async.py` (**mới**, 200 LOC) | (1) `async_connection(store_or_dsn)`: acquire + release (commit/rollback + `reset` của pool) chạy `asyncio.to_thread`; dùng lại đúng `store._conn()` / `db_pool.pooled_connection` (không pool thứ hai); acquire bị huỷ giữa chừng ⇒ done-callback trả kết nối (rollback) ngoài loop; release `shield`. (2) `options_connection(...)` = một limiter DUY NHẤT (`asyncio.Semaphore`, một cái cho mỗi event loop) lấy slot TRƯỚC khi lấy kết nối; `OPTIONS_POOL_SHARE = 0.5` (hằng số có tên + doc), kích thước = `max(1, int(get_db_pool_max_size() * 0.5))` đọc từ cấu hình pool hiện có, không env mới. (5) `open_timed(pool)` + histogram `agentos_db_pool_loop_acquire_seconds{outcome=ok|error}` — chỉ ghi khi acquire pool chạy trên luồng có event loop (thấy ngay chỗ còn chặn loop); fail-safe no-op nếu thiếu prometheus. |
| `services/runtime/db_pool.py` (500 LOC, **+0**) | Hai dòng `cm = pool.connection(); con = cm.__enter__()` thành một dòng `cm, con = open_timed(pool)` (+1 import, −1 dòng). Hành vi y nguyên (cùng khối `try`/fallback). |
| `services/api/_approval_options.py` | B1 `_tool_choices` → `async with options_connection(store)`. A: `_context`, `worker_of_run`, `table_choices`, `_bound`, `_board` (ở `_suggested`), và trong `take_amendments`: `_context`, `effective_inputs`, `_card_board`, `editable_fields`, `record` → `asyncio.to_thread`. Chữ ký + kết quả không đổi. |
| `services/api/_approval_actor_ready.py` | B2 `_read_field` → `options_connection`; **gỡ acquire lồng**: `worker_of_run(conn, run_id)` dùng CHÍNH kết nối đang giữ (`membership.cursor_of` nhận conn; cùng SQL, 0 truy vấn thêm). `refuse_if_actor_not_ready`/`_current_pairs`: `_run_of`, `_definition`, `reject_writes_as_item`, `_chosen`, `_gaps` → `to_thread`. |
| `services/api/_run_form_options.py` | B3 `input_options` → `options_connection`. |
| `services/runtime/approval_ticket_read.py` | B4 `read` → `options_connection`; **gỡ acquire lồng**: `worker_of_run(conn, run_id)`. |
| `services/api/_approval_list.py` | `enrich`: `with_scan_labels`, `with_editable_inputs`, `with_actor_readiness` → `to_thread`. |
| `services/api/routes_approvals.py` (399 LOC) | `list_approvals` + `/approvals/facets` (`_visible_rows`), `options` + `decide` (`_decidable`, `_assert_required_filled`, `store.decide_approval`, `audit_self_decided`, `refuse_if_run_ended`, `_vault_approver_bearer`) → `to_thread`. Chỉ co lại 2 khối comment dài của `decide` (giữ nguyên ý) để vừa trần 400. |
| `services/tests/test_api_pool_no_loop_block.py` (**mới**) | 16 test, xem 7.2. |

Quyết định tự chọn (G4.1/Autonomous): (i) `/approvals/facets` cũng đi `to_thread` — cùng `_visible_rows` với list, 1 dòng; (ii) một limiter MỖI event loop (production = 1 loop; `asyncio.Semaphore` gắn với loop nên test nhiều `asyncio.run` vẫn đúng); (iii) acquire dùng executor mặc định của loop; **release/give-back dùng MỘT executor riêng** (`_RELEASE_EXECUTOR`, `RELEASE_WORKERS=8`, prefix `db-async-release`) — vòng 2 (rà độc lập P2/P3): khi pool cạn mọi luồng mặc định có thể đang chờ acquire tới `AGENTOS_DB_POOL_TIMEOUT_S`, release xếp sau chúng ⇒ tự khoá; nay release không bao giờ chờ sau acquire.

### 7.2 Test (đã chạy local, không PG, `--noconftest`)

`test_api_pool_no_loop_block.py` — pool giả đúng kiểu `psycopg_pool` (acquire CHẶN luồng gọi; cạn ⇒ lỗi lớp acquire):

| Mục | Test | Đỏ khi |
|---|---|---|
| (a) | `test_choices_burst_does_not_block_the_loop` (8 lần nạp song song, pool=2, dial giả 50 ms, coroutine "health" đo lag < 0.35 s), `…_makes_no_direct_fallback_and_stays_in_the_pool` (0 fallback = 0 "pool acquire failed", `max_in_use ≤ limit`, `in_use`=0 cuối) | call site về `with store._conn()` (đã chạy thử: 11 test đỏ) |
| (a) đối chứng | `test_legacy_sync_acquire_blocks_the_loop` — cùng burst nhưng dạng cũ: loop đứng ≥ 0.64 s + fallback ≥ 1 ⇒ chứng minh harness thấy đúng lỗi gốc | — (control) |
| (b) | `test_options_load_concurrency_is_bounded_and_shared` — pool=8 ⇒ limit=4; 16 `_tool_choices` + 16 `_read_field` đếm trên CÙNG một probe: đỉnh = 4 (một limiter chung cho 2 cửa); pool=1 ⇒ limit=1 | bỏ limiter / limiter theo cửa (đã chạy thử) |
| (c) | `test_acquire_and_release_run_off_the_loop_thread`; `test_async_connection_accepts_a_dsn_and_keeps_the_sync_contract`; `test_cancel_during_acquire_still_returns_the_connection`; `test_cancel_while_the_connection_is_held_releases_it` | acquire/release về loop; bỏ give-back khi huỷ (đã chạy thử) |
| (d) | `test_no_nested_acquire_in_read_field` / `…_in_ticket_read` (pool=1; đếm `enters == 1`, `worker_of_run` nhận conn đang giữ); `test_no_sync_store_acquire_in_async_defs[4 file]` (AST) | `worker_of_run(store…)` lại / `with …_conn()` trong `async def` |
| (e) | `test_approvals_routes_run_their_sync_db_off_the_loop` — gọi thẳng `list_approvals`/`options`/`decide`: 9 bước sync chạy ngoài luồng loop; response `list`/`options`/`decide` giữ nguyên shape | một route về loop |
| quan sát | `test_pool_acquire_on_the_loop_thread_is_measured_and_off_loop_is_not` | bỏ `open_timed` (đã chạy thử) |

Chạy thử đột biến (mỗi cái đỏ đúng test mong đợi, đã khôi phục): về call-site cũ ⇒ 11 đỏ · acquire/release về loop ⇒ 2 đỏ · bỏ give-back khi huỷ ⇒ 1 đỏ · bỏ limiter ⇒ 2 đỏ · bỏ hook metric ⇒ 1 đỏ.

Test có sẵn đã chạy lại (xanh, không sửa assert nào): `test_db_pool{,_read,_reset_hook}` (trừ lớp `*Live` cần PG), `test_approval_ticket_read`, `test_approval_repeat_options`, `test_option_constraints`, `test_approval_labels`, `test_approval_card_prefill`, `…show_when`, `…suggest_fanout`, `…suggested_options`, `…repeat`, `…ticket{,_engines,_description}`, `test_intent_slot_options`, `test_kb_chat_viewer`, `test_ams_2648_sr051_card_pickers`, `test_approval_title_template`, `test_approval_required_visibility`, `test_pgbouncer_session_timeouts`. **Không sửa test có sẵn nào** (hợp đồng không đổi).

**Cần PG (chưa chạy được local — `be-tests-mr` sẽ chạy):** `test_approval_actor_ready`, `test_approval_options_owner_credential`, `test_run_form_options`, `test_approval_filters`, `test_approvals_pagination_expiry`, `test_approval_decide_role_gate`, `test_approval_run_ended`, `test_approval_scope`, `test_approval_amendments`, `test_notification_feed`, `test_tb_perm_approvals`, `test_approval_assigned_sub`, `test_approval_self_decision`, `test_db_pool.py::TestSessionTimeoutsLive`, `test_db_pool_routed_sites`, `test_kb_turn_connection`. Đỏ sẵn không do bản sửa (đã xem lỗi): `test_input_table_source::test_the_run_route_passes_its_store_and_tenant_to_gate_3` (đọc source `routes_runs.py`, không đụng), `test_s1_w6_pack::test_the_pack_lints_clean…` (thiếu bản ký RAI).

### 7.3 Cổng thoát (đã chạy)

`uvx ruff@0.16.0 check` 9 file: sạch · `py_compile`: sạch · `scripts/lint-guardrails.sh --staged` (đã `git add` rồi `git reset -q`): PASS, 5 WARN bare-except đều là dòng cũ của `db_pool.py` (không phải của bản sửa) · `wc -l`: db_async 200 · db_pool 500 (không tăng) · `_approval_options` 477 · `_approval_actor_ready` 423 · `_run_form_options` 131 · `approval_ticket_read` 111 · `routes_approvals` 399 (≤400) · `_approval_list` 56 · test 511 (≤800).

### 7.4 Còn lại / rủi ro nêu thẳng

1. **Chưa tái hiện trên EKS** (E8 vẫn mở, ngoài phạm vi stage này): test unit chỉ chứng minh cơ chế tự-khoá và việc gỡ nó với pool giả; số liệu `in_use`/`/health` thật phải đo ở Stage 0/2.
2. Trong khối `options_connection`, câu SQL đồng bộ trên `conn` đang giữ (`owner_usage`, `server_serving_read`, `worker_of_run(conn…)`, và các truy vấn chính sách trong `call_tool`) vẫn chạy trên loop — không còn CHỜ pool nhưng vẫn là I/O đồng bộ ngắn (như trước). Metric `agentos_db_pool_loop_acquire_seconds` chỉ đo chờ pool, không đo thời gian truy vấn.
3. Acquire dùng executor mặc định (`min(32, cpu+4)` luồng) và có thể chờ tới timeout pool; release/give-back đã tách sang executor riêng (vòng 2, P2) nên không còn tự khoá trong thread pool. Nếu thêm nhiều `async_connection` KHÔNG qua limiter, acquire vẫn có thể làm đói các `to_thread` khác của api (không phải release) — cân nhắc executor acquire riêng.
4. `choices()` giờ có nhiều bước `to_thread` (mỗi bước ≈ 1 truy vấn) thay vì chạy tuần tự trên loop; nằm trong ngân sách `LOOKUP_TIMEOUT_S`=3 s của `_approval_labels` nhưng chưa đo độ trễ thật.
5. Ngưỡng limiter = nửa pool: pool live 20 ⇒ 10; nếu `AGENTOS_DB_POOL_MAX_SIZE` tụt xuống 1–2 thì limiter = 1 (tuần tự) — chủ ý.

### 7.5 Để issue riêng (KHÔNG làm ở #2711; B5–B8, `mcp_call.py`/ledger #2668, chữ ký `call_tool` giữ nguyên)

1. **Route `async def` không `await` (gọi sync DB trên loop).** Quét AST lại ngày 2026-12-03 (route có decorator `get/post/put/delete/patch`, thân `async def` — không tính hàm lồng — không có `await`/`async for`/`async with`): **456 handler / 769 `async def`** trong `services/api` (con số khác 188/250 ở §2.1 vì tiêu chí quét khác; bước làm issue phải chạy lại script và phân loại theo "có gọi `store.*`/`_conn()` hay không"). Theo file (số handler): routes_notification 15 · routes_kb_faq 14 · routes_onboarding 11 · routes_domains 10 · routes_kb_admin 9 · routes_kb_approval 9 · routes_mcp_credentials 9 · routes_workers 9 · _devices_internal 8 · _workflows_lifecycle_routes 8 · routes_builder 8 · routes_marketplace 8 · routes_recording_versions 8 · routes_devices 7 · routes_inbox 7 · routes_kb_lifecycle_admin 7 · routes_kb_regression 7 · routes_skill_type_proposals 7 · routes_skills 7 · routes_skills_lifecycle 7 · routes_teams_specs 7 · routes_goals 6 · routes_issues 6 · routes_kb_chat_switch 6 · routes_kb_sources 6 · routes_registry_admin 6 · routes_sessions_bindings 6 · routes_builder_v3 5 · routes_cowork_conversations 5 · routes_kb_doc_lifecycle 5 · routes_kb_shorthand 5 · routes_metrics 5 · routes_runs_views 5 · (4 mỗi file) routes_admin_pack_tables, routes_ai, routes_approval_failed_runs, routes_departments, routes_device_recordings, routes_device_test_replays, routes_device_write_confirmations, routes_domain_pack_review, routes_guard, routes_kb_categories, routes_kb_faq_lifecycle, routes_kb_quality, routes_kb_synonym_sets, routes_kb_unanswered, routes_rbac, routes_recording_params, routes_sessions, routes_tenants · (3 mỗi file) routes_admin_auto_approval, routes_auth, routes_auth_internal, routes_device_site_grants, routes_diagnosis, routes_kb_chat, routes_kb_conflict_reconcile, routes_kb_doc_detail, routes_mcp_endpoints, routes_policies, routes_portal_catalog, routes_recording_library, routes_runs, routes_runs_reports, routes_service_grants, routes_streams, routes_teams_chat, routes_teams_drafts, routes_vendor_oauth, routes_vendor_profiles, routes_worker_members, routes_workers_admin, routes_workflows · (2 mỗi file) app (`health`, `healthz`), routes_admin_analyzer, routes_admin_flags, routes_admin_intent_settings, routes_admin_kb_settings, routes_admin_notify_policy, routes_admin_teach_lesson_settings, routes_admin_workflow_ocr_settings, routes_audit_inbox, routes_dataset, routes_internal, routes_kb_feedback, routes_kb_warnings, routes_kb_worklist, routes_mcp, routes_notify_recipients, routes_runs_questions, routes_runtime_sessions, routes_tasks, routes_teams_directives, routes_v2_setup, routes_v2_setup_validation, routes_workflow_param_sets, routes_workflows_schedule, routes_ws_tickets · (1 mỗi file) _intake_routes_read, _workflows_publish, _workflows_update, routes_admin_notify_bots, routes_admin_sso, routes_device_grants, routes_device_probes, routes_kb_ocr, routes_mcp_servers, routes_org_chart, routes_people_cross_tenant, routes_runs_reconciliation, routes_session_remediations, routes_teams, routes_teams_activity_config, routes_teams_graph_operations, routes_uploads. Cách sửa gợi ý: đổi sang `def` (FastAPI chạy trong threadpool) cho route chỉ gọi sync, `to_thread` cho phần còn lại; thêm ratchet lint "async def gọi thẳng store.*".
2. B5–B7 (giữ kết nối qua await phía worker: `approval_payload`, `vendor_oauth_worker`, `ticket_poll`) dùng `async_connection` này khi sang thread/async.
3. Acquire lồng phía luồng ở `routes_device_recordings.create_device_recording` (async, giữ `_conn()` rồi `next_version(store…)`), `triggers/spawn.py`, `session_binding_resolver.py`, `recording_lifecycle.py`, `login_notice.py`, `_run_lifecycle_service.py` (§2.3) — chưa đụng.
4. `SessionVault` dùng `direct_connect` mỗi thao tác; nguồn cấu hình kích thước pool (3 mặc định khác nhau); `max_waiting`; alert `agentos_db_pool_*` + panel cho histogram mới; probe `/health` không phụ thuộc loop bận (§5.4–5.7).


## Vòng 2 — sửa finding rà độc lập (P2, P3)

- **P2 (gốc):** `_release` và give-back khi huỷ chạy trên executor mặc định, chung với các acquire đang chặn ⇒ pool cạn + mọi luồng mặc định chờ acquire ⇒ release xếp hàng sau chúng tới timeout. **Sửa:** `db_async._RELEASE_EXECUTOR` (module-level, `RELEASE_WORKERS = 8`, `thread_name_prefix=RELEASE_THREAD_PREFIX`); `_release` dùng `run_in_executor(_RELEASE_EXECUTOR, …)`.
- **P3 (gốc):** give-back dựa vào done-callback trên loop; loop đã đóng thì callback không bao giờ chạy (hoặc `run_in_executor` raise) ⇒ rò kết nối. **Sửa (đổi cách, mạnh hơn "bắt RuntimeError"):** lớp `_Acquire` quyết định dưới một khoá đúng MỘT bên trả kết nối không ai dùng: luồng acquire (nếu caller đã bị huỷ trước khi acquire xong → tự `__exit__` tại luồng đó) hoặc `abandon()` (acquire đã xong → `_RELEASE_EXECUTOR.submit` trực tiếp, không qua loop). `_give_back_after_cancel` đã gỡ. Hệ quả: cả ca `asyncio.run` huỷ mọi task (task bọc `to_thread` bị huỷ, kết quả bị bỏ) cũng không rò nữa.
- **Test mới** (`test_api_pool_no_loop_block.py`, 19 pass): `test_release_does_not_wait_behind_blocked_acquires` (executor mặc định 2 luồng bị 2 acquire chặn ⇒ holder vẫn release trong ≤3 s), `test_release_runs_on_the_dedicated_executor` (tên luồng có prefix), `test_connection_acquired_after_the_loop_closed_is_returned` (loop đóng rồi acquire mới xong ⇒ vẫn trả, `exits == [CancelledError]`).
- **Đột biến (đã khôi phục):** release về `run_in_executor(None, …)` ⇒ 2 đỏ (hai test release); bỏ give-back ở luồng acquire ⇒ 2 đỏ (`test_cancel_during_acquire_*`, `test_connection_acquired_after_the_loop_closed_*`).
- **LAG_MAX_S giữ 0.35** (không nới); 3 lần chạy liên tiếp đều 19 pass (5.4–5.7 s), không thấy flake.
- **Chưa kiểm:** chạy trên EKS (đây là test đơn vị với pool giả); `RELEASE_WORKERS=8` là hằng số chọn, chưa đo tải thật (release ~ms, tối đa bằng số kết nối đang giữ).
