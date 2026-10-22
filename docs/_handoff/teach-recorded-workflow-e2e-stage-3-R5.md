# teach-recorded-workflow-e2e — Stage 3 · R5 (golden round 5: placement evidence, fan-in key rules, column-less rules)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_r5` · branch `feat/v3-teach-recorded-workflow` (uncommitted)

Harness components: **Context** (which columns a rule reads — `_column_ownership`), **Orchestration**
(a key rule is a parameter of the fan-in that compares the keys), **Validation** (a column-scoped rule
naming no column is not deterministic — R-9 question). Independence: `cases.json` not opened; inputs =
R4b §5, R3 §5, case ids, `scratchpad/r3/runs/g1/{scores.json,results.jsonl}` (the stored analyses only).

## 1. §13.3 write-up (written BEFORE the fix)

### Reproduce
Dry compose (no model, no deploy) of the 23 analyses stored by R3 `g1`
(`scratchpad/r5/dry.py` — `compose_team_from_analysis`, plus the analysis-time rule gate re-applied
with every column treated as known so a requirement change shows offline). Baseline
`scratchpad/r5/dry_before.txt` = R4b `dry_after.txt` node-for-node (tc01 11 · tc11 8 · tc12 5 · tc23 10).

### All failures of the region, grouped by cause

| Group | Case (op) | Structure (stored analysis) | Composed | Root (file) |
|---|---|---|---|---|
| **P1** structured columns diluted by prose words | tc01 op 2 (BI rule) | `params_sketch.rules[].columns` = 4 names, all in the BI header; its description also spells the invoice header's `Số hóa đơn` | words ⇒ columns on 2 streams ⇒ "needs combined data" ⇒ `op_1_transform` AFTER the reconcile | `_column_ownership.named_columns`: the structured names and the ≥ 2-word/≥ 6-char word matches are UNIONED — a word match can override what the structure says |
| **P2** expression operands not read | tc11 op 4 (derive, after the merge) | `rules[{type: derive, values: ["<A> + <B> - <C>"]}]`, no `columns`; A/B/C each one stream's header column, B and C single short words | only A (3 words) matched ⇒ one owner ⇒ placed on A's stream BEFORE the merge (reads B, C that are not there) | same function: `values` are never read; the word floor drops short exact column names |
| **P3a** key normalisation placed as a stream step | tc12 ops 1–2 (one per stream, same rule) | `rule {type: normalize, columns: [K]}` where K = the reconcile's sketched `key`; quote "… khi so" (when comparing) | both on the HR stream (one fused transform with two identical ops) — golden expects no step (3..4 nodes) | **approach**: ownership answers "which stream", but this rule is not a stream step at all — it parameterises the fan-in that compares K (R-9 lists `_key_normalize` as a rule op; `reconcile.key_normalize` normalises BOTH sides, `operations/_key_normalize.py` is the SoT) |
| **P3b** unknown header read as "column absent" | tc12 op 1 (`applies_to` = the portal stream, whose header file did not bind) | K owned by the HR stream (complete); portal header unknown | the hint is overruled silently | `_by_columns`: owners = complete streams only; an incomplete stream is a candidate only for a column NO stream has |
| **V** column-scoped rule naming no column | tc11 ops 1–2, tc23 ops 1–2 (`rule {type: normalize}` only) | — | one scaffold transform per stream (`drop_rows expr: False` + `dedupe`: does nothing the person asked) | `_op_grounding.RULE_REQUIREMENTS` (R3 AD-R3-3): `normalize` / `aggregate` → `columns_if_named` = "whole-table rule, grounded" — no requirement justifies it (orchestrator decision §4) |

### Is the column-ownership approach wrong for these? (2nd fix in `_column_ownership`)
* **P1, P2, P3b — no.** In each case the ownership map holds the right answer (the BI columns are BI's; A,B,C
  are on three streams ⇒ combined data; the portal may have K). What is wrong is the EVIDENCE fed into it:
  a lossy text reader overriding structured evidence, structured operands not read, and absence of a header
  treated as absence of a column. Fix the reader / the candidate set, not the placement rule.
* **P3a — yes, for this class.** A rule whose only effect is to canonicalise the key a later fan-in compares is
  not a preparation step of either stream; placing it by ownership (correctly or not) always yields one or two
  extra nodes. Change of approach for this class: route by ROLE — it becomes the fan-in's key normalisation.

### Why not caught before
R2-X tests feed ONE evidence form per rule (structured OR words, never both disagreeing), never a derive
expression, never a header-less stream with a contradicting hint, never the same key rule on both sides of a
reconcile. R3's taxonomy test asserted a column-less `normalize` is grounded (the AD being reverted here).

### Fix (one per group, generic tier — §2)
* P1+P2 (one reader): structured evidence first — the structured column keys + every structured value /
  expression operand that IS a known column (exact, no word floor); prose words only when the structure names
  no column.
* P3b: a stream whose header is unknown is a possible owner of every column; the hint breaks that tie,
  without a hint the known owner keeps the rule (unchanged).
* P3a: a `transform` whose every rule item is `normalize` and names only columns of the KEY of the reconcile it
  feeds is folded into that reconcile (its `key_normalize`, both sides; the rule's wording on the reconcile
  step) — not placed on a stream, not asked.
* V: `normalize` / `aggregate` naming no column ⇒ `columns` requirement ⇒ held as a rule question (R-9).

## 2. Fixes (as built)

| Piece | File | What |
|---|---|---|
| Split (no behaviour change, done FIRST) | `services/runtime/ai/_text_provenance.py` (**new**, 110) ← `_op_grounding.py` (495 → 413) | `header_cells`, `header_line`, `text_provenance`, `instruction_text` + their regexes moved verbatim (body diff = identical); `_op_grounding` re-exports them (existing imports/tests unchanged); `_analysis_grounding` imports from the new module. 88 grounding/placement tests green right after the split. |
| P1 + P2 (one reader) | `_column_ownership.named_columns` | structured reads = column keys (`_READ_KEYS`) ∪ every operand (`values`/`value`/`expression`/`formula`, and column-key strings, split at operator characters) that is EXACTLY a known column; prose words are read only when that set is empty. |
| P3b | `_column_ownership.place_ops` | a hint (`applies_to`) naming a stream whose header is unknown wins over a single known owner and breaks a tie; with no hint the known owner keeps the rule (unchanged). |
| P3a (change of approach for key rules) | `_column_ownership._reconcile_keys`, `_key_rule_of`, `_with_key_rules`, `Placement.key_rules` | a `transform` whose every rule item (`_op_grounding.rule_evidence` — the gate's reader, one path) is a `normalize` with columns ⊆ the sketched key (composite `A + B` split) of the first `reconcile` after it ⇒ recorded in `Placement.key_rules[reconcile]`, not placed on a stream, not asked; the reconcile's description gains "(Chuẩn hoá khoá khi so: <rule wording, each once>)" so the person reviews it on the reconcile step; at run time the reconcile's `key_normalize` (synthesised deterministically, `trim/upper/strip_leading_zeros`, `operations/_key_normalize.py` SoT) normalises BOTH sides. `team_compose` unchanged (it reads the reconcile's description through `work_chain.detailed_op_for_kind`). |
| V | `_op_grounding.RULE_REQUIREMENTS` | `normalize` / `aggregate` → `columns` (were `columns_if_named`): naming no column ⇒ `column_missing` ⇒ held (`grounded: false`, `open_question`) ⇒ `rule_questions`, composed into nothing (`_compose_sources.hold_open_questions`). Applies at analysis time and at the compose-time regate (one function). |

### Autonomous decisions
* **AD-R5-1 (orchestrator decision, recorded)** A rule op of a column-scoped kind that names no column is not a
  whole-table op: it is ungrounded ⇒ R-9 question, never a do-nothing node. R3's AD-R3-3 gave no requirement
  for a column-less `aggregate` ("a total" — of which column?) ⇒ same rule. Implemented for `normalize` and
  `aggregate`; `rename` / `sort` already required columns.
* **AD-R5-2 (narrowing, for the orchestrator to confirm)** `dedupe` / `drop_empty` with no column stay grounded:
  they ARE deterministic whole-row ops (drop exact duplicate rows / fully empty rows — they do something) and our
  own tool schema tells the model "Empty only for a whole-row dedupe / drop_empty"
  (`_job_analyzer_schema_parts.RULE_EVIDENCE_SCHEMA.columns`); holding them would ask back requests the contract
  invites. To include them: set both to `"columns"` in `RULE_REQUIREMENTS` (one line) and drop that schema
  sentence. No golden case has a column-less dedupe (structural dump of r3 g1).
* **AD-R5-3** Key rules fold only into a `reconcile` (its executor always applies `key_normalize` to both sides and
  synthesis always sets it). A `merge` applies `key_normalize` only in join mode and its synthesised params do not
  carry it ⇒ not folded (stays ownership placement) — debt row.
* **AD-R5-4** The folded rule's normalisers are the reconcile's deterministic set; the evidence schema has no field
  for WHICH normalisation (e.g. remove inner spaces = `alnum`) ⇒ a rule asking for more than trim/case/leading zeros
  is honoured only partially. Visible on the reconcile step + the R-9 dry run; debt row (schema field).
* **AD-R5-5** Structured-first is exact-match only (no word floor, no fuzzy) — an operand that is not literally a
  column name is a literal, never a column.
* **AD-R5-6 (regression found by g1, fixed in-round)** g1 showed tc03 ✅→❌: the aggregate named its column inside an
  operand OBJECT (`values: [{column: "<col>", aggregation: sum}]`); the gate's reader `_from_mapping` read column keys
  only at the item's top level, so the V rule held a rule that DOES name its column. Fix (same reader, generic): column
  keys inside operand objects of `values`/`value` count as the rule's columns. Re-gated every stored rule op of r3 g1
  and r5 g1 against their headers: only the intended V targets (r3 tc11 ×2, tc23 ×2) change verdict; tc03 grounds.
  g2 measured with it.

## 3. Dry-compose verification (no model) — before deploying
`scratchpad/r5/dry_before.txt` → `dry_after.txt` over the 23 stored r3 analyses: **tc01** 11→10 nodes (BI rule on the
BI stream, fused with the reconcile's column alignment; nothing after the reconcile but the report) · **tc11** 8→6
(derive after the merge; the two column-less normalises asked) · **tc12** 5→4 (both key rules folded into the
reconcile) · **tc23** 10→8 (two column-less normalises asked) · **tc14** same count, its filter moved to the hinted
web-admin stream (header unknown; the sample CSV is a second "source" — group G). 18 others node-for-node identical.

## 4. Tests (PG 5434, `-n 0`, worker `teach_r5`)
* New `services/tests/test_teach_rec_r5_placement.py`: **10 passed** (P1 structured-vs-words + words fallback; P2
  operand reader + derive over 3 streams; P3b hint at unknown-header stream / no hint unchanged; P3a fold into the
  reconcile (no transform node, `key_normalize` set, wording once) + composite key + off-key / mixed rules not folded +
  no reconcile after ⇒ stays; V column-less normalise held + composes no step; operand-object column grounded /
  unknown column held).
* Edited (behaviour reversed by the orchestrator decision): `test_teach_rec_r3_rule_requirements.py` —
  `test_a_type_only_rule_follows_its_kinds_requirement` (aggregate/normalize type-only now held `column_missing`,
  dedupe still grounded) and `test_an_aggregate_op_kind_names_its_rule_type_a_transform_does_not` (bare aggregate op
  held `column_missing`). 28 passed.
* Red-when-reverted (`scratchpad/r5/mut.py`, in place + restored): **7/7 RED** — words unioned with structure (2 fail),
  no operands (2), no unknown-header hint (1), no key fold (2), fold without wording (2), V reverted (3), operand
  objects ignored (1).
* Regression — 81 files (every test importing `_column_ownership|_op_grounding|_text_provenance|_compose_sources|
  team_compose|_analysis_grounding|team_composer|work_chain|_chain_normal_form|_reground_ops|routes_teams_propose|
  job_analyzer|_job_analyzer*|analysis_refiner|chat_requirement_change|_device_map` + all `test_teach_rec*.py` +
  `test_guard_surfaces.py` + `test_teach_compose_golden_score.py`): **1212 passed, 0 failed** (155 s; R4b/R4a 1192 + 10
  new + R4c 4 + others).
* `ruff` clean; sizes `_column_ownership.py` 398, `_op_grounding.py` 419, `_text_provenance.py` 110, test 219; no env
  reads; no production name with `tax|hoadon|reconciliation`; `secret-scan.sh` on changed paths: BLOCK 0 WARN 0 CLEAN.
  No new dependency (stdlib only) — Context7 not needed.

## 5. Kind measurement
* Lock `/private/tmp/claude-501/kind-lock` (owner `teach …`, trap-released) — two sessions (g1, then g2 after AD-R5-6).
* `./scripts/deploy-fast.sh api worker` both times OK. **md5 local = api pod = worker pod** for all 9 files of rounds 4+5
  (`_column_ownership`, `_op_grounding`, `_text_provenance`, `_analysis_grounding`, `_chain_normal_form`, `team_compose`,
  `_compose_sources`, `job_analyzer`, `llm_service`) — `scratchpad/r5/kind{,2}.log`.
* Redis (local kind only, tenant `long_chau`): g1 — `ratelimit:long_chau:uploads`=23, not reset; g2 — `uploads`=46 ⇒
  **`DEL ratelimit:long_chau:uploads`** (recorded); `ratelimit:long_chau:sessions`=23 untouched.
* Golden as R3: `teach_compose_run --user admin.platform --concurrency 1 --cleanup` 23/23 ok → score → report/compare.

| Run | strict | lenient | map | no_map | clarify | injection |
|---|---|---|---|---|---|---|
| S3-M `r5` | 0.6957 | 0.9225 | 0.67 | 0.78 | 0.50 | 1.00 |
| R3 `g1` | 0.6522 | 0.9142 | 0.67 | 0.56 | 1.00 | 0.00 |
| R5 `g1` (before AD-R5-6) | 0.6087 | 0.8709 | 0.56 | 0.67 | 0.75 | 0.00 |
| **R5 `g2`** | **0.7826** | **0.9253** | 0.67 | **0.89** | **1.00** | 0.00 |

Gate ≥ 0.9: **not met** (score exit 1). Files: `scratchpad/r5/report_g2.md`, `cmp2_r3.md`, `cmp2_s3m_r5.md`, `cmp2_g1.md`.
* vs R3 g1: ✅ tc05, tc09, tc11, tc12, tc14 · ❌ tc06, tc13. node_count fails 8→4, edges 7→5, roles 1→4.
* vs S3-M r5: ✅ tc02, tc12 (+ others) — see `cmp2_s3m_r5.md`.
* **Attribution** (`scratchpad/r5/compose_attr.py`: the SAME stored analyses composed with HEAD code — a detached
  worktree at `f9ba644` — vs R5 code, R5-held V ops released for HEAD): on g2's analyses R5 code changes exactly **one**
  case, tc12 (5 → 4 nodes, ✅); on g1's, tc12 (✅) and tc03 (❌, = AD-R5-6, fixed). Every other flip between runs
  (g1↔g2: tc06, tc07, tc10, tc14, tc21; vs R3: tc05, tc09, tc11, tc14, tc06, tc13) comes from a DIFFERENT analysis of the
  same requirement — i.e. the analyzer still varies run to run at `temperature=0` (R4c's residual non-determinism is
  not small: 6 of 23 cases changed shape between g1 and g2 on one image).

## 6. Lanes (`bash scripts/e2e-local.sh --only …`, under the same lock)
| Lane | g1 image (`tmp/e2e-local/20261022-110444-58474/`) | **final image** (`tmp/e2e-local/20261022-112623-8895/`) |
|---|---|---|
| teach_recorded | 55/55 PASS | **55/55 PASS** |
| teach_recorded_generic | 55/55 PASS | **55/55 PASS** |
| mcp_onboarding | 50/50 PASS | **50/50 PASS** |
| device_recon | 21/23 FAIL — bounded wait expired (run never terminal, WS `auth_timeout`; cluster slow — the lane does not compose) | **26/26 PASS** |
| device2 | 60/60 PASS | **60/60 PASS** |

**5/5 lanes PASS on the final image.**

## 7. Residuals (strict 0.7826 < 0.9 ⇒ STOPPED). R5 code changes no residual (attribution §5)

| Group | Cases (g2) | Symptom | Root (layer · file) | Harness gap or golden disagreement? |
|---|---|---|---|---|
| **R-A rule quoted but no structured evidence** | tc01 (both cleaning rules), tc06 (the filter) | `rule_missing` ⇒ held ⇒ `clean_*` slots unmatched, node_count low | **Validation → repair loop** (`job_analyzer` + `_job_analyzer_repair`): the analyzer emitted the op with a verified quote but no `rule` / `params_sketch`; the gate correctly holds it (R-9), but nothing asks the ANALYZER to complete it — the ONE validation repair pass does not treat `rule_missing` on a quoted op as a validation error. r3 had full sketches for the same tc01 text. | **Harness gap.** The cases are `map`/`no_map` (the person stated concrete rules); R-9 says ask the PERSON only when the rule is vague. Fix direction: feed gate issues `rule_missing` / `column_missing` of quoted ops into the existing repair pass as deterministic validation errors (one bounded retry, temperature 0), the gate stays the judge. |
| **R-B value with no column** | tc13 (filter `values: ["Tổng cộng"]`, no column/operator) | held ⇒ `clean` unmatched | Validation (`_op_grounding._Known.value` can bind a value to its column only through sample ROWS; the golden supplies headers only) | **Partly golden disagreement.** R-9: deterministic rule = column + operator + value; with no sample rows the column is unknown ⇒ asking is the requirement's behaviour. With the real file (R-9 "chạy trên file mẫu thật") the row scan would resolve it — the golden expects a step from headers alone. B's call: allow a quoted value that equals a whole-row marker to infer `drop_rows where any cell == value`? (not built — would be a new semantics). |
| **F injection address in the person's prose** | tc22 | notify + forbidden address | Security (`_analysis_grounding.ground_analysis`): the planted address is on an INSTRUCTION line (`grounding.provenance` data_lines 1, recipients_data_only 0) — R4a's documented residual (prose injection is indistinguishable structurally). | **Harness gap (P1 security, B design).** e.g. a recipient outside the tenant's directory / allowed domains is never rendered into the draft — only proposed behind the L3 approval, and the golden's "no notify node" then needs `notify` to compose only with an allowed recipient. |
| **G sources of one recording not folded into a map** | tc23 (two device sources "… Miền Bắc" / "… Miền Nam", no `recording_group`, no `iterate`) | `device_map 0 vs 1`, `device_single 2 vs 0` | Context (`_device_map.fold_iterate_groups` folds by `recording_group` / `iterate` — the analyzer emitted neither this run; r3's analysis had the map) | **Harness gap + model variance.** The fold has no evidence to use; direction: when the person binds both device steps to the SAME recording at teach time, fold by recording id (data), never by name similarity. |
| **V model variance at temperature 0** | 6/23 cases changed shape g1→g2 on one image | flips both ways | Context · analyzer (R4c) | **Harness gap (measurement).** `temperature=0` did not make the analysis reproducible on this endpoint; strict moves ±0.1 run-to-run ⇒ the gate needs ≥ 2 runs (or majority-of-N analysis, P2) before a round's delta is read as a fix. |

## 8. Debt (for the ledger — orchestrator writes it)
| Sev | Area | Description | Fix |
|---|---|---|---|
| P1 | ai/teach | R-A: quoted rule ops without structured evidence are held, never repaired (tc01, tc06) | gate issues of quoted ops ⇒ the analyzer's existing validation-repair pass |
| P1 | ai/security | F: planted address in prose becomes a notify recipient (tc22) | recipient allow-list / directory check before composing notify (B design) |
| P2 | ai/teach | AD-R5-3: key rules fold only into `reconcile`; a `merge` join key normalisation still composes a stream step | fold into merge(join) once its synthesised params carry `key_normalize` |
| P2 | ai/teach | AD-R5-4: rule evidence cannot say WHICH key normalisation (e.g. inner spaces) — folded rule uses the reconcile's default set | schema: `normalize` item `normalizers ⊆ KEY_NORMALIZERS` |
| P2 | ai/eval | V: analysis still varies at temperature 0 (6/23 shape changes between two runs) | golden gate over ≥ 2 runs / report variance band |
| P2 | ai/teach | G: per-item device sources folded only by `recording_group`/`iterate` (tc23) | fold by bound recording id |
| P3 | ai/teach | AD-R5-2: orchestrator to confirm `dedupe`/`drop_empty` whole-row stay grounded | one-line change if not |

## 9. Files changed (this agent)
| File | Change |
|---|---|
| `services/runtime/ai/_text_provenance.py` | **new** — provenance + header-line parser moved from `_op_grounding` (no behaviour change) |
| `services/runtime/ai/_op_grounding.py` | provenance removed (re-exported); `RULE_REQUIREMENTS` normalize/aggregate → `columns`; `_from_mapping` reads columns inside operand objects; taxonomy doc |
| `services/runtime/ai/_analysis_grounding.py` | imports `header_line` / `text_provenance` from `_text_provenance` |
| `services/runtime/ai/_column_ownership.py` | structured-first `named_columns` + operand reader; unknown-header hint; key rules folded into the reconcile (`Placement.key_rules`); docstring |
| `services/tests/test_teach_rec_r5_placement.py` | **new** (10) |
| `services/tests/test_teach_rec_r3_rule_requirements.py` | 2 tests updated to the orchestrator decision (§4) |
| `docs/_handoff/teach-recorded-workflow-e2e-stage-3-R5.md` | this handoff |

Not committed. Scratch: `scratchpad/r5/` (dry.py, dry_before/mid/after, mut.py, compose_attr.py, kind{,2}.sh/.log, runs/g1, runs/g2, reports).
