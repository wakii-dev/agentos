# HR-16 Stage 1 · Agent A (T-1) — done, EKS gate NOT run

Tool `lc-inside-hr.getCoreEmployeesByShopChange(date)` (read, L0) added as a data-only library skill plus a synthetic mock. Spec: `docs/specs/hr-16-work-assignment-decision.html` R-1 / T-1.

## Files changed (agent A's list only)
- `docs/specs/_tools/dwf_catalog.py`: new row under server `lc-inside-hr`.
- `services/runtime/workforce_seed/packs/library-inside.json`: skill `mcp_lc_inside_hr_get_core_employees_by_shop_change@1.0.0`, inserted after the salary-change skill.
- `tools/mcp_mock/fixtures/lc-inside-hr.json`: tool entry plus a `_comment` line.
- `services/tests/test_mcp_catalog_aegis.py`: wire-set assertion extended; two new tests.
- Regenerated with the repo scripts `docs/integrations/_tools/build_mcp_tool_contracts.py` and `build_mcp_requirements.py`: `docs/integrations/mcp-tool-contracts.html`, `mcp-requirements.html`, `mcp-requirements.xlsx`.

## Skill shape
- `mcp_server=lc-inside-hr`, `tools=["getCoreEmployeesByShopChange"]`, `credential=required`, `delegation_level=L0`.
- Parameter `run_date`. One `fetch` op: `source=mcp`, `idempotency=none`, `arguments={"date": "${run_date}"}`.
- Outputs `totalEmployee` (integer) and `data` (array). `provenance.library_key = mcp:lc-inside-hr.getCoreEmployeesByShopChange`.

## Mock
- Input schema: one required `date` (`additionalProperties: false`).
- Output schema: `totalEmployee` plus `data[]` with 9 fields (`hasPracticeCertificate` boolean, the rest nullable strings).
- `fixture_by_argument = date`.
- `2026-11-06`: 9 rows over 4 shops.
  - 58008: BS trưởng 01016, plus 01025 and an Điều Dưỡng.
  - 58211: province 56, doctors 00992 and 01025 with mixed `hasPracticeCertificate`, no 01016.
  - 58220: no doctor.
  - 59999: shop code absent from the mapping.
- `2026-11-07`: `{totalEmployee: 0, data: []}`.
- `__forbidden__`: 403 as a tool error.
- Names and codes are synthetic (`NV-MOCK-08xx`).

## Verification
- `ruff check` on `dwf_catalog.py` and `test_mcp_catalog_aegis.py`: pass.
- The two doc generators ran without error. The new tool appears in `mcp-tool-contracts.html` and `mcp-requirements.html`.
- **pytest on EKS: NOT RUN, so the exit gate is unmet.**
  - Command: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_mcp_catalog_aegis.py services/tests/test_s2a_library_defs.py services/tests/test_hr_bhxh_salary_adjust_pack.py services/tests/test_hr_bhxh_increase_maternity_pack.py services/tests/test_hr_bhxh_decrease_pack.py -n 4`
  - Exit 1: `kube context eks-agentos-dev not found (KUBECONFIG=/Users/llg94th/.kube/agentos-eks-dev.yaml)`.
  - `~/.kube/agentos-eks-dev.yaml` does not exist on this machine (only `~/.kube/config` and `~/.kube/cache`).
  - Pass/fail counts: none.
  - No local PG fallback (G13).

## Next
The user or coordinator regenerates the kubeconfig (`install-all.sh` or the AWS profile `agentos-dev`) and reruns the command above.
