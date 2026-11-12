# ADR-0105 — Merge WF-HR-07a into `ci` before A signs RAI 1.1.0 (B waiver, CI only)

**Status:** Accepted
**Date:** 2026-11-12
**Decider:** B (Builder), chat 2026-11-12: "thì merge vào ci rồi build"
**Affected pillars / streams:** HR workers (hr-h5) · DevOps (CI build)
**Related plan(s):** `docs/specs/hr-07a-econtract-import-prep.html` (v10), `docs/_handoff/hr-07a-econtract-import-prep-v10.md`, MR agentos!436, GitLab #1997, Jira AIN-1513

---

## Context

Rules §11: a change to an L3+ worker needs A's approval and a Responsible AI checklist before merge; B may waive the checklist only through an ADR. MR !436 updates the L3 worker `wk_hr_h5` (pack `hr-h5-labor-contract-review` 1.0.0 → 1.1.0: WF-HR-07a deployed, WF-HR-07 held). The RAI record `docs/governance/rai/hr-h5-labor-contract-review.json` is written for 1.1.0 (revision 2.0) but still signed for 1.0.0, so `pack_lint` keeps one `[rai]` finding.

The CI build job (`oneclickv4-build-ci`, through the company build tool) always builds the `ci` branch for AgentOS components (build #43434 was forced to `BRANCH: ci`), so testing WF-HR-07a on the CI environment needs the merge.

## Decision

- B waives the RAI signature **as a precondition of merging !436 into `ci`**. The waiver covers the CI environment only.
- The RAI record MUST stay at "Chờ A ký 1.1.0"; nothing in it may be presented as signed.
- Real employee data MUST NOT be used through WF-HR-07a until A signs 1.1.0 and allows it (spec OQ-T8). Tests on CI use the synthetic fixtures and the stored synthetic templates.
- The waiver does not extend to UAT / prod: a promotion beyond `ci` needs A's signature.

## Consequences

### Positive
- WF-HR-07a can be built and tested end to end on CI (Portal, Cowork, aegis → Inside CI) before sign-off.

### Negative
- `ci` carries a pack whose RAI record is not signed for its version (`pack_lint` `[rai]` stays red until A signs).
- On CI, s03 calls the real aegis `lc-inside-hr` (Inside CI may hold real personal data): a tester with HR rights can read profiles through the run. Mitigation: synthetic contract lists; the tool is read-only; Inside checks the caller's own HR right.

### Neutral
- Rollback: set `wf_hr_07a` to `{"deploy": false}` in `packs/authoring/hr-h5-labor-contract-review.json` (or revert !436); WF-HR-07a writes to no system, so nothing needs undoing.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|---|---|
| 1 | Wait for A's signature, then merge | B chose to test on CI first |
| 2 | Build the feature branch by hand on Jenkins ("Build with Parameters") | Needs a person on the Jenkins UI; B chose the merge |
