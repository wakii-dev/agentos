# Co-Certification Pathways — External Vendor Alignment

> **Version:** 1.0
> **Purpose:** Map AgentOps certification modules to external vendor certifications, enabling engineers to pursue dual credentials with reduced study effort.
> **Last reviewed:** 2026-Q2

---

## Overview

AgentOps AI-Native Engineer certification modules overlap significantly with vendor certifications from Microsoft, AWS, and Anthropic. This document maps which internal modules satisfy prerequisites or cover equivalent content for external certifications, enabling engineers to pursue co-certification efficiently.

**Benefit:** Engineers who complete AgentOps Professional certification can obtain 2–3 external certifications with ~30% less additional study time compared to starting from scratch.

---

## Microsoft Certifications

### AI-900: Azure AI Fundamentals

| External Exam Domain | AgentOps Module Coverage | Gap |
|---------------------|-------------------------|-----|
| Describe AI workloads and considerations (15–20%) | Foundation Module C (Ethics) + Module A (AI Tools) | Minimal — Azure-specific terminology only |
| Describe fundamental principles of ML (20–25%) | Foundation Module B (Prompt Engineering) | Gap: classical ML concepts (regression, classification) |
| Describe features of computer vision (15–20%) | Not covered | Full gap — self-study required |
| Describe features of NLP (15–20%) | Foundation Module B + Professional Module 1 (RAG) | Minimal — Azure NLP service specifics |
| Describe features of generative AI (15–20%) | Foundation Modules A+B + Professional Module 5 | Minimal — Azure OpenAI Service specifics |

**Recommendation:** After Foundation certification, engineers need ~8h additional study for AI-900 (focus: Azure service names, classical ML basics, computer vision overview).

**Preparation path:** Foundation cert → 8h self-study (Microsoft Learn AI-900 path) → exam

---

### AI-102: Azure AI Engineer Associate

| External Exam Domain | AgentOps Module Coverage | Gap |
|---------------------|-------------------------|-----|
| Plan and manage Azure AI solution (15–20%) | Professional Module 2 (MLOps) + Module 3 (Governance) | Gap: Azure resource management, pricing |
| Implement content moderation (10–15%) | Foundation Module E (Prompt Injection) + Professional Module 3 | Gap: Azure Content Safety API specifics |
| Implement computer vision solutions (15–20%) | Not covered | Full gap |
| Implement NLP solutions (30%) | Professional Module 1 (RAG) + Module 5 (Agent Design) | Gap: Azure Cognitive Services APIs |
| Implement generative AI solutions (10–15%) | Professional Modules 1, 5, 6 | Minimal — Azure OpenAI specifics |
| Implement knowledge mining (15–20%) | Professional Module 1 (RAG) | Gap: Azure Cognitive Search specifics |

**Recommendation:** After Professional certification, engineers need ~20h additional study for AI-102 (focus: Azure service APIs, computer vision, Azure-specific deployment patterns).

**Preparation path:** Professional cert → 20h self-study (Microsoft Learn AI-102 path) → exam

---

## AWS Certifications

### AWS Certified AI Practitioner (AIF-C01)

| External Exam Domain | AgentOps Module Coverage | Gap |
|---------------------|-------------------------|-----|
| Fundamentals of AI and ML (20%) | Foundation Modules A+B | Gap: AWS service names (SageMaker, Bedrock) |
| Fundamentals of generative AI (24%) | Foundation Modules A+B + Professional Module 1 | Minimal — AWS Bedrock specifics |
| Applications of foundation models (28%) | Professional Modules 1, 5, 6 | Gap: AWS-specific patterns (Bedrock agents) |
| Guidelines for responsible AI (14%) | Foundation Module C + Professional Module 3 | Minimal — AWS Responsible AI guidelines |
| Security, compliance, governance (14%) | Professional Modules 3, 4 | Gap: AWS security services (IAM, KMS, Macie) |

**Recommendation:** After Foundation certification, engineers need ~12h additional study for AIF-C01 (focus: AWS service ecosystem, Bedrock, SageMaker basics).

**Preparation path:** Foundation cert → 12h self-study (AWS Skill Builder AIF-C01 path) → exam

---

### AWS Certified Machine Learning — Specialty (MLS-C01)

| External Exam Domain | AgentOps Module Coverage | Gap |
|---------------------|-------------------------|-----|
| Data engineering (20%) | Professional Module 1 (RAG ingestion) | Gap: AWS data services (Glue, Kinesis, S3) |
| Exploratory data analysis (24%) | Partially in Professional Module 1 | Gap: statistical analysis, feature engineering |
| Modeling (36%) | Professional Modules 5, 6 | Gap: classical ML training, SageMaker |
| ML implementation and operations (20%) | Professional Module 2 (MLOps) | Gap: SageMaker pipelines, endpoints |

**Recommendation:** After Professional certification, engineers need ~40h additional study (significant classical ML gap). Consider only for engineers pursuing ML specialization.

---

## Anthropic Certifications

### Anthropic Prompt Engineering Certification

| External Certification Domain | AgentOps Module Coverage | Gap |
|------------------------------|-------------------------|-----|
| Prompt structure and techniques | Foundation Module B (full coverage) | Minimal — Anthropic-specific XML tags, system prompt patterns |
| Claude model capabilities | Foundation Module A + Professional Module 5 | Gap: Claude-specific features (artifacts, computer use) |
| Safety and responsible use | Foundation Modules C+E | Minimal — Anthropic's Constitutional AI specifics |
| Advanced patterns (tool use, multi-turn) | Professional Modules 1, 5 | Minimal — Claude tool_use format specifics |
| Evaluation and iteration | Professional Module 6 | Minimal — Anthropic eval best practices |

**Recommendation:** After Foundation certification, engineers need ~6h additional study (focus: Claude-specific syntax, Constitutional AI, Anthropic safety guidelines).

**Preparation path:** Foundation cert → 6h Anthropic docs study → certification (when available)

---

### Anthropic Builder Certification (if available)

| External Certification Domain | AgentOps Module Coverage | Gap |
|------------------------------|-------------------------|-----|
| Agent architecture with Claude | Professional Module 5 (Agent Design) | Minimal — Claude-specific agent patterns |
| Tool use and MCP protocol | Professional Module 5 + Foundation Module A | Minimal — MCP specifics already covered |
| RAG with Claude | Professional Module 1 | Minimal — Claude-specific RAG patterns |
| Production deployment | Professional Module 2 (MLOps) | Gap: Anthropic API specifics, rate limiting |
| Safety and monitoring | Professional Modules 3, 7 | Minimal — Anthropic monitoring tools |

**Recommendation:** After Professional certification, engineers need ~10h additional study. Strong alignment with AgentOps curriculum.

---

## Recommended Co-Certification Paths

### Path A: Generalist (Foundation + 2 external)
1. AgentOps Foundation (8–16h) → certified
2. AWS AI Practitioner (+12h study) → certified
3. Microsoft AI-900 (+8h study) → certified
**Total investment:** ~36h for 3 certifications

### Path B: Specialist (Professional + 2 external)
1. AgentOps Foundation (8–16h) → certified
2. AgentOps Professional (4–6 weeks) → certified
3. Anthropic Prompt Engineering (+6h) → certified
4. AWS AI Practitioner (+12h) → certified
**Total investment:** ~6 weeks + 18h for 4 certifications

### Path C: Enterprise Architect (Professional + advanced)
1. AgentOps Foundation + Professional → certified
2. Microsoft AI-102 (+20h) → certified
3. Anthropic Builder (+10h) → certified
**Total investment:** ~6 weeks + 30h for 4 certifications

---

## Exam Fee Support

FPT covers exam fees for approved co-certifications:
- First attempt: 100% covered (pre-approval required via manager)
- Second attempt: 50% covered
- Third attempt: Self-funded
- Annual budget per engineer: ₫10,000,000 (covers ~3 external exams)

---

## Tracking and Recognition

- External certifications recorded in FPT Academy system alongside internal certs
- Engineers with ≥ 3 certifications (1 internal + 2 external) receive "AI Champion" badge
- Quarterly recognition in engineering all-hands
- Co-certification completion counts toward Professional recertification evidence portfolio
