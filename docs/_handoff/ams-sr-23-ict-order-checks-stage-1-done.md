# ams-sr-23-ict-order-checks — stage 1 done (design review + spec), SR-23.2 branch

> Branch `feat/2084-ams-sr-23-2-promotion-check` (issue #2084, worktree `tmp/wt-2084`), from `origin/ci`.
> Sibling: SR-23.3 = #2085, branch `feat/2085-ams-sr-23-3-einvoice-check` (worktree `tmp/wt-2085`, empty so far).

## Where it stands

- Spec `docs/specs/ams-sr-23-ict-order-checks.html` (R-1…R-9, AD-1…AD-6, T-1…T-6 all ⬜) and the design review
  (ROOT T, ≤10 lines) in `docs/_handoff/ams-sr-23-ict-order-checks.md`. No pack / code change yet.
- aegis: sibling tool `ict-promotion-read.getPromotionRulesByCode` contract fixed in the spec / design review (select
  `{code, updateBy, creationTime, promotionExcludes[{code,name,promotionExcludeType}], outputs[{qualifierCode,
  operatorCode, quantity, minQuantity, maxQuantity, minValue, maxValue, discount, itemCode, categoryCode, brandCode,
  giftCode, couponCode, paymentMethodCode}]}`); the aegis MR is being opened separately (reviewer anh Luân, not merged).

## Next (resume from the branch alone)

1. `cd tmp/wt-2084` (or `bash scripts/gitlab/claim.sh 2084 --spec ams-sr-23-ict-order-checks` on a new machine — it
   re-uses the branch).
2. T-1: append skill `mcp_ict_promotion_read_get_promotion_rules_by_code`@1.0.0 to `packs/library-ict-sales.json`
   (1.4.0 → 1.5.0) + tool in `tools/mcp_mock/fixtures/ict-promotion-read.json` + `docs/specs/_tools/dwf_catalog.py`.
3. T-2/T-3: W2 overlay `include_workflows: ["wf_ams_sr_23_2"]` + fragment
   `packs/authoring/fragments/wf_ams_sr_23_2.json` (template = `wf_ams_sr_22_3` + the KM steps s01h,s01k–s01o of
   `wf_ams_sr_02_1` 1.3.0, moved not copied); SR-02.1 2.0.0 via bindings `SR-02.1#1` + real generator.
4. Gate: `PATH=$PWD/../../.venv/bin:$PATH` for the hook; `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash
   scripts/test-eks.sh <related tests>` vs clean `origin/ci` red list.
