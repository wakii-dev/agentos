# Quarterly Cohort Schedule 2026–2027

> **Version:** 1.0
> **Planning horizon:** 2026-Q2 through 2027-Q4 (7 quarters)
> **Target:** 50 engineers/Foundation cohort; 20 engineers/Professional cohort
> **Owner:** Training & Development Lead

---

## Foundation Certification Cohorts

| Cohort ID | Start Date | End Date | Capacity | Instructor | TA | Status |
|-----------|-----------|----------|----------|------------|-----|--------|
| F-2026-Q2 | 2026-06-01 | 2026-06-30 | 50 | 1 Lead | 2 | `[ACTIVE]` |
| F-2026-Q3a | 2026-07-15 | 2026-08-15 | 50 | 1 Lead | 2 | Planned |
| F-2026-Q3b | 2026-08-15 | 2026-09-15 | 50 | 1 Lead | 2 | Planned |
| F-2026-Q4a | 2026-10-01 | 2026-10-31 | 50 | 1 Lead | 2 | Planned |
| F-2026-Q4b | 2026-11-01 | 2026-11-30 | 50 | 1 Lead | 2 | Planned |
| F-2027-Q1a | 2027-01-15 | 2027-02-15 | 50 | 1 Lead | 2 | Planned |
| F-2027-Q1b | 2027-02-15 | 2027-03-15 | 50 | 1 Lead | 2 | Planned |
| F-2027-Q2a | 2027-04-01 | 2027-04-30 | 50 | 1 Lead | 2 | Planned |
| F-2027-Q2b | 2027-05-01 | 2027-05-31 | 50 | 1 Lead | 2 | Planned |
| F-2027-Q3a | 2027-07-01 | 2027-07-31 | 50 | 1 Lead | 2 | Planned |
| F-2027-Q3b | 2027-08-01 | 2027-08-31 | 50 | 1 Lead | 2 | Planned |
| F-2027-Q4a | 2027-10-01 | 2027-10-31 | 50 | 1 Lead | 2 | Planned |
| F-2027-Q4b | 2027-11-01 | 2027-11-30 | 50 | 1 Lead | 2 | Planned |

**Cadence:** 2 cohorts per quarter starting Q3 2026 (ramp-up: 1 cohort in Q2 2026)
**Annual capacity:** 600 engineers/year (12 cohorts × 50)
**Cumulative target by end 2027:** ≥ 650 Foundation-certified engineers

---

## Professional Certification Cohorts

| Cohort ID | Start Date | End Date | Capacity | Lead Instructor | TAs | Status |
|-----------|-----------|----------|----------|-----------------|-----|--------|
| P-2026-Q3 | 2026-07-01 | 2026-08-15 | 20 | 1 Senior | 2 | Planned |
| P-2026-Q4 | 2026-10-01 | 2026-11-15 | 20 | 1 Senior | 2 | Planned |
| P-2027-Q1 | 2027-01-15 | 2027-02-28 | 20 | 1 Senior | 2 | Planned |
| P-2027-Q2 | 2027-04-01 | 2027-05-15 | 20 | 1 Senior | 2 | Planned |
| P-2027-Q3 | 2027-07-01 | 2027-08-15 | 20 | 1 Senior | 2 | Planned |
| P-2027-Q4 | 2027-10-01 | 2027-11-15 | 20 | 1 Senior | 2 | Planned |

**Cadence:** 1 cohort per quarter (4/year)
**Annual capacity:** 80 engineers/year
**Cumulative target by end 2027:** ≥ 120 Professional-certified engineers

---

## Instructor & TA Capacity Plan

### Foundation Instructors
| Role | Count | Source | Availability |
|------|-------|--------|-------------|
| Lead Instructor | 2 | Internal senior engineers (Professional-certified) | 50% time allocation during cohort |
| Teaching Assistant | 4 | Professional-certified engineers (rotating) | 25% time allocation during cohort |
| Guest Lecturer | Pool of 6 | Domain experts (HR, Finance, Pharmacy, Telecom) | 2h per cohort per domain |

### Professional Instructors
| Role | Count | Source | Availability |
|------|-------|--------|-------------|
| Lead Instructor | 1 | AgentOps Engineering Manager or Senior Architect | 75% time during bootcamp |
| Teaching Assistant | 2 | Senior Professional-certified engineers | 50% time during bootcamp |
| Industry Mentor | Pool of 4 | External partners (Microsoft, AWS, consulting) | Capstone review only |
| ISO Auditor (Module 4) | 1 | Certified ISO 42001 Lead Auditor | 1 week per cohort |

### Capacity Constraints & Mitigations
- **Constraint:** Only 2 qualified Lead Instructors initially (Q2 2026)
- **Mitigation:** Train 2 additional instructors from P-2026-Q3 graduates by Q1 2027
- **Constraint:** Lab infrastructure (kind clusters) limited to 25 concurrent users
- **Mitigation:** Stagger lab sessions (AM/PM split) or provision cloud-based labs
- **Constraint:** ISO auditor availability (external contractor)
- **Mitigation:** Record Module 4 lectures; auditor attends live for Q&A + mock audit only

---

## Ramp-Up Plan

### Phase 1: Pilot (Q2 2026)
- 1 Foundation cohort (50 engineers) — validate curriculum, collect feedback
- Instructors: AgentOps team leads (self-taught from curriculum materials)
- Lab: Local kind clusters on engineer laptops
- Assessment: Manual grading by instructors

### Phase 2: Scale (Q3–Q4 2026)
- 2 Foundation cohorts/quarter + 1 Professional cohort/quarter
- Instructors: Dedicated training team (2 FTE)
- Lab: Shared dev cluster with namespace isolation per student
- Assessment: Partially automated (LMS quiz grading + manual practical review)

### Phase 3: Steady State (2027+)
- 2 Foundation + 1 Professional per quarter (sustained)
- Instructors: 2 Lead + 4 TA (rotating from Professional graduates)
- Lab: Dedicated training cluster (always-on, pre-provisioned)
- Assessment: Fully automated quizzes + semi-automated practical grading

---

## Budget Estimate (Annual)

| Item | Cost (VND) | Notes |
|------|-----------|-------|
| Instructor time (2 FTE × 50%) | 600,000,000 | Senior engineer salary allocation |
| TA time (4 × 25%) | 400,000,000 | Mid-level engineer allocation |
| Lab infrastructure | 200,000,000 | Cloud compute for training clusters |
| External mentors/auditors | 150,000,000 | 4 mentors × 2 days/quarter + ISO auditor |
| LMS platform fees | 100,000,000 | FPT Academy platform allocation |
| Materials & certificates | 50,000,000 | Digital certificates, printed materials |
| **Total annual** | **1,500,000,000** | ~₫1.5B/year (~$60K USD) |

**ROI justification:** 1 prevented AI incident (data leak, compliance violation) saves ≥ ₫5B in penalties + reputation damage. Training 650 engineers/year at ₫1.5B is 0.3% of potential risk exposure.

---

## Key Milestones

| Date | Milestone | Success Metric |
|------|-----------|---------------|
| 2026-06-30 | First Foundation cohort complete | ≥ 40/50 certified (80% pass rate) |
| 2026-08-15 | First Professional cohort complete | ≥ 16/20 certified (80% pass rate) |
| 2026-12-31 | 2026 annual target | ≥ 150 Foundation + ≥ 40 Professional certified |
| 2027-06-30 | Mid-2027 checkpoint | ≥ 400 Foundation + ≥ 80 Professional cumulative |
| 2027-12-31 | 2027 annual target | ≥ 650 Foundation + ≥ 120 Professional cumulative |
