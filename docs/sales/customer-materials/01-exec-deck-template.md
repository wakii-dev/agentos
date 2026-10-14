# Executive Deck Template — AgentOps & CASAN

> **Format:** 15-slide outline (Markdown source with slide-break markers)
> **Audience:** C-level, VP Operations, VP Technology
> **Duration:** 20 minutes + 10 min Q&A
> **Note:** Convert to PPTX via `pandoc -t pptx` or use as speaker notes

---

<!-- slide -->
## Slide 1: Cover

**AgentOps — Nền tảng AI Tự vận hành cho Doanh nghiệp**

- Logo: FPT IS + Customer logo
- Tagline: "Từ AI thí điểm đến AI tự vận hành — theo phương pháp luận CASAN"
- Date: [DD/MM/YYYY]
- Presenter: [Name], [Title]

---

<!-- slide -->
## Slide 2: Thách thức của Doanh nghiệp

**80% dự án AI không đi được từ POC sang Production**

- Thiếu governance → rủi ro compliance
- Thiếu observability → không đo được ROI
- Thiếu orchestration → phụ thuộc developer cho mọi thay đổi
- Thiếu quy trình → mỗi team làm mỗi kiểu

*Nguồn: Gartner 2025 — "AI in Production" report*

---

<!-- slide -->
## Slide 3: Giới thiệu CASAN

**CASAN — Comprehensive AI System Assessment & Navigation**

- Phương pháp luận FPT (ALPHA/LD/HDCV/FPT, hiệu lực 19/5/2026)
- 8 trục đánh giá: Architecture, Data, Agent & Tool, Orchestration, Governance, Roles, Process, Outcomes
- 5 cấp độ trưởng thành: Ad-hoc → Repeatable → Defined → Managed → Native
- Lộ trình rõ ràng từ cấp hiện tại → cấp mục tiêu

---

<!-- slide -->
## Slide 4: AgentOps Platform Overview

**Nền tảng duy nhất cover toàn bộ 8 trục CASAN**

- Agent Registry + Multi-agent patterns (Planner/Executor/Critic, Debate)
- Durable Workflow Orchestration (Temporal-based)
- Knowledge Layer (RAG + citation tracking)
- Policy-as-Code Governance (AI Delegation L0-L5)
- Visual Builder + NL Copilot
- Full Observability (OTel + cost tracking)

---

<!-- slide -->
## Slide 5: Kiến trúc 5 tầng

```
┌─────────────────────────────────────────┐
│  Tầng 5: Business Outcomes & KPI        │
├─────────────────────────────────────────┤
│  Tầng 4: Governance & Compliance        │
├─────────────────────────────────────────┤
│  Tầng 3: Orchestration & Workflows      │
├─────────────────────────────────────────┤
│  Tầng 2: AI Agents & Tools              │
├─────────────────────────────────────────┤
│  Tầng 1: Infrastructure & Data          │
└─────────────────────────────────────────┘
```

---

<!-- slide -->
## Slide 6: Customer Zero — Kết quả thực tế

**FPT Retail — Đối soát thuế tự động**

| Metric | Trước | Sau | Cải thiện |
|--------|-------|-----|-----------|
| Thời gian đóng sổ | 5 ngày | 1.5 ngày | -70% |
| FTE workload | 12 FTE-days | 4 FTE-days | -67% |
| Tỷ lệ sai sót | 3.2% | <0.5% | -84% |
| Phạt chậm nộp | ₫180M/quý | ~₫0 | -100% |

**ROI: ₫2.1B/năm tiết kiệm · Payback 8.4× trên chi phí hạ tầng AI**

---

<!-- slide -->
## Slide 7: Dịch vụ Self-running (5 SKU)

| SKU | Dịch vụ | SLA |
|-----|---------|-----|
| S1 | Đối soát tài chính | 99.5% uptime, <2% error |
| S2 | Xử lý tài liệu tự động | 95% accuracy, <5s/doc |
| S3 | Phát hiện thất thoát mua sắm | >90% detection rate |
| S4 | Rà soát hợp đồng | 98% clause coverage |
| S5 | Hỗ trợ khách hàng AI | <30s response, >85% resolution |

---

<!-- slide -->
## Slide 8: Lộ trình Triển khai

```
Tuần 1-2: Diagnostic Workshop (40 câu hỏi CASAN)
Tuần 3-4: Blueprint Design (kiến trúc mục tiêu)
Tuần 5-12: Pilot (1-2 use cases, outcome-based)
Tuần 13+: Scale (thêm use cases, thêm domain)
```

---

<!-- slide -->
## Slide 9: Mô hình Giá

- **Phí nền (Platform):** Subscription theo số agents + tenants
- **Phí kết quả (Outcome-based):** % tiết kiệm hoặc per-transaction
- **Pilot:** Fixed-fee 8-12 tuần, chuyển đổi sang subscription nếu KPI đạt
- Chi tiết: xem Pricing Calculator

---

<!-- slide -->
## Slide 10: Governance & Compliance

- ISO 42001 AI Management System ready
- OWASP Agentic Top 10 mapped
- CSA MAESTRO threat model
- AI Delegation L0-L5 (human oversight guaranteed)
- Full audit trail + evidence export <5 phút

---

<!-- slide -->
## Slide 11: Đội ngũ & Năng lực

- 15+ AgentOps Engineers certified
- 50+ Foundation AI-Native Engineers
- 20+ Professional certified (RAG + MLOps + Governance)
- BMAD Operating Model (Builder/Maker/Approver/Driver)
- Internal audit capability (quarterly drills)

---

<!-- slide -->
## Slide 12: Tại sao FPT?

- **IP sở hữu:** Platform AgentOps + CASAN methodology = FPT-owned
- **Stack tự chủ 4 lớp:** Hạ tầng + Mô hình + Harness + Tri thức
- **Deployment linh hoạt:** FPT Cloud / Hyperscaler / On-premise
- **Đã chứng minh:** Customer Zero live, 5 SKU production-ready
- **Ecosystem:** FPT Academy certification, cross-CTTV knowledge sharing

---

<!-- slide -->
## Slide 13: Case Studies & References

- FPT Retail — Tax Reconciliation (₫2.1B/năm savings)
- [Customer B] — Document Processing (TBD)
- [Customer C] — Contract Review (TBD)

*Chi tiết: xem Case Study Template*

---

<!-- slide -->
## Slide 14: Next Steps

1. **Diagnostic Workshop** (2-3 giờ) — đánh giá CASAN hiện tại
2. **Blueprint Presentation** (1 tuần sau) — kiến trúc mục tiêu + roadmap
3. **Pilot Proposal** — scope, timeline, KPI, pricing
4. **Kick-off** — joint team, sprint 0

---

<!-- slide -->
## Slide 15: Q&A + Contact

**[Presenter Name]**
- Email: [email]
- Phone: [phone]
- Website: agentops.fpt.com.vn

**Tài liệu bổ sung:**
- CASAN Overview 1-Pager
- ROI Calculator
- Customer FAQ

---

*End of deck*
