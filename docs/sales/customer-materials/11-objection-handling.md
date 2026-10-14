# Objection Handling Guide — AgentOps Sales

> **Audience:** Sales Engineers, Account Managers
> **Usage:** Reference during customer meetings when objections arise
> **Format:** Objection → Root concern → Response framework → Proof points

---

## 1. "Chúng tôi đã có RPA, không cần thêm tool"

**Root concern:** Sunk cost fallacy; fear of replacing existing investment.

**Response:**
- AgentOps không thay thế RPA — nó bổ sung layer AI judgment mà RPA không có
- RPA xử lý rule-based (80% simple tasks); AgentOps xử lý 20% complex tasks đòi hỏi reasoning
- Có thể tích hợp: RPA handles data entry, AgentOps handles decision-making
- ROI incremental: thêm ₫X savings trên top of existing RPA savings

**Proof:** Customer Zero đã có macro Excel (primitive RPA) — AgentOps thêm ₫2.1B/năm savings mà macro không thể deliver.

---

## 2. "AI không đáng tin — hallucination, sai sót"

**Root concern:** Trust deficit; fear of AI making costly mistakes.

**Response:**
- Đúng — AI đơn lẻ không đáng tin. Đó là lý do AgentOps có multi-layer validation:
  - Grounding: AI chỉ dùng data từ source, không tự sáng tạo
  - Critic agent: agent riêng review output trước khi deliver
  - Business rules validation: output check against known constraints
  - Human approval (HITL): high-risk decisions luôn cần người duyệt
  - Citation tracking: mọi output có reference, verify được
- AI Delegation L0-L5: customer chọn mức autonomy phù hợp
- Start conservative (L1-L2), tăng dần khi build trust

**Proof:** Error rate Customer Zero: 3.2% → <0.5% (AI + validation tốt hơn human-only).

---

## 3. "Quá đắt / Không có budget"

**Root concern:** Unclear ROI; budget cycle mismatch.

**Response:**
- Pilot chỉ ₫195M (promotional) — payback trong 2-3 tháng
- Outcome-based option: chỉ trả khi có savings verified (risk-free)
- So sánh: build in-house = ₫3-5B/năm (team cost); AgentOps = ₫240M-1.4B/năm
- ROI 4-15×: mỗi ₫1 đầu tư → ₫4-15 savings
- Có thể start nhỏ (Starter ₫20M/tháng) và scale khi prove value

**Proof:** Customer Zero: ₫250M investment → ₫2.1B/năm savings = 8.4× ROI.

---

## 4. "Chúng tôi tự build được"

**Root concern:** Engineering pride; control preference.

**Response:**
- Có thể — nhưng timeline và cost khác biệt lớn:
  - Build: 6-12 tháng, 5-8 engineers, ₫3-5B/năm ongoing
  - Buy (AgentOps): 8-12 tuần, 0 engineers from customer, ₫240M-1.4B/năm
- Build không include: governance framework, compliance (ISO 42001), multi-agent patterns, observability stack, security (prompt injection defense)
- Build = technical debt: ai maintain? ai upgrade? ai on-call?
- Recommendation: dùng AgentOps cho platform, focus engineering team vào domain-specific logic

**Proof:** 5-year TCO comparison: Build ₫15-25B vs Buy ₫3-7B (see Pricing Calculator).

---

## 5. "Lo ngại về data security / data sovereignty"

**Root concern:** Regulatory compliance; data breach fear.

**Response:**
- 3 deployment options: FPT Cloud / Hyperscaler / On-premise
- On-premise: data never leaves customer's data center
- Multi-tenant isolation: cryptographic separation, no cross-tenant access
- PII redaction: sensitive data stripped before AI processing
- Audit trail: every data access logged, exportable
- ISO 42001 + OWASP Agentic + CSA MAESTRO compliance
- Tuân thủ Luật An ninh mạng Việt Nam + PDPA

**Proof:** FPT Retail (700+ stores, financial data) — passed internal security review.

---

## 6. "Chưa sẵn sàng — data chưa clean, process chưa chuẩn"

**Root concern:** Perfectionism; fear of failure.

**Response:**
- CASAN diagnostic giúp biết chính xác mình đang ở đâu (không cần perfect để start)
- AgentOps có data quality layer: validation, cleansing, anomaly detection built-in
- Start với process đơn giản nhất (highest ROI, lowest complexity)
- Pilot = learning opportunity: discover data issues early, fix incrementally
- Waiting = cost of inaction (mỗi tháng delay = ₫X lost savings)

**Proof:** Customer Zero data quality ban đầu ~85% — AgentOps validation layer nâng lên 99%+ output quality.

---

## 7. "Vendor lock-in"

**Root concern:** Long-term dependency; switching cost.

**Response:**
- Open standards: workflows exportable as JSON, data in PostgreSQL (standard SQL)
- Model-agnostic: switch LLM providers without code changes
- API-first: all integrations via standard REST APIs
- Knowledge portable: documents + embeddings exportable
- Contract: data return clause within 30 days of termination
- No proprietary formats: everything is standard (JSON, SQL, REST, OTel)

**Proof:** Architecture uses Temporal (open-source), PostgreSQL (open-source), OTel (open standard).

---

## 8. "Cần approval từ IT / Security / Legal"

**Root concern:** Organizational complexity; multiple stakeholders.

**Response:**
- Cung cấp: Security whitepaper, architecture diagram, compliance mapping
- Offer: Technical deep-dive session với IT team
- Offer: Security assessment workshop (free, 2 hours)
- Provide: SLA template, DPA (Data Processing Agreement), NDA
- Reference: other enterprise customers who passed similar reviews
- Timeline: parallel track — business case + security review simultaneously

**Action:** Schedule separate sessions: (1) Business sponsor — ROI, (2) IT — architecture, (3) Security — compliance, (4) Legal — contracts.

---

## 9. "Đã thử AI trước, không hiệu quả"

**Root concern:** Past failure trauma; skepticism.

**Response:**
- Hỏi: "Thử gì? Kết quả ra sao? Tại sao fail?"
- Common failure reasons: (1) No governance → AI làm sai không ai biết, (2) No process → AI isolated, not integrated, (3) No measurement → can't prove value
- CASAN addresses all 3: governance framework + process integration + KPI measurement
- AgentOps ≠ "thêm 1 AI tool" — nó là platform + methodology + team
- Pilot with KPI commitment: nếu không đạt, không thu outcome fee

**Proof:** CASAN methodology specifically designed to prevent common AI failure modes.

---

## 10. "Timing không phù hợp — đang có dự án khác"

**Root concern:** Bandwidth; priority conflict.

**Response:**
- Diagnostic workshop chỉ 2-3 giờ — không ảnh hưởng dự án khác
- Pilot cần minimal customer effort (1 domain expert 50%)
- AgentOps giảm workload cho team (free up bandwidth cho dự án khác)
- Competitor đang move: [industry peer] đã triển khai AI operations
- Cost of delay: mỗi tháng = ₫X potential savings lost
- Offer: start diagnostic now, pilot after current project ends (lock pricing)

**Action:** Book diagnostic workshop as "no-commitment assessment" — creates urgency without pressure.

---

## Response Framework (LAER)

For any objection not listed above:

1. **Listen** — Let customer fully express concern. Don't interrupt.
2. **Acknowledge** — "Tôi hiểu concern đó. Nhiều khách hàng ban đầu cũng có cùng câu hỏi."
3. **Explore** — "Có thể cho tôi biết thêm về [specific context]?" (understand root cause)
4. **Respond** — Address root concern with proof point + next step

---

*Internal document — do not share directly with customers*
