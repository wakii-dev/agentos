# ams-inc-02-2-aegis — Stage 2+3 done (AgentOS pack + golden + test)

> Agent A2 · 2026-11-23 · worktree `inc-02-2-spec`, branch `feat/2389-ams-inc-02-2-aegis` (= origin/ci c061e2c3).
> Nothing committed / pushed, no MR, no GitLab write, no `git stash`. Spec `docs/specs/ams-inc-02-2-aegis.html`
> (bản nháp 7) NOT edited here (§Tasks / Reviewer Log = Stage 4, orchestrator).

## Files changed (`git status --short`)

```
 M docs/integrations/mcp-requirements.html
 M docs/integrations/mcp-requirements.xlsx
 M docs/specs/_tools/dwf-tool-bindings.json
 M docs/specs/_tools/dwf_catalog.py
 M docs/specs/_tools/dwf_server_notes.py
 M infra/eks/mcp-mocks.yaml
 M services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json
 M services/runtime/workforce_seed/packs/ams-w4-channel-integration-check.json
 M services/runtime/workforce_seed/packs/authoring/ams-w4-channel-integration-check.json
 M services/runtime/workforce_seed/packs/drafts/ams-w4-channel-integration-check.json
 M services/runtime/workforce_seed/packs/library-ict-product.json
 M services/runtime/workforce_seed/packs/sync/manifest.json
 M services/tests/fixtures/workflow_golden/wf_ams_inc_02_2.jsonl
 M services/tests/fixtures/workflow_golden/wf_ams_inc_02_2_broken.jsonl
 M services/tests/test_2259_w1_pack.py
 M services/tests/test_ams_2054_inc031_followups.py
 M services/tests/test_ams_2126_sr231_pack.py
 M services/tests/test_ams_2132_sr221_pack.py
 M services/tests/test_ams_2190_handoff_version_rsa_403.py
 M services/tests/test_ams_2333_required_data.py
 M services/tests/test_ams_2345_ticket_lock.py
 M services/tests/test_ams_2375_w1_pack.py
 M services/tests/test_ams_2394_inc211_required_fields.py
 M services/tests/test_ict_product_library_defs.py
 M services/tests/test_mcp_catalog_aegis_ict_product.py
 M services/tests/test_mcp_mock_catalog.py
 M services/tests/test_s1_w1_pack.py
 M services/tests/test_s3_w4_golden.py
 M services/tests/test_s3_w4_inc02_3.py
 M services/tests/test_s3_w4_pack.py
 M services/tests/test_s3i_gen_platform.py
 M services/tests/test_s3i_gen_rules.py
 M tools/mcp_mock/fixtures/ict-product-read.json
 M tools/mcp_mock/fixtures/ict-product-search.json
?? docs/_handoff/ams-inc-02-2-aegis-stage-1-done.md
?? docs/_handoff/ams-inc-02-2-aegis-stage-2-done.md
?? docs/_handoff/ams-inc-02-2-aegis.md
?? docs/specs/ams-inc-02-2-aegis.html
?? services/runtime/workforce_seed/packs/library-ict-pim-portal.json
?? services/tests/_w4_inc022_doubles.py
?? services/tests/test_ams_2389_inc022_monitor.py
?? services/tests/test_ams_2389_inc022_rules.py
?? tools/mcp_mock/fixtures/ict-pim-portal-read.json
```

`git diff --stat` (tracked): 34 files changed, 6015 insertions(+), 429 deletions(-)

Scripts (re-runnable, outside the repo, run from the worktree root):
`/private/tmp/claude-501/-Users-nguyenduytoai-orca-workspaces-agentos-inc-02-2-spec/028afadd-51ea-4b70-ad99-b9e9a0c530d3/scratchpad/impl/`
`a_lib_mocks.py` (library + mocks + mcp-mocks + catalog + notes, from origin/ci) · `b_bindings.py` (binding rows) ·
sim_rows (below) · `c_overlay.py` (overlay) → `finish_one.py` → `d_strategies.py` (= `build.sh`) · `e_w1.py` (W1 row) ·
`f_golden.py` (golden + broken) · `g_score.py` (score_golden + picture doubles) · `m_mutations.py` · `review.py` / `show.py`.

```
PY=~/.cache/ams-usecase-aegis/venv/bin/python
$PY a_lib_mocks.py && $PY b_bindings.py
$PY ~/.claude/skills/ams-usecase-aegis/scripts/sim_rows.py --pack ams-w4-channel-integration-check --wf INC-02.2 --worker W4 \
    --rows '[["0","fetch","Jira","AI"],["1","fetch","Web/App FPTShop","AI"],["2","fetch","CMS","AI"],["3","detect","AgentOS","AI"]]' --write
bash build.sh            # c_overlay.py → finish_one.py --wf wf_ams_inc_02_2 --write → d_strategies.py
$PY e_w1.py && $PY f_golden.py
```

## Versions

| Item | origin/ci | now |
|---|---|---|
| `wf_ams_inc_02_2` | 1.0.3 tested | **1.1.0** tested |
| `library-ict-product` | 1.1.0 | **1.2.0** (+ `mcp_ict_product_read_get_product_attributes` 1.0.0, new entry; published ones untouched) |
| `library-ict-pim-portal` | — | **1.0.0** new (4 skills 1.0.0) + `sync/manifest.json` libraries |
| `wf_ams_w1_01` | 1.57.0 | **1.57.1** (table changed) |
| `ams_use_case_fields` | 1.23.0 | **1.24.0** (+ FADS · INC-02.2) |
| other W4 / W1 workflows | — | unchanged (checked: only `wf_ams_inc_02_2` differs in W4; W1 only the table row + version + `_comment`) |

New skills (all `published` 1.0.0, `credential: required`, L0, HARD — no `on_tool_error`, one tool each):
`mcp_ict_product_read_get_product_attributes` (ict-product-read.getProductAttributes),
`mcp_ict_pim_portal_read_get_sku_by_sku`, `…_get_upc_by_upc`, `…_get_skus_by_product_id`, `…_get_spec_template`
(ict-pim-portal-read). Contract = handoff BOUNDARY CONTRACT, aligned with the aegis Stage 1 result
(`maxResultCount` / `skipCount` fixed at aegis ⇒ the filter tool has `productId` only; template `upc` optional;
template answers a bare array ⇒ the hub reads `{items: […]}`).

Pack W4 `mcp_servers`: + `ict-pim-portal-read` (aegis, `user`, mock base_url like the siblings), + `jira-files`
(aegis, `runner_pat`, as W2); − `cms`, − `fptshop-web` (AD-12: grep — no other W4 workflow called them; the draft
recompute dropped them; `library-cms.json` / `library-fptshop-web.json` untouched); `ict-product-read`
allow_tools + `getProductAttributes`. `definition.mcp_server_strategies` (finished pack, `d_strategies.py`):
ict-pim-portal-read / ict-product-read / ict-product-search = `item_actor_sso`; jira-files / jira-requester-read =
`skill_owner_secret`.

## Steps (generator ids from binding INC-02.2#0..#3 + sim_rows; overlay fills them)

| Step | Skill | Identity |
|---|---|---|
| `s00a_jira_get_issue` | `mcp_jira_requester_read_jira_get_issue` 1.1.0 | owner credential |
| `s00b_media_check` | `column_derive` 1.0.1 |  |
| `s00c_inputs` | `column_derive` 1.0.1 |  |
| `s00d_get_upc_only` | `mcp_ict_pim_portal_read_get_upc_by_upc` 1.0.0 | for_each, actor_from Monitor (item_actor_sso) |
| `s00e_get_upc_skus` | `mcp_ict_pim_portal_read_get_skus_by_product_id` 1.0.0 | for_each, actor_from Monitor (item_actor_sso) |
| `s00f_target` | `column_derive` 1.0.1 |  |
| `s01a_get_products_by_skus` | `mcp_ict_product_search_get_products_by_skus` 1.0.0 | for_each, actor_from Monitor (item_actor_sso) |
| `s01b_get_product_variant` | `mcp_ict_product_read_get_product_variant` 1.0.0 | for_each, actor_from Monitor (item_actor_sso) |
| `s01c_fe_target` | `column_derive` 1.0.1 |  |
| `s01d_get_product_attributes` | `mcp_ict_product_read_get_product_attributes` 1.0.0 | for_each, actor_from Monitor (item_actor_sso) |
| `s01e_jira_get_attachment` | `mcp_jira_files_jira_get_attachment` 1.0.0 | for_each, owner credential (skill_owner_secret), ≤ 10 PNG/JPEG ≤ 3 MB, App channel only |
| `s01f_image_ocr` | `document_text_extract` 1.0.0 | for_each, OCR (vision tier, self-hosted) |
| `s01g_image_text` | `column_derive` 1.0.1 |  |
| `s01h_image_fields` | `document_image_extract` 1.1.0 | for_each, read on the image (vision tier, self-hosted) |
| `s01i_image_specs` | `column_derive` 1.0.1 |  |
| `s02a_get_sku_by_sku` | `mcp_ict_pim_portal_read_get_sku_by_sku` 1.0.0 | for_each, actor_from Monitor (item_actor_sso) |
| `s02b_get_upc_by_upc` | `mcp_ict_pim_portal_read_get_upc_by_upc` 1.0.0 | for_each, actor_from Monitor (item_actor_sso) |
| `s02c_pim_scope` | `column_derive` 1.0.1 |  |
| `s02d_get_spec_template` | `mcp_ict_pim_portal_read_get_spec_template` 1.0.0 | for_each, actor_from Monitor (item_actor_sso) |
| `s02e_spec_compare` | `column_derive` 1.0.1 |  |
| `s03a_detect` | `rule_table_decision` 1.1.0 |  |
| `s03b_result` | `template_columns_select` 1.0.1 |  |
| `s03c_evidence` | `table_evidence_image` 1.1.0 |  |
| `s03d_ticket_note` | `column_derive` 1.0.1 |  |
| `s03e_reply_handoff` | `workflow_handoff` 1.3.0 |  |
| `s03f_handoff` | `workflow_handoff` 1.3.0 |  |

Mapping to the spec diagram: s00a/b/c = gate (as spec) · s00d/e/f = UPC-only gate + the run's SKU · spec "s01a SKU→slug"
= s01a · "s01b FE web" = s01b (variant, soft, only for a link without ?sku=) + s01c (slug with ?sku=) + s01d
(getProductAttributes) · "s01c..s01e OCR" = s01e..s01i · "s02a PIM UPC + khung / s02b PIM SKU" = s02a (get-by-sku) →
s02b (get-by-upc) → s02c (scope) → s02d (template) · "s03a so thông số" = **s02e_spec_compare** · "s03b luật" =
**s03a_detect** · "s04a–s04c" = s03b/s03c/s03d · "s04d W1-02" = **s03f_handoff** · "s04e W1-04" = **s03e_reply_handoff**.

Conclusion table (s03a, top-down, mutually exclusive): ticket_unreadable · need_input · need_media · no_monitor ·
lookup_error · product_unresolved · spec_mismatch · spec_match · spec_unchecked · **manual_check** (catch-all:
checked + 0 compared). Guards: W1-02 = `['spec_mismatch','spec_unchecked']`; W1-04 =
`['need_input','need_media','product_unresolved','spec_match','lookup_error']` (disjoint; ticket_unreadable /
no_monitor / manual_check ⇒ no hand-off, degraded via `degrade_when_skipped`; lookup_error ⇒ W1-04 Monitor + degraded).

## Golden

`services/tests/fixtures/workflow_golden/wf_ams_inc_02_2.jsonl`: **36 cases** (spec 1–22 + 8b–8g, plus
upc_only_one_sku, product_unresolved_unknown_slug, app_image_match, app_image_other_screen, app_only_heic,
template_unreachable, manual_check). Kinds: spec_match 11 · spec_mismatch 7 · need_input 4 · need_media 4 ·
lookup_error 3 · spec_unchecked 2 · product_unresolved 2 · ticket_unreadable 1 · no_monitor 1 · manual_check 1
(913+ pinned fields: calls per tool, writes 0, run.status, one card, PL, greeting, keep_status, ticket text
`$present: false`, slug sent with ?sku=, monitor_email of the lookup item, the card's evidence_ref).
`_broken.jsonl`: 4 cases (mismatch → W1-04, greeting on a Monitor run, PL = check_id, slug without ?sku=).
Pictures: `services/tests/_w4_inc022_doubles.py` (OCR + vision doubles; the raw vision answer goes through the real
`validate_extraction_result` with the OCR text), wired into `test_s3_w4_golden.py` and the new tests.

## Gates (run 2026-11-23)

| Gate | Command | Result |
|---|---|---|
| pack_lint W4 | `$PY scripts/pack_lint.py services/runtime/workforce_seed/packs/ams-w4-channel-integration-check.json` | **OK 0 finding(s)** |
| pack_lint libraries | `… library-ict-pim-portal.json library-ict-product.json` | OK 0 / OK 0 (a first build had 3 schema findings: skill inputs must be snake_case ⇒ `product_id`, `step_id`, `category_unique_id`, `sub_category_unique_id`, the aegis argument names kept in `arguments`) |
| pack_lint W1 | `… ams-w1-ticket-coordination.json` | 4 findings — **identical to origin/ci** (handoff voucher_code ×3, sr_05_1 shop_value; checked on a clean origin/ci worktree) |
| check_pack_versions | `$PY scripts/check_pack_versions.py --base origin/ci` | **rc 0** (base c061e2c3, and again after origin/ci moved to ebbc08e2) |
| golden (with picture doubles) | `g_score.py wf_ams_inc_02_2.jsonl` | **exit 0**, 36/36, decision_strict **1.0**, evidence_rate **1.0**, unapproved_writes **0**, pii_hits **0**, http_5xx 0 |
| golden broken | `g_score.py wf_ams_inc_02_2_broken.jsonl` | **exit 1**, strict 0.0 (4/4 fail) |
| skill score_golden (no doubles) | `score_golden.py … --pack ams-w4-channel-integration-check.json` | exit 1: 32/36 — only the 4 App cases that need the OCR / vision doubles fail (blurry, match, mismatch, other_screen); broken exit 1 |
| new tests | `plainrun.py services.tests.test_ams_2389_inc022_rules` / `…_monitor` | **62 / 0** · **21 / 0** (0 skipped) |
| W4 golden test | `plainrun.py services.tests.test_s3_w4_golden` | 11 / 0 (INC-02.2 via its doubles) |
| touched tests | `test_s3_w4_pack`, `test_s3_w4_inc02_3`, `test_s3i_gen_platform`, `test_s3i_gen_rules`, `test_ict_product_library_defs`, `test_mcp_catalog_aegis_ict_product`, `test_2259_w1_pack`, `test_mcp_requirements_doc` | all green except the reds that are red on origin/ci too (below) |
| compare vs origin/ci (plain runner, no PG) | 213 modules (every `test_dwf_* / test_mcp_mock_* / test_pack_* / test_s3* / test_expr_* / test_ict_*` + every test reading the changed packs / bindings / manifest / mcp-mocks), branch vs a clean origin/ci worktree | **new reds 0** (98 red on c061e2c3 = 98 on the branch, same list). `compare_tests.sh` on the 20 touched modules (it fetched origin/ci = **ebbc08e2**): new reds **0**; «red on ci, gone on branch»: `test_s1_w1_pack::test_inc21_boom_tickets_route_…` (the newer ci bumped the fields table, the branch pin is 1.24.0) |
| ruff 0.8.6 | `uvx ruff@0.8.6 check <touched .py>` | **All checks passed** |
| secret scan | `bash scripts/secret-scan.sh <changed + new files>` | **CLEAN** (BLOCK 0 · WARN 0 · INFO 0) |
| digit runs ≥ 9 | grep on every new file + every added line | **0** |
| mcp-requirements | `$PY docs/integrations/_tools/build_mcp_requirements.py` | regenerated: 77 systems · 211 tools (178 read / 33 write) |

## Mutations

Each mutation is written into the finished pack, the golden (with doubles) + the two new test modules run, the pack
is restored (sha checked). A `KeyError` in a test reads as SKIP in plainrun, so SKIP counts as red (the clean run
has 0 SKIP). Run on build sha `6ef028565d53` (before the snake_case rename of 4 skill inputs, which touches none of
the mutated parts; golden + tests re-run green after the rename).

| Mutation | golden red (of 35; M5 / M6 rerun of 36) | tests red |
|---|---|---|
| M1 drop `for_each.actor_from` on every read | 0 (the golden engine models no session) | **8** |
| M2 W1-02 `pl = ${pl \|\| check_id}` | 1 | 4 |
| M3 slug sent without `?sku=` | 9 | 4 |
| M4 `mcp_server_strategies` → `user` | 0 | 1 |
| M5 media no longer required (gate + state) | 1 | 5 |
| M6 W1-02 card without `evidence_ref` | 9 (after pinning `s03f_handoff.inputs.evidence_ref`) | 3 (after `.get`; first run 0/0 — found the gap, fixed) |
| M7 W1-04 guard also takes spec_mismatch (two cards) | 7 | 4 |
| M8 normalisation keeps spaces («8 GB» ≠ «8GB») | 1 | 4 |
| M9 greeting on every W1-04 card | 2 | 4 |
| M10 UPC value wins over the SKU value | 1 | 4 |

Plus, inside `test_ams_2389_inc022_rules`: every spec state (6 non-ok) is reached and goes away when its branch is cut
out of the expression; every conclusion rule fires alone and nothing fires when it is removed.

## Not run / blocked

- EKS: **chưa chạy** — `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <3 new/changed test files> -o addopts= -n 6 -q -ra` stops at `ecr_login`: AccessDeniedException on `ecr:GetAuthorizationToken` (profile agentos-dev; `kubectl --context eks-agentos-dev` also answers "must be logged in"). Re-run when the credentials are back and compare the failing LIST with origin/ci (T-8).
- aegis deliver is BLOCKED upstream (Stage 1: no CI Kong route of pim-portal known) ⇒ the workflow stays `tested`.
- T-2 measurements still open: which `stepId`s of template type=SKU carry specs (now data `template_steps = [2]` in
  s02c, for_each ≤ 6); get-by-upc envelope; sku/filter item fields; unknown slug / SKU answers (mocks answer `{}`, UNVERIFIED).
- W1 keywords (AD-16) + `allowed_targets` + test nhận diện: at publish (AD-10), not in this change.
- Spec §Tasks / Reviewer Log / AD table not edited (Stage 4). The spec §Design tool table still names
  `getUpcByCode` (contract + aegis use `getUpcByUpc`).

## Candidate ADs (self-made technical decisions — for §Design "Autonomous Decisions")

| # | Decision | Why |
|---|---|---|
| C-1 | Step ids are the generator's (binding INC-02.2#0..#3 + `sim_rows`), mapped above; the spec diagram ids (s03a so thông số, s04d / s04e handoff …) are indicative. | "không sửa tay pack thành phẩm"; ids follow the rows. |
| C-2 | The UPC-only reads (getUpcByUpc + getSkusByProductId, Monitor) are in row #0 (`after` of the gate), before the web read: the web slug needs the SKU first. getUpcByUpc therefore has two steps (s00d UPC-only, s02b UPC of the SKU), never both in one run (guards). | DAG order (R-4 "(5) sku/filter chỉ khi ticket chỉ có UPC"). |
| C-3 | **OCR chain only on the App channel** (ticket text `app` / «ứng dụng»); on Web the pictures count for the gate only, not read. | R-14 "ticket nói Web ⇒ ảnh chỉ bổ trợ, FE = BFF"; no vision call per web ticket. **Owner to confirm** (open issue 1). |
| C-4 | `document_image_extract` has no array field type (`extraction_contract.FIELD_TYPES`) ⇒ the spec pairs are 8 fixed fields `spec_k_label` / `spec_k_value` (string) + `screen_type` (enum app_product_detail / web_product_detail / other) + `product_name`; a value survives only when printed in the OCR text of the same picture (real validator); label read + value not ⇒ «mờ» ⇒ `unchecked` (OQ-11 (a)). | AD-17 shape `specs[{label, value}]` not expressible; ≤ 50 fields allowed. |
| C-5 | Compare set = the specs whose folded name (template label / web name / PIM name) contains a named term as whole words; none named (bug only) **or a named term that no spec carries** ⇒ every web propertyName; + the specs matched by an App picture label. PIM-only attributes (VAT, box size …) never, unless named. Term list = data of s00c (`spec_terms`, AMS edits it; no bare «mang» / «sac»). | R-4 + R-5 + AD-19; the brief "compare only propertyNames present on FE". |
| C-6 | PIM value text: unit ≠ null ⇒ `value + ' ' + (name or unit)`; unit null ⇒ `name` (option label) or `value`. Web value = `values[].value` or `displayValue`; equal when the PIM set equals either set. Normalisation = `fold_text` + no NBSP / spaces + «,» → «.»; App multi-values split on «, » / «;». | R-5 / AD-20 text read literally ("value + đơn vị (name khi unit ≠ null)"). |
| C-7 | State precedence per spec: unchecked (PIM SKU not found) > be_missing > fe_missing > value_mismatch > image_mismatch > image_missing > unchecked (App value unreadable / web page not read) > ok. | One state per spec (R-5). |
| C-8 | Ticket ladder: ticket_unreadable > need_input (ref / spec) > need_media > no_monitor > lookup_error > need_input (UPC with several SKUs) > product_unresolved > need_media (App: no usable App screen) > checked. | Gate first (INC-02.1 order), system faults before business. |
| C-9 | Catch-all = explicit rule `manual_check` (checked + 0 compared): `detect` joins every fired id, so the table must be total and exclusive; degraded, no hand-off. | R-6 "luật bắt-hết cuối". |
| C-10 | A SKU absent from PIM (new SKU / used-device code) ⇒ `unchecked` ⇒ spec_unchecked (W1-02); product_unresolved only from the web side (search empty, variant 404, attributes `{}`) or a UPC not on PIM. PIM is not read when the web has no product. | Spec case 8 / 8f; AD-21 (2). |
| C-11 | Template steps = data `template_steps = [2]` in s02c (for_each ≤ 6) until T-2 measures type=SKU. | AD-19 measured step 2 (type UPC). |
| C-12 | Soft variant read: `tool_error` ∈ {auth, not_permitted, sso_required, sso_relogin, timeout, policy, schema, ssrf} = lookup error; any other (its 404 = `http`) = no product. | INC-02.3 precedent (404 soft). |
| C-13 | Evidence image only for W1-02 (W1-04 carries no attachment here); `table_evidence_image` 1.1.0 and `workflow_handoff` 1.3.0 pinned in the overlay over the generator's 1.2.0 / 1.6.0. | Spec R-11 / §4.2 khuôn; INC-02.1. |
| C-14 | The used-device long code lives only where a call needs it (s00c `sku`, the lookup item, s01c, the PIM call / answer); never in the result table, the evidence header, ticket_note or a card (`sku_label` = «máy đổi trả», test-pinned). | AD-21 (no masking primitive). |
| C-15 | Golden `as_user: requester` as INC-02.1 (the engine models no session); identity pinned by `_item_actor_sub` on every read item (test). | Same pack, same harness. |
| C-16 | Picture doubles module `services/tests/_w4_inc022_doubles.py` (pattern `_w2_inc031_doubles`), wired into `test_s3_w4_golden.py`; the skill's `score_golden.py` has no doubles ⇒ 4 App cases fail there (31/35), `g_score.py` = score_golden + doubles ⇒ 35/35. | Same mechanism as INC-03.1. |
| C-17 | UPC detection: typed 12 digits, or «UPC[:#] <code>» in the ticket; mocks use `UPC-MOCK-22xx` (no 12-digit run in fixtures). SKU: link `?sku=`, number after «SKU», bare 8 digits; used device = SKU ≥ 12 chars or link `may-doi-tra/`. | PII scan (no ≥ 9-digit run). |
| C-18 | Mock `getSkusByProductId` keyed by a LIST selector `["productId"]` (string key from an int), input `integer|string`; `getSpecTemplate` answers a bare list (hub view `{items}`); unknown slug / SKU / UPC ⇒ `{}` (UNVERIFIED). | `tools/mcp_mock/selectors.py`, `mcp_wire.hub_view`. |
| C-19 | Existing tests that pinned the old INC-02.2 shape / the old versions were updated to the new fact (none loosened): `test_s3_w4_pack` (server set, aegis-only held list), `test_s3_w4_inc02_3` (fptshop-web / cms gone), `test_s3i_gen_platform` (planned example = INC-04.1; INC-02.2 not held), `test_s3i_gen_rules` (no row binds fptshop-web), `test_ict_product_library_defs` / `test_mcp_catalog_aegis_ict_product` (+ getProductAttributes), `test_mcp_mock_catalog` (+ ict-pim-portal-read, aegis-shaped), `test_s3_w4_golden` (picture doubles); W1 pins W1-01 1.57.0 → 1.57.1 / fields 1.23.0 → 1.24.0 in `test_2259_w1_pack`, `test_s1_w1_pack`, `test_ams_2054_inc031_followups`, `test_ams_2126_sr231_pack`, `test_ams_2132_sr221_pack`, `test_ams_2190_handoff_version_rsa_403`, `test_ams_2333_required_data`, `test_ams_2345_ticket_lock`, `test_ams_2375_w1_pack`, `test_ams_2394_inc211_required_fields` (as #2321 did). These files are outside the handoff's Stage 2+3 file list — needed, not scope creep. | Tests of the changed behaviour (G4.3). |
| C-20 | Skill inputs snake_case (`product_id`, `step_id`, `category_unique_id`, `sub_category_unique_id`); the op `arguments` keep the aegis names (`productId`, `stepId`, …). Inputs typed `string`; `productId` / `stepId` are numbers on the wire — confirm the aegis arg types on the first CI call (mock accepts integer \| string). | worker-pack schema `^[a-z][a-z0-9_]*$`. |

## Open issues (none is a new business decision blocking this stage; #1 needs owner confirmation)

1. **C-3 (OCR only for App)** — owner to confirm the reading of R-14 "Web ⇒ ảnh chỉ bổ trợ" (alternative: OCR every
   ticket's pictures and compare them too on Web). Not a blocker for Stage 4.
2. aegis deliver blocked: CI Kong route of pim-portal unknown (Stage 1) ⇒ stays `tested`; first CI call must measure
   get-by-upc envelope, sku/filter fields, unknown-slug / unknown-SKU answers, template stepIds for type=SKU.
3. Spec §Design tool table: `getUpcByCode` → `getUpcByUpc` (contract name), and the step-id mapping above, to be
   reflected in the spec (Stage 4).
4. EKS pytest not run here (see "Not run"); compare by failing LIST against origin/ci when credentials are back (T-8).
5. Pre-existing reds on origin/ci in touched modules (same list on the branch): `test_s3_w4_pack::test_the_finished_pack_
   is_reproducible_from_the_generator`, `test_s3i_gen_platform::test_the_dispatcher_targets_every_published_route_workflow`,
   `test_wl_orders_library_defs::test_regenerated_workers_need_no_new_definition_of_this_family`, 7 in `test_s1_w1_pack`.
6. **origin/ci moved during this stage** (c061e2c3 → ebbc08e2: #2053 INC-02.3 hand-off standard in W4, #2414 INC-06.1 W1 fields + voucher_code, #2409 INC-15.2, HR-07b). Before the MR: merge origin/ci once (skill §7, `jmerge.py` on the W4 / W1 packs, overlay + draft), re-run `build.sh` + `e_w1.py` on the new base (the W1 fields row / W1-01 patch bump go on top of ci's new versions), then golden, the version pins above and the compare. Not done here (no commit in this stage).
