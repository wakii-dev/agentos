# ams-sr-data-export — stage 5 (T-8 E2E, review, scan) — Phase 1

## Senior review (G8) — Kiro, strongest model, read-only, 4 passes
- Pass 1: 6 P1 (confirm detection, PII on confirm images, title rank, ask-back key, LC via aegis, rebase) → fixed.
- Pass 2: 2 P1 (refusal coverage, mail screenshot with PII) + P2/P3 → fixed.
- Pass 3: 3 P1 (negation with gap words, header text as confirm, >10k comment fail-open) + 3 P2 → fixed.
- Pass 4: **APPROVED** (0 P0/P1). Remaining P2/P3 accepted for Phase 1 (AMS card by the Monitor before anything) → #2639.
- Out-of-scope items logged: #2631 (W1-01 s08m red on ci), #2635 (gateway doc-library rule), #2636 (username as employee code),
  #2640 (install-all stops at ingress-nginx upgrade since 2026-11-17).

## Tests (EKS)
- Wide run `-k "ams or w1 or w7 or mcp_mock or library or gate_identity or mcp_gateway or golden or dev_eks or intent"`:
  86 failed / 11561 passed. Failures vs origin/ci baselines: only
  test_gov_rai_records[ams-w7-data-export] (T-9, A signs), test_s1c_route_handoff[wf_ams_sr_07_1] (= ci's [wf_ams_sr_06_1], #2631),
  test_dwf_gate_identity + test_cowork_updates_chart (red on clean ci, #2635 / pre-existing import error).
- check_pack_versions --base origin/ci: 0. pack_lint W7: RAI finding only (T-9).

## Deploy + E2E (dev EKS, real ingress https://ci-agentos.frt.vn)
- deploy-fast api worker → dev-33a9ee13d7fb, pods Running 0 restarts.
- MCP step 10d of install-all (mocks ict/lc-employee-title + gateway rev 9) applied alone: install-all aborts earlier on #2640.
- Lane pack_goldens (3 W7 rows): **0 checks ran, 3 SKIPPED** — ict-employee-title forwards the runner's own token (aegis + user);
  the CI-realm E2E persona has no company SSO identity ⇒ hub refuses (sso_required). Blocked by **#1596**. T-8 stays ❌ until a
  company-SSO persona exists or AMS runs the 3 tickets by hand with their SSO.
- Offline goldens (fake engine) 18 cases × 3 workflows: strict 1.0, _broken exit ≠ 0.

## Open before merge
- T-8 real E2E (blocked by #1596) · T-9 RAI record for W7 1.1.0 (A signs) · OQ-13 (W1-02 extension, Phase 2).
