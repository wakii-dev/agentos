# teach-recorded-workflow-e2e — fix GC (M1 map fold rules + D1 write target) · agent `teach_gc`

Owner: KhoiPD@fpt.com · 2026-10-22 · branch `feat/v3-teach-recorded-workflow` (wt-teach) · nothing committed.
Input: `docs/_handoff/teach-recorded-workflow-e2e-final-measure-3.md` groups **M1** and **D1**.

## 1. §13.3 write-up (before any fix)

**Reproduce** — offline re-compose of the stored MEAS3 analyses (`scratchpad/meas3/runs/{g1,h1}/results.jsonl`)
through `team_compose.compose_team_from_analysis` at HEAD a7beeea (script `scratchpad/gc_recompose.py`,
baseline output `scratchpad/gc_before.txt`):

| Case | HEAD shape | Expected structure |
|---|---|---|
| tc09 | `trang_bi_cong_ty_map` over 1 row `{date_range: "tự động tính theo ngày chạy"}` | single device step, date params relative "tháng trước" |
| ho08 | `lms_system_map` over 1 row `{course_name: "An toàn lao động 2026"}` | single device step with the course as a fixed value |
| ho04 | 3 maps (`ket_qua_lab_mien_{bac,trung,nam}_map`), each over the same 3 accounts (9 downloads) | ONE map over 3 accounts + the QMS download |
| ho20 | device `cong_nha_cung_cap` (read) + `act_gui_on_at_hang` (write) | only the write step on the portal |

**All failures, grouped** (survey `scratchpad/gc_survey.py` over every device source / fetch op / device action of g1+h1):

* **M1-a — an iterate that is not a fan-out** (2 cases: tc09, ho08). Every other iterate in both sets has ≥ 2 values
  (tc01–08, tc23, ho01–06). Root: `_device_map.iterate_of` (`_device_map.py:88`) turns ANY iterate with a usable key
  into a map; nothing checks that the list has ≥ 2 items, and nothing reads the iterate as a period (tc09: label
  "Tháng trước" is the analysis' run period, already typed as `from_date`/`to_date` + `grounding.period`).
  Why not caught: the map gate was "iterate present ⇒ map" (R-7 written for the multi-item case); no test had a
  1-item or period iterate.
* **M1-b — the same item list on N sources** (1 case: ho04 — 3 sources, same key `account_id`, same 3 values, no
  `recording_group` / address, each declared by a fetch op with the SAME quote). Root:
  `_device_map._group_of` (`_device_map.py:182-197`) folds iterate sources only by `recording_group` or by the
  same key on the same WRITTEN address; with no address it returns `""` (CMP-3: never fold on name shape) — but the
  identical item list + identical read declaration is DATA evidence, not name shape, and it is ignored.
  Why not caught: CMP-3 tests only covered "look-alike names, no address ⇒ separate".
* **D1 — write target composed as a read source** (1 case: ho20; ho21 has the same write shape but no device
  source, so unaffected; ho09 has 2 device sources with no fetch op and NO write — must stay). Root: sources are
  taken as `data_sources role != output` (`team_compose._input_sources` → `_compose_sources.compose_source_branches`)
  with no check against the analysis' own step effects: the portal is the target of a device `system_actions` write
  and no `fetch` op declares reading it. Why not caught: no test composed an analysis whose write target was also
  listed in `data_sources`.

**Fix once, at the generic tier** (data rules in the map fold / source classification — no names, no per-case):

* R-a (M1-a): a map needs ≥ 2 items, or an iterate whose list is supplied at run time (empty values ⇒ the existing
  `map_items` question). An iterate whose texts read as exactly ONE relative period (`_period_grammar.read_period`,
  the R-5 recognizer) is a typed date param, never a map axis — the iterate is dropped and the step's dates get the
  period's relative defaults. A single fixed item becomes a fixed param of the one device step.
* R-b (M1-b): iterate sources with the same key and the same normalized value set (≥ 2) and no conflicting declared
  origin fold into ONE map when they share an origin: the same read declaration (the grounded quote of the fetch op
  whose `applies_to` resolves to them) — or, with no declaration, the "one source per item, each carrying the whole
  list" signature (members == items). Different declared origins (`recording_group`, address, bound recording, or
  different read quotes) stay separate maps.
* R-D1: in a grounded analysis, a device input source is a WRITE TARGET — not composed as a source — when the
  analysis has a device-recording write (`system_actions`), no `fetch` op declares reading that source (`applies_to`
  resolving to it), no unattributed `fetch` op exists that could be its read, and its address (if both sides wrote
  one) equals an action's address.

## 2. Fix (files changed — all inside the GC list)

| File | Change |
|---|---|
| `services/runtime/ai/_device_map.py` (426 → 500 LOC, at budget) | new `iterate_period(ds)` (iterate label+rows read as exactly ONE relative period via `_period_grammar.read_period`), new `settle_iterate(ds)` (R-a: period ⇒ iterate dropped; 1 row ⇒ `fixed_params[key]=value` + extras, same-key run param removed; ≥2 rows / empty list unchanged); `_item_set` + `_list_key` + `_group_of(ds, plain, reads)` no-address branch (R-b); `fold_iterate_groups(..., reads=None)` + "members == items" check for a quote-less list group |
| `services/runtime/ai/_compose_sources.py` (281 → 342) | new `declared_reads(sources, analysis)` → `({source name: fetch quote}, unattributed fetch count)` through `_column_ownership.resolve`; new `drop_write_targets(analysis)` (R-D1, analysis-level); `compose_source_branches` passes `reads` to the fold, applies `settle_iterate` per source after the fold, and uses `period or iterate_period(raw)` for that source's param proposals |
| `docs/adr/adr-map-step-fan-out.html` | dated note "Ghi chú 2026-10-22 (đo lần 3, nhóm M1/D1)" |
| `services/tests/test_teach_rec_gc_map_gate.py` (new, 13 tests) | synthetic fixtures only |

Not changed: `_bound_recording_fold.py` (a bound fold already needs ≥ 2 steps; nothing in M1 reaches it), `work_chain.py`.

## 3. Contracts / shapes
* No API / card shape change. A settled 1-item source composes the ordinary one-shot device step: op
  `params.dynamic_params = {<iterate key>: <value>, …extras}`; no `map_step_id` / `param_set_proposal` on its card.
* A period-settled source: no `dynamic_params` from the iterate; its card's `param_proposals` dates carry
  `{"mode": "relative", "default": {"relative": <period token>}}` from the iterate's period when the analysis has none.
* Folded list-group: first member keeps its place and step id; `folded_names` = all member names (existing shape).
* `drop_write_targets(analysis) -> analysis` (same object when nothing is dropped).

## 4. Verification (real numbers)
* Offline re-compose of all 45 stored MEAS3 analyses (`scratchpad/gc_recompose.py`; before `gc_before.txt`,
  after `gc_after.txt` with the REQUEST below simulated, `gc_after_noreq.txt` without it). Only the 4 target cases change:
  * tc09: 6 nodes / 1 map → **4 nodes / 0 maps**, dates `M-1:SOM`/`M-1:EOM` relative;
  * ho08: 6 / 1 map → **4 / 0 maps**, `dynamic_params {course_name: …}`;
  * ho04: 14 nodes / 3 maps / 4 device → **7 nodes / 1 map (3 rows) / 2 device** (map → merge → reconcile ← QMS);
  * ho20 (with REQUEST): device `[portal fetch, write]` → **`[write]`**, upload → filter → report → approval → write
    (5 nodes). Without the REQUEST ho20 is unchanged (no regression; the rule is not called in that path).
  * every other case: identical node count, maps and device steps.
* New tests: `test_teach_rec_gc_map_gate.py` **13 passed**. Red-when-reverted, each checked by reverting the piece:
  settle call → 2 red; per-source `iterate_period` → 1 red; `_list_key` → 2 red; members==items check → 1 red;
  `drop_write_targets` → 2 red.
* PG regression (`-n 0`, port 5434, worker `teach_gc`): all `test_teach_rec*.py` + 21 suites importing
  `team_compose`/changed modules → **1165 passed, 5 failed, 3 errors**. The 8 reds are pre-existing: identical with my two
  files reset to HEAD (`git show HEAD:…`): `workflow_schedules.tenant_id` NOT NULL violation in the 5434 test DB
  (test_teach_rec_pb_clock, _s2l_runstart ×2, _s2l_schedule ×2, _pi_dispatch ×3 errors). Branch adds no net-new failure.
* Lane fixtures: `test_teach_rec_compose.py::test_r2_eight_step_description_gives_eight_nodes_wired_correctly` (einvoice)
  and the warehouse fixture pass — still 8 top nodes.
* ruff clean; sizes within budget.

## 5. Autonomous decisions (for the spec §Design)
* **AD-GC1** The period test is the R-5 recognizer reading the iterate's own texts as exactly ONE relative period; a list of
  concrete months is a legitimate map axis and is kept.
* **AD-GC2** Origin for an unaddressed same-list group = the grounded quote of the declaring fetch op; with no declaration
  only the "one source per item, each carrying the whole list" signature folds (members == items). Different quotes /
  groups / addresses ⇒ separate maps sharing a list (each with its own param-set proposal; no shared param_set object was
  introduced — that would be a new contract).
* **AD-GC3** D1 restricted to grounded analyses and to recorded-form writes (`device_recording` system_actions); an MCP
  write names a catalog tool, not the device source. An unattributed fetch op keeps every undeclared source (it could be the
  read — never guessed away). Address used only to KEEP a source when both sides wrote different addresses.
* **AD-GC4** D1 runs on the analysis (not inside the branch loop) because the sample fold counts acquiring sources: run
  after it, dropping the portal would leave the upload folded as the portal's "sample" (verified offline: ho20 lost its
  upload). Hence the REQUEST.

## 6. REQUESTS TO OTHER OWNERS
* **team_compose.py owner (orchestrator):** in `compose_team_from_analysis`, before
  `analysis, sample_questions = fold_sample_sources(analysis)` (line ~360) add
  `analysis = drop_write_targets(analysis)` (import from `._compose_sources`). One line; covered by
  `test_written_portal_without_a_declared_read_is_not_a_source` (asserts the order's effect via `fold_sample_sources`).
  Optionally a compose-level test for the wired order once it lands.
* **GA (`_sample_sources.py`):** none required if the request above lands (a write target then never reaches the
  acquiring count).

## 7. Debt (orchestrator writes the ledger)
| Sev | Area | Description |
|---|---|---|
| P2 | test | 8 pre-existing reds on the 5434 test DB: `workflow_schedules.tenant_id` NOT NULL (schedule/clock/dispatch tests) |
| P3 | ai/teach | `_device_map.py` is at its 500-LOC budget — the next change there should split param proposals (`_proposal`, `_period_range`, `param_proposals`) into their own module |
| P3 | ai/teach | ho20 now composes a report deliverable `bao_cao.xlsx` the person did not ask for (write-only flow) — outside GC scope |

Context7: no external library used (stdlib + repo modules) — n/a.
