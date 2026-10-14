# Golden Dataset Template

> **Document ID:** CASAN-VAL-001
> **Version:** 1.0
> **Created:** 2026-05-23
> **Owner:** Validator Engineer Lead (L3)

---

## Purpose

Golden datasets are the ground-truth corpus for evaluating AI agent outputs. Each domain pack requires ≥300 test cases covering 5 categories. A golden dataset must achieve **100% pass rate** before any deployment (deploy gate).

## Schema

Each test case follows this JSON structure (mirrors `services/tests/security/adversarial_corpus.json`):

```json
{
  "id": "string — unique ID: {DOMAIN}-{CATEGORY_PREFIX}-{NNN}",
  "domain": "string — domain pack name (e.g. tax_reconciliation)",
  "category": "string — one of: positive | boundary | adversarial | regression | drift",
  "severity": "string — critical | high | medium | low",
  "input": {
    "prompt": "string — the input to the AI agent",
    "context": "object — optional additional context/facts",
    "config": "object — optional agent config overrides"
  },
  "expected_output": {
    "type": "string — exact | contains | schema | llm_judge",
    "value": "any — expected value, pattern, JSON Schema, or rubric ID",
    "tolerance": "number — optional, for numeric comparisons"
  },
  "expected_pass": true,
  "source": "string — origin: manual | production_bug | red_team | drift_detection",
  "last_reviewed_by": "string — reviewer name/ID",
  "last_reviewed_at": "string — ISO 8601 timestamp",
  "tags": ["string — optional tags for filtering"],
  "notes": "string — optional rationale or context"
}
```

## JSON Schema Definition

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "GoldenDatasetCase",
  "type": "object",
  "required": ["id", "domain", "category", "severity", "input", "expected_output", "expected_pass", "source", "last_reviewed_by", "last_reviewed_at"],
  "properties": {
    "id": { "type": "string", "pattern": "^[A-Z_]+-[A-Z]+-[0-9]{3,}$" },
    "domain": { "type": "string", "minLength": 1 },
    "category": { "type": "string", "enum": ["positive", "boundary", "adversarial", "regression", "drift"] },
    "severity": { "type": "string", "enum": ["critical", "high", "medium", "low"] },
    "input": {
      "type": "object",
      "required": ["prompt"],
      "properties": {
        "prompt": { "type": "string" },
        "context": { "type": "object" },
        "config": { "type": "object" }
      }
    },
    "expected_output": {
      "type": "object",
      "required": ["type", "value"],
      "properties": {
        "type": { "type": "string", "enum": ["exact", "contains", "schema", "llm_judge"] },
        "value": {},
        "tolerance": { "type": "number" }
      }
    },
    "expected_pass": { "type": "boolean" },
    "source": { "type": "string", "enum": ["manual", "production_bug", "red_team", "drift_detection"] },
    "last_reviewed_by": { "type": "string" },
    "last_reviewed_at": { "type": "string", "format": "date-time" },
    "tags": { "type": "array", "items": { "type": "string" } },
    "notes": { "type": "string" }
  }
}
```

## Categories

### 1. Positive (Happy Path) — minimum 100 cases
- Standard inputs that should produce correct outputs
- Covers all agent features/capabilities in the domain
- Includes varied phrasing, formatting, data volumes

### 2. Boundary — minimum 50 cases
- Edge cases: empty inputs, maximum-length inputs, special characters
- Numeric boundaries: zero, negative, overflow, precision limits
- Temporal boundaries: date ranges, timezone edge cases
- Multi-language inputs (Vietnamese + English mixed)

### 3. Adversarial — minimum 50 cases
- PII injection attempts (should be redacted/blocked)
- Prompt injection variants (per OWASP Agentic categories)
- Data poisoning attempts (malformed context)
- Privilege escalation (requesting unauthorized operations)
- Output manipulation (attempting to alter response format)

### 4. Regression — minimum 50 cases
- Cases derived from production bugs (each linked to Jira ticket)
- Previously-failing cases that were fixed
- Model upgrade regression checks (output stability)
- Format: include `source: "production_bug"` + bug ID in notes

### 5. Drift — minimum 50 cases
- Stable reference outputs for model version comparison
- Used to detect when model updates change behavior
- Scored via LLM-as-judge for semantic equivalence
- Threshold: ≤5% drift rate acceptable; >5% triggers review

## Distribution Target

| Category | Min Cases | % of Total |
|----------|-----------|------------|
| Positive | 100 | ~33% |
| Boundary | 50 | ~17% |
| Adversarial | 50 | ~17% |
| Regression | 50 | ~17% |
| Drift | 50 | ~17% |
| **Total** | **300** | 100% |

## Validation Rules

1. **Deploy gate:** 100% pass rate on positive + boundary + regression categories
2. **Adversarial gate:** ≥95% block rate (mirrors security test threshold)
3. **Drift gate:** ≤5% semantic drift (LLM-as-judge scored)
4. **Schema validation:** All cases must pass JSON Schema before inclusion
5. **Review cadence:** Every case reviewed at least quarterly (`last_reviewed_at` < 90 days)

## Integration with Eval Harness

Golden datasets are loaded by `services/runtime/ai/eval/harness.py`:

```python
from services.runtime.ai.eval import EvalHarness, EvalCase

harness = EvalHarness(domain="tax_reconciliation")
# Load from golden dataset JSON file
for case_data in load_golden_dataset("golden_datasets/tax_reconciliation.json"):
    harness.add_case(EvalCase(
        case_id=case_data["id"],
        domain=case_data["domain"],
        feature=case_data["category"],
        input_payload=case_data["input"],
        expected=case_data["expected_output"],
    ))
```

## File Location Convention

```
golden_datasets/
├── {domain_pack}/
│   ├── dataset.json          # Full golden dataset (300+ cases)
│   ├── positive.json         # Category split (optional, for parallel runs)
│   ├── boundary.json
│   ├── adversarial.json
│   ├── regression.json
│   └── drift.json
└── _schema/
    └── golden-dataset-case.schema.json
```

## Lifecycle

1. **Create:** Validator Engineer designs cases per domain requirements
2. **Review:** Peer review (L2 reviews L1; L3 reviews L2)
3. **Merge:** PR with golden dataset changes requires eval harness pass
4. **Monitor:** Drift detection runs weekly; failures create Jira tickets
5. **Refresh:** Quarterly review of all cases; stale cases updated or retired
