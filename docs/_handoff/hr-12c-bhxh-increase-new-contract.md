# hr-12c-bhxh-increase-new-contract — Execution Prompt
> Plan: docs/specs/hr-12c-bhxh-increase-new-contract.html (approved 2026-11-03, B "OK hết") · Stages: 3 · Deliverables: T-1…T-4 (T-5 commit, T-6 CI do người có quyền)

## TASK
WF-HR-12c "Tăng BHXH do ký HĐLĐ lần đầu" (#1784, Jira AIN-1486): fragment `wf_hr_bhxh_increase_new_contract`
trong pack `hr-h6-social-insurance` (worker `wk_hr_h6`), nguồn aegis `lc-inside-hr.getFirstContractEmployees`.

## WORKING DIR
`tmp/wt-1784`, nhánh `feat/1784-hr-12c-bhxh-increase-new-contract` (đã fast-forward lên `origin/ci` 5268a364, có #1775).

## CONTEXT
- 12a/12b là mẫu: `packs/authoring/fragments/wf_hr_bhxh_decrease{,_maternity}.json`, test `services/tests/test_hr_bhxh_decrease{,_maternity}_pack.py`.
- Tool aegis có ở aegis `17f0dbd` (nhánh `feat/lc-inside-hr-first-contract`, CHƯA merge). Không merge/deploy aegis.
- Máy này KHÔNG có đường vào EKS (không có `~/.kube/agentos-eks-dev.yaml`, không có `aws`; main xác nhận 2026-11-03).
  Test chạy offline: `.venv/bin/python -m pytest --noconftest -o addopts='' <file>` (fake engine, không PG).
  KHÔNG dùng context `kind-agentos`, không PG/docker local (G13).

## OWNER DECISIONS (spec §Open Questions, "Đã chốt 2026-11-03")
OQ-2 cờ 2 nơi = `dualInsuranceFlag` (null ⇒ TM + lý do) · OQ-4 TM ⇒ 32/1; X, AD ô ngày dd/mm/yyyy; Y chữ MM/yyyy ·
OQ-5 AC = số thứ tự (`so_qd`, `template_report_fill@1.2.0` + `column_map.row_number`) · OQ-6 KCB theo wardCode, thiếu ⇒ lỗi ·
OQ-7 BN "Ghi chú lỗi" · OQ-8 `permanentWard` dùng thẳng · OQ-9 chưa có sổ ⇒ AG = 1, không lỗi · OQ-11 sheet "Tăng BHXH",
mẫu chuẩn `~/Downloads/hr12c-d02lt-increase-template.xlsx` + marker dòng 7 · OQ-12 X = AD = `contractSignDate` ·
OQ-13 mã tỉnh KCB pad "01" · OQ-14 "báo tăng BHXH" ⇒ 12c; bỏ câu chiều tăng khỏi `wf_hr_12` · OQ-15 fragment trong `wk_hr_h6` ·
OQ-16 AP–AS trống ⇒ lỗi · OQ-17 giống 12a (R-21 v2.3): wardCode cho mọi NV · OQ-18 AE theo cờ, bỏ `socialInsuranceRate` ·
OQ-19 CCCD/SĐT chỉ kiểm trống.

## CONSTRAINTS
G0, G4 (đọc trước khi viết, canonical path), P1.2 (không hardcode per-case), P2.3 (size budget: test ≤ 800 LOC), P8.1.
KHÔNG commit / push. KHÔNG sửa `tmp/wt-1785` (12d). Mock / golden / mẫu chỉ dữ liệu giả (`NV-MOCK-04xx`, "Mock HĐ", `*-MOCK-*`),
KHÔNG chép sample thật user dán. `template_report_fill@1.1.0` giữ nguyên; 12a/12b không đổi version; test 12a/12b phải xanh.

## STAGES (DAG)
### Stage 1: tool + thư viện (song song, không chung file)
| Agent | Deliverables | FILES TO WRITE | Mẫu |
|---|---|---|---|
| S1-A | T-1 tool vào AgentOS | `tools/mcp_mock/fixtures/lc-inside-hr.json`, `services/runtime/workforce_seed/packs/library-inside.json`, `docs/specs/_tools/dwf_catalog.py`, `services/tests/test_mcp_catalog_aegis.py`, `docs/integrations/*` (sinh lại) | `getMaternityLeaveEmployees` (commit 3e73c477) |
| S1-B | `template_report_fill@1.2.0` | `services/runtime/workforce_seed/packs/library-report.json`, `services/tests/test_s2a_library_defs.py` | `template_report_fill@1.1.0` so với 1.0.0 |
| orchestrator | mẫu đánh dấu | `services/tests/fixtures/workflow_golden/files/d02lt-increase-marked-template.xlsx` | `d02lt-decrease-marked-template.xlsx` |
- Exit gate: `pytest --noconftest -o addopts='' services/tests/test_mcp_catalog_aegis.py services/tests/test_s2a_library_defs.py services/tests/test_hr_bhxh_decrease_pack.py services/tests/test_hr_bhxh_decrease_maternity_pack.py` xanh (hoặc chỉ còn đỏ có sẵn trên origin/ci, chứng minh bằng baseline).
- Handoff: `docs/_handoff/hr-12c-bhxh-increase-new-contract-stage-1-done.md`

### Stage 2: fragment + pack + golden + test (đọc stage-1-done)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| orchestrator | T-2, T-3 | `packs/authoring/fragments/wf_hr_bhxh_increase_new_contract.json` (mới), `fragments/wf_hr_bhxh_decrease{,_maternity}.json` (chỉ khối `mcp_servers`), `packs/authoring/hr-h6-social-insurance.json`, `packs/hr-h6-social-insurance.json` (finish), golden `wf_hr_bhxh_increase_new_contract{,_broken}.jsonl`, `services/tests/test_hr_bhxh_increase_pack.py` (mới), test có sẵn nhắc bộ workflow / version của H6 |
- Exit gate: finish 2 lần không diff; `scripts/pack_lint.py` (chỉ `[rai]` đỏ có chủ đích); pytest offline các test hr_bhxh / s2_h6 / s1d_finish / mcp_catalog xanh.
- Handoff: `…-stage-2-done.md`

### Stage 3: docs + RAI + review + scan
T-4 RAI `docs/governance/rai/hr-h6-social-insurance.json` (bản nháp 1.2.0, CHƯA ký), user guide VI/EN, spec §Tasks, GitLab #1784 note;
senior review (G8) → `scripts/secret-scan.sh` trên diff + file mới → dừng ở trạng thái sẵn sàng commit.

### Còn lại cho người có quyền EKS (scope "chưa E2E", G1.6)
```bash
DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests -n 8 -ra \
  -k "hr_bhxh or s2_h6 or s2c_tenant_scope or s1d_finish or pack_sync or mcp_catalog or s2a_library or intent_router_golden or wf_readiness"
#   + cùng lệnh trên một worktree origin/ci để so DANH SÁCH đỏ
./scripts/deploy-fast.sh api worker            # pack + library + mock fixture
kubectl --context eks-agentos-dev rollout restart deployment/mcp-mock -n agentos   # fixture mới (kiểm tên deployment trước)
.venv/bin/python -m services.runtime.ai.eval.workflow_golden_run \
  --golden services/tests/fixtures/workflow_golden/wf_hr_bhxh_increase_new_contract.jsonl \
  --out tmp/golden-12c --tenant long_chau --kube-context eks-agentos-dev
bash scripts/e2e-local.sh --quick
```
Chạy thật với Inside: chờ aegis merge `17f0dbd` + deploy aegis CI (ngoài phạm vi agent này).

## ORCHESTRATOR
re-read spec mỗi stage · verify exit gate bằng lệnh · FAIL ⇒ G4.3 · ghi handoff · launch stage kế.

## ERROR RECOVERY
agent trả thiếu ⇒ chạy lại đúng phần thiếu · không có EKS ⇒ ghi rõ, không mock thay E2E.

## FINAL EXIT
T-1…T-4 ✅ trừ E2E (❌ chưa chạy, thiếu quyền EKS) · review 0 P0–P1 · scan CLEAN · sẵn sàng commit (không commit).
