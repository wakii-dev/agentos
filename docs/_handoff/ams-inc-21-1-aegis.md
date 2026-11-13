# ams-inc-21-1-aegis — Execution Prompt
> Plan: docs/specs/ams-inc-21-1-aegis.html (approved by B 2026-11-13) · Stages: 5 (T-0…T-4 now; T-5+ after B tests) · Deliverables: R-1…R-12, R-15 (R-13/R-14 = T-7/T-8, later)
> Issue #2051. Worktree `tmp/wt-2051`, branch `feat/2051-ams-inc-21-1-in-boom-hotsale-fpt-shop` (from `origin/ci` 785bb086).
> No commit, no push, no deploy, no MR inside these stages (P8.1: commit only after B tests).

## TASK
`wf_ams_inc_21_1` (W2, FPTShop): ticket (runner PAT) → per SKU (≤ 10) the three aegis reads
`ict-boom-read.getBoomStatus` / `getShopStock` + `ict-pim-category-read.getProductCategories` (runner SSO token)
→ one facts row per SKU → exclusive rule table (8 conclusions + lookup_failed) → ams_w2_conclusions priority
→ ticket note + evidence image → ONE hand-over to WF-W1-02 (writes only after AMS approval). W1 routes the tickets.

## WORKING DIR
`/home/datnm11/Documents/Dev/Git-lab/frt-agent-os/agentos/tmp/wt-2051`, branch `feat/2051-ams-inc-21-1-in-boom-hotsale-fpt-shop` (cut from `ci`).

## CONTEXT
- aegis servers live on CI (MR !195 ict-boom-read, MR !197 ict-pim-category-read); contracts = their `tools.yaml`
  `response.select` (aegis repo `kong-routes/apis/ict-be-rsa-v2-service`, `.../ict-pim-product-v2-node`, read-only).
- Template = INC-08.1 in the same pack (jira-requester-read #0, for_each per code, fold → unnest → facts,
  rule_table_decision, ams_w2_conclusions + table_sort, evidence image, W1-02 hand-off) + INC-15.1 (evidence_files).
- Generator: `scripts/pack_from_template.py` internals (`build_pack`, `_flow`) on SYNTHESISED workbook rows — the
  AMS workbook is outside the repo and has no INC-21.1 row (OQ-12); finish = `services/tests/_dwf_finish_support`.
- Local loop: `../../.venv/bin/python -m pytest --noconftest -o addopts=''` + ruff; PG tests: `scripts/test-eks.sh`.

## OWNER DECISIONS (B 2026-11-13)
D-1…D-6 (spec §Context) · OQ-7 stock = onHand > 0 · OQ-9 PL ICT1 on every hand-over branch (Data, be-rsa); team /
person stay AMS data · OQ-10 no hotsale promo ⇒ reply requester (priority 7) · OQ-12 pack W2 order-payment ·
OQ-14 code first, dry-run later; W1 keyword set = the JQL words (include "không in", "chưa in", "không hiển thị",
"không hiện", "không tìm thấy", "không có thông tin", "trắng thông tin" + "boom"/"bom"; exclude "noti",
"thông báo", "sai giá", "lệch", "tràn", "xoay").

## CONSTRAINTS
G0 / P1.2: nothing use-case-specific in production code — the use-case name only in pack data, tests, fixtures ·
G4.1 read module + callers + one example first · reuse canonical paths (generator, library skills, finish) ·
published skills never edited (new definitions only) · finished pack = draft + overlay through the ONE finish path,
spliced for the new workflow only · P7: synthetic codes (shop 99901 / 99909, SKU 990001xx), no host / IP / person ·
no AI attribution · never touch `ci` / `main`.

## STAGES (DAG)
Sequential by data dependency (fixture keys → library outputs → generator steps → golden); no two stages edit one file.

### Stage 1: T-0 interpreter / resolver checks — Reads: spec
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| orchestrator | T-0 answers + file list | `docs/_handoff/ams-inc-21-1-aegis-stage-1-done.md`, this file | INC-08.1 ict stage-1 handoff |
- Exit gate: every "chưa kiểm" point answered by a run of the real interpreter (scratch probe).

### Stage 2: T-1 catalog + fixtures + mock pods — Reads: stage-1
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| orchestrator | T-1 | `tools/mcp_mock/fixtures/ict-boom-read.json` (new), `ict-pim-category-read.json` (new), `infra/eks/mcp-mocks.yaml`, `docs/specs/_tools/dwf_catalog.py`, `dwf_server_notes.py`, `services/tests/test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py` | ict-payment-read (SR-02.1) |
- Exit gate: `pytest test_mcp_mock_catalog.py test_mcp_catalog_aegis.py test_mcp_conformance_checker.py` (offline + EKS).

### Stage 3: T-2 library — Reads: stage-2
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| orchestrator | T-2 | `services/runtime/workforce_seed/packs/library-ict-sales.json` (1.3.0), `services/tests/test_ict_sales_library_defs.py`, `test_ict_sr021_library_defs.py` (pin) | SR-02.1 T-2 |
- Exit gate: `pack_lint` 0 on the library, `check_pack_versions` rc 0, library defs tests + contract trial green.

### Stage 4: T-3 bindings, draft, overlay, finished pack, W1 tables — Reads: stage-3
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| orchestrator | T-3 | `docs/specs/_tools/dwf-tool-bindings.json`, `packs/drafts/ams-w2-…json`, `packs/authoring/ams-w2-…json`, `packs/ams-w2-…json`, `packs/drafts/ams-w1-…json`, `packs/ams-w1-…json`, `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html`, `services/tests/test_s3_w2_pack.py`, `test_s3_w2_golden.py`, `test_s1_w1_pack.py`, `fixtures/workflow_golden/wf_ams_w1_01.jsonl` | INC-08.1 #0…#3, require-media handoff |
- Exit gate: `pack_lint` W2 0 finding; `check_pack_versions --base origin/ci` rc 0; other W2 workflows canonical-JSON identical to origin/ci; R-8 allow_tools test.

### Stage 5: T-4 facts, decision table, conclusions, replies, evidence, golden — Reads: stage-4
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| orchestrator | T-4 | overlay values (same files as stage 4), `fixtures/workflow_golden/wf_ams_inc_21_1{,_broken}.jsonl` (new), `services/tests/test_s3_w2_inc211.py` (new) | INC-08.1 / INC-15.1 goldens |
- Exit gate: golden rc 0 decision_strict 1.0, `_broken` rc 1, rule-removal + warehouse-rule red tests.

### Final stage (T-5+, after B tests): lane pack_goldens → deploy → real E2E → senior review (G8) → scan (G9) → commit

## ORCHESTRATOR    re-read spec each stage · verify exit gates by command · FAIL ⇒ G4.3 in that stage · write handoff · next
## ERROR RECOVERY  short result ⇒ rerun the slice · infra down ⇒ restart, no mock · long job ⇒ background
## FINAL EXIT      T-0…T-4 ✅ with command evidence · EKS pytest run on the touched tests · spec §Tasks rows updated
