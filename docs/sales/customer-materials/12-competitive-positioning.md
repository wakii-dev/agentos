# Competitive Positioning — AgentOps vs Alternatives

> **Audience:** Sales Engineering (internal reference)
> **Last updated:** 2026-05-23
> **Disclaimer:** Competitive info based on public sources; verify before customer-facing use

---

## 1. Market Landscape

### 1.1 Category Definition

AgentOps operates at the intersection of:
- **AI Agent Platforms** (build + deploy AI agents)
- **Process Automation** (orchestrate business workflows)
- **AI Governance** (manage risk, compliance, oversight)

No single competitor covers all three. This is our differentiation.

### 1.2 Competitive Categories

| Category | Players | Our Overlap |
|----------|---------|-------------|
| RPA | UiPath, Automation Anywhere, Power Automate | Workflow automation (we add AI) |
| AI Agent Frameworks | LangChain, CrewAI, AutoGen | Agent patterns (we add governance + ops) |
| AI Platforms (enterprise) | AWS Bedrock, Azure AI, Google Vertex | Infrastructure (we add orchestration + governance) |
| Process Mining | Celonis, ProcessGold | Process understanding (we add automation) |
| AI Governance | Credo AI, Holistic AI, IBM OpenPages | Governance (we add execution platform) |
| Consulting | McKinsey, Deloitte, Accenture | Strategy (we add platform + execution) |

---

## 2. Head-to-Head Comparisons

### 2.1 vs UiPath / Automation Anywhere (RPA)

| Dimension | RPA | AgentOps | Winner |
|-----------|-----|----------|--------|
| Task complexity | Rule-based only | AI reasoning + rules | AgentOps |
| Setup time | Weeks (per bot) | Days (per workflow) | AgentOps |
| Maintenance | High (brittle bots) | Low (AI adapts) | AgentOps |
| Governance | Basic logging | Full CASAN framework | AgentOps |
| Cost model | Per-robot license | Outcome-based option | AgentOps |
| Unstructured data | Limited (OCR only) | Native (LLM understanding) | AgentOps |
| Human oversight | Minimal | AI Delegation L0-L5 | AgentOps |
| Vietnam market | Present but expensive | FPT-native, local support | AgentOps |

**When RPA wins:** Very simple, high-volume, purely rule-based tasks (data entry, form filling). Recommend: keep RPA for these, add AgentOps for complex tasks.

### 2.2 vs LangChain / CrewAI / AutoGen (AI Frameworks)

| Dimension | AI Frameworks | AgentOps | Winner |
|-----------|---------------|----------|--------|
| Developer experience | Excellent (code-first) | Good (visual + code) | Frameworks |
| Production readiness | Low (DIY ops) | High (built-in) | AgentOps |
| Governance | None | Full CASAN | AgentOps |
| Observability | DIY | Built-in (OTel) | AgentOps |
| Multi-tenant | DIY | Built-in | AgentOps |
| Cost tracking | DIY | Built-in | AgentOps |
| Human-in-the-loop | Basic | Advanced (delegation levels) | AgentOps |
| Time to production | Months (build ops layer) | Weeks | AgentOps |

**When frameworks win:** R&D, prototyping, custom agent research. Recommend: use frameworks for experimentation, AgentOps for production.

### 2.3 vs Cloud AI Platforms (AWS Bedrock, Azure AI, Google Vertex)

| Dimension | Cloud AI | AgentOps | Winner |
|-----------|----------|----------|--------|
| Model access | Excellent (many models) | Good (multi-model routing) | Cloud AI |
| Workflow orchestration | Basic (Step Functions) | Advanced (Temporal + visual) | AgentOps |
| AI Governance | Minimal | Full CASAN framework | AgentOps |
| Domain packs | None | Pre-built (Finance, HR) | AgentOps |
| Vietnam context | Generic | Localized (VN regulations, language) | AgentOps |
| Deployment flexibility | Cloud-only | Cloud + on-premise | AgentOps |
| Vendor lock-in | High (proprietary) | Low (open standards) | AgentOps |
| Total cost | Pay-per-use (unpredictable) | Subscription (predictable) | Depends |

**When cloud wins:** Already deep in one cloud ecosystem; need raw model access for custom ML. Recommend: use cloud for infra, AgentOps on top for orchestration + governance.

### 2.4 vs Consulting Firms (McKinsey, Deloitte, Accenture)

| Dimension | Consulting | AgentOps (FPT) | Winner |
|-----------|-----------|-----------------|--------|
| Strategy | Excellent | Good (CASAN methodology) | Consulting |
| Execution | Slow (recommend, don't build) | Fast (platform + team) | AgentOps |
| Platform | None (recommend 3rd party) | Own platform | AgentOps |
| Cost | ₫500M-2B per project | ₫195M pilot, ₫240M+/year | AgentOps |
| Ongoing support | Project-based (ends) | Continuous (managed service) | AgentOps |
| Vietnam expertise | Limited local team | 500+ engineers, local | AgentOps |
| IP ownership | Customer owns nothing | Customer owns workflows + data | AgentOps |

**When consulting wins:** Board-level strategy, organizational change management, M&A due diligence. Recommend: consulting for strategy, FPT for execution.

---

## 3. Unique Differentiators (Only AgentOps Has)

| # | Differentiator | Why It Matters |
|---|---------------|----------------|
| 1 | **CASAN Methodology** | Structured maturity assessment — no competitor has equivalent |
| 2 | **AI Delegation L0-L5** | Granular human oversight control — unique framework |
| 3 | **Multi-agent patterns with cost optimization** | Planner/Executor/Critic + model routing — production-grade |
| 4 | **Vietnam-native** | Local regulations, language, business context built-in |
| 5 | **Outcome-based pricing** | Aligned incentives — rare in enterprise AI |
| 6 | **FPT ecosystem** | 500+ engineers, FPT Academy certification, cross-CTTV knowledge |
| 7 | **Domain packs** | Pre-built for Finance, HR — weeks not months to deploy |
| 8 | **ISO 42001 + OWASP + MAESTRO** | Triple compliance framework — no competitor has all three |

---

## 4. Positioning Statements

### For C-level
> "AgentOps là nền tảng AI tự vận hành duy nhất tại Việt Nam có phương pháp luận đánh giá trưởng thành (CASAN), governance framework đạt chuẩn quốc tế, và mô hình giá outcome-based — đảm bảo ROI trước khi scale."

### For IT/Technology
> "AgentOps cung cấp production-grade AI agent platform với multi-tenant isolation, durable workflow orchestration, full observability (OTel), và deployment flexibility (cloud/on-prem) — giảm 80% effort so với build in-house."

### For Operations/Business
> "AgentOps tự động hóa 80-90% quy trình nghiệp vụ phức tạp (đối soát, rà soát, phát hiện bất thường) với AI — giữ nguyên human oversight cho quyết định quan trọng. ROI 4-15× trong năm đầu."

---

## 5. Win/Loss Analysis (Internal)

### Recent Wins
- [Customer A]: Won vs UiPath — governance + AI reasoning differentiation
- [Customer B]: Won vs in-house build — time-to-value + TCO argument
- [Customer C]: Won vs consulting — execution capability + platform ownership

### Recent Losses
- [Customer D]: Lost to Azure AI — deep Microsoft ecosystem, CIO mandate
- [Customer E]: Lost to in-house — strong engineering team, control preference
- [Customer F]: Lost to "do nothing" — budget freeze, timing

### Lessons
- Lead with CASAN diagnostic (free, low commitment) → creates urgency
- Outcome-based pricing removes budget objection
- Technical deep-dive with IT early prevents "not invented here" syndrome
- Reference customers are critical — invest in case studies

---

*Internal document — adapt messaging for customer-facing use. Never disparage competitors directly.*
