# v3-digital-workforce — Chặng 0b / agent `fe-infra` — DONE

> Task: **T-33 codemod tên sạch** cho FE AgentOS (`services/ui-v2`) + cấu hình hạ tầng có tham chiếu tên
> (`infra/keycloak`, `infra/grafana`, `infra/helm`) · Ngày **2026-10-15** · Repo `/Users/koi/Documents/workspaces/agentos`
> Đọc trước: `docs/_handoff/v3-digital-workforce-stage-0a-naming-done.md` · SoT bản đồ: `contracts/naming-map.json`
> **Đọc ngay §6 trước khi làm gì tiếp** — có **11 lỗi P0 ở `services/api`** (file của agent khác) phá đúng họ endpoint mà FE này gọi.

---

## 1. Exit gate (output thật, dán nguyên văn)

```
### node v20.20.2
### tsc --noEmit: exit 0
 Test Files  18 passed (18)
      Tests  125 passed (125)
[copy-jargon] quét 110 file (services/ui-v2/src)
[copy-jargon] OK — 0 chuỗi hiển thị chứa jargon.
### lint-copy-jargon: exit 0
[copy-jargon] SELFTEST OK — 20/20 ca đạt (4 từ cấm: agent, archetype, op-chain, trợ lý; 24 token chừa).
```

Gate phụ (đều chạy, đều xanh):

| Gate | Lệnh | Kết quả |
|---|---|---|
| typecheck e2e | `npx tsc -p tsconfig.e2e.json` | exit 0 |
| lint FE | `npx eslint src --max-warnings=0` | exit 0 |
| size budget (§6.2) | 44 file `.ts/.tsx` đã sửa, so budget + baseline ratchet | **0 file vượt** (lớn nhất: `KbChat.test.tsx` 793/800, `api.ts` 362/500, `Step3BuildTrial.tsx` 291/300) |
| helm lint | `helm lint infra/helm/agentops-{api,worker,ui,ui-v2}` | `4 chart(s) linted, 0 chart(s) failed` |
| helm render | `helm template … --set secrets.AGENTOS_DB_URL=…` | 4/4 render OK (533/595/70/82 dòng); **46** key `AGENTOS_*`, còn đúng **1** carve-out `AGENTOPS_VAULT_KEY` |
| grafana parse | `json.loads` 6 dashboard + `yaml.safe_load_all` 12 alert | 18/18 OK |
| keycloak parse | template + `realm-export.json` JSON OK · `bash -n` ×2 · `py_compile` ×2 · `envsubst` render → `realm=agentos, clients=6` | tất cả OK |
| secret scan (§9) | `scripts/secret-scan.sh <100 path đã đổi>` | **BLOCK=0 WARN=0 INFO=16 — CLEAN** với scanner ở `HEAD`. Với scanner **đang** ở working tree: BLOCK=1 — **không phải lỗi của diff này**, là lệch chéo giữa hai agent, xem **N-8** |

### ⚠️ `npx vitest run` ĐỎ trên Node 26 — môi trường, KHÔNG phải code (đã chứng minh)

| Node | Trước thay đổi (ui-v2 chưa bị chạm, `git status` rỗng) | Sau thay đổi |
|---|---|---|
| **20.20.2** | — | **18/18 file · 125/125 test** ✅ |
| 24.15.0 | 3 file đỏ · 11 test đỏ | — |
| **26.0.0** (toolchain đang khai báo) | **5 file đỏ · 17 test đỏ · 108 pass** | **5 file đỏ · 17 test đỏ · 108 pass** — **cùng y nguyên 5 file, cùng số dòng** |

⇒ **0 net-new failure.** Hai nguyên nhân gốc, cả hai là Node-26 ⟷ jsdom:

1. `localStorage` = `undefined` (4 ca). Node 26 có global `localStorage` riêng, bị gate sau `--localstorage-file`, **che** `localStorage` của jsdom. Bằng chứng: `(node:1959) ExperimentalWarning: localStorage is not available because --localstorage-file was not provided` + `authToken src/lib/authToken.ts:11` → `Cannot read properties of undefined (reading 'getItem')`.
2. `RequestInit: Expected signal ("AbortSignal {}") to be an instance of AbortSignal` — `fetch` của undici (Node 26) vs `AbortSignal` của jsdom (khác realm). Làm đỏ `TeamCreate.routing`, `Step5Activated.flow`, `WorkflowRun.upload`.

5 file đỏ sẵn: `src/components/wizard/Step5Activated.flow.test.tsx`, `src/lib/sse.test.ts`, `src/lib/uploadRunFile.test.ts`, `src/pages/TeamCreate.routing.test.tsx`, `src/pages/WorkflowRun.upload.test.tsx`.

**KHÔNG tự sửa** (§10 / §13.3-7): đây là quyết định toolchain (pin Node, hay `happy-dom`, hay nâng jsdom), không phải việc của codemod tên — xem nợ **N-1**.

---

## 2. Files đã viết (100 path, đúng 4 thư mục được giao)

| Thư mục | Số file | Nội dung |
|---|---|---|
| `services/ui-v2/**` | 46 | typed client path mới · type · nhãn người dùng · brand · e2e/config |
| `infra/helm/**` | 31 | **chỉ** env key + metric name (xem §5 ranh giới với T-35) |
| `infra/grafana/**` | 17 (+1 rename) | metric `agentos_*` · OTel attr `worker.*` · label Prom · bảng · brand |
| `infra/keycloak/**` | 6 (+1 rename) | rename realm template · brand client/mapper · **mapper claim `worker_id` MỚI** |

Hai rename theo `naming-map.json → file_renames` (dùng `git mv`, giữ lịch sử):

```
infra/grafana/dashboards/agent-observability.json -> infra/grafana/dashboards/workforce-observability.json
infra/keycloak/agentops-realm.template.json       -> infra/keycloak/agentos-realm.template.json
```

**Drift check (§13.4): sạch.** `git status --porcelain | grep -vE 'services/ui-v2/|infra/keycloak/|infra/grafana/|infra/helm/'` chỉ ra file của **agent khác** (services/**, scripts/**, contracts/**, docs/_handoff/**) — tôi không chạm.

---

## 3. `services/ui-v2` — đã làm gì

### 3.1 Hợp đồng ở biên (FE ↔ BE) — **đã đối chiếu hai phía, KHỚP**

Agent `services/api` chạy song song, áp **cùng** `naming-map.json`. Tôi đọc output thật của họ và so từng field:

| Hợp đồng | FE (file của tôi) | BE (file của agent khác) | Khớp |
|---|---|---|---|
| recording path | `/v2/setup/skills/${skillId}/recordings/…` (`src/lib/api.ts`) | `@router.post("/skills/{skill_id}/recordings/…")` (`routes_v2_setup.py:177+`, `routes_v2_recording.py:37+`) | ✅ |
| bind session | `api.bindSessionWorker(id, worker_id)` → `POST /v2/sessions/{id}/bind-worker` | `@router.post("/sessions/{session_id}/bind-worker")` + `BindWorkerBody` (`routes_v2_sessions_actions.py:81`) | ✅ |
| env prefix | 46 key `AGENTOS_*` rendered trong helm | 328 token `AGENTOS_*` trong `services/api/config*.py`, carve-out duy nhất `AGENTOPS_VAULT_KEY` | ✅ |
| ⚠ ws_url / poll_url | FE **nhận** từ response (không hardcode), validate bằng `requireV2Path` (phải `/v2/`) | BE sinh `"/v2/setup/workers/…"` (`_v2_shapes.py:250`) — **KHÔNG có route** ở path đó | ❌ **xem §6 P0-2** |

### 3.2 Quyết định về tiền tố `/v2/` — **GIỮ NGUYÊN** (ghi rõ để không ai "sửa tiếp")

`api_paths` trong map chỉ bỏ `/v1/` và `/v3/`, **không có** `/v2/`. `/v2/*` ở đây **không phải version của API lõi** mà là namespace của portal-BFF (`services/api/routes_v2_*.py`, prefix `/v2` + `/v2/setup`), và nó bị **THAY THẾ nguyên khối** bởi BFF Fastify (R-31 / ADR-0068 / **T-36**), không phải đổi tên. Bỏ `/v2/` lúc này sẽ phá `requireV2Path` + 9 router BE. Đã ghi lý do vào header `src/lib/api.ts`.

### 3.3 Định danh đã đổi (theo map)

| v2 | v3 | Căn cứ |
|---|---|---|
| `bindSessionAgent` / body `{agent_id}` / `…/bind-agent` | `bindSessionWorker` / `{worker_id}` / `…/bind-worker` | `identifiers` + `api_paths` + `disambiguation.known_exceptions_in_node_scope` |
| tham số `agentId` (11 hàm `recording*`) | `skillId` | `identifiers` camel (`why`: "ui-v2 wizard ⇒ luôn là node = kỹ năng") |
| `/v2/setup/agents/{id}/recordings/…` | `/v2/setup/skills/{id}/recordings/…` | `api_paths` + D-4b + SDD 2.3 (`skill_recordings`) |
| `RecordingDetail.agent_id` | `skill_id` | `columns["agent_recordings.agent_id"]` |
| `SessionItem.bound_agents` | `bound_workers` | `tables` (`session_agent_binding → session_worker_binding`) |
| `DryRunData.per_agent` | `per_skill` | `identifiers` node-scope (`per_agent` nêu thẳng trong `why`) |
| `RecordingStudioProps.agentId` | `skillId` | camel |
| fixture step id `"agent_1"` | `"skill_1"` | node = kỹ năng |
| `localStorage["agentops-v2.*"]` | `"agentos-v2.*"` | `brand_tokens` (giữ hậu tố `-v2` cho khớp `file_renames → infra/helm/agentos-ui-v2`) |
| `package.json name: agentops-ui-v2` | `agentos-ui-v2` | `brand_tokens` |
| comment `agent_specs`, `luồng agent cũ`, `/v1/*` | `skill_specs`, `luồng kỹ năng cũ`, mô tả đúng `/v2/` | gate T-20 grep cả comment |

**Verify:** `grep -rnE '(agent|agents|agent_id|agentId|agent_spec|archetype|Agent|AGENT|agentops|AgentOps)' services/ui-v2 --include='*.ts' --include='*.tsx' --include='*.json' --include='*.html' --include='*.js' --include='*.css'` (trừ `node_modules`, `package-lock.json`) → **0 kết quả**. `AgentSpecForm` **không tồn tại** ở ui-v2 (chỉ ở `services/ui` legacy, đã exclude) ⇒ phần đó của SDD 2.4 là no-op ở đây.

### 3.4 Nhãn người dùng (R-1 + glossary §2)

- **`trợ lý` → 0.** 25 vi phạm có sẵn (17 file) đã xử hết; `lint-copy-jargon` từ FAIL(25) → **OK(0)**.
  - Mặc định → **"Nhân viên số"** (wizard, GuardAdmin, Login, WizardShell…).
  - Bề mặt KB → **"Tím"** (glossary §3 cho phép): `KbChat.tsx:93`, `UnansweredTab.tsx:22`.
  - `RecordingStudio.tsx:23` ("quyền `recording.manage` cho … này") → **"kỹ năng"**, không phải "nhân viên số": recording thuộc **kỹ năng** (D-4b, bảng `skill_recordings`).
  - `kbLabels.ts` `TIM.role: "trợ lý tra quy định"` → `"nhân viên số tra quy định"` — **đổi kèm cả hai phía**: locator e2e `e2e/helpers/kb.ts:168` (`hasText`) bám đúng chuỗi này.
  - Test assert `name: /Kích hoạt trợ lý/` (`Step5Activated.flow.test.tsx:71`) → `/Kích hoạt nhân viên số/`.
- **run → "Ca làm"** (glossary §2, OQ-1; định danh `runs`/`run_id`/`/runs` KHÔNG đổi): `nav.ts` ("Lịch sử thao tác" → **"Ca làm"**), `Runs.tsx` (title + desc + empty-state), `Overview.tsx` (4 chỗ), `WorkflowRun.tsx` (4), `RunResult.tsx`, `Login.tsx`, `ScheduleControls.tsx`, `schedule.ts`, `Step2ReadData.tsx`, `Step4ReviewSchedule.tsx`, `WizardEntry.tsx`, `wizardTypes.ts`, `RecordingDatePrompt.tsx` (3).
- **KHÔNG đổi "lần chạy" của đồng bộ KB** (`kbSourceTypes.ts`, `kbSourceApi.ts`, `SyncRunReport.tsx`, `SourcesTab.test.tsx`, `e2e/helpers/kb.ts:112`): đó là lần chạy **job đồng bộ nguồn**, không phải ca làm của một quy trình. Đổi sẽ sai nghĩa.
- **KHÔNG thêm mục nav nào** (§13.1 FE). `/workforce` là **T-3**.
- `index.html` title `AgentOps Portal v2` → **`AgentOS`** (bỏ số thế hệ nội bộ khỏi chữ hướng người dùng).

---

## 4. `infra/keycloak` — mapper claim `worker_id` (MỚI) + brand

### 4.1 Mapper `worker-id` — hai ràng buộc có chủ đích (đọc kỹ, đây là chỗ dễ gây lỗi bảo mật)

Thêm vào `.clients[]` của `agentos-realm.template.json`, **chỉ 3 client runtime**:

```
agentos-runtime             -> ['agentos-api-audience', 'worker-id']
agentos-runtime-fptshop     -> ['agentos-api-audience', 'chain-claim', 'worker-id']
agentos-runtime-long_chau   -> ['agentos-api-audience', 'chain-claim', 'worker-id']
agentos-web                 -> ['agentos-api-audience', 'chain-tenant', 'departments']   ← CỐ Ý KHÔNG CÓ
```

1. **KHÔNG đặt trên client người thật `agentos-web`.** `services/api/auth.py::_principal_kind` phân loại **mọi** token mang claim này là **service principal** (`if agent_id or azp == …`). Đặt trên web client ⇒ user đăng nhập bị **âm thầm** đổi sang kind=service. Đây là lý do bảo mật, không phải khẩu vị.
2. **`oidc-usermodel-attribute-mapper`, KHÔNG hardcode.** Service-account user chưa có attribute `worker_id` ⇒ **không có claim** ⇒ hành vi y hệt hôm nay (v2 không có mapper nào). Khi provision một runtime identity gắn nhân viên số cụ thể thì set attribute, claim mới xuất hiện. Hardcode sẽ sai vì client là **per-chain**, không per-worker.

**Fail-loud (G0 #4):** `upsert_clients` chỉ gửi `protocolMappers` lúc **CREATE** (lúc UPDATE nó `del(.protocolMappers)` để tránh 409) ⇒ realm có sẵn **sẽ không** tự nhận mapper mới. Vì vậy đã thêm assert vào `verify()` (`provision-keycloak.sh`): lặp `RUNTIME_CLIENTS`, `fail` nếu thiếu mapper `claim.name == "worker_id"`. Thiếu ⇒ script chết với thông điệp rõ, thay vì phát token không có danh tính nhân viên số. Đã ghi mục `### worker_id claim (AgentOS, new)` trong `infra/keycloak/README.md`.

**Context7 (G3):** `/keycloak/keycloak/26.5.2` — `UserAttributeMapper.PROVIDER_ID = "oidc-usermodel-attribute-mapper"`, `ProtocolMapperUtils.USER_ATTRIBUTE = "user.attribute"`; key `claim.name` · `jsonType.label` · `access.token.claim` · `id.token.claim` · `userinfo.token.claim` **hiện hành, không deprecated**. Đã **bỏ** field `_comment` định thêm vào JSON: `ProtocolMapperRepresentation` của Keycloak không hứa chấp nhận property lạ — giải thích chuyển sang README/script.

### 4.2 Brand (toàn thư mục, 6 file)

`agentops-{web,api,runtime,runtime-fptshop,runtime-long_chau,admin}` → `agentos-*` · mapper `agentops-api-audience` → `agentos-api-audience` · `AgentOps …` → `AgentOS …` · env `AGENTOPS_*`/`KC_AGENTOPS_ADMIN_SECRET` → `AGENTOS_*`/`KC_AGENTOS_ADMIN_SECRET`. Áp **đều** cho `provision-keycloak.sh`, `provision_ain_realm.py`, `migrate_users_ho_to_ain.py`, `realm-export.json`, `README.md` — nếu chỉ đổi template thì script sẽ tạo client tên cũ trong khi `services/api` (brand rule cùng map) đã mong đợi `agentos-*` ⇒ auth gãy.

### 4.3 3 lớp token **cố ý giữ** (có bảo vệ trong codemod)

| Token | Vì sao giữ | Ở đâu |
|---|---|---|
| `agentops.test` | `naming-map.json → keep` (host v2) | `realm-export.json:87,92`, `provision_ain_realm.py:86`, `README.md:27` |
| `ho-agentops` | tên **realm/cluster/namespace**; AgentOS dùng ns `agentos` (brand_rules) — rename máy móc sẽ ra `ho-agentos` **SAI**. Thuộc **T-35** | `realm-export.json:2,16`, `migrate_users_ho_to_ain.py` (là **realm nguồn** của ETL ⇒ đúng khi giữ), `README.md:17`, `provision_ain_realm.py:74` |
| `ci-agent.frt.vn` | host CI của công ty, không phải định danh của ta | `provision_ain_realm.py:85` |

### 4.4 "permission mới" trong realm template = **no-op** (đã verify, không phải bỏ sót)

`grep -rn "agent_type\.\|agents\.admin\|archetypes\.admin" infra/` → **0**. 5 chuỗi permission của `naming-map.json → permissions` sống ở `services/api/permissions.py` + `services/runtime/domain_packs/builtin/*.json` (seed RBAC trong DB), **không** ở realm. Realm chỉ có 26 realm-role nghiệp vụ (`finance.*`, `hr.*`, …) — không mang token cũ. ⇒ phần permission thuộc **T-33 schema/seed**, không thuộc thư mục này.

### 4.5 Client `rai-cowork` — **CỐ Ý KHÔNG LÀM**

SDD §5.4 (dòng 2683, 2703) đặt block client `rai-cowork` + bước verify của nó vào **T-5** (Chặng 2, `Depends: T-35`). Prompt chặng này ghi "chỉ đổi tên ở stage này". Thêm bây giờ là vẽ vời (§13.1-6) và sẽ đụng file của T-5.

---

## 5. `infra/helm` + `infra/grafana` — ranh giới với T-35 (quan trọng)

### 5.1 helm — **chỉ** env key + metric name

| Làm | Số đo |
|---|---|
| `AGENTOPS_` → `AGENTOS_` (quét toàn `infra/helm/**`, 319 match, 31 file) | **68** key distinct mới + **1** carve-out `AGENTOPS_VAULT_KEY` (9 occurrence) = 69 = đúng số đếm trước khi sửa |
| `agentops_<metric>` → `agentos_<metric>` (7 match) | `agentos_sse_bus_fallback_total` (6), `agentos_llm_inflight_calls` (1); 0 token `agentops_` còn lại |
| `KC_AGENTOPS_ADMIN_SECRET` → `KC_AGENTOS_ADMIN_SECRET` | khớp `infra/keycloak` |

**KHÔNG chạm** (T-35 sở hữu, còn **175** occurrence `agentops*` trong `infra/helm`): tên chart/dir, release name, service name (`agentops-api`, `agentops-worker`, `agentops-worker-browser`), namespace (`ho-agentops`, `ho-agentops-infra`), host (`agentops.test`, `agentops-v2.test`), DB/bucket/topic (`agentops`, `agentops-artifacts`), image tag. Giá trị env vẫn trỏ tên service cũ — **đúng theo thiết kế**: key là của app (đã đổi), value là toạ độ triển khai (T-35 đổi).

> Bằng chứng rename lan đúng vào logic chart: guard fail-loud trong `agentops-api/templates/secret.yaml:38` giờ báo `AGENTOS_DB_URL is still the placeholder…` — nên `helm template` **cố ý** fail khi không truyền DSN thật. Render với `--set secrets.AGENTOS_DB_URL=…` thì 4/4 chart OK.

### 5.2 grafana — map đầy đủ, trừ 1 selector của T-35

Đã áp: metric `agentos_*` (14 series) · OTel attr (`agent.id→worker.id`, `agent.kind→worker.skill_type`, `agent.family→worker.skill_family`, `agent.risk_level→worker.risk_level`, `agent.output.redacted→worker.output.redacted`) · **label Prometheus suy từ attr** (`agent_kind→worker_skill_type`, `agent_family→worker_skill_family`, `agent_id→worker_id`) · bảng (`agent_token_budget→worker_token_budget` trong SQL panel) · brand (uid/tags/`product:`/`app.kubernetes.io/*`/URL runbook) · prose Sigma ("AI agents" → "AI workers").

Dashboard đổi tên kèm **đổi danh tính cho khớp tên file** (SDD 2.4: "dashboard v2 không port, tạo bản mới trỏ metric mới"):

| | trước | sau |
|---|---|---|
| file | `agent-observability.json` | `workforce-observability.json` |
| `uid` | `agentops-phase4d-agents` | `agentos-workforce-observability` |
| `title` | `AgentOps — Agent Observability (Phase 4D)` | `AgentOS — Workforce Observability` |
| `tags` | `["agentops","phase-4d","agents","observability"]` | `["agentos","workforce","observability"]` |
| biến | `agent_family` / label "Agent family" | `worker_skill_family` / "Skill family" |

Link **cả hai phía** đã sửa cùng lúc: `alerts/stuck-approval.yaml` `dashboard_url` → `/d/agentos-workforce-observability`. Đã verify uid cũ chỉ còn trong `docs/**` (exclude, lịch sử) + 1 runbook sống → nợ **N-4**.

**KHÔNG chạm — trả T-35:** `service_name="ho-agentops-api"` / `resource.service.name` — **17 occurrence** ở `workforce-observability.json` (dòng 31, 55, 79, 105, 175, 193, 201, 213, 221) và `casan-outcomes.json` (31, 46, 61, 136, 151, 198). Đã verify giá trị này **không được set ở đâu trong repo** (`grep -rn 'ho-agentops-api' --include='*.py' --include='*.yaml' --include='*.sh' --include='*.json'` → chỉ chính 2 file dashboard) ⇒ nó đến từ cấu hình OTel/collector phía triển khai. Đổi nó khi và chỉ khi T-35 đổi `service.name` của deployment.

---

## 6. 🔴 P0 — 11 lỗi ở `services/api` (file của agent khác, TÔI KHÔNG SỬA)

Phát hiện khi đối chiếu biên (§8.5). Agent `services/api` đổi **đường dẫn** route sang `{skill_id}` nhưng **để nguyên tham số hàm** `worker_id`. FastAPI khi đó coi `skill_id` là path param **không ai nhận** và `worker_id` là **query param bắt buộc** ⇒ **toàn bộ họ endpoint recording trả 422**, đúng họ mà `services/ui-v2/src/lib/api.ts` đang gọi.

**P0-1 — 11 route lệch path-param ↔ signature** (scan bằng `ast`, không phán đoán):

```
services/api/routes_v2_recording.py:38   /skills/{skill_id}/recordings/{recording_id}/stream-ticket      sig: [p, recording_id, worker_id]
services/api/routes_v2_recording.py:57   /skills/{skill_id}/recordings/{recording_id}/stream             sig: [proxied, recording_id, ticket, token, worker_id, ws]
services/api/routes_v2_recording.py:80   /skills/{skill_id}/recordings/{recording_id}                    sig: [p, recording_id, worker_id]
services/api/routes_v2_recording.py:100  /skills/{skill_id}/recordings/{recording_id}/test-run           sig: [body, p, recording_id, worker_id]
services/api/routes_v2_recording.py:117  /skills/{skill_id}/recordings/{recording_id}/test-run/status    sig: [invocation_id, p, recording_id, worker_id]
services/api/routes_v2_recording.py:134  /skills/{skill_id}/recordings/{recording_id}/test-run/file      sig: [key, p, recording_id, worker_id]
services/api/routes_v2_setup.py:178      /skills/{skill_id}/recordings/start                             sig: [body, p, worker_id]
services/api/routes_v2_setup.py:197      /skills/{skill_id}/recordings/{recording_id}/stop               sig: [p, recording_id, request, worker_id]
services/api/routes_v2_setup.py:214      /skills/{skill_id}/recordings/{recording_id}/discard            sig: [p, recording_id, request, worker_id]
services/api/routes_v2_setup.py:234      /skills/{skill_id}/recordings/{recording_id}/detect             sig: [p, recording_id, worker_id]
services/api/routes_v2_setup.py:252      /skills/{skill_id}/recordings/{recording_id}                    sig: [body, p, recording_id, worker_id]
```

Fix: đổi tham số hàm `worker_id` → `skill_id` ở 11 handler này (đúng tầng: `identifiers` camel/snake trong **ngữ cảnh node** ⇒ kỹ năng), và sửa luôn docstring còn ghi `POST /workers/{aid}/recordings/start`.

**P0-2 — `ws_url` / `poll_url` trỏ path không tồn tại:** `services/api/_v2_shapes.py:250` `_V2_WORKERS_PREFIX = "/v2/setup/workers/"` nhưng route đăng ký ở `/v2/setup/skills/…`. `recording_stream_ticket` (`:266`) và `_to_v2_workers_path` (`:253`) trả URL `/v2/setup/workers/…` cho FE. FE **không hardcode** URL này (nhận từ response, validate `requireV2Path` chỉ đòi tiền tố `/v2/`) nên FE sẽ chấp nhận rồi **404/không mở được WS live-view**. Fix: `_V2_WORKERS_PREFIX → "/v2/setup/skills/"` + đổi tên hằng/hàm cho khớp (`_to_v2_skills_path`).

**Lệnh tái kiểm sau khi fix** (chạy ở repo root):

```bash
python3 - <<'PY'
import ast, pathlib, re
bad=0
for p in list(pathlib.Path("services/api").glob("routes_v2*.py")):
    t=ast.parse(p.read_text())
    for n in ast.walk(t):
        if isinstance(n,(ast.AsyncFunctionDef,ast.FunctionDef)):
            for d in n.decorator_list:
                if isinstance(d,ast.Call) and d.args and isinstance(d.args[0],ast.Constant) and isinstance(d.args[0].value,str):
                    want=set(re.findall(r"\{(\w+)\}",d.args[0].value))
                    have={a.arg for a in n.args.args+n.args.kwonlyargs}
                    if want-have: print("MISMATCH",p,n.lineno,sorted(want-have)); bad=1
print("OK" if not bad else "FAIL")
PY
grep -n '_V2_WORKERS_PREFIX\|_V2_SKILLS_PREFIX' services/api/_v2_shapes.py
```

---

## 7. Nợ / việc mở (orchestrator ghi `docs/techdebt/TECHDEBT.md` — task này khoá đúng 4 thư mục)

| # | Sev | Area | Việc | Đề xuất |
|---|---|---|---|---|
| **N-1** | **P1** | test | **`vitest` ui-v2 đỏ 17/125 trên Node 26** (toolchain đang khai báo), xanh 125/125 trên Node 20, đỏ 11 trên Node 24. Gốc: global `localStorage` của Node ≥24 che jsdom; `AbortSignal` khác realm giữa undici `fetch` và jsdom | Chốt một hướng với B: (a) pin Node 20 cho lane FE, (b) đổi `happy-dom`, (c) nâng jsdom + shim trong `src/test/setup.ts`. **Chặn gate `vitest` của Chặng 0c và mọi chặng FE (T-3/T-4/T-32/T-37)** |
| **N-2** | **P0** | api | 11 route recording lệch path-param ↔ signature + `_V2_WORKERS_PREFIX` sai (§6) | Agent `services/api` sửa; dùng lệnh tái kiểm ở §6 |
| **N-3** | P2 | infra | `infra/grafana` còn 17 selector `service_name="ho-agentops-api"`; `infra/helm` còn 175 occurrence `agentops*` (chart/release/service/ns/host/DB/bucket) | **T-35**: đổi cùng lúc với chart/release/namespace/host; dashboard chỉ khớp sau đó |
| **N-4** | P3 | docs | `docs/devops-deployment/observability-stack.md:1212,1239` còn uid `agentops-phase4d-agents` + `agentops-stuck-approval` (runbook **sống**, không phải archive) | Chủ docs cập nhật sang `agentos-workforce-observability` / `agentos-stuck-approval` |
| **N-5** | P3 | infra | `infra/grafana/alerts/stuck-approval.yaml` còn rule-group `agentos-phase4d-governance`, label `phase: "4d"`, `component: worker-observability` — "phase4d" là nhãn chương trình của v2 | Đổi khi T-40 dựng bộ metric sản phẩm; giữ máy móc ở chặng này để không vẽ vời |
| **N-6** | P3 | infra | `event_type: "worker.output.redacted"` + `"guardrail.blocked"` trong Sigma rule **không được code nào phát ra** (`grep` toàn repo = 0 ngoài chính file alert) | Chủ Security/Observability: hoặc phát event thật, hoặc đánh dấu rule là draft |
| **N-7** | P3 | infra | `realm-export.json` giữ realm `ho-agentops` + dev credential (`demo`) trong khi client đã là `agentos-*` | **T-35/T-5** tạo realm AgentOS; khi đó đổi `realm` + rotate seed cred |
| **N-8** | **P0 (chặn commit)** | infra | **`secret-scan.sh` BLOCK=1 do lệch chéo hai agent**, không phải leak mới. Agent khác đã codemod `scripts/secret-scan.sh`: whitelist dev-cred `<brand-v2>:<brand-v2>` → `<brand-v3>:<brand-v3>`. Nhưng `infra/helm/bootstrap/install-all.sh:128` (`LOCAL_DB_URL=…`) vẫn nhúng **cặp dev-cred cũ** (user == dbname == tên brand v2) — **user/dbname đó là toạ độ triển khai của T-35**, ngoài phạm vi chặng này (tôi chỉ đổi 2 dòng `AGENTOPS_DB_URL`→`AGENTOS_DB_URL` trong file đó). Chứng minh: scanner ở `HEAD` chạy trên **cùng dòng chưa đổi** → `BLOCK=0 INFO=1 CLEAN`; scanner working-tree → `BLOCK=1`. Scanner `HEAD` trên **toàn bộ** 100 path của tôi + handoff → `BLOCK=0 WARN=0 INFO=16 CLEAN` | Chọn một: (a) **T-35** đổi user/dbname Postgres local sang brand mới cùng lúc với ns/host/chart rồi sửa dòng 128 (đúng tầng); hoặc (b) giữ **cả hai** cặp trong whitelist của scanner suốt giai đoạn chuyển rồi bỏ cặp cũ sau cutover. **Phải xử trước khi commit chặng 0** vì `.githooks/pre-commit` bước A sẽ chặn |
| **N-9** | P3 | infra | `infra/keycloak` còn 2 chỗ nhắc token `agent_id`: `README.md:101` + `provision-keycloak.sh:321` — là **văn xuôi giải thích** "v2 had **no** `agent_id` mapper at all", đúng ngoại lệ glossary §4 ("tên lịch sử trong tài liệu giữ nguyên") | Nếu T-20 mở gate grep sang `infra/**` thì allowlist 2 dòng này (bỏ chữ `agent_id` sẽ làm câu giải thích mất nghĩa) |

---

## 8. Quyết định tự chọn (Autonomous Decisions — ghi để B/reviewer soi)

| # | Chỗ mơ hồ | Chốt | Vì sao |
|---|---|---|---|
| 1 | map không có `/v2/` trong `api_paths` | **giữ `/v2/`** | §3.2 — là namespace BFF, bị T-36 thay nguyên khối; bỏ sẽ phá `requireV2Path` + 9 router BE |
| 2 | `/v2/setup/agents/…` không khớp prefix nào trong `api_paths` | → `/v2/setup/skills/…` | entry `/agents/{agent_id}/recordings → /skills/{skill_id}/recordings` + D-4b; **agent BE độc lập ra cùng kết quả** (§3.1) ⇒ hội tụ, không phải đoán |
| 3 | mapper `worker-id` đặt ở client nào | chỉ 3 client runtime | `_principal_kind` coi claim = service ⇒ đặt trên web client là lỗi bảo mật (§4.1) |
| 4 | hardcoded vs user-attribute | user-attribute | client là per-chain, không per-worker; attribute vắng ⇒ claim vắng ⇒ 0 thay đổi hành vi |
| 5 | thêm assert `worker-id` vào `verify()` | **có** | `upsert_clients` bỏ mapper lúc UPDATE ⇒ không assert thì mapper mất **âm thầm** (G0 #4) |
| 6 | uid/title dashboard sau rename | `agentos-workforce-observability` | uid `agentos-phase4d-workers` (máy móc) không khớp tên file mà `file_renames` ép; đã sửa luôn link ở alert |
| 7 | nhãn nav `/runs` | **"Ca làm"** | glossary §2 + T-0; định danh `/runs` không đổi |
| 8 | "lần chạy" của đồng bộ KB | **giữ** | không phải ca làm của quy trình ⇒ đổi là sai nghĩa |
| 9 | "trợ lý" trên bề mặt KB | → **"Tím"** | glossary §3 cho phép "Tím"; đúng giọng persona (R-32) |
| 10 | `RecordingStudio.tsx:23` | → **"kỹ năng"** | recording thuộc kỹ năng (D-4b), không phải nhân viên số |
| 11 | `localStorage` key / `package.json` name | `agentos-v2.*` / `agentos-ui-v2` | brand máy móc; `-v2` giữ để khớp `file_renames → infra/helm/agentos-ui-v2` |
| 12 | `index.html` title | `AgentOS` | bỏ số thế hệ nội bộ khỏi chữ hướng người dùng |
| 13 | `_comment` trong JSON Keycloak | **bỏ** | `ProtocolMapperRepresentation` không hứa nhận property lạ ⇒ rủi ro import; giải thích sang README |
| 14 | `ho-agentops` trong 4 thư mục của tôi | **giữ, bảo vệ khỏi codemod** | ns/realm mới là `agentos` (không phải `ho-agentos`) ⇒ rename máy móc sai; T-35 sở hữu |

---

## 9. Việc KHÔNG làm (đúng phạm vi)

- Không đổi tên chart/release/image/namespace/host (**T-35**) — xem N-3.
- Không thêm client `rai-cowork` (**T-5**) — §4.5.
- Không thêm trang/nav `/workforce` (**T-3**), không dựng lớp i18n (**T-37**, R-35).
- Không chạm `services/ui` legacy (`exclude_paths`), `services/api`/`services/runtime` (agent khác), `contracts/**` (T-34), `scripts/**`, `docs/techdebt/TECHDEBT.md`.
- Không sửa 17 test đỏ sẵn do Node 26 (§1, N-1) — đã chứng minh trên baseline sạch, 0 net-new failure.
- Chưa commit (theo luật chặng).
