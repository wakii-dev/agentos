# v3-golden2-leave · Stage 2 · `integ` — HANDOFF (**DONE**)

> Plan (SoT): `docs/_handoff/v3-golden2-leave.md` §4 · Reads: 4 handoff Stage 1 (`mcp`, `kb-seed`, `chat`, `cowork`)
> Repo verified: `git remote get-url origin` → `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git` ✅ · nhánh `main`
> **KHÔNG commit, KHÔNG push** (chờ B test xác nhận). HEAD vẫn `35e4362`.

## 0. Tiến độ (cập nhật sau mỗi bước)

| Bước | Trạng thái |
|---|---|
| Đọc 4 handoff Stage 1 | ✅ |
| Quyết định 2 fact-fix F-1, F-2 | ✅ (AD-I1, AD-I2 — §1) |
| §4.1 IR nhóm A: migration + activity + router + guard + seed hook + error codes | ✅ (verify §2) |
| §4.1 IR nhóm B: F-2 degrade writer · next_steps turn_id · pack target | ✅ (verify §3) |
| §4.1 IR nhóm C: contracts + realm + values-local | ✅ (verify §4) |
| §4.2 deploy kind + mock MCP + seed | ✅ (§4, b0 seed tự động lúc boot) |
| §4.3 `scripts/golden2-leave.sh` b0→b17 + âm tính + idempotency | ✅ **exit 0 · 50/50 PASS** (§5) |
| §4.4 Playwright + `tauri build --debug` | ✅ 6/6 + artifact macOS (§6) |
| §4.5 test · guardrails · scan · ledger · spec | ✅ (§7) |
| Hướng dẫn B tự test tay | ✅ (§8, đã kiểm thật cổng preview 1421) |

**VERDICT: SẴN SÀNG cho B test.** 0 P0–P1 còn mở · scope 100% ✅ (không stub) · golden exit 0 · scan CLEAN · 6 dòng nợ vào ledger · spec §Tasks + §Reviewer Log (Pass 6) đã cập nhật.


## 1. AUTONOMOUS DECISIONS của stage `integ` (chọn phương án an toàn nhất)

| # | Vấn đề | Quyết định | Bằng chứng / lý do |
|---|---|---|---|
| **AD-I1** | **F-1**: plan §4.1 bước 2 yêu cầu `mcp>=2.3,<3` vào `services/requirements.txt` | **KHÔNG thêm**. SDK `mcp` chỉ ở `tools/mcp_mock/requirements.txt` (closure của container mock) | `pip install 'mcp>=2.3,<3'` kéo `starlette 1.8.0` ⇒ vỡ `fastapi 0.115.2` + `prometheus-fastapi-instrumentator 7.1.0` (output thật trong handoff `mcp` F-1). Hub nói HTTP thuần qua `http_gateway.fetch` nên runtime KHÔNG cần SDK. Tiền lệ cùng repo: `tools/llm_sim/requirements.txt` |
| **AD-I2** | **F-2**: `runs.status='degraded'` có trong vocab nhưng **không có writer** ⇒ b11 không đo được | **Cấp writer ở đúng tầng Orchestration, nhưng chỉ khi definition KHAI báo** (`steps[].on_skip.run_status="degraded"` + `reason`). Engine: sau vòng frontier, trước `set_run_status("succeeded")`, nếu một step đã khai `on_skip` và bị guard skip ⇒ ghi `degraded` + `error=<reason>`; gate bằng `workflow.patched("run-degraded-on-declared-skip-v1")` | Phương án (a) của handoff `mcp` (chat tự suy `phase="degraded"` từ `outputs.*.skipped`) **bị loại**: thẻ sẽ nói `degraded` khi `runs.status='succeeded'` ⇒ API nói sai trạng thái DB, phá bất biến "`run_status.phase` = `runs.status` nguyên văn" mà chat đã pin test. Phương án (b) thuần (mọi guard-skip ⇒ degraded) **bị loại**: đổi trạng thái kết thúc của MỌI workflow có guard = blast radius rộng. Phương án đã chọn: generic (bất kỳ pack khai được), DATA-driven (không per-case), blast radius **0** với workflow hiện có (thiếu field = hành vi hôm nay), và `chat_stream.relay_run_status` đã đọc `phase` + `degraded_reason` **từ DB row** nên không đổi hợp đồng phía nào |
| **AD-I3** | Cowork **B-1**: thẻ `next_steps` không có `turn_id` ⇒ chip sau câu trả lời KB **không bấm được** (`of_turn` không có nguồn) | Thêm `turn_id` (optional) vào thẻ `next_steps` ở **cả 2 phía hợp đồng** (`chat_card_schema` + builder + contracts). Cowork không phải đổi code: `chat.ts:169` đã bám `"turn_id" in card` **generic** | Không có nó thì luồng B mô tả (KB trả lời → bấm chip "Xin nghỉ phép") chết ở client; cowork handoff N-3 xếp P1 "Stage integ phải chốt" |
| **AD-I4** | Cowork **B-2** + `next_steps` của pack mang `id` tự do (`leave_request`) ⇒ bấm vào sẽ 422 `unknown_chip` | Pack khai thêm **`target`** = nhãn ý định (`workflow:wf_leave_request`, `kb:default`). `chat_cards.next_steps_from_definition` đã ưu tiên `target` (đọc code: dòng 174) ⇒ chỉ sửa **DATA**. Server nhận chip_id dạng nhãn cho **cả** `clarify` và `next_steps` (một đường) | `id` tự do chỉ là fallback "chip không khởi động gì" theo docstring của chính builder ⇒ chip chết là UX trap, sửa ở DATA là rẻ nhất |

## 2. §4.1 IR nhóm A — đã áp + verify bằng lệnh

| IR | File | Verify (output thật) |
|---|---|---|
| IR-M1/M2 | `services/runtime/migrations/mcp_hub.py` (mới, 32 LOC) + `migrations/__init__.py` (import + gọi sau `_apply_intent_gateway_postgres`) | `from services.runtime.migrations.mcp_hub import apply_postgres` OK · `statements()` = 9 |
| IR-M3 | `services/runtime/activities/__init__.py` | `'mcp_call' in REGISTRY` → **True** |
| IR-M4 | `services/requirements.txt` | **KHÔNG đổi** (AD-I1) |
| IR-C1 | `services/api/_app_bootstrap.py` (import + `include_router(routes_chat_gateway.router)`) | `'/chat' in app.routes` → **True**, tổng **411** route |
| IR-C2 | `services/runtime/ai/guard/__init__.py` + `services/tests/test_guard_surfaces.py` | `sorted(CONVERSATIONAL_SURFACES)` → `['cowork','kb_chat','teams_chat']` |
| IR-KB-1 | `services/api/config_flags.py::seed_demo_packs_enabled` | default **False**; `AGENTOS_SEED_DEMO_PACKS=1` → **True** |
| IR-M5 + IR-KB-2 | `services/api/_app_bootstrap.py::seed_registries` (1 khối, 1 cờ cho CẢ 2 seeder, fail-safe log-không-raise) | boot thật với cờ=1 ⇒ log `kb pack hr-leave-2026: seeded intent examples {'workflow:wf_leave_request': 10, 'kb:default': 10}` |
| IR-C4 | `services/api/error_registry.py` + `routes_chat_gateway._CONFIRM_PROBLEM` | `CHAT_CONFIRMATION_NOT_FOUND` 404 `/problems/chat-confirmation-not-found` · `CHAT_CONFIRMATION_CONSUMED` 409 `/problems/chat-confirmation-consumed` · `CHAT_PLAN_HASH_MISMATCH` 409 `/problems/chat-plan-hash-mismatch` |
| IR-M6/M7/M8/M9, IR-C5 | — | **KHÔNG cần** (handoff `mcp` đã chứng minh; `intent.route`/`runs.trigger` đã đăng ký) |

## 3. §4.1 IR nhóm B — fact-fix F-2 + 2 hợp đồng biên còn mở

### 3.1 F-2 — writer `degraded` ở tầng Orchestration, khai bằng DATA (AD-I2)

| File | Thay đổi |
|---|---|
| `services/runtime/specs/run_terminal.py` (**mới**, 108 LOC) | Hàm **thuần** `terminal_run_status(steps, outputs, *, degrade_enabled)` → `(status, outputs, error)`. Hợp đồng DATA: step khai `"degrade_when_skipped": {"reason": "…"}`; step đó bị guard skip ⇒ run kết thúc `degraded` + `runs.error = reason` |
| `services/runtime/workflow.py` (+1 dòng import, body **0 dòng**) | Dòng terminal: `args=[run_id, *terminal_run_status(steps, _json_safe(outputs), degrade_enabled=workflow.patched(DEGRADE_PATCH))]`. **2547 LOC = đúng ceiling ratchet** (đó là lý do hàm nằm ở module riêng, không nhét vào `workflow.py`) |
| `services/runtime/store.py` (0 dòng net) | `degraded` vào `_RUN_TERMINAL_STATUSES` + **2 câu SQL** (`set_run_status` no-clobber, `reap_stale_runs` filter). Không có bước này, reaper sẽ **ghi đè `degraded` → `failed`** sau vài giờ (mất kết quả thật). **956 LOC = đúng ceiling** |
| `services/runtime/workforce_seed/loader.py` | Validate **fail-loud lúc seed**: `degrade_when_skipped` phải là object, `reason` không rỗng, và step phải có `guard` (khai mà không có guard = không bao giờ chạy). Lý do validate ở loader chứ không trong workflow body: exception không phải `FailureError` trong body sẽ **retry task vô hạn** |
| `packs/hr-leave-request.json` (DATA) | `create_ticket.degrade_when_skipped.reason` = *"Số dư phép không đủ cho số ngày đã xin — em chưa mở phiếu nghỉ phép ở SSC."* |

**Vì sao không chọn phương án (a)** (chat tự suy `degraded` từ `outputs.*.skipped`): `chat_stream.relay_run_status` đọc `phase` + `degraded_reason` **từ DB row** (`runs.status`, `runs.error`) — đã là thiết kế đúng. Nếu chat tự suy, thẻ sẽ nói `degraded` trong khi DB nói `succeeded` ⇒ API nói sai về chính DB của nó. Với phương án đã chọn, **không phía nào của hợp đồng §2.3 phải đổi**.

### 3.2 Hai hợp đồng biên của agent `cowork` (§8 B-1/B-2) — đã chốt

| Vấn đề | Chốt | File |
|---|---|---|
| **B-1** thẻ `next_steps` không có `turn_id` ⇒ chip sau câu trả lời KB không bấm được | Thêm `turn_id` (optional, `string|null`) vào thẻ: `chat_card_schema` (property mới, **không** required) + `chat_cards.next_steps/…_from_definition/…_from_candidates` + 2 caller (`surface_cowork` lượt KB, `routes_chat_gateway` chip sau khi run xong, lấy từ `prepared["turn_id"]`). Cowork **không phải đổi code** (`chat.ts:169` bám `"turn_id" in card` generic) | 5 file |
| **B-2** chip của pack mang id tự do (`leave_request`) ⇒ bấm vào 422 `unknown_chip` | Pack khai `target` = nhãn ý định (`workflow:wf_leave_request` / `kb:default`); builder đã ưu tiên `target` ⇒ **chỉ sửa DATA** | pack |
| **B-3** `status` (REST) vs `state` (thẻ) | **Giữ nguyên** 2 tên: `inbox.ts` là chỗ duy nhất bridge, đổi tên = sửa 2 phía mà không được gì | — |
| **B-5** header `x-vercel-ai-ui-message-stream: v1` | Giữ; golden b1–b4 assert | — |

### 3.3 Test — output thật

```
pytest test_chat_{cards_schema,stream_frames,confirm_toctou,gateway_routes}.py \
       test_guard_surfaces.py test_workforce_seed_pack.py -q -n 2
⇒ 117 passed in 32.77s

pytest services/tests/test_run_terminal_degrade.py -q -n 2        # MỚI của stage integ
⇒ 10 passed in 5.65s      (đỏ-khi-gỡ: writer · patch gate · store terminal · 3 loader gate)
```

## 4. §4.1 IR nhóm C + §4.2 deploy — output thật

| Việc | File / lệnh | Kết quả |
|---|---|---|
| IR-C3 contracts | `contracts/openapi/agentos-core.yaml` (`POST /chat` + 5 schema `ChatTurnRequest`/`Chat{Text,Chip,Form,Confirm}Message`) · `contracts/schemas/chat-card.schema.json` (sinh từ `ai/chat_card_schema.py`, **không** chép tay) · `contracts/generated/**` regen | `make contracts-check` → **OK — contracts and generated clients are in sync** (44 path, 42 type) |
| **Lệch tên file so với plan §2.3** | plan ghi `chat_card.schema.json`; bundler `scripts/contracts/bundle.mjs::rootTitleFromFile` buộc **kebab-case → PascalCase** (`bff-frame`→`BffFrame`), và §13.1 cũng buộc tên file kebab-case | đổi thành **`chat-card.schema.json`** + `title: "ChatCard"`, `$id` cùng tên (đồng bộ ở module nguồn, không hack file sinh) |
| IR-C1 (cowork) realm | `infra/keycloak/agentos-realm.template.json` += client `rai-cowork` (chèn **text**, diff 69 dòng thêm, 0 dòng xoá — không reformat file) | JSON parse OK; `clients` = 7; mapper `agentos-api-audience` + `chain-tenant` + `departments`; `publicClient=true`, `directAccessGrants=false` |
| Provision client trên realm sống | `.venv/bin/python infra/keycloak/provision-rai-cowork.py --apply` | `verify OK — rai-cowork is a public PKCE-S256 client, no password grant, no web origin, audience=agentos-api, chain mapped` |
| IR-KB-3 overlay | `infra/helm/agentos-api/values-local.yaml` += `AGENTOS_SEED_DEMO_PACKS: "1"` (chỉ api — `seed_registries` là đường boot của API; worker không seed) | pod api: `printenv AGENTOS_SEED_DEMO_PACKS` → `1` |
| IR-13 Wave 1 (tier `decision`) | **đã có sẵn** trong `values-local` của cả api+worker (FPT Cloud) + `LLM_API_KEY_DECISION` trong `secret.yaml` | pod api: `LLM_API_KEY_DECISION=SET`, `LLM_DECISION_ENABLED=SET` ⇒ **T1 ON khả dụng** (AD-6 vẫn đo cả 2 nhánh) |
| Mock MCP | `docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev .` → `kind load` → `kubectl apply -f infra/kind/mcp-mocks.yaml` | `mcp-mock-inside` + `mcp-mock-ssc` **Running 0 restart**; từ pod api: `/healthz` = **200** cả hai |
| Deploy | `./scripts/deploy-fast.sh --helm api worker` (387s) + `kubectl rollout restart deploy/agentos-worker` (helm không đổi spec worker ⇒ phải roll để lấy image mới) | 8/8 pod Running, 0 restart |
| Ingress | `curl -sk --resolve agentos.test:8443:127.0.0.1 …/api/healthz` | `{"status":"ok"}` · `POST /api/chat` không token ⇒ **401** (route sống, auth default DENY), **không** 404 |
| Egress tới mock | không cần sửa networkPolicy (cùng ns `agentos`) và không cần nới SSRF: hub đặt `trusted_hosts={host của server đã đăng ký}` | verified bằng code + `/healthz` 200 từ pod |

### b0 — seed thật trên cụm (tự động lúc boot, không chạy CLI tay)

```
mcp_servers = 2 · mcp_server_tools = 3 · workflows[wf_leave_request] = 1 (published/tenant)
workers[wk_hr_leave_v1] = 1 · intent_example[workflow:wf_leave_request] = 10
kb_document = 1 · kb_faq published = 2
tools: ('inside','leave_balance','L1','read') · ('inside','manager_of','L1','read') · ('ssc','ticket_create','L3','write')
```

## 5. §4.3 `scripts/golden2-leave.sh` — **PASS, exit 0, 49/49 assertion** (2026-10-16 21:38)

```
bash scripts/golden2-leave.sh            # 49 PASS · 0 FAIL · exit 0
bash scripts/golden2-leave.sh --happy    # chỉ nhánh thuận
bash scripts/golden2-leave.sh --negative  # chỉ nhánh balance=0
```

| Bước | Output thật (trích) |
|---|---|
| b0 | `mcp_servers = 2` · `mcp_server_tools = 3` · policy `inside.leave_balance = L1/read`, `ssc.ticket_create = L3/write` · workflow `published/tenant`, 3 step, có `next_steps` · 2 FAQ published |
| b1 | header `x-vercel-ai-ui-message-stream: v1` · `content-type: text/event-stream` · kết `[DONE]` |
| b2–b4 | text-delta chứa **12 ngày** · thẻ `citation` = *Quy chế nghỉ phép 2026* · chip = **`workflow:wf_leave_request`** (là NHÃN ⇒ bấm được) + `turn_id` |
| b5–b7 | **T1 ON** (route thẳng, không cần clarify) ⇒ thẻ `form`; `start_date = 2026-10-20` (script tự tính "thứ 3 tuần sau" theo Asia/Ho_Chi_Minh), `source=derived`, `days` required, `leave_type` ở `advanced`, thẻ mang `plan_hash` |
| b8 | thẻ `confirm` (effects=write) trước khi chạy · **plan_hash sai 1 ký tự ⇒ 409 `plan_hash_mismatch`, `runs` không đổi (23 → 23)** · confirm thật ⇒ `run_b7bae87fc9a94180` · **replay cùng xác nhận ⇒ 409 consumed** |
| b9–b10 | run `awaiting_approval` · mock Inside **đúng 1** lời gọi `leave_balance` · ledger `inside.leave_balance=succeeded(x1)` · payload đã redact, **0** PII |
| b12–b13 | inbox quản lý có `appr_b58c756a43d84f8f`, `approver_role=finance.approver`, **`payload_json.manager.source=user_override`** · duyệt ⇒ 200 · **bấm 2 lần ⇒ 200** (re-deliver, không 409) |
| b14–b15 | mock SSC **đúng 1** `ticket_create`, **đúng 1** `Idempotency-Key` · run `succeeded` · ticket `SSC-123` trên run |
| b16 | chip hậu-run sinh từ `definition_json.next_steps` của pack (DỮ LIỆU) |
| b17 | `audit_events` = 13 · `tool_invocations` = 2 (read + write) · log pod api+worker: **0** PII |
| **b11 âm tính** | fixture `balance=0` ⇒ run **`degraded`** + lý do *"Số dư phép không đủ…"* · **0** lời gọi ghi SSC (1 → 1) · **0** approval `pending` (barrier bị skip được ghi audit `system/guard_false`, không nhờ người) |

### 5.1 Ba gốc lỗi tìm được KHI chạy thật (§13.3 — sửa một lần, đúng tầng)

> Gốc **chung**: một run khởi từ **chat** thiếu ngữ cảnh request mà đường chuẩn `POST /runs` luôn có. Mỗi lần sửa đóng một vế; không có lần nào vá lại cùng chỗ (luật 2 lần không bị vi phạm).

| # | Triệu chứng | Gốc theo tầng | Sửa một lần | Test đỏ-khi-gỡ |
|---|---|---|---|---|
| **R-1** | Lượt 2 trả thẻ `clarify` rỗng (0 lựa chọn) thay vì `form` | `surface_cowork.run_turn` tra `definition` theo **label của request** — lượt `text` KHÔNG có label (tìm target là việc của router) ⇒ `definition={}` ⇒ nhánh `missing_params` không dựng được form | tra theo **`plan.target`** (một chỗ, phủ cả text/chip/form) | `test_surface_cowork_definition.py` (3) |
| **R-2** | `mcp_call` fail: *"Không xác định được đơn vị (tenant)"* | `intent/dispatch.start_run` **thiếu `inputs["chain"]`** mà `_run_start_service.py:320` luôn set ⇒ `runs.tenant_id` không stamp được và engine thread `_tenant_id=None` vào mọi activity | set `inputs["chain"] = principal.tenant_id`; **không có tenant ⇒ `DispatchError`** (không chạy việc vô chủ) | `test_intent_gateway.py` (+2) |
| **R-3** | `mcp_call` fail: *"Thiếu thông tin đăng nhập của người dùng"* | không có đường nào mang token người xin tới worker; `ctx["vault"]` **chưa ai cấp** (grep = 0 writer) | token người xin vào **vault canonical, khoá theo run**, TTL 24h, **bind vào worker sở hữu** (`tools/mcp_user_token.py`); activity tự dựng `SessionVault()` + đọc dạng **service caller** | `test_mcp_user_token.py` (6), gồm *"token không bao giờ vào run row"* |
| **R-4** (nặng nhất) | Nhánh thuận: `create_ticket` bị **bỏ im lặng**, run `degraded` báo *"số dư không đủ"* trong khi số dư 7/1 ngày | log worker: `guard: expr_engine unavailable; expr … → default False`. `specs/guard.eval_guard` import `expr_engine` **lazy trong hàm** — sandbox Temporal chặn ⇒ **mọi guard thành False** ⇒ bước làm việc biến mất, và hệ thống còn **nói một lý do nghiệp vụ sai** | (a) dùng **binding module-scope** như `eval_guard_tristate` (hết lazy import trong sandbox); (b) thêm `eval_guard_strict`: guard **không đánh giá được ⇒ raise** (`GUARD_UNEVALUABLE`, non_retryable) — engine không được phép đoán ở bước gây hiệu lực | `test_guard_evaluator_parity.py` (41, có `test_the_durable_engine_refuses_to_guess_on_an_effectful_step`) |
| **R-5** | `payload_json.manager` rỗng ⇒ không biết "sếp" ở đâu ra | không ai gọi `directory/manager_lookup` khi tạo approval | `directory/approval_payload.py` (fail-soft, giữ `manager` của caller nếu có) gọi trong `record_governed_approval_step` — thay 2 dòng cũ bằng 1 dòng ⇒ `workflow.py` **vẫn 2547 = ceiling** | `test_approval_payload_manager.py` (7) |

**Lệch có chủ đích (ghi rõ, không che):** R-4(b) đổi semantics guard của nhánh generic **không** có `workflow.patched` gate. Lý do: (a) sau R-4(a) điều kiện "unevaluable" gần như không còn xảy ra; (b) `workflow.py` đang **đúng ceiling ratchet** nên thêm gate = phình file; (c) cụm local chỉ có ~20 run. ⇒ **nợ P2** trong `TECHDEBT.md`: thêm gate trước khi lên prod.

**3 bug của chính script (đã sửa, không phải lỗi sản phẩm):** heredoc chiếm `stdin` nên JSON pipe vào bị ăn làm program · khoá `/__stats` là **`inside.leave_balance`** (namespaced) không phải `leave_balance` · `tool_invocations` không có cột `created_at`/`delegation_level` (là `started_at`/`attempts`). Thêm **retry có biên** cho login/healthz/SQL vì CNI của cụm rớt DNS pod khi tải cao (`Temporary failure in name resolution` ⇒ `rollout restart ds/kindnet`) — **không nới một assert nào**.

## 6. §4.4 Playwright (bundle Cowork qua ingress) + Tauri — output thật

```
cd apps/cowork && npx vite build && npx playwright test
⇒ 6 passed (5.5s)    — 3 shell (login surface · 0 token trong browser storage · a11y label)
                      + 3 golden (b1–b4 · b5–b8 form→confirm→run_status · b12–b13 inbox quản lý duyệt)

cd apps/cowork && npx vitest run                       ⇒ 3 file · 45 passed
cd apps/cowork/src-tauri && cargo test                 ⇒ 47 + 11 passed (ipc_surface + unit)
cd apps/cowork/src-tauri && cargo clippy --all-targets -- -D warnings   ⇒ 0 warning
cd apps/cowork && PATH=$HOME/.cargo/bin:$PATH npx tauri build --debug
⇒ Built application at: apps/cowork/src-tauri/target/debug/cowork
   file: Mach-O 64-bit executable arm64 · 46 MB   (chưa ký — T-21, ngoài phạm vi)
```

**2 lỗi tìm được ở lane này (sửa đúng phía sai — §8.5):**

| # | Triệu chứng | Gốc | Sửa |
|---|---|---|---|
| **P-1** | 3 test đỏ: không thấy `chip-leave_request` / `form-leave_request` | test pin **giá trị ví dụ** của plan §2.3; hợp đồng thật (chat D1) là **nhãn ý định** `workflow:wf_leave_request` — chính thứ làm chip bấm được | sửa **phía test**: khai `const LABEL = "workflow:wf_leave_request"` + `chip-${LABEL}` / `form-${LABEL}`, kèm comment nêu rõ vì sao |
| **P-2** | b12–b13 đỏ: inbox quản lý trống; mọi run sau golden đều `degraded` | **script của tôi dọn fixture sai**: `POST /__fixture {}` chỉ SET mode, không clear ⇒ mock Inside **còn ở `__negative__`** ⇒ balance=0 cho mọi run sau (hỏng cả lane Playwright lẫn lần B thử tay) | dọn bằng **`POST /__reset`** + thêm **assert `modes = 0`** ngay trong b11 để lần sau không thể rò trạng thái |

## 7. §4.5 Cổng ra — output thật

| Cổng | Lệnh | Kết quả |
|---|---|---|
| Golden 2 (lần cuối, sau mọi sửa) | `bash scripts/golden2-leave.sh` | **exit 0 · 50/50 PASS** (2026-10-16 22:09) |
| Test 4 lát + mới của integ | `pytest` 20 file, PG `:5434`, `-n 2` | **328 passed** (113s) |
| Bề mặt hồi quy (40 file test chạm `workflow`/`store`/`specs.guard`/`intent.dispatch`/approval/bootstrap) | `pytest $(…40 file…) -n 2` | **546 passed · 6 failed · 5 skipped** (264s) |
| **Phân loại 6 đỏ bằng worktree (KHÔNG stash)** | `git worktree add --detach tmp/wt-head HEAD` rồi chạy đúng 2 file đó | **6 failed · 29 passed — Y HỆT trên HEAD sạch** ⇒ **đỏ có sẵn**, branch **không thêm net-new failure**. (`test_recording_fetch.py` ×4, `test_temporal_ai_generated.py` ×2; thuộc nhóm 92 đỏ sẵn đã ghi **TD-0456**.) Worktree đã `git worktree remove --force` |
| Migration ×2 trên **DB trắng** | tạo DB mới → `python -m services.runtime.migrate` 2 lần | **exit 0 / exit 0**, 4/4 bảng MCP hub có mặt, 126 bảng; DB tạm đã drop |
| Contracts | `make contracts-check` | **OK — contracts and generated clients are in sync** |
| Code-health | `bash scripts/lint-guardrails.sh` | **PASSED WITH WARNINGS (64 warning, 0 BLOCK)** — đã sửa 4 BLOCK do slice này: `chat_cards.py` 508→**500** LOC (đúng budget) + 3 "legacy name" trong comment |
| Legacy name gate | `python scripts/legacy_name_gate.py` | **0 hit** |
| Error-contract baseline | `python scripts/error_contract_inventory.py --check-baseline docs/reports/error-contract-inventory.json` | **passed: no new raw UI render risks** |
| Secret/PII | `bash scripts/secret-scan.sh <60 file đổi/mới>` | **BLOCK=0 WARN=0 · CLEAN** (9 INFO = placeholder đã whitelist) |
| Size budget | `wc -l` | route `routes_chat_gateway.py` **376 ≤ 400** · `workflow.py` **2547 = đúng ceiling ratchet** · `store.py` **956 = đúng ceiling** · `chat_cards.py` **500 = đúng budget** · module mới ≤ 108 |
| Gate no-per-case | grep tên use case trong production | 0 **của slice này**; 2 hằng số `action:leave_request` **có sẵn** trong `kb_answer_router.py`/`intent_seed.py` ⇒ **TD-0464** (verify unmodified bằng `git status`) |
| Gate route | `grep '@router…("/api/'` trong route mới | **0** |
| Gate token FE | `grep localStorage\|sessionStorage apps/cowork/src` | **0** |

**Nợ đã ghi:** `docs/techdebt/TECHDEBT.md` **TD-0459 … TD-0464** (6 dòng, Status=Open).
**Spec đã cập nhật:** `docs/specs/v3-digital-workforce.html` — §Tasks: **T-16** ✅ từng phần, **T-5** ✅, **T-8** ✅ từng phần (kèm bằng chứng + phần CHƯA làm nói rõ); §Reviewer Log: **Pass 6 — 2026-10-16** (append-only, không ghi đè).
**KHÔNG commit, KHÔNG push** — chờ B test xác nhận.

---

## 8. CHO B — tự mở app Cowork trên máy + kịch bản click từng bước

### 8.1 Tài khoản test (realm `agentos`, cụm kind `agentos`)

| Vai | Username | Mật khẩu | Dùng để |
|---|---|---|---|
| **Người xin** | `finance.lead` | `demo` | hỏi quy định, xin nghỉ phép, xem ca làm |
| **Quản lý duyệt** | `finance.approver` | `demo` | nhận phiếu duyệt, bấm Duyệt |

*(Cả hai cùng tenant `fptshop`. Quyền: `finance.lead` có `intent.route` + `runs.trigger`; `finance.approver` có `approvals.decide`.)*

### 8.2 Cách 1 — mở **app desktop** (Tauri, nhanh nhất để xem đúng sản phẩm)

```bash
cd /Users/koi/Documents/workspaces/agentos/apps/cowork
export PATH=$HOME/.cargo/bin:$PATH
npx tauri build --debug          # ~2–3 phút lần đầu
open -a src-tauri/target/debug/cowork    # hoặc: ./src-tauri/target/debug/cowork
```
⚠️ **Đăng nhập trong app desktop hiện sẽ báo `oidc_not_configured`** — PKCE cần ingress Keycloak mà cụm **chưa có** (OQ-2, chờ B chọn host công khai). Để xem **trọn luồng ngay hôm nay**, dùng Cách 2.

### 8.3 Cách 2 — mở **bundle web của chính Cowork** (cùng code WebView, có dev login) ⭐ khuyến nghị

```bash
cd /Users/koi/Documents/workspaces/agentos/apps/cowork
npx vite build && npx vite preview        # cổng 1421 (ghim trong vite.config.ts, strictPort)
# mở http://127.0.0.1:1421  (preview tự proxy /api → https://127.0.0.1:8443 kèm header Host: agentos.test)
```
*(Đã kiểm thật: trang trả **200**, và `POST /api/auth/login` qua proxy trả **200** kèm access token.)*

### 8.4 Kịch bản click — người xin (`finance.lead`)

1. Ô **Tên đăng nhập** → `finance.lead`, **Mật khẩu** → `demo` → bấm **Đăng nhập**. Dòng trạng thái hiện `finance.lead`.
2. Ô chat (`Nhập tin nhắn…`) → gõ **`1 năm nghỉ phép bao nhiêu ngày?`** → Enter.
   **Phải thấy:** câu trả lời có **"12 ngày làm việc"** · thẻ **trích dẫn** *Quy chế nghỉ phép 2026* · chip **“Xin nghỉ phép”**.
3. Bấm chip **“Xin nghỉ phép”** *(hoặc gõ `log giúp nghỉ phép thứ 3 tuần sau`)*.
   **Phải thấy:** **biểu mẫu** với **Ngày bắt đầu = 2026-10-20** (thứ 3 tuần sau, **do code tính**), **Số ngày = 1**; “Loại phép” nằm trong phần **nâng cao**.
4. Bấm **Tiếp tục** → thẻ **xác nhận** liệt kê ngày/số ngày/lý do.
5. Bấm **Tạo đơn** → thẻ **ca làm** chạy: `running` → **`awaiting_approval`** (lượt chat kết thúc ở đây đúng thiết kế — không giữ kết nối chờ sếp).

### 8.5 Kịch bản click — quản lý (`finance.approver`)

6. Mở **tab/cửa sổ thứ hai** cùng URL → đăng nhập `finance.approver` / `demo`.
7. Bấm **Làm mới** ở khung **Hộp thư duyệt** → thấy 1 dòng: *“Đơn xin nghỉ phép 1 ngày từ 2026-10-20”*, người duyệt **finance.approver**, có tên quản lý (*Trưởng phòng Tài chính*).
8. Bấm **Duyệt** → dòng biến mất. *(Bấm Duyệt lần 2 cũng trả 200 — signal gửi lại, không lỗi.)*
9. Quay lại tab người xin → thẻ ca làm thành **`succeeded`**, có **mã phiếu `SSC-…`**, và chip tiếp theo (*Xin nghỉ phép* / *Xem số ngày phép còn lại*).

### 8.6 Thử nhánh âm tính (số dư = 0) — và **nhớ trả lại**

```bash
K() { kubectl --context kind-agentos exec deploy/agentos-worker -n agentos -c worker -- python -c "$@"; }
# bật số dư 0
K "import urllib.request as u; print(u.urlopen(u.Request('http://mcp-mock-inside.agentos.svc.cluster.local:8000/__fixture', data=b'{\"inside.leave_balance\":\"__negative__\"}', method='POST', headers={'Content-Type':'application/json'})).read())"
#   → làm lại bước 2–5: ca làm thành `degraded`, nói rõ "Số dư phép không đủ…", KHÔNG mở phiếu SSC, KHÔNG nhờ sếp
# TRẢ LẠI mặc định (bắt buộc, nếu không mọi lần thử sau đều degrade)
K "import urllib.request as u; print(u.urlopen(u.Request('http://mcp-mock-inside.agentos.svc.cluster.local:8000/__reset', data=b'{}', method='POST', headers={'Content-Type':'application/json'})).read())"
```

### 8.7 Nếu có gì không chạy

| Hiện tượng | Nguyên nhân thường gặp | Xử |
|---|---|---|
| Mọi ca làm `degraded`, báo thiếu số dư | fixture mock còn ở `__negative__` | `POST /__reset` ở §8.6 |
| `[fatal] dev login failed` / 504 | pod vừa khởi động lại, hoặc CNI rớt DNS | đợi ~30s; nếu log pod có `Temporary failure in name resolution` ⇒ `kubectl --context kind-agentos -n kube-system rollout restart ds/kindnet` |
| `/api/chat` trả 404 | đang chạy image cũ | `./scripts/deploy-fast.sh api worker` rồi thử lại |
| Hộp thư duyệt trống | đơn đã được duyệt ở lần chạy trước, hoặc đang xem bằng tài khoản người xin | tạo đơn mới (bước 2–5) và đăng nhập `finance.approver` |
| Muốn tự chạy lại toàn bộ bằng một lệnh | — | `bash scripts/golden2-leave.sh` (in PASS/FAIL từng bước, exit ≠ 0 nếu trượt) |
