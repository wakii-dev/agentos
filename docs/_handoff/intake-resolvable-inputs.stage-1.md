# Stage 1 — Backend: degrade-not-refuse + resolvable model (DONE)

> Spec: `docs/specs/intake-resolvable-inputs.html` (Phase 1 / T-1..T-3).
> Branch: `feat/khoipd-intake-resolvable-inputs` (based on MR #359).
> Scope: **backend only** — the deterministic build now DEGRADES a resolvable gap to a
> DRAFT + typed `unresolved[]` (ok=True) instead of dead-ending; genuinely-unbuildable
> ops still refuse (fail-loud). No FE work here (that is Stage 2).

---

## 1. `unresolved` contract (VERBATIM — Stage-2 FE depends on this exact FLAT shape)

`build_from_mapped(...)` return dict GAINS `unresolved` — a list of FLAT dicts:

```jsonc
{
  "step_id":        "T{n}",          // 1-based, ALWAYS == f"T{transform_index+1}"
  "transform_index": 0,              // 0-based index into intake["transforms"]
  "kind":           "source_choice", // | "op_param"
  "label":          "…",             // Vietnamese, user-facing (safe to render as-is)
  "field":          "from_ref",      // source_choice → "from_ref"; op_param → "union_columns"
  "options":        ["BC_113_BRAVO", "Report FRT"]  // source_choice → source display-names
                                                    // (intake source order); op_param → []
}
```

Semantics:
- **Resolvable-only** → `ok=True` + `definition` (a DRAFT) + `unresolved:[…]`.
- **Clean intake** → `ok=True` + `unresolved:[]` + **BYTE-IDENTICAL** `definition` (determinism; verified).
- **Genuinely-unbuildable** (no engine op, e.g. `teleport`; OR multi-source with NO buildable fan-in) → `ok=False` + `issues:[…]` (+ `unresolved` present, default `[]` — never rescues an unbuildable op).

`unresolved` entries are emitted in **intake transform order**; `options` preserve **intake source order** (no dict/set ordering → deterministic).

Two kinds today (one generic mechanism, extensible):
- `source_choice` — a first/branch **single-input** transform is ambiguous (no `from_ref`, `>capacity` confirmed sources) **AND a buildable fan-in exists downstream**. The DRAFT node is wired to the **FIRST source** as a placeholder; `options` = the confirmed producer source display-names. `field="from_ref"`.
- `op_param` — an incomplete-but-buildable **union** (`merge` mode=union with EMPTY `union_columns`). The DRAFT union node is KEPT (mode stays `union`; `merge.py` runs it once columns filled). `field="union_columns"`, `options=[]` (FE sources columns from samples).

---

## 2. Files / functions changed (NO MR #359 duplication)

**NEW** `services/runtime/ai/_intake_resolvable.py` (152 LOC) — the reusable model:
- `Unresolved` dataclass (`to_dict()` → the flat contract; `step_id` derived from `transform_index`).
- `source_choice_unresolved(transform_index, verb, options)`
- `op_param_union_columns_unresolved(transform_index, verb)`
- `incomplete_union_unresolved(spec, transform_index, verb)` — returns the op_param entry IFF the BUILT op is a `merge`/`union` with empty `union_columns`, else `None`. (Additive detection by inspecting the built op — does NOT touch the union param-passing.)

**MODIFIED** `services/runtime/ai/intake_builder.py` (`build_from_mapped`) — T-1 + T-2:
- init `unresolved: list` accumulator; collect `source_display_names` (Pass 1, intake order).
- precompute `multi_join_refusal = multi_source_join_issue(intake, mapped)` ONCE (the single SoT for "≥2 producers + no fan-in", shared with map readiness).
- capacity guard (`~:300`): when `len(inrefs) > capacity` — if `multi_join_refusal is None` (a fan-in exists) → append `source_choice_unresolved` + build a DRAFT wired to `producer_refs[0]` (`is_source_choice_draft=True`, does NOT advance the backbone); ELSE keep the old `issue + continue` refuse (fail-loud).
- after each transform build: `incomplete_union_unresolved(spec, i, verb)` → append op_param if the union is empty (T-2).
- advance guard: `if not is_side_tap and not is_source_choice_draft:` (a draft, like a side-tap, does not become `prev`/terminal → a later ambiguous branch also degrades).
- threaded `unresolved` into ALL return dicts (ok=True, issues refuse, GRAPH_INVALID catch, spec-invalid, arg guards).

**MODIFIED** `services/api/routes_intake.py` (`confirm_intake`):
- capture `built_unresolved = list(result.get("unresolved") or [])` BEFORE the ambiguous-column reassignment (preserved across it).
- persist `new_spec["unresolved"] = built_unresolved` (both built + refused paths).
- return `data.unresolved` on BOTH `built:true` and `built:false` responses.

**MODIFIED** `services/api/_intake_definition.py` (`resolve_definition`):
- threaded `unresolved` through all three definition-carrying returns (build results carry `result.unresolved`; the persisted-definition path carries `spec.unresolved`).

**MODIFIED** `services/api/_intake_routes_read.py` (`get_intake`, GET `/v1/teams/{id}/intake`):
- returns `data.unresolved = spec.get("unresolved") or []` (restores a degraded draft's pending gaps for resume — R-4/R-5).

**MODIFIED** `services/tests/test_intake_builder.py` — +8 tests (see §5).
**MODIFIED** `docs/techdebt/TECHDEBT.md` — TD-0020 (intake_builder.py 596 LOC > 500 guardrail; model already extracted; batch the `build_from_mapped` pass-split with TD-0008).

### NOT touched (MR #359 surfaces — confirmed via `git diff --stat`)
- `services/runtime/ai/_intake_build_transforms.py` (`_split_paired_on`, union param-passing) — **unchanged**.
- `services/runtime/operations/merge.py` (mode=="union" execution) — **unchanged**.
- `services/runtime/specs/schemas/operation_kinds.schema.json` (merge left_on/right_on/union_columns/as) — **unchanged**.
- `services/runtime/ai/contract_validator.py` (merge asymmetric-join acceptance) — **unchanged**.

---

## 3. Route behavior: 200 (draft) vs refuse

- **Draft-with-unresolved** (`ok=True`, `unresolved` non-empty) → `POST /intake/confirm` returns **HTTP 200** `{ok:true, data:{built:true, definition, readiness, unresolved:[…]}}`. NOT a 422/refuse. The definition is persisted + made activatable, but activation stays blocked until unresolved is cleared (Stage-2 R-5 gate; the golden/dry-run net is unchanged).
- **Clean build** (`ok=True`, `unresolved:[]`) → 200, `built:true`, `unresolved:[]` (byte-identical definition to pre-change).
- **Genuine refuse** (`ok=False`) → still HTTP 200 `{ok:true, data:{built:false, issues:[…], op_issues:[…], unresolved:[…]}}` (a build refusal has always been a normal 200 "not built" outcome here, NOT a 500; unchanged — only `unresolved` was added).
- **GET `/intake`** → `data.unresolved` mirrors the persisted `spec.unresolved` (same flat shape) so resume re-shows the pending gaps.

---

## 4. Probe output (real traced intake `/tmp/ts_intake_spec.json`, session ts_c2fb248f8803 shape)

```
ok= True | unresolved= 5 | has_def= True
  {'step_id': 'T1', 'transform_index': 0, 'kind': 'source_choice', 'label': "Bước 'filter' đọc dữ liệu từ nguồn nào? …", 'field': 'from_ref', 'options': ['BC_113_BRAVO', 'Report FRT']}
  {'step_id': 'T2', 'transform_index': 1, 'kind': 'source_choice', … 'options': ['BC_113_BRAVO', 'Report FRT']}
  {'step_id': 'T3', 'transform_index': 2, 'kind': 'source_choice', … 'options': ['BC_113_BRAVO', 'Report FRT']}
  {'step_id': 'T4', 'transform_index': 3, 'kind': 'source_choice', … 'options': ['BC_113_BRAVO', 'Report FRT']}  # normalize
  {'step_id': 'T5', 'transform_index': 4, 'kind': 'op_param', 'field': 'union_columns', 'options': []}
```

**Matches the expected: `ok=True, unresolved=5` (T1–T4 source_choice + T5 op_param union_columns), `has_def=True`.**
(Baseline BEFORE the change on the same input: `ok=False`, 4 "chỉ dùng được 1 nguồn…" issues, no def — the dead-end this spec removes.)

Boundary shape re-verified: every entry has EXACTLY `{step_id, transform_index, kind, label, field, options}` and JSON round-trips (== what is persisted to `team_sessions.data` + sent over the wire).

---

## 5. Tests

Added to `services/tests/test_intake_builder.py` (section 10):
- `test_ambiguous_first_filter_degrades_to_source_choice_not_refuse` — (a) 2 sources, first filter no from_ref + a fan-in join → ok=True + 1 source_choice (T1, field=from_ref, options=["BI","CQT"]); draft wired to first source.
- `test_bare_union_degrades_to_op_param_unresolved` — (b) bare `{"mode":"union"}` → ok=True + op_param (field=union_columns, options=[]); DRAFT union node kept (union_columns=[]).
- `test_clean_single_source_no_unresolved_and_deterministic` — (c) clean single-source → unresolved==[] + `_stable` byte-identical across runs.
- `test_clean_example_build_emits_no_unresolved` — no-regression: `example()` emits no unresolved.
- `test_unknown_op_still_refuses_even_with_degrade` — (d) `teleport` → ok=False, no def, unresolved==[].
- `test_multi_source_single_input_no_fanin_still_refuses_no_degrade` — fail-loud preserved: 2 sources + single filter, NO fan-in → refuse, unresolved==[].
- `test_degraded_draft_build_is_deterministic` — degrade path deterministic (definition + unresolved identical).
- `test_probe_traced_session_degrades_five_unresolved` — synthetic reconstruction of the traced shape → exactly the 5-entry `[T1..T4 source_choice, T5 op_param]` list.
- `test_unresolved_model_flat_shape_and_step_id_derivation` — the `_intake_resolvable` model's flat shape + `incomplete_union_unresolved` fires only for empty union.

**Execution:** pytest conftest requires the orchestrator PG harness (`AGENTOPS_TEST_PG_URL`, a `postgresql://` DSN — SQLite is removed). Verified via the local kind PG (port-forward `svc/postgres-postgresql`):

```
services/tests/test_intake_builder.py .......... 64 passed in 26.84s   (-n0, real PG)
services/tests/{test_routes_intake, test_intake_dry_run_autobind, test_intake_dry_run_gate, test_delete_sample_file}.py
    ............................................ 104 passed in 48.66s   (real PG)
```

All 8 new tests + 56 existing intake_builder tests + 104 API-layer tests green (no regressions). (Also runnable standalone without PG since `build_from_mapped` is pure — 64/64.)

---

## 6. Boundary-shape note for Stage 2 (FE)

The **producer** is `build_from_mapped(...).unresolved` → threaded verbatim through:
- `POST /intake/confirm` → `data.unresolved` (live, on both built + refused);
- `GET /intake` → `data.unresolved` (persisted `intake_spec.unresolved`, for resume);
- `resolve_definition(...)` (dry-run internal) → `unresolved`.

**Consumer (Stage 2) contract to match field-by-field:**
- `step_id` — `snake_case` string `"T{n}"`, 1-based. **Use this to co-locate the panel entry with the op-chain step** (the op-chain editor keys on the same `T{n}` step id — `teams-wizard-architecture INV-2`).
- `transform_index` — 0-based int into `intake.transforms[]`; the resolution WRITES BACK here (a `source_choice` sets `transforms[transform_index].from_ref`; an `op_param` sets `transforms[transform_index].params.union_columns`). Persist resolutions in `DraftState` (R-4), re-run build, `unresolved` shrinks toward `[]`.
- `kind` — enum `"source_choice" | "op_param"`; the FE MUST cover both (source dropdown vs `OpChainEditorCore` mount, spec R-3). Unknown kinds → treat as blocking + surface generically (fail-safe).
- `field` — `"from_ref"` (source_choice) or `"union_columns"` (op_param); the target param path the resolution writes.
- `options` — `list[str]`. For `source_choice` these are **source DISPLAY-names** (what the FE renders in the dropdown AND what resolves back — the builder's `_register_source_name` already maps a display-name `from_ref` → the produced output ref, so writing the chosen display-name into `from_ref` is sufficient). For `op_param` it is `[]` — the FE sources union-column candidates from `sample_columns` (OQ-3: free-text fallback when samples absent).
- `label` — pre-localized Vietnamese; render as-is (do NOT re-key i18n on it).

**Activation gate (Stage 2, R-5):** block "Kích hoạt" while `unresolved` is non-empty. A draft is viewable/editable but not activatable; the trial/dry-run + golden-gate remain the output-correctness net (finance-safety preserved — a degraded draft never ships silently-wrong).

**Determinism caution:** the build is byte-reproducible; a resolution that mutates `intake` then re-runs build must keep intake/source ordering stable (the builder emits `unresolved` in intake order; do not reorder).

---

## 7. Not committed / pushed (per task). Next: Stage 2 (FE — DraftState `unresolved[]` + `resolutions{}`, shared `OpChainEditorCore` picker-editability for union/asymmetric-join, "Cần bạn xác nhận" panel + activation block).
