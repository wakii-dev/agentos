# v3-golden2-leave · Stage 1 · Agent `mcp` — handoff (DONE)

> Plan (SoT): `docs/_handoff/v3-golden2-leave.md` §3 Stage 1 Agent `mcp`
> Deliverables: **G-01 … G-10** (T-16: `mcp.call` + client hub + policy-as-data + mock + seed pack)
> Repo verified: `git remote get-url origin` → `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git` ✅
> Status: **DONE** — 2026-10-16 · **KHÔNG commit, KHÔNG push** (theo lệ Wave 1)
> Harness component (§0): **Tool** (hub) · **Validation** (2 chiều jsonschema) · **Governance** (policy + L3 approval gate) · **AgentOps/Observability** (`tool_invocations` + metric) · **Context** (`manager_lookup`, pack)

---

## 1. Trạng thái deliverable

| ID | Deliverable | Trạng thái | Bằng chứng |
|---|---|---|---|
| G-01 | DDL một nguồn: `mcp_servers`, `mcp_server_tools`, `tool_invocations`, `user_manager_override` | ✅ | 9 statement · apply ×2 trên DB trắng exit 0 · 4 bảng · 8 named CHECK |
| G-02 | `mcp_client_hub`: resolve, token strategy, gọi **qua `http_gateway.fetch`** | ✅ | `test_mcp_client_hub.py` 13 pass (gồm SSRF thật) |
| G-03 | Policy per-tool dạng DATA, allow-list = **giao** 2 lớp, cache + invalidate | ✅ | `test_mcp_policy.py` 18 pass |
| G-04 | `activities/mcp_call.py`: 5 bước, idempotency UPSERT-trước-gọi, validate, redact, metric | ✅ | `test_mcp_call_activity.py` 15 pass (2 lần gọi = **1** outbound) |
| G-05 | `directory/manager_lookup.py` 3 nguồn + `None` ⇒ hỏi lại | ✅ | `test_manager_lookup.py` 14 pass |
| G-06 | Mock MCP bằng **chính SDK `mcp`** lowlevel + fixture + `/__stats` + `/__fixture` | ✅ | selftest trong image + smoke HTTP thật (401/422/replay/`/mcp`) |
| G-07 | Manifest k8s mock (ClusterIP only, `readOnlyRootFilesystem`, `runAsNonRoot`) | ✅ | `kubectl apply --dry-run=client` 4 object OK |
| G-08 | Loader **generic** `seed_worker_pack(store, pack)` + pack DATA | ✅ | `test_workforce_seed_pack.py` 20 pass |
| G-09 | `scripts/seed_worker_pack.py` CLI (`--pack`, `--tenant`, `--dry-run`, `--list`) | ✅ | `--list` + `--dry-run` exit 0 |
| G-10 | Test 6 file, mỗi nhóm **đỏ-khi-gỡ** | ✅ | **93 passed** (`-n 2`, 23.8s) |

**Tổng: 93 test backend xanh. Không có ❌/stub.**

---

## 2. ⚠️ FACT-FIX cho plan (§2: thấy plan lệch code thật ⇒ ghi handoff, báo orchestrator)

### F-1 (BLOCKING cho IR) — `mcp` SDK **KHÔNG** được vào `services/requirements.txt`

Plan §3 INTEGRATION REQUESTS ghi `requirements.txt` `mcp>=2.3,<3`. **Áp IR đó sẽ làm vỡ image API/worker.** Bằng chứng thật (đã chạy):

```
$ .venv/bin/pip install 'mcp>=2.3,<3'
Successfully installed mcp-2.3.0 mcp-types-2.3.0 sse-starlette-3.5.0 starlette-1.8.0
ERROR: pip's dependency resolver ... dependency conflicts.
prometheus-fastapi-instrumentator 7.1.0 requires starlette<1.0.0,>=0.30.0, but you have starlette 1.8.0 which is incompatible.
fastapi 0.115.2 requires starlette<0.41.0,>=0.37.2, but you have starlette 1.8.0 which is incompatible.
```

| Gói | Yêu cầu | `services/requirements.txt` pin |
|---|---|---|
| `mcp 2.3.0` | `sse-starlette>=3.0.0`, `starlette>=0.27` | — |
| `sse-starlette 3.5.0` | `starlette>=0.49.1` | `sse-starlette>=2.1.3,<3.0` |
| `fastapi 0.115.2` | `starlette<0.41.0` | `starlette>=0.37.2,<0.39` |

**Root cause theo tầng (§13.3.3):** mock MCP là **container riêng**, không phải service API — nhưng IR lại đặt dep vào closure của service API. Sai tầng.

**Sửa một lần, đúng tầng (§13.3.4):** dùng tiền lệ đã có — `tools/llm_sim/requirements.txt` ("standalone … **NOT the services image**"). ⇒ `mcp>=2.3,<3` vào **`tools/mcp_mock/requirements.txt`**. `services/requirements.txt` **KHÔNG đổi**.

Hệ quả thiết kế (đã phản ánh vào code):
- `services/runtime/**` **không import `mcp`** ở đâu cả. Hub nói **HTTP thuần** qua `tools/http_gateway.fetch` (đường ra DUY NHẤT) — khớp **AD-1** (biên MCP `/mcp` `tools/call` ngoài slice này). Đổi transport sau chỉ sửa `_post_tool_call`.
- Mock tách 2 lớp: `tools/mcp_mock/__init__.py` (**thuần, không import `mcp`** — một nguồn descriptor) + `server.py` (wiring SDK). Nhờ vậy `test_mcp_mock_contract.py` deep-equal được **không cần** `mcp` trong `.venv` — và có một test **ép** `mcp` phải vắng mặt khỏi `.venv`.

**`.venv` đã KHÔI PHỤC nguyên trạng** (3 agent song song dùng chung):
```
$ .venv/bin/pip check
No broken requirements found.
  fastapi = 0.115.2 · starlette = 0.38.6 · sse-starlette = 2.4.1
  httpx = 0.28.1 · httpx2 = 2.13.1 · jsonschema = 4.26.0 · mcp = absent
EventSourceResponse OK        # sse_starlette vẫn chạy (dep của agent `chat`)
```
`services/requirements.txt` có `M` trong `git status` là **thay đổi sẵn có của Wave 1** (granian/R-37, ADR-0067) — **không phải của tôi**.

### F-2 (BLOCKING cho `chat` + Stage integ) — **không có writer nào set `runs.status='degraded'`**

Plan §4.3 b11 yêu cầu nhánh `balance = 0` ⇒ run **`degraded`** + card `run_status{phase:"degraded", degraded_reason≠null}`. Đã grep toàn `services/`:

```
$ grep -rn "degraded" services/ --include=*.py | grep -v "_status_vocab.py|/tests/|migrations"
# → chỉ có: reconciliation/hook.py (ProjectionTrustOutcome), metrics/product_funnel*.py
#           (run_STEPS.status='degraded' cho bước-máy edge)
# → KHÔNG có set_run_status(..., "degraded") ở bất kỳ đâu
```

`degraded` **có** trong vocab `runs.status` (`_status_vocab.py`) nhưng **chưa có writer**. Engine chỉ có 3 đường kết thúc: `succeeded` · `failed` (governance deny → `ApplicationError` → `GOVERNANCE_DENIED: …`) · `cancelled`.

**Nhánh âm tính VẪN quan sát được hôm nay** (đủ cho b11 nếu assert đổi): guard `check_balance.balance_days >= days` false ⇒ `create_ticket` bị **skip** ⇒ **0 lời gọi SSC** (kiểm bằng mock `/__stats`), và blackboard có `outputs.create_ticket.skipped == true` + `vars.check_balance.balance_days == 0`.

**Cần orchestrator quyết** (không tự đổi hợp đồng một phía):
- (a) `chat` map `phase="degraded"` từ `outputs.<step>.skipped` + lý do ⇒ không cần engine đổi; **hoặc**
- (b) cấp một writer `set_run_status(run_id,"degraded", …)` ở engine (ngoài FILES TO WRITE của tôi, và là thay đổi determinism-sensitive ⇒ phải `workflow.patched`).

### F-3 (không chặn) — pack **không** validate theo `templates/_schema/workflow-dsl.v1.json`

```
$ .venv/bin/python -m jsonschema -i .../hr-leave-request.json templates/_schema/workflow-dsl.v1.json
… : 'nodes' is a required property
```
**Đúng như plan dự liệu** (`|| echo "CHECK: DSL schema diff"`). Lý do: `workflow-dsl.v1.json` mô tả **graph của Builder** (`nodes`/`edges`), còn pack mang **definition đã compile** (`steps`) — đúng shape `workflow_versions.definition_json` mà `build_workflow_definition` sinh ra, và là shape engine thực thi. Không phải lỗi; pack không phải tài liệu builder-graph.

### F-4 (lệch plan, có chủ đích) — quy trình **3 step**, không phải 4

Plan ghi "4 step: `mcp_call` → `evaluator` → `approval` → `mcp_call`". Đã kiểm `services/runtime/specs/step_vocab.py`: `evaluator` là **designer kind**, `map_designer_kind` cho ra `ai_generated` **nếu có `skill_spec`**, ngược lại → **`noop`**. Một `noop` **không tính gì cả** ⇒ nếu để `evaluator` rỗng thì quy tắc số dư **không chạy** và `balance=0` vẫn mở phiếu SSC — đúng loại **silent-wrong** §0 cấm.

⇒ Quy tắc số dư được đặt ở nơi engine **thực sự enforce**: **`guard`** của `manager_approval` + `create_ticket`, chạy bằng **evaluator deterministic dùng chung** `services/runtime/specs/guard.py` (simpleeval, compound-correct, **không LLM**) — vẫn thoả "quy tắc số dư deterministic, không LLM" của b11. 3 step đều là bước **thật**, không có bước trang trí.

### F-5 (sửa bug của chính tôi, ghi lại vì nó là governance) — L3 floor chỉ áp cho **write**

Bản đầu tôi áp `max(L_tool, L3)` cho **mọi** lời gọi theo nghĩa chữ của §2.8 bước 3. Seed-time gate lập tức bắt:

```
ValueError: step 'check_balance' calls an L3 tool but no 'approval' step is an ancestor of it
```

Tức là **đọc số dư phép cũng đòi người duyệt** — vô lý, và trái chính dữ liệu plan yêu cầu (b0: `L1` inside / `L3` ssc; b9 gọi `leave_balance` không có approval trước). Root cause: sai tầng — floor thuộc hành vi **ghi**, không thuộc mọi lời gọi.
⇒ `effective_level(tool_level, *, effects)`: `write` ⇒ `max(tool, L3)`; `read` ⇒ giữ nguyên. Default `effects="write"` (thiếu tham số ⇒ **nghiêm hơn**). Pin bằng 3 test.

---

## 3. Context7 — `mcp` SDK (bắt buộc, verified 2026-10-16)

- Library id: `/modelcontextprotocol/python-sdk/v2.3.0` (reputation High, benchmark 92.3). Versions: `v1.12.4, v2.0.0, v2.3.0` ⇒ **2.3.0 mới nhất**.
- **Plan đúng, SDD 7.3 sai** — xác nhận bằng import thật:
```
python 3.12.13 | mcp 2.3.0
mcp lowlevel OK: mcp.server.lowlevel.server | streamable_http_app: True
Tool fields: ['annotations','description','execution','icons','input_schema','meta','name','output_schema','title']
TransportSecuritySettings fields: ['allowed_hosts','allowed_origins','enable_dns_rebinding_protection']
custom_starlette_routes: True | transport_security: True
CallToolResult fields: ['content','is_error','meta','result_type','structured_content']
CallToolRequestParams fields: ['arguments','input_responses','meta','name','request_state','task']
Tool dump by_alias: ['description','inputSchema','name','outputSchema']
Tool dump plain  : ['description','input_schema','name','output_schema']
```
  → `Tool.input_schema` **snake_case** ✅ · `streamable_http_app` tồn tại ✅ · **không có** `from mcp.server import MCPServer` ✅ (SDD 7.3 sai).
- API v2: handler là **constructor kwargs** `Server(name, on_list_tools=…, on_call_tool=…)`, chữ ký `async (ctx: ServerRequestContext, params) -> Result`.
- **SDK v2 KHÔNG tự validate jsonschema** ⇒ tự `jsonschema.validate` ở **cả hub, activity và mock** (mock validate để không che hợp đồng sai).
- Các version khác đã dùng: `jsonschema 4.26.0`, `httpx 0.28.1`, `httpx2 2.13.1`, `starlette 0.38.6`, `fastapi 0.115.2` (đều đọc từ `.venv` thật).

---

## 4. FILES WRITTEN (đúng FILES TO WRITE §3 · 0 file của agent khác)

```
services/runtime/tools/mcp_schema_ddl.py                      (mới, 257)
services/runtime/tools/mcp_client_hub.py                      (mới, 343)
services/runtime/tools/mcp_policy.py                          (mới, 339)
services/runtime/activities/mcp_call.py                       (mới, 336)
services/runtime/directory/__init__.py                        (mới,  26)
services/runtime/directory/manager_lookup.py                  (mới, 255)
services/runtime/workforce_seed/__init__.py                   (mới,  29)
services/runtime/workforce_seed/loader.py                     (mới, 373)
services/runtime/workforce_seed/packs/hr-leave-request.json   (mới, DATA)
scripts/seed_worker_pack.py                                   (mới, 138)
tools/mcp_mock/__init__.py                                    (mới, 274)
tools/mcp_mock/server.py                                      (mới, 308)
tools/mcp_mock/Dockerfile                                     (mới)
tools/mcp_mock/fixtures/inside.json                           (mới, DATA)
tools/mcp_mock/fixtures/ssc.json                              (mới, DATA)
infra/kind/mcp-mocks.yaml                                     (mới)
services/tests/test_mcp_client_hub.py                         (mới, 228)
services/tests/test_mcp_call_activity.py                      (mới, 270)
services/tests/test_mcp_policy.py                             (mới, 238)
services/tests/test_manager_lookup.py                         (mới, 215)
services/tests/test_workforce_seed_pack.py                    (mới, 321)
services/tests/test_mcp_mock_contract.py                      (mới, 203)
```

**2 file THÊM ngoài danh sách** (cùng trong thư mục tôi sở hữu độc quyền ⇒ 0 write-conflict; nêu rõ để orchestrator duyệt):
- `tools/mcp_mock/requirements.txt` — **bắt buộc** cho F-1 (Dockerfile cần nó; đây chính là chỗ `mcp` được phép tồn tại).
- *(không thêm `catalog.py`)* — lớp thuần nằm trong `tools/mcp_mock/__init__.py` để giữ đúng danh sách file.

Mọi file **≤ budget** (route ≤400 · khác ≤500 · test ≤800): lớn nhất là `loader.py` 373 và `test_workforce_seed_pack.py` 321.

---

## 5. HỢP ĐỒNG BIÊN đã hiện thực (đối chiếu §2.8 / §2.10)

### 5.1 Step DSL cho một lời gọi tool (DATA trong pack) — khớp §2.8
```jsonc
{ "id":"check_balance", "type":"activity", "activity":"mcp_call", "depends_on":[],
  "title":"Kiểm số dư phép", "outputs":["balance_days"],
  "inputs":{ "run_id":"${run_id}", "step_id":"check_balance",
             "server":"inside", "tool":"leave_balance",
             "idempotency":"none",
             "arguments":{"employee_id":"${initiator}"} } }
```
**Lệch §2.8 có chủ đích (nhỏ, cần biết):** §2.8 đặt `output_schema` **trong step**. Code đọc `output_schema` từ **`mcp_server_tools`** (registry) chứ không từ step. Lý do: schema trong step là dữ liệu do người soạn pack viết → có thể lệch với schema server thật, và một step tự khai schema lỏng hơn sẽ **vô hiệu hoá** lớp Validation. Registry là một nguồn; `test_mcp_mock_contract.py` deep-equal registry ⇄ mock. `timeout_s` cũng từ `mcp_servers` (operator), không từ step.

### 5.2 Activity trả về
```jsonc
{ "ok":true, "output":{...}, "idempotency_key":"sha256:…",
  "server":"inside", "tool":"leave_balance", "latency_ms":41,
  "delegation_level":"L1", "reused":false,
  "<mọi key của output>": "…"   // flatten để ${balance_days} bind được
}
```
Chữ ký thật: `async def mcp_call(ctx: dict, **inputs) -> dict` — theo **convention REGISTRY** (`worker_activities.py:426` gọi `await fn(ctx_dict, **payload)`); §2.8 viết `mcp_call(payload: dict)` là shape **Temporal nhìn thấy**, do wrapper bridge.

Lỗi: `McpCallActivityError(message_vi, reason=…)`, `reason ∈ {policy, schema, http, ssrf, timeout, auth, not_permitted}`.

### 5.3 `ManagerRef` (§2.7) — khớp 100%
`{"username","email","display_name","source","resolved_at"}`, `source ∈ {keycloak, hrm, user_override}`. Thứ tự resolve: claim `manager` → MCP `hrm.manager_of` → `user_manager_override` → **`ManagerNotFound` (hỏi lại, KHÔNG đoán)**.
⚠️ `Principal` (`services/api/auth.py:99`) **không có field `manager`** ⇒ nguồn 1 nhận `claims: dict | None` (claims token đã decode). Caller không có claims thì rơi xuống nguồn 2 — không bịa attribute.

### 5.4 Bảng ↔ 2 phía ↔ test (§2.10)

| Hợp đồng | Phía A | Phía B | Test |
|---|---|---|---|
| `mcp_call` ⇄ mock | `activities/mcp_call.py` | `tools/mcp_mock/*` | `test_mcp_mock_contract.py` (13) — deep-equal fixture ⇄ pack ⇄ **row DB đã seed** |
| `tool_invocations` idempotency | activity | DDL `mcp_schema_ddl.py` | `test_mcp_call_activity.py` — 2 lần gọi = **1** outbound |
| pack `inputs` ⇄ form §2.4 | pack DATA | card `form` (agent `chat`) | `test_workforce_seed_pack.py::test_inputs_round_trip_to_the_form_contract` |
| policy ⇄ gate | `mcp_policy` | `mcp_server_tools` rows | `test_mcp_policy.py` (18) |

**Cho agent `chat` (§2.4 `form`):** đọc `workflow_versions.definition_json.inputs`; `required` ⇔ `inputs[].required`; field kỹ thuật là `inputs[].advanced == true` (chỉ `leave_type`). `next_steps` đọc `definition_json.next_steps` (`[{id,label,title,kind}]`) — **dữ liệu, không LLM** (B-e).

---

## 6. INTEGRATION REQUESTS (Stage `integ` áp — đoạn code chính xác)

### IR-M1 — migration (`services/runtime/migrations/mcp_hub.py`, MỚI)
```python
"""Migration: MCP tool hub (T-16) — mcp_servers / mcp_server_tools /
tool_invocations / user_manager_override.

DDL TEXT không ở đây: nó ở services/runtime/tools/mcp_schema_ddl.py, module mà
test + seed CLI đã chạy — nên migration và test áp CÙNG một text (một schema path).
Idempotent: mọi statement IF NOT EXISTS (đã verify apply ×2 trên DB trắng, exit 0).
"""
from __future__ import annotations

import logging

from ..tools.mcp_schema_ddl import statements

logger = logging.getLogger(__name__)


def apply_postgres(conn) -> None:
    """Apply the MCP hub tables to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for sql in statements():
            cur.execute(sql)
    conn.commit()
    logger.info("mcp hub schema applied (%d statements)", len(statements()))


__all__ = ["apply_postgres"]
```

### IR-M2 — đăng ký migration (`services/runtime/migrations/__init__.py`)
Thêm import cạnh dòng 110 (`from .intent_gateway import …`):
```python
from .mcp_hub import apply_postgres as _apply_mcp_hub_postgres
```
Và gọi **SAU** `_apply_intent_gateway_postgres(conn)` (dòng ~463), trước `_apply_cross_tenant_policies_postgres`:
```python
    # MCP tool hub (T-16): mcp_servers + mcp_server_tools (schema snapshot +
    # per-tool policy) + tool_invocations (idempotency ledger ⇒ a Temporal retry
    # cannot double-file a ticket) + user_manager_override (manager directory).
    # Không phụ thuộc pgvector; đặt sau intent gateway cho gọn nhóm "v3 chặng 1".
    _apply_mcp_hub_postgres(conn)
```
⚠️ **FK:** `mcp_server_tools` tham chiếu `mcp_servers(tenant_id, server_key)` nên 2 bảng phải cùng một pass — `statements()` đã trả đúng thứ tự.

### IR-M3 — đăng ký activity (`services/runtime/activities/__init__.py`)
⚠️ **Plan ghi sai target**: `worker_activities.py::all_activities` lặp `REGISTRY.items()`, mà `REGISTRY` do `activities/__init__.py` nạp. Nên chỗ cần sửa là:
```python
# MCP tool call (T-16): gọi hệ thống công ty qua registry tool, policy-gated,
# idempotent theo (run_id, step_id). Không import SDK `mcp` (xem F-1).
from . import mcp_call as _mcp_call  # noqa: F401,E402
```
**Không** cần sửa `worker_activities.py`. Verify: `python -c "from services.runtime.activities import REGISTRY; print('mcp_call' in REGISTRY)"` → `True`.

### IR-M4 — `requirements.txt`: **KHÔNG THÊM GÌ**
Xem **F-1**. `mcp>=2.3,<3` đã nằm ở `tools/mcp_mock/requirements.txt`. **Đừng** thêm `mcp` vào `services/requirements.txt` — sẽ kéo `starlette 1.8.0` và vỡ `fastapi 0.115.2` + `prometheus-fastapi-instrumentator`.

### IR-M5 — seed lúc boot (`services/api/_app_bootstrap.py`)
Sau `seed_registries`, fail-safe log-không-raise như các seeder khác:
```python
    # Workforce packs (T-16): nhân viên số + tool registry + quy trình published,
    # từ DATA. Tắt mặc định ở prod; bật bằng AGENTOS_SEED_DEMO_PACKS=1 (cùng cờ
    # agent kb-seed dùng cho seed_kb_pack) — đọc qua config module, không os.getenv.
    try:
        from services.runtime.workforce_seed import available_packs, seed_worker_pack
        for pack_id in available_packs():
            seed_worker_pack(store, pack_id)
    except Exception as exc:  # noqa: BLE001 — boot không được chết vì seed demo
        logger.warning("workforce pack seed failed (non-fatal): %s", exc)
```
*(Cờ `AGENTOS_SEED_DEMO_PACKS` phải khai trong config module — §6.3 chặn `os.getenv` ngoài allowlist.)*
Hoặc bỏ qua IR này và seed bằng CLI ở §4.2 của plan (đường tôi đã verify).

### IR-M6 — `tool_catalog_store._NAME_RE`: **KHÔNG cần**
Plan nêu khả năng phải cho `_NAME_RE` nhận dot-namespace (`inside.leave_balance`). **Không cần**: MCP tool nằm ở bảng riêng `mcp_server_tools` (`server_key` + `tool_name` tách cột), không đi qua `tool_catalog`. §13.1.6 phạm vi tối thiểu ⇒ không chạm.

### IR-M7 — `permissions.py`: **KHÔNG cần** (đúng như plan dự đoán).

### IR-M8 — `ai/activity_graph.py::ACTIVITY_BY_SKILL_TYPE`: **KHÔNG cần**
`mcp_call` được gọi qua step `type:"activity"` + `activity:"mcp_call"` đã khai tường minh trong definition; `ACTIVITY_BY_SKILL_TYPE` chỉ dùng để **suy ra** activity từ designer kind. Thêm vào sẽ khiến `map_designer_kind` đổi hành vi cho một kind mới — vẽ vời.

### IR-M9 — `infra/docker/*.Dockerfile`: **KHÔNG cần**
Pack nằm trong `services/runtime/workforce_seed/packs/` ⇒ đã được `COPY services` phủ. (Mock có Dockerfile riêng.)

### IR-M10 — validator lúc activate (tuỳ chọn, nên có)
`mcp_policy.assert_approval_ancestor(definition, levels=…)` hiện được gọi ở **seed time** (loader). Để phủ cả đường activate của user, Stage integ có thể gọi thêm trong `spec_workflow.build_workflow_definition`. Không chặn Golden 2 (pack đã được gate khi seed).

---

## 7. EXIT GATE — output thật

```
$ pytest services/tests/test_mcp_{client_hub,call_activity,policy,mock_contract}.py \
         services/tests/test_{manager_lookup,workforce_seed_pack}.py -ra -q -n 2
93 passed in 23.81s

$ .venv/bin/python -c "from mcp.server import Server"
ModuleNotFoundError: No module named 'mcp'        ← CỐ Ý (F-1); kiểm ở closure của mock:
$ /tmp/mcpvenv/bin/python -c "from mcp.server import Server; print('mcp lowlevel OK')"
mcp lowlevel OK

$ .venv/bin/python -m jsonschema -i .../hr-leave-request.json templates/_schema/workflow-dsl.v1.json
'nodes' is a required property                     ← CHECK: DSL schema diff (xem F-3, đúng dự liệu plan)

$ docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev .
… naming to docker.io/library/mcp-mock:dev done    (build chạy --selftest bên trong)
$ docker run --rm mcp-mock:dev --selftest
selftest OK: inside — 2 tools, 2 seed rows
selftest OK: ssc — 1 tools, 1 seed rows
$ docker run --rm mcp-mock:dev          # thiếu --server phải fail loud
server.py: error: --server is required (one of: inside, ssc)

$ kubectl --context kind-agentos apply --dry-run=client -f infra/kind/mcp-mocks.yaml
deployment.apps/mcp-mock-inside created (dry run)
service/mcp-mock-inside created (dry run)
deployment.apps/mcp-mock-ssc created (dry run)
service/mcp-mock-ssc created (dry run)

$ grep -rn "leave_request\|nghỉ phép" services/runtime/tools services/runtime/activities \
       services/runtime/directory | grep -v packs/ | wc -l
0                                                   ← no per-case (§3.2)

$ bash scripts/lint-guardrails.sh
BLOCKED: legacy name: apps/cowork/e2e/golden2.spec.ts:12 …   ← của agent `cowork`, KHÔNG phải tôi
BLOCKED: legacy name: apps/cowork/src-tauri/src/http.rs:234 … ← của agent `cowork`, KHÔNG phải tôi
$ python3 scripts/legacy_name_gate.py --staged <22 file của tôi>
(exit 0 — LEGACY GATE CLEAN trên toàn bộ file của tôi)
```

**Thêm (ngoài gate, tự verify):**
```
DDL apply ×2 trên DB trắng: pass 1 OK / pass 2 OK (idempotent)
tables: ['mcp_server_tools','mcp_servers','tool_invocations','user_manager_override']
named CHECKs: chk_mcp_server_tools_{delegation_level,effects,idempotency,write_idempotent},
              chk_mcp_servers_{delegation_level,timeout,token_strategy},
              chk_user_manager_override_not_self

Regression (vùng liên quan): pytest test_tool*.py test_activit*.py test_api_fetch*.py
  test_step_vocab.py -n 2  → 132 passed, 7 skipped   (không thêm net-new failure)

Smoke HTTP thật của mock (uvicorn + curl):
  healthz 200 · không Bearer → 401 · thiếu field → 422 schema_violation
  Idempotency-Key K1 lần 1 → ticket SSC-123, calls=1
  Idempotency-Key K1 lần 2 → x-mock-replayed: 1, cùng ticket, calls=1   ← b14
  POST /mcp {"method":"tools/list"} → JSON-RPC result có inputSchema/outputSchema
```

⚠️ **1 lệnh gate chưa chạy:** `.venv/bin/python -m jsonschema …` đã chạy (F-3). Không có lệnh gate nào bị bỏ.
**Chưa chạy (không thuộc Stage 1):** deploy lên kind + golden2 E2E qua ingress — Stage `integ` §4.2–4.3.

---

## 8. Cho Stage `integ` — cách bật mock + seed (đã verify từng lệnh trừ `kind load`)

```bash
docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev .
kind load docker-image mcp-mock:dev --name agentos
kubectl --context kind-agentos apply -f infra/kind/mcp-mocks.yaml
.venv/bin/python scripts/seed_worker_pack.py \
  --pack services/runtime/workforce_seed/packs/hr-leave-request.json --tenant fptshop
```
Điều khiển mock trong golden script:
```bash
curl -s  http://mcp-mock-inside:8000/__stats          # {"calls":{...},"modes":{},"idempotency_keys":[...]}
curl -sX POST http://mcp-mock-ssc:8000/__reset        # giữa 2 lần chạy
curl -sX POST http://mcp-mock-inside:8000/__fixture \
     -H 'Content-Type: application/json' \
     -d '{"inside.leave_balance":"__negative__"}'     # nhánh balance=0 (b11)
```
**b0 assert sẵn đúng:** `mcp_servers` = 2 dòng · `mcp_server_tools` = **3** dòng (plan ghi 2 — pack còn khai `inside.manager_of` cho nguồn 2 của `manager_lookup`); `delegation_level` = `L1` inside / `L3` ssc; workflow `status='published'`, `visibility='tenant'`, có `next_steps`.
**b17 (0 PII trong log):** `tool_invocations.request_redacted` / `response_redacted` đi qua `Redactor` (`RedactionPolicy(domain="platform", feature="tools.mcp_call")`); redaction lỗi ⇒ ghi `{"__redaction_failed__": true}`, **không** ghi payload thô. Token người dùng **không** log, **không** persist.

---

## 9. Nợ kỹ thuật phát hiện (đề nghị orchestrator ghi `docs/techdebt/TECHDEBT.md`)

| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| P2 | runtime | **`runs.status='degraded'` có trong vocab nhưng không có writer** (F-2). Nhánh suy giảm hiện phải suy ra từ `outputs.<step>.skipped`. | Cấp writer `set_run_status(..,"degraded",..)` sau `workflow.patched`, hoặc bỏ `degraded` khỏi vocab `runs` nếu không dùng |
| P2 | runtime | `mcp_policy.assert_approval_ancestor` chỉ chạy ở **seed time**; đường activate của user chưa gọi (IR-M10) | gọi trong `spec_workflow.build_workflow_definition` |
| P2 | runtime | Token user passthrough tới Inside/SSC là **giả định chưa chứng minh** (OQ-8). Mock chỉ assert "có Bearer của người", không verify chữ ký | chờ metadata SSO công ty (OQ-41) |
| P3 | infra | Mock giữ counter/fixture/idempotency **in-memory** ⇒ buộc `replicas: 1` | đủ cho golden; nếu cần HA thì đẩy state ra Redis |
| P3 | runtime | `mcp_policy` cache TTL 30s + invalidate thủ công; chưa có route admin để sửa policy (ngoài seed) | thêm route admin khi có nhu cầu thật |
| P3 | test | `tools/mcp_mock/server.py` (lớp SDK) chỉ được test qua `--selftest` trong image, không qua pytest (SDK không ở `.venv` — F-1) | giữ nguyên; selftest là gate build-time |

---

## 10. Conformance gate §0 (tự kiểm trước khi tuyên bố xong)

1. **Component harness?** Tool (hub) · Validation (jsonschema 2 chiều) · Governance (policy intersection + L3 approval ancestor) · Observability (`tool_invocations` + `agentos_mcp_call_*`) · Context (`manager_lookup`, pack). ✅
2. **Reliability từ harness, không từ "LLM đúng hơn"?** ✅ Không có lời gọi LLM nào trong slice này. Quy tắc số dư = guard deterministic; kiểm định = jsonschema; chặn trùng = PK database.
3. **Fix ở tầng generic, dùng canonical path?** ✅ HTTP ra ngoài **chỉ** qua `http_gateway.fetch`; secret qua `api_credentials`/`session_vault`; redact qua `ai/redactor`; DDL theo khuôn `intent/schema_ddl`; activity theo khuôn `api_fetch`/REGISTRY; policy theo khuôn `guard/policy_store`. Không mở đường thứ hai.
4. **Fail-loud / degrade-to-resolvable, không silent-wrong?** ✅ 7 `reason` có biên; policy resolve lỗi ⇒ **deny** (không fallback); redaction lỗi ⇒ marker (không ghi thô); `manager_lookup` cạn nguồn ⇒ raise (không đoán); pack sai ⇒ refuse lúc seed; write tool **không thể** khai `idempotency='none'` (CHECK trong schema).
5. **Outcome đo được?** ✅ 93 test · `agentos_mcp_call_seconds{server,tool}` + `agentos_mcp_call_errors_total{server,tool,reason}` · `tool_invocations` (attempts/latency/status) là dữ liệu MTTR.
6. **Đã soi §3 (no per-case: grep=0, loader generic, pack là DATA) · §4 (không LLM) · §5 (PG-only, idempotent, ClusterIP, no `/api/` decorator — slice này không thêm route) · §6 (size/env/DRY/metric) · §13 (đọc trước khi viết, canonical path, không bịa symbol).** ✅
