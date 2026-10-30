# wf-readiness — Stage 4 (review · scan · sync) — 2026-10-30, chờ B test rồi commit

> Review: `wf-readiness-review-2026-10-30.md` (0 P0/P1; 3 P2 + 1 P3 vá, 5 P3 ghi lại). Scan `scripts/secret-scan.sh` trên mọi file của spec: CLEAN. Guardrails: không dòng nào cho file của spec. Issue #1583 → `status::review`.

## Trạng thái cuối (verify bằng lệnh sau vá)
- Offline pytest 5 file liên quan: 124 pass · 1 skipped · 1 fail có sẵn · 17 error cần PG. Reviewer chạy rộng hơn: 292 pass / 2 fail có sẵn / 18 error PG.
- `wf_readiness.py --workflow wf_hr_12`: exit 1 — missing 6 (5 declared_gaps + e2e lane), unknown 7, ok 15.
- `_wf_readiness_layers.py` = 500 LOC (đúng budget), ruff clean.

## Việc còn lại TRƯỚC commit (không làm được trên máy này)
1. **PG**: chạy `AGENTOPS_TEST_PG_URL=… .venv/bin/python -m pytest services/tests/test_wf_readiness.py services/tests/test_env_importer.py services/tests/test_mcp_mock_contract.py services/tests/test_s2_h6_pack.py -n 4 -ra` (18 test `pg_store`, gồm R-4 parity `--db` ↔ `--endpoints`).
2. **Rust codegen**: máy có `cargo-typify 0.8.0` chạy `make contracts-gen` → `contracts/generated/rust/schemas.rs`; `make contracts-check` phải exit 0 (pre-commit bước G chặn).
3. B test tay: `.venv/bin/python scripts/wf_readiness.py --workflow wf_hr_12 --md tmp/x.md` và skill `/wf-complete`.
4. Commit riêng cho spec này (tách khỏi HR-12), message `feat(tooling): wf_readiness … Refs #1583`; MR ghi `Closes #1583`.

## Ngoài phạm vi, để B biết
- Reviewer lưu ý `docs/devops-deployment/ci-factory-config-diffs/*.env.ci.add.yaml` (sửa bởi phiên khác) có host `*.frt.local` — không nằm trong phần "+" của diff hiện tại (grep = 0), nhưng P7 cần soi trước commit HR-12.
