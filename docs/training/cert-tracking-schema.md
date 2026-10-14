# Certification Tracking Schema

> **Version:** 1.0
> **Status:** Specification only — `[DEFERRED-INFRA]` for actual DB integration with FPT Academy
> **Purpose:** Define the data model for tracking engineer certifications across internal and external programs

---

## Database Schema

### Table: `certifications`

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | UUID | PK, DEFAULT gen_random_uuid() | Unique certification record ID |
| `engineer_id` | VARCHAR(50) | NOT NULL, FK → employees.id | FPT employee ID |
| `cohort_id` | VARCHAR(30) | NOT NULL | Cohort identifier (e.g., F-2026-Q2, P-2026-Q3) |
| `cert_type` | VARCHAR(20) | NOT NULL, CHECK IN ('foundation', 'professional', 'external') | Certification tier |
| `cert_name` | VARCHAR(100) | NOT NULL | Full certification name |
| `status` | VARCHAR(20) | NOT NULL, CHECK IN ('enrolled', 'in_progress', 'passed', 'failed', 'expired', 'revoked') | Current status |
| `enrolled_at` | TIMESTAMPTZ | NOT NULL, DEFAULT NOW() | Enrollment timestamp |
| `completed_at` | TIMESTAMPTZ | NULL | Completion timestamp (pass or fail) |
| `awarded_at` | TIMESTAMPTZ | NULL | Certificate award timestamp |
| `expires_at` | TIMESTAMPTZ | NULL | Expiry date (12mo Foundation, 24mo Professional) |
| `revoked_at` | TIMESTAMPTZ | NULL | Revocation timestamp (if applicable) |
| `revocation_reason` | TEXT | NULL | Reason for revocation |
| `score_overall` | DECIMAL(5,2) | NULL | Overall percentage score |
| `score_breakdown` | JSONB | NULL | Per-module/dimension scores |
| `evidence_links` | JSONB | NULL | Array of evidence URLs (projects, audits, deployments) |
| `certificate_url` | VARCHAR(500) | NULL | URL to digital certificate (blockchain-verified) |
| `issuer` | VARCHAR(100) | NOT NULL, DEFAULT 'FPT Academy' | Issuing organization |
| `external_cert_id` | VARCHAR(100) | NULL | External vendor certification ID (for co-certs) |
| `metadata` | JSONB | NULL | Additional metadata (instructor, cohort notes, etc.) |
| `created_at` | TIMESTAMPTZ | NOT NULL, DEFAULT NOW() | Record creation |
| `updated_at` | TIMESTAMPTZ | NOT NULL, DEFAULT NOW() | Last update |

### Table: `cohorts`

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | VARCHAR(30) | PK | Cohort identifier (e.g., F-2026-Q2) |
| `cert_type` | VARCHAR(20) | NOT NULL | foundation or professional |
| `start_date` | DATE | NOT NULL | Cohort start date |
| `end_date` | DATE | NOT NULL | Cohort end date |
| `capacity` | INTEGER | NOT NULL | Maximum enrollment |
| `enrolled_count` | INTEGER | NOT NULL, DEFAULT 0 | Current enrollment |
| `lead_instructor` | VARCHAR(50) | NULL | Instructor employee ID |
| `status` | VARCHAR(20) | NOT NULL, CHECK IN ('planned', 'active', 'completed', 'cancelled') | Cohort status |
| `pass_rate` | DECIMAL(5,2) | NULL | Calculated after completion |
| `nps_score` | DECIMAL(3,1) | NULL | Student satisfaction NPS |

### Table: `cert_attempts`

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | UUID | PK | Attempt record ID |
| `certification_id` | UUID | FK → certifications.id | Parent certification |
| `attempt_number` | INTEGER | NOT NULL | 1, 2, or 3 |
| `attempted_at` | TIMESTAMPTZ | NOT NULL | Attempt timestamp |
| `result` | VARCHAR(10) | NOT NULL, CHECK IN ('pass', 'fail') | Attempt result |
| `score` | DECIMAL(5,2) | NOT NULL | Score achieved |
| `score_breakdown` | JSONB | NULL | Per-component scores |
| `graded_by` | VARCHAR(50) | NULL | Grader employee ID (NULL = auto-graded) |
| `notes` | TEXT | NULL | Grader notes or system notes |

---

## Indexes

```sql
CREATE INDEX idx_certifications_engineer ON certifications(engineer_id);
CREATE INDEX idx_certifications_status ON certifications(status);
CREATE INDEX idx_certifications_cohort ON certifications(cohort_id);
CREATE INDEX idx_certifications_expires ON certifications(expires_at) WHERE status = 'passed';
CREATE INDEX idx_cohorts_status ON cohorts(status);
CREATE INDEX idx_cert_attempts_cert ON cert_attempts(certification_id);
```

---

## Sample Queries

```sql
-- Engineers with expiring certifications (next 30 days)
SELECT e.name, c.cert_name, c.expires_at
FROM certifications c JOIN employees e ON c.engineer_id = e.id
WHERE c.status = 'passed' AND c.expires_at BETWEEN NOW() AND NOW() + INTERVAL '30 days';

-- Cohort pass rate
SELECT cohort_id, cert_type,
  COUNT(*) FILTER (WHERE status = 'passed') * 100.0 / COUNT(*) AS pass_rate
FROM certifications GROUP BY cohort_id, cert_type;

-- Engineers with both Foundation + Professional
SELECT engineer_id FROM certifications
WHERE status = 'passed' AND cert_type IN ('foundation', 'professional')
GROUP BY engineer_id HAVING COUNT(DISTINCT cert_type) = 2;
```

---

## Integration Points

| System | Direction | Data | Status |
|--------|-----------|------|--------|
| FPT Academy LMS | Inbound | Enrollment, scores, completion | `[DEFERRED-INFRA]` |
| HRIS (HR system) | Inbound | Employee data, department, manager | `[DEFERRED-INFRA]` |
| Digital Certificate Platform | Outbound | Certificate issuance trigger | `[DEFERRED-INFRA]` |
| AgentOps Dashboard | Outbound | Team certification status widget | `[DEFERRED-INFRA]` |
| Reporting (BI) | Outbound | Quarterly metrics export | `[DEFERRED-INFRA]` |

---

## `[DEFERRED-INFRA]` Notes

Actual database integration deferred until:
1. FPT Academy LMS API access granted (pending IT approval)
2. HRIS integration contract signed (HR department)
3. Digital certificate platform selected (blockchain vs. traditional)
4. AgentOps dashboard widget designed (UX team)

Current tracking: manual spreadsheet + `docs/training/foundation-cohort-*.md` / `professional-cohort-*.md` status documents.
