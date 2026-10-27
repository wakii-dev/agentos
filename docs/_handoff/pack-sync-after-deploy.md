# pack-sync-after-deploy — Execution Prompt
> Plan: docs/specs/pack-sync-after-deploy.html (owner duyệt 2026-10-27, đợt 1) · Stages: 2 · Deliverables: T-1, T-2, T-3, T-6, T-7, T-8

## TASK
Sau mỗi lần api khởi động, một luồng nền tự nạp các pack có nội dung đổi, theo thứ tự manifest, ở chế độ `off` / `auto` / `approve`. CI/UAT = `auto`, prod = `approve`. Màn hình duyệt (R-6) sang đợt 2.

## WORKING DIR
Repo root, nhánh `feat/pack-sync-after-deploy` (tách từ `ci` c8b66475).

## CONTEXT
- Sự cố dẫn tới spec: merge `feat/mcp-aegis-jira-confluence`, CI build xong nhưng không ai chạy runbook S-1 ⇒ Portal CI không có Jira/Confluence, SR-10.1 vẫn bản cũ.
- Đường nạp chuẩn (tái dùng, không mở đường thứ hai): `workforce_seed/loader.seed_worker_pack` + `skills/contract_trial.trial_library_pack`.
- Khuôn luồng nền: `services/api/_app_bootstrap.start_demo_pack_seed`.
- Test: PG-only, `source tmp/test-env.sh`, chỉ test liên quan, `-n 0`.

## QUYẾT ĐỊNH (owner 2026-10-27)
- OQ-1: maintainer ở `auto` = tài khoản dịch vụ `svc.pack-sync`.
- OQ-2: CI/UAT tự phát hành; prod luôn `approve`. Báo B trong MR.
- OQ-3: để sau ⇒ R-6 / T-4 / T-5 đợt 2.
- OQ-4: kiểm lệch hợp đồng với aegis để spec sau (kiểm tay 2026-10-27: 18 tool, 0 lệch).

## CONSTRAINTS
§0, §5.1–5.3, §6, §13. Không commit trong stage. Không đụng `docs/project/tracker*`, `docs/techdebt`, `docs/devops-deployment` trong stage 1 (orchestrator giữ).

## STAGES (DAG)
### Stage 1: code + test (1 sub-agent)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| A | T-1, T-2, T-3 | `workforce_seed/pack_sync.py` (+ helper), manifest, 1 migration + đăng ký, `api/_app_bootstrap.py`, `api/config_flags.py`, `scripts/seed_worker_pack.py`, metric, test mới, spec §Autonomous Decisions + §Tasks |
| Orchestrator (song song) | T-7 (phần tài liệu) | `docs/devops-deployment/ci-factory-test-handoff.md` (D-3b), `ci-factory-config-diffs/agentos-api.env.ci.add.yaml`, file này |
- Exit gate: test mới + `test_workforce_seed_pack.py` + `test_demo_pack_boot_seed.py` + test của file đã sửa, `-n 0`, xanh; ruff sạch; kích thước file trong hạn mức.
- Handoff: `docs/_handoff/pack-sync-after-deploy-stage-1-done.md`.

### Stage 2: E2E kind → review → scan → commit (orchestrator)
- `deploy-fast.sh api` + `kubectl set env deployment/agentos-api AGENTOS_PACK_SYNC_MODE=auto AGENTOS_PACK_SYNC_MAINTAINER=<maintainer kind>`.
- Kiểm: restart lần 2 ⇒ 0 pack nạp; sửa W6 ⇒ chỉ W6; `approve` ⇒ thư viện dừng `pending_publish`.
- Senior review (§8) → vá → scan (§9) → tracker + TECHDEBT + spec §Tasks → commit → push → MR vào `ci`.

## FINAL EXIT
T-1/T-2/T-3/T-6/T-7 ✅ · review 0 P0–P1 · scan CLEAN · commit có tracker.
