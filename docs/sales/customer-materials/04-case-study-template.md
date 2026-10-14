# Case Study Template — AgentOps Implementation

> **Customer:** [Tên khách hàng]
> **Industry:** [Ngành]
> **Use Case:** [Tên use case]
> **Duration:** [X] tháng (pilot) + [Y] tháng (scale)
> **Status:** [Live / Pilot / Completed]

---

## Executive Summary

[2-3 câu tóm tắt: khách hàng là ai, bài toán gì, kết quả đạt được]

**Key Results:**
- [Metric 1]: [Before] → [After] ([X]% improvement)
- [Metric 2]: [Before] → [After] ([X]% improvement)
- **ROI:** [X]× trên chi phí triển khai trong [Y] tháng

---

## 1. Bối cảnh Khách hàng

### 1.1 Về Tổ chức

| Thông tin | Chi tiết |
|-----------|----------|
| Tên | [Tên công ty] |
| Ngành | [Retail / Finance / Manufacturing / ...] |
| Quy mô | [Nhân sự / Doanh thu / Chi nhánh] |
| CASAN Level trước | Cấp [N] (score: [X.X]) |

### 1.2 Thách thức

- **Pain point 1:** [Mô tả cụ thể — số liệu nếu có]
- **Pain point 2:** [Mô tả cụ thể]
- **Pain point 3:** [Mô tả cụ thể]

### 1.3 Chi phí của Hiện trạng (Cost of Inaction)

| Hạng mục | Chi phí/năm |
|----------|-------------|
| [Nhân công thủ công] | ₫[X] |
| [Sai sót / phạt] | ₫[X] |
| [Cơ hội bỏ lỡ] | ₫[X] |
| **Tổng** | **₫[X]** |

---

## 2. Giải pháp

### 2.1 Scope Triển khai

- **Use case chính:** [Mô tả]
- **Agents deployed:** [Số lượng] agents ([liệt kê roles])
- **Workflow steps:** [Số] steps, [X] automated, [Y] HITL approval
- **Integration:** [Hệ thống tích hợp: ERP, CRM, ...]

### 2.2 Kiến trúc

```
[Source Systems] → [Fetch Agents] → [Transform] → [AI Processing]
    → [Validation] → [Human Approval] → [Output/Report]
```

### 2.3 Governance

- AI Delegation Level: L[X] (human approves [mô tả])
- Redaction policies: [Số] PII policies active
- Audit trail: 100% operations logged
- Compliance: [ISO 42001 / OWASP / ...]

---

## 3. Kết quả

### 3.1 KPI Dashboard

| Metric | Baseline | After Pilot | After Scale | Target |
|--------|----------|-------------|-------------|--------|
| [Metric 1] | [X] | [Y] | [Z] | [T] |
| [Metric 2] | [X] | [Y] | [Z] | [T] |
| [Metric 3] | [X] | [Y] | [Z] | [T] |
| Processing time | [X] days | [Y] days | [Z] days | [T] days |
| Error rate | [X]% | [Y]% | [Z]% | <[T]% |
| FTE freed | 0 | [Y] FTE | [Z] FTE | [T] FTE |

### 3.2 ROI Calculation

| Component | Value |
|-----------|-------|
| Annual savings (labor) | ₫[X] |
| Annual savings (errors/penalties) | ₫[X] |
| Annual savings (time-to-value) | ₫[X] |
| **Total annual benefit** | **₫[X]** |
| Platform cost (annual) | ₫[X] |
| Implementation cost (one-time) | ₫[X] |
| **Net ROI (Year 1)** | **[X]×** |

### 3.3 CASAN Score Improvement

| Trục | Before | After | Δ |
|------|--------|-------|---|
| Architecture | [X.X] | [Y.Y] | +[Z.Z] |
| Data | [X.X] | [Y.Y] | +[Z.Z] |
| ... | ... | ... | ... |
| **Overall** | **[X.X]** | **[Y.Y]** | **+[Z.Z]** |

---

## 4. Timeline

```
Tuần 1-2:  Diagnostic + Blueprint
Tuần 3-4:  Environment setup + Integration
Tuần 5-8:  Development + Testing
Tuần 9-10: UAT + Training
Tuần 11-12: Go-live + Stabilization
Tuần 13+:  Scale + Optimization
```

---

## 5. Lessons Learned

### What Worked Well
- [Lesson 1]
- [Lesson 2]

### Challenges & How We Solved Them
- **[Challenge]:** [How resolved]
- **[Challenge]:** [How resolved]

### Recommendations for Similar Projects
- [Recommendation 1]
- [Recommendation 2]

---

## 6. Customer Quote

> "[Quote từ sponsor/champion tại khách hàng — 2-3 câu về giá trị nhận được]"
>
> — **[Name]**, [Title], [Company]

---

## 7. Next Steps

- [Expansion plan: thêm use cases, thêm domain]
- [CASAN level target tiếp theo]
- [Timeline dự kiến]

---

*Reference: Customer Zero baseline at `docs/_review/customer-zero-case-study.md`*
*Confidential until customer approves external publication*
