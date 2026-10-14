# Coherence P0 — DONE (Contracts & canonical model)

> Stage P0 of the teams/new coherence implementation. Contracts only — **nothing wired into propose yet** (P2 does that). No commit (orchestrator commits).
> Branch `harden/uc10-succeed`. SDD: `docs/design/teams-wizard-coherence.html`.

## Contract shapes shipped

### 1. Op-level provenance (Q4) — `operation_kinds.schema.json $defs/operation`
Optional, additive (op without it still validates; schema is `additionalProperties:false` so it is declared explicitly). Left **open** (no `additionalProperties`) for additive lineage fields in P2/P4. Distinct from `source_br` (not reused).
```jsonc
"provenance": {
  "type": "object",
  "properties": {
    "intake_idx": { "type": "integer" },   // 0-based index of the source op in its entry-mode list
    "entry_mode": { "type": "string" }      // "intake" | "analysis"
  }
}
```
TS mirror (`services/ui/src/types/agent-spec.ts` `SpecOperation`):
```ts
provenance?: { intake_idx?: number; entry_mode?: string };
```
`validate_agent_spec` needs **no code change** — schema accept proven by tests (with + without).

### 2. Filter Depth-2 schema (Q3) — `operation_kinds.schema.json`
`keep_rows`/`drop_rows` now both `"then": { "$ref": "#/$defs/rowFilterRule" }`. New `$defs`:
```jsonc
"filterCondition": {
  "type": "object",
  "required": ["column", "op"],
  "properties": {
    "column": { "$ref": "#/$defs/fieldName" },
    "op": { "enum": ["==","!=",">",">=","<","<=","contains","not_contains","startswith","in"] },
    "value": {},               // optional, any
    "ci": { "type": "boolean" } // optional
  },
  "additionalProperties": false
},
"rowFilterRule": {
  "properties": {
    "predicate":  { "$ref": "#/$defs/expr" },
    "conditions": { "type": "array", "minItems": 1, "items": { "$ref": "#/$defs/filterCondition" } },
    "match":      { "enum": ["all","any"] }   // optional; executor defaults "all"
  },
  "oneOf": [ { "required": ["predicate"] }, { "required": ["conditions"] } ]
}
```
- predicate-only stays valid (backward-compat — golden `an_khoa` uses `drop_rows + predicate`).
- conditions+match valid.
- neither → reject; both → reject (oneOf exclusive).
- **`op` enum == the executor's accepted set** (`_intake_filter_rules._MULTI_COND_OPS`) so the schema is honest about what P1 will run.

### 3. Canonical op-chain (Q1) — `services/runtime/ai/work_chain.py` (new, generic, pure)
```python
ENTRY_MODE_INTAKE = "intake"; ENTRY_MODE_ANALYSIS = "analysis"

class OpProvenance(TypedDict, total=False):   # mirrors the schema/TS provenance exactly
    intake_idx: int
    entry_mode: str

@dataclass
class CanonicalOp:
    kind: str | None          # run-time op kind (merge/transform/reconcile/...); None if verb not buildable
    verb: str                 # source-level label (intake verb or analysis kind) — for lineage
    params: dict[str, Any]    # carried through verbatim (per-kind param normalization is executor/synth concern)
    description: str
    provenance: OpProvenance  # {intake_idx, entry_mode}

@dataclass
class CanonicalOpChain:
    ops: list[CanonicalOp]
    entry_mode: str

def intake_transforms_to_chain(transforms: list) -> CanonicalOpChain   # verb→kind via TRANSFORM_OP_TO_PRIMITIVE (SoT)
def analysis_to_chain(analysis: dict) -> CanonicalOpChain              # detailed_operations[].kind passthrough
```
- Reuses `intake_schema.TRANSFORM_OP_TO_PRIMITIVE` (the honesty-gated SoT) — no duplicate verb→kind table.
- Both mappers produce the **same `CanonicalOp` shape** (proven field-by-field): intake verb `filter` and analysis kind `transform` both converge on `kind="transform"`.
- Skeletons are correct + unit-tested but **NOT called by propose** (P2 wires them as the single ingestion normalizer).
- Degrades gracefully on bad input (non-list / non-dict → empty/partial chain, never raises).

### 4. Naming helper (Q2) — `persona_registry.agent_name_for`
```python
agent_name_for(archetype: str | None = None, *, op_kind: str | None = None,
               capability_id: str | None = None, context: str | None = None,
               taken: set[str] | None = None) -> str
```
- Thin wrapper over `resolve_persona` (the ONE persona SoT — **no second table**).
- Uniqueness within a team via the `taken` accumulator set (R-6 per-composition): same role twice → deterministic numeric suffix (`"An Lọc"`, `"An Lọc 2"`). Chosen name is added to `taken`.
- Composer (P2) passes one shared `taken` set across the team's agents.

## Test counts (PG-only harness, kind cluster via `tmp/.test_pg_url`)
- `test_work_chain.py` — **31 passed** (new): provenance with/without, predicate vs conditions both valid + oneOf gate (neither/both rejected, bad op rejected), canonical shape parity (a–d), verb→kind map, graceful degrade, `agent_name_for` uniqueness/reuse.
- `test_agent_spec_validator.py` + `test_persona_registry.py` — green (in a combined **70 passed** run).
- Backward-compat: `test_golden_tax, test_spec_generator, test_operation_synthesizer, test_intake_builder, test_invariants_validator, test_golden_e2e` — **200 passed**.
- `cd services/ui && npx tsc --noEmit` — **0 errors**.

## architecture-conformance §3 — verdict: YES (all 6)
1. Generic pipeline (only generic contracts added; not wired into propose; no per-case file) — **YES**
2. Team of personas (naming helper → role persona; no mega-agent/hardcoded chain) — **YES**
3. No use-case-named production file/function (work_chain/CanonicalOp/agent_name_for/filterCondition all generic) — **YES**
4. Correctness via editing auto-proposed team (provenance + conditions[] are editable contracts for P3 pickers; no hardcoded answer) — **YES**
5. Structurally compared to canonical refs (reused TRANSFORM_OP_TO_PRIMITIVE + resolve_persona; `CanonicalOp.kind` ∈ registry op kinds) — **YES**
6. Fix generic tier, use-case as test (filter Depth-2 at generic schema/+P1 executor; canonical chain is generic ingestion model) — **YES**

teams-wizard-architecture §3: no UI/state change in P0; contracts are the foundation the ONE shared editor (P3) + DraftState chain (P2) build on — not violated.

## P1 wiring note (next stage — Executor Depth-2)
- **`services/runtime/operations/transform.py`**: evaluate `conditions[]` natively (build a row-mask from `column/op/value` + `match` all/any + `ci`) via `_predicate`/`expr_engine`. `{predicate}` must still run (backward-compat). The accepted `op` set == `filterCondition.op` enum shipped here (`== != > >= < <= contains not_contains startswith in`).
- **`services/runtime/ai/_intake_filter_rules.py`**: emit structured `conditions` for the structured shape; `predicate` passthrough for raw — drop the derived-predicate-string path for structured filters (Q3: conditions is the run-time representation, no predicate duality for structured).
- Do **not** touch `work_chain.py` mappers' contract; P2 (not P1) wires them into ingestion/propose. P0 left `params` carried through verbatim — per-kind param normalization (e.g. intake filter `{mode,match,conditions}` → run-time `transform {rules}`) is the synthesizer/executor concern in P1/P2.
- Golden filter tests must stay green; add conditions-eval tests (keep/drop, all/any, ci, missing-value default).

## STOP — no commit (orchestrator commits P0).
