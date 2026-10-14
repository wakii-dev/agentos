# Customer FAQ — AgentOps & CASAN

> **Audience:** Prospects, customers in discovery/proposal stage
> **Last updated:** 2026-05-23

---

## General

### Q: AgentOps là gì?
**A:** AgentOps là nền tảng AI tự vận hành (AI Operations Platform) cho phép doanh nghiệp xây dựng, triển khai, và quản trị các AI agents thực hiện quy trình nghiệp vụ tự động — với full governance, observability, và human oversight. Khác với RPA truyền thống, AgentOps sử dụng AI (LLM) để xử lý các tác vụ phức tạp đòi hỏi judgment, không chỉ rule-based.

### Q: CASAN là gì? Tại sao cần?
**A:** CASAN (Comprehensive AI System Assessment & Navigation) là phương pháp luận đánh giá mức độ trưởng thành AI của tổ chức trên 8 trục, 5 cấp độ. CASAN giúp: (1) biết mình đang ở đâu, (2) biết cần đi đâu, (3) có lộ trình rõ ràng. Không có CASAN, doanh nghiệp thường triển khai AI rời rạc, không đo được ROI, và không scale được.

### Q: AgentOps khác gì RPA (UiPath, Automation Anywhere)?
**A:** RPA xử lý tác vụ rule-based, lặp lại (click button, copy-paste). AgentOps xử lý tác vụ đòi hỏi AI judgment: đọc hiểu tài liệu, phát hiện anomaly, đưa ra recommendation. AgentOps bao gồm cả khả năng RPA (fetch data, fill forms) nhưng thêm AI reasoning layer. Ngoài ra, AgentOps có governance framework (CASAN) mà RPA không có.

### Q: Có cần thay đổi hệ thống hiện tại không?
**A:** Không. AgentOps tích hợp qua API với hệ thống hiện tại (ERP, CRM, email, file storage). Không cần thay đổi source systems. Chỉ cần cung cấp API access (read, và write nếu cần output).

### Q: Dữ liệu của chúng tôi có an toàn không?
**A:** Có. AgentOps hỗ trợ: (1) Multi-tenant isolation (data không cross giữa các khách hàng), (2) PII redaction tự động trước khi đưa vào AI, (3) Encryption at rest + in transit, (4) Full audit trail, (5) Deployment on-premise nếu yêu cầu data residency. Platform đạt chuẩn ISO 42001 readiness.

---

## Triển khai

### Q: Mất bao lâu để triển khai?
**A:** Pilot (1-2 use cases): 8-12 tuần. Scale (thêm use cases): 2-4 tuần/use case. Full platform: 3-6 tháng tùy complexity. Nhanh hơn 3-5× so với build in-house.

### Q: Cần bao nhiêu người từ phía chúng tôi?
**A:** Pilot: 1 domain expert (50%), 1 IT liaison (30%), 1 sponsor (10%). Không cần developer từ phía khách hàng — FPT team handle toàn bộ technical.

### Q: Có thể triển khai on-premise không?
**A:** Có. AgentOps hỗ trợ 3 deployment options: (1) FPT Cloud (managed), (2) Hyperscaler (AWS/Azure/GCP — customer account), (3) On-premise (customer data center). Cùng platform, cùng features, khác deployment target.

### Q: Nếu pilot không thành công thì sao?
**A:** Pilot có no-success guarantee: nếu ≤2/5 KPIs đạt, giảm implementation fee và free 1 tháng extension. Chúng tôi chỉ thành công khi khách hàng thành công (outcome-based alignment).

---

## Kỹ thuật

### Q: Dùng AI model nào?
**A:** AgentOps là model-agnostic. Hiện hỗ trợ: Anthropic Claude (Haiku/Sonnet/Opus), OpenAI GPT-4, và có thể tích hợp model on-premise (fine-tuned). Model routing tự động chọn model phù hợp theo task complexity và cost.

### Q: AI có thể tự quyết định mà không cần người duyệt không?
**A:** Tùy cấu hình. AgentOps có AI Delegation Levels (L0-L5): từ L0 (AI chỉ suggest, người quyết) đến L5 (AI tự quyết hoàn toàn). Mỗi workflow step được gán delegation level phù hợp với risk. High-risk decisions luôn require human approval (HITL).

### Q: Làm sao đảm bảo AI không "hallucinate" (bịa thông tin)?
**A:** Nhiều lớp bảo vệ: (1) Grounding — AI chỉ dùng data từ source systems, không tự sáng tạo, (2) Citation tracking — mọi output có reference đến source, (3) Validation rules — output được check against business rules, (4) Critic agent — multi-agent pattern có agent riêng review output, (5) Human approval cho high-risk decisions.

### Q: Có thể tích hợp với SAP/Oracle/Salesforce không?
**A:** Có. AgentOps có fetch agents tích hợp qua REST API, SOAP, database connection, file (SFTP/S3), email (IMAP). Đã có connectors cho: SAP (RFC/BAPI), Oracle EBS, Salesforce, Microsoft 365, Google Workspace, và các hệ thống phổ biến tại Việt Nam (MISA, Fast, Bravo).

---

## Thương mại

### Q: Chi phí bao nhiêu?
**A:** Tùy model: Subscription từ ₫20M/tháng (Starter) đến ₫120M/tháng (Enterprise). Outcome-based: phí nền + 10-20% savings verified. Pilot: từ ₫195M (promotional). Chi tiết: xem Pricing Calculator hoặc liên hệ SE.

### Q: ROI kỳ vọng bao nhiêu?
**A:** Dựa trên Customer Zero (FPT Retail): ROI 8.4× trong năm đầu. Typical range: 4-15× tùy complexity và volume. Conservative estimate: 4-5× (60% automation, 70% error reduction).

### Q: Có cam kết SLA không?
**A:** Có. SLA standard: 99.5% uptime, P1 response 15 phút, accuracy ≥95%. Service credits nếu không đạt. Chi tiết: xem SLA Template.

### Q: Hợp đồng tối thiểu bao lâu?
**A:** Pilot: 3 tháng. Subscription: 12 tháng (auto-renew). Có option 3-year commitment với discount 20%.

---

## Governance & Compliance

### Q: Có đạt chuẩn ISO nào không?
**A:** Platform đạt ISO 42001 (AI Management System) readiness — system evidence audit-ready. Ngoài ra mapped với OWASP Agentic Top 10, CSA MAESTRO, NIST AI RMF. External certification: pending org green-light.

### Q: Có thể audit được không?
**A:** Có. Full audit trail cho mọi AI operation. Evidence export <5 phút. Internal audit drills quarterly. Hỗ trợ external auditor access (read-only dashboard).

### Q: Tuân thủ PDPA/Luật An ninh mạng Việt Nam?
**A:** Có. PII detection + redaction tự động. Data residency option (on-premise). Consent management integration. Breach notification workflow. Cross-border data transfer controls.

---

*Cần thêm thông tin? Liên hệ Sales Engineering: agentops@fpt.com.vn*
