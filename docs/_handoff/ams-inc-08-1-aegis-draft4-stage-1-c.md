# ams-inc-08-1-aegis draft 4 — Stage 1-c: tool side of T-11 (ict-order-read contract to AD-20 / AD-21)

> Spec `docs/specs/ams-inc-08-1-aegis.html` (draft 4) · worktree `tmp/wt-1790`, branch `feat/1790-inc-08-1-explicit-result`. Nothing committed, pushed or stashed.

## Files changed (only these)

| File | Change |
|---|---|
| `tools/mcp_mock/fixtures/ict-order-read.json` | output_schema extended to the AD-20 allowlist (+ AD-21 `details`); records 0800–0805 extended, 0806–0808 new; `_comment` +2 entries (draft-4 contract, cases); tool description mentions the new data. `verified_against: 2026-11-03` kept; the `_comment` says the draft-4 fields are UNVERIFIED until the aegis MR (T-10) is delivered. |
| `services/runtime/workforce_seed/packs/library-ict-sales.json` | pack 1.0.0 → **1.1.0**. `mcp_ict_order_read_get_order_by_order_code@1.0.0` kept **byte-identical** (W2 pack pins it; the installer refuses a changed definition under the same version). **New `@1.1.0`** = same definition + outputs `totalCustomerDepositedAndPaid` (number, after `totalCustomerDeposit`) and `omsPayments` (array, last); mission text updated. `infer_bump` = `minor`. |
| `docs/specs/_tools/dwf_catalog.py` | the `ict-order-read` row's output text (same single line; file stays 500 lines as on HEAD). `dwf_server_notes.py` unchanged. |
| `services/tests/test_ict_sales_library_defs.py` | 7 → 17 tests (both versions, AD-20/21 schema, amounts, join, reconcile cases, 0808). |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `mcp-tool-contracts.html` | regenerated (generators in `docs/integrations/_tools/`). NB they were already stale on HEAD (other merged work: W1-03, HR tools …) — the diff carries that too. |

## New contract (all keys optional + nullable, AD-14; every object `additionalProperties: false`)

- top: `totalCustomerDepositedAndPaid` number · `omsPayments[]` = `{paymentCode, total (← paymentAmount, AD-19), paymentType, paymentStatus, paymentDate}` (all string except total)
- `payments[]`: + `onlineStatus`, `onlinePartner` (string)
- `payments[].methods[]`: + `paymentRequestCode` (string), + **`details[]` = `{amount number, createdDate string, transactionVendor string}`** (AD-21, one object per detail; a missing field is absent inside its object). `amount[]` (number array) unchanged. No separate createdDate/transactionVendor arrays.

## Mock cases (synthetic; paid = total − remainingAmount; no 9–19-digit run)

| Code | Gateway payments | OMS (`omsPayments`) | Σ paid / Σ owing | Expected decision | Reconcile |
|---|---|---|---|---|---|
| 0800 default | PAY-MOCK-0800 paid 1 990 000, transfer, every nested key | same | 1 990 000 / 0 | paid | match |
| 0801 | PAY-MOCK-0801 paid 2 390 000 = cash 390 000 (no transactionVendor) + transfer 2 000 000 | same | 2 390 000 / 0 | paid | match |
| 0802 | PAY-MOCK-0802 unpaid, remaining 3 120 000, methods [] | same code 3 120 000, "Chờ thanh toán" | 0 / 3 120 000 | not_paid | match |
| 0803 | `{}` | — | — | degrade "không tìm thấy đơn" | — |
| 0804 | `payments` + `omsPayments` absent | absent | — | degrade "chưa có giao dịch" | — |
| 0805 | A paid 1 000 000 = cash 600 000 + voucher 400 000; B unpaid 4 990 000 | same 2 codes/amounts | 1 000 000 / 4 990 000 | partly_paid | match ×2 |
| 0806 | PAY-MOCK-0806 paid 2 590 000 (e-wallet) | same code **2 500 000** | 2 590 000 / 0 | paid | **mismatch** (2 590 000 vs 2 500 000) |
| 0807 | PAY-MOCK-0807 paid 1 500 000 (order total 2 000 000) | PAY-MOCK-0807 1 500 000 + **PAY-MOCK-0807X 500 000** | 1 500 000 / 0 | paid (current rules — OQ-10 if a missing-on-gateway row should change it) | match + **only OMS** (missing on gateway side) |
| 0808 | PAY-MOCK-0808 isPayment false, **remainingAmount null**, total 1 290 000 | same 1 290 000 | paid "chưa có" (null) / owing "chưa có" | not_paid (isPayment != true) | match |

`totalCustomerDepositedAndPaid` = Σ paid for 0800–0805 and 0808 (0); it follows **OMS** for 0806 (2 500 000) and 0807 (2 000 000). 0808 uses `null` (not an absent key) so the `remainingAmount` column exists — an all-rows-absent column makes s01b fail loud (stage-1 T-0 note).

## Gate outputs

- `validate_fixture(..., expected_key='ict-order-read')`: `validate_fixture OK`; 9–19 digit runs: `[]`.
- `scripts/pack_lint.py …/library-ict-sales.json --json`: `"ok": true`, `findings: []`, exit 0.
- `ruff check` on the test + `dwf_catalog.py`: `All checks passed!`
- `wf_readiness.py --workflow wf_ams_inc_08_1`: `0 missing · 4 unknown · 17 ok · exit 2` (4 unknown = no endpoint export/DB registry). HEAD baseline (git archive): `0 missing · 5 unknown · 16 ok` ⇒ better (verified_against).
- pytest, run directly with `--noconftest -o addopts=''` (no DB started): `test_ict_sales_library_defs.py` **17 passed**. Wider mock/catalog/library/doc/W2 set (20 files): `2 failed, 976 passed, 10 skipped, 24 errors`. Errors = missing PG fixtures only. The 2 failures are **pre-existing on HEAD** (checked in a git-archive copy): `test_dwf_pack_from_template::test_fifteen_drafts_cover_every_template_row` (KeyError 'source_ref') and `test_mcp_tool_contracts_doc::test_build_is_deterministic…` (stale doc — now passes after regeneration: doc tests 10 passed).

## For the next stage (T-12, W2 pack owner)

- Pin `mcp_ict_order_read_get_order_by_order_code` **1.1.0** in the W2 pack/draft to read `omsPayments` / `totalCustomerDepositedAndPaid`; `@1.0.0` stays for the merged pack.
- Golden cases above; 0806/0807 for R-9, 0808 for AD-18. Joins: 0801 (cash+transfer), 0805A (cash+voucher); cash details have no `transactionVendor` ⇒ "chưa có".
- Rerun both generators after the W2 pack changes (workflow-use columns).
