# Professional Certification — Capstone Project Template

> **Duration:** 2 weeks (Weeks 5–6 of bootcamp)
> **Effort:** Full-time (~80 hours)
> **Deliverables:** Working system + documentation + presentation
> **Assessment:** Panel review (2 instructors + 1 industry mentor)

---

## Project Selection

Choose ONE domain from the approved list (first-come-first-served within cohort):

| # | Domain | Complexity | Data Sensitivity | Multi-Agent? |
|---|--------|-----------|-----------------|--------------|
| 1 | Inventory Anomaly Detection (retail) | High | Confidential | Yes (3 agents) |
| 2 | Supplier Contract Risk Assessment | High | Restricted | Yes (debate pattern) |
| 3 | Employee Onboarding Automation (HR) | Medium | Restricted | Yes (PEC pattern) |
| 4 | Customer Churn Prediction + Intervention | High | Confidential | Yes (ensemble) |
| 5 | Regulatory Compliance Monitoring (pharmacy) | High | Restricted | Yes (3 agents) |
| 6 | Internal Knowledge Q&A System | Medium | Internal | Optional |

---

## Mandatory Components

Your capstone MUST include ALL of the following:

### 1. Multi-Agent Orchestration
- Minimum 2 agents (3 recommended)
- At least one pattern from: PEC, debate, routing, ensemble
- Clear role separation with documented responsibilities
- Error handling: retry, fallback, human escalation paths
- Cost optimization: demonstrate model mix strategy

### 2. RAG Integration
- Knowledge base with ≥ 50 documents relevant to your domain
- Chunking strategy documented and justified
- Citation tracking: 100% of AI outputs reference source documents
- Retrieval evaluation: measure precision@5 and recall@10
- Freshness mechanism: how stale documents are detected and refreshed

### 3. Governance Framework
- Risk assessment: ≥ 5 identified risks with mitigations
- Policy rules: ≥ 3 executable policy rules in DSL format
- Redaction policies: identify and implement PII handling for your domain
- Delegation levels: assign and justify for each agent action
- Audit trail: every AI decision logged with context and rationale
- Responsible AI Checklist: complete for your system

### 4. Evaluation Harness
- Golden dataset: ≥ 50 examples (input + expected output + metadata)
- 3 evaluation dimensions (e.g., accuracy, safety, cost)
- At least 1 LLM-as-judge evaluator
- CI integration: evaluation runs on every code change
- Baseline + improvement: demonstrate measurable quality gain

### 5. Observability
- OpenTelemetry traces for all agent interactions
- 5 custom metrics (domain-specific)
- 3 alerts with clear escalation paths
- Operator dashboard (Grafana or equivalent)
- Incident response: documented playbook for top 3 failure modes

### 6. Cost Optimization
- Cost breakdown: per-agent, per-tool, per-query
- At least 1 optimization implemented (caching, model routing, batching)
- ROI projection: cost of system vs. value delivered
- Per-tenant cost attribution (if multi-tenant)

---

## Deliverables

### Week 5: Implementation

| Day | Deliverable | Checkpoint |
|-----|-------------|-----------|
| Mon | Architecture document + domain analysis | Instructor review |
| Tue | Agent design + RAG pipeline | Working retrieval demo |
| Wed | Multi-agent orchestration + tools | End-to-end flow works |
| Thu | Governance framework + policies | Policy rules execute |
| Fri | Evaluation harness + golden dataset | Eval runs, baseline recorded |

### Week 6: Polish + Presentation

| Day | Deliverable | Checkpoint |
|-----|-------------|-----------|
| Mon | Observability + cost optimization | Dashboard live |
| Tue | Integration testing + bug fixes | All tests green |
| Wed | Documentation + CASAN self-assessment | Score ≥ 4.0 |
| Thu | Presentation preparation + dry run | Peer feedback |
| Fri | **Final presentation (15 min + 10 min Q&A)** | Panel assessment |

---

## Assessment Criteria

### Technical Quality (40%)

| Criterion | Excellent (9-10) | Good (7-8) | Adequate (5-6) | Insufficient (<5) |
|-----------|-----------------|------------|----------------|-------------------|
| Architecture | Clean separation, scalable, well-documented | Functional, minor issues | Works but fragile | Broken or missing components |
| Code quality | Production-ready, tested, typed | Good with minor gaps | Functional but untested | Buggy, no tests |
| Multi-agent | Sophisticated patterns, clear value-add | Working orchestration | Basic coordination | Single agent or broken |
| RAG | High-quality retrieval, citations, freshness | Working with good precision | Basic retrieval works | Broken or irrelevant results |

### Governance Compliance (25%)

| Criterion | Excellent (9-10) | Good (7-8) | Adequate (5-6) | Insufficient (<5) |
|-----------|-----------------|------------|----------------|-------------------|
| Risk assessment | Comprehensive, realistic, well-mitigated | Good coverage, minor gaps | Basic risks identified | Missing or superficial |
| Policy rules | Executable, well-tested, domain-appropriate | Working rules, minor gaps | Basic rules exist | Missing or non-functional |
| Audit trail | Complete, tamper-evident, queryable | Functional logging | Basic logging | Missing |
| CASAN score | ≥ 4.5 | ≥ 4.0 | ≥ 3.5 | < 3.5 |

### Evaluation Rigor (20%)

| Criterion | Excellent (9-10) | Good (7-8) | Adequate (5-6) | Insufficient (<5) |
|-----------|-----------------|------------|----------------|-------------------|
| Golden dataset | 100+ examples, diverse, well-annotated | 50+ examples, good quality | 50 examples, basic | < 50 or poor quality |
| Metrics | 4+ dimensions, statistical rigor | 3 dimensions, solid | 3 dimensions, basic | < 3 or meaningless |
| CI integration | Automated, blocking, trend tracking | Automated, non-blocking | Manual execution | Missing |
| Improvement | Measurable gain with evidence | Some improvement shown | Baseline established | No measurement |

### Communication (15%)

| Criterion | Excellent (9-10) | Good (7-8) | Adequate (5-6) | Insufficient (<5) |
|-----------|-----------------|------------|----------------|-------------------|
| Documentation | Comprehensive, clear, well-structured | Good coverage, readable | Basic docs exist | Missing or unclear |
| Presentation | Engaging, clear, handles Q&A well | Solid, covers key points | Adequate, some gaps | Unclear or incomplete |
| Peer review | Insightful feedback given to others | Helpful feedback | Basic participation | No participation |

---

## CASAN Self-Assessment Requirement

Run `python scripts/casan-assess.py` against your project directory. Target: ≥ 4.0 average, no axis below 3.0.

If your project scores below 4.0, you must document:
- Which axes are below target
- What would be needed to reach 4.0
- Why the gap exists (time constraint, scope limitation, etc.)

---

## Submission

1. **Code:** Branch `capstone/{your-name}/{domain}` on internal GitLab
2. **Documentation:** `docs/capstone/{your-name}/` directory containing:
   - `architecture.md` — System design document
   - `governance.md` — Risk assessment + policy rules + checklist
   - `evaluation.md` — Golden dataset description + metrics + results
   - `cost-analysis.md` — Cost breakdown + optimization + ROI
   - `presentation.pdf` — Slide deck (15 slides max)
3. **Demo:** 5-minute live demo during presentation (pre-recorded backup acceptable)

---

## Passing Criteria

- Overall score ≥ 75% (weighted across 4 dimensions)
- No dimension below 50%
- CASAN self-assessment ≥ 4.0
- All mandatory components present (even if basic)
- Presentation delivered within time limit
- Peer review participation complete (≥ 2 reviews given)
