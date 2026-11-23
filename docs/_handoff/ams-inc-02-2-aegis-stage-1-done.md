# ams-inc-02-2-aegis — Stage 1 done (aegis)

> Agent A1 · 2026-11-23 · nothing committed / pushed, no MR, no GitLab comment.

## Worktree
- Path: `~/Workspaces/work/agentos/aegis-wt-pim-portal`
- Branch: `feat/ict-pim-portal-read`, from `origin/main` **4cb1eb51**. The prompt named f106c21b; `origin/main` had moved
  on by 10 commits (aegis#352, console prices, nothing under `kong-routes/apis`). f106c21b is an ancestor.

## `git diff --stat origin/main` (+ 4 new untracked files)
```
 docs/guide/api/expose-api-as-tool.md               |  3 +-
 kong-routes/README.md                              |  3 +-
 kong-routes/apis/ict-bff-before-order/openapi.yaml | 56 +++++++++++++++++++++-
 kong-routes/apis/ict-bff-before-order/tools.yaml   | 23 ++++++++-
 kong-routes/tests/data_class_test.py               |  3 +-
 kong-routes/tests/ict_product_read_test.py         | 28 ++++++++++-
 new: kong-routes/apis/ict-pim-portal/{api,openapi,tools}.yaml
 new: kong-routes/tests/ict_pim_portal_read_test.py
```

## Tools (exactly as built; matches the BOUNDARY CONTRACT)
| Server.tool | Operation | Args | response.select |
|---|---|---|---|
| `ict-product-read.getProductAttributes` | GET `/api/bff-before-order/v1/public/product/attribute` | `slug` (query, required; raw `<category>/<slug>?sku=<SKU>`, the template urlquery-encodes it to `%3Fsku%3D`, so the model must NOT pre-encode it), `channel` (header `order-channel`, enum [web] → "1", default web) | `{skuCode:data.image.skuCode,productType:{code:…,name:…},groups:data.attributeItem.#.{groupName,attributes:attributes.#.{propertyName,displayName,values:normalizedValue.#.{value,displayValue}}}}` |
| `ict-pim-portal-read.getSkuBySku` | GET `/api/product/sku/get-by-sku` | `sku` (query, required) | `{sku,refSKU,upc,productId,isActive,attributeValues[].{propertyName,propertyDisplayName,value,name,unit}}` |
| `ict-pim-portal-read.getUpcByUpc` | GET `/api/product/upc/get-by-upc/{upc}` | `upc` (path, required) | `{productId,upc,name,isPublished,isActive,categories[].{uniqueId,level},attributeValues[].{…,productUnitId}}` |
| `ict-pim-portal-read.getSkusByProductId` | GET `/api/product/sku/filter` | `productId` (query, required); `fixed` skipCount=0, maxResultCount=50 | `{totalCount,items[].{id,sku,name,isActive,type}}` |
| `ict-pim-portal-read.getSpecTemplate` | GET `/api/attribute/template` | `type`, `stepId`, `categoryUniqueId`, `subCategoryUniqueId` (query, required); `upc` (query, optional) | bare array `#.{displayName,componentType,items[].{propertyName,label,type,groupName,list[].{propertyName,label,type,groupName}}}` |

- PIM portal answers are **bare JSON** (no envelope), as the owner files show; the BFF answer is wrapped (`data.`).
- Every PIM select leaves out creationBy / lastModificationBy, all timestamps, option.*, taxonomies, measures, oldAttributeValues,
  rootCategories, reason and acceptedStatus. Server `dataClass: [internal]`; the comment notes that the upstream has employee
  names and the selects cut them. `data_class_test` now has internal 27 → 28.
- Delegation: `readOnly: true, credential: user-token, kind: business`. auth `lc-sso-user`, tenants `[fsh]`, owner line-ict.
- I checked the selects offline with the real gjson 1.18 (from the local Go module cache) against the owner structure files.
  I printed only shapes, no values. getProductAttributes: 28 KB → 13 KB. getSkuBySku: 57 KB → 14 KB, 99 values.
  getSpecTemplate: 604 KB → 18 KB. getUpcByUpc and filter were checked for shape only, because there is no owner file for them.

## Upstream status: BLOCKING for deliver
No file in the aegis repo names a pim-portal route or host. I grepped `pim-portal`, `productportal`, `pim.` and found nothing.
I wrote no host. I followed the `lc-app-delivery-service` precedent: `upstreams:` has only a commented `ci:` placeholder, plus
`upstreamsPaused: "CI Kong route of pim-portal not known yet …"`. Because of that, `build ci` emits no route, tool or host for
`ict-pim-portal` (verified: 0 hits in build/ci/kong.yaml, no mcp/ict-pim-portal-read.yaml).
**Owner / line-ict / DevOps must give** the ICT CI Kong route of pim-portal (Catalyst gateway-routes). After that: add `ci:`,
delete `upstreamsPaused`, then run A0 (no token, unsigned token) and record it in the openapi header. Until then the AgentOS
workflow stays `tested` on mocks.

## Tests
- Lint: `cd kong-routes && uv run --no-project --with pyyaml python scripts/build.py lint` → `34 API(s), 160 tool(s) … ok`, rc 0
  (the build.py path is `kong-routes/scripts/build.py`, not the repo root). `build ci` and `build prod` both rc 0.
- New file `tests/ict_pim_portal_read_test.py`: 13 tests, OK. It checks exactly 4 GET tools and 4 spec paths with only `get`.
  It checks that the Kong operation allowlist (`build.operations`) matches none of POST upc, PUT upc/confirm|confirm-bulk|reject|
  cancel-pending, POST upc/update-hot|fix-wrong|check-wrong|fix-wrong2, GET sku/{id}, attribute/filter, attribute/detail/{id}.
  It also checks that no tool has a POST/PUT/PATCH/DELETE operation and that no select has the cut fields. Contract keys, URLs,
  fixed paging, paused upstream, delegation and description guidance are pinned too. A mutation that added POST upc/fix-wrong
  turned 4 tests red; after the restore the file is green again.
- `ict_product_read_test.py`: 4 tests, OK (+1 test pinning the getProductAttributes select, args and URL). `data_class_test.py`: 19, OK.
- Full suite (every `tests/*_test.py` except `*_kong_test.py` / `pre_function_test.py`, as the build job runs it): 769 tests
  (baseline 755). The clean origin/main failure list is **identical** before and after: 1 FAIL
  (`deliver_in_cluster_test Copy.test_only_scripts_platform_and_the_build_of_the_env`) + 10 ERROR (`egress_access_test` 8:
  `Paused…` ×3 env, `Wiring…` ×5; `proxy_catalog_test` 2: `DeliverPassesTheCatalog…`). **0 new failures.**
- Secret / host scan of the diff and the new files: no key, token, IP, `*.frt.local` host, or digit run of 9 or more.

## Deviations / open issues
1. **`type` / `stepId` have no enforced enum.** aegis lint allows `enum` only on body and header args (`build.check_arg_kind`).
   The enum is declared in `openapi.yaml` and listed in the arg description; the portal checks the value. A test pins this. If an
   enforced enum is needed, aegis needs a generator change (query enum), which is out of this scope.
2. **maxResultCount is fixed at 50**, not "default 50, max 50": a query arg cannot have a default or a max. skipCount is fixed at 0.
3. **getSpecTemplate returns a bare array** (per the contract). If the upstream ever answers 2xx with an empty body, a path-form
   select becomes "success" (README note). Low risk: the portal answers `[]`.
4. **Not measured yet:** the get-by-upc envelope (assumed bare like get-by-sku) and the sku/filter item fields (from the
   UpcSkuDto description in the spec). Check both on the first CI call.
5. The contract name `getUpcByUpc` is used. The spec §Design table still says `getUpcByCode`, so the spec table should be aligned.
6. Catalyst entry of pim-portal: not looked up (TODO(owner) in api.yaml / openapi.yaml).
7. The README and expose-api-as-tool tables were updated with the new server and the new capability of ict-product-read.
