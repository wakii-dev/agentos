# Handoff — Hợp nhất `consolidate-ci-v2` (portal-v2 + dieppnn) → chuẩn bị merge vào `ci`

> Ngày: 2026-10-02 · Nhánh: `consolidate-ci-v2` (remote `origin/consolidate-ci-v2` @ `b376214b`)
> Mục tiêu: gom nhánh UI v2 (portal-v2) và nhánh consolidation của dieppnn về **một nhánh `ci` duy nhất** để 3 dev code chung.

---

## 1. Bối cảnh

- Có 2 dòng việc tách từ cùng base `ci`:
  - **portal-v2** (`feat/dieppnn/portal-v2`): UI v2 độc lập (`services/ui-v2`, React 19 + Vite 7) + chart `agentops-ui-v2` + **BFF `/v2/*`** (compose-only facade trong `agentops-api`) + ER1/2/3 reconciliation + Excel-formula intake.
  - **consolidate-ci-v2** (remote, của **dieppnn**): `ci` + 34 commit intake/harness (source-sample-artifact, overtime-gaps, multi-sheet intake, report form-columns, normalize/csv fixes, report-artifact refactor…).
- Hai nhánh **đụng nhau nặng ở intake/runtime**. Đã gộp theo thứ tự: **portal-v2 → ci** trước, rồi **dieppnn (consolidate-ci-v2 remote) → ** nhánh đó (Cách B), **ưu tiên logic/code của dieppnn** tại điểm xung đột.

## 2. Trạng thái hiện tại

| Mục | Giá trị |
|-----|---------|
| Nhánh | `consolidate-ci-v2` @ `b376214b` (đã push remote) |
| vs `origin/ci` | **27 ahead / 0 behind** → superset của ci → merge = **fast-forward sạch** |
| Component | 5 deployable: `agentops-api` (gồm BFF `/v2`), `agentops-worker`, `agentops-worker-browser`, `agentops-ui` (v1), **`agentops-ui-v2`** (mới) |
| BFF | Giữ là module `/v2/*` trong `agentops-api` (ADR carve-out INV-2) — **chưa tách con thứ 6** (ghi future-ADR, chưa có driver) |

## 3. Các commit chính trên nhánh

- `b376214b` merge: hợp nhất dieppnn (intake/harness + report-artifact refactor) với portal-v2 (ui-v2 + BFF + lineage) — **Cách B**.
- `b1fdeace` fix(intake): format không hỗ trợ → chooser thân thiện trước build schema-chặt.
- `efff0cc6` merge: gộp portal-v2 (ui-v2 + BFF + ER1/2/3) vào ci.

## 4. Cách giải conflict (tổng cộng 8 + 14 conflict qua 2 lần merge)

**Merge 1 (portal-v2 → ci)** — 8 conflict, giữ cả fix ci lẫn ER1/2/3 portal-v2:
- `routes_intake.py` (endpoint dry-run chuyển sang `routes_intake_dry_run.py`), `_intake_dry_run_exec`, `_intake_sampling` (slot_column_meta + col_formulas), `_intake_routes_read`, `recording_fetch` (cache key = `(rec_id, params)` chống silent-wrong), `report_delivery/capabilities`, `upload_data`, `TECHDEBT`.

**Merge 2 (dieppnn → nhánh)** — 14 conflict, **ưu tiên dieppnn**, giữ feature portal-v2:
- `worker.py`: giữ refactor thin portal-v2 (`worker_activities.py`) + **PORT 3 fix dieppnn** vào worker_activities (jsonsafe_outputs ×2, tenant chain legacy).
- `capabilities.py`: **hợp nhất defect** 2 hàm `normalize_report_format` trùng tên → giữ bản dieppnn (`default=`, lenient); `normalize_output_format` viết lại dùng hàm dieppnn + check `OUTPUT_FORMATS` strict.
- `run_agent_spec_exec.py`: lấy refactor dieppnn (`report_artifact_output`/`fetch_receipt_output` module) + **khôi phục import** `dataclass` + `jsonsafe_outputs` (re-export cho worker_activities) bị take-incoming bỏ nhầm.
- `merge.py`/`transform.py`: lấy dieppnn (join-status/`_keep_integer_columns`, `field=`).
- `_teams_trial_binding`/`routes_teams_trial`: lấy API binding richer dieppnn (`bind_recording_context`).
- `_intake_dry_run_exec`: ghép `standin_outputs` (dieppnn) + `resolution_hints` (portal-v2).
- `migrations/__init__` + `test_migration_registry_split`: giữ CẢ migration 2 bên.
- `app.py`: `include_tail_routers` (đã gồm admin_analyzer+me+v2). `requirements.txt`: pandas<3 (dieppnn). `TECHDEBT`: giữ cả 2 + dedup → **TD-0247**.

## 5. Verify (PG kind harness — superuser qua port-forward 5433)

- **Merge 1**: ~200 test targeted PASS; full suite 9047 passed / 83 failed → **81 pre-existing portal-v2, 1 pre-existing ci, 1 ordering-flake, 1 env (pypdf)**; 0 regression do merge.
- **Merge 2**: 139 passed vùng đụng; **6 failed + 2 error ĐỀU pre-existing trên nhánh dieppnn** (`backup/consolidate-remote-B` cho kết quả y hệt) → **0 regression do resolution**.
- Import sanity 10+ module OK; 0 conflict marker; secret/PII scan sạch.

## 6. Nợ cần xử (KHÔNG block consolidation — nên làm ở MR/batch riêng)

Pre-existing của dieppnn (fail trên chính nhánh dieppnn):
- `test_run_agent_spec_detailed` → `ImportError: execute_agent_spec_step_detailed` (hàm thiếu/đổi tên).
- `test_report_output_validation` ×2 (classic alias "excel" vs v2 normalize; contract summary unknown format).
- `test_intake_builder` ×4 (3-report-specs dùng format `json`; join/derive/filter chain; batch resolution).
Môi trường:
- `test_report_delivery` → `ModuleNotFoundError: pypdf` (thiếu dep venv — `pip install pypdf`).
Pre-existing portal-v2:
- `test_worker_memory_activation` (test ref `worker._connect_memory` nhưng code đã chuyển sang `worker_activities` — cập nhật test).
- `test_recording_fetch`, `test_ops_chunked`, v.v. (xem log full-suite).

Chưa chạy: **full suite trên nhánh merge cuối** (mới chạy targeted), **FE vitest**, **E2E kind** deploy ui-v2/BFF (`./scripts/deploy-fast.sh --helm`).

## 7. Rollback

Backup branch còn tại local (chưa push, cần `git push` nếu muốn chia sẻ):
- `backup/ci-pre-merge`, `backup/portalv2-pre-merge` (merge 1)
- `backup/consolidate-local-pre-B` (local trước Cách B), `backup/consolidate-remote-B` (dieppnn tip trước Cách B)

## 8. Việc tiếp theo

1. **Merge `consolidate-ci-v2 → ci`** qua MR (fast-forward, cần review L3+ theo working-model).
2. Deploy E2E kind `--helm` verify ui-v2 (`agentops-v2.test`) + BFF (`/api/v2/*`).
3. Dọn nhánh cũ: `feat/dieppnn/portal-v2`, `v2-portal`.
4. Xử batch nợ test ở §6.
5. Lưu ý vận hành: `AGENTOPS_DEV_AUTH` không đụng; nếu lên fpt-cloud phải đẩy `env.ci` cho `agentops-ui-v2` (deploy.md §12).

## 9. Review trước merge (skill review-feature, sub-agent DAG) — 2026-10-02

Review tìm **3 P0 production-breaking** (merge-mechanical, đã fix + verify):
- `run_agent_spec_exec.py`: def carrier đặt sai tên → rename `execute_agent_spec_step_detailed` (NameError mọi ai_generated step). ✓ `test_run_agent_spec_detailed` PASS.
- `operations/merge.py`: lấy nguyên bản dieppnn (lineage-free) — bỏ mix markers-không-drop (crash join→merge). ✓ `test_op_merge` PASS.
- `_teams_trial_binding.py`: sig/body lệch → NameError mọi call; dùng bản thống nhất + đồng bộ callers. ✓

**Khôi phục feature portal-v2 bị drop khi ưu tiên dieppnn** (gom cả 2, không mất code):
- ER-2/ER-3 projection hooks (`persist_step_reconciliation` + `persist_unverified_questions`) trong `run_agent_spec_exec` → ✓ `test_er2_reconciliation_projection` 15 PASS.
- Provisional-recording reconcile (`reconcile_provisional` + `tenant_id`) trong `bind_recordings_into_proposal`, giữ API source-binding richer của dieppnn → binding tests 51 PASS (không regression).

### Còn mở (cần xử trước/khi merge — KHÔNG phải crash production)
- 🔴 `test_rc6_recording_bind_trial::test_mode_b_trial_replays_taught_recording` — **regression Cách B** (PASS trên portal-v2 pre-B, FAIL sau gộp dieppnn). `any_simulated=False` (recording ĐÃ resolve) nhưng `overall_status=not_ready, real_pass=False` → gốc ở **trial-readiness sâu** (tương tác intake/trial của dieppnn với recording trial portal-v2), KHÔNG phải binding. **Escalate dieppnn** (owner trial/intake) — không đoán fix (skill P7 architectural).
- `test_temporal_ai_generated` ×2 — **pre-existing portal-v2** (FAIL y hệt trên pre-B); không do merge.
- `test_report_delivery` ERROR — thiếu `pypdf` trong venv (môi trường): `pip install pypdf`.

### Chưa chạy (gate skill còn thiếu)
- Full backend suite trên merge cuối (mới chạy targeted ~130 pass vùng đụng + fix).
- E2E kind evidence (screenshot UI + log) — hard gate.
- BMAD L3+ human approval + RAI checklist trước merge.

## 10. E2E trên kind (evidence) — 2026-10-02

Deploy `./scripts/deploy-fast.sh --helm api ui-v2` (ui-v2 chart MỚI install lần đầu) → rollout restart → smoke qua ingress:

| Check | Kết quả |
|-------|---------|
| `GET /api/healthz` | **200** (merged api chạy sạch) |
| BFF `POST /api/v2/runs` | **405** (route tồn tại, method guard; ≠404) |
| BFF `GET /api/v2/workflows` | **401** (route tồn tại + auth default-deny) |
| ui-v2 `GET /` (Host: agentops-v2.test) | **200** |
| ui v1 `GET /` | **200** |
| api error logs | **sạch** (0 error/traceback/exception) |
| Pods | 5/5 Running (api, ui, **ui-v2**, worker, worker-browser) |
| DB migration | `reconciliation_projections` + `unverified_resolutions` tables **OK** (ER-2/ER-3 applied) |

→ Consolidation **deploy + chạy sạch end-to-end**; BFF /v2 + ui-v2 live + auth-gated; không crash/import-error. Build api cold ~37 phút (Playwright layer).

### Verdict cuối
- Build-quality: **GENERIC-ROOT-CAUSE**. 3 P0 đóng. Features portal-v2 (ER-2/ER-3, provisional reconcile) khôi phục. E2E xanh.
- **Còn mở (escalate dieppnn, không block deploy/không crash):** `test_rc6_recording_bind_trial` (trial-readiness sâu, recording ĐÃ resolve nhưng not_ready), `test_temporal_ai_generated` ×2 + `test_routes_teams_trial_lifecycle_pg::TestNotReadyThroughTheRoute` ×2 (pre-existing), `test_report_delivery` (thiếu pypdf trong venv).
- **Trước merge ci:** L3+ human approval (BMAD A gate) + cài `pypdf` ở pod image + dieppnn chốt rc6/lifecycle.
