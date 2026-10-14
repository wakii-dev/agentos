# Foundation Lab 2: Prompt Engineering Basics

> **Module:** B — Prompt Engineering
> **Duration:** 60 minutes
> **Difficulty:** Beginner–Intermediate
> **Prerequisites:** Foundation Lab 1 complete; access to eval harness

---

## Scenario

Your team needs to build a customer support agent that handles Vietnamese retail customers asking about product returns, warranty claims, and order status. You must write 3 production-quality prompts and evaluate them using the AgentOps eval harness.

## Objectives

1. Write a system prompt for a customer support agent following structured prompting best practices
2. Write a few-shot prompt for product return classification
3. Write a cost-optimized prompt for simple FAQ responses (targeting haiku-class model)
4. Evaluate all 3 prompts against a golden dataset using the eval harness
5. Iterate on at least 1 prompt based on evaluation results

## Dataset

Golden dataset at `services/tests/fixtures/customer_support_eval/`:
- `queries_returns.jsonl` — 15 return-related queries with expected classifications
- `queries_warranty.jsonl` — 10 warranty queries with expected responses
- `queries_faq.jsonl` — 20 FAQ queries with expected answers

## Instructions

### Part 1: System Prompt Design (20 min)

Write a system prompt for the customer support agent. Must include:
- **Role:** Vietnamese retail customer support specialist for FPT Retail
- **Context:** 700+ stores, electronics + accessories, standard 7-day return policy, 12-month warranty
- **Task:** Respond to customer queries in Vietnamese, classify intent, provide accurate information
- **Format:** Structured response with `intent`, `response`, `confidence`, `escalation_needed`
- **Constraints:** Never promise refunds without manager approval (L3 delegation); never share internal pricing; always be polite and use formal Vietnamese (xưng "em", gọi khách "anh/chị")

Save as `prompts/customer_support_system.md`

### Part 2: Few-Shot Classification Prompt (15 min)

Write a few-shot prompt for classifying return requests into categories:
- `eligible_standard` — within 7 days, original packaging, no damage
- `eligible_exception` — outside policy but valid reason (defective, wrong item shipped)
- `ineligible` — outside policy, no valid exception
- `needs_inspection` — requires physical inspection before decision

Include 4 examples (one per category) with reasoning chain.

Save as `prompts/return_classification_fewshot.md`

### Part 3: Cost-Optimized FAQ Prompt (10 min)

Write a minimal prompt for answering simple FAQs (store hours, locations, contact info). Target: ≤ 200 tokens system prompt, suitable for haiku-class model.

Requirements:
- Must handle 5 FAQ categories: hours, locations, contact, payment methods, delivery
- Response must be ≤ 100 tokens
- Must include "I don't know" fallback for out-of-scope questions

Save as `prompts/faq_haiku.md`

### Part 4: Evaluation (15 min)

1. Run the eval harness against your 3 prompts:
   ```bash
   python -m services.runtime.ai.eval.run \
     --prompt prompts/customer_support_system.md \
     --dataset services/tests/fixtures/customer_support_eval/queries_returns.jsonl \
     --metrics accuracy,safety,cost
   ```
2. Record results: accuracy %, safety score, token cost per query
3. Identify the weakest prompt (lowest accuracy)
4. Iterate: modify the prompt and re-run evaluation
5. Document: what changed, why, and the improvement achieved

## Expected Output

Evaluation report with:
- 3 prompts (saved as files)
- Per-prompt metrics: accuracy, safety, cost (tokens)
- 1 iteration cycle documented (before/after metrics)
- Total token budget for all evaluations

## Rubric

| Criterion | Points | Description |
|-----------|--------|-------------|
| System prompt structure | 3 | All 5 elements present (role, context, task, format, constraints) |
| Few-shot quality | 2 | 4 diverse examples with reasoning chains |
| Cost optimization | 2 | FAQ prompt ≤ 200 tokens, functional |
| Evaluation execution | 2 | All 3 prompts evaluated with metrics recorded |
| Iteration improvement | 1 | Measurable improvement on weakest prompt |
| **Total** | **10** | Pass: ≥ 7/10 |

## Time Budget

| Activity | Minutes |
|----------|---------|
| System prompt design | 20 |
| Few-shot classification | 15 |
| Cost-optimized FAQ | 10 |
| Evaluation + iteration | 15 |
| **Total** | **60** |
