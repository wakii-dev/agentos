# v3-digital-workforce — Execution Prompt
> Plan: docs/specs/v3-digital-workforce.html (B duyệt 2026-10-14: "approve, burn hết toàn bộ scope") · Chặng: 0 → (1 ∥ 2 ∥ 3) · Tasks: T-0…T-46

## TASK
Hiện thực toàn bộ scope spec v3-digital-workforce (AgentOS) autonomous: Chặng 0 (barrier tên sạch + schema + hợp đồng + scaffold) rồi chặng 1/2/3 song song.

## WORKING DIR
/Users/koi/Documents/workspaces/agentos · nhánh `main` local (remote `ci`/`main` = 54d9eed). Mỗi chặng commit local sau exit gate; KHÔNG push (chưa được yêu cầu).

## CONTEXT
- Code = snapshot AgentOps v2 @4588cb94 (Python FastAPI + Temporal + ui/ui-v2). 529 file .py / ~4.9k dòng tham chiếu `agents|agent_id|agent_spec|agent_types`.
- SoT quyết định: docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md. Thiết kế: SDD docs/design/v3-digital-workforce-sdd.html. ADR-0058…0069.
- Test PG-only: `AGENTOPS_TEST_PG_URL` (carve-out ADR-0069 §6) — lấy creds từ Secret trong cluster, KHÔNG in ra log/handoff.
- Toolchain: Python 3.12 venv (tạo `.venv` trong repo nếu thiếu), Node 26, Rust 1.99 (`~/.cargo/bin`), kind cluster `ho-agentops` (ns mới `agentos`, `agentos-infra`).

## QUYẾT ĐỊNH B
Xem file SoT §1–§8. Cốt lõi: hệ thống mới (không RENAME tại chỗ) · polyglot (BFF Fastify, Edge Gateway Rust, Tauri Rust + extension MV3, không sidecar Python) · env `AGENTOS_*` + metric `agentos_*` · path không tiền tố version · A = KhoiPD.

## CONSTRAINTS
rules.md §0, §3, §5, §6, §13 · không mock infra trong E2E · không `--no-verify` · không per-case · không bịa symbol.

## STAGES (DAG)
### Chặng 0a — naming map + glossary + hợp đồng (song song)
| Agent | T | FILES TO WRITE |
|---|---|---|
| naming | T-0 (+ map máy đọc cho T-33) | contracts/naming-map.json, docs/conventions/digital-workforce-glossary.md, scripts/lint-copy-jargon.mjs |
| contracts | T-34 | contracts/** (trừ naming-map.json), Makefile target contracts-check, scripts/contracts/** |
- Exit: `python -m json.tool contracts/naming-map.json` · `make contracts-check` exit 0.

### Chặng 0b — codemod theo thư mục (song song, cùng một naming map)
Mỗi agent chỉ sửa thư mục của mình; mọi agent áp CÙNG map ⇒ trạng thái cuối nhất quán.
- Exit: Chặng 0c.

### Chặng 0c — tích hợp: migrations schema mới, boot ×2 DB trắng, full pytest PG, vitest, T-20 gate, T-35 scaffold + deploy ns agentos
- Exit: migration ×2 xanh · pytest xanh (trừ đỏ sẵn đã ledger) · `grep` tên cũ = 0 ngoài allowlist · `grep -c RENAME` migration = 0 · pods agentos Running · `curl -sk https://agentos.test/api/healthz` 200.

### Chặng 1 ∥ 2 ∥ 3 — theo §Tasks spec, chia agent theo file không trùng; mỗi chặng: E2E kind → senior review → scan → commit.

## ORCHESTRATOR
Đọc lại spec mỗi chặng · giao sub-agent · tự verify exit gate bằng lệnh · FAIL ⇒ §13.3 · ghi handoff `v3-digital-workforce-stage-<k>-done.md`.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu · hạ tầng chết ⇒ restart, không mock · Context7 không có ⇒ `unverified`.

## FINAL EXIT
R/T 100% ✅ (trừ phần bị chặn bởi OQ-39…42, ghi rõ) · E2E/golden đạt ngưỡng · review 0 P0–P1 · scan CLEAN · commit.

## CHẶNG 1 — kế hoạch wave (ghi 2026-10-16, resume sau khi wave 1 bị ngắt)
Trạng thái lúc resume (đã kiểm bằng `git status` + đọc handoff): workforce-be / etl / bff-auth IN-PROGRESS (code dở trong working tree); T-39 có diff `requirements.txt` + `api.Dockerfile` (CMD bị lặp 2 lần) nhưng không handoff; T-26/27/28/29/15/40 chỉ có bản viết nhầm ở `_backup-v3-misplaced-20261016-0110` (tham khảo, không copy).
Luật chung mọi agent: `docs/_handoff/v3-chang1-wave1-brief.md`. KHÔNG ai sửa `docs/architecture/**` (việc khác đang dở).

| Stage | Agent | T | FILES TO WRITE (không trùng) |
|---|---|---|---|
| A | workforce-be | T-1 T-2 T-23 | routes_workers.py, routes_org_chart.py, departments_store.py, _worker_skill_type.py (xoá), services/runtime/workers/**, test_workforce_* / test_org_chart.py |
| A | bff-auth | T-36 | services/bff/**, infra/helm/agentos-bff/**, ui-v2 src/lib/{authToken,http,sse,api}.ts + pages/Login.tsx |
| A | etl | T-41 | services/runtime/etl_v2/**, scripts/etl/**, docs/runbook/etl-v2-to-v3.md, test_etl_v2_* |
| A | perf | T-39 | infra/docker/api.Dockerfile, services/requirements.txt, infra/helm/agentos-api/values*.yaml |
| A | pin | T-26 | services/runtime/workflow_versions/**, workflow.py, store.py (phần workflow), routes_runs.py, worker_activities.py, test_version_pin_* |
| A | skills | T-27 T-31 | services/runtime/skills/**, routes_skills*.py, _skills_access.py, routes_recording_versions.py, routes_recording_library.py, skill_types proposals, test_skills_* test_recording_lifecycle_* |
| A | metrics | T-40 | services/runtime/metrics/product_funnel*.py, scripts/measure-product-funnel.py, test_product_funnel_* |
| B (đọc A) | lifecycle | T-28 T-29 | routes_workflows.py, _workflows_lifecycle.py, services/runtime/issues/**, routes_issues.py, test_workflow_lifecycle_* test_issues_* |
| B (đọc A) | intent | T-15 | services/runtime/intent/**, routes_intent*.py, eval intent golden, test_intent_* |
| C | integration | — | app.py, permissions.py, migrations/**, contracts/**, nav — áp mọi INTEGRATION REQUESTS; pytest PG; deploy-fast; E2E kind |
| D | review | — | senior review §8 + scan §9 · KHÔNG commit (chờ B test xác nhận) |
FE (T-3, T-4, T-32, T-37) + T-16, T-30, T-38 = wave 2 (phụ thuộc wave 1).
