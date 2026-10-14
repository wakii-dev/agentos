# Coherence P1 — DONE (Executor Depth-2: filter `conditions[]` runs native)

> Stage P1 of the teams/new coherence implementation. Implements **LOCKED DECISION Q3 = Depth 2**:
> the run-time filter op carries `conditions[]` (+`match`) as the **canonical stored representation** —
> the executor evaluates conditions DIRECTLY; **no stored derived `predicate` string** for structured
> filters. `{predicate}` remains a separate raw/expert mode the executor still runs (backward-compat additive).
> Branch `harden/uc10-succeed`. SDD: `docs/design/teams-wizard-coherence.html` (Stage P1 appended). **No commit** (orchestrator commits).

## 1. Shared neutral composer — `services/runtime/operations/_conditions.py` (NEW, ~142 LOC)

Stdlib-only (`json`, `re`), **no `ai/` dependency** — this is the executor-side composer both the run-time op
AND the intake builder import (fixes the wrong-direction dep: executor must not import from `ai/`). Behaviour
**byte-identical** to the old `_intake_filter_rules` privates it was extracted from.

```python
MULTI_COND_OPS: frozenset[str]   # == != > >= < <= contains not_contains startswith in
                                 # == operation_kinds.schema.json $defs/filterCondition.op enum
col_ref(name: str) -> str        # clean ident → bare "CL"; non-ident header → "col[\"Ký hiệu HĐ\"]"
quote_filter_value(raw: str, *, force: bool = False) -> str   # numbers/true/false/null bare; else single-quoted+escaped
compose_one(cond: dict) -> str | None        # {column, op, value?, ci?} → ONE expr sub-expression; None if un-buildable
                                              # ci defaults TRUE (case-insensitive) when absent
compose_conditions(conditions: list, match: str) -> str | None
                                              # join compose_one parts with " and " (all, default) / " or " (any/or/bất kỳ)
                                              # each part parenthesised; None when nothing buildable (fail-closed)
```

- `ai/_intake_filter_rules.py` re-imports these **aliased to the historical underscore names**
  (`col_ref as _col_ref`, `compose_one as _compose_one`, `quote_filter_value as _quote_filter_value`) so existing
  importers (`_intake_build_transforms`, `test_intake_derive_spaced`) that read `_intake_filter_rules._col_ref`
  keep working unchanged.

## 2. Executor native conditions — `services/runtime/operations/transform.py`

`_apply_rule` `drop_rows`/`keep_rows` branch (predicate path **byte-for-byte unchanged**):

```python
conditions = rule.get("conditions"); predicate = rule.get("predicate")
if isinstance(conditions, list) and conditions:
    composed = compose_conditions(conditions, str(rule.get("match") or "all"))  # composed at EVAL time, never stored
    if not composed: raise OperationError(f"{rtype} conditions are empty or un-buildable …", kind="transform")
    mask = row_mask(df, composed, ctx.expr)         # SAME row_mask/expr_engine backend as predicate
elif predicate:
    mask = row_mask(df, predicate, ctx.expr)         # UNCHANGED legacy path
else:
    raise OperationError(f"{rtype} rule missing predicate or conditions", kind="transform")  # error extended to mention conditions
keep = ~mask if rtype == "drop_rows" else mask
```

**Stored op shape** (what propose/intake persists, what P3 editor round-trips):
```jsonc
{ "type": "keep_rows"|"drop_rows",
  "conditions": [ { "column": "...", "op": "==|!=|>|>=|<|<=|contains|not_contains|startswith|in", "value": <any>, "ci"?: bool } ],
  "match": "all"|"any" }       // NO "predicate" key for the structured form
```

## 3. Intake builder emits conditions — `services/runtime/ai/_intake_filter_rules.py`

`filter_rules_or_issue`:
- **structured** `{mode, match, conditions[]}` → `[{type, conditions[], match}]` (structured stored form, **NOT** a
  composed predicate). Buildability gated by `compose_one` (refuse-on-empty preserved); conditions projected to the
  schema shape via `_clean_condition`; `match` normalized to `all`/`any` via `_match_mode`.
- **guided** `{column, predicate}` / **full** `expr:` / **explicit** `rules` → still emit `{type, predicate}` (raw mode, unchanged).

## 4. Boundary-shape consumers (read both ends; patched the predicate-only readers)

| Consumer | Before | P1 |
|---|---|---|
| `intake_column_check._transform_rule_columns` | predicate-only for keep/drop | **+ `conditions[].column`** (column-existence validation parity) |
| `_fixture_synth` required-input-columns | predicate-only | **+ `conditions[].column`** (synth frame carries every column executor reads) |
| `intake_letter_refs` | already handled `conditions[].column` + predicate | unchanged |
| `spec_fidelity` (analysis carry) | predicate-only | unchanged — analysis emits predicate sketches in P1, no mismatch (**P2 note** below) |

## 5. Verification (PG-only harness via `tmp/.test_pg_url`)

- **Exit gate #2** — `test_filter_conditions_exec.py` (NEW) + `test_work_chain.py` → **58 passed**.
  New file proves: keep_rows AND drop_rows; `match` all AND any; every op (`== != > >= < <= contains not_contains
  startswith in`); `ci` true AND false (and absent→default-true); a non-identifier (`Ký hiệu HĐ`) header column;
  value escaping; the FAF001 drop-both intent; and legacy `{predicate}` parity + fail-closed errors.
- **Exit gate #3 backward-compat** — `-k "transform or golden or filter or intake_build"` → **303 passed, 2 skipped, 0 failed**
  (existing predicate filters + golden `an_khoa` `drop_rows+predicate` execute identically).
- Intake suite + consumers (`test_intake_*`, `test_sample_data_generator`) → **241 passed** combined for the touched set.
- **Exit gate #4** — structured shape emits `conditions` (no `predicate`); guided/raw/rules emit `predicate` — asserted in
  `test_intake_filter_rules.py` + a direct unit check.
- **Exit gate #5 layering** — `grep "from services.runtime.ai\|import.*_intake" transform.py _conditions.py` → **no matches** (executor side does not import `ai/`).
- LOC guardrail: `_conditions.py` 142, `transform.py` 213, `_intake_filter_rules.py` 274, `intake_column_check.py` 451, `_fixture_synth.py` 384 — all < 500.

### Tests updated to the new contract (compose-then-store killed)
`test_intake_filter_rules.py` (7), `test_intake_builder.py` (1, renamed `…_predicate`→`…_conditions`),
`test_intake_derive_spaced.py` (2), `test_intake_extractor.py` (1) — all now assert the structured `conditions`
emit and verify run-time behaviour through the shared composer (the executor's eval backend).

## 6. architecture-conformance §3 — verdict: YES (all 6)

1. **Generic pipeline?** YES — composer + executor + intake emit are all generic; no per-case file; no new endpoint.
2. **Team of personas?** YES — P1 touches only the run-time op + intake lowering, not composition/persona.
3. **Use-case-named production file/function?** NO/​YES (none) — `_conditions`, `compose_*`, `filterCondition` are generic; no `tax_*`/`cqt_*`/`reconciliation_*`.
4. **Correct via editing the auto-proposed team?** YES — `conditions[]` is the editable contract the P3 picker round-trips; the executor runs exactly what the user edits, no hardcoded answer.
5. **Structurally compared to canonical refs?** YES — reuses `row_mask`/`expr_engine` (the universal row-eval backend, also used by detect/derive) + the `operation_kinds.schema` op enum; ONE composer SoT for executor + intake.
6. **Fix generic tier, use-case as test?** YES — Depth-2 lives in the generic executor; FAF001 (drop rows containing BOTH strings) is only an E2E test.

`teams-wizard-architecture.md`: no UI/state change in P1 — `conditions[]` is the data contract the ONE shared op-chain editor (P3) edits; not violated.

## 7. P2 note (next stage)

- **Wire the canonical chain into propose** (`work_chain.intake_transforms_to_chain` / `analysis_to_chain`) so the
  intake structured filter flows into the proposed team with `provenance`. When P2 makes the **analysis** lane emit
  structured conditions (today it emits `predicate` sketches), extend `spec_fidelity._is_valid_carry_rule` (and the
  `_canonical_transform_rules` overlay) to accept `conditions` — it is predicate-only today (no P1 mismatch because
  analysis does not yet produce conditions).
- `_fixture_synth` only **discovers** condition columns in P1; generating dirty rows that *match* a `contains`/comparator
  condition (so a trial sample exercises the structured filter) is a P2/P3 enhancement (today it injects null/status-literal
  dirty rows for predicate filters only — safe no-op for conditions).

## STOP — no commit (orchestrator commits P1).
