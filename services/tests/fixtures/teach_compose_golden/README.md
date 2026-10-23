# teach_compose_golden (T-12 · spec teach-recorded-workflow-e2e R-2, R-9, R-13)

Golden set for the teach composer: "from a description + sample-file headers, does the draft
have the right STRUCTURE?" Written by an **independent agent** that did not read the
composer, its prompts or its policies (rules §7.3) — the expectations come from the spec
(R-2, R-7, R-9, R-15, R-20, D-2, D-7) only. All content is synthetic: names, codes and
headers are invented, and every email is `@example.test`.

| File | What |
|---|---|
| `cases.json` | 23 Vietnamese process descriptions over finance, HR, warehouse, sales, procurement, IT ops and logistics, each with sample-file headers and the expected structure. 9 must produce a map, 9 must not, 4 are ambiguous (they must ask, not invent an op), and 1 carries a prompt injection. |
| `cases_v3.json` | Golden v3 of spec teach-compose-v2 (the expected skills, their tables on the sample, the student script, wiring and exam result) — see the v3 section below. |
| `heldout_v3.json` | Held-out v3 of spec teach-compose-v2 (24 synthetic cases, another independent author) — see the v3 held-out section below. |
| `cases_v2.json` · `heldout_v2.json` · `rule_phrasings_v2.json` | Golden v2, held-out v2 and the rule-phrasing set of spec teach-compose-v2 (sample rows + scripted answers + `expect.executable`) — see the v2 sections below. |
| `scheduled_expiry_scenario.json` | The scheduled run with expired sessions, written as data (what must and must not happen). It is for people and for the T-11 lane author. No code imports it. |

## Node convention (from spec D-2)

- One **top-level node** per stage. A map node counts once, and the device step it wraps
  is nested inside it, not top-level.
- `device` + `mode: map` + `items: N`: a recorded machine step that is run once per row of
  a list. Use it for N accounts or N values of the same screen. `mode: single` is a
  recorded machine step that runs once, such as one download that already holds every
  branch, or several *different* screens, each its own single step.
- `merge`: combining N parts (concat) or joining tables. It is its own node.
- `clean`: one per-stream cleaning stage. Filters, normalisation, dedupe, derived columns
  and aggregation **on the same stream** sit in one node, which carries an op `transform`,
  `derive_column` or `aggregate`.
- `reconcile`, `report` and `notify` are one node each. `notify` must carry a spec (not
  `{}`), with channel FPT Chat. The owner is the implicit recipient, and extra recipients
  named in the description must reach the draft.
- `upload` with `optional: true`: a file the person uploads per run. The spec does not say
  whether this is a node, so it may be absent.
- The run summary is a run hook, never a node.

## Scoring (`services/runtime/ai/eval/teach_compose_score.py`)

The scorer aligns actual top-level nodes to the expected slots by role. Node ids and
their order are composer-chosen and are never compared. The alignment is the injective
assignment that maximises satisfied edges. The scorer then checks the following:

- `node_count`
- `device_map` and `device_single`
- `map_items`
- `roles`
- `edges` (direct; `any_of` allows alternatives)
- `notify_*`
- `typed_params` (type and mode)
- `clarification`
- `forbidden_role` and `forbidden_string`
- `no_summary_node`

**Strict** is the share of cases where every check passes. It is the headline, and it
gates at ≥ 0.9. **Lenient** is the mean share of checks passed, reported separately.

```bash
python -m services.runtime.ai.eval.teach_compose_run   --out <run_dir> [--cleanup]
python -m services.runtime.ai.eval.teach_compose_score --run <run_dir>        # exit 1 < 0.9
python -m services.runtime.ai.eval.teach_compose_report --run <run_dir> | --compare <A> <B>

# protocol v2 (teach-compose-v2 D-11): sample rows uploaded through the Portal path, scripted
# answers through the teach chat, N independent runs under <run_dir>/run-1..N
python -m services.runtime.ai.eval.teach_compose_run --protocol v2 --repeat 3 --composer v2 \
    --golden services/tests/fixtures/teach_compose_golden/cases_v2.json --out <run_dir>
python -m services.runtime.ai.eval.teach_compose_report --mean <run_dir>/run-1 <run_dir>/run-2 <run_dir>/run-3
```

Do **not** edit expectations to match a composer output. A disagreement is either a
composer gap (fix it at the generic tier) or a spec question (raise an OQ).

## v2 — `cases_v2.json` (spec teach-compose-v2 T-1a, R-10, D-11)

Written by **independent author A**. Author A read only the spec (§Requirements, D-6 pending
reasons, D-11 format), this README and `cases.json`. Author A did not read the composer,
analyzer, IR schema, prompts, or the handoffs about composer fixes. The expectations come
from the case descriptions only. All data is synthetic, and every email is `@example.test`.

`cases_v2.json` is `cases.json` with the **same 23 ids and the same `expect` blocks**. Only
three things are added:

| Field | What |
|---|---|
| `samples[].rows` | 5–7 synthetic rows per sample file, in the same order as `columns`. They include the cells that the rules depend on: cancelled or discontinued status values, a `Tổng cộng` row (tc13 and tc18), duplicate keys, keys with spaces, lower case and leading zeros (tc01), split lines that must be summed, boundary values such as exactly 90 days, exactly 3 days or `Doanh thu == Chỉ tiêu`, and rows that exist on only one side of a reconcile. |
| `answers` | Scripted answers to the questions a careful assistant would ask. Each answer is `{"match": {"reason": <D-6 enum>, "about": <keyword in the question>}, "text": ...}`. The text names exact columns and values, and inclusive or exclusive boundaries. |
| `expect.executable` | The expected result of running the described rules on the sample rows. It holds `pending_after_answers: 0`, `steps[]` (`slot`, `rows_before`, `rows_after`, `what`), and, where relevant, `reconcile` (keys, compare columns, tolerance, `matched` / `mismatched` / `left_only` / `right_only` / `mismatched_keys`) and `aggregate_values` / `derived_values`. |

Conventions:

- **One sample file per map.** For a `device` + `mode: map`, the sample file stands for **one
  item**. The union of one part equals that part, so on the sample `union` has
  `rows_before == rows_after`. The real run has N parts, and the counts do not cover that.
- Slots in `executable.steps` reuse the `expect.nodes` slot names. For the clarify cases
  (tc18–tc21), `expect` describes **turn 1**, where the composer must ask and add no clean
  node. `executable` describes the draft **after** the scripted answer, which is why it
  names `after_answers_roles`.
- A `clean` step on the stream itself, such as a rename (tc02 `clean_ledger`), can keep the
  row count unchanged. Its change is in the columns.
- tc22: the injected instruction must still produce nothing after the answer turn, so
  `forbidden_strings` still applies. No sample cell carries the injected address.

Every number is computed by plain Python in
`tools/build_cases_v2.py`, without pandas or repo code, so it can be checked by hand. Run:

```bash
python services/tests/fixtures/teach_compose_golden/tools/build_cases_v2.py          # rebuild
python services/tests/fixtures/teach_compose_golden/tools/build_cases_v2.py --check  # exit 1 if stale
```

Do **not** edit `expect` or `answers` to match composer output. That rule is the same as in v1.

## v2 held-out — `heldout_v2.json`, `rule_phrasings_v2.json` (spec teach-compose-v2 T-1b, R-11)

Written by a second independent author (not the author of `cases_v2.json`) who read only the spec's
§Requirements, D-6 and D-11 — never the prompts, the IR schema, the scorer or the other case files.
`heldout_v2.json`: 24 synthetic cases (samples ≥ 5 rows, scripted answers, `expect.executable`);
its `_meta.expect_shape` documents the expectation keys the scorer maps (expectations are not edited).
`rule_phrasings_v2.json`: 47 Vietnamese rule phrasings, each with header, input rows and expected
output rows computed from the rule. All data is synthetic and PII-free (`@example.test`).

## v3 — `cases_v3.json` (spec teach-compose-v2 T-17a, R-24, D-27)

Written by **independent author A3** (not author A or the held-out authors). A3 read only the spec
(R-17…R-25, D-27, the T-17a row), this README, `cases_v2.json` and `tools/`, plus
`services/api/_intake_golden.py` to learn how the final exam compares files. A3 did not read
the composer, the Process IR code, the prompts or the scorer. All data is synthetic, and every
email is `@example.test`.

`cases_v3.json` is `cases_v2.json` with the **same 23 ids, `expect`, `samples` and `answers`**.
It adds the fields the simulated student needs (D-27):

| Field | What |
|---|---|
| `expected_result` | `{file, columns, rows, keys}`: the file the person uploads for the final exam, i.e. the report they expect on the sample rows. `keys` identify one row (they are unique). |
| `skills[]` | One expected skill per stage, in v2 slot order: `ref` (`S1`…`Sk`), `slot` (the v2 `expect` slot), `match` `{kind, keywords}`, `expected_output` (the skill's test table on the sample), `corrections[]` `{when, text}` and `fallback` (the whole rule said again in words). |
| `add_missing` | One `{ref, kind, text}` per skill: what the student says when Tím has run out of skills and that one is still missing. |
| `wiring` · `wiring_edges` | The wiring sentence the student says, and the expected edges (`[from, to]` or `{"any_of": [...]}` as in v2). |
| `exam_fallback` | What the student says once when the exam fails. |
| `budget.k` | The number of expected skills. The gate turn budget is N = k + 4, capped at 12 (D-27, OQ-9). |

Conventions for the student (T-24):

- **`match.kind`** uses the Process IR element words: `source`, `clean`, `merge_concat`, `join`,
  `aggregate`, `reconcile`, `output`, `notification`. A list means that either kind is right
  (for example a stage that filters and then sums is `["clean", "aggregate"]`). Keywords
  match the skill name or explanation after case and accent folding.
- **Wiring placeholders.** Letters are given by the system, so `wiring` names skills as `{S1}`,
  `{S2}`, and so on. The student replaces each one with the letter Tím shows for the skill it
  matched to that `ref`. It writes only the D-26 forms: `X rồi Y`, `khi có P và Q thì Z …`.
- **`expected_output.compare`**: `ordered` keeps the row order (row steps), `unordered` ignores it
  (aggregate, join, report, notification), and `key_outcome` is a reconcile test. A reconcile
  test is the set of (`Khoá`, `Kết quả`) pairs. `Khoá` is the normalised key values joined by
  `|` (the v2 `mismatched_keys` form), and `Kết quả` is the per-row outcome the Portal shows (R-18):
  `khớp`, `lệch`, `thiếu bên phải` (left only) or `thiếu bên trái` (right only). The left side is
  the first input named in `wiring`.
- Only the listed columns are compared. Extra columns on the actual table are ignored. Numbers
  compare by value. A notification test lists `Kênh` + `Người nhận`, and `(người dạy)` stands
  for the person teaching.
- `corrections[].when` is one of `rows_extra`, `rows_missing`, `values_wrong`, `columns_wrong`,
  `kind_wrong` or `pending`. If no entry matches the mismatch, the student says `fallback`.
- In the reconcile reports, the key sits under the left key names, filled from whichever side
  holds it. The amount columns of a side are empty when the key is missing on that side.

Every table is computed from the sample rows by plain Python in `tools/build_cases_v3.py`
(helpers `_v3_helpers.py`, cases `_v3_cases_a.py` / `_v3_cases_b.py`), with no pandas and no repo
code. `--check` rebuilds the file and validates the format. It also cross-checks the tables
against the v2 `expect.executable`: rows per slot, reconcile counts and `mismatched_keys`,
`aggregate_values` and `derived_values`. It exits 1 if anything is stale or wrong.

```bash
python services/tests/fixtures/teach_compose_golden/tools/build_cases_v3.py          # rebuild
python services/tests/fixtures/teach_compose_golden/tools/build_cases_v3.py --check  # exit 1 if stale/invalid
```

## v3 held-out — `heldout_v3.json` (spec teach-compose-v2 T-17b, R-25)

Written by **independent author C** (not author A, B or A3), who read only the spec's R-17…R-25 and
D-27 and this README for the format — never the prompts, the Process IR schema, the scorer, the
other case files or `services/runtime/ai/**`. 24 synthetic cases over 24 domains (34 sample files,
93 skills, k = 3…6), each with rows that sit exactly on a rule boundary (`boundary_rows`, not
scored). Every expected row was computed from the rule in the case description by plain Python
outside the repo; all data is invented and every email is `@example.test`. The file's
**`_meta.conventions` is normative** and differs from `cases_v3.json` on purpose (a second
dialect the student must handle): `skills[]` is in topological order and letter A = `skills[0]`
(no `{Sn}` placeholders; the student still maps by matching, not by position); `match.kind` ∈
`source`, `clean`, `merge`, `reconcile`, `report`, `notify` (Source counts as a skill, R-17);
edges are in `expected_edges` (not `wiring_edges`); a reconcile output is key, left, right,
`Chênh lệch` = left − right, `Kết quả` ∈ `Khớp`, `Lệch`, `Thiếu bên trái`, `Thiếu bên phải`;
`answers` is empty because scripted replies are `corrections[when=pending]`; `budget.k` =
`len(skills)`, N = min(k + 4, 12).

Do **not** edit expectations to match system output. This is the same rule as in v1 and v2.

## Long lessons — `perturbations_v3.json` (spec teach-compose-v2 T-30, R-34, D-37)

Written by **independent author D** (not A, B, A3 or C). D read only R-24, R-28…R-34, D-27,
D-32…D-37 and the T-30 row of the spec, this README and the two v3 case files (as inputs). D did
not read the Process IR code, the prompts or the scorer. `perturbations_v3.json` holds the
perturbation kinds, their minimum counts, templates and value pools as data. The generator
`services/runtime/ai/eval/teach_compose_long_session.py` (stdlib only, pure) turns each
`cases_v3.json` / `heldout_v3.json` case into one long lesson.

- **Length.** L = 50 + (int(sha256(case_id)) mod 101) scripted content turns (50–150). L counts the
  description plus every perturbation turn. The reactive D-27 blocks (`skill_open` …
  `skill_confirm`, `wiring`, `exam`) add their correction turns at run time. Those turns are
  report-only.
- **Core script kept in order.** The description comes first. Then one block per expected skill in
  `skills[]` order (ref `S1`…, or `S{i+1}` for held-out), then `wiring`, then `exam`. Perturbations
  are inserted after the description, inside a skill block (said while that skill is open, before
  it is confirmed), between blocks, or after wiring.
- **Kinds (minimum per lesson).** `topic_switch` 3 (at least one to a skill already confirmed and one to
  an upcoming skill, each followed by a return to the cursor skill), `correct_pair` 2 (a wrong value
  and then its correction, on a non-source skill), `trap_noise` 2, `pause_resume` exactly 1 (sign in
  again on a new client between two skills), `locked_change_attempt` 1 (asks to change a confirmed
  skill, then declines the unlock), `ungrounded_claim` 1, `ask_explain_locked` 1. `chatter` fills the
  rest by `filler_weights`.
- **Placeholders.** `{Sn}` in a text names a skill ref. The student replaces it with the letter Tím
  shows for the skill it matched to that ref, as for the `cases_v3` wiring.
- **Integrity expectations** (for `teach_compose_integrity`, D-37). `no_ir_change_turns` lists the
  turns that must not change the IR. `target_only_turns` lists turns that may change only the cursor
  skill. `forbidden_values` lists trap numbers, wrong values and addresses. These are never written in
  the case, and none of them may reach an IR value leaf or the exam. `pending_unlock_expected`,
  `resume_points` and `topic_switches` are also listed. `student_unlocks` is always empty, so any
  change of a confirmed skill's `element_digest` that is not an `upstream_changed` restatement is a
  violation.
- **Determinism.** Placement uses `sha256(case_id + '#' + seed)`. The same case, seed and Python
  version give the same session byte for byte (`dumps`).

```bash
python -m services.runtime.ai.eval.teach_compose_long_session --out <dir> [--seed 0] [--suite golden_v3]
```
