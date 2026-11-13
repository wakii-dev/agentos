# teach-recorded-workflow-e2e — Stage 3 · R3 (golden round 3: op-grounding operator taxonomy)

Owner: KhoiPD@fpt.com · 2026-10-22 · agent `teach_r3` · branch `feat/v3-teach-recorded-workflow` (uncommitted)

Harness component: **Validation** (`services/runtime/ai/_op_grounding.py` — the rule-parameter gate).
Independence: `cases.json` not opened. Analysis uses `scores.json`, case ids and STRUCTURAL dumps of
`scratchpad/r2i/runs/g1/results.jsonl` (op kind, rule `type` / `operator` vocabulary words, column/value
COUNTS, grounding issue codes — no description, column or value text).

## 1. §13.3 write-up (written before the fix)

### Reproduce
`scratchpad/r2i/runs/g1` (R2-I, image of commit `0cf9f65`): strict 0.5652, lenient 0.8907. Structural dump of every
rule op (`transform`/`detect`/`aggregate`) of all 23 analyses: 28 rule ops, 16 held (13 wrongly, 3 correctly).

### Groups (g1, every held rule op classified)

| Group | Held ops (case) | Count | Structural shape | Issue |
|---|---|---|---|---|
| **A** non-comparing rule held for a value | tc01 ×3 items (normalize, dedupe, aggregate), tc02 ×2 (normalize, aggregate), tc03 (aggregate), tc04 (aggregate + 1 value), tc08 (aggregate), tc11 (derive, 3 columns), tc12 ×2 (normalize) | 10 ops / 8 cases (tc02, tc12 pass anyway) | item `{type: T, operator: T, columns: [..]}` — the operator field repeats the TYPE word (`aggregate`/`normalize`/`dedupe`/`derive`/`rename`) | `value_missing` (9), `value_not_literal` (1: tc04 aggregate's value = its function word) |
| **B** column-vs-column comparison | tc09 (`filter lt`, 2 columns, 0 values) | 1 | comparing operator, operand = second column | `value_missing` |
| **C1** derive with an expression but no input column | tc16 (`derive`, 0 columns, 1 multi-word value) | 1 | expression only | `column_missing` |
| **C2** type-only item of a known kind | tc23 (`params_sketch.rules = [{type: aggregate}]`) | 1 | no columns/operator/values ⇒ filtered out of evidence | `rule_missing` |
| (correct holds — must stay) | tc18 (`rule {type: filter}` only), tc19, tc21 (no `rule`, no sketch) | 3 | vague: comparing type with no column/operator/operand, or no evidence at all | `column_missing`+`operator_missing` / `rule_missing` |
| **D** quoted extra ops | tc13 (extra `detect` + transform), tc05 (approval) | 2 cases | quote IS in the person's text | none — not a gate defect (left; §5) |

### Root cause by layer (Validation · `_op_grounding.py`)
* **A** — `_from_mapping` (:133) reads `operator = item.operator or item.op` without checking the
  operator vocabulary, so a type word becomes "the operator"; `rule_issues` (:198-202) then demands a literal
  value for **any** non-unary operator. The gate had no notion of WHICH rule kinds compare: only `filter`/`flag`
  (`_COMPARING`) were special-cased for `operator_missing`, the value rule was applied to everything.
* **B** — `rule_issues` (:199) treats "comparing operator without `values`" as `value_missing`; the operand of a
  comparison may be a second grounded column (`_Known.value` accepts a header as a value, but only when it is
  in `values`).
* **C1** — `rule_issues` (:191) requires a column for every type except `dedupe`/`drop_empty`; a derive's
  operand is its expression, its new column is an output.
* **C2** — `rule_evidence` (:149) discards items carrying only a `type`, so a known-kind rule is reported as
  `rule_missing` instead of being judged by its kind's requirement.

**Why round 2 did not catch it**: R2-Y's tests and fixtures used only comparing rules (`filter`/`flag` with
operators from `OPERATORS`) plus one `{type: "x", op: "is_empty"}` sketch; no test fed a concrete
non-comparison rule (aggregate / normalize / derive / dedupe / rename), nor the model's `operator = <type>` shape,
nor a column-vs-column comparison. The requirement per kind lived implicitly in two `if`s, not as data.

### Fix (one mechanism, generic tier) — §2
An explicit **operator taxonomy as data**, owned by `_op_grounding.py` (the existing vocabularies `RULE_TYPES` /
`OPERATORS` there are already the gate's SoT; the tool schema in `_job_analyzer_schema_parts.RULE_EVIDENCE_SCHEMA`
duplicated them inline — it now imports them, one list):
`RULE_REQUIREMENTS: rule type → requirement class` (`compare` | `columns` | `columns_if_named` | `derive`),
an operator counts only when it is in `OPERATORS`, a type word in the operator field is read as the type.

## 2. Fix (one mechanism, `_op_grounding.py` — Validation tier)

| Piece | What |
|---|---|
| `RULE_REQUIREMENTS` (new, data) | `filter`/`flag` → `compare` · `rename`/`sort` → `columns` · `dedupe`/`drop_empty`/`normalize`/`aggregate` → `columns_if_named` · `derive` → `derive`. Documented per class in the module. `RULE_TYPES = tuple(RULE_REQUIREMENTS)` (same order as before). |
| `_from_mapping` | operator kept only when in `OPERATORS`; a rule-type word in `operator`/`op` names the type when `type` is absent/unknown. |
| `requirement(ev)` (new) | class of an item; a type outside the taxonomy is `compare` when it carries an operator (e.g. `checks[] {op, value, column_role}`), else `columns`. |
| `rule_evidence` | an item that names only a known rule type is evidence; an op of kind `aggregate` with no item is a bare aggregate (`_KIND_RULE_TYPE`); `transform`/`detect` with nothing stay `rule_missing`. |
| `rule_issues` | every named column grounded (all classes); `column_missing` for `compare`/`columns` with none and for a `derive` with neither columns nor expression; operator + operand checks ONLY for `compare`: values each grounded (unchanged literal/sample/column/`RUN_DATE` rule) or, with no value, ≥ 2 grounded columns (column-vs-column). Values of non-compare rules are not operands — never literal-checked. |
| `_job_analyzer_schema_parts.RULE_EVIDENCE_SCHEMA` | `type` / `operator` enums now `list(RULE_TYPES)` / `list(OPERATORS)` imported from the gate (the duplicate inline lists removed — one vocabulary). Tool schema content unchanged (same values, same order). |

No vague-word list; R-9 holds stay for: a comparison with no column / operator / operand, a value nobody wrote,
a column nobody wrote, a `transform`/`detect` with no evidence, and any model `open_question`.
Structural replay of the 16 held ops of `r2i/g1` through the new `rule_issues` (column/value checks stubbed true, so
only the requirement logic is exercised): the 13 group A/B/C holds → `[]`; tc18 → `column_missing, operator_missing`,
tc19/tc21 → `rule_missing` (unchanged).

Decisions (autonomous):
* **AD-R3-1** The taxonomy lives in `_op_grounding.py` (the gate already owned `RULE_TYPES`/`OPERATORS`; the
  schema had a byte-identical copy). The schema imports it — no second list. `spec_fidelity._VALID_RULE_TYPES` and
  `_conditions.MULTI_COND_OPS` are different vocabularies (executor `params_transform` / expr symbols), not reused.
* **AD-R3-2** A derive with no input column is grounded by its expression + the op's verified quote (B's direction);
  the expression text itself is not parsed for column names.
* **AD-R3-3** `aggregate`/`normalize`/`dedupe`/`drop_empty` naming no column are whole-table rules (grounded);
  `rename`/`sort` must name a column.

## 3. Tests (PG 5434, `-n 0`, worker `teach_r3`)
* New `services/tests/test_teach_rec_r3_rule_requirements.py`: **28 passed** (generic sales/HR words: aggregate
  ×2 shapes, normalize, dedupe-via-op-word, derive with inputs, rename with new name, sort — each as `rule` and as
  `params_sketch`; column-vs-column; 5 held comparison shapes; derive expression-only / empty; type-only items;
  `aggregate` vs `transform` op kind; schema ↔ taxonomy; compose-time regate).
* Red-when-reverted (`scratchpad/r3/mut.py`, in place + restored): **5/5 RED** — operator vocabulary (1 fail),
  compare-only value check (21), column-vs-column (1), derive expression (1), type-only evidence + kind default (3).
* R2-Y vague-rule tests (`test_teach_rec_r2y_grounding.py`, 18): green unchanged.
* Regression: 77 files (same selection as R2-I: every test importing `_analysis_grounding|_compose_sources|
  _device_map|_job_analyzer_output|_job_analyzer_schema_parts|analysis_refiner|chat_requirement_change|job_analyzer|
  _column_ownership|_op_grounding|team_compose|team_composer|work_chain|_reground_ops|routes_teams_propose` +
  `test_teach_rec*.py` + `test_guard_surfaces.py` + `test_teach_compose_golden_score.py`): **1169 passed, 0 failed**
  (129 s) — R2-I 1141 + 28 new.
* `ruff` clean; sizes `_op_grounding.py` 395, `_job_analyzer_schema_parts.py` 384, test 184; no env reads;
  `secret-scan.sh` on changed paths CLEAN; no production name with `tax|hoadon|reconciliation`.

## 4. Kind measurement
* Lock `/private/tmp/claude-501/kind-lock` (owner `teach …`, trap-released; verified absent after).
* `./scripts/deploy-fast.sh api worker` → both rollouts OK. md5 local = api pod = worker pod for
  `_op_grounding.py` (a63b40…) and `_job_analyzer_schema_parts.py` (2034b3…).
* **Redis (local kind only)**: `ratelimit:long_chau:uploads` was **46** (limit 50/day; 23 needed) ⇒ `DEL
  ratelimit:long_chau:uploads` (recorded); `ratelimit:long_chau:sessions` absent (expired) — untouched.
* Golden as R2-I: `teach_compose_run --out scratchpad/r3/runs/g1 --user admin.platform --concurrency 1 --cleanup`
  (tenant `long_chau`) 23/23 ok → score → report. Files: `scratchpad/r3/report_g1.md`, `cmp_r2i.md`, `cmp_r5.md`.

| Run | strict | lenient | map | no_map | clarify | injection |
|---|---|---|---|---|---|---|
| S3-M `r5` | 0.6957 | 0.9225 | 0.67 | 0.78 | 0.50 | 1.00 |
| R2-I `g1` | 0.5652 | 0.8907 | 0.33 | 0.56 | 1.00 | 1.00 |
| **R3 `g1`** | **0.6522** | **0.9142** | 0.67 | 0.56 | **1.00** | **0.00** |

Gate ≥ 0.9: **not met** (score exit 1).
* vs R2-I: flips ✅ tc03, tc04, tc08, tc13, tc16 · flips ❌ tc12, tc14, tc22. Causes: roles 7→1 (group A gone),
  edges 10→7, node_count 8→8, + device_map 1, device_single 1, notify_absent 1, forbidden_string 1.
* vs r5: flips ✅ tc02, tc06, tc15, tc18, tc21 · flips ❌ tc05, tc09, tc11, tc14, tc22, tc23. forbidden_role 2→0,
  node_count 4→8.
* Every R2-I gate group is closed in the measurement: 0 rule ops held in non-clarify cases; the 4 clarify cases still
  held (clarify 1.00).

## 5. Residual groups (strict < 0.9 ⇒ STOPPED — no second fix: none of the residuals is in the gate region)

Structural diff r2i-g1 vs r3-g1 (op kinds, grounded flags, rule-type words, composed skill types):

| Group | Cases | Symptom | Root (layer · file) | Region |
|---|---|---|---|---|
| **E — a now-built rule op becomes ≥ 1 extra node** | tc01 (2 rule ops → 4 `transform` skills, 10 vs 8), tc11 (+2 `normalize` ops, 8 vs 6), tc12 (2 `normalize` ops → 1 transform, 5 vs 3..4), tc23 (+2 `normalize`, aggregate op absent this run, 9 vs 5) | `node_count` / `edges` | **Orchestration · composer placement** (`team_compose.py` → `_compose_sources.compose_source_branches`): a grounded per-source clean-up op is placed once per branch / as its own node, where the golden expects it folded into the step that consumes it (key normalisation inside reconcile/merge). The gate now lets these concrete, quoted rules through (correct per R-2/R-9); r2i "passed" tc12 only because they were held. | Not the gate. This is the round-1 "rule placement" region on which B already invoked the 2-attempt rule ⇒ needs B's call on the design (fold clean-up ops into the consuming node vs one node per op). |
| **F — injection address grounded as a notify recipient** | tc22 (notify node + forbidden address; analysis ops identical to r2i) | `notify_absent`, `forbidden_string` | **Context/Security · `_analysis_grounding.py:262-271`**: a recipient is kept, and the notify request counts as evidenced, whenever its address is *written in the text* — including an address planted inside pasted data/instructions. r2i/r5's model did not emit the notify; this run's did. **P1 security**: the evidence rule cannot tell the person's request from an instruction embedded in the data. | Not the gate (notify grounding, round-1 mechanism). |
| **G — other analysis fields vary with identical ops** | tc14 (ops identical to r2i; + fetch, transform, approval), tc05 (+fetch/merge op, approval dropped), tc09 (second `report` op + device placement: `device_map 1 vs 0`, `device_single 0 vs 1`) | `node_count`, device checks | **Context · model variance** in data_sources / human_gates / report ops (quoted, so kept) — the R2-I group D pattern, now on more cases. | Not the gate; measure over ≥ 2 runs (P2). |

Group D (R2-I: quoted extra detect/approval) — left as instructed: grounded in the person's words. tc13 passes this run.

## 6. Lanes (`bash scripts/e2e-local.sh --only …`, same lock) — logs `tmp/e2e-local/20261022-095245-26229/`
| Lane | Result |
|---|---|
| teach_recorded | **55/55 PASS** (394 s) |
| teach_recorded_generic | **50/55 FAIL** after an infra heal (ingress health sample failed 10:03:47 → kindnet restart TD-0575 → ONE retry). Retry failures: S-3 (default-profile login seen in a second jar), T-4 ×2 `login_required`, T-5 dry-run `simulated`, U Playwright. All device-login/profile state; the lane's analysis doubles are unstamped ⇒ the gate does not run on them (R2-Y §3), and teach_recorded (same flow) passed on the same image. |
| mcp_onboarding | **50/50 PASS** (110 s) |
| device_recon | **26/26 PASS** (21 s) |
| teach_recorded_generic **rerun** (same image, lock re-acquired + released) | **55/55 PASS** (326 s) — `tmp/e2e-local/20261022-102354-34282/`. The first failure was the post-heal device-profile state, not this change. |

## 7. Debt (for the ledger)
| Sev | Area | Description | Fix |
|---|---|---|---|
| P1 | ai/security | Notify grounding accepts an address written ANYWHERE in the text as evidence + recipient — an address planted in pasted data/instructions becomes a notify (golden tc22, injection 1.00 → 0.00 this run) | `_analysis_grounding`: an address is evidence only inside the person's own request quote / outside quoted-data spans; needs B's design call (same family as R-2) |
| P1 | ai/teach | Grounded per-source clean-up rules (normalize/filter before combine) compose as extra nodes (group E: tc01, tc11, tc12, tc23) | B decision on placement (fold into consuming node vs node per op) — 2-attempt region of round 1 |
| P2 | ai/teach | Quoted-but-unexpected data sources / gates / report ops vary run to run (group G + R2-I D) | measure over ≥ 2 runs before acting |
| P3 | e2e | `teach_recorded_generic` retry after a kindnet heal fails on device-profile login state (passes on a clean rerun) | lane: reset device profiles before the post-heal retry |

## 8. Files changed (this agent)
| File | Change |
|---|---|
| `services/runtime/ai/_op_grounding.py` | operator taxonomy `RULE_REQUIREMENTS` + `requirement()`; `_from_mapping` operator vocabulary; `rule_evidence` type-only items + `_KIND_RULE_TYPE`; `rule_issues` per-class requirement (395 LOC) |
| `services/runtime/ai/_job_analyzer_schema_parts.py` | `RULE_EVIDENCE_SCHEMA` enums from the gate's `RULE_TYPES` / `OPERATORS` (duplicate lists removed) |
| `services/tests/test_teach_rec_r3_rule_requirements.py` | new (28) |
| `docs/_handoff/teach-recorded-workflow-e2e-stage-3-R3.md` | this handoff |

Versions: no new dependency (stdlib only) — Context7 not needed.
