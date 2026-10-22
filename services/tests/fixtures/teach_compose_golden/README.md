# teach_compose_golden (T-12 · spec teach-recorded-workflow-e2e R-2, R-9, R-13)

Golden set for the teach composer: "from a description + sample-file headers, does the draft
have the right STRUCTURE?" Written by an **independent agent** that did not read the
composer, its prompts or its policies (rules §7.3) — the expectations come from the spec
(R-2, R-7, R-9, R-15, R-20, D-2, D-7) only. All content is synthetic: names, codes and
headers are invented, and every email is `@example.test`.

| File | What |
|---|---|
| `cases.json` | 23 Vietnamese process descriptions over finance, HR, warehouse, sales, procurement, IT ops and logistics, each with sample-file headers and the expected structure. 9 must produce a map, 9 must not, 4 are ambiguous (they must ask, not invent an op), and 1 carries a prompt injection. |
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
```

Do **not** edit expectations to match a composer output. A disagreement is either a
composer gap (fix it at the generic tier) or a spec question (raise an OQ).
