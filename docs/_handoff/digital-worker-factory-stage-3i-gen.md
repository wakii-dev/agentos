# digital-worker-factory — Stage 3i `gen`: close the Stage 3 integration requests generically — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` @ `66fd8b11` · **not committed** · no kind.
> Harness: **Context** (generator row/workflow rules, all values in config DATA) · **Validation** (lint `planned_tool` / `recording`, declared projection, small-group suppression) · **Governance** (publish door `device_recording`, HITL approval, notify after the decision) · **Orchestration** (reply hand-back, dispatcher targets derived from the packs).
> B change mid-slice (coordinator 2026-10-25): social platforms = official API behind a NEW external MCP gateway (spec `mcp-external-gateway`, not approved); FPTShop Web/App = planned internal MCP of the FPTShop team; device replay only for no-API systems (NVC portal).

## Result — per worker (published before → after)
| Worker | Published | Tested (installed) | Not deployed | Still blocked and why |
|---|---|---|---|---|
| W1 | 0 → 0 | 4 | — | pilot hold (unchanged); dispatcher now reaches every published AMS workflow |
| W2 | 10 → **13** | 3 → 0 | — | — (INC-10.1/15.1/15.2: phone lookup via the new `mcp_promotion_find_vouchers_by_phone`) |
| W3 | 0 → 0 | 5 | 2 | unchanged (pilot hold; INC-12.1/19.1 held as before) |
| W4 | 1 → **2** | 0 → **6** | 7 → 0 | INC-02.1/02.2/02.3 **needs a real system** (Web/App FPTShop MCP, FPTShop team, planned) · INC-04.1/04.2 **needs a real system** (Facebook via external MCP gateway) · INC-06.1 **needs a recording** (NVC portal, no API) |
| W5 | 10 → **11** | 1 → 0 | — | — (SR-01.1 second write generated) |
| W6 | 7 → 7 | — | — | — (new golden branches: no-Manager, new shop) |
| W7 | 2 → 2 | 1 | — | unchanged |
| H1 | 0 → 0 | 1 | 2 | WF-HR-15: **data gap (HR)** — SLA undefined, no classification definition (TA person step); WF-HR-01/03: **data gap (HR/B)** — candidate pool, blacklist basis, DPIA |
| H2 | 0 → 0 | 1 | — | **data gap (HR/B)**: candidate pool, criteria, group definition, notice text, DPIA |
| H4/H6 | 1/2 → 1/2 | — | — | — |
| H5 | 1 → 1 | — | 1 | WF-HR-06: structure now installs (survey = person step "chờ sub-system khảo sát của AgentOS"); authoring blocked by **data gap (HR)**: evaluator mail addresses, rule-file columns, survey results feed |
| H7 | 0 → **1** | 2 → 1 | — | WF-HR-11: **needs a real system format** — EHO import format unknown (file step generated, upload degrade-with-reason) |
| H8 | 0 → **2** | 2 → 0 | — | — (groups < 5 suppressed) |
Total published 34 → **42**; W4 +6 installed as `tested` (were undeployed).

## Integration requests closed (generic, each red on revert)
| Group | Request | Fix | Where |
|---|---|---|---|
| 1 | H5/H1 placeholder rows | a "cần skill mới" part ⇒ PERSON step (approval + `degrade_when_skipped`) carrying the stated reason (pending channel or `cần skill mới (<key>)`); report keeps the backlog key + new section "Chờ điều kiện thật" | `_pack_from_template_rows.placeholder_step`, config `placeholder_rows` |
| 1 | W2/W5/W6 `todo_input_*` | 49 phrases mapped (`{inputs:[…]}` = a pair phrase "2 mã KH" → 2 inputs); overlays + goldens renamed; no `todo_input` left anywhere | config `workflow_inputs.phrases`, `_flow.workflow_inputs` |
| 1 | H1 HR-15 logic rows | a logic-type row bound to reads keeps its reads AND gains `logic_rows.row_types[type]` (sentinel → `row_rule_check`, report → `table_report_file`, extractor → `document_text_extract`+`document_ocr_fields`, detect → person step); `teams: [hr]` scope (AMS logic rows already have rule steps) | `rows.logic_parts` |
| 1 | H1/H8 TA/HRBP confirm | `templates[].hitl` column ⇒ a final approval when the workflow has no approval row | `source` (`wf_hitl`), `build._hitl_approval`, config `hitl_approval` |
| 1 | W5 SR-01.1 | a write row naming two changes (`split_writes.text_words: "gỡ khỏi"`) ⇒ the write part twice | `rows.split_writes` |
| 1 | W4/W2 Bước 8 | a use case whose conclusions start with "Bước 8" ⇒ extra hand-back to WF-W1-04 (overlay guards the branch) | `_flow.reply_target`, config `reply_handback` |
| 2 | W4 web/social | catalog: `fptshop-web` (planned internal, FPTShop team) + `facebook` (`ZONE` external, planned); reviewed bindings for 9 rows; mocks + `library-fptshop-web` / `library-facebook`; lint `planned_tool` refuses `published` | `dwf_catalog` (`PLANNED`, `ZONE`), bindings, fixtures, libraries, `_pack_lint_readiness` |
| 2 | W4 INC-06.1 (NVC, no API) | `device_rows`: an `ext` row with no binding ⇒ canonical `edge_dispatch replay_web` step (`ai/device_step` retry policy), `recording.required` + reason, NO `recording_id`; object key → `ref_table_read` → comparison; lint `recording` + publish hook `device_recording` refuse until bound | `rows.device_*`, `parts._materialise`, `services/runtime/devices/recording_readiness.py`, `workflow_versions/published.py` |
| 3 | H8/H2/H1 list → table | a per-item producer (OCR, or get-one after a list read) followed by a table step ⇒ `template_columns_select` in between, consumer bound | `parts._list_to_table`, config `list_to_table` |
| 3 | W4 INC-09.1 | declared projection `spec.provenance.input_projection` (`mcp_rsa_check_return@1.0.1`: lines → {sku, qty}) ⇒ select before every usage | `library.projection_json`, `parts._projections` |
| 4 | H8/H2 min group | `grouped_summary_report@1.1.0`, `grouped_rate@1.1.0` (`min_group_size` default 5, `max(5, …)`, `suppressed` = count only, no helper columns), `group_pass_rate@1.1.0` (small group ⇒ `khong_du_mau`, never passing) | `library-hr` 1.3.0 + trials |
| 4 | W2 phone lookup | NEW skill `mcp_promotion_find_vouchers_by_phone@1.0.0` (a changed input contract is a new skill_id, R-20 — the loader refused a 1.0.1); rows reach it via reviewed binding `definitions` | `library-promotion` 1.2.0, `rows.pin_definitions`, bindings |
| 4 | W2/W5 outputs | `mcp_rsa_get_order_lines@1.0.1` (`einvoice_no`), `mcp_rsa_get_customer@1.0.1` (`lcv_code`, `tcqg_code`) | `library-rsa` 1.2.0 |
| 4 | H7 HR-10 OCR / HR-11 EHO | extractor logic row (above); `file_parts`: a sink row's file-taking write gets `table_report_file` first — EHO format unknown ⇒ upload stays degrade-with-reason | `rows.file_parts` |
| 5 | mock modes | W5 `get_customer` by `customer_code` (+KH-MOCK-0099), `list_messages`/`list_calls` `__none__`; W6 `get_approver __no_manager__`, `dsms.get_shop __not_found__` (contract decided: every field empty); + `omni __none__`, `promotion __none__`, `long-chill list_uploads` by campaign | `tools/mcp_mock/fixtures/*` |
| 6 | H7 HR-10 order | a notify to a `notify_audiences` audience right before an approval moves after it | `rows.order_rows` |
| 7 | H5 fake engine | `for_each` guard per item (real-engine order); H5 shim removed; machine-step double `agentos-device` | `_golden_fake_engine.py`, `_golden_fake_device.py` |
| 8 | W1 dispatcher | overlay `derive: {allowed_targets: published_routes, handoff_inputs: "${s02_detect.extraction.data.{name}?}"}` ⇒ authored pilots + every published route workflow; missing required inputs filled; `s02_detect` extracts the new fields | `finish.derive_dispatch`, W1 overlay |
| 9 | gateway | rules for `cms`, `fptshop-web`, `omni`, `rsa-ict`; `fptshop-web` target; facebook never on the internal gateway (test enforces) | `values-local.yaml`, `test_dwf_gate_identity`, `test_mcp_mock_catalog` |
| doc | MCP requirements | FPTShop tools asked of the FPTShop team (note "ĐANG LÊN KẾ HOẠCH"); Facebook in its own sheet/section "Hệ thống ngoài (qua MCP gateway ngoài)" | `build_mcp_requirements.py`, `_mcp_req_{xlsx,html}.py`; regenerated (33 systems, 93 tools, 1 external) |

Published workflow definitions that changed were **version-bumped** in their overlays (overlay key `version`, now allowed): W1 1, W2 13, W3 4, W4 1, W5 11, W6 7, W7 3, H1 1, H2 1, H5 1, H7 2, H8 2 (widened hand-off contracts, reply hand-backs, new library versions). Pack versions unchanged (RAI records stay valid).

## Gates (real output)
- `pack_from_template.py --template ams=… --template hr=… --check` → **rc 0**.
- `pack_lint.py packs/*.json` → **55/55 OK, 0 findings**.
- Full set `test_wl_* test_dwf_* test_s1* test_s2* test_s3* test_mcp_mock* test_x1_* test_mcp_requirements_doc.py` (PG :5434, mutex, `-n 0`) → **`1899 passed, 1 skipped`**. New: `test_s3i_gen_rules.py` (16), `test_s3i_gen_platform.py` (13).
- ruff clean · `legacy_name_gate` rc 0 · `secret-scan.sh` (my files) `BLOCK=0 WARN=0 INFO=15 CLEAN` · `maintainer_cli trial --dry-run` rc 0 on library-hr/rsa/promotion/fptshop-web/facebook.
- Baseline red `test_s3_h2_follow_up::test_the_declaration_is_new_patch_data…` (compared with git HEAD — red by design after the Stage 3 commit) fixed: now pins the patch itself.

## Red-on-revert (scratch driver, file mutated → test run → restored; restored run `29 passed`)
placeholder_rows → 1 failed · phrase "2 mã KH" → 1 · logic_rows → 1 · logic teams scope → 1 · split_writes → 1 · reply_handback → 1 · device_rows → 1 · device ref materialise → 1 · ZONE → 3 · list_to_table → 2 · projection declaration → 1 · file_parts → 1 · notify_after_approval → 1 · hitl_approval → 1 · binding `definitions` pin → 1 · fake-engine for_each order → 5 · recording rule → 3 (incl. PG publish) · planned_tool lint → 2 · derive_dispatch → 2 · min_group_size versions → 2 · mock mode `__no_manager__` → 3 · external requirements section → 3.

## Contracts / shapes
- Device step: `{type: activity, activity: edge_dispatch, outputs: [object_key, sha256, bytes], retry_policy: {max_attempts: 0, initial_interval_s: 60, max_interval_s: 900}, inputs: {run_id: ${run_id}, step_id, kind: replay_web, level?: 3 (write rows)}, recording: {required: true, system, channel, effect: read|write, reason}}`; bound later by overlay `steps.<id>.inputs.recording_id`.
- Publish hook `device_recording` (`PublishRefused('device_recording', "Quy trình … bước … — <reason>")`); lint findings `planned_tool`, `recording` only for `status: published`.
- Binding row `definitions: {"<server>.<tool>": "<skill_id>"}`; library `spec.provenance.input_projection: {input, columns:[{field, as}]}`.
- `min_group_size` outputs: `summary`/`rates` = kept groups only (group cols + declared figures); `suppressed` = `[{suppressed_groups: n}]`; `group_pass_rate.pass_rates` += `enough_sample`.
- Overlay: step key `derive`, workflow key `version`; finish order: finish each → `derive_dispatch` → `widen_contracts` → markers (`services/tests/_dwf_finish_support.finished_text` mirrors it for worker tests).

## For S3i-gov — ledger rows (proposed, not written)
| Sev | Area | Description | Fix |
|---|---|---|---|
| P2 | worker | Extraction fields for derived hand-off inputs are scalar only (`extraction_contract.FIELD_TYPES`): `sku` (array), `shop_info` (object) are refused at run if the ticket text does not fit | array/object field types or per-target mapping |
| P2 | factory | W2 reply hand-backs: the W1-02 hand-back still `degrade_when_skipped` on the reply branch ⇒ a fully handled "khớp" run ends `degraded` | branch-aware degrade (skip-reason only when no sibling hand-back ran) |
| P2 | mock | `ssc.search_tickets` keys by company only (H1 IR-3 open): recruitment/resignation searches return the same BHXH tickets; HR-14 tickets carry no `ly_do` | per-(company, category) records |
| P2 | factory | HR-06 (H5) not deployed: evaluator mail source, rule-file columns, survey results feed (data gap HR) | HR answers + survey sub-system |
| P2 | worker | H2 OCR output still not unioned with the pool rows (select projects the pool only) | table union part pool ∪ OCR rows |
| P3 | factory | HR-10 a rejected certificate set is not messaged to the CBNV (message only after approval) | rejection notice branch |
| P3 | catalog | `dsms.get_shop` not-found = empty fields (decided for the mock); DSMS team to confirm the real contract | OQ to DSMS |
| P3 | factory | `logic_rows` scoped to `teams: [hr]`; AMS logic rows bound to reads (INC-10.1#3/#4, INC-12.1#3, W1-03#1, INC-13.1#1) keep their authored rule steps | review per team before widening |
| P3 | worker | HR-15 SLA check flags open tickets / missing `sla_due` only (SLA undefined) | HR SLA definition → rule table |

## For S3i-gov — spec §Tasks status
- Stage 3i-gen ✅: groups 1–9 closed generically (table above), gates green; published 34 → 42; W4 fully installed (6 tested: planned FPTShop MCP ×3, external gateway ×2, recording ×1).
- Stage 3 rows: W2 ✅ 13/13 · W4 ✅ 2 published / 6 tested-with-reason · W5 ✅ 11/11 · H7 ✅ HR-10 published, HR-11 tested (EHO format) · H8 ✅ 2/2 · H1/H2/H5-HR-06 ❌ data gaps (unchanged).
- New open questions: OQ-FPTShop-web (FPTShop team contract for `get_product_page` / `reproduce_purchase_flow`), OQ-ext-gw (Facebook via `mcp-external-gateway`), OQ-NVC (record the NVC portal flow in a real session), OQ-EHO (import format).

## Files (mine)
Generator: `scripts/_pack_from_template_{build,flow,parts,finish,library,source,report}.py`, **new** `_pack_from_template_rows.py`, `pack_from_template.py`, `_config.json`. Lint: `pack_lint.py`, **new** `_pack_lint_readiness.py`. Runtime: **new** `services/runtime/devices/recording_readiness.py`, `workflow_versions/published.py` (hook registration). Catalog: `dwf_catalog.py`, `dwf-tool-bindings.json`. Mocks: `tools/mcp_mock/fixtures/{fptshop-web,facebook}.json` (new), `{rsa-by-project,rsa-vaccine,ptt-notify,epayment,dsms,omni,promotion,long-chill}.json`. Libraries: **new** `library-{fptshop-web,facebook}.json`, `library-{hr,rsa,promotion}.json`, `trials/library-hr.json`. Gateway: `values-local.yaml`. Doc: `docs/integrations/_tools/*`, `mcp-requirements.{xlsx,html}`. Packs: all overlays + drafts + finished + mapping report. Goldens: `wf_ams_inc_0{2_1,2_2,2_3,4_1,4_2,6_1,9_1}{,_broken}.jsonl` (new) + renamed/repinned W2/W5/W6/H1/H2/H5/H7/H8 sets. Tests: **new** `test_s3i_gen_{rules,platform}.py`, `_dwf_finish_support.py`, `_golden_fake_device.py`; updated `_golden_fake_engine.py` and the pins in `test_{dwf_gate_identity,dwf_pack_from_template,mcp_mock_catalog,mcp_requirements_doc,s1_w3_pack,s1d_finish,s1d_handoff_contract,s2a_gen,wl_gen,wl_hr_library_defs,wl_orders_library_defs}.py`, `test_s3_{w2,w4,w5,w6,h1,h2,h5,h7,h8}_*.py`.

## Versions
No dependency added; Context7 not used (no external library API) — `unverified`.
