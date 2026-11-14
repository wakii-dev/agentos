# ams-inc-21-1-aegis — Stage 1 done (T-0)

> Spec `docs/specs/ams-inc-21-1-aegis.html` (approved 2026-11-13) · orchestrator `docs/_handoff/ams-inc-21-1-aegis.md` ·
> issue #2051 · worktree `tmp/wt-2051`, branch `feat/2051-ams-inc-21-1-in-boom-hotsale-fpt-shop` (from `origin/ci`
> 785bb086). Nothing committed, pushed or stashed.

## Read before writing (G4.1)

- Templates: INC-08.1 (`wf_ams_inc_08_1` 1.7.1: `s00a…s00c` ticket + codes, `s01a` for_each read, fold →
  `table_unnest` → facts, `rule_table_decision`, `ams_w2_conclusions` + `table_sort`, evidence image, W1-02 hand-off),
  INC-15.1 (`evidence_files`, `handoff_pl` only when the table row has a PL, `dt_in_zone(…, run_zone)`), SR-02.1
  (`ict-payment-read` fixture / pod / catalog / library 1.2.0 pattern). Handoffs read: `ams-sr-02-1-aegis-stage-{1,2}`,
  `ams-inc-15-1-aegis{,-stage-1,-stage-2,-fix-2047}`, `ams-inc-08-1-aegis-ict-stage-{1,2}`, `ams-inc-08-1-require-media`.
- Callers / canonical paths: generator `scripts/_pack_from_template_build.py` (`build_pack`, `_flow`, `_steps`),
  finish `scripts/_pack_from_template_finish.py` (`finish`, `derive_dispatch`, `widen_contracts`) through
  `services/tests/_dwf_finish_support.py`; mock `tools/mcp_mock/{answers,selectors,contract}.py`; fake engine
  `services/tests/_golden_fake_engine.py`; `services/runtime/step_for_each.py`; `operations/detect.py`
  (`check_form: conditions`); `operations/_run_zone.py`; `workforce_seed/pack_tables.py` (table versions).
- Contracts: aegis `kong-routes/apis/ict-be-rsa-v2-service/tools.yaml` (server `ict-boom-read`) and
  `ict-pim-product-v2-node/tools.yaml` (server `ict-pim-category-read`) + their `openapi.yaml` DTOs (types).

## T-0 results (each point run on the real interpreter / resolver — scratch probe, no PG)

| # | "Chưa kiểm" point | Answer (evidence) |
|---|---|---|
| 1 | `for_each` on the 3 tools | `step_for_each.collect([])` ⇒ `{items: [], count: 0, …, report: []}`: an EMPTY list is a success with 0 calls (module doc + run). So the need-info path sets `run_skus = []` ⇒ the three for_each steps make 0 calls; each item result is `items[i]` (None when failed) with `report[i] = {index, status, error}` (the INC-08.1 fold reads the same, `test_s3_w2_pack::_fold`). `max_items` overflow FAILS loud (never truncates) ⇒ the > 10 check happens before (AD-5). Guard of a for_each step is evaluated per item (fake engine = real order). |
| 2 | Set operations on `groups_missing` in `column_derive` | Works with list comprehensions: `[g for g in col['wanted'] if g not in col['present']]`, `sorted(set(...))`, filter by level `([c['code'] for c in cats if num(c['level']) == 1] or [''])[0]`; probe output: present `['BoomCauHinh']`, missing `['BoomGia','BoomGia_Hotsale']`, unexplained `[]` (price 0, no promo), level 1 = `04` from a level-2-first array, warehouse `90001060`, stock_ok 1. **No engine change needed.** Not allowed: `.strip()` (attribute) — rejected by the skill-spec check; written without it. |
| 3 | Regex patterns as step parameters | A derivation constant (`d("sku_pattern", "'(?<![0-9])[0-9]{8}(?![0-9])'")`) passed to `regex_findall(col['text'], col['sku_pattern'])` / `regex_extract(…, 1)` — probe: SKUs `['00000101','00000102']` (distinct, in order), shop `90001`. `regex_match` = `re.search` (look-ahead allowed, pattern ≤ 200 chars) ⇒ the W1 exclusion words are a `(?is)^(?!.*(…))` rule — data. |
| 4 | Mutually exclusive rules in `rule_table_decision` | The op emits ONE row per fact row with every matching rule JOINED (`check_id = 'r1; r2'`) and DROPS a row no rule matches (probe). ⇒ the rules must be exclusive AND exhaustive; conditions are AND-only, so OR-shaped rules are flags computed in the facts step (`price_issue`, counts) and the two `no_stock` shapes are two rules with the same id (INC-08.1 precedent). T-4 test runs every consistent flag combination (176) ⇒ exactly one id each. |
| 5 | W1-02 takes `ticket_note` + `evidence_files` with no `pl` | `wf_ams_w1_02` 1.12.4 inputs: `pl` optional ("Trống … không ghi PL"), `ticket_note` optional, `evidence_files` (handoff_only, list of `{ref, filename}`), `assignee_team` (handoff_only; `ams_team_pic` row missing ⇒ not assigned, reason in the comment), `labels`. INC-15.1 hands over with `pl` null on its Bước 8 branches (golden green on ci). |
| 6 | (found) `data_age_hours` = hours to "lúc chạy" | The expression engine has NO clock in `column_derive` (determinism; only `run_date` in `transform` and `run_zone`). Getting "now" would need a generic change or reading the internal `_param_clock` input — not in the spec. ⇒ the age is NOT computed; the facts / table / note / image state `lastModificationTime` in VN time (`dt_text(dt_in_zone(…, run_zone), 'dd/MM/yyyy HH:mm')`, declared ISO8601). Spec says it never branches. **Deviation for B's sign-off.** |
| 7 | (found) "Golden ca không token" | The shared fake engine does not model tokens (no golden in the repo does). R-10 is pinned as a pack test like INC-08.1 R-4: `mcp_client_hub._resolve_token` refuses (reason `auth`) for each of the 3 tools, and `requires_company_identity` is true (run door ⇒ `sso_required`). **Deviation for B's sign-off** (spec T-4 lists it among the golden cases). |
| 8 | (found) AMS workbook | Not in the repo / machine and has no INC-21.1 row (OQ-12). Generator run on SYNTHESISED rows (texts = the bindings' `skill`), validated by rebuilding INC-08.1's 27 draft steps: identical except library-latest versions (`table_evidence_image` / `workflow_handoff` 1.1.0 vs the draft's pinned 1.0.0 — the known pack-wide regeneration delta). |

## Autonomous decisions (recorded for §Design; not spec changes)

- AD-T0-1 step ids = generator ids from bindings `#0…#5` (spec: "dự kiến, chốt ở T-0"): `s00a_jira_get_issue`,
  `s00b_media_check`, `s00c_ticket_fields`, `s01_get_boom_status`, `s02_get_product_categories`,
  `s03a_get_shop_stock`, `s03b_sku_list`, `s03c_sku_rows`, `s03d_sku_facts`, `s05a_detect`, `s05b_conclusion`,
  `s05c_conclusion_order`, `s05d_sku_lines`, `s05e_evidence`, `s05f_ticket_text`, `s05g_result`, `s05h_handoff`
  (`#4` = no_step, D-2).
- AD-T0-2 the evidence image comes BEFORE the ticket text (binding `after` order) so the note step can build
  `evidence_files` (spec R-7) from the image ref.
- AD-T0-3 `lookup_failed` has no `ams_w2_conclusions` row ⇒ priority null ⇒ sorted last (`table_sort` "ô trống cuối");
  the hand-over is guarded on a table row (`rows_sorted.0.conclusion`), so "every SKU failed" degrades with the
  typed reasons and hands nothing over (R-11).
- AD-T0-4 the need-info row (ticket lacks shop / SKU / image or > 10 SKU) is ONE facts row (sku = codes text),
  0 ICT calls; a SKU unknown to PIM is a per-SKU need-info row.

## Final file list per task (G4.1)

| T | Files |
|---|---|
| T-1 | `tools/mcp_mock/fixtures/ict-boom-read.json` (new), `tools/mcp_mock/fixtures/ict-pim-category-read.json` (new), `infra/eks/mcp-mocks.yaml`, `docs/specs/_tools/dwf_catalog.py`, `docs/specs/_tools/dwf_server_notes.py`, `services/tests/test_mcp_mock_catalog.py`, `services/tests/test_mcp_conformance_checker.py` |
| T-2 | `services/runtime/workforce_seed/packs/library-ict-sales.json` (1.2.0 → 1.3.0), `services/tests/test_ict_sales_library_defs.py`, `services/tests/test_ict_sr021_library_defs.py` (pack-version / slice pin only — outside the spec list, required); `sync/manifest.json` unchanged (library already listed) |
| T-3 | `docs/specs/_tools/dwf-tool-bindings.json`, `packs/drafts/ams-w2-order-payment-investigation.json`, `packs/authoring/ams-w2-order-payment-investigation.json`, `packs/ams-w2-order-payment-investigation.json`, `packs/drafts/ams-w1-ticket-coordination.json` (route row), `packs/ams-w1-ticket-coordination.json`, `docs/integrations/mcp-requirements.{html,xlsx}`, `docs/integrations/mcp-tool-contracts.html`, `services/tests/test_s3_w2_pack.py`, `services/tests/test_s3_w2_golden.py`, `services/tests/test_s1_w1_pack.py`, `services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl`, `services/tests/test_dwf_debt_generator.py` (generated-workflow count pin, found at stage 4 — outside the spec list) |
| T-4 | overlay values (T-3 files), `services/tests/fixtures/workflow_golden/wf_ams_inc_21_1.jsonl` + `_broken.jsonl` (new), `services/tests/test_s3_w2_inc211.py` (new) |
| all | `docs/_handoff/ams-inc-21-1-aegis{,-stage-1-done,-stage-2-done,-stage-3-done,-stage-4-done,-stage-5-done}.md`, spec §Tasks rows |

No production `.py` file is touched; the use-case name appears only in pack data, bindings, fixtures and tests (P1.2).

Chưa kiểm: PG-backed tests — chạy ở cổng cuối bằng `scripts/test-eks.sh` (xem stage-5 handoff).
