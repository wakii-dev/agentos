# hr-07-fptshop — Stage 3 done: tests + golden (T-16)

> Reads `hr-07-fptshop-stage-2-done.md`.

## Files
- NEW `services/tests/fixtures/workflow_golden/wf_hr_07a_fptshop.jsonl` — 4 cases: `h07af_batch_two_entities`
  (20 rows ⇒ 10 hợp lệ / 10 Bị loại / 2 Cảnh báo; 7 files: HDTV ×2 entities, HDLD12T VH, HDLD36T&KXD ×2,
  PL CHUC DANH, PL BO NHIEM; every s10 row pinned), `h07af_missing_column_stops` (s01, 0 calls),
  `h07af_missing_entity_sheet_stops` (s04a), `h07af_inside_403_stops` (s03). Expected tables were computed
  by an independent plain-Python model of the rules over the fixtures (scratch, not the engine) and the
  run matched it exactly.
- NEW `…/wf_hr_07a_fptshop_broken.jsonl` (1 case, must exit 1).
- NEW `services/tests/test_hr_07a_fptshop_pack.py` (22 tests): scope (fptshop only; 07a long_chau; 07b both),
  07a / 07b objects == origin/ci, lint only [rai], run form, 53 steps + skills, one ict-hr-profile read,
  **scan: steps hold no contract code / symbol / suffix / legal entity / form of the mapping file, no FLC,
  no map_value** (checked red on an injected `'FRT'` and `map_value(… '0005' …)`), 3-way markers + split,
  selects from made columns, intents apart from wf_hr_07a / HR-12, PII-clean golden + fixtures, golden
  gates, broken exits 1, stops name the fix.
- NEW `services/tests/test_hr_07a_fptshop_pack_golden.py` (20 tests): one case per row of "Bảng điểm lệch
  FPT Shop" (0005→0005 refused; 0006→0007 ok, 0007→0024 passes rule, 0007→0005 refused; 0006/0024 no agent
  template; PL BO NHIEM own document '6 tháng'; no reviewer; missing ppxCode rejects), both entities
  (names, numbers, suffix, organisation, 'FPTSHOP'/'VIETHAN' spellings, signer per entity, two birth-date
  formats), K-11 dates, R-14 level (FO, BO 32M, BO 3.1M kept, 3.3M, 3.1N), Chặn 2 HĐ as data, appendix
  fields, months+days, placeOfBirth optional, mapping edits (rule edited ⇒ result changes; unreadable rule,
  unknown name style, key twice ⇒ Bị loại naming it, no row doubled; new code 0006 ⇒ valid).
- UPDATED (pack shape only, Long Châu assertions kept): `test_s3_h5_pack.py` (lint ⇒ only [rai]; 3 deployed
  workflows; deployment + workflow_tenants; 2 servers), `test_hr_07a_econtract_import_pack.py` (pack 1.6.0,
  3 workflows, tenants both, picks its lc-hr-profile block), `test_hr_07b_signing_reminder_pack.py` (scope
  both tenants). Intent golden fixture NOT changed (AD-14).

## Exit gate (local, `--noconftest`: the conftest needs PG; these are pure tests)
`pytest test_hr_07a_fptshop_pack.py test_hr_07a_fptshop_pack_golden.py test_hr_07a_econtract_import_pack.py
test_hr_07a_econtract_import_pack_golden.py test_s3_h5_pack.py test_hr_07b_signing_reminder_pack.py
test_intent_router_golden.py test_hr_07a_econtract_import_pack_pairs.py -o addopts=''`
⇒ **208 passed, 2 skipped, 2 errors** (skips pre-existing: OQ-T16, workbook absent; errors = the two
`test_intent_router_golden` tests needing fixture `pg_conn` — PG only).
Wider pack suite (schema, portals, lint labels/user text, load validation, pack_from_template, golden
attribution, check_pack_versions): 319 passed, 5 failed, 5 errors — the 5 failures are identical on a clean
HEAD worktree (ams drafts labels, hr-h6 load validation, ams-w1 ×3: pre-existing); the errors are PG tests.
EKS: `~/.kube/agentos-eks-dev.yaml` / context `eks-agentos-dev` absent on this machine ⇒ `scripts/test-eks.sh`
not run (no mock, no local docker).
ruff (uvx ruff 0.8.6) on the 5 .py files: clean. secret-scan on new files: CLEAN.
