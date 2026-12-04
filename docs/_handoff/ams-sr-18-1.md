# ams-sr-18-1 — Execution Prompt
> Plan: docs/specs/ams-sr-18-1.html (approved 2026-12-02) · Issue #2652 · Stages: 3 · Deliverables: R-1..R-12 (R-11 aegis + R-13 DPIA are outside this MR)

## TASK
Rewrite `wf_ams_sr_18_1` 1.2.7 → 2.0.0 as a hand-written W5 fragment (pattern: SR-02.1-VAC for ticket reading + aegis VAC read,
SR-04.2 for W5 fragment + PL in the handoff), add the read skill for aegis `vac-customer-read.searchVaccineCustomer`, add the
SR-18.1 rows of the W1 tables. Read-only on RSA; one handoff to W1-02; no jira-confluence.

## WORKING DIR
d:\Work\agentos\tmp\wt-2652, branch feat/2652-ams-sr-18-1 (from origin/ci da88a330). Windows + PowerShell; repo scripts have CRLF,
run their python bodies directly; no local infra (G13).

## CONTEXT
- Templates: commit 63e68cb5 (SR-02.1-VAC, #2086: fragment + library-vac-sales + mock + W1 rows + tests) and 1b199afc
  (SR-04.2, #2465: W5 fragment, overlay include_workflows, drafts entry removed, finished pack via finish script).
- 5 sample tickets (VADS-34844/34855/34879/34688/34808): Jira table form `||*Shop*|58xxx|` `||*Mô tả*|…|`, title `[58xxx] …`,
  attachment chung_tu_N.jpg; LCV = `LP` + 18 digits; TCQG = 15 digits; no phone; one ticket has a 23-digit SO starting 58.
- Pack tests run locally with `python -m pytest --noconftest -o addopts='' <files>` (no DB); full suite runs on EKS later.

## OWNER DECISIONS
OQ-1..OQ-11 closed in the spec. Mismatch ⇒ reply requester (sheet Bước 8). AD-9 (autonomous): at least one customer code.

## STAGES (DAG)
### Stage 1 (parallel)
| Agent | Deliverables | FILES TO WRITE |
| A tool | R-12 skill + mock fixture + mock wiring + their tests | packs/library-vac-sales.json, tools/mcp_mock/fixtures/vac-customer-read.json, infra/eks/mcp-mocks.yaml, docs/specs/_tools/dwf_server_notes.py, docs/specs/_tools/dwf_catalog_lc_reads.py, services/tests/test_vac_customer_read_library_defs.py (new), test pins of library-vac-sales version |
| B w1 | R-2, R-6, R-7 rows + W1-01 bump + version pins + routing/required tests | packs/authoring/ams-w1-ticket-coordination.json, packs/ams-w1-ticket-coordination.json, W1 golden, services/tests/test_ams_2652_sr181_w1.py (new), test pins of W1 versions |
- Exit gate: new tests green; pack_lint W1 no new finding; check_pack_versions --base origin/ci rc 0.
- Handoff: docs/_handoff/ams-sr-18-1-stage-1-done.md

### Stage 2 — Reads stage-1-done
| C wf | R-1, R-3, R-4, R-5 | packs/authoring/fragments/wf_ams_sr_18_1.json (new), packs/authoring/ams-w5-…json, packs/drafts/ams-w5-…json, packs/ams-w5-…json, golden wf_ams_sr_18_1{,_broken}.jsonl, docs/specs/_tools/dwf-tool-bindings.json, services/tests/test_ams_2652_sr181_pack.py (new), test_s3_w5_pack.py |
- Exit gate: golden exit 0, _broken exit 1; pack_lint W5 no new finding; check_pack_versions rc 0; new tests red when the fix is reverted.

### Final stage
Spec §Tasks/§Design sync, plan xlsx/html + mcp inventory (R-9), senior review loop (G8), EKS test run vs ci baseline, secret scan, commit (Refs #2652). No push without asking.

## ORCHESTRATOR
Re-read spec each stage · verify exit gates by command · write handoffs · launch next.
## ERROR RECOVERY
Agent short ⇒ rerun the missing slice · tool unavailable ⇒ record `unverified`.
