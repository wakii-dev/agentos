# D4 Handoff: Ràng buộc Recording và Session theo phạm vi Workflow

## Trạng thái / Độ ưu tiên

Phân loại task đề xuất:

```text
P1 cho bug đúng-sai ở run-path
P2 cho quyết định kiến trúc D4 gốc
L2/L3: cần human approve kiến trúc trước khi implement
```

Vì sao:

- Đây không chỉ là vấn đề nhất quán UI/badge. Một production workflow có thể chạy với **sai login session** khi một workflow khác dùng lại cùng `agent_id`.
- Có thể gây lấy sai data, sai ngữ cảnh tài khoản/quyền, replay thất bại, hoặc rò rỉ chéo team (cross-team leak).
- Fix chạm vào schema, các bind path, activation workflow, run-start/session preflight, và migration/backfill — nên xử như **một MR có ý thức kiến trúc** (one architecture-aware MR).

## Tóm tắt ngắn

D4 ban đầu theo dõi một `cross-team taught-recording leak`: taught browser recording được resolve **global theo `agent_id`**.

Cùng một root cause cũng tồn tại cho login session:

```text
agent_id là global
recording/session ownership lại đặc thù theo workflow/team
```

Hiện tại, nhiều workflow có thể cùng `agent_id` nhưng khác `recording_id` và khác login session. Workflow definition có thể pin đúng `recording_id`, nhưng session vẫn được resolve theo **binding mới nhất của `agent_id` global**.

## Hành vi hiện tại

### Recording

Với published workflow definition, recording có thể được pin ở:

```text
workflow.definition_json
  -> steps[]
  -> config.agent_spec.operations[].params.recording_id
```

Ví dụ:

```text
wf_63a499680194 -> agent_id report_frt_vn -> recording rec_f52969ce576d
wf_05558d1816d2 -> agent_id report_frt_vn -> recording rec_b57792bb8c69
wf_afe3c347812c -> agent_id report_frt_vn -> recording rec_d7eda3c41a7c
```

Vậy recording **đã** được tách khi `recording_id` thật được lưu trong workflow definition.

### Session

Login session binding vẫn còn global theo agent:

```text
session_agent_binding:
- session_key
- agent_id
- bound_by
- bound_at
```

Lookup thực tế ở run/session-preflight là:

```text
WHERE b.agent_id = current_agent_id
  AND s.tenant_id = current_tenant
ORDER BY b.bound_at DESC
LIMIT 1
```

Không có phạm vi workflow (workflow scope) trong lookup này.

> **Đã verify trong code (2026-07-08):** `services/runtime/session_preflight.py::browser_recording_bindings`
> **và** `service_session_bindings` đều dùng đúng shape lookup này (`WHERE b.agent_id = ? AND
> s.tenant_id = ? ORDER BY b.bound_at DESC LIMIT 1`). Không có cái nào scope theo workflow.
> Cơ chế "newest-wins" (bound_at DESC) chính là thứ gây leak.

## Ví dụ lỗi cụ thể

Giả sử ba workflow cùng dùng chung agent ở bước đầu:

```text
agent_id = report_frt_vn
```

Nhưng chúng được dạy (taught) riêng biệt:

```text
WF1: recording rec_f52969ce576d, session ss01
WF2: recording rec_b57792bb8c69, session ss02
WF3: recording rec_d7eda3c41a7c, session ss03
```

Nếu `ss03` được bind sau cùng, run path hiện tại có thể resolve:

```text
report_frt_vn -> ss03
```

Rồi khi chạy WF1 sẽ thành:

```text
recording: rec_f52969ce576d  (đúng, từ WF1)
session:   ss03              (SAI, session mới nhất của cùng agent_id)
```

Nếu các session cùng tài khoản và portal, bug có thể bị ẩn. Nếu chúng khác nhau về tài khoản, quyền, trạng thái portal, entity, hoặc thời hạn (expiry) → WF1 có thể lấy sai data hoặc fail.

## D4 Recording Leak gốc

D4 trong `docs/tech-debt-followup.html` nói:

```text
routes_teams_drafts.py::_hydrate_recording_bindings
lookup agents WHERE agent_id IN (...) globally
```

Nghĩa là một team/workflow mới dùng lại `agent_id` đã tồn tại có thể **kéo taught recording của team khác**.

Điều này vẫn đúng cho các draft/read-time hydration path phụ thuộc vào:

```text
agents.config_json.recording_id
```

> **Đã verify:** residual này đã được flag trong `docs/design/af-bugs-rootcause.html §2.3`
> ("Fix triệt để cần lưu taught-recording theo session… Đã flag, chưa làm").

Phát hiện mới là **leak tương đương ở run-time**:

```text
session_agent_binding cũng global theo agent_id
```

## Root Cause

`agent_id` đang bị dùng làm **phạm vi sở hữu (ownership scope) durable** cho dữ liệu vốn không thực sự global.

Những thứ sau đây đặc thù theo workflow/team nhưng hiện tại có thể bị resolve qua state global của `agent_id`:

- taught recording binding
- login session binding
- `agents.config_json.recording_id`
- session mới nhất chọn theo `bound_at`

Mô hình hiện tại đang **lẫn lộn** ba khái niệm:

```text
agent identity:     report_frt_vn
workflow instance:  wf_63a499680194 / wf_05558d1816d2 / wf_afe3c347812c
runtime auth state: session key cho taught recording của MỘT workflow
```

## Rủi ro liên quan: Agent ID Collision

Có một rủi ro identity riêng nhưng liên quan: generated workflow agent có thể dùng lại một `agent_id` đã tồn tại.

Team/spec generator hiện derive `agent_spec.agent_id` từ:

```text
agent.id nếu có
else agent.name
rồi slug_agent_id(...)
```

Nghĩa là một team do LLM sinh ra có thể tạo cùng slug với một agent đã tồn tại, ví dụ:

```text
report_frt_vn
transform_0_filter
report_output
```

Nếu generated id đó sau này được ghi qua một path upsert vào `agents`, **row đang tồn tại có thể bị update** thay vì tạo một workflow-local agent riêng.

> **Đã verify:** `services/runtime/agents/registry.py::save_to_db` dùng
> `ON CONFLICT (agent_id) DO UPDATE SET display_name, archetype, owner_role, version,
> status, risk_level` — đúng như cảnh báo. Đây là upsert-đè lên global agent.

Trong `AgentRegistry.save_to_db`, conflict trên `agent_id` update:

```text
display_name
archetype
owner_role
version
status
risk_level
agent_capabilities
```

Hành vi đó đúng cho bootstrap/registry refresh, nhưng **không an toàn** cho workflow-specific agent do LLM sinh — trừ khi caller thực sự muốn update một global agent đã tồn tại.

Quy tắc cho D4 fix này:

```text
KHÔNG upsert LLM-generated workflow agent đè lên global agent đang tồn tại bằng raw slug.
Generated agent_id phải được coi là base id, rồi namespace/dedupe TRƯỚC bất kỳ persist global nào.
```

Các lựa chọn an toàn hơn:

```text
1. Giữ generated workflow agent CHỈ trong workflow.definition_json.
2. Nếu buộc phải persist, tạo workflow-scoped id:
   <slug>_<workflow_short_id>
3. Hoặc thêm cột namespace/scope tường minh và KHÔNG dùng global agent_id một mình làm identity.
```

## Mô hình mong muốn

Binding phải được scope theo ngữ cảnh workflow/team.

Scope tối thiểu:

```text
workflow_id + agent_id
```

Nếu một workflow có thể có nhiều portal/entity session cho cùng agent, dùng:

```text
workflow_id + agent_id + source_system + entity
```

Cho team wizard draft state trước khi activate workflow, dùng:

```text
team_session_id + agent_id
```

hoặc:

```text
team_session_id + agent_id + source_system + entity
```

> **Bổ sung (chốt 2026-07-08):** MỌI scope key trên PHẢI bao gồm `tenant_id` — xem
> §"Bổ sung sau review" mục 1.

## Giải pháp đề xuất

### 1. Thêm storage cho scoped binding

Thêm bảng mới (hoặc mở rộng storage hiện có) để binding không chỉ key theo `agent_id`.

Bảng chuẩn hóa đề xuất:

```text
workflow_session_bindings(
  workflow_id text,
  team_session_id text,
  tenant_id text not null,
  agent_id text not null,
  recording_id text,
  session_key text not null,
  source_system text,
  entity text,
  bound_by text,
  bound_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
)
```

Uniqueness đề xuất (đã cập nhật — kèm `tenant_id`):

```text
(tenant_id, workflow_id, agent_id, source_system, entity)
```

Cho các row draft-only trước activation:

```text
(tenant_id, team_session_id, agent_id, source_system, entity)
```

Nếu source/entity chưa có, bắt đầu với:

```text
(tenant_id, workflow_id, agent_id)
(tenant_id, team_session_id, agent_id)
```

và giữ source/entity nullable để mở rộng sau.

> **Migration phải idempotent** (`CREATE TABLE IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`) và
> dùng `TIMESTAMPTZ` (UTC) — theo steering `infrastructure.md §3`. Driver `psycopg`, không ORM.

### 2. Ghi taught recording theo team/session scope

Khi user dạy (teach) một recording trong team wizard:

```text
ghi team_session_id + tenant_id + agent_id + recording_id + session_key
```

KHÔNG dựa vào global:

```text
agents.config_json.recording_id
```

làm source of truth cho một taught recording đặc thù theo team.

### 3. Snapshot binding lúc activation

Khi activate/publish một workflow, copy draft/team binding vào workflow scope:

```text
workflow_id + tenant_id + agent_id + recording_id + session_key
```

Điều này làm published workflow **độc lập** với các edit team về sau hoặc các workflow sau dùng lại cùng `agent_id`. Đây là điểm cắt leak triệt để nhất.

### 4. Resolve session theo workflow scope lúc run start

Đổi lookup ở run-start/session-preflight từ:

```text
agent_id + tenant_id
ORDER BY bound_at DESC
```

sang:

```text
workflow_id + agent_id + tenant_id
ORDER BY bound_at DESC
```

Giữ hành vi newest-wins, nhưng **chỉ trong phạm vi workflow**.

Thứ tự fallback:

```text
1. workflow-scoped binding cho workflow_id + agent_id
2. recording-scoped session_ref từ agent_recordings cho recording_id của workflow
3. legacy session_agent_binding latest-by-agent fallback
```

Fallback 3 phải log warning/metric để tìm và backfill các legacy workflow.

> **QUAN TRỌNG — phải scope CẢ HAI resolver (bổ sung mục 2):** thay đổi này phải áp dụng cho
> **cả** `browser_recording_bindings` (manual run) **và** `service_session_bindings`
> (scheduled/Autopilot run, path `service_eligible=TRUE`). Chỉ sửa một cái = vá nửa vời,
> scheduled-run vẫn leak. Xem §"Bổ sung sau review" mục 2.

### 5. Resolve recording theo team/workflow scope

Cập nhật các path sau để tránh lookup global `agents.config_json` khi đã có scoped binding:

```text
routes_teams_drafts.py::_hydrate_recording_bindings
_teams_trial_binding.bind_recordings_into_proposal
routes_workflows._recording_bindings_for_session
spec_workflow._resolve_recording_id_for_spec callers
```

Thứ tự đọc ưu tiên:

```text
1. team_session/workflow scoped recording binding
2. workflow.definition_json pinned recording_id
3. legacy agents.config_json.recording_id fallback
```

### 6. Backfill dữ liệu hiện có

Cho các workflow đang tồn tại:

1. scan `workflow.definition_json` tìm các browser recording fetch op;
2. đọc từng `op.params.recording_id` thật;
3. load `agent_recordings.session_ref`;
4. tạo workflow-scoped binding khi `session_ref` tồn tại và session chưa bị revoke;
5. để lại legacy fallback cho các row không thể backfill an toàn.

> **Đã verify:** cột `agent_recordings.session_ref` tồn tại thật (persist lúc teach qua
> `recording_start` on_captured). Đường backfill này khả thi.

### 7. Bảo vệ persist của generated agent

Nếu bất kỳ D4 implementation path nào persist generated workflow agent vào `agents`, nó **không được** blindly upsert theo raw generated `agent_id`.

Trước khi persist:

```text
base_agent_id = slug_agent_id(agent.id or agent.name)
scoped_agent_id = namespace_or_dedupe(base_agent_id, workflow_id/team_session_id)
```

Rồi dùng `scoped_agent_id` nhất quán ở:

```text
workflow.definition_json
recording binding
session binding
agent_recordings.agent_id
run/contribution/invocation records
```

Nếu đổi generated id quá lớn cho MR này, giữ nó như một guardrail:

```text
Không path ghi mới nào trong MR này được upsert generated workflow agent vào global agents bằng raw slug.
```

## Bổ sung sau review (chốt 2026-07-08)

Sau khi đối chiếu handoff với code base, 4 điểm sau được thống nhất bổ sung vào giải pháp:

| # | Vấn đề | Yêu cầu |
|---|---|---|
| 1 | **Uniqueness key thiếu `tenant_id`** | Mọi uniqueness key của `workflow_session_bindings` phải bắt đầu bằng `tenant_id` (xem §1 đã cập nhật). Mọi resolver hiện tại đều filter `s.tenant_id`; multi-tenant isolation là invariant P0 của repo. |
| 2 | **`service_session_bindings` bị bỏ sót** | Bước §4 chỉ đổi `browser_recording_bindings`. Nhưng path `service_eligible=TRUE` (F-1, scheduled/Autopilot) cũng resolve global theo `agent_id` → leak y hệt. PHẢI scope cả hai resolver, nếu không chỉ vá được manual run. |
| 3 | **`team_session_id` vs `workflow_id` trộn chung bảng** | Hai vòng đời (draft chưa activate vs published) dùng chung 1 bảng với 2 uniqueness khác nhau dễ nhập nhằng. Cân nhắc tách rõ hai bảng, hoặc dùng 1 cột `scope` + discriminator (`draft`/`published`) tường minh. |
| 4 | **Governance gate (BMAD)** | Đây là L2/L3 + đổi storage wizard. Theo `teams-wizard-architecture.md §5` và `bmad.md §3`: cần **human (B) approve kiến trúc + hoàn tất Responsible AI Checklist trước merge**. Không được ship khi chưa có A (approval). |

## Tác động (Impact)

### Tác động tích cực

- Workflow A sẽ không vô tình dùng login session mới nhất của Workflow B.
- Nhiều workflow có thể an toàn dùng chung cùng generated `agent_id`.
- Recording và session dùng trong test-run khớp với production run.
- Cross-team taught-recording leak được đóng cùng lúc với cross-workflow session leak.
- Debug về sau dễ hơn vì ownership của binding là tường minh.

### Tác động code (khả năng phải chạm)

```text
services/runtime/migrations/*
services/runtime/session_preflight.py
services/runtime/session_vault.py
services/api/routes_recording.py
services/api/routes_recording_library.py
services/api/routes_teams_drafts.py
services/api/_teams_trial_binding.py
services/api/routes_workflows.py
services/runtime/ai/spec_workflow.py
services/runtime/workflow.py
services/tests/*
```

### Tác động migration dữ liệu

- Các row `session_agent_binding` hiện có không có workflow scope.
- Các workflow definition hiện có có thể có `recording_id` thật và có thể backfill từ `agent_recordings.session_ref`.
- Một số workflow cũ có thể cần fallback nếu recording/session data thiếu hoặc đã revoke.

### Tác động tương thích

Không xóa legacy global lookup trong MR đầu tiên. Giữ nó làm fallback có observability.

## Tiêu chí nghiệm thu (Acceptance Criteria)

- Hai workflow cùng `agent_id` và khác `recording_id` không vô tình dùng chung login session.
- Một workflow có `recording_id` được pin sẽ resolve session gắn với chính workflow/recording đó, không phải session global mới nhất của agent.
- Các team draft/read path không còn kéo taught recording của team khác qua global `agents.config_json` khi đã có scoped data.
- Test-run và production run dùng cùng cặp `recording_id + session_key`.
- Legacy workflow vẫn chạy qua fallback, nhưng việc dùng fallback được log lại.
- Unit test phủ:
  - cùng `agent_id`, hai workflow, khác session;
  - cùng `agent_id`, hai recording, draft hydration không cross-pull;
  - fallback về legacy `session_agent_binding` cho workflow cũ;
  - session bị revoke/thiếu → fail loud, không silent.
- **(Bổ sung)** scheduled/Autopilot run (`service_session_bindings`) cũng resolve theo workflow scope — test riêng cho path này.
- **(Bổ sung)** uniqueness constraint chứa `tenant_id`: hai tenant khác nhau, cùng `workflow_id + agent_id` → không đụng nhau.

## Không thuộc phạm vi (Non-Goals)

- Không giải quyết global `agent_id` generation/dedup trong MR này trừ khi cần cho test.
- Không tạo path upsert blind mới cho LLM-generated workflow agent.
- Không xóa `session_agent_binding` ngay.
- Không viết lại toàn bộ workflow definition trừ khi cần cho backfill có mục tiêu.
- Không đổi semantics của recording replay không liên quan tới binding scope.

## Quyết định một dòng

```text
Fix D4 như một MR: làm CẢ taught recording LẪN login session binding scope theo workflow/team,
scope cả hai resolver (manual + service/scheduled), uniqueness kèm tenant_id, có legacy agent_id
fallback trong lúc migration.
```
