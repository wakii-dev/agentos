# Sovereign Stack — Pre-Sales Runbook

> **For:** Sales Engineers, Solutions Architects
> **Version:** 1.0 | May 2026
> **Related:** [Deployment Options](../architecture/deployment-options.html) | [Capability Statement](../marketing/fpt-owned-ai-capability.md)

---

## 1. Positioning the Sovereign Stack

### Elevator Pitch (30 seconds)
"FPT delivers the only end-to-end AI platform built in Vietnam — from GPU infrastructure to industry methodology. Your data stays where you choose, your AI models improve on your data, and you own the outcomes. No vendor lock-in, full regulatory compliance."

### Key Messages
1. **Sovereignty:** Data residency guaranteed — Vietnam, EU, Singapore, or customer premises
2. **Ownership:** FPT owns the platform IP (not renting open-source glue)
3. **Outcomes:** Outcome-based pricing — pay for results, not just compute
4. **Flexibility:** Same platform, 5 deployment options — migrate without re-architecture

---

## 2. Qualifying Questions

Ask these in the first discovery meeting to determine deployment option:

| # | Question | Signal |
|---|----------|--------|
| 1 | Where is your data currently stored? | Data residency requirement |
| 2 | Are you subject to NHNN / banking regulations? | → FPT AI Factory |
| 3 | Do you need GPU for model training or inference only? | Training → AI Factory; inference → FPT Cloud |
| 4 | Do you have existing AWS/GCP infrastructure? | → Hyperscaler option |
| 5 | Is air-gap / zero internet egress required? | → On-premise or AI Factory restricted |
| 6 | How many business units / subsidiaries need access? | Multi-tenant sizing |
| 7 | What is your monthly AI budget ceiling? | Token budget + tier selection |
| 8 | Which processes consume the most manual FTEs? | Domain pack prioritization |
| 9 | Do you have an existing AI/ML team? | Self-service vs. managed preference |
| 10 | What is your compliance audit timeline? | Urgency for EU AI Act / ISO 42001 |

---

## 3. Deployment Option Recommendation Flowchart

```
Q: Data must stay in Vietnam?
├─ YES → Q: Need GPU training?
│   ├─ YES → FPT AI Factory
│   └─ NO  → FPT Cloud (Managed)
└─ NO  → Q: Existing cloud provider?
    ├─ AWS → Hyperscaler AWS
    ├─ GCP → Hyperscaler GCP
    └─ None / Air-gap → On-Premise
```

**Override rules:**
- Banking/insurance (NHNN regulated) → always FPT AI Factory regardless of other answers
- Government/defense → always On-Premise
- Global enterprise with VN subsidiary → Hyperscaler + FPT Cloud hybrid

---

## 4. Technical Objections & Responses

### "We can build this ourselves with LangChain + open-source"

**Response:** You can assemble components, but you'll spend 12–18 months building what AgentOps provides day-1: multi-tenant isolation, policy-driven governance, PII redaction, cost optimization, EU AI Act compliance, and outcome measurement. Our Customer Zero (FPT Retail) took 6 months with a dedicated team — and that's with the platform already built.

### "Why not just use AWS Bedrock / Azure OpenAI directly?"

**Response:** Bedrock/Azure provide model access (our L2). We provide L3 (orchestration, governance, observability) and L4 (methodology, domain expertise). You still need policy enforcement, delegation levels, multi-agent patterns, and domain-specific workflows on top of raw model access.

### "How do we know our data is actually isolated?"

**Response:** Three levels of proof:
1. **Architecture:** Schema-level tenant isolation with row-level security (ADR-0019)
2. **Testing:** Cross-tenant leak tests run in CI (15 tests, always green)
3. **Deployment:** FPT AI Factory option provides physical network isolation + HSM key management

### "What if Anthropic/OpenAI raises prices or goes down?"

**Response:** Our adaptive router (ws-3.5) automatically fails over between providers. Fine-tuned models on FPT AI Factory provide 3–10× cost reduction for high-volume tasks. On-premise option with Llama 3.1 eliminates external API dependency entirely.

### "We're concerned about EU AI Act compliance"

**Response:** Built-in since Phase 3: 4-tier risk classification, Article 9–15 high-risk controls, Annex IV technical documentation generator, post-market monitoring, serious incident reporting (2/10/15-day deadlines), and human oversight modes. System-level compliance — you don't need a separate compliance tool.

### "What about vendor lock-in to FPT?"

**Response:** L1 (infrastructure) is your choice — migrate between FPT Cloud, AWS, GCP, or on-prem with a Helm values swap (~4 hours). L2 (models) uses standard APIs. Your data is in PostgreSQL (standard format, exportable). The platform adds value; it doesn't trap you.

---

## 5. Demo Script (30-minute technical demo)

1. **[5 min]** Show CASAN diagnostic — run 40Q assessment, generate maturity score
2. **[5 min]** Show AI Builder — create workflow from natural language
3. **[5 min]** Show policy engine — demonstrate delegation level enforcement (L2 auto-approve, L3 requires human)
4. **[5 min]** Show cost dashboard — token budgets, adaptive routing, cost per run
5. **[5 min]** Show deployment options — flip Helm values, same platform different infra
6. **[5 min]** Q&A + next steps

---

## 6. Pricing Guidance

| Tier | Target | Includes | Pricing Model |
|------|--------|----------|---------------|
| Starter | SME, 1 domain | FPT Cloud, 1 domain pack, 2 users | Monthly subscription |
| Professional | Mid-market, 3 domains | FPT Cloud, 3 domain packs, 10 users, priority support | Monthly + outcome bonus |
| Enterprise | Large enterprise | Dedicated deployment (any option), unlimited domains, SLA guarantee | Custom + outcome-based |

**Outcome bonus:** 10% of demonstrated cost savings, capped at 2× monthly fee.

See: `docs/sales/customer-materials/09-pricing-calculator.md`

---

## 7. Competitive Positioning

| Competitor | Their Strength | Our Differentiation |
|-----------|---------------|---------------------|
| Hyperscaler AI (AWS/GCP/Azure) | Scale, global reach | We add L3+L4 on top; they're just L1+L2 |
| LangChain / CrewAI | Developer flexibility | We provide enterprise governance, multi-tenant, compliance |
| Local SI (custom build) | Relationship, customization | We have proven platform + methodology; they start from scratch |
| Global consultancy (Accenture, etc.) | Brand, methodology | We own the tech + methodology; they rent both |

---

## 8. Engagement Checklist

- [ ] Discovery call completed (qualifying questions answered)
- [ ] Deployment option recommended
- [ ] CASAN diagnostic scheduled (or self-service link sent)
- [ ] Technical demo scheduled
- [ ] Pilot scope defined (1 domain pack, 4 weeks)
- [ ] Commercial proposal sent (pricing tier + outcome bonus)
- [ ] Legal review (data residency, SLA, IP ownership)
- [ ] Pilot kickoff

---

## 9. Resources

- [Capability Statement](../marketing/fpt-owned-ai-capability.md)
- [Deployment Options Matrix](../architecture/deployment-options.html)
- [Customer Materials Kit](customer-materials/)
- [ROI Calculator](customer-materials/05-roi-calculator.md)
- [Objection Handling](customer-materials/11-objection-handling.md)
- [Competitive Positioning](customer-materials/12-competitive-positioning.md)
- [Service Catalog (5 SKUs)](../marketing/services/)
