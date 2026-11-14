# ams-sr-22-3-aegis — Execution Prompt
> Plan: docs/specs/ams-sr-22-3-aegis.html (approved by B 2026-11-14) · Stages: 3 · Deliverables: R-1…R-8 (R-9 = text only), T-1…T-6
> Issue #2077 (claimed: milestone ams-sr-22-3-aegis, status::doing). Worktree `tmp/wt-sr223`, branch
> `feat/2077-ams-sr-22-3-aegis` (from origin/ci). No commit inside a stage; no push. Commit only after B tests (P8.1).

## TASK
New W2 workflow `wf_ams_sr_22_3` (tenant `long_chau`, read-only): TADS ticket + order code → order facts
(`getOrderHistory`) → e-invoice facts (`getOrderInvoice`, new aegis server) → one deterministic conclusion →
one evidence image → hand-off to W1-02 (PL1.1, assignee from `ams_assignee_by_pl` = DungDV18, AMS approves before any write).

## CONTEXT
- aegis CI (done 2026-11-14): server `lc-rsa-order-invoice-read`, tool `getOrderInvoice(orderCode)` (path param),
  granted UC-AO-001 + UC-LC-001. Exact select: `connectors/aegis` → `git show origin/main:kong-routes/apis/lc-rsa-ecom-api/tools.yaml`
  (tool `getOrderInvoice`): keys orderCode, searchCode, shopCode, typeBill, form, symBill, numBill, invoiceDate,
  invoiceType, nature, invoiceFormType, transType, status, statusCQT, paymentMethod, currency, totalBeforVAT,
  vatAmount, totalBill, lines[], tax. No official invoice ⇒ 200 with a reduced object (no numBill). The buyer server
  is NOT used (OQ-7 = no).
- Template = INC-15.1 1.4.0 in the same W2 pack (`wf_ams_inc_15_1`): `s00a` jira read, `s00b` ticket facts + Monitor,
  aegis servers `item_actor_sso` via `for_each.actor_from` (ADR-0103), `table_evidence_image`, `rule_table_decision`,
  `table_lookup ams_w2_conclusions`, `workflow_handoff` → `wf_ams_w1_02`. Mechanics + pitfalls:
  `docs/_handoff/ams-inc-15-1-aegis{,-stage-1-done,-stage-2-done}.md`, `ams-inc-15-1-monitor-sso-done.md`.
- T-0 facts (spec AD-7, AD-8, AD-9): orderStatus 4 = Completed; completion time = `timeline` item with status 4
  `originTime` if present else "hệ thống không trả giờ hoàn tất" (never modifiedDate); `commitTime` = "giờ chốt đơn";
  `employees[].step` shown as a code. Match by the path order code (response `orderCode` may have 24 digits).
- Tests: local `/home/hungnt49/agentos/.venv/bin/python -m pytest --noconftest -o addopts=''` for offline files;
  PG = `KUBECONFIG=~/.kube/agentos-eks-dev.yaml DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <args>`
  (may be blocked by ECR permission — then record "not run" with the error). Compare failing LISTS to an
  `origin/ci` baseline worktree, never counts.

## OWNER DECISIONS (B 2026-11-14)
OQ-1 buyer kept on aegis but unused here · OQ-3 assignee DungDV18 (existing `ams_assignee_by_pl` PL1.1 TADS row,
no new row) · OQ-5 order code only · OQ-7 no buyer server · AD-3: no `numBill` ⇒ "chưa đọc được HĐ chính thức",
never "chưa cấp" · AD-4: interpret only status / invoiceFormType / nature (table data); statusCQT and invoiceType raw.

## CONSTRAINTS
G0 generic tier · G4.1 read module + callers + one example first · P1.2 no per-case code (all logic = pack data) ·
published skills never edited (new skill/version) · finished pack = draft + overlay via the generator, never
hand-edited (except packs that are already hand-maintained, e.g. W1 finished pack — follow what #2065 did) ·
P7 fixtures synthetic, order codes `99001…`, no real data · table changes bump the table version.

## STAGES (DAG)
### Stage 1 — library + mock (agent B) ∥ W1 routing (agent W)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| B library | T-1: skill `mcp_lc_rsa_order_invoice_read_get_order_invoice@1.0.0` in `library-lc` (bump pack version), mock fixture, mock Deployment, catalog row + note, library tests | `services/runtime/workforce_seed/packs/library-lc.json`, `tools/mcp_mock/fixtures/lc-rsa-order-invoice-read.json`, `infra/eks/mcp-mocks.yaml`, `docs/specs/_tools/dwf_catalog.py`, `docs/specs/_tools/dwf_server_notes.py`, `services/tests/test_lc_order_invoice_library_defs.py` (new), `services/tests/test_lc_library_defs.py`, `services/tests/test_mcp_mock_catalog.py`, `services/tests/test_mcp_conformance_checker.py` |
| W routing | T-2: `ams_use_case_keywords` + column `project` (AD-7, expression in W1-01 `s07a_project_key`), SR-22.3 keyword rows (TADS) and SR-02.1 HĐĐT rows scoped FADS, `ams_use_case_routes` SR-22.3 → `wf_ams_sr_22_3`, `ams_use_case_fields` TADS·SR-22.3 monitor_only, dispatch `allowed_targets` + `wf_ams_sr_22_3`; tests | `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` (+ its `drafts/`/`authoring/` only if the W1 pipeline requires), `services/tests/test_s1_w1_pack.py` or a new `services/tests/test_ams_2077_sr223_routing.py` |
- Exit gate: library tests + W1 tests green offline (failing list ⊆ origin/ci baseline); `scripts/pack_lint.py` no new finding; `scripts/check_pack_versions.py --base origin/ci <changed packs>` rc 0; mock fixture loads + validates.
- Handoffs: `docs/_handoff/ams-sr-22-3-aegis-stage-1-done.md` (B) and `…-stage-1w-done.md` (W)

### Stage 2 — workflow (agent C, reads both stage-1 handoffs)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| C workflow | T-3, T-4: `wf_ams_sr_22_3` 1.0.0 (workflow_tenants long_chau, mcp_servers + invoice server, `ams_w2_conclusions` SR-22.3 rows, decode table for status/invoiceFormType/nature as data), regenerate draft/finished, golden ≥ 6 cases (+ `_broken`), pack tests, regenerate integration docs | `services/runtime/workforce_seed/packs/{authoring,drafts,}/ams-w2-order-payment-investigation.json`, `docs/specs/_tools/dwf-tool-bindings.json`, `services/tests/fixtures/workflow_golden/wf_ams_sr_22_3{,_broken}.jsonl`, `services/tests/test_ams_2077_sr223_*.py` (new; W2 test files are at the 800-LOC budget), additional cases in `tools/mcp_mock/fixtures/lc-rsa-order-read.json` (add only), `docs/integrations/mcp-requirements.{html,xlsx}`, `docs/integrations/mcp-tool-contracts.html`, e2e lane list if pack_goldens enumerates workflows |
- Exit gate: golden rc 0, `_broken` rc 1; regenerate idempotent; W2 test failing list ⊆ baseline; pack_lint 0 new.
- Handoff: `docs/_handoff/ams-sr-22-3-aegis-stage-2-done.md`

### Stage 3 — deploy CI + real E2E (T-5) → senior review (G8) → security scan (G9) → B tests → commit (T-6)

## ORCHESTRATOR
re-read spec each stage · verify gates by command · FAIL ⇒ G4.3 · write handoff · launch next · update spec §Tasks + issue.
## ERROR RECOVERY
agent short ⇒ rerun the missing slice · infra down ⇒ restart, no mock · long job ⇒ background.
## FINAL EXIT
R-1…R-8 ✅ · golden + E2E on CI · review 0 P0–P1 · scan CLEAN · B confirms · commit.
