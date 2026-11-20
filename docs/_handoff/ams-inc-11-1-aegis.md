# ams-inc-11-1-aegis — Execution Prompt
> Plan: docs/specs/ams-inc-11-1-aegis.html (bản nháp 5, B chốt 2026-11-14) · Issue #2091 · Stages: 4 · Deliverables: T-1…T-6

## TASK
INC-11.1 (W2) 2.0.0: đối soát đợt thanh toán từng phần đơn tiêm chủng (Pay_Core.0090x) qua aegis
`vac-order-read` + `lc-payment-read`, gọi bằng phiên SSO của Monitor (ADR-0103), chỉ đọc, không LLM.

## WORKING DIR
`agentos/tmp/wt-ams-inc-11-1`, nhánh `feat/ams-inc-11-1-aegis` (rebase local lên `origin/ci` c9360f0c).
Python: `/home/datnm11/Documents/Dev/Git-lab/frt-agent-os/agentos/.venv/bin` (worktree không có .venv;
hook pre-commit cần `python` trên PATH).

## CONTEXT
- Khuôn: INC-08.1 lên aegis (commit `da77758c7`, 39 file) + INC-15.1 1.4.x Monitor SSO (#2065) + INC-21.1 (#2074).
- Pack W2 sinh từ draft + overlay `packs/authoring/ams-w2-order-payment-investigation.json` qua
  `scripts/pack_from_template.py`/`_pack_from_template_finish.finish()`; không sửa tay pack đã finish.
- Test local (không PG): `python -m pytest --noconftest -q -p no:cacheprovider -o addopts='' <tests>`;
  test PG chạy ở chốt chặn trước MR (`scripts/test-eks.sh`). Red có sẵn trên ci: xem
  `docs/_handoff/ams-inc-08-1-require-media-done.md` mục test đỏ.

## OWNER DECISIONS
- B chốt bản nháp 5 (14/11): AD-1…AD-13. OQ-1…OQ-4, OQ-11, OQ-16, OQ-18, OQ-19 mở; dùng giá trị "Tạm" ghi trong spec.
- Pod mock `lc-payment-read` là issue riêng #2092 (nhánh `fix/2092-lc-payment-read-mock-pod`), merge trước lane INC-11.1.

## CONSTRAINTS
G0, G4 (file list = spec §Design "File dự kiến"), P1.2 (không hardcode theo use case trong code production),
P7 (không host nội bộ trong repo). Không commit trong stage, không push. ROOT: một nguồn cho mỗi sự thật.

## STAGES (DAG)
### Stage 1 — song song
| Agent | Deliverables | FILES TO WRITE | Khuôn |
|---|---|---|---|
| S1-A | T-1 + T-2 | `docs/specs/_tools/dwf_catalog.py`, `docs/specs/_tools/dwf_server_notes.py`, `tools/mcp_mock/fixtures/vac-order-read.json`, `infra/eks/mcp-mocks.yaml` (pod vac-order-read), `services/runtime/workforce_seed/packs/library-vac-sales.json`, `services/runtime/workforce_seed/packs/sync/manifest.json`, `services/tests/test_vac_sales_library_defs.py`, `services/tests/test_mcp_mock_catalog.py`, `services/tests/test_mcp_catalog_aegis.py`, `services/tests/test_mcp_conformance_checker.py` | ict-order-read, library-ict-sales |
| S1-B (#2092, worktree `tmp/wt-2092`) | pod mcp-mock-lc-payment-read + kiểm base_url ↔ Service | `infra/eks/mcp-mocks.yaml`, 1 test mới | pod ict-order-read |
- Exit gate: ruff sạch; pytest các test trên xanh (trừ red có sẵn, liệt kê); `python scripts/pack_lint.py` không lỗi mới.
- Handoff: `docs/_handoff/ams-inc-11-1-aegis-stage-1-done.md`.

### Stage 2 — T-3 + T-6 (một agent, tuần tự vì cùng sinh pack)
Binding INC-11.1#0…#3, overlay INC-11.1 2.0.0 (AD-7…AD-13), W1 dòng `ams_use_case_fields`, sinh lại W2 + W1.
- Exit gate: `pack_lint` 0 finding; `check_pack_versions.py --base origin/ci` xanh; `test_s3_w2_pack.py` (trừ red có sẵn); các workflow W2 khác không đổi byte.

### Stage 3 — T-4 golden + test
- Exit gate: golden INC-11.1 exit 0, `_broken` exit 1; test đỏ khi gỡ guard `go`, `actor_from`, đổi ">" thành "≥".

### Stage 4 — tài liệu sinh lại, rà code (G8), scan (G9); chốt chặn EKS (test-eks) trước MR; T-5 sau merge #2092.

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage bằng sub-agent · kiểm exit gate bằng lệnh · lỗi ⇒ G4.3 · viết handoff · chạy stage sau.
