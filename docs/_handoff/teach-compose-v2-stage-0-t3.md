# teach-compose-v2 — Stage 0 · T-3 (agent t3) — process_ir base: metrics + enums

> Spec: docs/specs/teach-compose-v2.html (R-12, D-6, D-9, D-14, D-3/D-8 normalizer enum) · 2026-10-22

## Files (all new)
| File | LOC | Role |
|---|---|---|
| `services/runtime/ai/process_ir/__init__.py` | 7 | package docstring only — **no import side effects** (metrics register only when `process_ir.metrics` is imported) |
| `services/runtime/ai/process_ir/enums.py` | 150 | shared closed vocabularies (T-4/T-5/T-6/T-8) |
| `services/runtime/ai/process_ir/metrics.py` | 149 | 6 D-14 metrics on the default `prometheus_client` REGISTRY + bounded `record_*` helpers |
| `services/tests/test_process_ir_metrics.py` | 145 | 15 tests |

Harness component: Observability (AgentOps) + shared Validation vocabulary. Template: `services/runtime/ai/metrics.py` (module-level collectors, default registry) + `services/api/intake_source_metrics.py` (closed-label recorder that rejects unknowns, never breaks the flow).

## Enum values (exact — import, don't re-type)
`from services.runtime.ai.process_ir.enums import ...` (all `StrEnum`, so `== "string"` works and JSON-serialises as the string)

- `PendingReason` (D-6): `rule_not_expressible`, `rule_needs_values`, `schema_invalid`, `evidence_missing`, `rule_no_effect`, `column_missing`, `business_check_failed`.
- `PENDING = "pending"` (node `kind`/`status` of a D-6 pending node).
- `ApprovalIntent` (D-9): `approve`, `notify`, `output`, `none`; `KEPT_APPROVAL_INTENTS = frozenset({ApprovalIntent.APPROVE})`.
- `TRANSFORM_NORMALIZERS` (tuple, Rule IR `Normalize.normalizer` enum, D-3) = `("strip_apostrophe", "trim", "upper", "lower", "lstrip_zeros", "alnum", "date")` — **derived** from `ai/_intake_normalize_rules._NORMALIZE_OP_ALIASES` values minus `_CAST_OP` (`"number"`, which is a `cast`). Test runs every value through `operations/transform._normalize_series` ⇒ red if the executor drops one.
- `KEY_NORMALIZERS` (D-8 reconcile/join `key_normalize`) = re-export (same object) of `operations/_key_normalize.KEY_NORMALIZERS`: `("trim", "strip", "upper", "lower", "strip_leading_zeros", "lstrip_zeros", "digits_only", "strip_apostrophe", "alnum")`.
- `IrElement` (metric `element` label + `ai_invocations` feature suffix `teach_ir.<element>`): `source`, `step`, `rule`, `output`, `notification`, `approval`, `param`.
- `StepKind` (D-2 `Step.kind`): `clean`, `merge_concat`, `join`, `aggregate`, `reconcile`.
- `RuleStepKind` (D-3 row steps): `keep_rows`, `drop_rows`, `select_columns`, `rename`, `derive`, `normalize`, `dedupe`, `aggregate`.
- Label enums: `ExtractOutcome` (`valid|repaired|question|error`), `ConsensusResult` (`agreed|split`), `RuleCompileResult` (`compiled|refused`), `DryrunResult` (`pass|fail|no_rows`).
- `COMPILE_NODE_KINDS` = `RuleStepKind ∪ StepKind` values (allowed `node_kind` label).

## Metrics (D-14) + recorder API
`from services.runtime.ai.process_ir import metrics as ir_metrics`
| Metric | Labels | Recorder |
|---|---|---|
| `agentos_teach_ir_extract_total` | element, outcome | `record_extract(element, outcome)` |
| `agentos_teach_ir_extract_seconds` (Histogram, buckets 0.5…60 like `llm_latency_seconds`) | element | `observe_extract_seconds(element, seconds)` |
| `agentos_teach_ir_consensus_total` | element, result | `record_consensus(element, result)` |
| `agentos_teach_ir_pending_total` | reason | `record_pending(reason)` |
| `agentos_teach_ir_rule_compile_total` | node_kind, result | `record_rule_compile(node_kind, result)` |
| `agentos_teach_ir_dryrun_total` | result | `record_dryrun(result)` |

Recorders accept enum members or plain strings; a value outside the closed set ⇒ `WARNING "... rejected unknown <label> label"` and **no** series created; a registry exception ⇒ `WARNING "... metric write failed"` (never raises into compose). Collectors also exported (`IR_EXTRACT`, `IR_EXTRACT_SECONDS`, `IR_CONSENSUS`, `IR_PENDING`, `IR_RULE_COMPILE`, `IR_DRYRUN`).

## Tests (real)
- `pytest -n 0 -p fi_private_template services/tests/test_process_ir_metrics.py` (PG 5434, private template `agentos_v2_t3_tmpl`) ⇒ **15 passed in 8.36s**. Private DBs `agentos_v2_t3_tmpl`, `agentos_flip_v2_t3` dropped afterwards.
- `ruff check services/runtime/ai/process_ir services/tests/test_process_ir_metrics.py` ⇒ All checks passed.
- Covers: 6 names in `generate_latest(REGISTRY)` + exact label names; increments; unknown labels rejected (incl. user text); failure swallow; D-6/D-9 values; KEY_NORMALIZERS identity with executor + `reconcile._KEY_NORMALIZERS`; every TRANSFORM_NORMALIZER executes in `_normalize_series`, unknown op raises `OperationError`.

## Decisions (AD-*)
- **AD-T3-1** Two normalizer enums, not one: Rule IR `normalize` step compiles to transform `normalize` (`_normalize_series` vocabulary, has `date`, no `digits_only`/`strip_leading_zeros`); D-8 reconcile `key_normalize` check uses `KEY_NORMALIZERS`. Collapsing them would either let `digits_only` into a transform op (runtime "unknown normalize op") or drop `date`. R-2's "`strip_leading_zeros` accepted or refused by name" is T-6's call: it is in KEY_NORMALIZERS but not TRANSFORM_NORMALIZERS.
- **AD-T3-2** Transform normalizer table derived from `_NORMALIZE_OP_ALIASES` (the canonical alias table `_rule_compilers.NORMALIZERS` already imports), because `_normalize_series` is an if-chain with no exported constant; drift is caught by the execution test.
- **AD-T3-3** `IrElement` includes `rule` (rule IR extraction per step) — T-4 owns the per-element split; if it needs another element value it must be added in `enums.py` (else the recorder rejects it).
- **AD-T3-4** `unverified_no_rows` (D-7 node state) is NOT a PendingReason; dry-run metric records it as `no_rows`.

## Debt
- None new. Note: `_NORMALIZE_OP_ALIASES` / `_CAST_OP` are underscore-private names imported cross-module (same as `_rule_compilers.py` already does) — candidate P3 to expose a public `TRANSFORM_NORMALIZE_OPS` constant in `operations/transform.py` later.

## Requests
- None. Context7: not used — `prometheus_client` 0.26.0 (installed, `.venv/bin/pip show`) with the same `Counter`/`Histogram` API as `ai/metrics.py`; no new dependency (`unverified` for latest-version check).
