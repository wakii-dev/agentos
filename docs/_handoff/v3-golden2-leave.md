# v3-golden2-leave — Execution Prompt (orchestrator)

> Plan: `docs/specs/v3-digital-workforce.html` (B duyệt) · SDD `docs/design/v3-digital-workforce-sdd.html` §9.3 (Golden 2), ch.3, ch.4, ch.7, ch.12.8
> Yêu cầu B 2026-10-16: *"làm end to end, từ cowork chat lên, dùng use case nghỉ phép"*
> Phạm vi spec: **R-17** (golden 2) · **T-16** (mcp.call + plan_hash + danh bạ quản lý) · **T-5** (client `rai-cowork`) · **T-8** (shell Cowork, phần tối thiểu) · **T-15** (cổng ý định — đã có, slice này chỉ *tiêu thụ*)
> Stages: **2** (Stage 1 = 4 agent song song · Stage 2 = `integ`) · Deliverables: **26** (G-01…G-26)
> Luật: `.kiro/steering/rules.md` + `docs/_handoff/v3-chang1-wave1-brief.md` (đọc CẢ HAI trước khi gõ lệnh đầu tiên)

---

## TASK

Chạy được **end-to-end** trên cluster kind `agentos`: nhân viên mở **RAI Cowork**, hỏi quy định nghỉ phép (KB trả lời có trích dẫn + chip), rồi nói *"log giúp nghỉ phép thứ 3 tuần sau"* → Cổng ý định route sang quy trình **Xin nghỉ phép** của nhân viên số HR → form typed → xác nhận bằng `plan_hash` → run: `mcp.call inside.leave_balance` (mock) → kiểm số dư → **nhờ quản lý duyệt** (approval barrier) → quản lý duyệt → `mcp.call ssc.ticket_create` (mock, idempotent) → thông báo kết quả về Cowork. Cộng nhánh âm tính `balance = 0`.

## WORKING DIR

`/Users/koi/Documents/workspaces/agentos` — nhánh làm việc hiện tại (`main`, HEAD có thay đổi chưa commit của Wave 1).
**Lệnh shell ĐẦU TIÊN của mọi agent:**
```bash
cd /Users/koi/Documents/workspaces/agentos && git remote get-url origin   # phải kết thúc aix-bo/agentos.git
```
Sai ⇒ **DỪNG**. Mọi đường dẫn file dùng **tuyệt đối** dưới `/Users/koi/Documents/workspaces/agentos/`.
TUYỆT ĐỐI KHÔNG chạm: repo `frt-aix-bo` · cluster `kind-ho-agentops`, `kind-frt-data` · `docs/architecture/**`.
**KHÔNG commit, KHÔNG push** (B test xác nhận rồi mới commit — theo lệ Wave 1).

## CONTEXT (≤5 dòng, đã verify trên code 2026-10-16)

- **Cổng ý định ĐÃ CÓ và đã wired**: `services/runtime/intent/**` (13 file) + `POST /intent/route`, `POST /intent/confirm` (đã vào `app.py` + `contracts/openapi/agentos-core.yaml`, gate tạm `kb.read`). `gateway_turn()` trả `GatewayOutcome` (S0–S5 + S7); **S6 dispatch là việc của caller** (`intent/dispatch.py::dispatch`, `start_run`).
- **MCP chưa có gì**: `mcp_servers` / `mcp_server_tools` / `tool_invocations` = **0 hit** trong `services/` · SDK `mcp` **chưa cài** (`pip index versions mcp` → 2.3.0; `httpx2 2.13.1` **đã** có trong `.venv`) · `tools/binding.py::invoke_tool` tồn tại nhưng **chưa handler nào**.
- **Duyệt đã có sẵn đường chuẩn**: step `type="approval"` trong `workflow.py:1413+` → activity `record_governed_approval_step` → `GET /approvals` + `POST /approvals/{id}/decide` (quorum + signal). **Không cần endpoint duyệt mới.**
- **Cowork là skeleton**: `apps/cowork/` có Tauri 2.12.4 + CSP chặt + `withGlobalTauri=false` + `deep-link` + 1 IPC read-only `device_status` (trả `not_implemented:T-8`). Client Keycloak `rai-cowork` **chưa tồn tại** trong realm `agentos`.
- **Cụm**: context `kind-agentos`, ns `agentos`/`agentos-infra`, ingress `https://agentos.test:8443` (`curl -sk --resolve agentos.test:8443:127.0.0.1`). Pod LLM **đang trỏ `llm-sim`** (perf-only, TD-0457) và **không có env tier `decision`** ⇒ **T1 OFF** (xem AD-6).

## QUYẾT ĐỊNH B đã chốt (bắt buộc phản ánh)

| # | Quyết định | Hệ quả trong plan |
|---|---|---|
| B-a | E2E **từ Cowork chat lên**, use case nghỉ phép | Bề mặt chính = `surface="cowork"`, không phải Portal |
| B-b | **Mock MCP có hợp đồng** (OQ-41: chưa có metadata SSO công ty) | `tools/mcp_mock/` + `infra/kind/mcp-mocks.yaml`; token user passthrough **đánh dấu unverified** |
| B-c | Cowork dùng **Bearer tới core qua ingress**, KHÔNG đi BFF cookie | §2.9 + AD-2 (lệch chữ ADR-0068 §6 ⇒ OQ-1) |
| B-d | `plan_hash` **ràng buộc** confirmation (B-P0-4) | §2.5: một câu `UPDATE` có điều kiện, chống TOCTOU |
| B-e | Chip/next_steps là **DỮ LIỆU**, không do LLM sinh | §2.3 card `next_steps` đọc từ `definition_json.next_steps` |
| B-f | Overlay duyệt là **cửa sổ native**, WebView không có IPC duyệt (B-P0-5) | §2.9 + G-23: `IPC_COMMANDS` không bao giờ có hàm approve |

## CONSTRAINTS

- **§0 Harness**: mọi deliverable phải map vào ≥1 trong 7 component (§1 bảng dưới). Độ tin cậy đến từ **grounding + validation deterministic + HITL**, KHÔNG từ "prompt tốt hơn".
- **§3.2/§3.3 no per-case**: `mcp.call` là **năng lực tổng quát**; "Xin nghỉ phép" chỉ được tồn tại dưới dạng **DỮ LIỆU** (`*.json` pack / fixture / seed). **CẤM** file/hàm production tên theo use case (`leave_request_*.py`, `build_leave_*`). Loader phải generic (`seed_worker_pack(store, pack)`).
- **§5**: PG-only · migration idempotent · artifact → MinIO · route decorator **KHÔNG** prefix `/api/` · E2E **qua ingress kind**, không `uvicorn`/`pytest`-only.
- **§6**: size budget (route ≤400, khác ≤500, test ≤800 LOC) · env qua config module · SQL parameterized · auth default DENY · không bare `except` · metric `agentos_*` cho mọi external call.
- **§13.1**: đọc module + nơi gọi + **1 ví dụ cùng loại** trước khi viết; dùng **canonical path**; **không bịa** symbol; **không vẽ vời** (không cờ/tham số/endpoint ngoài plan này).
- **Ranh giới file (brief Wave 1)**: KHÔNG sửa `services/api/app.py`, `permissions.py`, `contracts/**`, `services/runtime/migrations/**`, `services/runtime/worker_activities.py`, `services/runtime/ai/guard/__init__.py`, `services/tests/test_guard_surfaces.py`, `services/api/_app_bootstrap.py`, `services/ui-v2/src/lib/nav.ts`, router FE. Cần ⇒ ghi **INTEGRATION REQUESTS** trong handoff (kèm đoạn code/DDL chính xác); Stage `integ` áp.
- **KHÔNG commit trong stage.** Handoff ghi SỚM, cập nhật sau mỗi bước.
- Lệnh lâu bọc `perl -e 'alarm shift; exec @ARGV' <giây> <lệnh>`.

---

## 1. BẢN ĐỒ 17 BƯỚC GOLDEN 2 + BƯỚC COWORK → COMPONENT HARNESS → CODE HOME

Ký hiệu: **(có)** = đã tồn tại, grep-verified 2026-10-16 · **(mới)** = chưa có, slice này tạo · **(IR)** = file dùng chung, Stage `integ` áp.
Cột "SDD" = dòng tương ứng trong SDD §9.3 / §7.9 (số bước của SDD gộp nhóm; plan này tách thành 17 bước rời để mỗi bước có một bằng chứng).

| # | Bước | Component | Code home | SDD |
|---|---|---|---|---|
| **0** | **Fixture/seed**: FAQ nghỉ phép published · nhân viên số HR **"An Phép"** + quy trình **Xin nghỉ phép** v1.0.0 (`visibility='tenant'`, `status='published'`, có `next_steps`) · 2 MCP server mock (`inside`, `ssc`) + policy per-tool (inside read **L1**, ssc write **L3**) · danh bạ quản lý `finance.lead → finance.approver` | Context | `scripts/seed_kb_pack.py` (mới) · `services/runtime/knowledge/kb_pack.py` (mới) · `services/runtime/workforce_seed/` (mới) + `packs/hr-leave-request.json` (mới, DATA) · `services/runtime/tools/mcp_schema_ddl.py` (mới) | §9.3 b0 |
| **C1** | **Cowork đăng nhập**: PKCE loopback tới Keycloak client `rai-cowork` (public, S256); refresh/offline token **chỉ** trong keychain OS; access token in-memory ở host Rust, **không** vào WebView/localStorage | Security | `infra/keycloak/provision-rai-cowork.py` (mới) · `apps/cowork/src-tauri/src/auth.rs`, `keychain.rs` (mới) | ch.4.3, ADR-0059 §1/§5 |
| **C2** | **Màn chat Cowork** gọi `POST /api/chat` (Bearer) và đọc SSE AI-SDK; card lạ ⇒ bỏ qua, vẫn hiện text | Orchestration | `apps/cowork/src/{chat,api,cards}.ts` (mới) | ch.12.8 |
| **1** | Hỏi *"1 năm nghỉ phép bao nhiêu ngày?"* → một lượt vào cổng | Context | `services/api/routes_chat_gateway.py` (mới) → `intent.gateway_turn` **(có)** | §9.3 b1–4 |
| **2** | **S0 guard + redact** (guard thấy nguyên văn, LLM/audit chỉ thấy bản redact) | Security | `intent/gateway.py::_guard_and_redact` **(có)** · surface `cowork` phải vào `CONVERSATIONAL_SURFACES` **(IR-12)** | ch.3.5 S0 |
| **3** | **S1–S2** `allowed_labels` + kNN RBAC-trong-SQL ⇒ `kb:default` (roster local không có `departments=['hr']` ⇒ xem AD-4) | Context | `intent/context.py`, `intent/router.py` **(có)** | ch.3.5 S1–S2 |
| **4** | **Trả lời KB có trích dẫn**, giữ chữ tới khi verifier + `check_output` qua; phát `citation` + `next_steps` chip **"Xin nghỉ phép"** | Validation | `ai/kb_answer.py::run_kb_turn` **(có)** · `ai/chat_cards.py` (mới) | §9.3 b1–4 |
| **5** | *"log giúp nghỉ phép thứ 3 tuần sau"* → lượt 2 | Orchestration | `routes_chat_gateway.py` (mới) | §9.3 b5–7 |
| **6** | **S2/S3 quyết định**: margin < `intent.margin_clarify` ⇒ T1 chọn `workflow:wf_leave_request`; **T1 OFF ⇒ clarify** rồi user bấm chip (`chosen_label` ghim) — cả hai nhánh đều phải xanh | Validation + Governance | `intent/router.py`, `intent/decision.py` **(có)** | ch.3.5 S3, ch.3.11 #2 |
| **7** | **S4 JobPlan + form typed `leave_request`**: `start_date` tính **bằng code** theo `tenant_timezone`, `days=1`, `plan_hash = sha256(kind,target,canonical_json(params))` | Validation | `intent/plan.py` **(có)** · card `form` ở `ai/chat_cards.py` (mới) | ch.3.5 S4 |
| **8** | **S5 gate + xác nhận**: `effects=write`, L3 ⇒ `gate="ask"` ⇒ card `confirm`; `POST /api/chat` `kind=confirm` kiểm `plan_hash` khớp, **tiêu một lần** (TOCTOU-safe) rồi `start_run` | Governance | `intent/gate.py` **(có)** · `ai/chat_confirm.py` (mới) · `intent/dispatch.py::start_run` **(có)** | ch.3.5 S5/S6, ch.7.3 b3 |
| **9** | **Run bước 1**: `activity mcp_call` → `inside.leave_balance` (L1, `token_strategy="user"`) qua `http_gateway.fetch` (SSRF pin, cap) → mock Inside nhận **1** lời gọi | Tool | `services/runtime/activities/mcp_call.py` (mới) · `tools/mcp_client_hub.py` (mới) · `tools/http_gateway.py` **(có)** · `session_vault.py` **(có)** | §7.9 b8 |
| **10** | **Kiểm định output**: `jsonschema.validate(result, output_schema)` → redact → blackboard `${steps.*.output}`; ghi `tool_invocations` | Validation + AgentOps | `activities/mcp_call.py` (mới) · `ai/redactor.py` **(có)** | §7.9 b8' |
| **11** | **Quy tắc số dư** (deterministic, không LLM): `balance_days >= days` ⇒ tiếp; **âm tính `balance=0`** ⇒ run `degraded`, **0** lời gọi SSC, lý do về Cowork | Validation | step `evaluator` trong pack `hr-leave-request.json` (DATA) · `workflow.py` frontier **(có)** | §9.3 b9 + b9 âm tính |
| **12** | **Nhờ quản lý duyệt**: step `approval` (barrier, ancestor của bước 14) → `record_governed_approval_step` → `approvals` row (`approver_role="finance.approver"`, `payload_json.manager` = `ManagerRef`) + run `awaiting_approval`; Cowork hiện card `approval` | Governance | `workflow.py:1413+` **(có)** · `directory/manager_lookup.py` (mới) | §7.9 b10 |
| **13** | **Quản lý duyệt**: `GET /api/approvals?status=pending` → `POST /api/approvals/{id}/decide {"status":"approved"}` → signal `approve` → `wait_condition` thoát | Governance | `routes_approvals.py` **(có)** · inbox Cowork `apps/cowork/src/inbox.ts` (mới) | §7.9 b10 |
| **14** | **`mcp.call ssc.ticket_create`** (L3): `Idempotency-Key = sha256(run_id, step_id)`; UPSERT `tool_invocations` **TRƯỚC** khi gọi ⇒ Temporal retry / bấm 2 lần = **1 ticket** | Tool + AgentOps | `activities/mcp_call.py` (mới) | §7.9 b11 |
| **15** | **Thẻ ticket**: artifact JSON `#SSC-…` + run `succeeded`; card `run_status{phase:"succeeded"}` | Orchestration | `activities/mcp_call.py` (mới) · `routes_streams.py` `/runs/{id}/events` **(có)** | §9.3 b12 |
| **16** | **next_steps từ dữ liệu**: chip sinh từ `definition_json.next_steps` của version đã ghim (**không** LLM) | Context | `ai/chat_cards.py` (mới) đọc `workflow_versions.definition` **(có)** | §9.3 b13–15 |
| **17** | **Thông báo người xin trong Cowork** + **audit đủ 17 bước**: `audit_events`/`tool_invocations` có payload **đã redact**; **0 PII** trong log pod (scan) | AgentOps | `ai/chat_stream.py` (mới) · `ai/audit.py` **(có)** | §9.3 Audit |

**Ghi chú lệch có chủ đích (không che):** SDD §9.3 b13–15 là chip *"Gửi link cho sếp duyệt?"* → `fptchat.send`. B 2026-10-16 mô tả bước cuối là **"thông báo người xin kết quả trong Cowork"**. Plan này lấy **bản của B** làm bước 17 và đẩy `fptchat.send` + biên MCP **vào** (`/mcp` `tools/call` + RFC 9728) sang slice sau của T-16 — lý do: §13.1.6 phạm vi tối thiểu, và 17 bước của B đã đóng đủ R-17 (xem AD-1, OQ-3).

---

## 2. HỢP ĐỒNG BIÊN — CHỐT CỨNG (đọc CẢ HAI PHÍA trước khi đổi bất kỳ phía nào, §8.5)

> Mọi shape dưới đây là **hợp đồng**: agent nào đổi một field phải đổi **cả hai phía + test cả hai phía trong CÙNG task**, và ghi vào handoff. Field không có ở đây ⇒ **không được thêm** (§13.1.6).

### 2.1 `POST /chat` — một cửa duy nhất cho mọi lượt Cowork

**Path**: decorator `@router.post("/chat")` (**KHÔNG** `/api/`, không tiền tố version) ⇒ ngoài là `https://agentos.test:8443/api/chat` (ingress strip `/api`, §5.6).
**Auth**: `Authorization: Bearer <access_token Keycloak>`; `require_permission("intent.route")`. **Thêm**: khi `message.kind=="confirm"` và plan là `run_workflow`/`run_skill` ⇒ route PHẢI kiểm **thêm** `runs.trigger` (cùng khoá với cửa chuẩn `POST /runs`) — nếu không, chat thành đường thứ hai khởi động run bỏ qua RBAC (**lỗ hổng, không chấp nhận**).
**Headers**: `Idempotency-Key: <≤128 ký tự>` **bắt buộc** khi `kind=="confirm"`.

```jsonc
// Request body — discriminated union theo message.kind, extra="forbid"
{
  "surface": "cowork",                     // ∈ INTENT_SURFACES; "cowork" | "fptchat" | "a2a" | "kb_chat" | "teams_chat"
  "conversation_id": "conv_8f21ac9b",      // do client sinh, ≤64 ASCII; dùng để nối ngữ cảnh
  "turn_id": null,                         // null ⇒ server sinh "turn_<hex12>"
  "message": { "kind": "text", "text": "1 năm nghỉ phép bao nhiêu ngày?" }
}
// kind="chip"    → { "kind":"chip",    "of_turn":"turn_a91c3f", "chip_id":"leave_request" }
// kind="form"    → { "kind":"form",    "of_turn":"turn_a91c3f", "form_id":"leave_request",
//                    "values": { "start_date":"2026-10-20", "days":1, "reason":"việc gia đình" } }
// kind="confirm" → { "kind":"confirm", "of_turn":"turn_a91c3f",
//                    "plan_hash":"sha256:7b9c…", "decision":"approve" }   // decision ∈ approve|cancel
```

**Ánh xạ sang cổng ý định (KHÔNG mở đường thứ hai):**

| `message.kind` | Gọi gì | Ghi chú |
|---|---|---|
| `text` | `gateway_turn(conn, principal=p, surface=…, text=…, tenant_id=…, turn_id=…)` | nguyên văn, không tiền xử lý |
| `chip` | `gateway_turn(..., text=<label title>, chosen_label=<label của chip>)` | chip_id → label tra từ `next_steps` của lượt trước (dữ liệu), **không** đoán |
| `form` | `gateway_turn(..., chosen_label=<label lượt gốc>, inputs=values)` | `inputs` đi vào S4 `compile_plan` |
| `confirm` | **không** gọi lại gateway: tiêu confirmation (§2.5) rồi `dispatch.start_run` | `gate` đã có từ lượt trước |

**Mã lỗi (TRƯỚC frame đầu tiên — `application/problem+json`, không bao giờ nuốt vào SSE):**
`401` thiếu/sai bearer · `403` thiếu permission · `404` `of_turn` không thuộc principal/tenant · `409` `plan_hash` đã tiêu (`type: …/confirmation-consumed`) · `409` `plan_hash` lệch (`…/plan-hash-mismatch`) · `422` surface lạ / body sai / `values` không đạt schema · `429` quota.
Lỗi **sau** khi stream mở ⇒ frame `{"type":"error","errorText":"…"}` rồi `finish` (không đóng im lặng).

### 2.2 SSE wire = **AI SDK UI message stream** (verified Context7 2026-10-16)

```
HTTP/1.1 200
Content-Type: text/event-stream
x-vercel-ai-ui-message-stream: v1
Cache-Control: no-store
X-Accel-Buffering: no
```
Frame = `id: <seq>\ndata: <json>\n\n`; kết thúc bằng `data: [DONE]`. Grammar một lượt:

```
id: 1  data: {"type":"start","messageId":"msg_01J9ZR0C"}
id: 2  data: {"type":"data-chat_card","id":"c1","data":{"card":"thinking","text":"Đang tra quy định…"}}
id: 3  data: {"type":"text-start","id":"t1"}
id: 4  data: {"type":"text-delta","id":"t1","delta":"Theo Quy chế nghỉ phép 2026, "}
id: 5  data: {"type":"text-delta","id":"t1","delta":"anh chị có 12 ngày phép năm."}
id: 6  data: {"type":"text-end","id":"t1"}
id: 7  data: {"type":"data-chat_card","id":"c2","data":{"card":"citation","doc_id":"kb_7f1","title":"Quy chế nghỉ phép 2026","section":"Điều 4"}}
id: 8  data: {"type":"data-chat_card","id":"c3","data":{"card":"next_steps","options":[{"id":"leave_request","label":"Xin nghỉ phép","kind":"chip"}]}}
id: 9  data: {"type":"finish","finishReason":"stop"}
       data: [DONE]
```

**Bất biến:** (1) `text-delta` chỉ phát **sau** verifier + `guard.check_output` (giữ chữ, §4.6) — verifier bác ⇒ **không** có text-delta nào, chỉ card `held`; (2) mọi thứ không phải văn xuôi đi trong `data-chat_card`, **không bao giờ** nhét JSON vào `text-delta`; (3) client không hiểu `card` ⇒ **bỏ qua thẻ đó**, vẫn render text (test bắt buộc ở `apps/cowork`).

### 2.3 `chat_card` — union ĐÓNG (`additionalProperties: false`, 9 loại)

Nguồn hợp đồng: `services/runtime/ai/chat_card_schema.py` (mới, **một nguồn text**, khuôn `intent/schema_ddl.py`) → **IR**: Stage `integ` sinh `contracts/schemas/chat_card.schema.json` + codegen.

```jsonc
{ "card":"thinking",   "text":"Đang tra quy định…" }

{ "card":"citation",   "doc_id":"kb_7f1", "title":"Quy chế nghỉ phép 2026",
  "section":"Điều 4", "url":null }

{ "card":"clarify",    "turn_id":"turn_…", "reason":"low_confidence",   // ∈ ambiguous|low_confidence|missing_params|tier_unavailable
  "question":"Anh chị muốn làm việc nào ạ?", "allow_free_text":true,
  "options":[{"label":"workflow:wf_leave_request","title":"Xin nghỉ phép","p":0.52},
             {"label":"kb:default","title":"Hỏi đáp quy trình/quy định","p":0.48}] }

{ "card":"next_steps", "options":[{"id":"leave_request","label":"Xin nghỉ phép","kind":"chip"}] }  // kind ∈ chip|link

{ "card":"form",       "form_id":"leave_request", "turn_id":"turn_…", "plan_hash":"sha256:7b9c…",
  "title":"Xin nghỉ phép", "submit_label":"Tiếp tục",
  "fields":[ /* §2.4 */ ], "advanced":[ /* §2.4 */ ] }

{ "card":"confirm",    "turn_id":"turn_…", "plan_hash":"sha256:7b9c…",
  "title":"Xác nhận tạo đơn nghỉ phép", "effects":"write", "delegation_level":"L3",
  "rows":[{"label":"Ngày bắt đầu","value":"20/10/2026"},
          {"label":"Số ngày","value":"1"},
          {"label":"Người duyệt","value":"finance.approver (nguồn: user_override)"}],
  "confirm_label":"Tạo đơn", "cancel_label":"Thôi" }

{ "card":"run_status", "run_id":"run_…", "workflow_id":"wf_leave_request",
  "phase":"running",                    // = runs.status NGUYÊN VĂN: pending|running|awaiting_approval|degraded|succeeded|failed|cancelled
  "step_index":2, "steps_total":4, "step_id":"check_balance",
  "status_text":"Đang kiểm số dư phép…",
  "degraded_reason":null,               // ≠ null CHỈ khi phase="degraded"
  "artifacts":[] }

{ "card":"approval",   "approval_id":"appr_…", "run_id":"run_…",
  "state":"pending",                    // ∈ pending|approved|rejected
  "approver_role":"finance.approver", "approver_display":"Nguyễn Văn A",
  "manager_source":"user_override",     // ∈ keycloak|hrm|user_override  (audit: "sếp" đến từ đâu)
  "requested_at":"2026-10-16T10:30:00Z", "decided_by":null, "decided_at":null, "comment":null }

{ "card":"held",       "reason":"verify_failed", "text":"Em giữ lại câu trả lời vì chưa chứng minh được bằng tài liệu." }
```

**Lệch SDD 12.8 (ghi rõ):** 12.8 liệt kê `run_progress` + `run_result` (2 thẻ) và không có `form`/`confirm`/`approval`. Plan này gộp 2 thẻ run thành **một** `run_status{phase}` (Cowork render **một** thẻ sống) và thêm 3 thẻ của luồng ghi. `answer_meta` **không** làm trong slice này. ⇒ **AD-5 + OQ-4** (đồng bộ lại khi tầng Serving T-47+ landing).

### 2.4 Form typed `leave_request` (DỮ LIỆU, sinh từ `definition_json.inputs`)

```jsonc
"fields": [
  { "name":"start_date", "type":"date",    "label":"Ngày bắt đầu", "required":true,
    "value":"2026-10-20", "source":"derived",
    "note":"\"thứ 3 tuần sau\" tính bằng CODE theo tenant_timezone Asia/Ho_Chi_Minh" },
  { "name":"days",       "type":"integer", "label":"Số ngày",     "required":true,
    "value":1, "min":1, "max":30 },
  { "name":"reason",     "type":"text",    "label":"Lý do",       "required":false,
    "value":"", "max_length":500 }
],
"advanced": [
  { "name":"leave_type", "type":"enum",    "label":"Loại phép",   "required":true,
    "values":["annual","sick","unpaid"], "value":"annual" }
]
```
- `required` ⇔ `definition_json.inputs[].required`; thiếu ⇒ `plan.missing` ≠ [] ⇒ `clarify(missing_params)`, **không** dispatch.
- `source:"derived"` = do code suy ra (ngày/giờ/số). LLM **chỉ** được điền field tự do; ngày/số **luôn** tính bằng code (`intent/plan.py`).
- Field kỹ thuật (`leave_type`) ở `advanced` — friendly-first (§3.5).

### 2.5 Xác nhận bằng `plan_hash` (B-P0-4) — một câu UPDATE, chống TOCTOU

- `plan_hash = sha256(kind, target, canonical_json(params))` — đã có ở `intent/plan.py::plan_hash` **(có)**. S7 ghi vào `intent_event.plan_hash` **(có)**.
- Khi gate `ask`: tạo **1 dòng** `human_tasks` (bảng **đã có**, KHÔNG DDL mới):
  `task_type="chat_confirm"`, `title="Xác nhận: <plan.target>"`, `tenant_id`, `worker_id = workflows.worker_id của target` (giải IR-9 của Wave 1: lượt chat **có** nhân viên số — chính chủ sở hữu quy trình), `workflow_id = ref_of(target)`, `input_fields=[{"plan_hash":…,"turn_id":…,"kind":…,"target":…,"params":{…}}]`, `timeout_seconds=900` (TTL ≤ 15 phút theo ch.7.3).
- Tiêu confirmation = **một câu** (0 dòng ⇒ từ chối, không "kiểm rồi dùng"):
```sql
UPDATE human_tasks
   SET status = 'completed', completed_at = NOW(), completed_by = %(sub)s
 WHERE id = %(task_id)s
   AND status = 'pending'
   AND expires_at > NOW()
   AND tenant_id = %(tenant)s
   AND input_fields @> %(plan_hash_json)s::jsonb
RETURNING id
```
- Test đỏ-khi-gỡ: (a) `plan_hash` lệch ⇒ 409 + **0** run được tạo; (b) hai request song song cùng `plan_hash` ⇒ đúng **1** thắng; (c) hết TTL ⇒ 409; (d) principal khác ⇒ 404.

### 2.6 Theo dõi ca làm (run status stream)

- Nguồn sự thật = SSE **đã có**: `GET /api/runs/{run_id}/events` (`routes_streams.py`, permission `sse.run`, `Last-Event-ID` hỗ trợ).
- Hợp đồng cho Cowork: **cùng một lượt `POST /chat`** (kind=confirm) tiếp tục phát `data-chat_card{card:"run_status"}` bằng cách **relay** từ bus run (không mở client SSE thứ hai trong Cowork), cho tới `phase ∈ {succeeded, failed, cancelled, degraded}` hoặc `awaiting_approval`.
- Khi `awaiting_approval` ⇒ phát card `approval{state:"pending"}` rồi **kết thúc lượt** (`finish`). Cowork nối lại bằng `GET /api/runs/{id}/events` + `Last-Event-ID` (đường đã có) ⇒ **không** giữ HTTP mở hàng giờ chờ sếp.

### 2.7 Duyệt của quản lý — **dùng đúng endpoint đã có, KHÔNG endpoint mới**

| Việc | Endpoint (đã có) | Permission | Shape |
|---|---|---|---|
| Danh sách chờ | `GET /api/approvals?status=pending` | `current_principal` + tenant gate | `[{approval_id, run_id, step_id, approver_role, status, payload_json, created_at}]` |
| Duyệt / từ chối | `POST /api/approvals/{approval_id}/decide` | **`approvals.decide`** = `("finance.approver","platform.admin")` | body `{"status":"approved"\|"rejected","comment":null}` → `{approval_id,status,…}`; đã terminal ⇒ **re-deliver signal** idempotent (không 409) |
| Stream | `GET /api/approvals/stream` | `sse.approvals` | SSE |

- Routing tới "quản lý" = cột **`approvals.approver_role`** (đã có) = `"finance.approver"`; **danh tính người** nằm ở `payload_json.manager` (`ManagerRef`) để hiện + audit. **KHÔNG thêm cột assignee** (DDL = IR, ngoài phạm vi; §13.1.6).
- `ManagerRef` (`directory/manager_lookup.py`, mới): `{"username":"finance.approver","email":"…","display_name":"…","source":"keycloak|hrm|user_override","resolved_at":"<iso>"}`. Thứ tự resolve: claim `manager` → MCP `hrm.manager_of` → bảng `user_manager_override` → **`None` ⇒ form hỏi lại, KHÔNG đoán, KHÔNG gửi**. Khác tenant ⇒ từ chối.

### 2.8 `activity mcp_call` ↔ mock MCP

**Step trong `definition_json` (DỮ LIỆU trong pack):** `type` phải là một trong `EXECUTABLE_STEP_TYPES` = `{ai_generated, governance_gate, approval, noop, activity}` (`specs/step_vocab.py`) ⇒ `mcp.call` là **`type:"activity"` + `activity:"mcp_call"`**, KHÔNG phải một step type mới.

```jsonc
{ "id":"check_balance", "type":"activity", "activity":"mcp_call", "depends_on":[],
  "title":"Kiểm số dư phép",
  "inputs":{
    "run_id":"${run_id}", "step_id":"check_balance",
    "server":"inside",                  // khoá trong mcp_servers — KHÔNG phải URL
    "tool":"leave_balance",
    "arguments":{"employee_id":"${initiator}"},
    "token_strategy":"user",            // user | client_credentials
    "idempotency":"run_step",           // run_step (mặc định) | none (chỉ tool đọc)
    "timeout_s":30,
    "output_schema":{"type":"object","required":["balance_days"],
      "properties":{"balance_days":{"type":"integer","minimum":0},
                    "as_of":{"type":"string","format":"date"}}}},
  "outputs":["balance_days"] }
```

**Activity (Python):** `async def mcp_call(payload: dict) -> dict` — khuôn `activities/api_fetch.py`.
Trả: `{"ok":true,"output":{…},"idempotency_key":"sha256:…","server":"inside","tool":"leave_balance","latency_ms":41}`.
Lỗi: raise `McpCallError(message_vi, reason=…)` với `reason ∈ {policy, schema, http, ssrf, timeout, auth, not_permitted}` ⇒ step **failed resolvable** (không nuốt).

**Thứ tự bắt buộc trong activity (5 bước ADR-0053, fail-closed từng bước):**
1. resolve server+tool từ `mcp_servers`/`mcp_server_tools` (`enabled`), policy = **giao** allow-list; thiếu ⇒ `not_permitted`.
2. `jsonschema.validate(arguments, input_schema snapshot)`.
3. L hiệu dụng = `max(L tool, L archetype action = L3)`; **L ≥ L3 ⇒ validator định nghĩa phải có `approval` là ancestor** (fail-loud lúc activate, không lúc chạy).
4. **UPSERT `tool_invocations` TRƯỚC khi gọi** (`idempotency_key` PK); đã `succeeded` ⇒ trả kết quả cũ, **0** lời gọi ra ngoài.
5. gọi qua `tools/http_gateway.fetch(client, method, url, cap=…, policy=HttpFetchPolicy(trusted_hosts={…}))` — **đường HTTP ra ngoài DUY NHẤT** · validate `output_schema` · `Redactor.redact` · ghi `finished_at`+`response_redacted` · metric `agentos_mcp_call_seconds{server,tool}` + `agentos_mcp_call_errors_total{server,tool,reason}`.

**Hợp đồng tool mock (đồng thời là fixture contract test — `list_tools` của mock phải deep-equal snapshot `mcp_server_tools.input_schema/output_schema`):**

```jsonc
// inside.leave_balance — ĐỌC, L1
{ "name":"leave_balance",
  "input_schema":{"type":"object","required":["employee_id"],
    "properties":{"employee_id":{"type":"string"}}},
  "output_schema":{"type":"object","required":["balance_days"],
    "properties":{"balance_days":{"type":"integer"},"as_of":{"type":"string","format":"date"}}},
  "fixture":{"finance.lead":{"balance_days":7,"as_of":"2026-10-16"},
             "__negative__":{"balance_days":0,"as_of":"2026-10-16"}} }

// ssc.ticket_create — GHI, L3, idempotent theo header Idempotency-Key
{ "name":"ticket_create",
  "input_schema":{"type":"object","required":["type","start_date","days","requester"],
    "properties":{"type":{"enum":["annual","sick","unpaid"]},
                  "start_date":{"type":"string","format":"date"},
                  "days":{"type":"integer","minimum":1,"maximum":30},
                  "requester":{"type":"string"},"reason":{"type":"string"}}},
  "output_schema":{"type":"object","required":["ticket_id","status","url"],
    "properties":{"ticket_id":{"type":"string"},
                  "status":{"enum":["pending_approval","approved","rejected"]},
                  "url":{"type":"string","format":"uri"}}},
  "fixture":{"ticket_id":"SSC-123","status":"pending_approval",
             "url":"http://mcp-mock-ssc.agentos.svc.cluster.local/tickets/SSC-123"} }
```
Mock PHẢI: đếm số lời gọi per tool (`GET /__stats`), tôn trọng `Idempotency-Key` (cùng key ⇒ **cùng** `ticket_id`, counter **+0**), và `POST /__fixture {"inside.leave_balance":"__negative__"}` để bật nhánh âm tính.

### 2.9 Cowork auth — Bearer tới core, **không** cookie BFF

**Keycloak client `rai-cowork`** (realm `agentos`, T-5):
```jsonc
{ "clientId":"rai-cowork", "publicClient":true, "protocol":"openid-connect",
  "standardFlowEnabled":true, "directAccessGrantsEnabled":false,   // public client KHÔNG password grant
  "serviceAccountsEnabled":false, "implicitFlowEnabled":false,
  "attributes":{"pkce.code.challenge.method":"S256",
                "oauth2.device.authorization.grant.enabled":"true"},
  "redirectUris":["http://127.0.0.1:*/callback","rai-cowork://callback"],
  "webOrigins":[],                                                  // không CORS: không có trang web nào gọi
  "defaultClientScopes":["openid","profile","email","roles"],
  "optionalClientScopes":["offline_access"] }
```
**Luồng**: host Rust mở **trình duyệt hệ thống** (`tauri-plugin-opener`) tới `authorization_endpoint` với `code_challenge=S256` + `redirect_uri=http://127.0.0.1:<port ngẫu nhiên>/callback`; nghe loopback **chỉ trên 127.0.0.1**, kiểm `state` + đóng listener ngay sau 1 request; đổi code → token; **refresh/offline token vào keychain OS**, access token **in-memory ở host**. WebView **không bao giờ** thấy token (CSP `connect-src ipc:` đã chặn; `withGlobalTauri=false`).
**Gọi core**: host Rust gắn `Authorization: Bearer` rồi gọi `https://agentos.test:8443/api/...`. WebView gọi host qua IPC (`chat_send`, `approvals_list`, `approvals_decide` — **không** có command nào tên `approve_task` nhận quyết định từ WebView; duyệt L3+ chỉ qua **cửa sổ native** `approval`, B-P0-5).
**Vì sao KHÔNG qua BFF cookie**: ADR-0068 §1/§3 (cookie `__Host-` + CSRF) là cơ chế cho **trình duyệt cùng origin**; Cowork không phải trình duyệt cùng origin và đã giữ token trong keychain OS (ADR-0059 §1). ADR-0068 §6 nói rõ native dùng **bearer, không cookie**. Phần lệch: §6 viết native gọi *endpoint ghép của BFF*; slice này gọi **thẳng core** vì (a) B chỉ thị, (b) `/chat`, `/approvals`, `/runs/{id}/events` là endpoint core, **không** có endpoint ghép BFF nào cho chúng, (c) ADR-0068 §5 "core là nơi DUY NHẤT kiểm RBAC/tenant" vẫn giữ nguyên — thêm một hop BFF không mua thêm bảo đảm nào cho client đã có bearer. ⇒ **AD-2 + OQ-1** (đề nghị B thêm dòng "Cập nhật quyết định" vào ADR-0068).

### 2.10 Bảng hợp đồng ↔ 2 phía ↔ test (reviewer dùng bảng này ở §8.5)

| Hợp đồng | Phía A | Phía B | Test 2 phía |
|---|---|---|---|
| `POST /chat` body | `apps/cowork/src/api.ts` | `services/api/routes_chat_gateway.py` | `test_chat_gateway_routes.py` + `apps/cowork/src/api.test.ts` |
| SSE frame + card union | `apps/cowork/src/cards.ts` | `ai/chat_stream.py` + `ai/chat_card_schema.py` | `test_chat_stream_frames.py` (validate mọi frame theo schema) + `cards.test.ts` (card lạ ⇒ bỏ qua) |
| form `leave_request` | card `form` | `definition_json.inputs` trong pack | `test_workforce_seed_pack.py` (inputs ⇄ fields round-trip) |
| `plan_hash` | card `confirm`/`form` | `intent/plan.py::plan_hash` + `ai/chat_confirm.py` | `test_chat_confirm_toctou.py` |
| approval | `apps/cowork/src/inbox.ts` | `routes_approvals.py` + step `approval` | `test_golden2_approval_flow.py` (Stage integ) |
| `mcp_call` ⇄ mock | `activities/mcp_call.py` | `tools/mcp_mock/server.py` | `test_mcp_mock_contract.py` (deep-equal `list_tools` ⇄ snapshot DB) |
| `tool_invocations` idempotency | activity | DDL `mcp_schema_ddl.py` | `test_mcp_call_activity.py` (2 lần gọi = 1 lời gọi ra ngoài) |

---

## 3. STAGES (DAG)

```
Stage 1 (SONG SONG — 4 agent, 0 file trùng nhau)
┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐
│   mcp    │  │ kb-seed  │  │   chat   │  │  cowork  │
│  (T-16)  │  │ (KB+ví dụ)│  │ (endpoint)│  │(T-5,T-8)│
└────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘
     └─────────────┴─────┬───────┴─────────────┘
                   Stage 2 · integ  (áp IR → deploy kind → golden2-leave.sh → Playwright → Tauri build → review → scan)
```

**Điều kiện song song đã kiểm**: 4 danh sách FILES TO WRITE dưới đây **không giao nhau** (orchestrator phải `sort -u` lại và xác nhận trước khi phát stage). Mọi file dùng chung ⇒ **INTEGRATION REQUESTS**, không ai tự sửa.

**Hợp đồng chung mà cả 4 agent phải tuân** = §2 ở trên. Agent nào thấy §2 sai với code thật ⇒ **DỪNG, ghi vào handoff, báo orchestrator** (không tự đổi hợp đồng một phía).

---

### Stage 1 · Agent `mcp` — T-16: `mcp.call` + client hub + policy-as-data + mock + seed quy trình

**TASK**: dựng năng lực **gọi hệ thống công ty qua MCP** ở tầng generic (Tool + Governance + AgentOps), cộng một **pack dữ liệu** cho nhân viên số HR "An Phép" + quy trình "Xin nghỉ phép".

**FILES TO READ trước khi viết (§13.1.2)**: `services/runtime/activities/api_fetch.py` (khuôn activity + `ApiFetchError`) · `services/runtime/tools/{registry.py,binding.py,http_gateway.py,tool_catalog_store.py}` · `services/runtime/ai/guard/policy_store.py` (khuôn policy-as-data) · `services/runtime/intent/schema_ddl.py` (khuôn DDL một nguồn) · `services/runtime/migrations/human_tasks.py` (khuôn migration) · `services/runtime/workflow.py:1405-1470` (step `approval`) · `services/runtime/specs/step_vocab.py` · `services/runtime/ai/activity_graph.py` · `services/runtime/ai/builtin_usecase_teams.py::seed_usecase_teams` (khuôn seeder boot) · `templates/bank.reconciliation.v1.json` + `templates/_schema/workflow-dsl.v1.json` (khuôn DSL — **lưu ý** activity `load_bank_statement` của file này **không tồn tại**, nên đừng copy mù) · `infra/kind/llm-sim.yaml` + `tools/llm_sim/` (khuôn mock in-cluster) · `services/runtime/session_vault.py`.

**CONTEXT7 bắt buộc**: `mcp` (verified 2026-10-16: **2.3.0** là bản mới nhất; `httpx2 2.13.1` đã có trong `.venv`, `httpx 0.28.1` cùng tồn tại). ⚠️ **Sửa sự thật so với SDD 7.3**: API v2 **không** có `from mcp.server import MCPServer`; lowlevel v2 là `from mcp.server import Server, ServerRequestContext` với `on_list_tools=` / `on_call_tool=` nhận `(ctx, params)` và trả `ListToolsResult` / `CallToolResult`, `Tool(name=…, description=…, input_schema={…})` (snake_case), app ASGI qua `server.streamable_http_app()`, và **SDK v2 đã BỎ** validate jsonschema tự động ⇒ **ta phải tự `jsonschema.validate`**. Agent PHẢI `pip install` vào `.venv` rồi `python -c "from mcp.server import Server"` và **dán output thật** vào handoff; lệch ⇒ ghi lại đúng sự thật, không viết theo SDD.

**DELIVERABLES**

| ID | Deliverable | Ghi chú |
|---|---|---|
| G-01 | DDL một nguồn: `mcp_servers`, `mcp_server_tools`, `tool_invocations`, `user_manager_override` | idempotent, `TIMESTAMPTZ`, `JSONB`, CHECK tường minh, soft-delete bằng `enabled`; **IR** cho migration |
| G-02 | `mcp_client_hub`: resolve server/tool, token strategy (`user` qua `session_vault`, `client_credentials`), gọi **qua `http_gateway.fetch`** | `trusted_hosts` = host mock/Kong nội bộ; cap bytes; **không** client HTTP thứ hai |
| G-03 | Policy per-tool **dạng DATA**: resolve tenant-override → platform-default, cache theo `updated_at`; allow-list hiệu dụng = **giao** 2 lớp | khuôn `guard/policy_store.py` |
| G-04 | `activities/mcp_call.py`: 5 bước §2.8, idempotency UPSERT-trước-gọi, validate `output_schema`, redact, metric | `McpCallError(reason=…)` |
| G-05 | `directory/manager_lookup.py::resolve_manager` 3 nguồn + `None` ⇒ hỏi lại | `ManagerRef` §2.7 |
| G-06 | Mock MCP service (Inside/SSC) bằng **chính SDK `mcp`** lowlevel + fixture JSON + `/__stats` + `/__fixture` | `tools/mcp_mock/` |
| G-07 | Manifest k8s mock (ClusterIP **only**, không ingress, `readOnlyRootFilesystem`, `runAsNonRoot`) | khuôn `llm-sim.yaml`, namespace `agentos` |
| G-08 | Loader seed **generic** `seed_worker_pack(store, pack)` + pack DATA `hr-leave-request.json` (nhân viên số "An Phép" · quy trình 4 step: `mcp_call` → `evaluator` → `approval` → `mcp_call` · `inputs` ⇄ form §2.4 · `next_steps` · `visibility='tenant'`, `status='published'`, version `1.0.0`) | tên use case **chỉ** trong tên file dữ liệu (§3.2) |
| G-09 | `scripts/seed_worker_pack.py` (CLI, idempotent, `--pack`, `--tenant`, `--dry-run`) | khuôn `scripts/seed_db.py` |
| G-10 | Test: hub · activity (idempotency, schema, SSRF) · policy · manager · pack ⇄ form · mock contract deep-equal | mỗi nhóm có test **đỏ-khi-gỡ** |

**FILES TO WRITE** (không trùng agent khác)
```
services/runtime/tools/mcp_schema_ddl.py                 (mới)
services/runtime/tools/mcp_client_hub.py                 (mới)
services/runtime/tools/mcp_policy.py                     (mới)
services/runtime/activities/mcp_call.py                  (mới)
services/runtime/directory/__init__.py                   (mới)
services/runtime/directory/manager_lookup.py             (mới)
services/runtime/workforce_seed/__init__.py              (mới)
services/runtime/workforce_seed/loader.py                (mới)
services/runtime/workforce_seed/packs/hr-leave-request.json (mới — DATA)
scripts/seed_worker_pack.py                              (mới)
tools/mcp_mock/__init__.py                               (mới)
tools/mcp_mock/server.py                                 (mới)
tools/mcp_mock/Dockerfile                                (mới)
tools/mcp_mock/fixtures/{inside,ssc}.json                (mới)
infra/kind/mcp-mocks.yaml                                (mới)
services/tests/test_mcp_client_hub.py                    (mới)
services/tests/test_mcp_call_activity.py                 (mới)
services/tests/test_mcp_policy.py                        (mới)
services/tests/test_manager_lookup.py                    (mới)
services/tests/test_workforce_seed_pack.py               (mới)
services/tests/test_mcp_mock_contract.py                 (mới)
```
**INTEGRATION REQUESTS (ghi sẵn trong handoff, đoạn code chính xác):** migration `migrations/mcp_hub.py` + đăng ký trong `migrations/__init__.py` (chạy `mcp_schema_ddl.statements()`) · `worker_activities.py::all_activities` thêm `mcp_call` · `ai/activity_graph.py::ACTIVITY_BY_SKILL_TYPE` (nếu cần cho binding) · `_app_bootstrap.py::seed_registries` gọi `seed_worker_pack` · `tool_catalog_store._NAME_RE` nhận dot-namespace (`inside.leave_balance`) · `requirements.txt` `mcp>=2.3,<3` · `infra/docker/*.Dockerfile` nếu pack cần vào image · `permissions.py` nếu cần khoá mới (mặc định: **không** cần).

**EXIT GATE (lệnh, không phán đoán người)**
```bash
cd /Users/koi/Documents/workspaces/agentos
export AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL
perl -e 'alarm shift; exec @ARGV' 900 .venv/bin/python -m pytest \
  services/tests/test_mcp_client_hub.py services/tests/test_mcp_call_activity.py \
  services/tests/test_mcp_policy.py services/tests/test_manager_lookup.py \
  services/tests/test_workforce_seed_pack.py services/tests/test_mcp_mock_contract.py -x -ra -n 4
.venv/bin/python -c "from mcp.server import Server; print('mcp lowlevel OK')"
.venv/bin/python -m jsonschema -i services/runtime/workforce_seed/packs/hr-leave-request.json templates/_schema/workflow-dsl.v1.json || echo "CHECK: DSL schema diff — ghi vào handoff"
docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev . && kubectl --context kind-agentos apply --dry-run=client -f infra/kind/mcp-mocks.yaml
grep -rn "leave_request\|nghỉ phép" services/runtime/tools services/runtime/activities services/runtime/directory | grep -v packs/ | wc -l   # PHẢI = 0 (no per-case)
bash scripts/lint-guardrails.sh   # 0 BLOCK
```
**HANDOFF**: `docs/_handoff/v3-golden2-leave-stage-1-mcp-done.md`

---

### Stage 1 · Agent `kb-seed` — KB FAQ nghỉ phép + ví dụ ý định tối thiểu

**TASK**: để bước 1–4 trả lời được **"12 ngày"** có trích dẫn, và bước 5–6 có đủ mật độ ví dụ cho T0/T1 — **qua canonical path**, không INSERT tay.

**FILES TO READ**: `services/runtime/knowledge/{ingest.py,doc_ingest.py,faq_store.py,faq_publish.py,intent_seed.py}` · `services/api/routes_kb_admin.py` (`POST /kb/collections`, `POST /kb/documents`, `GET /kb/jobs/{id}`) · `services/api/routes_kb_faq.py` (`POST /kb/faq`, publish/retract) · `services/ui-v2/e2e/helpers/kb.ts` (cách e2e hiện tại tạo doc tổng hợp + `waitForFaqPublished`) · `services/runtime/intent/events.py::upsert_example` (**canonical writer** của `intent_example`, đã có `origin="seed"`) · `services/runtime/intent/router.py::embed` · `services/tests/fixtures/intent_golden/` (khuôn fixture).

⚠️ **Đừng dùng `knowledge/intent_seed.py`**: nó vẫn ghi bảng **v2** `kb_intent_example` (đã grep). Writer v3 là `intent/events.py::upsert_example`. Không mở đường thứ ba.

**DELIVERABLES**

| ID | Deliverable |
|---|---|
| G-11 | `knowledge/kb_pack.py`: loader **generic** `seed_kb_pack(conn/store, pack)` đi qua **ingest canonical** (collection → document → sections/chunks → audience → ready → FAQ publish), idempotent theo `content_hash` |
| G-12 | Pack DATA `hr-leave-2026.json`: **văn bản TỔNG HỢP** (không câu chữ HR thật, PII-clean), có đúng một câu chứa "12 ngày" + điều/khoản để trích dẫn |
| G-13 | `scripts/seed_kb_pack.py` CLI (`--pack`, `--tenant`, `--audience`, `--dry-run`) |
| G-14 | Ví dụ ý định tối thiểu: **≥8 paraphrase** cho `workflow:wf_leave_request` + **≥8** cho `kb:default` (nhánh hỏi quy định), `origin='seed'`, `source_ref='workflow:wf_leave_request'` / `'faq:hr-leave-2026'`, **tenant-wide** (`owner_sub=NULL`), xoá được bằng 1 câu `DELETE … WHERE source_ref=…` |
| G-15 | Test: pack idempotent (chạy 2 lần ⇒ 1 doc) · FAQ published tìm được bằng retrieval · ví dụ ⇒ kNN top-1 đúng nhãn cho 8/8 câu golden nhỏ · **đỏ-khi-gỡ**: bỏ pack ⇒ test đỏ |

**FILES TO WRITE**
```
services/runtime/knowledge/kb_pack.py                          (mới)
services/runtime/knowledge/packs/hr-leave-2026.json            (mới — DATA tổng hợp)
scripts/seed_kb_pack.py                                        (mới)
services/tests/fixtures/golden2_leave/intent_examples.json     (mới — DATA)
services/tests/fixtures/golden2_leave/kb_expectations.json     (mới — câu hỏi ⇄ chuỗi phải có)
services/tests/test_kb_pack_seed.py                            (mới)
services/tests/test_intent_examples_seed.py                    (mới)
```
**INTEGRATION REQUESTS**: `_app_bootstrap.py` gọi `seed_kb_pack` khi `AGENTOS_SEED_DEMO_PACKS=1` (mặc định **tắt** ở prod) · `infra/docker/api.Dockerfile` nếu `packs/` chưa nằm trong `COPY services`.

**EXIT GATE**
```bash
export AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL
perl -e 'alarm shift; exec @ARGV' 900 .venv/bin/python -m pytest \
  services/tests/test_kb_pack_seed.py services/tests/test_intent_examples_seed.py -x -ra -n 4
.venv/bin/python scripts/seed_kb_pack.py --pack services/runtime/knowledge/packs/hr-leave-2026.json --tenant fptshop --dry-run
bash scripts/secret-scan.sh services/runtime/knowledge/packs services/tests/fixtures/golden2_leave   # PII/secret = 0 BLOCK
grep -rn "INSERT INTO intent_example" services/runtime/knowledge | wc -l    # PHẢI = 0 (chỉ events.upsert_example được ghi)
```
**HANDOFF**: `docs/_handoff/v3-golden2-leave-stage-1-kb-seed-done.md`

---

### Stage 1 · Agent `chat` — endpoint hội thoại Cowork (nối cổng ý định ↔ KB ↔ run)

**TASK**: một cửa `POST /chat` (SSE AI-SDK) nối: `gateway_turn` → (kb_answer | form/confirm) → `start_run` → relay `run_status`/`approval`; guard `check_input` + `check_output`; surface `cowork` vào registry.

**FILES TO READ**: `services/api/routes_intent.py` (**khuôn router THIN** — copy cấu trúc này) · `services/api/routes_kb_chat.py:79-260` (`_sse_frame`, parking conn, quota guard, `EventSourceResponse`) · `services/api/routes_streams.py` (`/runs/{id}/events`, `_drain_subscription`, `topic_run_events`) · `services/runtime/intent/{gateway.py,plan.py,gate.py,dispatch.py,labels.py}` · `services/runtime/ai/kb_answer.py::run_kb_turn` · `services/runtime/ai/guard/__init__.py` + `chat_worker_guard.py` (**khuôn module surface**) · `services/runtime/human_inbox.py::create_task` (chữ ký thật: keyword-only, **bắt buộc** `title`+`tenant_id`+`worker_id`) · `services/api/_kb_db.py::kb_connection` · `services/api/sse_bus.py`.

**CONTEXT7 bắt buộc**: AI SDK UI message stream — **verified 2026-10-16**: part types `start` · `text-start` · `text-delta{delta}` · `text-end` · `data-<name>{data}` · `error{errorText}` · `finish{finishReason}` + terminator `data: [DONE]`; headers `Content-Type: text/event-stream` + **`x-vercel-ai-ui-message-stream: v1`** (nguồn: ai-sdk.dev/docs/ai-sdk-core/testing, ai-sdk.dev/docs/reference/ai-sdk-ui/create-ui-message-stream-response). Ghi version/nguồn vào handoff.

**DELIVERABLES**

| ID | Deliverable |
|---|---|
| G-16 | `ai/chat_card_schema.py`: JSON Schema union đóng 9 thẻ (§2.3) — **một nguồn text**, dùng cho validate runtime + IR sinh `contracts/schemas/chat_card.schema.json` |
| G-17 | `ai/chat_cards.py`: builder thuần (không I/O) cho 9 thẻ; `next_steps` đọc từ `definition_json.next_steps` (**dữ liệu**, không LLM); `form` sinh từ `definition_json.inputs` + `plan.params` |
| G-18 | `ai/chat_stream.py`: writer frame AI-SDK (seq, `[DONE]`, `error`), **giữ chữ** (không `text-delta` trước verifier + `check_output`) |
| G-19 | `ai/chat_confirm.py`: tạo/tiêu confirmation theo `plan_hash` — một câu UPDATE §2.5, TOCTOU-safe, TTL 15 phút |
| G-20 | `ai/surface_cowork.py`: module surface gọi `guard.check_input` + `gateway_turn` (để test hợp đồng guard ép được) |
| G-21 | `routes_chat_gateway.py`: `POST /chat` (union 4 kind), auth `intent.route` **+ `runs.trigger` cho confirm-run**, relay `run_status` tới `awaiting_approval`/terminal, mã lỗi §2.1; **≤400 LOC** |
| G-22 | Test: frame grammar validate theo schema · card lạ không vỡ · confirm TOCTOU · thiếu `runs.trigger` ⇒ 403 · `plan_hash` lệch ⇒ 409 + **0** run · verifier bác ⇒ chỉ card `held`, không text-delta |

**FILES TO WRITE**
```
services/api/routes_chat_gateway.py                 (mới)
services/runtime/ai/chat_card_schema.py             (mới)
services/runtime/ai/chat_cards.py                   (mới)
services/runtime/ai/chat_stream.py                  (mới)
services/runtime/ai/chat_confirm.py                 (mới)
services/runtime/ai/surface_cowork.py               (mới)
services/tests/test_chat_gateway_routes.py          (mới)
services/tests/test_chat_stream_frames.py           (mới)
services/tests/test_chat_cards_schema.py            (mới)
services/tests/test_chat_confirm_toctou.py          (mới)
```
**INTEGRATION REQUESTS**: `app.py` include `routes_chat_gateway.router` · `guard/__init__.py::CONVERSATIONAL_SURFACES` thêm `"cowork": "services.runtime.ai.surface_cowork"` (+ `fptchat`, `a2a` nếu rẻ) và mở rộng `test_guard_surfaces.py` (mỗi surface gọi **cả** `check_input` **và** `gateway_turn`) — đóng IR-12 Wave 1 · `contracts/openapi/agentos-core.yaml` thêm `POST /chat` + `contracts/schemas/chat_card.schema.json` + codegen · `permissions.py` nếu muốn khoá riêng `chat.send` (mặc định: **không**, dùng `intent.route`).

**EXIT GATE**
```bash
export AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL
perl -e 'alarm shift; exec @ARGV' 900 .venv/bin/python -m pytest \
  services/tests/test_chat_gateway_routes.py services/tests/test_chat_stream_frames.py \
  services/tests/test_chat_cards_schema.py services/tests/test_chat_confirm_toctou.py \
  services/tests/test_intent_routes.py services/tests/test_guard_surfaces.py -x -ra -n 4
grep -n '"/api/' services/api/routes_chat_gateway.py | wc -l       # PHẢI = 0 (§5.6)
wc -l services/api/routes_chat_gateway.py                          # ≤ 400
bash scripts/lint-guardrails.sh                                    # 0 BLOCK
```
**HANDOFF**: `docs/_handoff/v3-golden2-leave-stage-1-chat-done.md`

---

### Stage 1 · Agent `cowork` — T-5 (client Keycloak) + T-8 (shell tối thiểu đủ Golden 2)

**TASK**: Cowork đăng nhập được, chat được, hiện card/form/confirm, theo dõi ca làm, và có inbox duyệt cho quản lý — **không** chạm `services/ui-v2`.

**FILES TO READ**: `apps/cowork/src-tauri/{Cargo.toml,tauri.conf.json,src/*}` + `apps/cowork/src/ipc.ts` (**khuôn một cửa IPC, không có hàm duyệt**) · `apps/cowork-extension/src/native.ts` (khuôn native messaging) · `infra/keycloak/{provision-keycloak.sh,kc-lib.sh,seed-local-users.py}` (**khuôn guard fail-closed**: context phải là `kind-agentos`, cấm token `agentops`, mật khẩu từ Secret) · `infra/keycloak/agentos-realm.template.json` (khuôn client + mapper) · `services/ui-v2/src/lib/sse.ts` (khuôn đọc SSE) · `services/ui-v2/playwright.config.ts` + `e2e/auth.setup.ts` (khuôn lane Playwright) · ADR-0059 §1/§5, ADR-0066 §5.

**CONTEXT7 bắt buộc**: Tauri 2 — verified 2026-10-16: plugin `tauri-plugin-deep-link` (đã có 2.6.2), `tauri-plugin-opener` (mở trình duyệt hệ thống), `tauri-plugin-store`, `tauri-plugin-stronghold`, `tauri-plugin-http`; đăng ký bằng `.plugin(tauri_plugin_X::init())` trong `tauri::Builder`. **Keychain OS thật** (ADR-0059 "keychain") **không** có plugin chính thức ⇒ dùng crate `keyring` (verify version thật bằng `cargo add keyring --dry-run` và dán output) hoặc `tauri-plugin-stronghold` nếu `keyring` không khả dụng trên runner; ghi lựa chọn + lý do vào handoff.

**DELIVERABLES**

| ID | Deliverable |
|---|---|
| G-23 | T-5: `provision-rai-cowork.py` — tạo/cập nhật client `rai-cowork` §2.9 **idempotent**, guard fail-closed (context `kind-agentos`, realm `agentos`, cấm chuỗi `agentops`), `--dry-run` in diff, **không** in secret |
| G-24 | Host Rust: `auth.rs` (PKCE S256 + loopback 127.0.0.1 + `state` + one-shot listener + đổi code), `keychain.rs` (refresh/offline token; access token in-memory), `http.rs` (gắn Bearer, gọi `https://agentos.test:8443/api/...`, bỏ qua cert tự ký **chỉ** cho host `agentos.test`) |
| G-25 | IPC mở rộng (**read + send, KHÔNG duyệt**): `auth_login`, `auth_status`, `chat_send` (stream frame về WebView qua event), `runs_subscribe`, `approvals_list`, `approvals_decide_native` — `approvals_decide_native` **chỉ** gọi được từ cửa sổ `approval` (capability per-window), WebView `main` không có quyền |
| G-26 | WebView tối thiểu (`apps/cowork/src/`): màn chat (render 9 thẻ, thẻ lạ ⇒ bỏ qua), form `leave_request`, nút xác nhận (gửi `plan_hash`), theo dõi ca làm, inbox duyệt (list + approve/reject qua cửa sổ native), + **vitest** cho `cards/api/form` |
| G-26b | Lane Playwright `apps/cowork/` chạy **bundle web của Cowork** trỏ cluster (dev login, xem AD-3) |

**FILES TO WRITE**
```
infra/keycloak/provision-rai-cowork.py              (mới)
apps/cowork/src-tauri/Cargo.toml                    (sửa — thêm plugin/crate)
apps/cowork/src-tauri/tauri.conf.json               (sửa — plugin + capability)
apps/cowork/src-tauri/capabilities/*.json           (mới/sửa — per-window)
apps/cowork/src-tauri/src/{lib.rs,main.rs,ipc.rs}   (sửa)
apps/cowork/src-tauri/src/{auth.rs,keychain.rs,http.rs,chat.rs} (mới)
apps/cowork/src/{main.ts,ipc.ts,api.ts,chat.ts,cards.ts,form.ts,runStatus.ts,inbox.ts,styles.css} (mới/sửa)
apps/cowork/src/{cards.test.ts,api.test.ts,form.test.ts}  (mới)
apps/cowork/{index.html,package.json,vite.config.ts,tsconfig.json} (sửa)
apps/cowork/playwright.config.ts                    (mới)
apps/cowork/e2e/golden2.spec.ts                     (mới)
```
**INTEGRATION REQUESTS**: `infra/keycloak/agentos-realm.template.json` thêm client `rai-cowork` (để cluster mới có sẵn, song song với script) · ingress Keycloak cho PKCE thật (**bff IR-4/IR-5 Wave 1, vẫn mở — chờ B**) · `Makefile`/`package.json` root nếu muốn `npm -w apps/cowork test`.

**EXIT GATE**
```bash
cd /Users/koi/Documents/workspaces/agentos/apps/cowork
export PATH=$HOME/.cargo/bin:$PATH
npm ci && npm run typecheck && npx vitest run
cd src-tauri && cargo fmt --check && cargo clippy --all-targets -- -D warnings && perl -e 'alarm shift; exec @ARGV' 1800 cargo test
cd /Users/koi/Documents/workspaces/agentos
.venv/bin/python infra/keycloak/provision-rai-cowork.py --dry-run     # in diff, exit 0
grep -rn "approve" apps/cowork/src/ipc.ts | grep -v "approvals_list\|decide_native" | wc -l   # PHẢI = 0 (B-P0-5)
grep -rn "localStorage\|sessionStorage" apps/cowork/src | wc -l        # PHẢI = 0 (token không vào WebView)
```
**HANDOFF**: `docs/_handoff/v3-golden2-leave-stage-1-cowork-done.md`

---

## 4. STAGE 2 · `integ` — áp IR → deploy kind → golden 2 đủ 17 bước → review → scan

**Reads**: cả 4 handoff `v3-golden2-leave-stage-1-{mcp,kb-seed,chat,cowork}-done.md`.
**Nguyên tắc**: stage này là **chủ sở hữu duy nhất** của file dùng chung. Không thêm tính năng; chỉ wiring + gate + vá nhỏ (§2 orchestrator mỏng).

**4.1 Áp INTEGRATION REQUESTS** (thứ tự bắt buộc — mỗi bước verify bằng lệnh trước khi sang bước sau)
1. `migrations/mcp_hub.py` + đăng ký trong `migrations/__init__.py` (sau lớp knowledge) ⇒ `migrate` **×2 trên DB trắng** exit 0.
2. `requirements.txt`: `mcp>=2.3,<3` ⇒ `pip install -r` + `python -c "from mcp.server import Server"`.
3. `worker_activities.py::all_activities` + `mcp_call`; `app.py` include `routes_chat_gateway`; `permissions.py` nếu IR yêu cầu.
4. `guard/__init__.py::CONVERSATIONAL_SURFACES` += `cowork` + mở rộng `test_guard_surfaces.py` (đóng IR-12 Wave 1).
5. `_app_bootstrap.py`: `seed_worker_pack` + `seed_kb_pack` (sau `seed_registries`, fail-safe log-không-raise như các seeder khác).
6. `contracts/`: `POST /chat` vào `agentos-core.yaml` + `contracts/schemas/chat_card.schema.json` sinh từ `ai/chat_card_schema.py` ⇒ `make contracts-check` **diff = 0**.
7. `infra/keycloak/agentos-realm.template.json` += client `rai-cowork`.

**4.2 Deploy + seed trên kind**
```bash
docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev . && kind load docker-image mcp-mock:dev --name agentos
kubectl --context kind-agentos apply -f infra/kind/mcp-mocks.yaml
./scripts/deploy-fast.sh --helm api worker        # values/env đổi (LLM tier + seed flag)
./scripts/deploy-fast.sh ui-v2 bff                # nếu có thay đổi FE/BFF
kubectl --context kind-agentos get pods -n agentos            # Running, 0 restart
.venv/bin/python infra/keycloak/provision-rai-cowork.py --apply
.venv/bin/python scripts/seed_kb_pack.py --pack services/runtime/knowledge/packs/hr-leave-2026.json --tenant fptshop
.venv/bin/python scripts/seed_worker_pack.py --pack services/runtime/workforce_seed/packs/hr-leave-request.json --tenant fptshop
```
**LLM**: áp IR-13 của Wave 1 (trả tier LLM về FPT Cloud + cấp env tier `decision`: `LLM_{PROVIDER,BASE_URL,MODEL,API_KEY}_DECISION`, `LLM_DECISION_ENABLED=true`, `LLM_DECISION_TOP_LOGPROBS=20`, `LLM_EXTRA_BODY_DECISION={"reasoning_effort":"none"}`). Không có key ⇒ chạy **nhánh T1 OFF** (AD-6) và ghi rõ trong handoff là đã chạy nhánh nào.

**4.3 `scripts/golden2-leave.sh` (MỚI — deliverable của stage này)**
Một script bash, chạy **qua ingress**, exit ≠ 0 khi trượt, in **một dòng PASS/FAIL cho từng bước 0→17**.
```bash
bash scripts/golden2-leave.sh            # full 17 bước + âm tính + idempotency
bash scripts/golden2-leave.sh --negative # chỉ nhánh balance=0
```
Khung bắt buộc (mỗi assert là một dòng in `[b{n}] PASS|FAIL …`):
- `b0` seed: `mcp_servers` = 2 dòng · `mcp_server_tools` = 2 dòng với `delegation_level` đúng (`L1` inside, `L3` ssc) · workflow `status='published'`, `visibility='tenant'`, có `next_steps` · FAQ published.
- `b1–b4` `POST /api/chat` (Bearer `finance.lead`) câu 1 ⇒ frame có `text-delta` chứa **"12"**, có card `citation`, có card `next_steps` chứa `leave_request`; `x-vercel-ai-ui-message-stream: v1` có trong header.
- `b5–b7` câu 2 ⇒ **hoặc** card `form` (T1 ON) **hoặc** card `clarify` → gửi `kind=chip` → card `form` (T1 OFF). `form.fields[start_date].value` = thứ 3 tuần sau tính **bằng code trong script** (`date -v` / `python -c`), `days=1`.
- `b8` `kind=confirm` + `Idempotency-Key` ⇒ card `run_status{phase:"pending"|"running"}` + `run_id`. **Âm tính**: `plan_hash` sai 1 ký tự ⇒ **409** và `SELECT count(*) FROM runs` **không đổi**.
- `b9–b10` mock Inside `/__stats` = **1** lời gọi; `tool_invocations` có 1 dòng `succeeded`; `response_redacted` không chứa PII.
- `b11` âm tính: `POST /__fixture {"inside.leave_balance":"__negative__"}` → chạy lại ⇒ run `degraded`, mock SSC `/__stats` = **0**, card `run_status{phase:"degraded",degraded_reason≠null}`.
- `b12` `GET /api/approvals?status=pending` (Bearer `finance.approver`) có 1 dòng với `approver_role="finance.approver"`, `payload_json.manager.source` ∈ {keycloak,hrm,user_override}; run = `awaiting_approval`.
- `b13` `POST /api/approvals/{id}/decide {"status":"approved"}` ⇒ 200; gọi **2 lần** ⇒ vẫn 200 (re-deliver) và SSC `/__stats` = **1**.
- `b14` mock SSC nhận đúng **1** `Idempotency-Key`; gọi lại cùng key ⇒ cùng `ticket_id`, counter +0.
- `b15` run `succeeded`; artifact JSON ticket `SSC-…` tồn tại.
- `b16` card `next_steps` sau khi xong sinh từ `definition_json.next_steps` (so khớp chuỗi với pack, **không** từ LLM).
- `b17` audit: `audit_events` + `tool_invocations` phủ các bước ghi; `kubectl logs deploy/agentos-api deploy/agentos-worker | grep -E "<email|sđt mẫu>"` = **0 dòng**.
- Dọn: trả fixture mock về mặc định; **không** xoá dữ liệu seed (B cần test tay).

**4.4 Playwright + Tauri**
```bash
cd apps/cowork && npm run build && npx playwright test   # bundle web Cowork trong Chromium, trỏ https://agentos.test:8443
cd apps/cowork && npx tauri build --debug                # app macOS dev (chưa ký — T-21), artifact phải tồn tại
```
**4.5 Cổng ra**: senior review (§8.8, model cao nhất) → tự vá → rerun → **0 P0–P1** · `bash scripts/secret-scan.sh --staged` + full diff **CLEAN** · nợ phát hiện ⇒ 1 dòng `docs/techdebt/TECHDEBT.md` · **KHÔNG commit** (chờ B test).
**HANDOFF**: `docs/_handoff/v3-golden2-leave-stage-2-integ-done.md` + cập nhật spec §Tasks (T-16/T-5/T-8 kèm evidence) và §Reviewer Log (`Pass N — YYYY-MM-DD`, append-only).

**FILES TO WRITE (chỉ stage này)**
```
services/runtime/migrations/mcp_hub.py · services/runtime/migrations/__init__.py
services/api/app.py · services/api/permissions.py · services/api/_app_bootstrap.py
services/runtime/worker_activities.py · services/runtime/ai/activity_graph.py
services/runtime/ai/guard/__init__.py · services/tests/test_guard_surfaces.py
services/runtime/tools/tool_catalog_store.py · services/requirements.txt
contracts/openapi/agentos-core.yaml · contracts/schemas/chat_card.schema.json · contracts/generated/**
infra/keycloak/agentos-realm.template.json · infra/helm/agentos-{api,worker}/values-local.yaml
scripts/golden2-leave.sh · services/tests/golden_v3/** · docs/techdebt/TECHDEBT.md
docs/specs/v3-digital-workforce.html (§Tasks + §Reviewer Log)
```

---

## 5. ORCHESTRATOR

- Đọc lại spec + §2 hợp đồng **mỗi stage**. Chạy stage bằng **sub-agent**; orchestrator **không** tự implement cả stage.
- **Tự verify exit gate bằng LỆNH** (không tin lời kể của agent). Agent báo "xong" mà lệnh đỏ ⇒ chạy lại **đúng phần thiếu**, scope hẹp.
- FAIL ⇒ **quy trình §13.3** ngay trong stage đó: tái hiện → thu **đủ** mẫu → root cause **theo tầng** → sửa **một lần** ở tầng generic + test đỏ-khi-gỡ → đo lại **toàn bộ**. **Luật 2 lần**: cùng vùng code sửa lần 2 vẫn trượt ⇒ đổi cách tiếp cận; lần 3 ⇒ **hỏi B**.
- Đỏ **có sẵn** ⇒ chứng minh trên HEAD bằng `git stash` / `git worktree add --detach tmp/wt-head HEAD` rồi ghi ledger (§10) + verdict "branch không thêm net-new failure". **Không** chase ngoài scope.
- Việc lâu ⇒ chạy nền + poll. Hạ tầng chết ⇒ khởi động lại thật, **không mock**. (Biết trước: DNS pod chết khi control-plane nghẽn ⇒ `kubectl --context kind-agentos rollout restart ds/kindnet`.)
- Đọc ảnh/screenshot ⇒ **spawn sub-agent đọc ảnh, nhận lại TEXT** (§12).
- Ghi handoff **sớm**, cập nhật sau mỗi bước.

## 6. AUTONOMOUS DECISIONS (M tự chốt — B chỉnh được, không chặn)

| # | Quyết định | Lý do (bằng chứng) |
|---|---|---|
| **AD-1** | Bước 17 = **thông báo người xin trong Cowork**; `fptchat.send` + biên MCP vào (`/mcp` `tools/call`, RFC 9728) **ngoài** slice này | B 2026-10-16 mô tả bước cuối như vậy; §13.1.6 phạm vi tối thiểu. SDD §9.3 b13–15 (chip gửi sếp) giữ cho slice T-16 sau. |
| **AD-2** | Cowork gọi **thẳng core** `https://agentos.test:8443/api/...` bằng Bearer (không hop BFF) | B chỉ thị; `/chat`, `/approvals`, `/runs/{id}/events` là endpoint core, không có endpoint ghép BFF tương ứng; ADR-0068 §5 (core kiểm RBAC) vẫn giữ. Lệch chữ §6 ⇒ **OQ-1**. |
| **AD-3** | E2E Golden 2 đăng nhập bằng **`POST /api/auth/login`** (`finance.lead`/`demo`, đường Wave 1 đã dùng); **PKCE loopback vẫn implement đầy đủ + unit test** nhưng chỉ bật khi có ingress Keycloak | Keycloak **chưa có ingress** cho trình duyệt (bff IR-4/IR-5 Wave 1 còn mở, `integ-infra` cố ý không áp vì cần B). Khuôn precedent: bff-auth AD-1 ("implement cả hai, chỉ đăng ký khi env có"). ⇒ **OQ-2** |
| **AD-4** | Nhãn KB dùng **`kb:default`** (không `kb:hr`); FAQ seed audience **tenant-wide** | Đã kiểm realm: `finance.lead` **không có** attribute `departments` ⇒ `_kb_labels` chỉ sinh `kb:default`; roster local **không có** user HR và brief cấm sửa roster. ⇒ **OQ-5** |
| **AD-5** | `chat_card` union = 9 thẻ §2.3; gộp `run_progress`+`run_result` của SDD 12.8 thành **`run_status{phase}`**; thêm `form`/`confirm`/`approval`; **bỏ** `answer_meta` | Cowork render **một** thẻ run sống; luồng ghi cần 3 thẻ mà 12.8 (tầng Serving, app ngoài) không có. ⇒ **OQ-4** |
| **AD-6** | Golden 2 phải xanh ở **CẢ HAI** chế độ: `T1 ON` (route trực tiếp) và `T1 OFF` (clarify → chip ghim `chosen_label`) | Cụm hiện **không có** env tier `decision` ⇒ T1 OFF là trạng thái thật (SDD 3.11 #2 "clarify-only"). Nhánh chip cũng chính là chip "Xin nghỉ phép" trong mô tả của B ⇒ không phải hạ ngưỡng, là **degrade-to-resolvable** đã thiết kế. |
| **AD-7** | Duyệt route theo **`approvals.approver_role = "finance.approver"`**; danh tính quản lý ở `payload_json.manager`; **không** thêm cột assignee | `approvals` DDL (đã đọc) không có assignee; `approvals.decide` = `("finance.approver","platform.admin")`; `finance.approver` tồn tại trong roster, cùng tenant `fptshop` với `finance.lead`. DDL mới = IR ngoài phạm vi. ⇒ **OQ-6** |
| **AD-8** | Xác nhận `plan_hash` lưu ở **`human_tasks`** (`task_type="chat_confirm"`, `worker_id` = chủ sở hữu quy trình), **không** bảng mới | Đóng IR-9 Wave 1 ở đúng tầng: một lượt chat **có** nhân viên số (chủ quy trình đích) nên `create_task` đủ tham số bắt buộc. Tránh DDL. |
| **AD-9** | `POST /chat` kind=confirm với plan `run_workflow` kiểm **thêm `runs.trigger`** | Không thì chat là cửa thứ hai khởi động run bỏ qua RBAC của `POST /runs`. `finance.lead` có `finance.tax_lead`+`finance.operator` ⇒ nằm trong `_RUNS_TRIGGER` ⇒ golden vẫn chạy. |
| **AD-10** | Cowork giữ **WebView riêng** `apps/cowork/src/**`, **không** merge `services/ui-v2` trong slice này | brief cấm sửa `nav.ts`/router FE; hợp nhất cây FE là phần sau của T-8. Playwright chạy bundle Cowork (B yêu cầu đúng vậy). |
| **AD-11** | `mcp.call` hiện thực là **`type:"activity"` + `activity:"mcp_call"`** | `EXECUTABLE_STEP_TYPES` (đã đọc `specs/step_vocab.py`) không có `mcp.call`; thêm step type mới = sửa vocab + barrier registry = vẽ vời. Tham số bước nằm ở `inputs` như mọi activity. |
| **AD-12** | Tên file/hàm production **không** mang use case; "Xin nghỉ phép" chỉ nằm trong `*/packs/*.json` + fixture | §3.2 (tên use-case chỉ cho test/fixture). Exit gate có `grep` đếm = 0. |

## 7. OPEN QUESTIONS (không chặn — đã chọn phương án an toàn nhất)

| # | Câu hỏi | Phương án đang chạy | Cần B |
|---|---|---|---|
| **OQ-1** | ADR-0068 §6 viết native gọi **endpoint ghép của BFF**; slice này gọi thẳng core | AD-2 (thẳng core) | thêm dòng "Cập nhật quyết định" vào ADR-0068, hoặc yêu cầu đi qua BFF |
| **OQ-2** | Ingress Keycloak cho PKCE thật (bff IR-4/IR-5) — mở thêm bề mặt network-exposed + đổi `AGENTOS_KEYCLOAK_ISSUER` (tiền lệ TD-0426: sai ⇒ 401 mọi endpoint) | AD-3 (dev login cho E2E; PKCE có code + unit test) | chọn host/path công khai cho Keycloak |
| **OQ-3** | `fptchat.send` + biên MCP vào (`/mcp` `tools/call`) thuộc T-16 — slice riêng? | AD-1 (ngoài slice) | xác nhận thứ tự |
| **OQ-4** | `chat_card` của Cowork vs SDD 12.8 (tầng Serving) — một union hay hai? | AD-5 (một union 9 thẻ, `run_status{phase}`) | chốt khi T-47+ landing |
| **OQ-5** | Có thêm user HR mẫu (`departments=['hr']`) để dùng đúng nhãn `kb:hr`? | AD-4 (`kb:default`, audience tenant-wide) | thêm roster HR hay giữ nguyên |
| **OQ-6** | Duyệt theo **role** hay theo **người** (assignee)? | AD-7 (role + manager trong payload) | nếu cần theo người ⇒ cấp DDL `approvals.assignee_sub` |
| **OQ-7** | **B-2 Wave 1 vẫn mở**: có được seed `intent_example` không? | Seed **tối thiểu**: 2 nhãn × ≥8 câu synthetic, `origin='seed'`, `source_ref` cố định ⇒ xoá được bằng **1 câu DELETE**; không chạm nhãn khác, không ghi `confirmed` | duyệt/bác; bác ⇒ Golden 2 chạy nhánh chip (AD-6) mà vẫn xanh |
| **OQ-8** | Token user passthrough tới Inside/SSC (fact-fix #27, R-8b) là **giả định chưa chứng minh** | Mock nhận token user và **assert** có `Authorization` của người (không service identity); đánh dấu `unverified` | metadata SSO công ty (OQ-41) |
| **OQ-9** | Tier `decision` chưa có endpoint/key trên cụm (TD-0457, IR-13) | AD-6 (xanh cả 2 chế độ) | cấp key FPT Cloud cho tier `decision` |

---

## FINAL EXIT (tất cả phải ✅ trước khi tuyên bố xong)

1. **Scope 100 %**: G-01…G-26b đánh ✅ (code + test + **wired** + user dùng được), không còn ❌/stub.
2. `bash scripts/golden2-leave.sh` **exit 0**, in PASS đủ **b0→b17** + nhánh **âm tính** + **idempotency** (bấm 2 lần = 1 ticket).
3. `npx playwright test` trong `apps/cowork` xanh (bundle Cowork, qua ingress) · `npx tauri build --debug` ra artifact macOS.
4. BE `pytest` các file của 4 agent **xanh**; full suite **không thêm net-new failure** so với HEAD (chứng minh bằng worktree).
5. `make contracts-check` diff = 0 · `bash scripts/lint-guardrails.sh` 0 BLOCK · `legacy_name_gate.py` exit 0 · `migrate` ×2 DB trắng exit 0.
6. `grep` no-per-case = 0 ngoài `packs/`+fixture · `grep` `/api/` trong decorator = 0 · `grep` localStorage trong `apps/cowork/src` = 0.
7. Senior review **0 P0–P1** · secret/PII scan **CLEAN** · nợ vào `TECHDEBT.md` · spec §Tasks/§Reviewer Log cập nhật kèm evidence.
8. **KHÔNG commit, KHÔNG push.** Báo B kèm 1 bảng số thật + lệnh để B tự chạy lại.
