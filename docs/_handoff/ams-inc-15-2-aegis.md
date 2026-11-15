# ams-inc-15-2-aegis — Execution Prompt
> Plan: docs/specs/ams-inc-15-2-aegis.html (Draft 2, approved by B 2026-11-14) · Stages: 3 · Deliverables: R-1…R-10, T-1…T-8
> Issue #2055 (claimed: milestone ams-inc-15-2-aegis, status::doing). Worktree `tmp/wt-2055`, branch
> `feat/2055-ams-inc-15-2-aegis` (from origin/ci). No commit inside a stage; no push. Commit only after B tests (P8.1).

## TASK
`wf_ams_inc_15_2` (W2) reads for real through aegis and concludes from the order's loyalty-exchange record in voucher-core
(still active ⇒ points booked ⇒ Bước 5 PL2.2; all cancelled ⇒ Bước 8), on the INC-15.1 1.4.2 frame (Monitor SSO, evidence
images, hand-off W1-02). Needs one new read-only aegis tool `lc-loyalty-exchange-read.getLoyaltyExchangesByOrderCode`.

## CONTEXT
- Real CI facts (spec §Context): RSA `getOrderHistory` returns `totalVoucher 0`, `voucherSerials []` for orders paid with a
  loyalty voucher; `getVoucherBySeriesCode` answers `Unused` + only `Created` for both booked and refunded; the ledger has no
  booking line. voucher-core `POST /api/loyalty/history-exchange` with `OrderCode` returns the exchange record
  (`items[{seriesCode,status,statusName,creationTime,voucherName,itemVoucherCode,orderCode,point,discountType,fromDate,toDate,
  price,paymentCode,usedDate,isDeleted}]`); after `loyalty/cancel` the record disappears under `IsDeleted:false`.
- Samples (CI test data): booked `…204044` (serial `LCP_MDJ…`), refunded
  `…640921` (serial `LCP_1X9…`). Mock fixtures stay SYNTHETIC (P7).
- Frame to copy: INC-15.1 1.4.2 in the same pack + `docs/_handoff/ams-inc-15-1-aegis-stage-{1,2}-done.md`,
  `ams-inc-15-1-aegis-draft4-stage-{1,2}-done.md`, `ams-inc-15-1-aegis-fix-{2047,2057}-done.md`, `ams-inc-15-1-monitor-sso-done.md`.
- Tests: `.venv` of the main checkout (`/home/hungnt49/agentos/.venv`) for pack scripts / golden runner / ruff; PG pytest =
  `KUBECONFIG=~/.kube/agentos-eks-dev.yaml DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <args>`.

## OWNER DECISIONS (B 2026-11-14, spec approved with defaults)
OQ-1 "bị book" = exchange record of a cancelled order not cancelled (status 2/5, isDeleted false) · OQ-2 PL2.2, TADS,
assignee empty · OQ-3 ledger kept as secondary evidence, never decides · OQ-4 any active record ⇒ Bước 5 · OQ-5 E2E on the CI
order above with Monitor hongvtx · OQ-6 server name `lc-loyalty-exchange-read`. CI anomalies are test data: never report them.

## CONSTRAINTS
G0 generic tier, nothing INC-15.2-specific outside pack / golden / fixtures · G4.1 read module + callers + one example first ·
published skills never edited (new skill/version) · finished pack = draft + overlay via the generator, never hand-edited ·
P7 no internal host / real customer data in AgentOS repo · aegis repo: no real data in yaml (format only).

## STAGES (DAG)
### Stage 1 (parallel, no shared files)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| A aegis | T-1 | aegis worktree only: `kong-routes/apis/lc-voucher-core/{api,openapi,tools}.yaml`, `kong-routes/README.md` |
| B library | T-3 | `packs/library-lc.json`, `tools/mcp_mock/fixtures/lc-loyalty-exchange-read.json`, `infra/eks/mcp-mocks.yaml`, `services/tests/test_lc_order_voucher_points_library_defs.py` (+ catalog/seed files the lc-voucher-read precedent touched — listed in handoff) |
| D W1 | T-5 | `packs/ams-w1-ticket-coordination.json`, `services/tests/test_s1_w1_pack.py` |
- Exit gates: A `build.py lint` + `mcp_tool_test.py` + `mr_lint.py` green, `select_check` 0 leak; B library test green + mock loads; D W1 pack tests green, `check_pack_versions` rc 0 on W1.
- Handoffs: `docs/_handoff/ams-inc-15-2-aegis-stage-1-{aegis,library,w1}-done.md`

### Stage 2 — workflow (agent C, reads stage 1)
| C workflow | T-4, T-6 | `docs/specs/_tools/dwf-tool-bindings.json`, `packs/{drafts,authoring,}/ams-w2-order-payment-investigation.json`, golden `wf_ams_inc_15_2{,_broken}.jsonl`, `services/tests/test_ams_2055_inc152_aegis.py` (new), `services/tests/test_s3_w2_pack.py`, `docs/integrations/{mcp-requirements.html,mcp-requirements.xlsx,mcp-tool-contracts.html,open-questions-hr-ams.md}` |
- Exit gate: golden 15_2 rc 0, broken rc 1; golden 15_1 still 14/14; `pack_lint` W2 0 new; `check_pack_versions` rc 0; W2 test failing list ⊆ origin/ci baseline.
- Handoff: `docs/_handoff/ams-inc-15-2-aegis-stage-2-done.md`

### Stage 3 — aegis MR push (ask B) → B merges → T-2 Nacos/grant/real call → senior review (G8) → scan (G9) → B tests → commit; T-8 E2E after merge.

## ORCHESTRATOR
re-read spec each stage · verify gates by command · FAIL ⇒ G4.3 · write handoff · update spec §Tasks + issue.
## FINAL EXIT
R-1…R-10 ✅ · golden + real call · review 0 P0–P1 · scan CLEAN · B confirms · commit.
