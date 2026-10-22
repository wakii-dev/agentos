# ADR-0091 — The recorded-step list in Dạy việc is not an op-chain edit surface

**Status:** Accepted
**Date:** 2026-10-21
**Decider:** B (Builder) — KhoiPD@fpt.com (spec `teach-recorded-workflow-e2e`, approved in chat 2026-10-21)
**Affected pillars / streams:** Portal UI (`services/ui-v2` recording + teach), Context (recordings), Governance (MCP R-13 submit point)
**Related plan(s):** `docs/specs/teach-recorded-workflow-e2e.html` R-3, R-4, D-4 · rules §3.5 INV-2 · ADR `docs/adr/adr-v2-experience-layer-no-opchain-surface.html`
**Full record:** `docs/adr/adr-recording-step-list-not-opchain-surface.html`

---

## Context

Teachers cannot see or clean up the steps they recorded (scroll, hover, missed clicks) inside Dạy việc. A step table in the device-step card looks like "Các bước xử lý", and INV-2 forbids a second op-chain editor. `ui-v2` deliberately has no op-chain surface at all.

## Decision

- The op-chain is `skill_spec.operations[]`. The recorded-step list is the `steps` of a `skill_recordings` row, which a `fetch{source: recording}` op points at by `recording_id`. The step list never reads or writes `operations[]`, and a contract test enforces that.
- There is one editor with two hosts. `components/recording/StepEditorTable.tsx` and `stepEditorModel.ts`, already used by Recording Studio, gain a `host: "studio" | "teach"` prop, and the teach device-step card embeds them. This also works for a temporary recording (`skill_id` NULL). No second component edits recorded steps.
- Saving creates a new recording version through the existing `services/api/routes_recording_versions.py`. After the save, the server:
  - recomputes the R-13 submit point (`devices/write_approvals.py::commit_point`) and the process fingerprint;
  - rejects a recording that lost its submit step with `recording_invalid`;
  - invalidates standing approvals when a read/write flag changes.
- Noise suggestions are deterministic, with no LLM, and the person decides.
- The parameter and read/write columns write recording data: `PUT /recordings/{recording_id}/params` and the MCP R-13 step effect. They never write ops.

## Consequences

- `StepEditorTable.tsx` must stay at or under 300 LOC; split it if needed.
- Review gates: grep finds no second writer of recording steps, and the contract test stays green.
- Every save mints a recording version, so earlier test-replay evidence becomes stale (R-10).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | A separate step table for Dạy việc | Two editors for one dataset, the exact divergence INV-2 exists to prevent. |
| A2 | View-only, edit in Recording Studio | A temporary recording has no skill and cannot be opened in Studio, and the teacher would have to leave the teach flow. |
| A3 | Model recorded steps as ops in `operations[]` | Mixes two objects, breaks the op family, and opens the forbidden op-chain surface. |
