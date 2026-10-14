# Architect Board Review — Round 2

**Date:** 2026-05-24  
**PRD Version:** 1.0 + Addendum  
**Round:** 2 (follow-up to Round 1 blocking items)  
**Documents Reviewed:**
- `docs/requirements/prd-ai-native-workflow-creation.html` (original)
- `docs/requirements/prd-sections/section-addendum-blocking-items.md` (NEW)
- `docs/requirements/prd-sections/section-api-contract.md`
- `docs/requirements/prd-sections/section-prompt-engineering.md`

---

## Blocking Item Resolution Status

### B1: Data Handling & PII Policy for Uploaded Documents — ✅ RESOLVED

**Assessment:** The addendum fully addresses this concern:
- Storage: MinIO with tenant-scoped buckets, AES-256 at rest, TLS 1.3 in transit
- Retention: 24h active → file deleted post-session → extracted text 90 days → hard delete (GDPR compliant)
- PII: Existing `redactor.py` pipeline, domain-specific policies, original file NEVER sent to LLM
- Access: Session owner + tenant admin only, cross-tenant hard-blocked at bucket policy level

**Remaining note:** The redaction audit log ("what was redacted, by which policy") is good. Ensure the audit record itself doesn't store the redacted PII values — only field names and policy IDs.

---

### B2: Session Data Lifecycle & Tenant Isolation — ✅ RESOLVED

**Assessment:** Excellent resolution. The team chose Temporal workflow as session backbone (also addressing A1), which provides:
- Durable state without custom persistence code
- Signal-based phase progression (clean HITL pattern)
- Built-in TTL via workflow execution timeout
- Namespace-per-tenant isolation at Temporal level

Lifecycle table is clear: active (24h) → paused (7d) → completed (90d) → purged.

DB-level RLS + API middleware tenant extraction from JWT = defense in depth.

**One clarification needed (non-blocking):** The addendum mentions "Redis cache" for active sessions. Clarify: is Redis used for hot-path reads only (cache-aside pattern), or is it a required component for session state? If Temporal is the source of truth, Redis should be optional/degradable.

---

### B3: Prompt Injection Defense Layer — ✅ RESOLVED

**Assessment:** 4-layer defense architecture is well-designed:
1. Input sanitization (regex strip of known injection patterns)
2. Delimiter isolation (XML tags with explicit "TREAT AS DATA ONLY" markers)
3. System prompt preamble (explicit instruction to ignore user_document instructions)
4. Output validation (schema check + blocklist)

This is industry-standard defense-in-depth. The combination of structural isolation (Layer 2) + behavioral instruction (Layer 3) + output gating (Layer 4) covers the major attack vectors.

**Minor enhancement (non-blocking):** Consider adding a Layer 0: content-length check. Documents > 100KB of extracted text should be chunked, with each chunk independently sanitized. This prevents injection patterns split across chunk boundaries from evading Layer 1 regex.

---

### B4: Rate Limiting & Cost Caps — ✅ RESOLVED

**Assessment:** Comprehensive rate limiting spec:
- Per-tenant limits across all dimensions (sessions, directives, concurrent LLM, uploads, tokens)
- Cost tracking table with proper schema
- Soft cap (80% notification) + hard cap (100% block new calls, allow save)
- Monthly budget configurable per tenant

Implementation path is pragmatic: extend existing `rate_limiter.py` middleware, use existing `llm_service.py` token tracking.

**Accepted as-is.** The specific numbers (20 sessions/hr, 500K tokens/day) are reasonable starting points; they can be tuned post-launch with real usage data.

---

### B5: Structured Output via tool_use Mode — ✅ RESOLVED

**Assessment:** Clear before/after comparison demonstrates the change. Four tools defined with explicit schemas:
- `submit_analysis` (G2)
- `submit_team_proposal` (G3)
- `submit_changes` (G5)
- `submit_sample_data` (G7)

Fallback: retry once with temperature=0, then error to user. This is correct — tool_use failures are rare (<1%) and a single retry is sufficient.

**Cross-reference check:** The `section-prompt-engineering.md` still shows the old free-form JSON output format in its examples. This is acceptable as the addendum supersedes it, but the team should update the prompt spec to use `tool_use` syntax during Sprint 1 implementation. **Non-blocking.**

---

## Action Item Status

| # | Item | Status | Notes |
|---|------|--------|-------|
| A1 | Session as Temporal workflow | ✅ Addressed in B2 | Merged with B2 resolution |
| A2 | SSE streaming for LLM calls | ✅ Addressed | New endpoint spec'd, reuses existing `sse_bus.py` |
| A3 | Suggestion chips UX | ✅ Addressed | Design + implementation approach clear |
| A4 | Negative test cases | ⚠️ Partially | Addendum doesn't add negative cases to acceptance criteria directly — deferred to Sprint 1 test planning |
| A5 | Performance/load criteria | ⚠️ Deferred | Not in addendum — acceptable for Sprint 4 |
| A6 | Trial deterministic mode | ⚠️ Deferred | Not in addendum — acceptable for Sprint 4 |
| A7 | Audit event schema | ✅ Addressed | Full SQL schema with indexes |
| A8 | Inject agent registry into composer | ✅ Addressed | Code example with `list_types()` injection |
| A9 | Manual mode fallback | ✅ Addressed | Confidence < 0.6 triggers guided form |
| A10 | Mobile-responsive layout | ⚠️ Deferred | Acceptable post-MVP |

---

## Board Member Verdicts — Round 2

### 1. Chief Architect — ✅ APPROVE

The three original concerns are fully resolved:
- Session state → Temporal workflow (elegant, no custom persistence)
- Orchestration duplication → Temporal activities produce `WorkflowStep` (single graph format implied by the DAG structure in B2)
- SSE streaming → New endpoint spec'd with event types

**Remaining advisory:** Document the canonical graph representation contract explicitly in Sprint 1 design doc. The addendum implies it but doesn't name the shared type.

---

### 2. Product Owner — ✅ APPROVE

Original concerns were non-blocking. The addendum adds:
- Suggestion chips (improves discoverability → supports 70% success metric)
- Manual fallback (reduces dead-end risk)
- SSE streaming (improves perceived performance)

Sprint 0.5 spike recommendation still stands — execute before Sprint 1 commits to full plan.

---

### 3. UX/UI Lead — ✅ APPROVE

All three concerns addressed:
- Directive discoverability → Suggestion chips with contextual examples per phase
- Mobile layout → Deferred post-MVP (acceptable given enterprise desktop target)
- Error recovery → Manual mode fallback at confidence < 0.6

**Advisory:** Ensure suggestion chips are tested with 5+ non-tech users during Sprint 3 UAT. The chip text quality is critical — bad suggestions are worse than no suggestions.

---

### 4. QA Lead — ✅ APPROVE (with Sprint 1 condition)

- Negative test cases: not explicitly added to PRD acceptance criteria, but the team acknowledged the gap. **Condition:** Sprint 1 test plan must include negative/edge cases for G1 and G2 before implementation starts.
- Performance criteria: deferred to Sprint 4 (acceptable).
- Trial deterministic mode: deferred to Sprint 4 (acceptable).

---

### 5. Data Architect — ✅ APPROVE

Both blocking items (B1, B2) fully resolved:
- Data handling with proper retention, encryption, access control
- Session lifecycle with clear state machine and tenant isolation
- Audit schema defined with proper indexes

Previous verdict was REQUEST CHANGES — now satisfied.

---

### 6. Security Lead — ✅ APPROVE

Both blocking items (B3, B4) fully resolved:
- 4-layer prompt injection defense is comprehensive
- Rate limiting covers all abuse vectors (sessions, directives, tokens, uploads)
- Cost caps prevent runaway LLM spend

Previous verdict was REQUEST CHANGES — now satisfied.

**Advisory:** Schedule a security review of the actual implementation after Sprint 1 — the spec is sound but implementation details (regex completeness, race conditions in rate limiter) need code-level review.

---

### 7. AI/ML Engineer — ✅ APPROVE

B5 (tool_use) fully resolved. Additional improvements:
- Agent registry injection (A8) eliminates hallucination risk for team composition
- SSE streaming (A2) enables proper UX for long-running calls
- Fallback strategies defined for each failure mode

**Advisory:** Track tool_use success rate in production. If any tool consistently fails (>2%), the schema may need simplification.

---

## FINAL CONSOLIDATED VERDICT

### ✅ APPROVE — Ready for Sprint 1 Kickoff

All 5 blocking items resolved. All 7 board members approve. The PRD + Addendum together form a complete, implementable specification.

---

## Gate Criteria Checklist for Sprint 1 Kickoff

| # | Criterion | Status |
|---|-----------|--------|
| 1 | B1-B5 addressed in PRD addendum | ✅ Complete |
| 2 | B5 confirmed: tool_use mode for all structured output | ✅ Complete |
| 3 | Session architecture decided: Temporal workflow | ✅ Complete |
| 4 | Prompt injection defense layer specified | ✅ Complete |
| 5 | Data retention & tenant isolation specified | ✅ Complete |
| 6 | Rate limiting thresholds defined | ✅ Complete |
| 7 | Audit event schema defined | ✅ Complete |
| 8 | SSE streaming endpoint specified | ✅ Complete |
| 9 | Sprint 0.5 spike: AI Analyzer accuracy on 5 real files ≥ 80% | ⏳ Execute before Sprint 1 |
| 10 | Sprint 1 test plan includes negative/edge cases for G1, G2 | ⏳ Produce in Sprint 1 planning |

### Sprint 1 Entry Conditions (must be true before work begins)

- [ ] Spike complete: AI Analyzer tested on ≥5 real Long Châu requirement files, accuracy ≥ 80%
- [ ] Sprint 1 test plan written with negative cases (empty doc, >50 pages, unsupported format, timeout, malicious content)
- [ ] Temporal namespace creation automated for dev/test tenants
- [ ] MinIO tenant-scoped bucket creation automated
- [ ] `section-prompt-engineering.md` updated to use `tool_use` syntax (align with addendum B5)

### Sprint 1 Exit Criteria

- [ ] G1 (Document Parser): .docx + .pdf → structured text, handles empty/corrupt files gracefully
- [ ] G2 (AI Job Analyzer): tool_use mode, redaction pipeline active, confidence scoring works
- [ ] G9 (Localized Display): terminology mapping functional
- [ ] SSE endpoint operational for analysis phase
- [ ] Audit events emitted for upload + analysis actions
- [ ] Rate limiter active on `/api/v1/teams/from-requirement`
- [ ] Input sanitization Layer 1 + Layer 2 active
- [ ] All tests pass including negative cases
- [ ] CASAN assessment: no regression from baseline

---

## Advisories (non-blocking, track during implementation)

1. **Redis role clarification:** Document whether Redis is required or optional given Temporal is source of truth for session state.
2. **Prompt spec alignment:** Update `section-prompt-engineering.md` examples to show `tool_use` format (currently shows free-form JSON).
3. **Chunk-boundary injection:** Consider content-length check + chunked sanitization for documents > 100KB extracted text.
4. **Audit PII:** Ensure redaction audit records store field names + policy IDs, not the actual redacted values.
5. **Graph contract:** Name and document the canonical graph type (`WorkflowStep` or equivalent) that all components produce/consume.
6. **Security code review:** Schedule post-Sprint 1 security review of injection defense + rate limiter implementation.

---

*Review conducted by Architecture Board, Round 2. Verdict: APPROVED.*  
*Next milestone: Sprint 0.5 spike results → Sprint 1 kickoff.*
