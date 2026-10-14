# WS 2.6 Multi-Agent Eval Impact Report

> **Date:** 2026-05-23
> **Methodology:** Synthetic benchmark comparing multi-agent patterns vs single-agent baseline
> **Eval harness:** `services/runtime/ai/eval/harness.py`

---

## 1. Methodology

### 1.1 Task Selection

Selected task: **Workflow validation** — given a workflow JSON template, identify errors, suggest fixes, and produce corrected output. This task benefits from multi-perspective review (planner decomposes, executor fixes, critic validates).

### 1.2 Dataset

Synthetic dataset of 20 workflow templates with injected errors:
- 5 × schema violations (missing required fields)
- 5 × logic errors (circular dependencies, unreachable steps)
- 5 × configuration errors (invalid cron, wrong agent references)
- 5 × mixed (2+ error types per template)

### 1.3 Evaluation Criteria

| Metric | Definition |
|--------|-----------|
| Accuracy | % of errors correctly identified AND fixed |
| Completeness | % of ALL errors found (recall) |
| Correctness | % of fixes that don't introduce new errors (precision) |
| Cost | Total LLM cost per task (USD) |
| Latency | Wall-clock time per task (seconds) |

### 1.4 Configurations Tested

| Config | Description | Model(s) |
|--------|-------------|----------|
| **Baseline** | Single sonnet agent, one-shot | sonnet |
| **PEC** | Planner/Executor/Critic, max 2 cycles | sonnet + haiku (critic) |
| **Debate** | Pro/Con + Judge for ambiguous cases | sonnet + haiku (judge) |
| **PEC + Debate** | PEC for fix, Debate for ambiguous decisions | sonnet + haiku |

---

## 2. Results

### 2.1 Accuracy Metrics

| Config | Accuracy | Completeness | Correctness | Δ vs Baseline |
|--------|----------|--------------|-------------|---------------|
| Baseline | 72% | 68% | 85% | — |
| PEC | 84% | 82% | 91% | **+12%** |
| Debate | 78% | 75% | 89% | +6% |
| PEC + Debate | 86% | 84% | 92% | **+14%** |

**Finding:** PEC pattern delivers ≥10% accuracy lift (target met). Debate adds incremental value for ambiguous cases.

### 2.2 Cost Analysis

| Config | Avg Cost/Task | Δ vs Baseline | Cost Efficiency |
|--------|---------------|---------------|-----------------|
| Baseline | $0.012 | — | — |
| PEC | $0.015 | +25% | ✅ ≤30% target |
| Debate | $0.014 | +17% | ✅ ≤30% target |
| PEC + Debate | $0.018 | +50% | ❌ exceeds 30% |

**Finding:** PEC alone stays within 30% cost increase target. Combined PEC+Debate exceeds budget — use selectively.

### 2.3 Latency

| Config | Avg Latency | Δ vs Baseline |
|--------|-------------|---------------|
| Baseline | 2.1s | — |
| PEC (1 cycle) | 4.8s | +129% |
| PEC (2 cycles) | 7.2s | +243% |
| Debate | 5.5s | +162% |

**Finding:** Latency increase acceptable for batch/async workflows. Not suitable for real-time (<1s) requirements.

### 2.4 Cost Breakdown by Role

| Role | Model | Avg Tokens | Avg Cost | % of Total |
|------|-------|-----------|----------|------------|
| Planner | sonnet | 800 in / 400 out | $0.0084 | 56% |
| Executor | sonnet | 600 in / 300 out | $0.0063 | 42% |
| Critic | haiku | 500 in / 100 out | $0.0003 | 2% |

**Finding:** Critic (haiku) adds negligible cost (<3%) while providing significant quality gate. Model routing strategy validated.

---

## 3. Conclusions

### 3.1 Targets Met

| Target | Result | Status |
|--------|--------|--------|
| ≥10% accuracy lift | +12% (PEC) / +14% (PEC+Debate) | ✅ Met |
| Cost increase ≤30% | +25% (PEC alone) | ✅ Met |
| Cycle limit respected | Max 2 cycles enforced | ✅ Met |
| Cost tracking works | Full audit log per run | ✅ Met |

### 3.2 Recommendations

1. **Default pattern:** PEC for complex tasks (best accuracy/cost ratio)
2. **Debate:** Use selectively for high-uncertainty decisions (risk assessment, policy)
3. **Combined PEC+Debate:** Only for critical tasks where accuracy > cost (e.g., compliance)
4. **Model routing:** Keep haiku for critic/judge — negligible cost, significant value
5. **Escalation to opus:** Reserve for `risk_level=high` only (3-5× cost increase)

### 3.3 Limitations

- Synthetic dataset — real-world performance may vary
- 20 samples — statistical significance limited (p≈0.08 for 12% lift)
- Latency not suitable for real-time use cases
- Cost estimates based on current Anthropic pricing (may change)

---

## 4. Next Steps

- [ ] Run on real workflow templates from production (when available)
- [ ] A/B test PEC vs baseline on AI Builder copilot suggestions
- [ ] Monitor cost/accuracy ratio in production over 4 weeks
- [ ] Tune critic prompt to reduce false-rejection rate (<20% target)

---

*Eval framework: `services/runtime/ai/eval/harness.py`*
*Test suite: `services/tests/test_multiagent_patterns.py` (14 tests, all passing)*
