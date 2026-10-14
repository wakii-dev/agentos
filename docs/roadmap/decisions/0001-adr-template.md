# ADR-NNNN — <Short, imperative title>

**Status:** Proposed | Accepted | Accepted (auto-locked) | Auto-locked-with-gap | Superseded by ADR-XXXX | Deprecated
**Auto-lock rationale:** _(required when status = auto-locked)_ Single decision-maker (vendor.01@frt.vn) + audit-based: the referenced code already implements this shape; ADR codifies the de-facto contract.
**PM revisit deadline:** YYYY-MM-DD _(30 days from acceptance; if not revisited, status auto-renews)_
**Date:** YYYY-MM-DD
**Decider:** vendor.01@frt.vn (single decision-maker for Roadmap Reset; see `docs/plans/roadmap-reset-master-plan.html` §7)
**Affected pillars / streams:** Pillar 03 (FE/UX) · Pillar 04 (BE platform) · Pillar 05 (DevOps) · …
**Related plan(s):** `docs/plans/roadmap-reset-master-plan.html` §4 (D-NNN row)

---

## Context

_Why is this decision needed now?_ What pain in the codebase / roadmap forced it? Cite specific files / commits / docs as evidence. Keep to 1–3 short paragraphs.

If this ADR is **auto-locked**, state explicitly that the rule is being codified from existing implementation and list the evidence file paths with `:line` ranges.

## Decision

_The decision, stated as a normative rule._ Use MUST / SHOULD / MAY (RFC 2119). One paragraph + bullet list is enough — keep the rule short so reviewers can quote it verbatim.

Example shape:

> All approval reasons MUST carry a structured `{category, note}` pair where `category ∈ {compliance, risk, data_quality, process_exception, other}` and `note` is a free-text string ≥ 10 characters.

## Consequences

### Positive
- _What this unlocks; bugs it prevents; future migration cost it avoids._

### Negative
- _Costs / constraints this introduces; what becomes harder._

### Neutral
- _Side effects worth naming but not classified as good/bad._

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | … | … |
| A2 | … | … |

For auto-locked ADRs the only "alternative" worth listing is "do nothing / keep current ambiguity" — and that is rejected by definition because W1.2 exists.

## Implementation Tasks

_Concrete code-level work that W2.x and downstream sprints will pick up._ Every task MUST cite a real file path (and optional `:line-range`) so the reviewer can grep it. Group by layer.

### Backend (`services/api/`, `services/runtime/`)
- `services/api/app.py:XXX-YYY` — _action_

### Frontend (`services/ui/src/`)
- `services/ui/src/.../File.tsx:XXX` — _action_

### Infra (`infra/helm/`, `infra/k8s/`, CI)
- `infra/helm/.../values.yaml` — _action_

### Tests
- `services/tests/test_*.py` / `services/ui/src/__tests__/*.test.tsx` — _what to add_

### Documentation
- `docs/conventions/<file>.md` — _section to add/update_

## References

- Plan: `docs/plans/roadmap-reset-master-plan.html` §4 (decision row), §6 (W1.2 stream)
- SDD: `docs/design/roadmap-reset-master-sdd.html` (W1.2 section)
- Related ADRs: …
- External: RFC links, vendor docs, prior art

---

_This template lives at `docs/roadmap/decisions/0001-adr-template.md`. Copy it as `NNNN-kebab-title.md` for each new decision._
