# kb-role-clarify-conflict-precision — Stage 1 done (2026-10-29)

Reads: `-stage-1-ctx.md`, `-stage-1-facts.md`, `-stage-1-heldout.md` (per-agent detail).

## Files changed
- ctx (R-1/R-2/R-4): `services/runtime/ai/kb_branch.py` (new, 351), `kb_clarify.py` (429), `kb_answer.py` (500),
  `services/runtime/knowledge/conflict_gate.py` (181), tests `test_kb_branch.py` (14), `test_kb_conflict_gate_evidence.py` (5).
- facts (R-5): `knowledge/fact_conflict_rules.py` (new, 158), `faq_publish.py` (500), `fact_normalize.py` (393),
  test `test_kb_fact_conflict_rules.py` (26).
- heldout (T-6 part): bench `documents.yaml` (+8 docs), `cases.yaml` (+15 cases), `heldout.yaml` (+8, now at the 100 cap).

## Contracts
- `kb_clarify.decide(hits, *, question) -> Clarification(options, narrowed)`; `detect` unchanged (tuple | ()).
- `conflict_gate.blocking_conflicts(..., evidence_document_ids=None)`; None = old rule; ids outside pool ignored.
- `fact_conflict_rules.is_value_conflict` / `conflicting_rivals` — one definition for gate + rescan.

## Exit gate (orchestrator, by command)
- ruff clean on all 10 files; budgets hold (kb_answer.py and faq_publish.py exactly 500).
- `pytest services/tests/test_kb_*.py test_faq_clean.py -n 4`: 6099 passed, 3 failed, 5 skipped.
  - `test_kb_openapi_route_coverage` ×2: red on clean HEAD too (pre-existing, ctx agent verified on detached HEAD).
  - `test_kb_settings_admin::...test_put_variant_is_audited...`: passes alone 2/2 → xdist flake, ledger.
- Red-on-revert: ctx 8 reverts all red; facts 5 reverts all red (see agent handoffs).

## Incident
At 12:15 a sub-agent step copied ~28 unrelated files (copies of services/api/*, activities/*, capabilities/*) flat into
`services/runtime/knowledge/` and overwrote `knowledge/__init__.py` (capabilities version) and `faq_provenance.py`
(pre-ADR-0097 version). Orchestrator restored both from HEAD and removed the strays before the gate run above.

## Open for stage 2
R-3 subject verifier; R-6 metrics (hook points: `Clarification.narrowed`, cross-document ask-back, gate `not_in_evidence`);
bench README counts sync; heldout cap is full.
