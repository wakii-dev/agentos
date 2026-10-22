# teach_compose_golden (T-12 · spec teach-recorded-workflow-e2e R-2, R-9, R-13)

Golden set for the teach composer: "from a description + sample-file headers, does the draft
have the right STRUCTURE?" Written by an **independent agent** that did not read the
composer, its prompts or its policies (rules §7.3) — the expectations come from the spec
(R-2, R-7, R-9, R-15, R-20, D-2, D-7) only. All content is synthetic: names, codes and
headers are invented, and every email is `@example.test`.

| File | What |
|---|---|
| `cases.json` | 23 Vietnamese process descriptions over finance, HR, warehouse, sales, procurement, IT ops and logistics, each with sample-file headers and the expected structure. 9 must produce a map, 9 must not, 4 are ambiguous (they must ask, not invent an op), and 1 carries a prompt injection. |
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
