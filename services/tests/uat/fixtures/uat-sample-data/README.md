# UAT Sample Data (Masked Fixtures)

## Overview

These files are **masked copies** of `sample_data/` used for UAT testing.
Sensitive data (tax IDs, company names, addresses) has been replaced with
synthetic values to protect PII during testing.

## Files

| File | Source | Masking Applied |
|------|--------|-----------------|
| `CQT_HDDT_uat.xlsx` | `sample_data/CQT_File1_HDDT.xlsx` | MST → synthetic 10-digit, names → "Công ty UAT …", addresses → generic |
| `CQT_MTT_uat.xlsx` | `sample_data/CQT_File2_MTT.xlsx` | Same masking as HDDT |
| `BI_FPTShop_uat.csv` | `sample_data/BI_FPTShop.csv` | Location normalized to "TP.HCM" |

## Regenerating

```bash
python -m services.tests.uat._mask_data
```

## Using Real Data for UAT

For actual UAT sessions with Finance team:

1. Replace these files with real (or recently-exported) data from CQT/BI portals
2. Ensure date ranges match the UAT test plan (e.g., 1 month of FPTShop data)
3. If data sensitivity is a concern, use data ≥ 6 months old per risk mitigation plan
4. After UAT, **do not commit** real data — revert to masked fixtures

## File Formats

- **CQT HDDT/MTT**: Excel (.xlsx), 5 header rows + column headers + data rows
- **BI FPTShop**: CSV, UTF-16 LE encoding, tab-separated
