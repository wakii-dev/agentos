# hr-07a-econtract-import-prep — v11.2 execution prompt (sheet HĐ BU V2, arrow conversion, 500 cap)

> Spec: `docs/specs/hr-07a-econtract-import-prep.html` v11 / v11.1 / v11.2 (B approved 2026-11-12): §Design "v11.2 — Sheet HĐ theo file BU V2", AD-28, AD-29, AD-30, Autonomous decisions (OQ-B20 = A, OQ-B21 = rename, OQ-T23 = do), Tasks T-11, "Kiểm dòng".
> Previous: `…-stage-{1..4}-done.md`, `…-v10.md`, `…-stage-5-ci.md`. Ledger: `.superpowers/sdd/hr-07a-econtract-import-prep/progress.md`. AD-27 report (file map + commands): `.superpowers/sdd/hr-07a-econtract-import-prep/task-v10-C1-report.md`.

## TASK
Make wf_hr_07a read BU's real mapping file `Script AI_HĐLĐ_V2.xlsx` (sheet HĐ, 7 columns, arrow "->" conversion current → new), cap a batch at 500 people, and check the HR current code against Inside `currentContract` — generic ops only, no per-case code.

## WORKING DIR
AgentOS `/Users/macbook/orca/workspaces/agentos/HR-07`, branch `fix/1997-hr-07a-lc-hr-profile` (MR !445, open). aegis `/Users/macbook/Documents/Workspace/AI/aegis`, branch `feat/lc-inside-hr-profiles-by-codes` (MR !165, head a6e7a1f). No commit in a stage; no push.

## CONTEXT
- Sheet HĐ (BU V2, no personal data): A `Mã loại Hợp đồng hiện tại`, B `Ký hiệu Hợp đồng hiện tại`, C `Tên Hợp đồng hiện tại`, D `Tên Hợp đồng Econtract`, E `->` (no header), F `Tên Hợp đồng mới (Econtract)`, G `Ký hiệu Hợp đồng mới`, H `Mã loại Hợp đồng mới`; K–L forecast (ignore). Rows: 0018/THV→0005/PR4, 0004/THV→0005, 0024/PR3→0006/PR6, 0005/PR4→0006, 0006/PR6→0008/PR2, 0007/PR5→0008, 0008/PR2 (no arrow) ×2 (second "(kèm Phụ lục bổ nhiệm)"), 0012/HDDV, 0014/KHO, 0017/KDV (no arrow).
- HR code rule: Mã mẫu = HDTV ⇒ code is the probation contract to sign (0018/0004), no conversion, ký hiệu = B of that row. Otherwise code = CURRENT contract ⇒ new code H, ký hiệu G, Loai_HD F of the arrow row; no arrow ⇒ E-TEMPLATE "Loại HĐ hiện tại <mã> không có HĐ chuyển tiếp trong sheet HĐ".
- Fixed in fragment, keyed by code-to-sign: 0018/0004 HDTV, theo chức danh, chặn Không, "HĐTV" · 0005 HD12T, 12, Có, "HĐ12TH" · 0006 HD24T, 24, Có, "HĐ24TH" · 0008 HD24T + HD24T_PLBN, không thời hạn, Không, "HĐKXĐTH".
- Inside CI (probe, counts only): 500 codes one call ⇒ 200 OK ~0.9 s; 1000 ⇒ 414. `currentContract` is a 4-digit code string (78/78 profiles).
- Tests: `.venv/bin/python -m pytest --noconftest -o addopts='' <files> -q -p no:cacheprovider`. Pre-existing reds on ci (do not chase): `test_s1d_finish` ×4, `test_mcp_requirements_doc::test_no_deferred_tool_is_asked_for`, `test_hr_bhxh_increase_pack::test_an_unknown_plan_leaves_rate_and_group_empty[ON]`, `test_library_packs_trial_green[library-atlassian-aegis:mcp_confluence_confluence_find_user@1.0.0]`.

## B DECISIONS (must be reflected)
OQ-B20 = A (fixed table in fragment) · OQ-B21 = HR column header "Mã loại HĐ mới" → "Mã loại HĐ" · OQ-T23 = add `currentContract` (aegis select + AgentOS contract 17 → 18 fields); renewal row with HR code ≠ Inside ⇒ E-FILE quoting both; Inside blank ⇒ warning (s07w), row kept; HDTV rows not compared · AD-30 max 500 · AD-29 versions stay wf_hr_07a 1.1.0 / hr-h5 1.2.0 / library-inside 1.3.0 (unreleased); skill `mcp_lc_hr_profile_get_employee_profiles_by_codes@1.0.0` changed in place (never shipped).

## CONSTRAINTS
Rules §0 (generic tier), §3 (no per-case), §4, §6 (size budgets, `csv_io`), §13 (read module + callers + one example before writing; no invented symbols; canonical paths: `table_group_summary@1.0.1`, `table_lookup@1.0.0`, `column_derive@1.1.0`, `row_rule_check@1.2.0`); synthetic data only (R-17) — never copy a value from `/tmp/hr07a-inside-*.json`, the probe output, or the BU workbook's Chức danh / sample rows. Sheet HĐ codes/symbols/contract names are business data (no PII) and may be copied; drop columns K–L (internal host).

## STAGES (DAG)
### Stage 1 (parallel; disjoint repos/files)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| S1-A aegis | `currentContract` back in `response.select` of `getEmployeeProfilesByCodes`; description + arg "tối đa 500"; openapi; repo tests | aegis `kong-routes/apis/lc-inside-hr/tools.yaml`, `kong-routes/apis/lc-inside-hr/openapi.yaml`, aegis tests that pin the field list / limit |
| S1-B contract | 18-field contract + 500 cap: mock fixture, library skill (in place), catalog, contract test, mock tests, MCP docs regen | `tools/mcp_mock/fixtures/lc-hr-profile.json`, `services/runtime/workforce_seed/packs/library-inside.json`, `docs/specs/_tools/dwf_catalog.py`, `services/tests/test_lc_hr_profile_contract.py`, `docs/integrations/mcp-requirements.{html,xlsx}`, `docs/integrations/mcp-tool-contracts.html` (+ mock tests only if they pin 17 fields / 200) |
- Exit gate: S1-A aegis `python3 scripts/build.py lint` + its test suites green; S1-B `test_lc_hr_profile_contract.py test_mcp_mock_contract.py test_mcp_catalog_aegis.py test_mcp_tool_contracts_doc.py test_mcp_requirements_doc.py test_mcp_mock_catalog.py` = baseline reds only; docs regenerated twice identical.
- Handoff: `docs/_handoff/hr-07a-econtract-import-prep-v11-stage-1-done.md`.

### Stage 2 (reads stage 1)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| S2 workflow | Fragment per v11.2 (s01 header + max_rows 500; s04h 7 columns; s04k / s04m `table_group_summary`; s05c / s05d joins; s06 conversion + fixed table + currentContract check; s07 / s07w checks; s10 Loai_HD; data_purpose 18 fields); fixtures (builder `tmp/hr07a-fixtures/build.py`, gitignored); golden + broken; pack tests (+ red-when-removed per new check); regenerate pack; Playwright / Cowork script only where they hardcode header or counts; drop naming-map keep for "Template chuẩn sẽ tạo trên Agent (flow 0)" if unused | `packs/authoring/fragments/wf_hr_07a.json`, `packs/hr-h5-labor-contract-review.json` (generated), `services/tests/fixtures/workflow_golden/files/hr07a-*.xlsx`, `wf_hr_07a{,_broken}.jsonl`, `services/tests/test_hr_07a_econtract_import_pack{,_golden}.py`, `services/tests/test_s3_h5_pack.py`, `contracts/naming-map.json`, `services/ui-v2/e2e/hr-07a-econtract-import.spec.ts`, `scripts/e2e/hr_07a_cowork_e2e.py` |
- Exit gate: offline 26-module set (list in stage-3-done) = baseline reds only; golden exit 0 / broken exit 1; a 500-row case runs (time + largest step payload recorded); `pack_lint` hr-h5 only `[rai]`; `check_pack_versions --base origin/ci` rc 0; `legacy_name_gate` rc 0; `lint-guardrails.sh --staged`-equivalent 0 findings on branch files; secret-scan CLEAN.
- Handoff: `…-v11-stage-2-done.md` (golden numbers before/after with reason per changed row).

### Stage 3: RAI record (18 fields, sheet HĐ semantics, revision note "Chờ A ký 1.2.0") + spec sync (Tasks T-11, numbers) → senior review (§8.8, whole v11 diff, both repos) → patch loop → scan (§9) → commit AgentOS + aegis on their branches (no push).

## ORCHESTRATOR
Re-read spec each stage · dispatch sub-agents · verify exit gates by command · FAIL ⇒ §13.3 inside the stage · write handoffs · next stage.

## ERROR RECOVERY
Missing scope ⇒ re-run that part narrowly · infra missing (EKS, PG) ⇒ record "not run", do not mock · Context7 not needed (no new library) — note `unverified` if a dep question arises.

## FINAL EXIT
T-11 ✅ (offline) · golden + 500-row case green · review 0 P0–P1 · scan CLEAN · commits on both branches. E2E on EKS (T-9) stays blocked (mock image rebuild, aegis !165 deliver, stored files need owner account + A for real Chức danh).
