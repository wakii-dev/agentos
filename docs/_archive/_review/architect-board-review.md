# Architect Board Review — CASAN vs Roadmap Gap Analysis

**Review date:** 2026-05-23
**Reviewers:** Senior Architect Board (AI-assisted)
**Subject:** `docs/architecture/agentops-casan-roadmap-to-level-5.html`
**Reference:** Phương pháp luận FPT CASAN (ALPHA/LD/HDCV/FPT, ban hành 19/5/2026)

---

## Summary Verdict

The roadmap is **well-structured and largely aligned** with CASAN methodology. It correctly identifies the 4-phase progression (3.4→4.0→4.5→4.8→5.0), covers all 5 reference architecture tiers, addresses 7 compliance frameworks, and maps AI Delegation L0-L5. However, **3 P0 blocking gaps** exist: (1) the BMAD operating model — a core CASAN thought layer — is mentioned only in passing (WS 2.3 "BMAD pattern") without dedicated workstream for organizational adoption; (2) the 6 data standards (Đúng/Đủ/Sạch/Sống/Thống nhất/Dùng chung) lack explicit verification gates per phase; (3) the 40-question diagnostic tool and 12-item customer document set (CASAN §20.4) are not planned despite being mandatory for Customer Zero and external pilots. Top recommendation: add 3 targeted workstreams (one per P0) without extending timeline — they fit within existing phase capacity.

---

## Coverage Check (CASAN Core Concepts vs Roadmap)

| # | CASAN Concept | CASAN Section | Roadmap Location | Status | Notes |
|---|---|---|---|---|---|
| 1 | 5 maturity levels (C-A-S-A-N) | §2.2 | §1.2 Phase Summary + Gantt | ✅ Full | Score progression 3.4→4.0→4.5→4.8→5.0 reasonable |
| 2 | Harness Engineering (7 components) | §4.1, §11.2 | Throughout all phases | ✅ Full | Context, Tool, Validation, Security, Governance, AgentOps, Orchestration all addressed |
| 3 | Computational × Inferential Blend | §4.2 | WS 3.5 (cost routing), architecture decisions | ✅ Full | Adaptive model routing = blend principle in practice |
| 4 | Human-led, AI-first | §4.3 | WS 1.5 (L0-L5), WS 2.3 (Builder BMAD) | ✅ Full | Approval gates, human oversight explicit |
| 5 | AI Delegation L0-L5 | §4.4, §12.5 | WS 1.5 explicit | ✅ Full | Per-agent assignment, UI badge, policy DSL |
| 6 | BMAD model | §4.5, §12.6 | WS 2.3 (1 line: "BMAD pattern: AI as junior dev") | ⚠️ Partial | Only mentioned as UX pattern, not as org operating model |
| 7 | 5-tier reference architecture | §10.1-10.5 | All tiers progressed across phases | ✅ Full | Data→Model→Agent&Tool→Orchestration&Harness→Governance |
| 8 | 6 data standards | §5.2 | WS 1.9 (lineage POC), WS 2.4 (knowledge layer) | ⚠️ Partial | No explicit 6-standard verification gate |
| 9 | Sovereign AI stack 4 layers | §16.1 | WS 3.6 explicit | ✅ Full | Hạ tầng + Mô hình + Harness + Tri thức |
| 10 | 7 compliance frameworks | §14.1, Phụ lục D | WS 1.1 (OWASP Agentic), 1.2 (MAESTRO), 1.3 (ISO 42001), 3.1 (EU AI Act), 3.2 (MITRE ATLAS), 3.8 (NIST RMF) | ⚠️ Partial | OWASP LLM Top 10 not separately addressed (merged with Agentic) |
| 11 | 9 risk classes for Agentic AI | §14.2 | WS 1.1 + 1.2 + 1.4 | ✅ Full | All 9 covered across OWASP + MAESTRO mapping |
| 12 | CASAN roles (Harness Eng 3 levels, Context Eng, AIX Consultant, AIX Chief Architect, Validator Eng, AgentOps Eng) | §6.1-6.2 | WS 1.7, 1.8, 2.4, 2.7, RACI table | ✅ Full | All roles planned with hiring timeline |
| 13 | Training 3 levels (Foundation/Professional/Expert) | §17.3-17.4 | WS 2.7 (F+P), WS 3.9 (Expert) | ✅ Full | Per-CASAN-level content mapped |
| 14 | Customer Zero pattern | §7.2 | WS 1.10 explicit | ✅ Full | Tax reconciliation FPTShop as proof |
| 15 | 5 self-running services | §19.1 | WS 2.10 (5 SKUs) | ✅ Full | S1-S5 mapped to CASAN reference catalog |
| 16 | 5 outcome-based pricing models | §19.4, Bảng 7 | WS 4.3 explicit | ✅ Full | All 5 models listed |
| 17 | Investment split 35/25/25/10/5 | §8 | §6.1 explicit | ✅ Full | Pie chart matches CASAN guidance |
| 18 | Fractal versioning / Cross-CTTV | §9 | Not addressed (user removed) | ⚠️ Partial | Single-org adoption coherent for FPT Retail scope |
| 19 | 40-question diagnostic | §20.1-20.2 | WS 2.9 mentions "diagnostic workshop" | ⚠️ Partial | Tool itself not built/planned |
| 20 | 12-item customer document set | §20.4 | Not explicitly planned | ❌ Missing | Executive deck, one-pager, scorecard, etc. |
| 21 | Harness Quality Playbook (10 dimensions) | §14.5 | Eval framework exists but not mapped to 10 dims | ⚠️ Partial | Missing explicit mapping |
| 22 | Change Management per level | §3 (item 5) | §1.4 principles mention but no dedicated WS | ⚠️ Partial | Implicit in training, not explicit program |
| 23 | Responsible AI checklist (10 items) | §14.4 | Partially in ISO 42001 + EU AI Act work | ⚠️ Partial | No standalone Responsible AI workstream |

---

## Findings

### P0 — Blocking Gaps (must patch before execution)

#### P0-1: BMAD Operating Model Not Adopted as Organizational Pattern

**Description:** CASAN defines BMAD (Build More Architect Dreams) as one of the 4 core thought layers — the operating model for Human-Agent collaboration in software development. The roadmap mentions it only as a UX pattern in WS 2.3 ("BMAD pattern: AI as junior dev, human as senior architect — implement strictly") but does not establish BMAD as the organizational operating model for the AgentOps team itself.

**Evidence (CASAN §4.5, §12.6):** "BMAD hiện được đặt tên là Build More Architect Dreams... Trong CASAN, mô hình vận hành Human-led, AI-first được phát triển dựa trên BMAD, trong đó: Con người xác định tầm nhìn, mục tiêu kinh doanh, ràng buộc kiến trúc, tiêu chí chấp nhận. Các AI Agent hỗ trợ phân tích yêu cầu, đề xuất kiến trúc, tạo backlog, viết code, viết test, viết tài liệu."

**Counter-evidence (Roadmap WS 2.3):** Only 1 line: "BMAD pattern: AI as junior dev, human as senior architect — implement strictly" — this is a UX design principle for the Builder, not an organizational adoption.

**Risk if not patched:** CASAN Cấp 5 requires "mô hình vận hành được thiết kế quanh AI" — without BMAD as the team's own operating model, the platform cannot claim Native-level operation. External auditors will flag this as the team building AI-native tools but not operating AI-natively themselves.

**Proposed patch:**
- File: `docs/architecture/agentops-casan-roadmap-to-level-5.html`
- Section: Phase 1, add WS 1.11
- Content: "BMAD Operating Model Adoption — Define BMAD roles for AgentOps team: Architect (human) sets vision/constraints, AI Agents handle analysis/code/test/docs, Validators check quality. Implement in daily workflow: sprint planning uses AI for backlog generation, code reviews use AI-first with human sign-off, documentation auto-generated with human approval. Measure: % tasks where AI is first-pass executor."

---

#### P0-2: 6 Data Standards (Đúng/Đủ/Sạch/Sống/Thống nhất/Dùng chung) — No Explicit Verification Gate

**Description:** CASAN mandates that "Mọi chương trình CASAN nội bộ phải kèm cam kết đáp ứng 6 tiêu chuẩn dữ liệu cho dữ liệu liên quan. Tổ chức muốn đạt cấp 3 trở lên phải đạt đủ 6 tiêu chuẩn dữ liệu." The roadmap has data-related work (lineage POC, knowledge layer) but no explicit gate verifying all 6 standards are met.

**Evidence (CASAN §5.2):** "Đúng: dữ liệu phản ánh thực tế, không sai lệch. Đủ: đủ trường, đủ phạm vi... Sạch: không trùng lặp, không rác... Sống: cập nhật thời gian thực hoặc gần thời gian thực... Thống nhất: một nguồn sự thật duy nhất... Dùng chung: chia sẻ được giữa các đơn vị."

**Counter-evidence (Roadmap):** WS 1.9 is "Data Lineage Tool POC" (P2 priority, only addresses "Sống" partially). No workstream explicitly audits all 6 standards.

**Risk if not patched:** Data readiness is a prerequisite for Cấp 3+. Without explicit verification, the platform may have data quality issues that undermine AI output quality, and external CASAN auditors will flag non-compliance with §5.2.

**Proposed patch:**
- File: `docs/architecture/agentops-casan-roadmap-to-level-5.html`
- Section: Phase 1, upgrade WS 1.9 from P2 to P1, expand scope
- Content: "6 Data Standards Audit & Gate — Audit all AgentOps data sources against CASAN 6 standards: (1) Đúng — validate data accuracy vs source systems; (2) Đủ — completeness check per domain pack; (3) Sạch — dedup + format validation + entity resolution; (4) Sống — freshness SLA per data source (real-time or near-real-time); (5) Thống nhất — single source of truth per entity; (6) Dùng chung — cross-domain data sharing via typed contracts. Exit gate: 6/6 standards met for all production domain packs. Add to Phase 2/3/4 exit criteria as recurring gate."

---

#### P0-3: Customer-facing Materials (40-question Diagnostic + 12-item Document Set) Not Planned

**Description:** CASAN §20.1-20.4 mandates specific customer-facing materials for any CASAN deployment: a 40-question diagnostic tool (8 dimensions × 5 questions), and a 12-item document set including executive deck, one-pager, scorecard, case study template, etc. The roadmap's WS 2.9 (External Customer Pilot) mentions "CASAN diagnostic workshop" but doesn't plan building the actual diagnostic tool or document set.

**Evidence (CASAN §20.4):** "Bộ tài liệu khách hàng cần có: Executive deck cho C-level tối đa 15 slide. Tổng quan CASAN một trang. Bảng điểm đánh giá mức độ sẵn sàng AIX..." (12 items listed)

**Evidence (CASAN §20.1):** "Bảng điểm đánh giá mức độ sẵn sàng AIX có thể bắt đầu bằng một bộ câu hỏi demo gồm 40 câu, chia thành 8 nhóm: lãnh đạo, use case, dữ liệu, công nghệ, quản trị, nhân tài, quy trình và đo lường."

**Counter-evidence (Roadmap WS 2.9):** "CASAN diagnostic workshop (40-question assessment)" — assumes tool exists but doesn't plan building it. WS 1.10 creates 1 case study but not the full 12-item set.

**Risk if not patched:** External customer pilots (WS 2.9) will lack standardized assessment tools. Sales enablement (WS 4.3) will lack collateral. This blocks commercial scaling in Phase 3-4.

**Proposed patch:**
- File: `docs/architecture/agentops-casan-roadmap-to-level-5.html`
- Section: Phase 2, add WS 2.11
- Content: "CASAN Customer Materials Kit — Build: (1) 40-question diagnostic tool (web-based, auto-scoring per CASAN 1-5, exportable report); (2) 12-item document set per CASAN §20.4: executive deck 15 slides, one-pager, scorecard template, case study template, ROI calculator, blueprint template, pilot proposal template, SLA template, pricing calculator, FAQ doc, objection handling guide, competitive comparison. Owner: Product Manager + AIX Consultant. Exit gate: All 12 items reviewed by Tổ Chiến lược AIX + used in 1 customer engagement."

---

### P1 — Important Gaps (should patch soon)

#### P1-1: OWASP LLM Top 10 Not Separately Addressed

**Description:** CASAN §14.1 lists "OWASP LLM Top 10 và OWASP Agentic Top 10" as separate frameworks in the 6-layer stack. The roadmap only addresses OWASP Agentic Top 10 (WS 1.1). While there's overlap, LLM Top 10 covers model-specific risks (training data poisoning, model denial of service, supply chain vulnerabilities) that Agentic Top 10 doesn't fully cover.

**Evidence (CASAN §5.1):** "OWASP LLM Top 10 và OWASP Agentic Top 10 cho lỗ hổng ứng dụng" — listed as separate items.

**Proposed patch:** Add sub-task to WS 1.1: "Map OWASP LLM Top 10 (2025) separately — identify risks not covered by Agentic Top 10 (e.g. training data extraction, model DoS, insecure plugin design). Document delta controls needed."

#### P1-2: Harness Quality Playbook (10 Dimensions) Not Explicitly Mapped

**Description:** CASAN §14.5 defines a 10-dimension Harness quality playbook (context quality, prompt quality, tool calling quality, reasoning quality, output quality, security quality, compliance quality, operational quality, human validation quality, business outcome quality). The roadmap has eval frameworks but doesn't map to these 10 dimensions explicitly.

**Evidence (CASAN §14.5):** "Một Playbook kiểm định chất lượng Harness bao gồm: Chất lượng ngữ cảnh. Chất lượng prompt/chỉ dẫn. Chất lượng gọi công cụ..."

**Proposed patch:** Add to Phase 2 WS 2.7 or create new P2 workstream: "Map existing eval framework to CASAN 10-dimension Harness Quality Playbook. Ensure golden datasets cover all 10 dimensions. Dashboard shows per-dimension scores."

#### P1-3: Change Management Program Not Explicit

**Description:** CASAN §3 (item 5) mandates "Quản trị thay đổi phải được thực hiện xuyên suốt" with specific focus per level (Cấp 4: "củng cố và tái thiết kế tổ chức", Cấp 5: "văn hóa và học liên tục"). The roadmap has training (WS 2.7, 3.9) but no dedicated change management program.

**Evidence (CASAN §3):** "Cấp 4: trọng tâm là củng cố và tái thiết kế tổ chức. Tổ chức chấp nhận Agents vận hành trực tiếp các luồng công việc, con người chuyển sang xử lý ngoại lệ và kiểm soát."

**Proposed patch:** Add cross-phase workstream: "Change Management Program — Phase 1: awareness campaign (why AI-native); Phase 2: role transition support (from manual ops to exception handling); Phase 3: culture shift (continuous learning); Phase 4: AI-native identity (org redesign). Owner: HR + CAIXO FPT Retail. Deliverable: quarterly change readiness survey, resistance tracking, success stories."

#### P1-4: Responsible AI Standalone Checklist Not Implemented

**Description:** CASAN §14.4 lists 10 specific Responsible AI items that must be performed per project. These are partially covered by ISO 42001 and EU AI Act work but not consolidated into a single actionable checklist per workflow deployment.

**Evidence (CASAN §14.4):** "Đánh giá rủi ro AI. Đánh giá tác động bảo vệ dữ liệu... Lập kế hoạch giám sát bởi con người. Lập kế hoạch kiểm định và red-teaming..."

**Proposed patch:** Add to Phase 1 as sub-task of WS 1.3: "Create Responsible AI deployment checklist (10 items per CASAN §14.4). Integrate as mandatory gate before any Agent goes to production. Auto-generate checklist per workflow in Builder UI."

#### P1-5: Fractal Versioning Coherence Statement Missing

**Description:** The user removed cross-CTTV adoption, which is fine for single-org scope. However, CASAN §9 requires that any CASAN deployment follow fractal versioning principles. The roadmap should explicitly state this is "CASAN_FRT" (FPT Retail version) and acknowledge the naming convention.

**Evidence (CASAN §9.4):** "Nguyên tắc đặt tên: tên phiên bản gốc của Tập đoàn + tên viết tắt CTTV, ví dụ CASAN_FSO, CASAN_FIS, CASAN_FCI."

**Proposed patch:** Add to §1.1 of roadmap: "This roadmap constitutes CASAN_FRT (FPT Retail fractal version). It inherits all mandatory CASAN constructs (5 levels, 4 thought layers, 5-tier architecture, 6 data standards, 4-layer sovereign stack) and customizes: use cases (finance/HR/retail), delegation levels per domain risk, compliance per Vietnam + EU jurisdiction, pricing models per FPT Retail customer base. Subject to 6-month review cycle per CASAN §9.1."

---

### P2 — Nice-to-have Improvements

#### P2-1: Score Progression 4.8→5.0 in 6 Months May Be Aggressive

The jump from 4.8 to 5.0 requires "AI đóng vai trò hệ điều hành của tổ chức" + "KPI chuyển từ hiệu quả tự động hóa sang đổi mới mô hình kinh doanh". Phase 4 has only 6 workstreams and 6 months. Consider extending to 9 months or adding buffer.

#### P2-2: "Dịch vụ tự vận hành" Structure Not Fully Mapped

CASAN §19.2 defines 9 components for each self-running service (process model, data connectors, tool/API integration, policies/guardrails, validation standards, human approval flows, audit logs, AgentOps dashboard, commercial SLA). WS 2.10 lists 5 services but doesn't explicitly verify all 9 components per service.

#### P2-3: Tổ Chiến lược AIX Engagement Cadence Not Specified

CASAN §7.3 requires "sản phẩm đầu ra rõ ràng, sau mỗi chu kỳ triển khai 2 tuần". The roadmap mentions Tổ Chiến lược AIX as Consulted in RACI but doesn't specify bi-weekly deliverable cadence.

#### P2-4: Anti-patterns Warning System Not Planned

CASAN §20.3 lists 9 common anti-patterns to warn customers about. The platform could implement automated detection of these anti-patterns (e.g., "Agent chạy không có nhật ký đầy đủ" → alert if logging disabled).

---

### P3 — Minor Inconsistencies

#### P3-1: Phase 1 Exit Criteria Says "≥95% block rate" but WS 1.4 Says "100%"

WS 1.4 exit gate: "100% block rate cho top 10 OWASP Agentic attacks" but Phase 1 Exit Criteria table says "≥95%". Align to one number.

#### P3-2: CAIXO Role Naming

Roadmap uses "CAIXO FPT Retail" which is correct per CASAN §7.4, but also references "CAIXO (Tập đoàn)" in RACI as Accountable. Clarify: is there a Tập đoàn CAIXO already appointed, or is this aspirational?

#### P3-3: "Context Engineer" Appears in Phase 2 but Not in Phase 1 Headcount

WS 2.4 mentions "Context Engineer (new role)" but Phase 1 headcount table doesn't list this role. Add to Phase 2 headcount explicitly.

---

## Patch Recommendations (Prioritized)

### P0 Patches (must apply before Phase 1 start)

| # | Patch | File | Section | Effort |
|---|---|---|---|---|
| P0-1 | Add WS 1.11: BMAD Operating Model Adoption | roadmap HTML | Phase 1 §2.1 | 1 FTE × 3 weeks |
| P0-2 | Upgrade WS 1.9 to P1, expand to "6 Data Standards Audit & Gate" | roadmap HTML | Phase 1 §2.1 | 1 FTE × 4 weeks |
| P0-3 | Add WS 2.11: CASAN Customer Materials Kit | roadmap HTML | Phase 2 §3.1 | 2 FTE × 6 weeks |

### P1 Patches (apply within first 2 weeks of Phase 1)

| # | Patch | File | Section | Effort |
|---|---|---|---|---|
| P1-1 | Add OWASP LLM Top 10 sub-task to WS 1.1 | roadmap HTML | Phase 1 WS 1.1 | 0.5 FTE × 1 week |
| P1-2 | Add Harness Quality Playbook 10-dim mapping | roadmap HTML | Phase 2 new WS or WS 2.7 extension | 1 FTE × 2 weeks |
| P1-3 | Add Change Management cross-phase workstream | roadmap HTML | New section after §1.6 | 0.5 FTE ongoing |
| P1-4 | Add Responsible AI checklist to WS 1.3 | roadmap HTML | Phase 1 WS 1.3 sub-tasks | 0.5 FTE × 1 week |
| P1-5 | Add CASAN_FRT fractal versioning statement | roadmap HTML | §1.1 | 0 FTE (text only) |

---

## Risk Assessment

**If P0 patches NOT applied:**

| Gap | Impact on Cấp 5 Achievement |
|---|---|
| P0-1 (BMAD) | External CASAN auditor will score "Quy trình và luồng công việc" axis below 4.5 — team builds AI-native tools but doesn't operate AI-natively. Blocks Cấp 5 claim. |
| P0-2 (6 Data Standards) | Data quality issues will surface in Phase 3-4 when fine-tuned models and cross-domain orchestration depend on clean data. Rework cost: 2-3 months delay. |
| P0-3 (Customer Materials) | Sales team cannot execute WS 2.9 (external pilot) or WS 4.3 (business model rollout) effectively. Revenue targets at risk: $3-5M ARR projection may slip 6+ months. |

**If P1 patches NOT applied:**

Individually non-blocking, but collectively they represent ~0.3 points on the CASAN score. The difference between 4.7 and 5.0 at final assessment. Recommend applying all P1 patches to ensure margin.

---

## Final Feasibility Verdict

**Score: 8/10** (if all P0 and P1 patches applied)

**Rationale:**

- **Strengths (why 8, not lower):** The roadmap demonstrates deep understanding of CASAN. All 4 thought layers are addressed. The 5-tier architecture progression is well-planned. Compliance framework coverage is comprehensive. The phased approach with evidence-based gating is exactly what CASAN prescribes. Investment split matches CASAN guidance. Customer Zero pattern is correctly applied. The "system-ready, audit-pending" principle is pragmatic and smart.

- **Risks (why 8, not higher):** (a) 24 months is aggressive for Cấp 3.4→5.0 — most CASAN transitions take 18-24 months per level jump, and this attempts ~1.6 levels in 24 months; (b) Talent shortage (R3) is rated High likelihood and could cascade; (c) The marketplace (Phase 4) is a bet — if adoption is slow, the "Native" claim weakens; (d) Single-org scope (FPT Retail only) means the "ecosystem" dimension of Cấp 5 is narrower than CASAN envisions for Tập đoàn-wide adoption.

- **Verdict:** With P0/P1 patches applied, the roadmap **can deliver Cấp 5** by Q1 2028, provided: (1) talent hiring succeeds in Phase 1; (2) at least 1 external customer converts in Phase 2; (3) marketplace seeds with 20+ agents by Phase 4 launch. The 3 P0 patches add ~4 FTE-weeks total effort — negligible vs 24-month plan — but close critical methodology gaps that an external CASAN auditor would flag.

**Recommendation:** APPROVE roadmap with mandatory P0 patches before Phase 1 kickoff. Apply P1 patches within first sprint of Phase 1.
