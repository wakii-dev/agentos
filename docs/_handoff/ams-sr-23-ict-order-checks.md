# ams-sr-23-ict-order-checks — Execution Prompt

> Plan: docs/specs/ams-sr-23-ict-order-checks.html · SR-23.2 = issue #2084, branch `feat/2084-ams-sr-23-2-promotion-check`
> (worktree `tmp/wt-2084`) · SR-23.3 = issue #2085, branch `feat/2085-ams-sr-23-3-einvoice-check` (worktree
> `tmp/wt-2085`), both from `origin/ci`. Owner rule 2026-11-14: one use case = one issue + branch + worktree; both edit
> the W2 pack ⇒ fixed order: SR-23.2 merges first, SR-23.3 is rebased onto `ci` after (no blind stacking). Owner approval (2026-11-14): "SR-02.1 originally bundled 3 chains; now
> 9 use cases = 3 chains × (log thao tác, KM, HĐĐT) … khi dựng use case phải căn cứ context business thực tế (tham khảo
> RAI) để ra flow, business, API đúng thực tế: map API nào, điều kiện bị lỗi, thông tin cần check". Coordinator
> authorised running to done.

## Design review (ROOT "T", before code — ≤10 lines)

1. **Gap + evidence.** `wf_ams_sr_02_1` 1.3.0 (FADS) bundles order/payment/thao tác + KM conditions (s01h,s01k–s01o) +
   HĐĐT (s01i,s01j); sheet rows SR-23.2/23.3 (owner sheet dump l.189–195) need own flows: input check → RSA ICT order
   (+ user per OMS step) → Promotion ICT (validity, **updated by**, **excluded programs**, input + **output** conditions)
   / e-invoice → image on ticket → Bước 5 PL ICT1 VanLTB8 / Bước 8. `getPromotionByCode` cuts updateBy, promotionExcludes,
   outputs (aegis `kong-routes/apis/ict-promotion-service/tools.yaml` "Cut: … updateBy*, … outputs"); real DTO has them
   (RAI gitlab:1333 `PromotionDto.cs` l.48–94, `PromotionExcludeDto.cs`, `OutputDto.cs`); no update time exists in the DTO.
2. **Invariants (one source).** KM-condition rules and HĐĐT reads MOVE out of SR-02.1 (2.0.0) into SR-23.2 / SR-23.3 —
   no second copy; OMS step labels (1–8 incl. 8 «Xem chi tiết») = ONE W2 table `ams_oms_employee_steps`, read by SR-02.1
   s01c and both new workflows through `column_derive@1.1.0 replace_by_table`; conclusions → `ams_w2_conclusions` rows
   (PL ICT1 / VanLTB8 as data). Canonical paths: new workflows = overlay `include_workflows` fragments (hand-written
   workflow path of `--finish`); SR-02.1 structure via bindings `SR-02.1#1` + real generator; evidence =
   `table_evidence_image@1.1.0` → `wf_ams_w1_02` (attach + comment after AMS approval); new aegis read = sibling tool
   `ict-promotion-read.getPromotionRulesByCode` (never widen a select, incident !88), agentos first then aegis.
   **Not touched:** `packs/ams-log-trace.json`, log-trace entries of `scripts/e2e/fixtures/pack_goldens.json`.
3. **Approach.** Only the order code blocks (deterministic format); the other sheet fields (mã user, mã/tên CTKM, thời
   gian áp dụng, mong muốn) are detected and listed as "ticket chưa nêu" in the note + ask-back text — a visible note,
   never a heuristic gate (ROOT). Every API refusal = for_each `on_item_error: continue` → resolvable conclusion quoting
   the error; status "không đối chiếu + lý do" whenever the order side has no data.
4. **Done = measured by:** goldens (strict 1.0, every reproduced SR-02.1 KM/HĐĐT case carried over + new cases) and a
   `_broken` golden exiting 1; W1 keyword routing tests (FADS KM → SR-23.2, HĐĐT → SR-23.3, log thao tác → SR-02.1;
   TADS HĐĐT still SR-22.3) red when the rows are reverted; EKS pytest of the related set = clean `origin/ci` red list.

## Stages

Shared pack files ⇒ sequential, one use case per branch. SR-23.2 branch: (1) design review + spec [stage 1];
(2) aegis sibling tool contract + library skill + mock (aegis MR by a sub-agent, separate repo); W2 table
`ams_oms_employee_steps` + conclusion rows + fragment `wf_ams_sr_23_2` + SR-02.1 2.0.0 without the KM steps; W1 rows;
goldens + tests [stage 2 = build done]; (3) docs regen, EKS gate, independent review, scan, MR. SR-23.3 branch: same
for the HĐĐT part, rebased onto `ci` after the SR-23.2 MR merges.
