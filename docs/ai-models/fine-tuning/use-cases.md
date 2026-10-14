# Fine-Tuning Use Cases — WS 3.3

> Status: Pipeline code-complete. Training BLOCKED on FPT AI Factory access.
> `[DEFERRED-INFRA]` — actual training requires GPU compute via FPT AI Factory.

## UC-1: Tax Invoice Extraction

**Target template**: `longchau.tax.v1`

**Objective**: Extract structured invoice fields (Ngày, Số HĐ, Ký hiệu HĐ, Tiền trước VAT, Tiền VAT, MST) from scanned/PDF tax invoices and CQT portal exports.

### Input/Output Schema

```json
{
  "input": {
    "type": "object",
    "properties": {
      "document_text": {"type": "string", "description": "OCR or raw text from invoice"},
      "document_type": {"type": "string", "enum": ["cqt_export", "scan_pdf", "e_invoice"]}
    }
  },
  "output": {
    "type": "object",
    "properties": {
      "ngay": {"type": "string", "format": "date", "description": "Invoice date dd/MM/yyyy"},
      "so_hd": {"type": "string", "description": "Invoice number"},
      "ky_hieu_hd": {"type": "string", "description": "Invoice symbol"},
      "tien_truoc_vat": {"type": "number"},
      "tien_vat": {"type": "number"},
      "mst": {"type": "string", "description": "Tax ID (MST) 10 or 10-3 digits"}
    }
  }
}
```

### Target Metric

| Metric | Sonnet Baseline | Fine-tuned Target |
|--------|----------------|-------------------|
| Field accuracy (exact match) | 87% `[DEFERRED-DATA]` | ≥95% |
| Cost per 1k tokens (USD) | $0.003 input / $0.015 output | ≤$0.0005 input / ≤$0.002 output |
| Latency p50 | 1200ms `[DEFERRED-DATA]` | ≤400ms |
| Latency p95 | 2500ms `[DEFERRED-DATA]` | ≤800ms |

> Baseline numbers are synthetic estimates. `[DEFERRED-DATA]` — real measurement requires production traffic.

### Rationale

- Tax invoice extraction is high-volume (thousands/day across FPTShop + Long Châu chains)
- Structured output with well-defined schema → ideal for fine-tuning
- Cost reduction ≥60% expected (Llama 3.1 8B vs Claude Sonnet)
- Domain-specific Vietnamese financial terminology benefits from specialized training

---

## UC-2: Bank Transaction Categorization

**Target template**: `finance.tax_reconciliation.v2`

**Objective**: Categorize bank transactions into reconciliation categories (matched, gap, logic_error, unissued) and map to internal accounting codes.

### Input/Output Schema

```json
{
  "input": {
    "type": "object",
    "properties": {
      "transaction": {
        "type": "object",
        "properties": {
          "date": {"type": "string"},
          "amount": {"type": "number"},
          "description": {"type": "string"},
          "counterparty": {"type": "string"},
          "reference": {"type": "string"}
        }
      },
      "context": {
        "type": "object",
        "properties": {
          "chain": {"type": "string", "enum": ["fptshop", "longchau"]},
          "bi_records": {"type": "array", "description": "Nearby BI records for matching"}
        }
      }
    }
  },
  "output": {
    "type": "object",
    "properties": {
      "category": {"type": "string", "enum": ["matched", "gap_cqt_only", "gap_bi_only", "logic_error", "unissued"]},
      "confidence": {"type": "number", "minimum": 0, "maximum": 1},
      "matched_bi_record": {"type": "string", "nullable": true},
      "accounting_code": {"type": "string"},
      "reason": {"type": "string"}
    }
  }
}
```

### Target Metric

| Metric | Sonnet Baseline | Fine-tuned Target |
|--------|----------------|-------------------|
| Classification accuracy | 82% `[DEFERRED-DATA]` | ≥92% |
| Cost per 1k tokens (USD) | $0.003 input / $0.015 output | ≤$0.0005 input / ≤$0.002 output |
| Latency p50 | 900ms `[DEFERRED-DATA]` | ≤300ms |
| Latency p95 | 2000ms `[DEFERRED-DATA]` | ≤600ms |

> Baseline numbers are synthetic estimates. `[DEFERRED-DATA]` — real measurement requires production traffic.

### Rationale

- Transaction categorization runs on every reconciliation batch (daily for active chains)
- Classification task with finite label set → strong fine-tuning candidate
- Vietnamese banking terminology + FPT-specific accounting codes → domain specialization needed
- Batch processing possible (non-realtime) → further cost savings with batched inference
