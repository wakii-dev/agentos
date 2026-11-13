# kb-role-clarify-conflict-precision — Stage 1 · agent `facts` (R-5 / T-5) — done

> Spec: `docs/specs/kb-role-clarify-conflict-precision.html` (R-5, G-5) · Date 2026-10-29 · Not committed.

## Harness location
Governance (publish-gate condition 4 for facts) + its offline audit (`fact_normalize` re-scan). One predicate, two callers.

## Files changed
| File | Change |
|---|---|
| `services/runtime/knowledge/fact_conflict_rules.py` (new, 158 LOC) | `normalise_value` (reuses `kb_scope.fold` + shape-based number canonicalisation), `DocLineage`, `comparable`, `is_value_conflict` (the ONE predicate), `load_lineage` (parameterised SQL, single tenant, `kb_document` ⋈ `kb_collection`), `conflicting_rivals` (gate helper) |
| `services/runtime/knowledge/faq_publish.py` (500/500) | `_gate_one_fact`: `disagreeing = fcr.conflicting_rivals(...)` replaces the whitespace-only `_norm` compare; import added on the existing line. Genuine-conflict branch unchanged (rival retracted, new rejected, `kb_conflict` filed). |
| `services/runtime/knowledge/fact_normalize.py` (393) | `rescan_conflicts` → `_fake_reason` uses `fcr.comparable` + `fcr.is_value_conflict`; new `FAKE_REASON_SAME_VALUE`; `_detect_real_conflicts` groups `(attribute_key, scope)` and counts groups with a conflicting pair under the same predicate; unused `fold` import dropped. |
| `services/tests/test_kb_fact_conflict_rules.py` (new, 204 LOC, 26 tests) | pure normalisation + comparability; PG publish-path (unrelated docs publish both; same doc_code / same category genuine conflict still filed; equal-after-normalising not a conflict); re-scan verdicts match the gate. |
| `fact_store.py` | NOT changed — rival rows already carry `s.document_id`; lineage is loaded in the rules module. |

## Contract / shape
- `kb_conflict`, `kb_fact`: no schema change; only the condition for filing a fact conflict.
- `fact_normalize` JSON report: `by_fake_reason` may now contain `same_value_normalised`; `after_detected` semantics = groups `(attribute_key, scope)` with ≥1 real pair.
- FAQ conflict path (`_gate_one_faq`) untouched.

## Exit gate (PG 5434, mutex held only during pytest)
```
pytest test_kb_fact_conflict_rules.py test_kb_faq_gate.py test_kb_entity_normalize.py \
       test_kb_supersede_dates.py test_kb_retire_status.py  → 86 passed in 15.93s
pytest test_faq_clean.py test_kb_ocr_supersede.py test_kb_sheet_labels.py \
       test_db_pool_routed_sites.py                          → 149 passed
ruff check (4 files) → All checks passed!   lint-guardrails: no finding on these files
LOC: fact_conflict_rules 158 · faq_publish 500 (budget 500) · fact_normalize 393 · test 204
```
No pre-existing failures in these files ⇒ no baseline worktree needed.

## Red-on-revert (test_kb_fact_conflict_rules.py, 26 tests)
| Revert | Result |
|---|---|
| number canonicalisation off | 8 failed |
| fold (case/diacritics/whitespace) off | 5 failed |
| `comparable` always True (rule b) | 3 failed (incl. gate unrelated-docs + rescan) |
| `_gate_one_fact` back to `_norm` compare | 2 failed |
| `rescan_conflicts` back to "same document id" | 1 failed |

## Autonomous decisions (also in spec §Design)
lineage = same doc / fold-equal `doc_code` / direct `supersedes_id` link; category = equal non-NULL `category_id`; unknown lineage ⇒ comparable (file for human); shape-based numbers (`1.500` = 1500, `1,5` = 1.5, dates untouched); FAQ path + same-section dedupe keep raw compare.

## Open for later stages
- R-5 §Verification: run `python -m services.runtime.knowledge.fact_normalize --dry-run --conflicts --tenant long_chau` on CI (read-only) after deploy; record real/fake counts (T-8).
- OQ-1/OQ-2 close-and-restore script is NOT in this stage.
