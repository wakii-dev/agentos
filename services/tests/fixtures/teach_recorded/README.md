# teach_recorded fixtures (T-0, synthetic placeholder)

**Synthetic data only.** Every value in these fixtures was made up (AD-1 in the
`teach-recorded-workflow-e2e` handoff): seller and buyer codes are `SYN-…`, names are
"Khách hàng tổng hợp N" or "Mặt hàng tổng hợp N", and amounts come from a seeded PRNG. No
company, person, tax id or amount is real. Only the column layout is borrowed: the headers
come from `sample_data/`, with no rows copied. "Hà Nội / Đà Nẵng / HCM" appear only as data
values.

When B sends the de-identified real sample files (T-0, still 🟡), they replace this set. The
golden and lane read through the same paths, so a rerun of `rules.md` / `expected/` is all
that changes.

## Contents

| Path | What |
|---|---|
| `einvoice_branch_{a,b,c}.xlsx` | E-invoice portal export, one per branch. It has 3 title rows, 2 blank rows, then the header at row 6, as in the real export. Series `C26TAA/TBB/TCC`, form `1`. The anomalies are cancelled invoices, re-exported duplicates with messy keys, and keys with whitespace or lower case. |
| `bi_sales_detail.csv` | BI sales-detail export, **UTF-16 LE, tab-separated**, with the `sample_data/BI_FPTShop.csv` header. It contains invoices split over 2 lines, amount deltas within and over the 1,000đ tolerance, invoices missing from BI, BI-only invoices, `Trả hàng` and `Đặt cọc` rows, and zero-padded or messy keys. |
| `rules.md` | The rule table (R-9): one Vietnamese sentence, the op with its params, and the rows affected. **Generated** by the script, so do not edit it by hand. |
| `expected/` | `summary.json` (per-rule counts), `einvoice_prepared.csv`, `bi_prepared.csv`, `reconcile_result.csv` (key, left and right amount, `_match`). |
| `generic_warehouse/` | Second, non-tax domain for the R-17 lane: 3 stock exports (`stock_wh_*.xlsx`), `stock_ledger.csv` (UTF-8), its own `rules.md` and `expected/`. |
| `_synth.py` · `build_fixtures.py` | Row generator (pure data) and writer plus expected-output calculator. |

`_match` uses the `reconcile` op vocabulary: `match`, `mismatch`, `missing_right` (left-only,
meaning an e-invoice with no BI row) and `missing_left` (right-only).

## Regenerate

```bash
.venv/bin/python services/tests/fixtures/teach_recorded/build_fixtures.py
```

The script is deterministic: it uses a fixed seed, and the xlsx zip timestamps and core
properties are pinned, so a rerun gives byte-identical files (compare with sha256). The
expected outputs are computed with **plain pandas**, independently of
`services/runtime/operations`. Inputs are read back through `services/runtime/csv_io`, the
same reader the run uses. Note that this reader turns padded numeric text such as
`"0000003 "` in an xlsx cell into the integer 3.
