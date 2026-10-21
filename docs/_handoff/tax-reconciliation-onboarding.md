# tax-reconciliation-onboarding — Execution Prompt
> Plan: docs/specs/tax-reconciliation-onboarding.html (B duyệt 2026-10-20) · Stages: 4 · Deliverables: R-1…R-10

## TASK
Dạy luồng đối soát cơ quan thuế bằng chat (Portal Tím + Cowork), rồi chạy thật: 3 bước máy tải file thuế (3 MST) + 1 bước máy tải BI ⇒ gộp ⇒ đối soát ⇒ báo cáo; quy tắc xử lý file là dữ liệu, tất định.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos`, nhánh `feat/v3-tax-recon-onboarding` — **xếp chồng trên `feat/v3-device-real-machine-2` (MR !5, chưa merge)** vì vùng D sửa cùng file Cowork; rebase lên `ci` khi !5 merge (Autonomous Decision).

## CONTEXT
- Cụm `kind-agentos`, ingress `https://agentos.test:8443`; v2 `ho-agentops` LIVE — luôn `--context kind-agentos`.
- Test BE: `kubectl --context kind-agentos port-forward -n agentos-infra pod/postgres-postgresql-0 5434:5432` + `AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos .venv/bin/python -m pytest <paths> -n 0 -ra` — **5433 trên máy này là PG v2 (ho-agentops), CẤM dùng**.
- FE: `cd services/ui-v2 && npm run check:fe && npm run test`. Cowork: `apps/cowork` vitest + `cargo test`.
- Gap map + file:dòng: spec §Context (G-1…G-6).

## QUYẾT ĐỊNH B
OQ-1 chat cả Portal + Cowork, chung Intent Gateway · OQ-2 3 MST = 3 bước riêng (không vòng lặp) · OQ-3 đăng nhập = dừng chờ người gõ, không lưu mật khẩu · OQ-4 mẫu = ghi thật (T-0).

## CONSTRAINTS
rules §0 (generic, không per-case: không file/hàm production tên `tax_*`/`reconciliation_*`), §3.3, §4.5 (guard mọi bề mặt chat), §5 (PG-only, route không prefix `/api/`), §6 (size budget, config tập trung), §13.1 (đọc module + caller + 1 ví dụ trước khi viết; không bịa symbol). Không commit trong stage.

## STAGES (DAG)
### Stage 1 — song song (T-1 ‖ T-2) · T-0 cùng B chạy song song
| Agent | Deliverables | FILES TO WRITE | Khuôn / canonical |
|---|---|---|---|
| A intent | T-1 (R-1, R-2) | `services/runtime/intent/**`, `services/api/routes_kb_chat.py`, `services/runtime/ai/kb_answer*.py` (chỗ gọi router), `services/ui-v2/src/components/kb/**`, `services/ui-v2/src/lib/kbApi.ts`, tests `services/tests/test_intent_*`, `test_kb_chat_*` | Intent Gateway `router.py`/`dispatch.py`; thẻ xác nhận Cowork `surface_cowork.py` |
| B bước máy | T-2 (R-5, R-7, phần BE của R-4) | `services/runtime/activities/edge_dispatch.py`, compile skill→activity (agent xác định, ghi vào handoff), `services/api/_provisional_recording_binding.py`, `services/api/routes_device_recordings.py`, migration mới (nếu cần), tests `services/tests/test_edge_dispatch_*`, `test_device_recordings_*` | `recording_fetch.py` (nạp bảng), `specs/artifact_data.py::load_download_frame`, `csv_io` |
- Exit gate: pytest các file test của vùng xanh + không net-new failure; ui-v2 `check:fe` + vitest; handoff `tax-reconciliation-onboarding-stage-1-done.md` có **hợp đồng** (frame chat `status`/`teach`, `POST /devices/recordings` thêm `teach_session_id`/`step_key`, shape bước máy trong workflow definition).

### Stage 2 — song song (T-3 ‖ T-4), đọc hợp đồng stage 1
| C Dạy việc | T-3 (R-3, R-4 UI, R-10 form) | `services/runtime/ai/chat_worker_tools.py` + phân tích, `services/ui-v2/src/components/teach/**` |
| D Cowork | T-4 (R-4 app, R-6, chat kinds) | `apps/cowork/src/**`, `apps/cowork/src-tauri/src/**` |

### Stage 3 — T-5 lane E2E kind (3+1 bước máy mô phỏng + fixture + bảng quy tắc T-0) ⇒ deploy-fast ⇒ golden intent + KB compare
### Stage 4 — T-6 outcome thật cùng B ⇒ T-7 senior review ⇒ scan ⇒ commit theo vùng ⇒ MR

## ORCHESTRATOR
đọc lại spec mỗi stage · chạy stage bằng sub-agent · tự verify exit gate bằng lệnh · FAIL ⇒ §13.3 · ghi handoff · stage kế

## ERROR RECOVERY
agent trả thiếu ⇒ chạy lại phần thiếu · hạ tầng chết ⇒ khởi động lại, không mock · việc lâu ⇒ nền

## FINAL EXIT
R-1…R-10 ✅ · golden intent strict ≥ 0.95, false-run 0 · KB golden không tụt · review 0 P0–P1 · scan CLEAN · MR
