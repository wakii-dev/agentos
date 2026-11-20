# ams-log-trace-multi-chain — final state before commit (2026-11-13)

Stages: 1 (1a engine, 1b plan_time_slices, 1c mocks) · 2a binding-aware readers + mock selectors ·
2b workflow 2.0.0 · K1 aegis #185 · K2 docs · senior review Pass 1 (spec §Reviewer Log).

## Verified (ran)
- Pure tests (--noconftest): 7 ams_log_trace files 230 ✓ (golden 26 ✓, decision/evidence 1.0 → 1.0);
  mcp_bound_target 22, mcp_bound_readers 12, plan_time_slices 29, mcp_mock_selectors 11, mcp_mock_catalog 297,
  ict_log_library_defs 26, s3_w2_sr021 21, op_family 5, mcp_tool_contracts_doc 4.
- PG pytest on EKS (scripts/test-eks.sh, subset -k mcp|log_trace|pack|credential|…): 4860 passed. Reds vs the
  merge-base baseline: none caused by the branch (the 3 that showed up — completeness, s2b version pin,
  contract doc — were fixed; the remaining extra reds are proved red on clean ci, see below).
- Deploy on eks-agentos-dev: 6 Log Center mocks + api + worker rolled out (dev-<sha>-dirty tags), /api/healthz 200
  via ingress, worker connected to Temporal, new modules import in the pod.
- aegis #185: unittest OK, build.py lint OK, build ci OK; 16/16 log tools carry allow_partial_search_results=false.
- Live ES 7.17.7 (ICT CI, viewer): allow_partial=false + timeout ⇒ HTTP 500; default ⇒ 200 + timed_out:true (#1908).
- Secret/PII scan both branches: CLEAN (pattern + semantic on added lines).

## Not run (blocked) — Chưa kiểm
- E2E through the ingress (lanes pack_goldens / mcp_credentials): blocked by permission on (a) materialising the BFF
  OIDC client file from the cluster Secret and (b) `seed_worker_pack.py` in the api pod. The user can run them
  (commands in the session); until then R-7/R-9 E2E evidence is missing.
- R-9 comparison on ≥5 saved CI runs, R-10 (LC keys, OQ-2), T-13 measurements.

## After deploy (ops)
- ICT credential_system changed log-center → log-center-ict and usage ids changed ⇒ the CI admin re-binds the ICT
  Log Center key on /my-connections.

## Follow-up issues
#2038 per-tenant MCP servers · #2039 op params from table cells · #2040 cursor loop · #2041 max_calls ·
#2042 5000-element expression ceiling · #2043 slice on writes+failed · #2044 order_created_at time zone ·
aegis #185 (deliver after AgentOS, AD-9).
