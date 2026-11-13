# ams-inc-15-1-aegis — Execution Prompt
> Plan: docs/specs/ams-inc-15-1-aegis.html (Draft 3, approved by B 2026-11-12) · Stages: 3 · Deliverables: R-1…R-8, T-4…T-9
> Issue #2032 (claimed: milestone ams-inc-15-1-aegis, status::doing). Worktree `tmp/wt-2032`, branch
> `feat/2032-ams-inc-15-1-aegis` (from origin/ci). No commit inside a stage; no push. Commit only after B tests (P8.1).

## TASK
`wf_ams_inc_15_1` (W2) reads for real through aegis: ticket + order → order facts (cancelled? voucher line?) → each voucher
serial → customer phone (input or order) → point ledger → 2 evidence images → conclusion Bước 8 / Bước 5 PL2.2 + assignee
→ hand-off to W1-02 with the images + ticket note.

## CONTEXT
- aegis (done, CI, called for real 2026-11-12, use case UC-LC-001 + UC-AO-001):
  `lc-rsa-order-read.getOrderHistory(orderCode, shopCode?)` (adds `voucherSerials`) · `lc-rsa-order-customer-read.getOrderCustomer(orderCode)`
  → `{orderCode, custCode, custName, phone}` (MR !188) · `lc-voucher-read.getVoucherBySeriesCode(seriesCode)` → list of
  `{name, voucherType, channelCodeName, code, codeName, …, series:[{seriesCode, status, statusName, history:[{typeFunction,
  typeFunctionName, usedDate, creationTime, orderCode, shopCode, shopName, paymentCode, note}]}]}` (404 VOUCHER.PORTAL:00404
  unknown serial) · `lc-loyalty-point-read.getPointTransactionsByPhone(customerPhone, skipCount?, maxResultCount?)` →
  `{totalCount, items:[{transactionCode, description, fromSystem, transactionType, transactionCodeType, transactionSubType,
  transactionDate, transactionAmount, transactionPoint, actualPoint, actualExpiredDate, shopCode, details[]}]}`.
  Exact select strings: aegis repo `connectors/aegis/kong-routes/apis/{lc-rsa-ecom-api,lc-voucher-integration,lc-be-helpdesk-service}/tools.yaml`.
- Refund rule (OQ-2, real data): refunded ⇔ an item with `transactionCode == order_code`, `transactionType == 1`,
  `transactionSubType == 6`, `transactionPoint > 0` ("Hoàn điểm voucher hủy đơn chưa hoàn tất", LoyaltyApp).
- Real finding: a cancelled order paid partly by voucher can have `totalVoucher > 0` and NO `voucherSerials` ⇒ voucher line
  = `totalVoucher > 0 or voucherSerials`; no serial ⇒ degrade (image says so), continue to 4.4. Timeline has no "Cancel" step
  name in the sample ⇒ cancel time from the timeline step whose status is the cancelled one if present, else `modifiedDate`
  labelled "thời điểm sửa cuối".
- Template to copy: INC-08.1 in the same pack (`wf_ams_inc_08_1`, origin/ci): `s00a_jira_get_issue`
  (`mcp_jira_requester_read_jira_get_issue@1.0.1`), aegis `mcp_servers` entries (`transport: aegis`, `token_strategy: user`),
  `for_each`, `table_evidence_image@1.0.0`, `table_lookup` on `ams_w2_conclusions`, `workflow_handoff` → `wf_ams_w1_02`
  (`evidence_ref`/`evidence_filename`; W1-02 also takes `evidence_files` = list of {ref, filename}, `ticket_note`, `pl`,
  `assignee`). Mechanics: `docs/_handoff/ams-inc-08-1-aegis-ict-stage-{1,2,3}-done.md`, `…-draft5-stage-{1,2,3}-done.md`.
- Tests: local `.venv` (main checkout `/home/hungnt49/agentos/.venv`) for pack scripts / golden runner / ruff; PG pytest =
  `KUBECONFIG=~/.kube/agentos-eks-dev.yaml DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <args>`.

## OWNER DECISIONS (B 2026-11-12)
Inputs: `issue_key` + `order_code` required, `customer_phone` optional (else `getOrderCustomer`) · 2 screenshots → evidence
images built from run data (as INC-08.1) · last step = comment with the images · every branch goes through W1-02 (OQ-3) ·
image 4.5 keeps phone + customer name, no masking (OQ-4) · UC-AO-001 (OQ-5) · PL2.2 + assignee CuongVD14 on "not refunded"
(assignee is DATA in `ams_w2_conclusions`, never in a step) · `lc-fsell-read` NOT used.

## CONSTRAINTS
G0 generic tier: nothing INC-15.1-specific outside pack / golden / fixtures · G4.1 read the module + callers + one example
first · P1.2 no per-case code · R-20 published skills are never edited (new skill or new version) · finished pack =
draft + overlay, never hand-edited · P7 no internal host / real customer data in the repo (fixtures synthetic).

## STAGES (DAG)
### Stage 1 — aegis (orchestrator, done in aegis repo) ∥ library + mocks (agent B)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| orchestrator | T-4: MR !188 `lc-rsa-order-customer-read`, grants UC-AO-001 (4 servers) | aegis repo only |
| B library | T-5: 4 library skills + mock servers/fixtures + library tests | `services/runtime/workforce_seed/packs/library-{rsa,promotion,outbound-fsell}.json`, `tools/mcp_mock/fixtures/{lc-rsa-order-read,lc-rsa-order-customer-read,lc-voucher-read,lc-loyalty-point-read}.json`, `infra/eks/mcp-mocks.yaml`, `services/tests/test_wl_orders_library_defs.py` (+ catalog files the ict-order-read precedent touched) |
- Exit gate: library tests green (test-eks, `-k "library_defs"`), `pack_lint` no new finding, mock fixture loads.
- Handoff: `docs/_handoff/ams-inc-15-1-aegis-stage-1-done.md`

### Stage 2 — workflow (agent C, reads stage 1)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| C workflow | T-6, T-7: WF 15_1 steps, inputs, `ams_w2_conclusions` row, mcp_servers, regenerate, golden (7 cases), pack tests | `services/runtime/workforce_seed/packs/{authoring,drafts,}/ams-w2-order-payment-investigation.json`, `services/tests/fixtures/workflow_golden/wf_ams_inc_15_1{,_broken}.jsonl`, `services/tests/test_s3_w2_{pack,golden}.py` |
- Exit gate: golden 15_1 rc=0, `_broken` rc=1; `test_s3_w2_*` failing list ⊆ origin/ci baseline; pack regenerate idempotent.
- Handoff: `docs/_handoff/ams-inc-15-1-aegis-stage-2-done.md`

### Stage 3 — deploy CI + real E2E (T-8) → senior review (G8) → security scan (G9) → B tests → commit (T-9)

## ORCHESTRATOR
re-read spec each stage · verify gates by command · FAIL ⇒ G4.3 · write handoff · launch next · update spec §Tasks + issue.
## ERROR RECOVERY
agent short ⇒ rerun the missing slice · infra down ⇒ restart, no mock · long job ⇒ background.
## FINAL EXIT
R-1…R-8 ✅ · golden + E2E on CI · review 0 P0–P1 · scan CLEAN · B confirms · commit.
