# Foundation Lab 1: AI Tools Usage in Enterprise Context

> **Module:** A — AI Tools Usage
> **Duration:** 45 minutes
> **Difficulty:** Beginner
> **Prerequisites:** Access to AgentOps dev environment (kind cluster running)

---

## Scenario

You are a new engineer joining the AgentOps team at FPT. Your first task is to familiarize yourself with the platform by creating a simple document-processing workflow using the AI Builder Copilot. The workflow should: (1) accept a PDF invoice, (2) extract key fields (vendor, amount, date, invoice number), (3) validate the extracted data against business rules, and (4) output a structured JSON result.

## Objectives

1. Navigate the AgentOps Builder UI and identify the 5-tier architecture components
2. Use the AI Builder Copilot to generate a workflow from a natural language description
3. Refine the generated workflow through multi-turn conversation (max 3 turns)
4. Identify the delegation level appropriate for this workflow
5. Run a test execution and verify the output

## Dataset

Use the sample invoices provided at `services/tests/fixtures/sample_invoices/`:
- `invoice_001.pdf` — Standard Vietnamese VAT invoice (hóa đơn GTGT)
- `invoice_002.pdf` — English-language vendor invoice
- `invoice_003.pdf` — Edge case: handwritten corrections on printed invoice

## Instructions

### Part 1: Platform Exploration (10 min)

1. Open the AgentOps Builder UI at `http://localhost:3000/builder`
2. Identify and document:
   - Where are domain packs listed? (Architecture tier)
   - Where is the knowledge base accessible? (Data tier)
   - Where are agent types configured? (Agent & Tool tier)
   - Where are workflow templates stored? (Orchestration tier)
   - Where are policies and audit logs? (Governance tier)
3. Take note of the delegation level badge on existing workflows

### Part 2: Workflow Creation via Copilot (20 min)

1. Open the Copilot panel (right sidebar)
2. Enter this natural language description:
   > "Create a workflow that processes PDF invoices. It should extract vendor name, total amount, invoice date, and invoice number. Validate that the amount is positive and the date is not in the future. Output as JSON."
3. Review the generated workflow DSL
4. Provide refinement feedback (example: "Add a step to detect if the invoice is in Vietnamese or English and use the appropriate extraction template")
5. Accept the final workflow when satisfied (should take ≤ 3 refinement turns)

### Part 3: Delegation Level Assignment (5 min)

1. Based on the workflow's risk profile, assign a delegation level:
   - Does it handle PII? (vendor names, amounts)
   - Does it make financial decisions?
   - What is the blast radius of an error?
2. Document your reasoning for the chosen level (L0–L5)

### Part 4: Test Execution (10 min)

1. Use "Test run with AI" feature to execute against `invoice_001.pdf`
2. Verify the JSON output contains all 4 required fields
3. Check the audit log for the test run
4. Verify that citations are present (source document referenced)

## Expected Output

A JSON object per invoice:
```json
{
  "vendor_name": "Công ty TNHH ABC",
  "total_amount": 15000000,
  "currency": "VND",
  "invoice_date": "2026-04-15",
  "invoice_number": "INV-2026-001234",
  "language_detected": "vi",
  "validation": {
    "amount_positive": true,
    "date_not_future": true,
    "all_fields_present": true
  }
}
```

## Rubric

| Criterion | Points | Description |
|-----------|--------|-------------|
| Platform navigation | 2 | Correctly identified all 5 tiers |
| Workflow creation | 3 | Working workflow generated via Copilot |
| Refinement quality | 2 | Meaningful refinement in ≤ 3 turns |
| Delegation level | 2 | Correct level with sound reasoning |
| Test execution | 1 | Successful test run with valid output |
| **Total** | **10** | Pass: ≥ 7/10 |

## Time Budget

| Activity | Minutes |
|----------|---------|
| Platform exploration | 10 |
| Copilot workflow creation | 20 |
| Delegation assignment | 5 |
| Test execution | 10 |
| **Total** | **45** |
