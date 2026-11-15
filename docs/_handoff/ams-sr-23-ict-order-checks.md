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

## SR-23.3 design review (#2085, 2026-11-15, nhánh `feat/2085-ams-sr-23-3-einvoice-check` từ `origin/ci` c38b1331)

1. **Gap + evidence.** `wf_ams_sr_02_1` 2.0.2 still reads HĐĐT (s01h_lookup_keys, s01i/s01j ict-einvoice-read, s01k/s01l
   dates, `einvoice_*` in s01n). Real contract = aegis `origin/main` 2628434 `kong-routes/apis/ict-einvoice-integration-api/tools.yaml`:
   `getEInvoiceByTransCode` / `getTempEInvoiceByTransCode` (arg `orderCode` → query `TransCode`, `DataType=json`), select
   `transactionCode, form, symBill, numBill, typeBill, invoiceType (1/2/3/4), delaySign (0/2), invoiceDate, status, statusCQT,
   sellerTaxNumber, shopCode, total, buyerTaxNumber, buyerCompany` — buyer MST + company only for a company invoice (!212/!215 D1).
   FIS answers 403 both for "no invoice" and errors ⇒ an error is never «chưa cấp». Console grant of ict-einvoice-read to
   UC-AO-001 is revoked now: the gateway answers 403 `UC-AO-001 not allowed on tools ict-einvoice-read`, which
   `tools/mcp_gateway_deny.py::gateway_refusal` raises as `Cổng MCP từ chối … (HTTP 403). Lý do từ cổng: …`; for_each only
   propagates login waits, so it is a per-item error ⇒ must surface as «chờ cấp quyền Console», never silent.
2. **Invariants (one source).** HĐĐT reads + texts MOVE from SR-02.1 (→ 2.1.0, bindings `SR-02.1#1` without
   ict-einvoice-read, draft row regenerated by the real generator) into fragment `wf_ams_sr_23_3`; OMS step labels =
   `ams_oms_employee_steps`; error reasons = `ams_tool_error_labels` 1.1.0 (+ `match` column: a gateway reason row
   «not allowed on tools» ⇒ «chờ cấp quyền Console», + `(HTTP nnn)` code) read by SR-23.2 and SR-23.3; the sheet's
   Bước 4.1 field lists = NEW table `ams_ticket_required_fields` read by both s00b (SR-23.2 → 1.2.1, labels unchanged).
3. **Approach.** As SR-23.2: only the order code blocks; OQ-3 «đọc dữ liệu + hỏi lại» (missing fields ⇒ still read,
   conclusion «chưa đủ thông tin» + ask-back); OQ-4 analogue: order not completed (status ∉ {3,4,5} = FullReturn /
   Completed / PartialReturn, enum ict-be-rsa-v2 `order-button.enum.ts:6-7`) ⇒ «không đối chiếu: đơn chưa hoàn tất»,
   HĐĐT still read and shown; requester's invoice number / date compared to the read invoice (đạt / không đạt / không đối chiếu + lý do).
4. **Done = measured by:** golden `wf_ams_sr_23_3` strict 1.0 (every SR-02.1 HĐĐT case carried over with an identical
   HĐĐT text — port check — + grant-revoked / OQ-3 / OQ-4 / mismatch cases), `_broken` exits 1; W1 routing matrix
   (FADS HĐĐT → SR-23.3, TADS HĐĐT still SR-22.3, no steals) red when the rows are reverted; EKS related set = clean
   `origin/ci` red list; independent review + delta re-review.
