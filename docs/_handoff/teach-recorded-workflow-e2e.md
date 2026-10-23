# teach-recorded-workflow-e2e — Execution Prompt
> Plan: docs/specs/teach-recorded-workflow-e2e.html (B duyệt 2026-10-21, chat: "Approve spec, approve all thing cho đến khi tôi wake up") · Stages: 5 (S0–S4) · Deliverables: T-0…T-16

## TASK
Dạy trọn một quy trình có bước ghi thao tác (record → verify → parameterise → map → schedule → probe → result → FPT Chat), generic; use case thuế/BI chỉ là TEST CASE.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-teach`, nhánh `feat/v3-teach-recorded-workflow` cắt từ `feat/v3-mcp-enablement` @ `c7d40a5` (spec xếp chồng lên MCP R-8/R-13). Trước push: merge lại `feat/v3-mcp-enablement` + `origin/ci`, chạy lại gate.

## CONTEXT
- Gap analysis: `docs/_handoff/teach-recorded-workflow-gap.md` (file:dòng). Tên v3: `skill_types`, `workers`, `op_to_skill` (CLAUDE.md).
- Test PG: CHỈ cổng 5434, `-n 0`, mỗi agent đặt `PYTEST_XDIST_WORKER=teach_<agent>` (DB riêng, không giẫm nhau). DSN:
  `export AGENTOPS_TEST_PG_URL=$(grep -ohE "postgresql://[^ \`]*@127.0.0.1:5434/agentos" /Users/koi/Documents/workspaces/agentos/docs/_handoff/overnight-debt-burndown-s0-1.md | head -1)` — KHÔNG in ra. 5433 CẤM.
- Kind dùng chung: mutex `/private/tmp/claude-501/kind-lock` (mkdir) cho mọi deploy/lane; luôn `rm -rf` khi xong; `--context kind-agentos`; không prune Docker; không chạm `*agentops*`.
- Ledger: TD mới từ **TD-0900**. ADR mới số ≥ **0090** (`docs/roadmap/decisions/00NN-*.md`) + ADR HTML trong `docs/adr/` theo spec.

## QUYẾT ĐỊNH B (bắt buộc phản ánh)
Q1 người tự đăng nhập, không lưu mật khẩu · Q2 lịch = dữ liệu, từ–đến = tham số có kiểu, mặc định "tháng trước" · Q3 BI cùng cơ chế phiên · Q4 FPT Chat gửi người dạy + người nhận thêm có UI · Q5 một lượt chạy sống ở Portal + Cowork · Q6 quy tắc dạy bằng chat trên file mẫu, Tím hỏi lại · Q7 map/fan-out generic, hồ sơ cách ly theo lượt · R-20 bước chạy một lần dùng hồ sơ Chrome mặc định · OQ-10 BI generic.

## AUTONOMOUS DECISIONS (orchestrator; ghi lại vào spec §D-19)
- AD-1 T-0: B chưa gửi file mẫu ⇒ fixture **tổng hợp, đã khử** (không dữ liệu thật) mô phỏng shape `sample_data/`; bảng quy tắc tổng hợp; T-0 = 🟡 chờ file thật của B (không chặn code).
- AD-2 T-15 (T-real với B trên CI) và T-16 "commit sau khi B xác nhận": theo lệnh B (chạy autonomous tới MR) ⇒ commit theo stage, push, mở MR vào `ci`, KHÔNG merge; T-15 = ❌ chờ B.
- AD-3 Đăng ký migration: Stage 0 tạo toàn bộ module bảng mới D-14 + widen vocab + đăng ký trong `_steps_platform.py` một lần; stage sau chỉ sửa module của chính mình (không file chung).
- AD-4 OQ-8 (extension trong hồ sơ cách ly): host dùng `--user-data-dir` riêng do Cowork quản lý; không có extension trong hồ sơ ⇒ `profile_unavailable` (fail-loud), không rơi về hồ sơ mặc định.

## CONSTRAINTS
rules §0, §3 (3.2 no per-case, 3.4 INV-1, 3.5 INV-2), §4 (tier tự host, guard in/out, redact), §5 (PG-only, migration idempotent, route không prefix `/api`), §6 (budget: route 400 · tsx 300 · test 800 · khác 500; env chỉ trong config*), §13. Không tên production chứa `tax|hoadon|reconciliation`. Không commit trong stage (orchestrator commit ở ranh giới stage).

## STAGES (DAG)
### Stage 0: schema — Reads: spec + gap
| Agent | T | FILES TO WRITE | Khuôn |
|---|---|---|---|
| S0-A | T-1 | `contracts/openapi/agentos-core.yaml`, `contracts/schemas/edge-job.schema.json`, `contracts/schemas/recording-param-schema.schema.json` (mới), `contracts/generated/**`, `docs/adr/adr-map-step-fan-out.html`, `docs/adr/adr-recording-step-list-not-opchain-surface.html`, `docs/roadmap/decisions/0090-*.md`, `0091-*.md` | `docs/adr/adr-v2-experience-layer-no-opchain-surface.html`; `make contracts-gen` |
| S0-B | T-1 (DDL D-14) | `services/runtime/migrations/{workflow_param_sets,edge_test_replays,device_session_probes,notify_recipients,run_summaries,teach_session_events}.py`, `migrations/_status_vocab.py`, `migrations/_steps_platform.py`, `migrations/_core_ddl_workforce.py` (chỉ nếu cột `edge_jobs.profile` cần), test migrate | `migrations/edge_write_approvals.py` |
| S0-C | T-0 (AD-1) | `services/tests/fixtures/teach_recorded/**` | `sample_data/`, `services/tests/fixtures/*recon*` |
- Exit gate: `make contracts-gen && make contracts-check`; pytest migrate 2 lần (PG 5434); `scripts/secret-scan.sh services/tests/fixtures/teach_recorded` sạch.
- Handoff: `docs/_handoff/teach-recorded-workflow-e2e-stage-0-done.md`

### Stage 1: core (song song, không file chung) — Reads: stage-0-done
T-2 (M-B) · T-3 (M-C) · T-4 (M-D) · T-5 (M-E) · T-6 (M-F) · T-7 (M-G) — FILES TO WRITE đúng bảng §Tasks của spec, TRỪ `migrate.py`/`_steps_platform.py`/`_status_vocab.py` (đã xong ở S0; agent sửa module bảng của mình nếu cần).
- Exit gate: pytest từng vùng (PG 5434) xanh, `cargo test` gateway + host, extension `npm test`, `ruff`, `scripts/lint-guardrails.sh` trên file đổi.
- Handoff: `…-stage-1-done.md`

### Stage 2: composer + UI — Reads: stage-1-done
T-8 (M-H runtime/ai) · T-9 (M-I ui-v2 + guide VN/EN) · T-10 (M-J cowork src, không src-tauri).
- Exit gate: pytest composer + `test_guard_surfaces.py`; `npm run check:fe && npm run test` (ui-v2); Cowork vitest + build.
- Handoff: `…-stage-2-done.md`

### Stage 3: E2E + golden — Reads: stage-2-done
T-11 (mock sites + lane `teach_recorded` + Playwright, chạy trên kind có mutex) · T-12 (agent ĐỘC LẬP: golden teach-compose ≥ 20 mô tả + reconcile golden).
- Exit gate: `make e2e-local -- --only teach_recorded` exit 0; runner golden exit 0 (≥ 0.9); regression `device_recon device1 device2 mcp_onboarding teach`.
- Handoff: `…-stage-3-done.md`

### Stage cuối: T-13 sync docs → T-14 senior review loop (0 P0–P1) → scan §9 → merge MCP + origin/ci → gate lại → commit → push → MR (`glab mr create`, mô tả tiếng Việt) → `teach-recorded-workflow-e2e-done.md`.

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage bằng sub-agent · tự verify exit gate bằng lệnh · FAIL ⇒ §13.3 trong stage đó · ghi handoff · stage kế.
## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu scope hẹp · hạ tầng chết ⇒ khởi động lại, không mock · việc lâu ⇒ nền · Context7 không có ⇒ `unverified`.
## FINAL EXIT
R/T ✅ (trừ T-0 🟡, T-15 ❌ chờ B) · lane teach_recorded xanh · review 0 P0–P1 · scan CLEAN · MR mở.
