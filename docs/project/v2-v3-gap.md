# Gap v2 → v3: tính năng v2 nào đã chạy trên v3, cái nào chưa

> Đo ngày **2026-10-17**. v2 = commit gốc `54d9eed` (bản chép từ `frt-aix-bo@4588cb94`) · v3 = HEAD nhánh `feat/v3-golden2-leave-cowork`.
> Yêu cầu B: **mọi tính năng v2 phải chạy được trên v3.**

## Kết luận nhanh

| Tầng | Trạng thái | Bằng chứng |
|---|---|---|
| **API (backend)** | 🟢 gần đủ về đường dẫn | 331 route v2 → 277 giữ nguyên + 54 đổi tên (`agents`→`workers`/`skills`, `archetypes`→`skill-types`, bỏ tiền tố `/v1`). **0 route v2 bị mất hẳn.** |
| **API chạy thật** | 🟢/🟡 | probe 75 route GET không tham số qua ingress kind bằng `admin.platform` (đã ghép prefix router): **64 × 200** · 5 × 422 (cần tham số) · 5 × 403 (đúng quyền: `datasets.raw_read`, `metrics/value/*`) · **1 × 503 `/admin/users`** — lỗi thật duy nhất |
| **Hành vi backend** | 🟡 | 92 test v2 đỏ sẵn trên v3 (TD-0456) + 4 P1 do đổi schema (TD-0372…0375). Đang chạy lại toàn bộ test — xem §4 |
| **Giao diện (FE)** | 🔴 **thiếu nhiều nhất** | cây FE v2 `services/ui` (547 file, 35 route) **đã xoá** khỏi v3 (TD-0407). `ui-v2` hiện chỉ có 18 route ⇒ **17 màn hình v2 chưa có trên v3** (§2) |
| **Dữ liệu** | 🟡 | ETL v2→v3 chạy idempotent; chưa cutover bộ phận nào (T-41) |

**Gap lớn nhất là giao diện**: backend v3 vẫn có API cho hầu hết tính năng v2, nhưng người dùng không có màn hình để dùng.

## 1. API — đổi tên, không mất

Đối chiếu từng decorator `@router.<method>("…")` giữa hai commit.

| Nhóm v2 | Trên v3 | Ghi chú |
|---|---|---|
| `/agents`, `/agents/{id}`, `/admin/agents` | `/workers`, `/skills`, `/admin/workers` | ADR-0058 (worker = nhân viên số, skill = kỹ năng). ⚠ TD-0372: skill type không round-trip qua `/workers` |
| `/archetypes`, `/admin/archetypes` | `/skill-types`, `/admin/skill-types` | |
| `/agents/{id}/recordings/*` (12 route) | `/skills/{id}/recordings/*` | ⚠ TD-0375: FK recording đổi đích |
| `/{session}/agents/{id}/spec`, `/operations/*` | `/{session}/skills/{id}/…` | |
| `/org-chart` | `/workforce/org-chart` | |
| `/v1/tasks*`, `/v1/tools`, `/v1/mcp` | `/tasks*`, `/tools`, `/mcp` | bỏ tiền tố version |
| `/internal/agent-invocations/*` | `/internal/worker-invocations/*` | ⚠ TD-0373 sentinel `__governance__` |
| `/runs/{id}/agent-work`, `/agents/{id}/rerun` | `/runs/{id}/skill-work`, `/skills/{id}/rerun` | |
| `/sessions/{id}/bind-agent` | `/sessions/{id}/bind-worker` | |

**v3 thêm 80 route mới** (vòng đời skill/worker, chat Cowork, intent, issues…).

**Lỗi chạy thật cần xử:** `GET /admin/users` → **503** (client admin Keycloak chưa cấu hình trên cụm v3).

## 2. Giao diện — 17 màn hình v2 chưa có trên v3

| Màn hình v2 (`services/ui`) | Có trên v3 (`ui-v2`)? | Task v3 tương ứng |
|---|---|---|
| `/dashboard` | ✅ `/overview` | |
| `/teams`, `/teams/new` | ✅ | |
| `/sessions` | ✅ | |
| `/workflows`, `/workflows/:id/run` | ✅ | |
| `/runs`, `/runs/:id` | ✅ | |
| `/login` | ✅ | |
| (mới v3) `/kb-chat`, `/kb-admin`, `/content-safety` | ✅ | |
| `/agents`, `/agents/org` | ❌ | **T-3** `/workforce` + org chart |
| `/approvals` | ❌ | chưa có task FE — **cần thêm** |
| `/tasks` (hộp việc người) | ❌ | chưa có task FE — **cần thêm** |
| `/runs/:id/audit`, `/audit` | ❌ | chưa có task — **cần thêm** |
| `/templates`, `/templates/:id/run` | ❌ | T-38 (marketplace) một phần — **cần thêm** |
| `/builder`, `/builder/:templateId` | ❌ | **T-4** wizard "Dạy việc" |
| `/builder/agents/:id/recording-studio`, `…/recordings/:id/review`, `…/edit` | ❌ (ui-v2 chỉ có `RecordingReview` trong wizard) | T-31 BE ✅ · FE **cần thêm** |
| `/agent-type-proposals` | ❌ | T-32 một phần — **cần thêm** |
| `/value`, `/insights/bottlenecks`, `/insights/goals` | ❌ | T-40 (số đo) một phần — **cần thêm** |
| `/settings` | ❌ | **cần thêm** |
| `/admin/users`, `/admin/rbac`, `/admin/policies`, `/admin/departments`, `/admin/tenants`, `/admin/domains`, `/admin/settings` | ❌ (7 màn) | **cần thêm** (T-23 chỉ BE) |

⇒ **Ngoài T-3/T-4/T-32/T-38/T-40 đã có trong spec, còn ~12 màn v2 không nằm trong task nào của v3.** Đây là phần thiếu so với yêu cầu "v2 phải chạy trên v3".

## 3. Dữ liệu & vận hành

| Việc | Trạng thái |
|---|---|
| ETL v2 → v3 (workflow, recording, KB, user/role, ca làm 90 ngày) | 🟡 job idempotent chạy 2 lần không nhân đôi (T-41) |
| Cutover từng bộ phận + tắt v2 | ⬜ (T-24, T-41) |
| Cấu hình cluster CI/prod của v3 (`env.ci`, ExternalSecrets) | ⬜ |
| User Keycloak thật (v3 realm hiện chỉ có user mẫu clone từ v2) | ⬜ (OQ-41) |

## 3b. Dữ liệu thật trên CI (lấy về 2026-10-17)

- Snapshot chỉ-đọc DB v2 CI (`fke-ci-finops-agent`, ns `ho-agentops`, PG 17.6) bằng `pg_dump` — **bỏ dữ liệu** các bảng hội thoại/log chứa câu hỏi người dùng (`kb_message`, `kb_conversation`, `team_chat_messages`, `kb_unanswered`, `kb_gate_log`, `ai_invocations`…). File lưu **ngoài repo**: `~/.agentos/ci-snapshot/` (quyền 600). Dựng lại thành container `agentos-v2-ci` (pgvector pg17, `127.0.0.1:5440`) — 0 lỗi.
- Quy mô: **74 workflow** (48 active) · **48 agent** · **43 recording** · 59 workflow version · 106 run (41 workflow đã từng chạy, gần nhất 2026-10-16) · KB 279 văn bản / 3.934 chunk / 3.788 FAQ · 3 tenant · 8 phòng ban · 30 lịch chạy.
- **ETL rehearsal** (`run_etl.py --dry-run`, v2 thật → DB v3 trắng): tenants/domains/org_units/workers/workflows/workflow_versions **reconciled=ok**; **dừng ở `skills`**: 4 agent hệ thống không có loại kỹ năng tương ứng ở v3 — `__governance__` (archetype `governance`), `workflow_runtime`, `workflow_runtime_default`, `enterprise_orchestrator_default` (archetype rỗng). Runbook §2a: đây là **quyết định**, không tự sửa code.
- Preflight khác sạch: 0 recording mồ côi · không trùng tên KB collection khi gộp `frt`→`ho`.
- Chưa lấy: object store (file recording, văn bản KB gốc) của CI.

## 4. Hành vi backend — kết quả chạy toàn bộ test

Số đã chứng minh: **92 test đỏ sẵn trên HEAD `35e4362`** (TD-0456, kiểm bằng worktree ở 3 lát độc lập), trong đó đã sửa 8 (TD-0467) ⇒ còn ~84. Đây chính là phần hành vi v2 gãy trên v3, chưa phân nhóm theo tính năng.

Lượt chạy lại toàn bộ (`pytest services -n 4`, ~2 giờ) đang chạy nền từ 14:00 — log `/tmp/gap/pytest.log`. Khi xong sẽ phân nhóm đỏ theo tính năng v2 và điền vào đây.

## 5. Đề xuất

1. **Thêm vào spec v3 một nhóm task "v2 parity FE"** cho ~12 màn chưa có task: approvals, tasks, audit, templates, recording studio, agent-type proposals, value/insights, settings, 7 màn admin. Mỗi màn dựng trên ui-v2 (token + typed API + TanStack Query), gọi đúng API v3 đã đổi tên.
2. **Sửa 4 P1 do đổi schema** (TD-0372…0375) và 503 `/admin/users` — đây là chỗ hành vi v2 gãy thật trên v3.
3. **Phân nhóm các test đỏ** (§4) theo tính năng v2 ⇒ mỗi nhóm một việc sửa ở đúng tầng.
4. Golden "v2 parity": một kịch bản E2E qua ingress cho từng tính năng chính của v2 (tạo team → chạy workflow → recording → duyệt → audit), chạy trên cả v2 và v3 để so.
