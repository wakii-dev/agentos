# teams-wizard-coherence — Stage P6b done (TRUE one canonical model)

> Branch `harden/uc10-succeed`. Autonomous; **NOT committed/pushed** (per task). Prose VI, code EN.
> SDD: `docs/design/teams-wizard-coherence.html` → "Stage P6b".

## TL;DR

Senior-review **P3**: `work_chain.analysis_to_chain` (the `CanonicalOpChain` dataclass) was **UNUSED in production** — the classic lane built its op-chain via in-module `_chain_kinds` + `_op_description` and only CONVERGED with intake at `op_to_agent`. P6b **relocates** the chain-coherence/fan-in normalization INTO `work_chain` so the classic composer literally **builds** a `CanonicalOpChain` and **consumes** `chain.ops` → `op_to_agent` — exactly as `intake_builder` consumes `intake_transforms_to_chain`. Both lanes now literally build + consume the ONE dataclass = true one model. **Team structure unchanged** (relocation, not redesign): byte-identical kinds/order/fan-in head/agents/wiring/provenance.

## Where the fan-in/coherence logic now lives → `work_chain.py` (179 → 329 LOC)

Moved from `team_compose` into the canonical-model home:

- **Taxonomy:** `CHAIN_OP_KINDS = {merge, aggregate, transform, reconcile, detect}`, `FAN_IN_KINDS = {reconcile, merge}`, `_RECONCILE_MARKERS`.
- **Detection:** `is_reconciliation(analysis)` (public; was `_is_reconciliation`), `_analysis_text`.
- **Normalization:** `_normalize_analysis_kinds(analysis, *, n_sources)` — the ported `_chain_kinds` body (reconcile-as-fan-in-head, prepend `merge` for ≥2 sources w/ no fan-in, drop `reconcile` for a single source, floor = `transform`).
- **Matcher:** `detailed_op_for_kind(analysis, kind)` — the FIRST kind-match with a **non-empty** description (exactly the op the old `_op_description` selected). Feeds BOTH the op `description` (here) and the op `source_br` (composer) → keeps them coupled.

## `analysis_to_chain` signature (dual-mode, no-branch)

```python
def analysis_to_chain(analysis: dict[str, Any], *, n_sources: int | None = None) -> CanonicalOpChain
```

- `n_sources is None` (default) → **RAW structural pass-through**: 1:1 with `detailed_operations` (kind passes through, `verb` mirrors, `params` ← `params_sketch`, `intake_idx` = detailed index). Mirrors `intake_transforms_to_chain` — the shape-parity contract. **Preserves every existing `test_work_chain` assertion** (those call `analysis_to_chain(analysis)` with no n_sources).
- `n_sources` given → **COHERENT normalized chain** (the classic composer's ingestion normalizer): `_normalize_analysis_kinds` → ordered kinds; each `CanonicalOp` carries `kind` + matched `description` (stripped) + `params_sketch` + `provenance{intake_idx = chain position, entry_mode='analysis'}`.

`CanonicalOp` stays **exactly 5 fields** (`kind, verb, params, description, provenance`) — `test_work_chain._CANONICAL_FIELDS` pin honoured; `source_br` is NOT a canonical field (it's an op-schema field the composer stamps).

## How `team_compose` consumes the chain (`compose_team_from_analysis`)

```python
chain = analysis_to_chain(analysis, n_sources=len(source_outputs))
chain_specs, ... = _build_op_chain(analysis, chain, source_outputs)
```

`_build_op_chain(analysis, chain, source_outputs)` now **iterates `chain.ops`**:
- `kind = canonical_op.kind or "transform"`; `idx = canonical_op.provenance["intake_idx"]` (chain position) → `agent_id = f"op_{idx}_{kind}"`.
- params = `synthesize_op_params(kind, ...)` — **still synthesized** (the analysis sketch params are not buildable run-time params); this stays in the composer (work_chain is a pure leaf).
- `source_br` = `detailed_op_for_kind(analysis, kind).get("source_br")` (same matched sketch as the description) — stamped on the op only when present.
- `mission`/`node_desc` = `canonical_op.description or f"Bước {kind}."`; `provenance = dict(canonical_op.provenance)`.
- Wiring unchanged (reconcile left/right, merge fan-in, &gt;2-source pre-merge, linear single-input). The pre-merge wiring artifact keeps `{intake_idx: idx, entry_mode: ENTRY_MODE_ANALYSIS}` (shares the reconcile's idx).

## Retired (logic now in work_chain) — `team_compose.py` (440 → 384 LOC)

`_chain_kinds`, `_op_description`, `_CHAIN_OP_KINDS`, `_FAN_IN_KINDS`, `_RECONCILE_MARKERS`, `_analysis_text`, `_is_reconciliation`.

**Kept:** `_ARCHETYPE_FOR_KIND` (kind→archetype agent map) + a DRY drift-guard `assert set(_ARCHETYPE_FOR_KIND) == CHAIN_OP_KINDS` (import-time; no drift between the two SoTs).

`grep -rn "_chain_kinds" services/runtime/ai/` → **0** (verified, after clearing stale pyc).

## Structural-equivalence evidence (byte-identical)

- **RECON_ANALYSIS** (2 sources, recon intent, no detailed): chain `[reconcile, detect]`, fan-in head = reconcile; 5 spec agents; `op_0_reconcile`→**An Trí**, `op_1_detect`→**An Lan** (P6a goldens unchanged); chain ops `provenance.entry_mode='analysis'` at intake_idx 0,1; source/report ops carry none.
- **Finance E2E** (`mock_analyze`, 4 input sources, detailed `[merge, transform, detect]`): chain `[merge, transform, detect]`, merge fan-in head; descriptions carried onto mission; `source_br` = **BR-06 / BR-03 / BR-05** preserved on ops. Byte-equivalent to the old `_op_description` path.
- The **unchanged** `test_coherence_p2b` / `test_coherence_p6a` / `test_generic_autobuild_reconciliation` passing IS the equivalence proof.

## Golden updates

**None.** No existing assertion was changed or weakened. The classic team is byte-identical, so p2a/p2b/p6a/generic-autobuild goldens pass as-is. Only ADDED tests.

## Test counts (verified by command)

1. **Exit #1** — `test_work_chain + test_coherence_p2b + test_coherence_p6a + test_coherence_p6b`: **73 passed** (29.2s). `grep _chain_kinds` → 0.
2. **Exit #2** — backward-compat `-k "compose or team or golden or build or intake or work_chain or propose or coherence"`: **1019 passed, 4 skipped, 0 failed** (436s).
3. **Exit #3** — no-branch grep → identical to baseline; only the ingestion op-source selection (`routes_teams.py:632 if _is_intake_built or _hash_cache_hit`) + invariant docstrings (`team_compose.py:20`, `routes_teams.py:664`) + intake-lane type-guards (`intake_builder.py:134-141`). **Zero new branches.**

New tests: `test_coherence_p6b.py` (12) + `TestAnalysisToChainNormalized` in `test_work_chain.py` (9) = 21 new.

## architecture-conformance §3 (6 Qs) = YES (all 6)

1. **Generic pipeline, no per-case file?** YES — `analysis_to_chain` + `compose_team_from_analysis` generic; coherence is universal rules (fan-in head / merge / reconcile-drop), no per-use-case symbol.
2. **Team of personas (1 archetype, 1 job)?** YES — only RELOCATED where the chain is built; archetype/op/wiring/shape unchanged (proven by goldens + smoke).
3. **Use-case-named file/fn → test only?** YES — no use-case name added; both modules generic; reconcile/CQT/e-wallet only in fixtures.
4. **User reaches correctness by EDITING (edit form + golden-gate)?** YES — composer still synth BUILDABLE params (starting point); user edits via Đặc tả; no hardcoded answer.
5. **Structurally compared to canonical refs?** YES — chain matches `builtin_usecase*_team` shape; both lanes via `op_to_agent` SoT + the same `CanonicalOpChain` dataclass.
6. **Use-case failure → fix generic tier?** YES — the P3 debt fixed at the generic tier (work_chain = canonical-model home); reconciliation is only a test.

## P6c note (next)

- **Pass-through mode** (`n_sources=None`) is used ONLY by shape-parity tests; production always passes `n_sources`. If a "single mode" is desired, P6c could split a `normalize_chain(chain, *, n_sources)` step and keep `analysis_to_chain` always-raw — but dual-mode keeps the test contract clean + avoids churn. Not required.
- **`source_br`** is still not a `CanonicalOp` field (5-field shape pinned by `test_work_chain._CANONICAL_FIELDS`). The composer re-reads it via `detailed_op_for_kind` (one small double-match through ONE shared matcher). If P6c wants the canonical model to carry the BR-trace, extend the shape + update `_CANONICAL_FIELDS` + set `source_br=[]` on the intake lane for parity.
- **`params_sketch`** is carried in `CanonicalOp.params` (normalized mode) but the composer ignores it (synthesizes buildable params). Lineage-only — not a bug.

**STOP — no commit (per task).**
