# hr-07a v11.2 — Stage 2 done (2026-11-12)

> Plan `…-v11.md` · Stage 1 `…-v11-stage-1-done.md` · Report `.superpowers/sdd/hr-07a-econtract-import-prep/task-v11-S2-report.md`.

## Files
- Fragment `packs/authoring/fragments/wf_hr_07a.json`: 37 steps after review (+ `s04j_contract_key` trim, review P1; `s04k_contract_symbol`, `s04m_contract_next` = `table_group_summary@1.0.1` by `Mã loại Hợp đồng hiện tại`; `s05d_join_contract_next`). s01 header "Mã loại HĐ", `max_rows: 500`; s04h = 7 V2 columns, no key; s06a `ma_hd_ky` (HDTV keeps HR code, else arrow target) + fixed table via `map_value` on `ma_hd_ky`; s07 64 checks (Trạng thái / Chặn Có-Không removed; HDTV code, no arrow, template vs converted code, 4 nunique E-FILE, currentContract mismatch E-FILE); s07w blank currentContract warning. Internal HR-code column renamed `loai_hd_moi` → `ma_loai_hd`.
- Finished pack regenerated ×3, sha256 `571bc878…`; versions unchanged (wf 1.1.0, hr-h5 1.2.0).
- Fixtures: contract lists rewritten to current-code semantics + header; `hr07a-contract-list-501-rows.xlsx` (201 removed); `hr07a-mapping-conflicting-target.xlsx`, `hr07a-mapping-no-arrow-0005.xlsx` (duplicate-pair, plbn-0006 removed); synthetic mapping sheet HĐ = V2 layout.
- Mock `lc-hr-profile.json`: + NV-MOCK-0718…0722 (synthetic) for the new rows; contract test pins 22 employees.
- Tests: `test_hr_07a_econtract_import_pack{,_golden}.py` updated; new `test_hr_07a_econtract_import_pack_conversion.py` (52 tests, red-when-removed per new check, fixed table cell by cell, 500 / 501); `test_s3_h5_pack.py`.
- Also: `contracts/naming-map.json` keep literal removed (unused); `factory_scenario.json` refreshed (repo command); MCP docs regenerated; e2e spec + Cowork script counts/header.

## Golden (batch `h07a_batch_rules_and_rejections`)
| | data rows | hợp lệ | bị loại | cảnh báo | HDTV / HD12T / HD24T / PLBN / PPX |
|---|---|---|---|---|---|
| v10 | 18 | 8 | 10 | 2 | 1 / 4 / 2 / 1 / 7 |
| v11.2 | 23 | 10 | 13 | 3 | 1 / 5 / 2 / 2 / 9 |
The 8 previously valid rows produce byte-identical file records. New rows: no arrow, template wrong after conversion, currentContract mismatch, blank currentContract warning, "0006 + HD24T_PLBN" valid.

## Gates (orchestrator re-ran)
- 8 modules (pack, golden, conversion, s3_h5, contract, tool-contracts doc, intent router/fixture): 199 passed, 2 skipped, 2 PG errors.
- `pack_lint` hr-h5: only `[rai] … '1.1.0', pack is '1.2.0'`. `check_pack_versions --base origin/ci` rc 0.
- **Real BU sheet HĐ** (`Script AI_HĐLĐ_V2.xlsx`, every column verbatim incl. "->" and forecast K–L, Chức danh synthetic; `tmp/v11-realhd/run.py`, gitignored): golden exit 0 — real headers and values read as designed.
- Agent: 500-row fake-engine run ~9.2 s, one Inside call, largest step output `s09_ppx` 2278 KiB JSON (real engine spills tables > ~1 MB out of Temporal payload — not verified on EKS); secret-scan CLEAN; no `/tmp/hr07a-inside-*` value in new files.

## For Stage 3
RAI record (18 fields incl. currentContract; sheet HĐ V2 + arrow; 500) · spec sync (T-11 ✅ offline, golden numbers, 36 steps) · senior review of the v11 diff (both repos) · scan · commit both branches (no push).
