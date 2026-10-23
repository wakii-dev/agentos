# teach-compose-v2 — f15 (m2 groups F1–F5 + is executable-strict reachable at all?)

> 2026-10-23 · agent f15 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`) · nothing committed · no kind.
> Inputs: `teach-compose-v2-stage-3-m2.md` (F1–F5, run dirs `scratchpad/tcv2m2/runs`), `-stage-3-rc1.md`, `-r45.md`, `-gw1.md`.
> Rules §13.3: §1–§3 were written BEFORE any product/harness edit; §4 onward after.
> Scratch (probes, replay, outputs): `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/f15/`.

## 1. Step 0 — is executable-strict reachable? (measurement first)

Probe `f15/probe0.py`: a CORRECT v2 IR built by hand from the case text for tc09 (device single → clean →
report → notify) and tc03 (device map ×4 → merge → aggregate → report → notify), run through the real
`prepare_ir` → `compose_from_ir` (compile + dry run on the case's sample rows) → a run record of the shape the
runner writes → `teach_compose_score_v2.score_executable`.

| Draft | Result (before) | Cause |
|---|---|---|
| tc09, correct hand IR | **executable PASS** | — the scorer + record shape CAN yield a pass for a correct non-map draft |
| tc03, correct hand IR | FAIL: `pending ['stp_gop']`, `dry_run file_cham_cong_merge=missing`, edges 3/4 | two product defects, see H1/H2 — **no map case can ever pass**, whatever the model answers |
| v1 composer, golden v2 run `g-v1v2` (16 draft-strict passes) | every case FAILS `dry_run … =missing` (+ v1-analyzer questions) | definitional: a v1 draft has no D-7 dry-run verdict on any node; the (v1, protocol v2) matrix cell is 0 by construction, not a scorer bug (report note only) |

- **H1 (Validation · `dryrun.py:_Run.run`)** — the map fan-in `merge` node of a `map_over` source is tagged with the
  SOURCE element, so the dry run treats it as "source output = sample frame" and never stamps a verdict. The scorer
  (correctly, D-7 / D-11 "every server node has a dry-run pass") then reads `missing`. The golden itself expects it
  (`tc03.expect.executable.steps`: `union 7→7, concat (1 part on the sample)`).
- **H2 (Orchestration · `compile_dag.py:_ops`)** — an IR `merge_concat` step whose only input is a map source is
  compiled as its own merge needing ≥ 2 inputs ⇒ pending `merge_concat cần 2 nguồn vào, nhận 1` (m2: 32 golden /
  13 held-out). The map group already IS that concat (`_device_map.build_map_group` = body + map + merge concat):
  the person's "gộp N file" sentence names the fan-in, it is not a second merge.
- **H3 (eval runner · `teach_compose_run.py:207` + `teach_compose_run_v2.sample_csv`)** — v2 uploads each sample as
  `<stem>.csv` while the description's pasted header lines still name `<stem>.xlsx`; the extractor's file enum then
  holds BOTH names (`extract._sample_files`) and a model pick of the pasted-only name has no rows ⇒ `no_rows`.
  A person pastes the header of the file they upload: the runner must render the uploaded name.

## 2. Failure groups → root cause by layer (m2 evidence, re-checked offline)

Offline replay `f15/replay.py` (rc1's RECORDED real vLLM answers for tc13 + tc01 through the real extractor with only
the HTTP endpoint replayed, plus m2's diag shapes rp01/rp20) — before: `replay-before.txt`.

| # | Failure | Root (layer · file:line) | Why the design allowed it / why not caught |
|---|---|---|---|
| F1 | sources without a sample ⇒ dry run `no_rows` (m2: `no_rows` 102 vs `pass` 6) — replay tc01: both sources `sample_file=None` | Context · `compose.py:151 _samples_by_source` binds ONLY through the model-filled optional `sample_file` | which uploaded file feeds which source is a fact of the session's upload records (data provenance), owned by the harness; it was delegated to an optional model field with no fallback and no question. The platform already has ONE evidence-only binder for exactly this (`sample_source_binding.bind_upload_inputs`, AD-5) — v2 never called it. Tests always scripted `sample_file` |
| F2 | step input names nothing (rp01/rp20 `inputs:["stp_rp01"]`, `SOURCES []`) ⇒ `dangling/forward_reference` ⇒ pending, 45/47 phrasings | Context · `validate.py:261` only asks; nothing connects an unsourced step to the file the person uploaded | R-13 forbids grounding a source in a file NAME in the text; but the uploaded file record itself is data provenance, not text evidence. With exactly one unclaimed upload and one unresolved input there is nothing to confuse it with (binder rule 4 logic) |
| F3 | map source never compiles (`map_param_missing` when the model's params lack / mis-type the iterated key — replay tc01: `account` extracted as `mode: runtime`; m2 tc02: `PARAMS []`) | Validation/Context · `validate.py:250` asks a question for a cross-element invariant two independent model calls must agree on | `map_over` (key + the values the person named) is the structural fact; "the iterated param is `mode: iterate`" follows from it. The compiler already derives the iterate parameter through the canonical factory (`_device_map.param_proposals`); only the IR completion was missing. Plus H2 downstream |
| F4 | unanswerable generic copy "Bước này cần anh/chị xác nhận thêm trước khi chạy." (m2: 42 / 17 unmatched) | Governance/UX · `assemble.py:54-70` — codes `dangling_reference`, `forward_reference`, `map_param_missing`, `spec_missing`, `input_arity`, `join_keys_unpaired`, `duplicate_id` have no template; no template names the element | copy keyed by code was incomplete and element-anonymous; no test enumerates the emitted codes |
| F5 | the v2 runner answers v1-analyzer questions (m2: 151/231 + 99/129 unmatched with `reason=null`; 23 ask for username/password) | eval harness · `teach_compose_run_v2.open_questions` scans `session.analysis` (v1 `analyze_requirement` output) for every draft | the runner did not distinguish the v2 draft (`team_proposal.source == "process_ir"`) from the v1 analysis; nothing refused a credential prompt |

## 3. Fix plan (one fix per group, generic tier)

- **D-F15-1 (F1)** new `process_ir/derive.py` (Context): `bind_samples` — (0) the model's `sample_file` when it names
  an UPLOADED file and no other source claims it; (1–4) the canonical AD-5 binder `bind_upload_inputs` over the IR
  sources (its own rules: slot id stated, filename in the source's own words, filename↔name overlap by a margin,
  forced residual), never by order. Applied to every acquire kind (the sample is an example of that source's data).
  Still ambiguous (unbound sources AND unclaimed files) ⇒ typed question `sample_unbound` on each unbound source naming
  the files. Called by `prepare_ir` (persisted), by `compose_from_ir` (every compose — covers clarify patches) and by
  `extract` after the source call (so step/rule prompts see that file's header, not the union).
- **D-F15-2 (F2)** `derive_ir`: exactly one unresolved input target (not a source, not an earlier step) AND exactly one
  unclaimed upload ⇒ a harness-authored `upload` source for that file (`sample_file`, header; evidence = the reading
  step's own located instruction spans), input rewired; audit issue `source_from_upload` (ADJUSTED). Otherwise the
  validator's `dangling_reference` / `forward_reference` question names the step, the missing input and the uploaded
  files.
- **D-F15-3 (F3)** spec-consistent rule = **compile as the map** (D-5: `Source{map_over}` ⇒ map + concat fan-in),
  never single, never pending for a derivable gap: `derive_ir` completes the iterate parameter (`mode: iterate`; a
  missing one is added with the source's evidence, a mis-typed one is re-moded — ADJUSTED, audit). Item values come
  from `map_over.values`; none ⇒ the compiler's existing `map_items` question. The check moves from `validate` to
  `derive` (only a `map_over` without a usable key still asks). H2: a `merge_concat` whose only input is a map source
  IS the map's fan-in (no second merge). H1: the fan-in node is dry-run on the sample part(s).
- **D-F15-4 (F4)** `assemble.question_text(issue, name)` — one template per emitted code (+ per `field` of a reference),
  every template names the element; a test enumerates every code the modules emit.
- **D-F15-5 (F5)** runner: a v2 draft's questions = its pending nodes + `team_proposal.rule_questions` only; a
  question asking for credentials is NEVER answered, recorded under `questions.credential`, and the scorer fails the
  case (`no_credential_question`). H3: v2 header lines name the uploaded file.

## 4. Files changed (after §1–§3)

| File | Change |
|---|---|
| `services/runtime/ai/process_ir/derive.py` (**new**, 210) | `bind_samples` (model pick of an UPLOADED file → canonical AD-5 binder `sample_source_binding.bind_upload_inputs` via a one-input `form_upload` view per source), `derive_ir` (bind · source from the one unclaimed upload · `sample_unbound` question · map iterate-param completion / `map_param_missing` for an unusable key). Audit issues `sample_bound`, `source_from_upload`, `map_param_derived`, `map_param_moded` (action `adjusted`). |
| `process_ir/assemble.py` | `prepare_ir`: assemble → governance → **derive** → validate → business. `_QUESTION_TEXT` = the one issue→copy owner: a template per emitted code (+ `<code>.<field/spec>` variants), every template names the element; `question_text(issue, name)`, `element_label`; fallback names the element too. |
| `process_ir/validate.py` | map ⇒ iterate check moved to `derive`; `reference_issues(ir, files)` puts the uploaded file names on unresolved-input questions. |
| `process_ir/compose.py` | `compose_from_ir` runs `derive_ir` first (every compose ⇒ clarify patches completed too); derive questions become derived questions (`_derive_questions`). |
| `process_ir/extract.py` | after the source call, `bind_samples` over the uploads so step / rule prompts get that file's header (not the union). |
| `process_ir/compile_dag.py` | H2: `merge_concat` whose only input is a map source = the map's concat fan-in (stream alias, no second merge); fan-in node flagged `data.map_fan_in` (`MAP_FAN_IN`). 499 LOC (budget 500). |
| `process_ir/dryrun.py` | H1: `_Run.fan_in` runs the fan-in spec on the sample part(s) (`expected_parts` = parts present) → verdict `pass`/`fail` + rows. |
| `eval/teach_compose_run_v2.py` | F5: a v2 draft (`team_proposal.source == "process_ir"`) is read from its own proposal (pending nodes + `rule_questions`), never `session.analysis`; `asks_for_credentials` ⇒ never answered, `questions.credential`; H3 `upload_name` / `as_uploaded`. |
| `eval/teach_compose_run.py` | H3: v2 description rendered with the uploaded names. |
| `eval/teach_compose_score_v2.py` | executable check `no_credential_question`. |
| tests | new `test_process_ir_derive.py` (14); `test_teach_compose_score_v2.py` +3 tests + upload-name asserts in the e2e runner test; `test_process_ir_validate.py`: the map row of `test_reference_rules` removed (rule moved to `derive`, covered there). |

Contracts: no schema change. IR still `ProcessIr` 2.0 (derived source / param are ordinary contract elements;
`sample_file` + `columns` already in the contract). Graph node `data.map_fan_in: true` (new, read only by the dry run).
Run record `questions.credential: [text]` (new key; `new_record` sets it).

## 5. Results

**Step 0 after** (`f15/probe0.py`): tc09 hand IR PASS, **tc03 (map) hand IR PASS** (fan-in `pass 7→7`, no pending).
Pinned by `test_a_correct_map_draft_is_executable_strict`.

**Offline replay on recorded real answers** (`replay-before.txt` → `replay-after.txt`, rc1 inline cassette tc13/tc01 + m2 diag shapes rp01/rp20):

| case | unbound sources | generic questions | dry-run `pass` nodes | pending | note |
|---|---|---|---|---|---|
| tc01 | 2 → **0** | 4 → **0** | 0 → **1** (map fan-in) | 4 → 4 (src map no longer pending; remaining 4 = rule IR answers invalid/`rule_not_expressible` = F6) | `account` param `runtime` → `iterate` |
| tc13 | 0 → 0 | 1 → **0** | 0 → 0 | 2 → 2 (recorded rule answer schema-invalid = F6) | |
| rp01 / rp20 | no source → **`src_rp01` / `src_rp20` from the upload** | 2 → **0** | — | 1 → 1 (diag shape has no rule; with a rule the phrasing passes: `test_unsourced_step_reads_the_uploaded_sample_and_the_phrasing_passes`) | F2 |

**Red-when-reverted** (`f15/mutate.py`, one revert at a time, group tests): F1 binder · F1 question · F2 · F3 · H2 · H1 · F4 copy ·
F4 name · F5 analysis · F5 credential · H3 — **11/11 RED**.

**PG** (5434, private template `agentos_v2_f15_tmpl`, `-n 0`, template + worker DB dropped after):
`test_process_ir_*` + `test_teach_compose_*` + `test_teach_rec*` + `test_trial*` + `test_guard_surfaces` + `test_chat_worker*` +
`test_activate*` + `test_teams_chat*` + `test_sample_source*` ⇒ **1401 passed, 0 failed**. `ruff` clean; `lint-guardrails.sh` no
BLOCK; `secret-scan.sh` on new files CLEAN. Not measured on kind (orchestrator).

## 6. Decisions (AD-F15-*)

- **AD-F15-1** binding reuses the ONE platform binder (AD-5) through a per-source `form_upload` view — no second matching rule;
  the model's `sample_file` counts only when it names an uploaded file (a pasted-header-only name has no rows).
- **AD-F15-2** binding applies to every `acquire` kind (a sample is an example of that source's data, device downloads included).
- **AD-F15-3** `sample_unbound` uses reason `schema_invalid` (the element lacks its data link) — no contract change in this
  task; a dedicated reason is a REQUEST.
- **AD-F15-4** F3 rule = compile as the map (D-5), never single / pending for a derivable gap; the iterate param is completed
  in the IR (contract: `over_param` names a `mode: iterate` param), a mis-moded one loses its `default` (unused for iterate).
- **AD-F15-5** a source derived from an upload takes the reading step's located instruction spans as evidence (R-1: never an
  element without a located span; R-13: the upload record is provenance, not text evidence). **B to confirm** — this is
  rc1 R2's open question (orchestrator brief: "uploaded samples can satisfy it per F1").
- **AD-F15-6** the v1 composer cannot score executable-strict by construction (no D-7 verdict); not a scorer change.

## 7. Debt (orchestrator → ledger)

- P2 compose: a terminal pending node with 2 inputs (e.g. a reconcile without spec and no output after it) leaves one source
  orphan in `server_subgraph` ⇒ `COMPOSE_V2_NOT_RUNNABLE` (seen while writing a test; not proven on a clean baseline).
- P3 clarify: a re-extracted step whose input still names nothing keeps its validator question in the IR even when
  `compose` resolves it from the upload (prepare path is fine) — re-derive before validate in `apply_patch` needs an
  only-target-changed exemption for harness completions.
- P3 copy: question copy still lives in 4 places (`assemble._QUESTION_TEXT`, `prompts._QUESTION_VI`, `compile_dag._QUESTION`,
  `compose._DRYRUN_QUESTION`) — consolidate under one owner; and a step can carry two questions (extract rule question +
  `spec_missing.rule`).
- P3 eval: report the (v1, protocol v2) executable cell as n/a, not 0 (AD-F15-6).

## 8. Requests

1. Contract owner: add `ProcessIrPendingReason` `sample_unbound` (+ `enums.py`, generated clients, `teachPendingModel.ts`
   copy, guides) and switch `derive._ask_unbound` to it.
2. Lane owner (`scripts/e2e/teach_recorded_v2.py:181`): also fail on `rec["questions"]["credential"]` (the runner never
   answers them; the lane currently only checks `unmatched`).
3. Orchestrator: deploy `api worker` and re-measure golden v2 / held-out v2 ×3 + phrasings; expected movement on
   `dry_run`/`no_rows`, `device_map`, `merge_concat cần 2 nguồn`, `questions_answered`; F6 (Rule IR answers) is the next wall.
4. Spec sync: §Design D-F15-1…5 / AD-F15-1…6, §Reviewer Log entry for the step-0 finding (H1/H2 made every map case
   unreachable).
