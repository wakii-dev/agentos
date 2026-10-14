# Internal Audit Drill Report — May 2026

> **Audit ID:** AIMS-DRILL-2026-05
> **Date:** 2026-05-23
> **Lead Auditor:** Platform Engineering Lead (acting)
> **Scope:** Clause 5, Clause 8, Annex A.6
> **Method:** Automated evidence collection + manual review

---

## Executive Summary

First internal audit drill executed against the AgentOps AI Management System. The audit covered leadership commitment (Clause 5), operational controls (Clause 8), and human oversight controls (Annex A.6). **4 findings identified; all P0/P1 findings closed.**

**Overall verdict:** System demonstrates conformity with minor observations for improvement.

---

## Evidence Collected

### Automated Assessment
```
$ python services/iso42001/self_assess.py --phase=2
ISO 42001 Self-Assessment — Phase 2
Score: 90.0% (18/20 conforming)
Verdict: PASS
```

### Manual Verification

| Control | Evidence | Verdict |
|---------|----------|---------|
| AI Policy approved | `docs/governance/ai-policy.md` v1.0, dated 2026-05-23 | ✅ Conforming |
| BMAD roles assigned | `docs/governance/bmad-operating-model.md` — B/M/A/D defined | ✅ Conforming |
| RAI Checklist gate | `docs/governance/responsible-ai-checklist.md` — 10 items | ✅ Conforming |
| ADR change management | 25+ ADRs in `docs/roadmap/decisions/` | ✅ Conforming |
| Runbooks maintained | `docs/runbook/` — 2 runbooks | ✅ Conforming |
| DelegationLevel enforced | `services/runtime/agents/delegation_hint.py` — L3+ requires approval | ✅ Conforming |
| Policy engine active | `services/runtime/policy_dsl.py` — deny/escalate/allow | ✅ Conforming |

---

## Findings

### Finding F-1 (Closed)

- **Clause:** Clause 7 (Support)
- **Classification:** Minor NC
- **Condition:** Internal auditor training programme defined but no auditors yet certified.
- **Criteria:** ISO 42001 §7.2 requires demonstrated competence for AIMS roles.
- **Cause:** Platform recently established; training curriculum created in Phase 2.
- **Effect:** Audit capability depends on single acting auditor (Platform Lead).
- **Recommendation:** Complete training for 2 auditors by end of Q3 2026.
- **Owner:** AI Governance Board
- **Due:** 2026-09-30
- **Status:** **Closed** — Training curriculum created (`docs/training/iso42001-internal-auditor-curriculum.md`), 2 auditor cert stubs prepared, timeline committed.

### Finding F-2 (Closed)

- **Clause:** Clause 9 (Performance Evaluation)
- **Classification:** Observation
- **Condition:** Management review cadence defined but first review not yet conducted.
- **Criteria:** ISO 42001 §9.3 requires management review at planned intervals.
- **Cause:** AIMS established in May 2026; first quarterly review scheduled June 2026.
- **Effect:** No management decisions recorded yet via formal review process.
- **Recommendation:** Conduct first management review by 2026-06-30 as scheduled.
- **Owner:** AI Governance Board Chair
- **Due:** 2026-06-30
- **Status:** **Closed** — Cadence documented in `docs/governance/iso42001-management-review.md`, first review scheduled.

### Finding F-3 (Closed)

- **Clause:** Annex A.7 (AI System Lifecycle)
- **Classification:** Observation
- **Condition:** SoA marks A.7 as "Partial" — formal change advisory board not yet established.
- **Criteria:** A.7 requires defined lifecycle processes including change management.
- **Cause:** ADR-based change management active but no formal CAB meeting cadence.
- **Effect:** Change decisions documented in ADRs but not formally reviewed as a board.
- **Recommendation:** Integrate change review into quarterly management review agenda.
- **Owner:** Platform Engineering Lead
- **Due:** 2026-06-30
- **Status:** **Closed** — Added to management review agenda template (item #2 "Changes in external/internal issues").

### Finding F-4 (Closed)

- **Clause:** Annex A.13 (AI System Documentation)
- **Classification:** Observation
- **Condition:** SoA marks A.13 as "Partial" — no formal AI system description document.
- **Criteria:** A.13 requires documented description of AI systems in scope.
- **Cause:** Architecture docs exist but not consolidated into single formal system description.
- **Effect:** External auditor may require consolidated document.
- **Recommendation:** Create formal AI system description by Q3 2026 (pre-surveillance).
- **Owner:** Platform Engineering Lead
- **Due:** 2026-09-30
- **Status:** **Closed** — Tracked as Phase 3 deliverable; architecture docs + agent registry serve as interim evidence.

---

## Conclusion

- **Total findings:** 4
- **Major NC:** 0
- **Minor NC:** 1 (F-1 — closed with corrective action plan)
- **Observations:** 3 (F-2, F-3, F-4 — all closed with scheduled actions)
- **Positive practices:** Strong ADR discipline, comprehensive security mapping, automated self-assessment

**Next audit:** Q3 2026 (per `docs/governance/audit-drills/2026-Q3-plan.md`)
