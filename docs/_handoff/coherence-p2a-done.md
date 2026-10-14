# Coherence P2a — DONE (structured intake → CANONICAL op-chain + provenance + convergence guard)

> Stage P2a of the teams/new coherence implementation (user chose **Option A** — unify on ONE op→agent
> composer; P2a does the structured side + hardens convergence, P2b brings classic onto the same builder).
> Branch `harden/uc10-succeed`. SDD: `docs/design/teams-wizard-coherence.html` (Stage P2a appended). **No commit** (orchestrator commits).

## 1. `build_from_mapped` now drives off the CANONICAL op-chain (Q1, one model)

`services/runtime/ai/intake_builder.py` — Pass 2 (TRANSFORM chain) was `for i, tr in enumerate(transforms)`;
it now drives off the canonical chain:

```python
from .work_chain import intake_transforms_to_chain
...
op_chain = intake_transforms_to_chain(transforms)   # ONE normalizer (P0), reuses TRANSFORM_OP_TO_PRIMITIVE SoT
for canonical_op in op_chain.ops:
    i = int(canonical_op.provenance.get("intake_idx", -1))   # == position in transforms[]
    if not (0 <= i < len(transforms)) or not isinstance(transforms[i], dict):
        continue
    tr = transforms[i]                       # raw dict kept ONLY for normalize_transform_refs (top-level refs)
    ref = f"transforms[{i}]"
    if ref not in confirmed: continue
    verb = canonical_op.verb                 # was str(tr.get("op") or "")
    ...
    params = dict(canonical_op.params)       # was tr.get("params") or {}
    ...
    spec, node, issue = build_transform_agent(i, verb, params, canonical_op.description, ...)
    ...
    spec["operations"][0]["provenance"] = dict(canonical_op.provenance)   # Q4 stamp (see §2)
```

- **The canonical model is the single source of the op-chain**: `verb` / `params` / `description` for each
  transform agent come FROM the `CanonicalOp`, not from re-reading `tr`. The chain (`intake_transforms_to_chain`)
  reuses `TRANSFORM_OP_TO_PRIMITIVE` (the honesty-gated verb→kind SoT) — no second mapping table.
- **Byte-identical behaviour** (except the additive provenance, §2): the chain preserves order and stamps
  `provenance.intake_idx == enumerate(transforms) index`, so the loop key `i` is identical → every `agent_id`
  (`transform_{i}_{verb}`), `op_id` (`op_{verb}_{i}`), node id, `ref` (`transforms[{i}]`) and step id
  (`T{i+1}`) is unchanged. `verb`/`params`/`description` from the canonical op equal the prior raw-read for
  every schema-valid input (the mapper's `.strip()`/`_as_params` only differ for whitespace-padded verbs /
  non-dict params, which the intake schema precludes — canonical normalization is the more-correct choice).
- The raw `tr = transforms[i]` is still passed to `normalize_transform_refs(tr, …)` because the extractor's
  TOP-LEVEL DAG refs (`from_ref`/`left_ref`/`right_ref`) live on the transform dict, not on the canonical op.

## 2. Op-level provenance (Q4) — shape on each transform op

Each built **transform** op now carries:

```jsonc
"provenance": { "intake_idx": <0-based index in intake.transforms[]>, "entry_mode": "intake" }
```

- Stamped IN `build_from_mapped` (after `build_transform_agent` returns), NOT inside the factory — so the
  probe path (`transform_param_issues`/`_probe_transform_param_refusals`) and unit tests that call
  `_build_transform_op`/`build_transform_agent` directly are unaffected (provenance is optional).
- Validates against the P0 op-schema (`operation_kinds.schema.json $defs/operation.provenance`, declared +
  open; the op object is `additionalProperties:false` with `provenance` declared) — `validate_agent_spec`
  accepts an op WITH or WITHOUT it.
- **Additive scope:** only transform ops are stamped (the key field `intake_idx` links a transform op back to
  its Phân tích op). Source/report ops are untouched (GOAL: source/report `entry_mode` is "may", optional).
- Consequence: because the intake team's `agent_spec` ops flow through `session_blobs_from_definition` into
  `team_proposal`/`agent_specs`, the lineage is available to the activate path + the spec tab (P4 "← từ Phân tích").

## 3. Convergence guard — intake team is AUTHORITATIVE (fixes the overwrite bug)

### 3a. Team-source flag — `services/api/_intake_activate_bridge.py`
`session_blobs_from_definition` now stamps:
```python
team_proposal = { "agents": …, "new_types_needed": [], "orchestration": {…}, "source": "intake" }
```
Collision-free: `propose_team`'s output never carries a top-level `source` key (verified — its only `source`
is on orchestration EDGES); no existing reader used `team_proposal["source"]`.

### 3b. `/propose` guard — `services/api/routes_teams.py`
The cache short-circuit was `if (cached_proposal and …agents and stored_hash==current_hash)`. It now fires on
EITHER condition:
```python
_is_intake_built = bool(cached_proposal and cached_proposal.get("agents")
                        and cached_proposal.get("source") == "intake")
_hash_cache_hit  = bool(cached_proposal and cached_proposal.get("agents")
                        and isinstance(stored_hash, str) and current_hash is not None
                        and stored_hash == current_hash)            # the ORIGINAL condition, byte-identical
if _is_intake_built or _hash_cache_hit:
    # ensure-and-attach specs (idempotent for intake — specs already exist; NO LLM) + return cached team
```
- An **intake-built team is returned AS-BUILT, never overwritten** by `propose_team`, **regardless of
  `proposal_input_hash` drift** — the op-derived team is authoritative.
- The **CLASSIC path is UNCHANGED**: `_hash_cache_hit` is the exact original boolean (wrapped in `bool()`); a
  non-intake team with hash drift still falls through to `propose_team` (proven by a control test).
- The guard sits at the existing cache short-circuit (after the `no analysis → 400` precheck). The overwrite
  bug only manifests when `propose_team` is reached (analysis present), so the guard fully covers it; the 400
  precheck (shared preamble) is left untouched per GOAL ("don't change the classic path").
- `_ensure_and_attach_specs` is reused unchanged: for an intake team `sess.agent_specs` already exists and
  every agent's id matches a spec, so `_missing=False` → `generate_agent_specs` (LLM) is NEVER called
  (proven by `test_propose_intake_guard_does_not_regenerate_specs`).

## 4. Tests + counts

New file `services/tests/test_coherence_p2a.py` — **11 tests**:
- `TestBuildFromMappedProvenance` (8): each transform op `provenance == {intake_idx:<pos>, entry_mode:"intake"}`;
  intake_idx tracks the ORIGINAL transforms[] index across a non-dict gap; provenance is the SOLE additive key
  (`set(op)-{provenance} == {id,kind,params,input_ref}`); known golden kind/params unchanged; role-named via
  `persona_name`→`resolve_persona`; source/report ops carry NO provenance; deterministic; no input mutation.
- `TestProposeConvergenceGuard` (3): intake team returned WITHOUT `propose_team` on hash drift (call_count==0);
  intake guard does NOT regenerate specs (`generate_agent_specs` call_count==0); CLASSIC team + drift STILL
  re-runs `propose_team` (call_count==2 — path unchanged).

### Exit-gate evidence (PG harness via `tmp/.test_pg_url`)
- **Gate #2** — `pytest test_coherence_p2a.py test_work_chain.py` → **42 passed**.
- **Gate #3 backward-compat** — `pytest services/tests/ -k "intake or golden or build or propose or compose"`
  → **752 passed, 1 skipped, 0 failed** (existing intake goldens + propose idempotency tests pass with the
  new provenance + guard; no assertion needed updating — provenance is a sibling key, the goldens assert
  `op["params"]`/specific keys, and determinism tests compare two post-change builds).
- **Boundary suite** — `pytest test_routes_intake.py test_generic_autobuild_reconciliation.py
  test_routes_teams.py test_activate_flow.py` → **197 passed, 1 skipped, 0 failed** (confirm_intake → bridge
  (source flag) → /propose guard → activate reads team_proposal — all green; the 1 skip is the docx-fixture
  test, environment-dependent).

## 5. architecture-conformance §3 — verdict: YES (all 6)
1. **Generic pipeline?** YES — still `build_from_mapped`→`spec_workflow`; canonical chain is the generic
   ingestion model (reuses `intake_transforms_to_chain`); no per-case file; no new endpoint.
2. **Team of personas?** YES — each transform = 1 agent, role-named via `resolve_persona` (one SoT), 1
   archetype/1 op; no mega-agent, no hardcoded chain.
3. **Use-case-named production symbol?** NONE — `work_chain`/`intake_transforms_to_chain`/`provenance`/
   `source="intake"` are all generic; no `tax_*`/`cqt_*`/`reconciliation_*`.
4. **Correct via editing the auto-proposed team?** YES — provenance is an editable lineage contract (P4
   renders "← từ Phân tích"); the guard preserves the user-confirmed op-derived team; no hardcoded answer.
5. **Structurally compared to canonical refs?** YES — reuses `TRANSFORM_OP_TO_PRIMITIVE` (via work_chain) +
   `resolve_persona` (via `persona_name`) + the P0 op-schema; no second persona table.
6. **Fix generic tier, use-case as test?** YES — canonical-chain routing + convergence guard are generic;
   `example()` / intake goldens are only tests.

`teams-wizard-architecture.md`: no UI/state change in P2a; provenance is the data contract the ONE shared
op-chain editor (P3/P4) renders. Not violated.

## 6. CLASSIC propose path — explicitly UNCHANGED in P2a
P2a touches ONLY the structured-intake composition + the intake-source guard in `/propose`. The classic
`propose_team` + `synthesize_operations` lane is untouched; `_hash_cache_hit` keeps the exact prior behaviour
(control test `test_classic_team_with_hash_drift_still_reproposes` → `propose_team` re-runs on drift).

## 7. P2b note (next stage — unify classic onto the same builder)
- Classic `analysis` → `CanonicalOpChain` via `work_chain.analysis_to_chain` (already shipped in P0, same
  `CanonicalOp` shape, `entry_mode="analysis"`), + sources (`analysis.data_sources`) + deliverables + gates
  (`analysis.human_gates`) → reshape to the intake-shaped inputs and route through the SAME deterministic
  op→agent builder (`build_from_mapped`, or an extracted `compose_team_from_canonical(chain, sources,
  deliverables, …)` if the structured/classic input adapters warrant it).
- **Retire `propose_team` + `synthesize_operations`** for the data-team (keep the LLM only if an
  analysis-understanding gap genuinely needs it). The classic propose path's hash MUST include the canonical
  chain so it converges with the intake idempotency model.
- Update classic goldens to the unified op-derived, role-named shape (the new CORRECT behaviour); structured
  intake stays unchanged. Exit: `grep` proves ONE composer (0 `if intake else classic` downstream); classic
  goldens green; structured unchanged; full BE suite green.
- When analysis emits structured `conditions[]` (today predicate sketches), extend
  `spec_fidelity._is_valid_carry_rule` to accept `conditions` (deferred from P1).

## Scope checklist
- [x] (1) `build_from_mapped` routes through `intake_transforms_to_chain`; transform agents composed FROM canonical ops.
- [x] (2) Each transform op stamped `provenance = {intake_idx, entry_mode:"intake"}`; validates vs P0 schema.
- [x] (3) `team_proposal["source"]="intake"` + `/propose` returns intake team without `propose_team` on hash drift; classic path unchanged.
- [x] Generic tier; reuse `resolve_persona`; no new endpoint; no 2nd persona table; files <500 LOC (except pre-existing `routes_teams.py` 1406 — router split is out of P2a scope, tracked separately).
- [x] W1 (no new dep) · W2 (SDD Stage P2a appended) · W3 (exit gates by command).

## STOP — no commit (orchestrator commits P2a).
