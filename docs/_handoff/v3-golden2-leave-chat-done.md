# v3-golden2-leave · Stage 1 · Agent `chat` — HANDOFF (DONE)

> Plan (SoT): `docs/_handoff/v3-golden2-leave.md` §2 (hợp đồng) + §3 agent `chat` (G-16…G-22)
> Spec: `docs/specs/v3-digital-workforce.html` · Luật: `.kiro/steering/rules.md` §0 §3 §4 §5 §6 §13 + `docs/_handoff/v3-chang1-wave1-brief.md`
> Repo: `/Users/koi/Documents/workspaces/agentos` — `git remote get-url origin` = `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git` ✅
> Alias: file này CHÍNH LÀ `v3-golden2-leave-stage-1-chat-done.md` của plan (tên theo chỉ thị orchestrator).
> **KHÔNG commit, KHÔNG push.** Không chạm `frt-aix-bo`, `kind-ho-agentops`, `kind-frt-data`, `docs/architecture/**`.

## Trạng thái: ✅ XONG — G-16 … G-22 đều ✅ (code + test + exit gate)

| ID | Deliverable | File | LOC | Trạng thái |
|---|---|---|---|---|
| G-16 | JSON Schema union đóng 9 thẻ (một nguồn text) | `services/runtime/ai/chat_card_schema.py` | 293 | ✅ |
| G-17 | Builder thuần 9 thẻ + `next_steps` từ DỮ LIỆU + form typed | `services/runtime/ai/chat_cards.py` | 499 | ✅ |
| G-18 | Writer frame AI-SDK + relay `run_status` | `services/runtime/ai/chat_stream.py` | 241 | ✅ |
| G-19 | Xác nhận theo `plan_hash` (tạo + tiêu một lần, TOCTOU-safe) | `services/runtime/ai/chat_confirm.py` | 293 | ✅ |
| G-20 | Surface `cowork`: guard in/out + `gateway_turn` + điều phối 1 lượt | `services/runtime/ai/surface_cowork.py` | 367 | ✅ |
| G-21 | `POST /chat` (union 4 kind, SSE, mã lỗi §2.1) | `services/api/routes_chat_gateway.py` | **393 ≤ 400** | ✅ |
| G-22 | Test 4 file | `services/tests/test_chat_{cards_schema,stream_frames,confirm_toctou,gateway_routes}.py` | 280/254/249/447 | ✅ |

**Không sửa file nào ngoài FILES TO WRITE.** `git status --short` trong vùng của em: 10 file mới (`??`) + 2 handoff. 0 file dùng chung bị chạm ⇒ 0 write-conflict với `mcp`/`kb-seed`/`cowork`.

---

## 1. EXIT GATE — số thật (chạy 2026-10-16, PG :5434)

```
# lệnh của plan §3 (dùng -n 2 theo chỉ thị)
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
.venv/bin/python -m pytest services/tests/test_chat_gateway_routes.py \
  services/tests/test_chat_stream_frames.py services/tests/test_chat_cards_schema.py \
  services/tests/test_chat_confirm_toctou.py services/tests/test_intent_routes.py \
  services/tests/test_guard_surfaces.py -x -ra -n 2
⇒ 105 passed, 2 warnings in 37.57s      (warning = starlette TestClient/anyio alias, CÓ SẴN, không từ code em)
```

| Kiểm | Lệnh | Kết quả |
|---|---|---|
| Test của em | `pytest` 4 file riêng | **32 + 19 + 13 + 25 = 89 passed** |
| Test liên quan không hồi quy | `test_intent_routes.py` + `test_guard_surfaces.py` | **16 passed** (tổng 105) |
| Route không prefix `/api/` (§5.6) | `grep -c '"/api/' services/api/routes_chat_gateway.py` | **0** |
| Size budget (§6.2) | `wc -l` | route **393** ≤ 400 · 5 module ≤ 500 (max 499) · test ≤ 800 (max 447) |
| Code-health | `bash scripts/lint-guardrails.sh` | **8 BLOCK toàn repo, 0 trong file của em** (xem §5) |
| Secret/PII (§9) | `bash scripts/secret-scan.sh <10 file + handoff>` | **CLEAN · BLOCK=0 WARN=0 INFO=0** |
| Legacy-name gate | `python scripts/legacy_name_gate.py` | 8 hit, **0 trong file của em** |
| Router gắn được vào app thật | `app.include_router(routes_chat_gateway.router)` trên `services.api.app.app` | **route added `['/chat']`, total 411** — không trùng path, không vòng import |
| Hợp đồng guard (IR-C2 sẽ pass) | AST walk như `test_guard_surfaces._calls` trên `surface_cowork` | `check_input` **True** · `check_output` **True** · `gateway_turn` **True** |

Lệnh B/orchestrator chạy lại được nguyên văn (export 2 dòng RIÊNG — `export A=x B=$A` trong **một** lệnh không expand kịp):
```bash
cd /Users/koi/Documents/workspaces/agentos
export AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test
export AGENTOS_DB_URL="$AGENTOPS_TEST_PG_URL"
perl -e 'alarm shift; exec @ARGV' 900 .venv/bin/python -m pytest services/tests/test_chat_*.py -x -ra -n 2
```

---

## 2. HỢP ĐỒNG BIÊN em đã hiện thực (đúng §2 của plan)

### 2.1 `POST /chat` (decorator `/chat`, ngoài là `https://agentos.test:8443/api/chat`)
- Auth: `require_permission("intent.route")` (**đã có** trong `permissions.py:296`, `_ALL_ROLES`) + `Depends(quota_guard)` (429).
- `kind="confirm"` **và** plan kind ∈ `{run_workflow, run_skill}` ⇒ kiểm **thêm** `runs.trigger` qua `authz_evaluator.authorize` (AD-9). Kiểm **TRƯỚC** khi tiêu confirmation ⇒ 403 không làm mất xác nhận (có test).
- Header `Idempotency-Key` **bắt buộc** khi `kind="confirm"` (≤128 ký tự) ⇒ thiếu = 422.
- Body: discriminated union `extra="forbid"` theo `message.kind` ∈ `text|chip|form|confirm` — đúng §2.1.

**Mã lỗi (TRƯỚC frame đầu, `application/problem+json` qua `errors.workflow_problem` → `error_handlers.app_exception_handler`):**

| Tình huống | HTTP | code hiện dùng | `reason` (RFC 9457 extension) |
|---|---|---|---|
| surface lạ / body sai / form quá nhiều trường | 422 | `VALIDATION_ERROR` | `unknown_surface` · `too_many_values` |
| `chip_id`/`form_id` không phải intent label | 422 | `VALIDATION_ERROR` | `unknown_chip` |
| thiếu `Idempotency-Key` | 422 | `VALIDATION_ERROR` | `idempotency_key_required` |
| plan kind chat chưa chạy được (vd `action:`) | 422 | `VALIDATION_ERROR` | `unsupported_kind` |
| thiếu `runs.trigger` | 403 | `PERMISSION_DENIED` | `runs_trigger_required` |
| không phải xác nhận của principal/tenant | 404 | `DRAFT_NOT_FOUND` | `confirmation_not_found` |
| `plan_hash` đã tiêu | 409 | `RESOURCE_CONFLICT` | `confirmation_consumed` |
| `plan_hash` lệch | 409 | `RESOURCE_CONFLICT` | `plan_hash_mismatch` |
| hết TTL (15′) | 409 | `RESOURCE_CONFLICT` | `confirmation_expired` |
| không start được run (Temporal) | 503 | `DEPENDENCY_UNAVAILABLE` | `run_start_failed` |

> Vì sao chưa đúng `type` URI của plan (`…/confirmation-consumed`, `…/plan-hash-mismatch`): `canonical_errors`/`AppException` **chỉ nhận code đã đăng ký** trong `services/api/error_registry.py` (file dùng chung ⇒ IR-C4). Status + content-type + `reason` đã đúng hợp đồng ngay bây giờ; `type` sẽ đúng khi IR-C4 land (1 dòng đổi `_CONFIRM_PROBLEM`). **Lỗi sau khi stream đã mở** ⇒ part `error{errorText}` + `finish` (không bao giờ đóng im lặng) — có test.

### 2.2 SSE = AI SDK UI message stream (Context7 verified — §3 dưới)
Header: `Content-Type: text/event-stream` + **`x-vercel-ai-ui-message-stream: v1`** + `Cache-Control: no-store` + `X-Accel-Buffering: no`.
Frame: `id: <seq>\ndata: <json>\n\n`, kết `data: [DONE]`.
Grammar một lượt (test `test_a_full_turn_follows_the_documented_part_order`):
`start` → `data-chat_card{thinking}` → `text-start`/`text-delta`*/`text-end` → `data-chat_card{citation}` → `data-chat_card{next_steps}` → `finish` → `[DONE]`.

**3 bất biến đã khoá bằng test:**
1. **Giữ chữ** — `UiMessageStream` **không có API nào** đẩy delta thô: public API đúng `{start, card, cards, text, error, finish, seq}`; `text()` chỉ nhận chuỗi HOÀN CHỈNH. Verifier bác (`verdict != "answered"`) ⇒ **0** `text-start`/`text-delta`, chỉ thẻ `held` (test `test_a_held_turn_emits_no_text_delta_at_all`).
2. Mọi thứ không-phải-văn-xuôi đi trong `data-chat_card`; không JSON trong `text-delta` (test).
3. Thẻ lạ: union **ĐÓNG** (`additionalProperties:false` + enum `card`) ⇒ client phát hiện được và bỏ qua. Phía server: thẻ sai schema **raise**, không ra wire.

### 2.3 `chat_card` — 9 thẻ, union đóng
`thinking · citation · clarify · next_steps · form · confirm · run_status · approval · held` — đúng §2.3.
- `run_status.phase` = `runs.status` **nguyên văn**; test so **trực tiếp** với `migrations/_status_vocab.VOCAB["runs"]["status"].values` ⇒ không thể drift khỏi CHECK của DB.
- `degraded_reason` chỉ ≠ null khi `phase="degraded"` (test).
- `approval.manager_source` ∈ `keycloak|hrm|user_override`, nguồn lạ ⇒ ép về `user_override` (không tin dữ liệu bẩn).
- `chat_card_schema()` = hợp đồng công bố (IR-C3); `validate_card()` = guard runtime. **Test ép hai cái đồng ý nhau** bằng thư viện `jsonschema` thật trên cả 9 thẻ ⇒ không drift.

### 2.4 Form typed — ngày tính bằng CODE
`form_from_definition(definition_json.inputs, …)`: `required` ⇔ `inputs[].required`; field `advanced: true` → bucket `advanced` (friendly-first §3.5); type lạ ⇒ degrade sang `text` (không vỡ lượt).
`derive_date` (deterministic, không LLM, `today` do route lấy từ `config.tenant_timezone(tenant)`):

| Câu | Kết quả (today = Thứ 6 **2026-10-16**) |
|---|---|
| **"thứ 3 tuần sau"** | **2026-10-20** ✅ đúng giá trị plan §2.4 ghim |
| "thứ 3 tuần tới" / "thứ 3" | 2026-10-20 |
| "thứ 2 tuần sau" · "chủ nhật tuần sau" | 2026-10-19 · 2026-10-25 |
| "ngày mai" · "hôm nay" · "tuần sau" | 10-17 · 10-16 · 10-23 |
| "20/10" · "2026-11-02" | 2026-10-20 · 2026-11-02 |
| "", "khi nào cũng được", "32/13" | **None** ⇒ field rỗng, form hỏi lại (degrade-to-resolvable) |

Giá trị user đã nhập **thắng** suy luận (`source: "user"` vs `"derived"`) — có test.

### 2.5 `plan_hash` — một câu UPDATE, chống TOCTOU
Lưu ở **`human_tasks`** (`task_type='chat_confirm'`, KHÔNG DDL mới — AD-8), `worker_id` = `workflows.worker_id` của target (đóng IR-9 Wave 1), `expires_at = NOW() + 900s`.
Tiêu = **một câu** `UPDATE … SET status='completed' WHERE task_type AND status='pending' AND expires_at > NOW() AND tenant_id=%s AND input_fields @> %s::jsonb RETURNING id, input_fields, worker_id, workflow_id`.
**4 test đỏ-khi-gỡ trên PG thật** (`pg_conn`, DB clone, không sqlite):
- (a) hash lệch ⇒ `mismatch`, `count(*) FROM runs` **không đổi**, row **vẫn pending** (hash sai không được làm mất xác nhận).
- (b) 2 kết nối psycopg **song song** (ThreadPoolExecutor) cùng hash ⇒ đúng **1** `won`, cái còn lại `consumed`.
- (c) `expires_at` lùi về quá khứ ⇒ `expired`.
- (d) principal khác ⇒ `not_found` (và `peek` cũng `None` — không làm oracle tồn tại); tenant khác ⇒ `not_found`.
- (+) row bị sửa tay trong DB ⇒ `rebuild_plan` tính lại hash ⇒ `mismatch`, **không chạy**.

### 2.6 Theo dõi ca làm
`relay_run_status`: **DB row là nguồn sự thật** của `phase` (không phụ thuộc từ vựng event của bus) ⇒ chỉ phát thẻ khi CÓ THAY ĐỔI; dừng ở terminal (`succeeded|failed|cancelled|degraded`), **dừng ở `awaiting_approval` + phát thẻ `approval`** rồi `finish` (plan §2.6: không giữ HTTP hàng giờ chờ sếp), hoặc dừng ở trần 150 s. I/O **inject** (`read_run`/`read_steps`/`read_approval`/`wait_for_event`) ⇒ test không cần Temporal/bus.

### 2.7 Duyệt
Không endpoint mới. Thẻ `approval` dựng từ **row `approvals`** (`approval_id, run_id, status, approver_role, payload_json.manager, created_at, decided_*`) — đọc qua `store.list_approvals(status="pending", tenant_id=…)`, đúng method mà `routes_approvals.py` dùng ⇒ thẻ và inbox không thể lệch nhau. Danh tính người duyệt lấy ở `payload_json.manager` (`ManagerRef` của agent `mcp`) — **không** thêm cột assignee (AD-7).

---

## 3. CONTEXT7 (bắt buộc) — AI SDK UI message stream

Library **`/websites/ai-sdk_dev`** (Code Snippets 8787 · Source Reputation **High** · Benchmark 88.44), verified **2026-10-16**.
Nguồn: `ai-sdk.dev/docs/ai-sdk-core/testing` · `.../reference/ai-sdk-ui/create-ui-message-stream-response` · `.../create-ui-message-stream`.

Xác nhận nguyên văn từ docs: frame `data: {json}\n\n`; kết `data: [DONE]\n\n`; part types `start{messageId}` · `text-start{id}` · `text-delta{id,delta}` · `text-end{id}` · `data-<name>{data}` · `finish{}`; header `Content-Type: text/event-stream` **+ `x-vercel-ai-ui-message-stream: v1``; **`id` của text-start/delta/end phải GIỐNG NHAU** trong một block (docs ghi rõ — `UiMessageStream.text()` bảo đảm bằng cấu trúc, có test).
- Docs dùng `Cache-Control: no-cache`; em dùng **`no-store`** theo plan §2.2 + convention SSE của repo (`routes_kb_chat`, `routes_streams`).
- Part `error{errorText}`: **pinned theo plan §2.2** (nguồn ai-sdk.dev). Query của em trả `onError: (error) => string` chứ không in nguyên shape của part `error` ⇒ em **không tự đổi tên field**, ghi rõ là pinned-by-plan.
- Dòng SSE `id: <seq>` là **thêm** so với ví dụ tối giản của SDK: field SSE chuẩn, parser AI SDK bỏ qua (nó đọc `data:`) ⇒ giữ vì làm transcript `curl` diff được theo lượt.
- Không dùng `source-url` part (hợp đồng §2.3 đã có thẻ `citation`).

---

## 4. INTEGRATION REQUESTS (Stage 2 `integ` áp — em KHÔNG tự sửa file dùng chung)

### IR-C1 — đăng ký router (`services/api/_app_bootstrap.py`, cạnh dòng 298 `routes_intent`)
```python
from . import routes_chat_gateway            # cùng khối import routes_*
app.include_router(routes_chat_gateway.router)
```
Verify: `curl -sk --resolve agentos.test:8443:127.0.0.1 -X POST https://agentos.test:8443/api/chat` ⇒ **401** (route OK + auth), **không** 404. Đã chứng minh include được vào app thật: `route added ['/chat'], total routes 411`.

### IR-C2 — đóng IR-12 Wave 1: registry guard + test hợp đồng
`services/runtime/ai/guard/__init__.py`:
```python
SURFACE_COWORK = "cowork"            # cạnh SURFACE_KB_CHAT / SURFACE_TEAMS_CHAT
CONVERSATIONAL_SURFACES: dict[str, str] = {
    SURFACE_KB_CHAT: "services.runtime.ai.kb_answer",
    SURFACE_TEAMS_CHAT: "services.runtime.ai.chat_worker_guard",
    SURFACE_COWORK: "services.runtime.ai.surface_cowork",
}
__all__ = [..., "SURFACE_COWORK"]
```
`services/tests/test_guard_surfaces.py` — **phải thêm cùng lúc**, vì `test_output_guard_surfaces_cover_the_registry` ép `set(OUTPUT_GUARD_MODULES) == set(CONVERSATIONAL_SURFACES)`:
```python
OUTPUT_GUARD_MODULES = {
    "kb_chat": "services.runtime.ai.kb_answer_progressive",
    "teams_chat": "services.runtime.ai.chat_worker_guard",
    "cowork": "services.runtime.ai.surface_cowork",
}
```
Đã verify bằng AST (y hệt `_calls` của test): `surface_cowork` gọi **cả** `check_input` **và** `check_output` ⇒ 2 assert đều xanh.

### IR-C3 — contracts (`contracts/**`)
1. Sinh schema thẻ **từ một nguồn** (không chép tay):
```bash
.venv/bin/python -c "import json; from services.runtime.ai.chat_card_schema import chat_card_schema; \
print(json.dumps(chat_card_schema(), ensure_ascii=False, indent=2))" > contracts/schemas/chat_card.schema.json
```
2. `contracts/openapi/agentos-core.yaml`: thêm `POST /chat` — request = union 4 kind (`discriminator: kind`, `additionalProperties: false`), header `Idempotency-Key` (required khi `kind=confirm`), `200` = `text/event-stream` (mô tả part types + `$ref` `chat_card.schema.json` cho `data-chat_card.data`), `401/403/404/409/422/429/503` = `application/problem+json`.
3. `make contracts-check` phải diff = 0 sau codegen.

### IR-C4 — 3 code lỗi chính xác (`services/api/error_registry.py`) — *nên có, không chặn*
```python
ErrorDefinition("CHAT_CONFIRMATION_NOT_FOUND", "chat-confirmation-not-found",
                ErrorCategory.VALIDATION, 404, False,
                "Không tìm thấy việc cần xác nhận", "Confirmation not found"),
ErrorDefinition("CHAT_CONFIRMATION_CONSUMED", "chat-confirmation-consumed",
                ErrorCategory.CONFLICT, 409, False,
                "Việc này đã được xác nhận", "Confirmation already used"),
ErrorDefinition("CHAT_PLAN_HASH_MISMATCH", "chat-plan-hash-mismatch",
                ErrorCategory.CONFLICT, 409, False,
                "Nội dung việc đã thay đổi", "The plan changed since the preview"),
```
Rồi trong `routes_chat_gateway.py` đổi **đúng 1 chỗ** (`_CONFIRM_PROBLEM`) sang code mới — status/`reason` không đổi, chỉ `type` URI thành `/problems/chat-confirmation-consumed` v.v. như plan §2.1.

### IR-C5 — permission: **KHÔNG CẦN GÌ**
`intent.route` (`permissions.py:296`, `_ALL_ROLES`) và `runs.trigger` (`:221`, `_RUNS_TRIGGER`) **đã đăng ký**. `finance.lead` có `finance.tax_lead`+`finance.operator` ⇒ nằm trong `_RUNS_TRIGGER` ⇒ golden chạy được (test pin cả 2 key tồn tại trong `PERMISSIONS`).

### IR-C6 — baseline hợp đồng lỗi (bước E của pre-commit hook)
Có file route mới ⇒ `scripts/error_contract_inventory.py --check-baseline` có thể đỏ. Integ chạy `.venv/bin/python scripts/error_contract_inventory.py` và refresh baseline **trong cùng MR** (em không chạm `docs/reports/**`).

---

## 5. ĐỎ CÓ SẴN / KHÔNG PHẢI DO EM (§10)

`bash scripts/lint-guardrails.sh` whole-repo: **8 BLOCK, 0 thuộc file của em** (đã `grep` xác nhận = 0). Cả 8 là "legacy name" của 2 agent song song đang viết dở:
```
apps/cowork/src-tauri/src/http.rs:234                 [agent]      ← agent cowork
services/runtime/activities/mcp_call.py:4             [Agent]      ← agent mcp
services/runtime/tools/mcp_policy.py:53,65,98,105,330 [archetype]  ← agent mcp
services/tests/test_mcp_policy.py:87                  [archetype]  ← agent mcp
```
`scripts/legacy_name_gate.py` ra đúng 8 hit đó. ⇒ **Không phải net-new failure của slice `chat`**; chủ sở hữu là agent `mcp`/`cowork` (họ chưa xong). Em **không sửa file của họ** (ranh giới brief Wave 1).

---

## 6. QUYẾT ĐỊNH / LỆCH CÓ CHỦ ĐÍCH — orchestrator + reviewer đọc kỹ

| # | Quyết định | Vì sao | Ảnh hưởng ai |
|---|---|---|---|
| **D1** | **Id trên wire = intent label**: `next_steps[].id`, `chip_id`, `form_id` đều là label (`workflow:wf_leave_request`) | §2.1 bắt "chip_id → label tra từ `next_steps` của lượt trước, **không đoán**" nhưng **không có chỗ lưu** card lượt trước (không bảng, không cột) ⇒ chỉ có 2 cách: (i) thêm DDL/state (ngoài phạm vi, §13.1.6) hoặc (ii) id tự mô tả = label, round-trip chính xác, và **gateway vẫn kiểm `chosen_label in allowed`** nên chip giả mạo không nới quyền. Chuỗi ví dụ `"leave_request"` của §2.3 là *ví dụ giá trị*, field contract (`id: string`) không đổi; `"workflow:wf_leave_request"` **chứa** `leave_request` nên assert b1–b4/b5–b7 của golden vẫn khớp | agent `cowork` (FE phải gửi lại đúng `id` nhận được — đã là hành vi tự nhiên) |
| **D2** | `input_fields` có **key thứ 6** `principal_sub` | §2.5 liệt kê 5 key, nhưng cùng §2.5 yêu cầu test "(d) principal khác ⇒ 404"; `human_tasks` **không có cột owner** ⇒ không lưu owner trong payload thì **không thể** kiểm chủ sở hữu | không ai (nội bộ) |
| **D3** | `peek_confirmation` (đọc, không tiêu) trước khi gate `runs.trigger` | 403 **không được** làm mất xác nhận của user; quyết định tiêu vẫn do **một câu UPDATE** | — |
| **D4** | `RETURNING id, input_fields, worker_id, workflow_id` (plan viết `RETURNING id`) | cùng `WHERE`, vẫn một câu; cần `params` để start run mà không đọc lại (tránh TOCTOU thứ hai) | — |
| **D5** | 404/409 dùng code đã đăng ký + `extensions.reason` | `error_registry.py` là file dùng chung ⇒ IR-C4 | integ |
| **D6** | `next_steps` **sau câu trả lời KB** sinh từ `t0_top ∩ allowed ∩ (workflow:/skill:/action:)` + title từ registry | §1 bước 16 nói chip từ `definition_json.next_steps` — đúng cho **sau khi run xong** (em dùng đúng vậy), nhưng **câu trả lời KB không có workflow nào** để đọc `next_steps`. Nguồn em chọn vẫn là **DỮ LIỆU** (corpus ví dụ kNN của chính lượt đó + registry title) + **RBAC-filtered**, **không LLM**, generic cho mọi use case | agent `kb-seed`: b1–b4 cần `workflow:wf_leave_request` nằm trong top-k của câu "1 năm nghỉ phép bao nhiêu ngày?" ⇒ **G-14 (≥8 paraphrase) là điều kiện để chip xuất hiện**. Nếu không có ví dụ, thẻ `next_steps` sẽ **vắng** (không bịa chip) |
| **D7** | Mỗi lượt KB tạo **1 `kb_conversation` mới** | `kb_message` có FK → `kb_conversation(id)`; `create_conversation` tự sinh id `kbc_*`, **không** nhận id ngoài; không có cột map `conversation_id` của Cowork ⇒ pin được thì phải thêm DDL (ngoài phạm vi) | **nợ** (§7): follow-up rewrite R-29 chưa thấy lượt Cowork trước |
| **D8** | Relay **poll DB 1 s** (trần 150 s), có hook `wait_for_event` để chuyển sang event-driven | nguồn sự thật là `runs.status`; bám từ vựng event của bus sẽ giòn. Hook được test dùng (không sleep thật) | **nợ** (§7) |
| **D9** | Surface `cowork` gọi `check_output` **thêm** (KB cascade đã tự gọi với surface `kb_chat`) | rules §4.5: **mỗi** bề mặt hội thoại phải gọi `check_input`+`check_output`; policy là **data theo surface** nên verdict của `kb_chat` không đại diện cho `cowork` | +1 lời gọi guard/lượt KB |
| **D10** | `rebuild_plan` trả `gate="allow"` | S5 nói "ask", **người đã trả lời** ⇒ plan được phép NGAY. Để `ask` thì caller nào đi qua `dispatch.dispatch` sẽ **âm thầm preview lại** việc đã duyệt (silent-wrong) | — |
| **D11** | `kind=confirm` + `decision=cancel` ⇒ **tiêu** xác nhận rồi trả text "em bỏ qua" | tiêu để không replay được; §2.3 không có thẻ "đã huỷ" nên dùng văn xuôi của chính ta (không phải output model ⇒ không vướng luật giữ chữ) | agent `cowork` (FE không cần thẻ mới) |
| **D12** | Non-run effectful kind (vd `action:`) ⇒ thẻ `held(policy_denied)`, không dựng thẻ `confirm` | `dispatch._dispatch_action` nói rõ `tools/call` thuộc T-16; đưa thẻ confirm mà server không honour được là hứa suông | — |
| **D13** | `held.reason` có **3** giá trị `verify_failed|guard_blocked|policy_denied` | §2.3 chỉ cho ví dụ `verify_failed`; union đóng cần từ vựng để render được guard-block và policy-deny | reviewer narrow được nếu muốn |

**Em KHÔNG tự đổi hợp đồng một phía ở đâu cả**: mọi field/shape của §2 giữ nguyên; D1/D2/D4/D5/D6/D13 là *chọn giá trị / bổ khuyết chỗ §2 chưa đủ để chạy*, đã ghi ở đây để orchestrator phán quyết.

---

## 7. NỢ KỸ THUẬT đề nghị ghi `docs/techdebt/TECHDEBT.md` (file của integ)

| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| P2 | api | Lượt KB từ Cowork tạo `kb_conversation` mới mỗi lượt (D7) ⇒ rewrite follow-up R-29 không thấy lượt trước; transcript KB bị phân mảnh | thêm cột `kb_conversation.external_ref` (hoặc bảng map) + `create_conversation(..., external_ref=)`; chat layer resolve-or-create |
| P3 | api | `relay_run_status` poll 1 s thay vì subscribe `sse_bus.topic_run_events` (D8) | truyền `wait_for_event` = subscribe bus (hook đã có, không đổi hợp đồng) |
| P3 | api | 3 code lỗi canonical cho cổng xác nhận chat chưa đăng ký (D5/IR-C4) ⇒ `type` URI chưa đúng plan §2.1 | áp IR-C4 |

---

## 8. CHO AGENT KHÁC / GOLDEN SCRIPT (§4.3 của plan)

- **b1–b4**: `POST /api/chat {"surface":"cowork","conversation_id":"…","message":{"kind":"text","text":"1 năm nghỉ phép bao nhiêu ngày?"}}` ⇒ header `x-vercel-ai-ui-message-stream: v1`; frame `text-delta` chứa `"12"` (nếu KB trả lời được + verifier qua); thẻ `citation`; thẻ `next_steps` chứa `leave_request` **nếu** `intent_example` của `workflow:wf_leave_request` đã seed (D6).
- **b5–b7**: lượt 2 `{"kind":"text","text":"log giúp nghỉ phép thứ 3 tuần sau"}` ⇒ T1 OFF: thẻ `clarify` → gửi `{"kind":"chip","of_turn":"<turn>","chip_id":"workflow:wf_leave_request"}` ⇒ thẻ `form` với `fields[start_date].value == "2026-10-20"` (nếu chạy đúng ngày 16/10/2026; script nên tự tính thứ 3 tuần sau theo `Asia/Ho_Chi_Minh`), `days` required.
- **b8**: `{"kind":"confirm","of_turn":"<turn>","plan_hash":"<từ thẻ form/confirm>","decision":"approve"}` + header `Idempotency-Key` ⇒ thẻ `run_status{phase:"pending"|"running"}` + `run_id`. **Âm tính**: sửa 1 ký tự `plan_hash` ⇒ **409** (`reason=plan_hash_mismatch`) + `SELECT count(*) FROM runs` không đổi.
- **b12**: khi run `awaiting_approval` ⇒ lượt confirm phát thẻ `approval{state:"pending",approver_role:"finance.approver"}` rồi `finish`; script nối lại bằng `GET /api/runs/{id}/events`.
- **b16**: sau khi run xong, lượt confirm phát `next_steps` sinh từ `definition_json.next_steps` của pack ⇒ **agent `mcp`** nên cho mỗi entry một key **`target`** là label (vd `{"target":"workflow:wf_leave_request","label":"Xin nghỉ phép"}`); `id`/`label` thuần cũng chạy nhưng chip đó sẽ không khởi động được việc (D1).
- **Agent `cowork` (FE)**: parse `data:` JSON, switch `type`; `data-chat_card` → switch `data.card`; **card lạ ⇒ bỏ qua, vẫn render text**; gửi lại `id` của chip/form **nguyên văn**; `plan_hash` lấy từ thẻ `form`/`confirm` và gửi kèm `Idempotency-Key`.

## 9. FILES CHANGED (chỉ của em)
```
services/api/routes_chat_gateway.py            (mới, 393)
services/runtime/ai/chat_card_schema.py        (mới, 293)
services/runtime/ai/chat_cards.py              (mới, 499)
services/runtime/ai/chat_stream.py             (mới, 241)
services/runtime/ai/chat_confirm.py            (mới, 293)
services/runtime/ai/surface_cowork.py          (mới, 367)
services/tests/test_chat_cards_schema.py       (mới, 280 · 32 test)
services/tests/test_chat_stream_frames.py      (mới, 254 · 19 test)
services/tests/test_chat_confirm_toctou.py     (mới, 249 · 13 test, PG thật)
services/tests/test_chat_gateway_routes.py     (mới, 447 · 25 test)
docs/_handoff/v3-golden2-leave-chat-done.md    (handoff này)
```
