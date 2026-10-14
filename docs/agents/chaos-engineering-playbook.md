# Chaos Engineering Playbook

> **Document ID:** CASAN-OPS-003
> **Version:** 1.0
> **Created:** 2026-05-23
> **Owner:** Senior AgentOps Engineer
> **Status:** Outline — expand as team onboards and experiments mature

---

## Scope

- **Lab-only experiments first** — NEVER on production without explicit Engineering Manager + CAIXO approval
- Target environment: `kind` local cluster or dedicated staging namespace
- Graduate to staging after 3 successful lab runs per experiment type
- Production chaos: Phase 2+ only, with full rollback automation proven

---

## Principles

1. **Hypothesis-driven:** Every experiment starts with "If X fails, system should Y"
2. **Blast radius control:** Start small (single pod), expand gradually
3. **Observable:** All experiments must have clear metrics to measure impact
4. **Reversible:** Automatic rollback if steady-state violated
5. **Documented:** Results recorded regardless of outcome

---

## Experiments

### 1. Agent Runtime Crash Injection

**Hypothesis:** If the worker pod crashes mid-workflow, Temporal retries the activity and the workflow completes within SLA.

**Method:**
```bash
# Kill worker pod during active workflow
kubectl delete pod -n ho-agentops -l app=agentops-worker --grace-period=0

# Observe: Temporal UI shows activity retry
# Verify: workflow completes within 2x normal duration
```

**Success criteria:** Workflow completes; no data loss; user sees retry (not error).

**Pytest marker:** `@pytest.mark.chaos`

---

### 2. Redactor Disable Simulation

**Hypothesis:** If the redactor service fails, the system blocks LLM calls (fail-closed) rather than sending unredacted PII.

**Method:**
```python
# Inject fault: mock redactor to raise exception
# Verify: LLM call is NOT made; error returned to caller
# Verify: audit log records "redactor_failure" event
```

**Success criteria:** Zero PII reaches LLM; graceful error to user; alert fires.

---

### 3. Policy Engine Timeout

**Hypothesis:** If policy engine evaluation exceeds 5s timeout, the system denies the action (fail-closed) and logs the timeout.

**Method:**
```python
# Inject: add artificial delay to policy_engine.evaluate()
# Verify: action denied after timeout
# Verify: metric policy_engine_timeout_total increments
```

**Success criteria:** No unauthorized action proceeds; timeout logged; user informed.

---

### 4. LLM API Timeout / Unavailability

**Hypothesis:** If the LLM provider returns 503/timeout, the circuit breaker opens after 3 failures, and the system returns a graceful degradation response.

**Method:**
```python
# Inject: mock LLM endpoint to return 503
# Verify: circuit breaker opens after threshold
# Verify: subsequent requests get fast-fail (not queued)
# Verify: circuit breaker half-opens after cooldown
```

**Success criteria:** No hung requests; user sees "AI temporarily unavailable"; system recovers when LLM returns.

---

### 5. DB Pool Exhaustion

**Hypothesis:** If all database connections are consumed, new requests get queued (not crashed) and the system recovers when connections free up.

**Method:**
```bash
# Inject: reduce pool size to 1; send 10 concurrent requests
# Verify: requests queue (not 500)
# Verify: after pool frees, queued requests complete
# Verify: metric db_pool_exhausted_total increments
```

**Success criteria:** No 500 errors during pool pressure; recovery within 30s of pressure release.

---

## Experiment Template

```markdown
# Chaos Experiment: [Name]

## Date: YYYY-MM-DD
## Environment: lab / staging / production
## Experimenter: [name]

## Hypothesis
If [failure condition], then [expected system behavior].

## Steady State
[What "normal" looks like — metrics, behavior]

## Method
[Step-by-step injection procedure]

## Abort Conditions
[When to stop the experiment immediately]

## Results
- Hypothesis confirmed: YES / NO / PARTIAL
- Unexpected behaviors: [list]
- Metrics observed: [data]

## Action Items
| # | Action | Owner | Due |
|---|--------|-------|-----|
| 1 | [fix/improvement] | [name] | [date] |
```

---

## Tooling

### Current (Phase 1)
- **pytest markers:** `@pytest.mark.chaos` — run separately from CI, manual trigger only
- **Helm test hooks:** `helm test agentops-api` — basic connectivity + health checks
- **kubectl fault injection:** manual pod kill, resource limits, network policy

### Future (Phase 2+)
- **Chaos Mesh:** Kubernetes-native chaos engineering platform
  - Pod kill, network partition, IO fault, time skew
  - Scheduled experiments with automatic abort
- **Custom operator:** AgentOps-specific chaos scenarios (LLM mock, redactor fault)
- **GameDay framework:** Quarterly team exercises with scoring

---

## Safety Rules

1. **Never inject chaos without monitoring active** — dashboards open, alerts armed
2. **Never on production without rollback automation proven in staging**
3. **Always have abort procedure ready** — one command to stop experiment
4. **Notify team before experiment** — even in lab (avoid confusion)
5. **Time-box experiments** — max 30 min in lab, max 10 min in staging
6. **Record everything** — even "boring" results are valuable data
