# teach-recorded-workflow-e2e — Stage 3 · R4b (golden round 4: Orchestration — op-graph normal form)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_r4b` · branch `feat/v3-teach-recorded-workflow` (uncommitted)

Harness component: **Orchestration** (the composed op graph → one preparation skill per stream
segment, rules §3 persona = one skill type = one job). Independence: `cases.json` not opened; inputs =
R3 handoff group E, case ids, `scratchpad/r3/runs/g1/{scores.json,results.jsonl}` (failed checks,
composed node/op kinds, the analyses the run stored). No deploy, no golden run (orchestrator measures).

## 1. §13.3 write-up (written BEFORE the fix)

### Reproduce
Dry compose (no model, no deploy) of every analysis stored in `scratchpad/r3/runs/g1/results.jsonl`
through `compose_team_from_analysis` (`scratchpad/r4b/dry.py`, output `scratchpad/r4b/dry_before.txt`)
reproduces the live graphs node-for-node (tc01 11 nodes, tc11 8, tc12 5, tc23 10, tc05 10).

### All failures of the "extra node" family (r3 g1), grouped by cause

| Group | Cases | Count | Structure (composed) | Cause |
|---|---|---|---|---|
| **N — two consecutive same-kind preparation skills on one stream segment** | tc05 (`clean_acct` → `op_0_align` → reconcile: 9 vs 8 top-level, edges 6/7), tc01 (BI → `op_0_align`, + would recur once the BI rule is on its stream), tc02-shape (map stream 3 ops — fused today only because the three ops are adjacent in ONE builder) | 1 failing case now (tc05), latent in every reconcile whose right side has a cleaning step and a column rename | `transform` skill → `transform` skill, single edge, nothing else reads the first | **Orchestration · two builders each own a private fusion** (`_compose_sources._prep_chain` `stage`, `team_compose._build_op_chain` `stage`, both via `fuse_into`/`CLEAN_KINDS`). A preparation op produced by a DIFFERENT builder (the reconcile's column-alignment `op_N_align` built in `_build_op_chain` on a branch output that `_prep_chain` already ended with a cleaning step; a rule released by the compose-time regate; a rule placed after the fan-in next to a branch output) is never compared with its neighbour — fusion is local to whichever loop created the op, not a property of the graph. |
| P1 — rule placed on the wrong side by free-text column words | tc01 (BI rule's structured columns all BI, but its words name the invoice column `Số hóa đơn` ⇒ "spread" ⇒ after the reconcile, `op_1_transform`) | 1 | — | Context · `_column_ownership.named_columns` unions structured names with word matches (structured names do not take precedence). **Not this fix** (§5). tc01 still fails on `gate_0_approval` (an approval not expected) even with placement fixed. |
| P2 — derive expression operands not read as columns | tc11 (derive `Tồn đầu kỳ + Nhập - Xuất` placed on `ton_dau_ky` before the merge: only the long name matched) | 1 | — | Context · `named_columns` reads a derive's `values` expression only through the ≥ 2-word / ≥ 6-char word rule. **Not this fix** (§5). |
| P3 — tie with a header-less stream decided for the complete one | tc12 (`Cổng BHXH` rule placed on `Danh sách nhân sự`: its header file did not bind, the key column is only "owned" by the HR stream) | 1 | — | Context · `_column_ownership._by_columns` treats a known column as absent from a stream whose header is unknown. **Not this fix** (§5). tc12 expects 3..4 nodes, i.e. no cleaning node at all. |
| V — column-less whole-table "normalize" rules compose a node per stream | tc11 (2 + derive), tc23 (2) | 2 | each rule → a `transform` with the scaffold params `drop_rows expr: False` + `dedupe` | Validation/Context · R3 AD-R3-3 grounds `normalize` naming no column as a whole-table rule; synthesis has nothing to build it from. Different streams ⇒ never fusable by this pass (§5). |

### Root cause (group N, the one this agent fixes)
`fuse_into` + `CLEAN_KINDS` + a `stage` variable live inside two op loops
(`_compose_sources.py:_prep_chain`, `team_compose.py:_build_op_chain`). The normal form "one preparation
skill per stream segment" is therefore not a property of the composed graph but of the order in which one
loop happens to emit ops. The design allows a same-kind neighbour from another loop (align, released rule,
post-fan-in rule next to a branch output) to stay a separate node.

### Why not caught before
Round 1's tests (S3-M D-2) assert fusion only inside one builder (three adjacent rules on one stream, or
transform+aggregate after the reconcile); no test composed a branch cleaning step followed by the
reconcile's column alignment, nor asserted idempotence or the never-cross boundaries as graph properties.

### Fix (one mechanism, generic tier)
A canonicalisation pass `_chain_normal_form.canonical_op_graph(specs, nodes, edges)`: over the COMPOSED op
graph (every op already its own skill), a maximal run of skills linked by a single edge (the first's only
consumer is the second, the second's only producer is the first), of the SAME skill type whose registry
category is a deterministic `transform` (skill-type registry facets — not a re-listed kind set) and whose
ops are all single-input (no fan-in kind of `work_chain.FAN_IN_KINDS`), fuses into the first skill: ops in
order, chained op→op by `input_ref` = previous op id (the interpreter's contract), consumers re-pointed.
Never crosses a fan-in (merge/reconcile), a device/fetch step, a map, detect, report, approval, notify, or a
different skill type. Idempotent. Called once in `team_compose.compose_team_from_analysis` before naming,
cards and the runnability gate. The two private fusions (`fuse_into`, `CLEAN_KINDS`, both `stage`s) are
removed.

## 2. Fix (as built)

| Piece | What |
|---|---|
| `services/runtime/ai/_chain_normal_form.py` (**new**, 141 LOC) | `canonical_op_graph(specs, nodes, edges) -> (specs, nodes, edges)` — pure (inputs not mutated), deterministic, fixed point. `is_preparation_skill(spec)`: registry facets `get_category == "transform"` and `get_execution_mode == "deterministic"`, every op in `op_family(type)` and not in `work_chain.FAN_IN_KINDS`, one output, op ids present. Fuse `A → B` only when `A`'s only out-edge is to `B`, `B`'s only in-edge is from `A`, `B` reads exactly `A`'s output, same `skill_type`. Fusion: `B`'s ops appended, first re-chained `input_ref = A.ops[-1].id`; every string equal to `B`'s output name in the other specs re-pointed to `A`'s (inputs, `input_ref`, `left_ref`/`right_ref`, report inputs); edges `B → X` become `A → X`; mission / node desc joined (500 / 120 chars, as before). |
| `team_compose.compose_team_from_analysis` | ONE call over all specs/nodes/edges (sources, MCP reads, branch extras, chain, reports, MCP writes, gate nodes) before naming, the runnability gate and cards. Cards are built from the normalised specs (`spec_by_id`), so fused-away skills have no card and every card carries its final name. |
| Removed (old path) | `_compose_sources.CLEAN_KINDS`, `_compose_sources.fuse_into`, the `stage` fusion in `_compose_sources._prep_chain` and in `team_compose._build_op_chain` (`grep -rn "CLEAN_KINDS\|fuse_into" services` → only historical mentions in docs/handoffs). Each op now becomes its own skill in both loops; the survivor of a run keeps the first op's id (`<src>_prep_0_<kind>` / `op_<i>_<kind>`), so existing ids are unchanged. |

Not changed: `work_chain.py`, `_column_ownership.py`, `_device_map.py`, `scripts/e2e/mock_sites/sites_config.json`,
`scripts/e2e/teach_recorded_steps.py` (the `draft_structure` rule "ONE cleaning step per stream … fused in analysis
order, chained op→op by input_ref" is exactly the normal form; both lane fixtures compose to `top 8 / maps 1` =
`expected_draft`, checked with the lane's own `expected_draft` + `top_level_nodes`).

### Autonomous decisions
* **AD-R4b-1** The pass runs on the composed op graph (every op already one skill via `op_to_skill`), not on a pre-skill
  op list: the reconcile's column alignment and pre-merge are produced inline by `_build_op_chain`, so the graph is the
  only single place where every segment is visible. Fusion keeps the first skill's id / persona; `op_to_skill` stays the
  one op→skill path.
* **AD-R4b-2** "Same preparation kind" = same `skill_type` whose registry facets are `category=transform` +
  `execution_mode=deterministic` (today only `transform`; `mapping` is conditional and excluded). `detect` (category
  assess) stays its own step, as round 1's AD-S3M-5.
* **AD-R4b-3** A link fuses only when exclusive both ways; a producer with a second consumer is never fused (it would
  change what the second consumer reads).

## 3. Measurement (no model, no deploy — dry compose of the stored r3 g1 analyses)
`scratchpad/r4b/dry_before.txt` vs `dry_after.txt`: **only tc05 changes** — 10 → 9 nodes, `so_phu_…_prep_0_transform`
now carries `[transform, transform]` (filter + column alignment) and feeds the reconcile directly. In r3 g1 tc05 failed
exactly `node_count 9 vs 8` + `edges 6/7` with the extra `op_0_align` between `clean_acct` and `match` ⇒ expected to flip
✅ on the next golden (not measured here — orchestrator runs it). The 22 other analyses compose node-for-node identical.

## 4. Tests (PG 5434, `-n 0`, worker `teach_r4b`)
* New `services/tests/test_teach_rec_r4b_normal_form.py`: **10 passed** — run fusion + op order + input_ref chaining +
  consumer re-point; idempotence + no input mutation; never across detect / reconcile; never across a merge or a
  device/fetch step; registry facets (transform/aggregate yes; merge, detect, report, mapping, op outside family,
  unknown type no); non-exclusive producer / consumer; governance nodes; composer: branch cleaning + reconcile alignment
  = one step (reconcile `right_ref` = fused output, no `op_0_align` card); post-fan-in transform+aggregate fused, a
  detect splits; composer output is a fixed point.
* Red-when-reverted (`scratchpad/r4b/mut.py`, in place + restored): **7/7 RED** — pass not wired (3 fail), fan-in kinds
  fused (3), registry facets ignored (1), non-exclusive producer (1), non-exclusive consumer (1), op chaining (4),
  consumer re-point (2).
* Regression: 66 files (every test importing `_compose_sources|work_chain|_device_map|team_compose|team_composer|
  _column_ownership|_chain_normal_form|routes_teams_propose|_reground_ops` + all `test_teach_rec*.py` +
  `test_guard_surfaces.py`): **917 passed, 0 failed** (102 s) — 907 before the new file. R2-X placement tests
  (`test_teach_rec_r2x_placement.py`) and the lane fixture structure test (`test_teach_rec_compose.py` top == 8) green
  unchanged.
* `ruff` clean; sizes `_chain_normal_form.py` 141, `team_compose.py` 470, `_compose_sources.py` 267, test 238; no env
  reads; no production name with `tax|hoadon|reconciliation`; `secret-scan.sh` on changed paths: BLOCK 0 WARN 0 CLEAN.
* Versions: no new dependency (stdlib only) — Context7 not needed.

## 5. Residuals of group E NOT closed by this fix (other cause groups — for B / the orchestrator)

| Group | Cases | Root (file) | Proposed direction |
|---|---|---|---|
| P1 free-text words override structured columns | tc01 | `_column_ownership.named_columns` unions `params_sketch`/`rule` column names with vocabulary words found in the description; the BI rule's words name the invoice stream's `Số hóa đơn` ⇒ "spread" ⇒ placed after the reconcile | structured column names, when present, are the rule's columns; words only when the structure names none. Would also let the BI cleaning fuse with the alignment (one `clean_bi`). tc01 still fails on an unexpected `gate_0_approval` (approval grounding, not structure). |
| P2 derive operands | tc11 | `named_columns` does not read a derive's expression operands (`Nhập`, `Xuất` < 6 chars) ⇒ the derive goes to the one stream owning the long name, before the merge | read operand tokens of a derive expression against the column vocabulary exactly (no word-length floor inside a structured expression) |
| P3 tie with a header-less stream | tc12 | `_column_ownership._by_columns`: a column owned by a complete stream is never considered possibly present on a stream whose header is unknown ⇒ the portal's rule lands on the HR stream (its `applies_to` ignored) — silent misplacement | treat incomplete streams as candidates for every column; let `applies_to` break that tie |
| V whole-table "normalize" rules with nothing to build | tc11, tc23 (one per stream ⇒ never fusable) | R3 AD-R3-3 grounds a column-less `normalize`; synthesis emits a scaffold (`drop_rows expr: False` + `dedupe`) — a node that does nothing the person asked | B decision: hold such a rule as a question (R-9) or fold it into the consumer's key normalisation; golden expects no node |
| Observation | — | `place_ops` asks (`ambiguous`) a rule sketched AFTER a merge when the column it names is on both streams (seen while writing tests) — after a real fan-in the combined data has the column | R2-X owner: a tie after a real fan-in ⇒ main chain |

None of these is in the region this agent fixed; each is a first-attempt item in its own region (P1–P3 R2-X's placement,
V R3's gate). Not patched here (one change, one purpose).

## 6. Debt (for the ledger)
| Sev | Area | Description | Fix |
|---|---|---|---|
| P1 | ai/teach | Placement P1–P3 above (tc01, tc11, tc12) | `_column_ownership`: structured columns first; derive operands; incomplete-stream ties |
| P2 | ai/teach | Column-less whole-table rules compose scaffold-param nodes (tc11, tc23) | B design call (hold vs fold) |
| P3 | ai | Intake lane (`intake_builder.build_from_mapped`) does not run the normal form | call `canonical_op_graph` there too when the intake lane composes ≥ 2 consecutive preparation transforms |

## 7. REQUESTS TO OTHER OWNERS
1. **Orchestrator**: rerun the golden (expect tc05 ✅); ledger rows §6; spec §D-2 note: "one preparation step per stream
   segment is a normal form of the composed graph (`_chain_normal_form.canonical_op_graph`), AD-R4b-1…3".
2. **intake_builder owner** (P3 above), optional.

## 8. Files changed (this agent)
| File | Change |
|---|---|
| `services/runtime/ai/_chain_normal_form.py` | **new** — the normal form pass |
| `services/runtime/ai/team_compose.py` | call the pass; cards from normalised specs; `stage`/`fuse_into` removed |
| `services/runtime/ai/_compose_sources.py` | `CLEAN_KINDS`, `fuse_into`, `stage` removed; docstring points at the pass |
| `services/tests/test_teach_rec_r4b_normal_form.py` | **new** (10) |
| `docs/_handoff/teach-recorded-workflow-e2e-stage-3-R4b.md` | this handoff |
