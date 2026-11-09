# HR-16 · Báo cáo tổng hợp cho đội GPP (#1949) — code done, E2E CI not run

Spec: `docs/specs/hr-16-work-assignment-decision.html` R-21, AD-14, T-14. Aegis branch `feat/lc-inside-hr-shop-change-region`.

## Contract
- Inside `get-list-core-employees-by-shop-change` gains `hasChange` (boolean, per employee) and `regionName` (string, nullable). Checked 2026-11-09 by a direct call to the CI Inside service and swagger 6.0.1; not yet through the aegis route.
- `wf_hr_16` 1.1.0 adds `s15a_report_cols` → `s15b_report_select` → `s15_report`. One `Report_QDPC.xlsx` per run with rows; columns as in the HR template.

## Files
Pack, mock fixture, catalog, regenerated `docs/integrations/mcp-*`, goldens, `factory_scenario.json`, tests, spec. The regenerated MCP docs also carry drift from earlier AMS/Jira merges.

## Not run
- E2E on CI: needs a deploy. Check that both the .docx files and `Report_QDPC.xlsx` list on the run result screen.
- pytest PG on EKS: no `eks-agentos-dev` kubeconfig on this machine (#1933).
- Daily schedule: Q-09 in #1933 still open, so HR runs it by hand until then.

## Rollout condition (review P2)
`s15a_report_cols` fails loud when the source lacks `hasChange` or `regionName`, and that stops the QĐPC files too.
- dev EKS: rerun `install-all.sh` so the mock has both fields; `deploy-fast.sh` does not rebuild the mock.
- Any other environment: confirm Inside returns both fields before loading pack 1.1.0.

## Review
Pass 1 (2026-11-09): 0 P0–P1, 1 P2, 5 P3. Patched: test comment, row order and column sources pinned, spec step table and Verification, internal host removed from this file. Left for E2E: artifact listing on the result screen.
