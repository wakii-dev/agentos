# ams-inc-02-3-aegis — Stage 1 done (T-1, T-1b, T-2, T-3, T-4), 2026-11-17
> Spec `docs/specs/ams-inc-02-3-aegis.html` (draft 3, approved by B 2026-11-17) · issue #2053 · branch `feat/2053-ams-inc-02-3-aegis`.
> Committed and pushed on `feat/2053-ams-inc-02-3-aegis` (MR !606 into `ci`; `Refs #2053`, the issue stays open for T-6 / T-7). Template: `ams-inc-08-1-aegis-*` (aegis move + `require-media-done`).

## What changed
`wf_ams_inc_02_3` 1.0.2 → **1.1.0**: reads the ticket with the runner's PAT, requires an image/clip, reads the FPTShop product page and the CMS
image fields through two NEW aegis servers, and concludes at data level. It no longer calls `fptshop-web` / `cms` (planned mocks that INC-02.1 /
INC-02.2 still use, untouched).

Steps: `s00a_jira_get_issue` → `s00b_media_check` (`has_media`) → `s00c_product_ref` (link → slug, SKU, or nothing) → `s01a_get_products_by_skus`
(only when the ticket gave a SKU and no link) → `s01b_get_product_variant` → `s01c_get_product_images` → `s02a_get_product_description` →
`s02b_facts` (found / web_image / cms, yes|no) → `s03a_detect` (one of `product_unresolved`, `web_image_missing`, `cms_not_published`, `data_ok`) →
`s03b_handoff` (WF-W1-02, any problem) or `s03c_handoff` (WF-W1-04, `data_ok`). No image/clip ⇒ `degraded`, one reason, nothing read, nothing handed over.

## Files
| File | Change |
|---|---|
| `tools/mcp_mock/fixtures/ict-product-read.json`, `ict-product-search.json` | new aegis-shaped mocks (tools `getProductVariant`, `getProductImages`, `getProductDescription`, `getProductsBySkus`); defaults = real answers of 2026-11-17 with placeholder UPC code and image URLs (9+ digit runs trip the fixture PII scan) |
| `services/runtime/workforce_seed/packs/library-ict-product.json` (+ `sync/manifest.json`) | new library, 4 skills `@1.0.0`, one per tool |
| `…/packs/drafts|authoring/ams-w4-channel-integration-check.json`, `…/ams-w4-channel-integration-check.json` | draft + overlay hand-edited, finished pack regenerated (`finished()`), only `wf_ams_inc_02_3`, `mcp_servers`, `_comment` changed; status stays `tested` (AD-12) |
| `docs/specs/_tools/dwf-tool-bindings.json`, `dwf_catalog.py`, `dwf_server_notes.py` | bindings `INC-02.3#0/#1/#2`, two server rows (same line as `ict-payment-read`, file at its LOC budget), notes |
| `infra/eks/mcp-mocks.yaml` | two pods `mcp-mock-ict-product-read` / `-search` (copy of the `ict-order-read` pod) |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_02_3{,_broken}.jsonl` | 17 cases + 1 broken, synthetic |
| `services/tests/test_s3_w4_inc02_3.py` (new), `test_ict_product_library_defs.py` (new) | 36 + 16 tests, red-on-revert of every guard/rule |
| `test_s3_w4_pack.py`, `test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py`, `test_mcp_catalog_aegis_ict_product.py` (new; `test_mcp_catalog_aegis.py` is at its 800-line budget) | 02.3 branch in the held-status test, server sets, aegis wire test of the two servers (incl. the `channel` enum of ict-product-read, aegis !318) |
| `docs/integrations/mcp-tool-contracts.html` | regenerated (`build_mcp_tool_contracts.py`) |
| `docs/integrations/open-questions-hr-ams.md` | SY-01 note |
| `docs/specs/ams-inc-02-3-aegis.html` | AD-7…AD-15, tasks, verification |

## Findings that changed the plan (all in the spec)
- AD-9 as first approved said "drop `get_product_page`": wrong, INC-02.1 / 02.2 call it (and `cms.get_product_config(sku)`). Fixed: new servers, old ones kept.
- AD-12: publishing from the pack would add 02.3 to the W1 dispatcher and widen every published target's inputs across packs (02.3 went from 5 to 46 inputs in a trial run). Kept `tested`; publish is T-7.
- AD-15: the golden caught `s03b_handoff` running on a ticket without image (guard `check_id != 'data_ok'` is true when `s03a` is skipped).
- `${a || b}` is null-coalescing (an empty string is a value): the slug column is `None` when the ticket gave no link.
- Generator drift already on `origin/ci` (not caused here): `wf_ams_inc_09_1`, `wf_ams_inc_18_1` differ between `finished()` and the committed pack, so only the 02.3 parts were merged in. Follow-up: #2257 (workbook rows so the next regeneration keeps 1.1.0).

## Measured on ICT's CI Kong from the VPN, 17/11/2026 (B)
- `product/variant` 400 without `order-channel`, 200 with `order-channel: 1`; fulltext `product-by-skus` 200 with no header and no token (AD-17).
- Unknown slug: variant 404 `BFF_APP_ERROR:00404`; images and description 200 `data: null`; fulltext `[]` (AD-18). The variant read is soft (`on_tool_error: degrade`).

## Verified (offline, `pytest --noconftest -o addopts=""`, venv `tmp/venv312`, py3.12)
- Same test set on a clean checkout of the branch base (`785bb086`) vs this tree, compared by name: **0 new red**; 1 old red fixed (server set of `test_s3_w4_pack`).
- `test_s3_w4_inc02_3` 36 · `test_ict_product_library_defs` 16 · `test_s3_w4_golden` 13 · `test_mcp_tool_contracts_doc` 4 · `test_mcp_mock_catalog` / `test_mcp_catalog_aegis` (PG tests error as on the base).
- `pack_lint` 0 findings on the pack and the library; `check_pack_versions --base origin/ci` rc 0; `ruff` clean; `secret-scan` BLOCK 0 / WARN 0.

## NOT run (needs EKS or the aegis side)
- PG tests (`test_installs_as_tested_and_publishes_only_once_bound`, library install/trial publish), lane `pack_goldens`, deploy, real run on CI (T-6, T-7, tracked in #2053). Re-check of the unmeasured not-found shapes and `web_image` semantics after aegis !317/!318 are live: #2258.
- The aegis MRs (T-5): aegis#315, !317 (`fixed` kind `header`) and !318 (the two APIs, stacked on !317), target `main` (a merge to `main` delivers to CI), pipelines green, waiting for review and merge. Before: no route written. Open: can aegis build the body `{"skus":[sku]}` from one parameter (AD-13); not-found answers (`{}` / `items: []`, CMS-missing `id null`) are read from code, unverified; host via `thinhlink` (Source Other → ICT, CI).
- `docs/integrations/mcp-requirements.*`, `docs/specs/mcp-enabler.html`, `digital-worker-factory.html`: generated from the workbook, not regenerated (as INC-08.1).
- The draft is not reproducible from the workbook (step 2.2 and `INC-02.3#0` need workbook rows).

## Commands
```
python scripts/pack_lint.py services/runtime/workforce_seed/packs/ams-w4-channel-integration-check.json
python scripts/check_pack_versions.py --base origin/ci services/runtime/workforce_seed/packs/ams-w4-channel-integration-check.json services/runtime/workforce_seed/packs/library-ict-product.json
python -m pytest --noconftest -q -p no:cacheprovider -o addopts="" services/tests/test_s3_w4_inc02_3.py services/tests/test_ict_product_library_defs.py services/tests/test_s3_w4_golden.py
```
