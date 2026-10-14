# Cost Optimization Runbook

> WS 3.5 — On-call reference for cost optimization alerts.
> Mirrors Phase 1 ws-1.8 on-call runbook style.

## Alert: Token Budget Hard Limit Exceeded

**Dashboard**: AgentOps — Cost Optimization → Budget Limit Rejections

**Symptoms**: Requests being rejected with `BudgetExceededError`

**Check**:
1. Identify affected entity: `SELECT * FROM agent_token_budget WHERE tokens_used >= hard_limit`
2. Determine if legitimate spike or misconfiguration
3. Check if budget was recently changed

**Actions**:
- **Temporary relief**: Increase hard_limit for affected entity (requires L2 approval)
- **Root cause**: Check if agent is in a loop or user is abusing API
- **Escalation**: If tenant-level budget hit → notify account manager

---

## Alert: Prompt Cache Hit Rate < 20%

**Dashboard**: AgentOps — Cost Optimization → Prompt Cache Hit Rate

**Symptoms**: Cache not providing expected savings

**Check**:
1. Verify cache is running: check application logs for `agentops.cost_optimization.prompt_cache`
2. Check if TTL is too short for workload pattern
3. Check if PII opt-out is rejecting too many prompts

**Actions**:
- **Increase TTL** if prompts are stable over longer periods
- **Increase max_size** if eviction rate is high
- **Review PII detection** — false positives may be blocking cacheable prompts

---

## Alert: Batch Queue Depth > 80% max_queue_size

**Dashboard**: AgentOps — Cost Optimization → Batch Queue Depth

**Symptoms**: Backpressure errors, requests being rejected

**Check**:
1. Check flush interval and batch_size configuration
2. Verify downstream processor is healthy
3. Check for sudden traffic spike

**Actions**:
- **Immediate**: Manual flush via admin API
- **Short-term**: Increase max_queue_size or decrease flush_interval
- **Long-term**: Scale batch processor workers

---

## Alert: Cost Per Run Spike > 2x Baseline

**Dashboard**: AgentOps — Cost Optimization → $/Successful Run Trend

**Symptoms**: Unexpected cost increase

**Check**:
1. Check routing tier distribution — is premium tier usage spiking?
2. Check if A/B router kill-switch was activated (forces baseline = more expensive)
3. Check context compression — are prompts growing without compression?

**Actions**:
- **Verify routing**: Ensure adaptive router is not defaulting to premium
- **Check fine-tuned models**: If offline, traffic routes to expensive baseline
- **Review token budgets**: Ensure limits are enforced

---

## Alert: Context Compression Ratio > 0.9

**Dashboard**: AgentOps — Cost Optimization → Context Compression Ratio

**Symptoms**: Compression not effective, tokens still high

**Check**:
1. Verify compressor is being called in the request path
2. Check if messages are too short to benefit from compression
3. Check window_size configuration

**Actions**:
- **Reduce max_context_tokens** to force more aggressive compression
- **Increase window_size** to keep more recent messages uncompressed
- **Review summarizer quality** — may need LLM-based summarizer upgrade

---

## Escalation Matrix

| Severity | Response Time | Escalation |
|----------|--------------|------------|
| P1 (budget blocking production) | 15 min | AgentOps on-call → Platform Lead |
| P2 (cost spike > 3x) | 1 hour | AgentOps on-call → FinOps |
| P3 (cache degradation) | 4 hours | AgentOps on-call |
| P4 (informational) | Next business day | Ticket |

---

## Quarterly Review Checklist

- [ ] Run `python scripts/cost-review-quarterly.py` and review output
- [ ] Compare cost per run vs previous quarter
- [ ] Review token budget utilization — adjust limits if needed
- [ ] Check A/B test results — promote fine-tuned if cost-effective
- [ ] Review cache hit rate trends — tune TTL/size
- [ ] Update this runbook with new learnings
