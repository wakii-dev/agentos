# Handoff — Reuse Agent có sẵn ở bước Đề xuất (teams/new)

> Spec: `.kiro/specs/teams-new-agent-reuse/` (requirements + design + tasks).
> Ngày: 2026-07-13. Loại: Feature (+ Gap). Trạng thái: **code xong, unit+FE test xanh; E2E-on-kind PENDING** (xem §5).

## 1. Làm gì

Ở bước **Đề xuất** của wizard `teams/new`, mỗi agent card có dropdown **"Dùng agent có sẵn"** liệt kê agent cùng archetype đã build từ các workflow đã activate. Chọn một → agent tại slot được **thay (clone)** bằng agent đó: bê nguyên `operations[]` + recording (khỏi record lại, khỏi cấu hình lại). Không chọn → giữ agent auto-đề-xuất như cũ.

Scope nguồn reuse cấu hình qua env; chỉ làm thao tác **thay thế** (số agent không đổi).

## 2. Quyết định kiến trúc chốt (khác design ban đầu)

- **KHÔNG endpoint write mới, KHÔNG reducer action mới.** Reuse dùng lại `PATCH /v1/teams/{sid}/agents/{aid}/spec` (`api.updateAgentSpec`) → `reloadTeam()` (dispatch `RELOAD`) — đúng đường persist→reload của inline op-edit hiện có.
  - Server `prepare_spec_edit` tự ép `agent_id` = id đích → **giữ node id / edges** (Property 1).
  - Server set `trial_status={}` mỗi lần sửa spec → **reset trial verdict** (Property 3); HYDRATE sau đó đóng publish gate.
  - `RELOAD` là writer DUY NHẤT (INV-1, Property 4). Tránh nhân bản logic merge/trial-reset của server.
- **Recording resolve theo `recording_id` + tenant** (recording-first, `session_preflight`/`recording_fetch`) → reuse **cùng tenant KHÔNG cần clone recording / draft binding**. recording_id đi theo trong `agent_spec.operations[].params`.

## 3. Files

**Backend**
- `services/api/config.py` — thêm `agent_reuse_enabled` (default true) + `agent_reuse_scope` (`platform|tenant|user`, default `tenant`), env `AGENTOPS_AGENT_REUSE_*`.
- `services/runtime/ai/agent_reuse.py` **(mới)** — generic builder: `resolve_scope()`, `list_reusable_agents()`, helpers `_extract_recording_id` / `_candidate_from_step`. Đọc `workflows.definition_json.steps[].config.agent_spec`, lọc scope+archetype, loại candidate hỏng.
- `services/api/routes_teams_specs.py` — route `GET /v1/teams/reuse/agents?archetype=&q=` (2-segment, không đụng `GET /{session_id}`; auth `current_principal` + tenant isolation theo scope; kill-switch → list rỗng).

**Frontend**
- `services/ui/src/lib/api.ts` — type `ReusableAgent` + method `listReusableAgents(archetype, q?)`.
- `services/ui/src/hooks/useReusableAgents.ts` **(mới)** — TanStack Query, gated on open.
- `services/ui/src/components/builder/ReuseAgentPicker.tsx` **(mới)** — dropdown radix (a11y keyboard/focus), loading/empty/list, `onSelect` bubble.
- `services/ui/src/pages-next/TeamCreation.tsx` — `handleReuseAgent` (updateAgentSpec→reloadTeam) + `reuseApplyingId`; render `<ReuseAgentPicker>` trong card propose (stopPropagation).
- `services/ui/src/i18n/{en,vi}.json` — 9 khóa `team_creation.reuse.*` (balanced).

**Test**
- `services/tests/test_agent_reuse.py` **(mới)** — 15 case (pure helpers + `list_reusable_agents` trên PG thật: scope/archetype/query filter, loại hỏng).
- `services/ui/src/__tests__/ReuseAgentPicker.test.tsx` **(mới)** — 4 case (gated fetch, empty, select bubble, disabled).

## 4. Verify đã chạy (xanh)

- Backend: `test_agent_reuse.py` **15/15 pass** trên Postgres thật (port-forward `postgres-postgresql` → localhost:5433; cần `PYTHONUTF8=1` trên Windows — xem TD-0017).
- Route đăng ký: xác nhận in-process `/v1/teams/reuse/agents` có trong router.
- FE: `tsc --noEmit` sạch cho file mới (các lỗi tsc còn lại thuộc test file có sẵn: api.test / BuilderToolbar / useCatalogHooks — không liên quan); `eslint --quiet` sạch; `TeamCreation.test.tsx` **64/64**; `ReuseAgentPicker.test.tsx` **4/4**.

## 5. PENDING — E2E-on-kind (chạy ở môi trường dev chuẩn)

Bị chặn trên máy hiện tại do **WSL bash relay lỗi** (`execvpe(/bin/bash) failed`), không phải do code. Cần chạy theo `deploy.md §11`:

```bash
./scripts/deploy-fast.sh api ui
curl -sk -o /dev/null -w "%{http_code}\n" "https://agentops.test/api/v1/teams/reuse/agents?archetype=fetch"   # 200/401, KHÔNG 404
```
Rồi UI flow: tạo đội → Đề xuất → card fetch → "Dùng agent có sẵn" → chọn → xác nhận agent thay + "đã dạy" + ops đúng → Thử nghiệm chạy lại (không dùng green cũ) → F5 giữ nguyên. Đổi `AGENTOPS_AGENT_REUSE_SCOPE` (deploy `--helm`) verify lọc platform/tenant/user.

## 6. Tech-debt ghi kèm (ngoài scope, không sửa)

- **TD-0013** (P2) — SQLite path còn trong source production.
- **TD-0017** (P3) — migration `.sql` đọc `read_text()` thiếu `encoding="utf-8"` → vỡ trên Windows cp1252 (phải `PYTHONUTF8=1`).

## 7. Ngoài scope (spec riêng sau)

Thêm agent có sẵn (roster tăng) + wiring DAG node mới; recording không hợp → bước Thử nghiệm lo; kiểu tham chiếu (reference) + versioning.

## 8. Cập nhật sau E2E (2026-07-13)

- **Bugfix (P1):** route reuse lấy nhầm `TeamsSessionStore` (không có bảng workflows) → builder nuốt lỗi → luôn rỗng. Sửa: dùng app `PgStore` (`from .app import get_store`). Chỉ đổi trong route reuse.
- **Kill-switch hiển thị đúng:** endpoint trả thêm `enabled` (từ `AGENTOPS_AGENT_REUSE_ENABLED`). FE fetch eager (dedup theo archetype) để biết cờ trước khi mở → khi `enabled:false` **ẩn hẳn** picker (trước đó vẫn hiện nút + rỗng).
- **UI 2 tầng:** dropdown gom theo **workflow** (tier-1: "tên · N agent") → mở submenu chọn agent (tier-2, hiển thị như cũ). Client-side group theo `source_workflow.id`, KHÔNG đổi BE (ngoài cờ `enabled`).
- Test: `ReuseAgentPicker.test.tsx` 5/5 (eager fetch, ẩn khi disabled/enabled:false, empty, group-by-workflow) + `TeamCreation.test.tsx` 64/64; eslint sạch.
- **Restart:** cả `agentops-api` (đổi shape response + bugfix store) **và** `agentops-ui` (FE grouping + enabled).
