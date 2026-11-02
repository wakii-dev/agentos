# ams-inc-08-1-aegis — Execution Prompt (draft 3, RSA ICT)
> Plan: docs/specs/ams-inc-08-1-aegis.html (draft 3 approved 2026-11-02, B "duyệt") · Stages: 3 + review · Issue #1718
> Draft 2 (Long Châu) was implemented then dropped: backup branch `backup/1718-lc-draft2`, its handoffs
> `ams-inc-08-1-aegis-stage-{1,2,3}-done.md` describe the LC build and are superseded by the `-ict-` handoffs below.

## TASK
Move `wf_ams_inc_08_1` (W2) from the `rsa-by-project` mock onto ONE aegis server of ICT (`ict-order-read`,
tool `getOrderByOrderCode`), tenant `fptshop`, read-only, with golden + E2E lane. Remove the LC parts of draft 2.

## WORKING DIR
`agentos/tmp/wt-1718`, branch `feat/1718-inc-08-1-aegis` (= `origin/ci` @ 2a27ea61 + uncommitted draft-2 changes).
No commit inside a stage.

## CONTEXT
- The working tree still holds draft 2 (LC). Keep the generic parts (generator `_tool_suffix` fix + test, lane
  `pack_goldens` + `workflow_golden_lane.py` + `factory_e2e.py` refactor + `e2e-local.sh` + `test_pack_golden_lane.py`,
  manifest entry → renamed library). Replace every LC piece with the ICT one (spec §Design "File dự kiến").
- Template commit for an aegis user-token server: `4b532fc7` (WF-HR-12 on `lc-inside-hr`); draft 2 itself (backup
  branch) is the closest template — same shape, different server.
- pytest needs Postgres ⇒ local gate = `--noconftest` offline tests + ruff + pack_lint + generators + wf_readiness;
  PG tests run in the GitLab pipeline (RUN_CI=true) after commit.

## BOUNDARY CONTRACT (fixture output = aegis `response.select` of the coming aegis MR)
`ict-order-read.getOrderByOrderCode(orderCode: string)` → flat object, every field nullable:
`{orderCode, orderStatus:int, orderStatusName, orderType, totalBill:number, total:number, totalCustomerDeposit:number,
totalDepositRemain:number, isCOD:string, amountCOD:number,
payments:[{paymentCode, isPayment:bool, total:number, remainingAmount:number, totalCash:number, totalVoucher:number,
totalCod:number, methods:[{name, paymentMethodId:int, amount:[number]}]}]}`.
Corrected 2026-11-02 (stage 1, GJSON multipath OMITS a missing field): every field is OPTIONAL (absent, not null).
No order ⇒ the tool returns `{}` (no `orderCode` key). Order without payment history ⇒ `payments` absent
(absent, null and [] all mean "no payment yet"). Upstream call: `GET /api/v1/order/{orderCode}?isReal=true`, default headers.
No customer / employee (`casher`, `createByName`) / bank / photo field anywhere.

## OWNER DECISIONS
- INC-08.1 = RSA ICT ⇒ tenant `fptshop` (as on `ci`); binding `INC-08.1#1/#2` → `ict-order-read`.
- OQ-6: `isReal=true`, headers default. OQ-7: ICT has a CI instance on the FCI cluster with aegis CI; the service only
  needs a standard Bearer token (no authorization) ⇒ aegis SSO check is the only identity gate.
- Stay L1 read-only (OQ-4); PL stays the AMS run input `pl` (AM-02). No user token ⇒ fail loud (no silent mock).
- Decision rule: paid only when EVERY payment has isPayment=true; partly_paid when some payment has remainingAmount>0
  and some is paid; not_paid when none paid; no order / no payments ⇒ degrade with a Vietnamese reason.

## CONSTRAINTS
G0/G4 (generic tier — aggregating `payments[]` must use an existing generic op/expression or extend one at the
generic tier, never an INC-08.1-specific branch), P1.5, P3, P7 (no internal host/IP in this repo: mocks use
`*.svc.cluster.local`), regenerate finished packs only via the generator path. No commit, no push.

## STAGES (DAG)
### Stage 1 (agentos tool layer + T-0) ‖ Stage A (aegis MR draft, other repo — no shared files)
| Agent | Deliverables | Files |
|---|---|---|
| S1 | T-0 aggregation decision; T-1 catalog/fixture/mock pod for `ict-order-read`, LC removed; T-2 `library-ict-sales.json` (1 skill `mcp_ict_order_read_get_order_by_order_code`), manifest, tests; regenerated `docs/integrations/*` | `docs/specs/_tools/dwf_catalog.py`, `dwf_server_notes.py`, `tools/mcp_mock/fixtures/ict-order-read.json` (+ delete `lc-*-read.json`), `infra/eks/mcp-mocks.yaml`, `packs/library-ict-sales.json` (+ delete `library-lc-sales.json`), `packs/sync/manifest.json`, `services/tests/test_ict_sales_library_defs.py` (+ delete LC one), `test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py`, `test_mcp_catalog_aegis.py`, `docs/integrations/*` |
| A | aegis `kong-routes/apis/ict-be-rsa-v2-service` (server `ict-order-read`), docs tables, prod-host lint | aegis repo worktree only |
- Exit gate S1: ruff · `pack_lint.py packs/library-ict-sales.json` ok · generators byte-stable on 2nd run · fixtures validate · `grep -rE 'lc-order-read|lc-payment-read|library-lc-sales'` on tracked+new files outside docs/_handoff & the spec = empty · offline tests of the touched files green.
- Handoff: `docs/_handoff/ams-inc-08-1-aegis-ict-stage-1-done.md`

### Stage 2: workflow — Reads: ict-stage-1-done
| Deliverables | Files |
|---|---|
| T-3 binding INC-08.1#1/#2 → ict-order-read; draft regenerated via generator; overlay (3 steps, tenant fptshop, degrade); finished pack | `docs/specs/_tools/dwf-tool-bindings.json`, `packs/{drafts,authoring,}/ams-w2-order-payment-investigation.json` |
| T-4 golden 5 cases (paid, not paid, partly paid, no order, no payments) + broken; tests | `services/tests/fixtures/workflow_golden/wf_ams_inc_08_1{,_broken}.jsonl`, `test_s3_w2_pack.py`, `test_s3_w2_golden.py` |
- Exit gate: pack_lint 0 · 12 other W2 workflows byte-identical (canonical JSON) vs `origin/ci` · golden runner exit 0 / broken exit 1 · offline tests green.
- Handoff: `docs/_handoff/ams-inc-08-1-aegis-ict-stage-2-done.md`

### Stage 3: E2E + docs — Reads: ict-stage-2-done
| Deliverables | Files |
|---|---|
| T-5 lane row for INC-08.1 on ict-order-read; docs sync | `scripts/e2e/fixtures/pack_goldens.json`, lane code only if needed, spec §Tasks, `docs/integrations/open-questions-hr-ams.md` |
- Exit gate: `wf_readiness.py --workflow wf_ams_inc_08_1` no `e2e_lane` gap; `bash -n`; lane tests green.
- Handoff: `docs/_handoff/ams-inc-08-1-aegis-ict-stage-3-done.md`

### Final: senior review (G8) → security scan (G9) → commit → push (asks B) → MR `Closes #1718`, RUN_CI=true

## ORCHESTRATOR
Re-read the spec each stage · verify each exit gate by command · FAIL ⇒ G4.3 in that stage · write handoff · next.
